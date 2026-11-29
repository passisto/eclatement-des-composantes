"""Confidentialité au repos, intégrité, clés et déchiffrement partiel."""

from tests.support_plateformes import assert_prive, creer_lien

from copy import deepcopy
import hashlib
import os
from pathlib import Path
import shutil
from unittest.mock import patch
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from eclatement.contrats import ErreurSecurite, json_strict, octets_json
from eclatement.controleur import Controleur
from eclatement.protection import (
    PaquetProtege, generer_cles, lire_cle, proteger_archive,
)
from tests.support_securite import AvecPaquet


class ProtectionTests(AvecPaquet, unittest.TestCase):
    def test_paquet_ne_contient_pas_sources_cles_ni_metadonnees_claires(self):
        self.assertEqual({p.name for p in self.paquet.iterdir()}, {"index.json", "signature.bin", "objets"})
        self.assertFalse(list(self.paquet.rglob("*.py")))
        self.assertFalse(list(self.paquet.rglob("*.key")))
        self.assertFalse(list(self.paquet.rglob("dependances.json")))
        index = (self.paquet / "index.json").read_bytes()
        for texte in (b"traiter_commandes", b"calculer_facture", b"atelier", b"politique"):
            self.assertNotIn(texte, index)
        for fichier in self.paquet.rglob("*"):
            if fichier.is_file():
                contenu = fichier.read_bytes()
                self.assertNotIn(b"def executer", contenu)
                self.assertNotIn(self.cle, contenu)
                self.assertNotIn(self.privee, contenu)

    def test_ouverture_dechiffre_description_mais_aucun_fragment_de_code(self):
        paquet = self.ouvrir()
        self.assertEqual(len(paquet.description["composantes"]), 139)
        self.assertEqual(paquet.fragments_dechiffres, [])

    def test_fragments_express_inutilises_restent_chiffres(self):
        paquet = self.ouvrir()
        Controleur(paquet).executer('{"operation":"traiter_commandes","arguments":{}}')
        exclus = set()
        for info in paquet.description["composantes"].values():
            if info.get("qualname") in {"calculer_express", "TarifExpress.calculer", "sans_remise"}:
                exclus.update(info["enfants"])
        self.assertTrue(exclus)
        self.assertFalse(exclus & set(paquet.fragments_dechiffres))

    def test_aucune_ecriture_pendant_execution(self):
        paquet = self.ouvrir()
        with patch.object(Path, "write_text", side_effect=AssertionError("Écriture interdite")), \
             patch.object(Path, "write_bytes", side_effect=AssertionError("Écriture interdite")):
            resultat = Controleur(paquet).executer('{"operation":"traiter_commandes","arguments":{}}')
        self.assertEqual(resultat["bilan"]["total_centimes"], 11920)

    def test_mauvaise_cle_dechiffrement(self):
        with self.assertRaisesRegex(ErreurSecurite, "DECHIFFREMENT_REFUSE"):
            PaquetProtege(self.paquet, os.urandom(32), self.publique)

    def test_mauvaise_cle_verification(self):
        with self.assertRaisesRegex(ErreurSecurite, "SIGNATURE_INVALIDE"):
            PaquetProtege(self.paquet, self.cle, os.urandom(32))

    def test_index_altere(self):
        fichier = self.paquet / "index.json"
        index = json_strict(fichier.read_bytes())
        index["version"] = "fraude"
        fichier.write_bytes(octets_json(index))
        with self.assertRaisesRegex(ErreurSecurite, "SIGNATURE_INVALIDE"):
            self.ouvrir()

    def test_signature_alteree(self):
        fichier = self.paquet / "signature.bin"
        fichier.write_bytes(bytes(64))
        with self.assertRaisesRegex(ErreurSecurite, "SIGNATURE_INVALIDE"):
            self.ouvrir()

    def test_fragment_inutilise_altere_refuse_des_ouverture(self):
        paquet = self.ouvrir()
        info = next(i for i in paquet.description["composantes"].values() if i.get("qualname") == "calculer_express")
        enfant = paquet.description["composantes"][info["enfants"][0]]
        objet = paquet.fragments[enfant["fichier"]]
        chemin = self.paquet / "objets" / f"{objet}.bin"
        contenu = bytearray(chemin.read_bytes())
        contenu[-1] ^= 1
        chemin.write_bytes(contenu)
        with self.assertRaisesRegex(ErreurSecurite, "OBJET_ALTERE"):
            self.ouvrir()

    def test_fragment_altere_apres_ouverture_refuse_a_lecture(self):
        paquet = self.ouvrir()
        info = next(iter(paquet.description["composantes"].values()))
        chemin = self.paquet / "objets" / f"{paquet.fragments[info['fichier']]}.bin"
        contenu = bytearray(chemin.read_bytes())
        contenu[0] ^= 1
        chemin.write_bytes(contenu)
        with self.assertRaisesRegex(ErreurSecurite, "OBJET_ALTERE"):
            paquet.lire_fragment(info)

    def test_objet_manquant(self):
        next((self.paquet / "objets").iterdir()).unlink()
        with self.assertRaises(ErreurSecurite):
            self.ouvrir()

    def test_substitution_de_deux_objets(self):
        premier, second = list((self.paquet / "objets").iterdir())[:2]
        premier.write_bytes(second.read_bytes())
        with self.assertRaises(ErreurSecurite):
            self.ouvrir()

    def test_aad_lie_la_version_meme_si_index_resigne(self):
        index = json_strict((self.paquet / "index.json").read_bytes())
        index["version"] = "2"
        brut = octets_json(index)
        (self.paquet / "index.json").write_bytes(brut)
        (self.paquet / "signature.bin").write_bytes(Ed25519PrivateKey.from_private_bytes(self.privee).sign(brut))
        with self.assertRaisesRegex(ErreurSecurite, "DECHIFFREMENT_REFUSE"):
            self.ouvrir()

    def test_gcm_refuse_chiffre_modifie_meme_avec_nouvelle_signature(self):
        index = json_strict((self.paquet / "index.json").read_bytes())
        identifiant = index["description"]
        fichier = self.paquet / "objets" / f"{identifiant}.bin"
        contenu = bytearray(fichier.read_bytes())
        contenu[-1] ^= 1
        fichier.write_bytes(contenu)
        index["objets"][identifiant]["sha256"] = hashlib.sha256(contenu).hexdigest()
        brut = octets_json(index)
        (self.paquet / "index.json").write_bytes(brut)
        (self.paquet / "signature.bin").write_bytes(Ed25519PrivateKey.from_private_bytes(self.privee).sign(brut))
        with self.assertRaisesRegex(ErreurSecurite, "DECHIFFREMENT_REFUSE"):
            self.ouvrir()

    def test_sortie_existante_non_ecrasee(self):
        with self.assertRaisesRegex(ErreurSecurite, "DESTINATION_EXISTANTE"):
            proteger_archive(self.archive, self.paquet, self.politique, self.cle, self.privee)

    def test_archive_source_inchangee(self):
        avant = {p.relative_to(self.archive): p.read_bytes() for p in self.archive.rglob("*") if p.is_file()}
        proteger_archive(self.archive, self.temp / "autre.paquet", self.politique, self.cle, self.privee)
        apres = {p.relative_to(self.archive): p.read_bytes() for p in self.archive.rglob("*") if p.is_file()}
        self.assertEqual(avant, apres)

    def test_source_fragment_exterieur_refuse(self):
        copie = self.temp / "archive_frauduleuse"
        shutil.copytree(self.archive, copie)
        description = json_strict((copie / "dependances.json").read_bytes())
        next(iter(description["composantes"].values()))["fichier"] = "../interdit.py"
        (copie / "dependances.json").write_bytes(octets_json(description))
        with self.assertRaisesRegex(ErreurSecurite, "PAQUET_INVALIDE"):
            proteger_archive(copie, self.temp / "invalide.paquet", self.politique, self.cle, self.privee)
        self.assertFalse((self.temp / "invalide.paquet").exists())

    def test_politique_non_valide_refusee(self):
        politique = deepcopy(self.politique)
        politique["operations"]["traiter_commandes"]["fonction"] = "__import__"
        with self.assertRaisesRegex(ErreurSecurite, "POLITIQUE_INVALIDE"):
            proteger_archive(self.archive, self.temp / "invalide.paquet", politique, self.cle, self.privee)

    def test_fermeture_refuse_nouvelle_utilisation(self):
        paquet = self.ouvrir()
        info = next(iter(paquet.description["composantes"].values()))
        paquet.fermer()
        self.assertIsNone(paquet._cle)
        with self.assertRaisesRegex(ErreurSecurite, "PAQUET_FERME"):
            paquet.lire_fragment(info)
        with self.assertRaisesRegex(ErreurSecurite, "PAQUET_FERME"):
            Controleur(paquet).executer('{"operation":"traiter_commandes","arguments":{}}')

    def test_cles_hors_projet_sans_ecrasement_et_droits_prives(self):
        destination = self.temp / "cles"
        generer_cles(destination)
        for nom in ("chiffrement.key", "signature.key", "verification.pub"):
            chemin = destination / nom
            self.assertEqual(len(lire_cle(chemin)), 32)
            assert_prive(self, chemin, 0o600)
        assert_prive(self, destination, 0o700)
        with self.assertRaisesRegex(ErreurSecurite, "DESTINATION_EXISTANTE"):
            generer_cles(destination)

    def test_cles_dans_projet_refusees(self):
        import eclatement.protection
        cible = Path(eclatement.protection.__file__).resolve().parents[1] / "cles_interdites"
        with self.assertRaisesRegex(ErreurSecurite, "CLES_DANS_PROJET_INTERDITES"):
            generer_cles(cible)
        self.assertFalse(cible.exists())

    def test_index_non_signe_et_doublons_refuses(self):
        brut = b'{"format":1,"format":2}'
        (self.paquet / "index.json").write_bytes(brut)
        with self.assertRaisesRegex(ErreurSecurite, "SIGNATURE_INVALIDE"):
            self.ouvrir()
        (self.paquet / "signature.bin").write_bytes(Ed25519PrivateKey.from_private_bytes(self.privee).sign(brut))
        with self.assertRaisesRegex(ErreurSecurite, "JSON_INVALIDE"):
            self.ouvrir()

    def test_nonces_distincts_dans_le_paquet(self):
        nonces = [f.read_bytes()[:12] for f in (self.paquet / "objets").iterdir()]
        self.assertEqual(len(nonces), len(set(nonces)))

    def test_deux_paquets_ont_identifiants_et_chiffres_differents(self):
        autre = self.temp / "autre.paquet"
        proteger_archive(self.archive, autre, self.politique, self.cle, self.privee)
        premier = json_strict((self.paquet / "index.json").read_bytes())
        second = json_strict((autre / "index.json").read_bytes())
        self.assertNotEqual(premier["paquet_id"], second["paquet_id"])
        self.assertFalse(set(premier["objets"]) & set(second["objets"]))

    def test_execution_sans_archive_ni_sources_originales(self):
        paquet = self.construire_code("def operation():\n return {'public': 33}\n")
        shutil.rmtree(self.temp / "source")
        shutil.rmtree(self.temp / "archive_code")
        self.assertEqual(Controleur(paquet).executer('{"operation":"tester","arguments":{}}'), {"public": 33})
