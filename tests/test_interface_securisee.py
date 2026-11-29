"""Parcours réel du terminal, clés et paquets toujours temporaires."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from tests.support_securite import AvecPaquet


class InterfaceSecuriseeTests(AvecPaquet, unittest.TestCase):
    def commande(self, *arguments):
        return subprocess.run(
            [sys.executable, "-B", "-m", "eclatement", *map(str, arguments)],
            capture_output=True, text=True,
        )

    def preparer_cles(self):
        # Clés fictives, dans le dossier temporaire du test uniquement.
        cle = self.temp / "chiffrement.key"
        verification = self.temp / "verification.pub"
        cle.write_bytes(self.cle)
        verification.write_bytes(self.publique)
        return ["--cle-dechiffrement", cle, "--cle-verification", verification]

    def test_generer_cles_commande_sans_afficher_secrets(self):
        dossier = self.temp / "cles_cli"
        resultat = self.commande("generer-cles", dossier)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual({p.name for p in dossier.iterdir()}, {"chiffrement.key", "signature.key", "verification.pub"})
        self.assertNotIn((dossier / "chiffrement.key").read_bytes().hex(), resultat.stdout)
        self.assertEqual(self.commande("generer-cles", dossier).returncode, 1)

    def test_proteger_puis_executer_intention(self):
        options = self.preparer_cles()
        signature = self.temp / "signature.key"
        signature.write_bytes(self.privee)
        politique = Path(__file__).resolve().parents[1] / "exemples" / "securite" / "politique_commandes.json"
        destination = self.temp / "nouveau.paquet"
        creation = self.commande(
            "proteger", self.archive, destination, "--politique", politique,
            "--cle-chiffrement", options[1], "--cle-signature", signature, "--version", "1.0.0",
        )
        self.assertEqual(creation.returncode, 0, creation.stderr)
        intention = politique.parent / "intention_standard.json"
        execution = self.commande("executer-protege", destination, *options, "--intention", intention)
        self.assertEqual(execution.returncode, 0, execution.stderr)
        self.assertEqual(json.loads(execution.stdout)["bilan"]["total_centimes"], 11920)
        self.assertEqual(execution.stderr, "")

    def test_intention_interdite_refusee_sans_resultat(self):
        intention = Path(__file__).resolve().parents[1] / "exemples" / "securite" / "intention_interdite.json"
        resultat = self.commande("executer-protege", self.paquet, *self.preparer_cles(), "--intention", intention)
        self.assertEqual(resultat.returncode, 1)
        self.assertEqual(resultat.stdout, "")
        self.assertEqual(resultat.stderr.strip(), "Erreur : OPERATION_INTERDITE")

    def test_catalogue_public_ne_contient_pas_de_points_entree(self):
        resultat = self.commande("catalogue-protege", self.paquet, *self.preparer_cles())
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("traiter_commandes", json.loads(resultat.stdout))
        self.assertNotIn("principal", resultat.stdout)
        self.assertNotIn("fonction", resultat.stdout)

    def test_cle_publique_dans_le_paquet_refusee(self):
        options = self.preparer_cles()
        fausse_confiance = self.paquet / "verification.pub"
        fausse_confiance.write_bytes(self.publique)
        resultat = self.commande(
            "catalogue-protege", self.paquet, "--cle-dechiffrement", options[1],
            "--cle-verification", fausse_confiance,
        )
        self.assertEqual(resultat.returncode, 1)
        self.assertIn("CLES_DANS_PAQUET_INTERDITES", resultat.stderr)

    def test_cle_erronee_ne_produit_pas_de_traceback(self):
        options = self.preparer_cles()
        Path(options[1]).write_bytes(bytes(32))
        resultat = self.commande("catalogue-protege", self.paquet, *options)
        self.assertEqual(resultat.returncode, 1)
        self.assertEqual(resultat.stdout, "")
        self.assertEqual(resultat.stderr.strip(), "Erreur : DECHIFFREMENT_REFUSE")

    def test_option_trace_absente_du_parcours_protege(self):
        resultat = self.commande("executer-protege", "--help")
        self.assertEqual(resultat.returncode, 0)
        self.assertNotIn("--trace", resultat.stdout)

    def test_cli_orchestree_locale(self):
        p = self.construire_code('def operation():\n return {"public":42,"secret":"prive"}\n')
        intention = self.temp/'intention.json'
        intention.write_text('{"operation":"tester","arguments":{}}')
        resultat = self.commande('executer-orchestre',p.dossier,*self.preparer_cles(),
                                 '--intention',intention,'--mesures')
        self.assertEqual(resultat.returncode,0,resultat.stderr)
        self.assertEqual(json.loads(resultat.stdout),{'public':42})
        self.assertGreater(json.loads(resultat.stderr)['transitions'],0)
        self.assertEqual(json.loads(resultat.stderr)['cles']['autorisations_en_cours'],0)

    def test_cli_orchestree_intention_interdite(self):
        intention = self.temp/'intention.json'
        intention.write_text('{"operation":"ouvrir_shell","arguments":{}}')
        resultat = self.commande('executer-orchestre',self.paquet,*self.preparer_cles(),
                                 '--intention',intention)
        self.assertEqual(resultat.returncode,1)
        self.assertEqual(resultat.stdout,'')
        self.assertEqual(resultat.stderr.strip(),'Erreur : OPERATION_INTERDITE')
