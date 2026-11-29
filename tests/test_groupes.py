"""Isolation cryptographique, affectations et lecture à la demande, sans vrai Trousseau."""
import contextlib
import copy
import io
import json
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from eclatement.contrats import ErreurSecurite, octets_json
from eclatement.export_securise import exporter
from eclatement.groupes import valider_groupes, nouvelle_cle
from eclatement.programme_protege import (ProgrammeProtege, FORMAT, FORMAT_GROUPES,
                                        associees, verifier_document)
from eclatement.runtime_securise import executer, ouvrir, controler
from tests.support_distribution import CoffreMemoire

EXEMPLE = Path(__file__).resolve().parents[1]/'exemples/groupes_chiffrement'


class PolitiqueGroupesTests(unittest.TestCase):
    def setUp(self):
        self.politique = json.loads((EXEMPLE/'groupes.json').read_text())
        self.sources = {p.name for p in (EXEMPLE/'programme').glob('*.py')}

    def refuser(self, politique):
        with self.assertRaisesRegex(ErreurSecurite, 'GROUPES_INVALIDES'):
            valider_groupes(politique, self.sources)

    def test_affectation_exacte_cinq_fichiers(self):
        resultat = valider_groupes(self.politique, self.sources)
        self.assertEqual(resultat['fichier2.py'], 'K12')
        self.assertEqual(resultat['fichier3.py'], 'K3')
        self.assertEqual(resultat['fichier5.py'], 'K45')

    def test_fichier_manquant_refuse(self):
        self.politique['groupes']['K45'].pop()
        self.refuser(self.politique)

    def test_fichier_inconnu_ou_exclu_refuse(self):
        self.politique['groupes']['K3'].append('tests/test_inconnu.py')
        self.refuser(self.politique)

    def test_fichier_duplique_dans_un_groupe_refuse(self):
        self.politique['groupes']['K12'].append('fichier1.py')
        self.refuser(self.politique)

    def test_fichier_dans_deux_groupes_refuse(self):
        self.politique['groupes']['K3'].append('fichier1.py')
        self.refuser(self.politique)

    def test_groupes_vides_refuses(self):
        self.politique['groupes']['vide'] = []
        self.refuser(self.politique)
        self.refuser({'format': 1, 'groupes': {}})

    def test_schema_et_noms_refuses(self):
        for politique in ([], {'format': True, 'groupes': {}}, {**self.politique, 'cle': 'interdite'},
                          {'format': 1, 'groupes': {'nom avec espace': ['fichier1.py']}}):
            with self.subTest(politique=politique):
                self.refuser(politique)

    def test_chemins_non_canoniques_refuses(self):
        for chemin in ('/fichier1.py', '../fichier1.py', './fichier1.py', 'a//b.py', 'a\\b.py', 12):
            p = copy.deepcopy(self.politique)
            p['groupes']['K3'] = [chemin]
            with self.subTest(chemin=chemin):
                self.refuser(p)

    def test_limite_nombre_groupes(self):
        self.refuser({'format': 1, 'groupes': {f'g{i}': ['fichier1.py'] for i in range(257)}})

    def test_collision_aleatoire_refusee_sans_boucle_infinie(self):
        valeur = b'X'*32  # Fausse clé de test exclusivement.
        with patch('eclatement.groupes.secrets.token_bytes', return_value=valeur):
            with self.assertRaisesRegex(ErreurSecurite, 'CLE_INVALIDE'):
                nouvelle_cle({valeur})


class ExportGroupesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='groupes-test-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.source, self.sortie, self.editeur = self.base/'source', self.base/'client', self.base/'editeur'
        shutil.copytree(EXEMPLE/'programme', self.source)
        self.politique = json.loads((EXEMPLE/'groupes.json').read_text())
        self.coffre = CoffreMemoire()
        self.publique = self.editeur/'verification.pub'

    def exporter(self, **options):
        self.rapport = exporter(self.source, self.sortie, self.editeur, 'fichier1',
                                trousseau=self.coffre, groupes=self.politique, **options)
        self.comptes = self.rapport['cles_trousseau']
        return self.rapport

    def lecteur(self, fournisseur=True):
        return ProgrammeProtege(self.sortie, self.coffre.cles[self.comptes['description']],
                                self.publique.read_bytes(),
                                fournisseur_groupes=self.coffre.lire if fournisseur else None)

    def sortie_programme(self, condition='oui'):
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            executer(self.sortie, self.publique, [condition], self.coffre)
        return sortie.getvalue()

    def test_quatre_cles_independantes_aes256_sans_fichier_cle(self):
        self.exporter()
        self.assertEqual(len(self.coffre.cles), 4)
        self.assertEqual(len(set(self.coffre.cles.values())), 4)
        self.assertTrue(all(len(c) == 32 for c in self.coffre.cles.values()))
        self.assertEqual(set(self.comptes['groupes']), {'K12', 'K3', 'K45'})
        self.assertFalse(list(self.sortie.rglob('*.key')))
        for p in self.sortie.rglob('*'):
            if p.is_file():
                for cle in self.coffre.cles.values():
                    self.assertNotIn(cle, p.read_bytes())

    def test_equivalence_deux_branches_sans_source(self):
        avant = {p.name: p.read_bytes() for p in self.source.iterdir()}
        self.exporter()
        self.assertEqual(avant, {p.name: p.read_bytes() for p in self.source.iterdir()})
        shutil.rmtree(self.source)
        self.assertEqual(self.sortie_programme('oui'), '12\n')
        self.assertEqual(self.sortie_programme('non'), '90\n')

    def test_format_v2_et_index_opaque(self):
        self.exporter()
        index = json.loads((self.sortie/'.eclatement/index.json').read_bytes())
        self.assertEqual(index['format'], FORMAT_GROUPES)
        self.assertNotIn('K12', json.dumps(index))
        self.assertNotIn('fichier3.py', json.dumps(index))
        p = self.lecteur()
        self.addCleanup(p.fermer)
        self.assertEqual(p.document['format'], 2)

    def test_fragments_partagent_exactement_la_cle_du_fichier_source(self):
        self.exporter()
        p = self.lecteur()
        self.addCleanup(p.fermer)
        for info in p.lire_description()['composantes'].values():
            oid = p.document['fragments'][info['fichier']]
            groupe = p.document['cles_objets'][oid]
            self.assertIn(info['source'], p.document['groupes'][groupe]['sources'])
            chiffre = p.lire_chiffre(oid)
            brut = AESGCM(self.coffre.cles[groupe]).decrypt(chiffre[:12], chiffre[12:], associees(p.index, oid, groupe))
            self.assertIn('code', json.loads(brut))

    def test_cle_k12_ne_dechiffre_ni_k3_ni_k45(self):
        self.exporter()
        p = self.lecteur()
        self.addCleanup(p.fermer)
        cle = self.coffre.cles[self.comptes['groupes']['K12']]
        testes = set()
        for oid, gid in p.document['cles_objets'].items():
            if gid != self.comptes['groupes']['K12']:
                c = p.lire_chiffre(oid)
                with self.assertRaises(InvalidTag):
                    AESGCM(cle).decrypt(c[:12], c[12:], associees(p.index, oid, gid))
                testes.add(gid)
        self.assertEqual(len(testes), 2)

    def test_cle_description_seule_ne_dechiffre_pas_les_fragments(self):
        self.exporter()
        p = self.lecteur(fournisseur=False)
        self.addCleanup(p.fermer)
        info = next(iter(p.lire_description()['composantes'].values()))
        with self.assertRaisesRegex(ErreurSecurite, 'CLE_GROUPE_ABSENTE'):
            p.lire_fragment(info)
        oid = p.document['fragments'][info['fichier']]
        gid = p.document['cles_objets'][oid]
        c = p.lire_chiffre(oid)
        with self.assertRaises(InvalidTag):
            AESGCM(self.coffre.cles[self.comptes['description']]).decrypt(c[:12], c[12:], associees(p.index, oid, gid))

    def test_cle_groupe_ne_dechiffre_pas_description(self):
        self.exporter()
        with self.assertRaisesRegex(ErreurSecurite, 'DECHIFFREMENT_REFUSE'):
            ProgrammeProtege(self.sortie, self.coffre.cles[self.comptes['groupes']['K3']], self.publique.read_bytes())

    def test_liaison_aad_refuse_meme_bonne_cle_si_mauvais_groupe(self):
        self.exporter()
        p = self.lecteur()
        self.addCleanup(p.fermer)
        oid, gid = next(iter(p.document['cles_objets'].items()))
        c = p.lire_chiffre(oid)
        autre = next(g for g in p.document['groupes'] if g != gid)
        with self.assertRaises(InvalidTag):
            AESGCM(self.coffre.cles[gid]).decrypt(c[:12], c[12:], associees(p.index, oid, autre))

    def test_graphe_sans_entetes_docstrings_ni_expressions_source(self):
        self.source.joinpath('fichier3.py').write_text('def calculer(x="DEFAUT_FICTIF_PRIVE"):\n    "DOC_FICTIVE_PRIVEE"\n    return 12\n')
        self.exporter()
        p = self.lecteur()
        self.addCleanup(p.fermer)
        brut = octets_json(p.document['dependances'])
        self.assertNotIn(b'DEFAUT_FICTIF_PRIVE', brut)
        self.assertNotIn(b'DOC_FICTIVE_PRIVEE', brut)
        self.assertNotIn(b'entete', brut)
        self.assertNotIn(b'instruction', brut)
        info = next(i for i in p.lire_description()['composantes'].values() if i['source'] == 'fichier3.py' and i['type'] == 'FunctionDef')
        p.preparer_information(info)
        self.assertIn('DEFAUT_FICTIF_PRIVE', info['entete'])
        self.assertEqual(info['docstring'], 'DOC_FICTIVE_PRIVEE')
        self.assertEqual(self.sortie_programme(), '12\n')

    def test_ouverture_ne_lit_que_cle_description(self):
        self.exporter()
        with ouvrir(self.sortie, self.publique, self.coffre):
            self.assertEqual(self.coffre.lectures, 1)

    def test_cache_une_lecture_par_groupe_necessaire(self):
        self.exporter()
        self.assertEqual(self.sortie_programme(), '12\n')
        self.assertEqual(self.coffre.lectures, 3)  # description + K12 + K3

    def test_groupe_absent_inutilise_ne_bloque_pas(self):
        self.exporter()
        self.coffre.supprimer(self.comptes['groupes']['K3'])
        self.assertEqual(self.sortie_programme('non'), '90\n')

    def test_groupe_absent_requis_bloque(self):
        self.exporter()
        self.coffre.supprimer(self.comptes['groupes']['K3'])
        with self.assertRaisesRegex(ErreurSecurite, 'CLE_TROUSSEAU_ABSENTE'):
            self.sortie_programme('oui')

    def test_controle_complet_verifie_tous_les_groupes_sans_execution(self):
        self.exporter()
        resultat = controler(self.sortie, self.publique, self.coffre)
        self.assertEqual(resultat['groupes_verifies'], 3)
        self.assertFalse(resultat['execution_metier'])
        self.coffre.supprimer(self.comptes['groupes']['K45'])
        with self.assertRaisesRegex(ErreurSecurite, 'CLE_TROUSSEAU_ABSENTE'):
            controler(self.sortie, self.publique, self.coffre)

    def test_mauvaise_cle_groupe_refusee(self):
        self.exporter()
        self.coffre.cles[self.comptes['groupes']['K3']] = secrets.token_bytes(32)
        with self.assertRaisesRegex(ErreurSecurite, 'DECHIFFREMENT_REFUSE'):
            self.sortie_programme()

    def test_signature_avant_toute_demande_de_cle(self):
        self.exporter()
        (self.sortie/'.eclatement/signature.bin').write_bytes(b'X'*64)
        with self.assertRaisesRegex(ErreurSecurite, 'SIGNATURE_INVALIDE'):
            self.sortie_programme()
        self.assertEqual(self.coffre.lectures, 0)

    def test_absence_repli_en_clair_et_cles(self):
        self.exporter()
        self.assertFalse((self.sortie/'fichier1.py').exists())
        self.assertFalse((self.sortie/'dependances.json').exists())
        for p in self.editeur.iterdir():
            for cle in self.coffre.cles.values():
                self.assertNotIn(cle, p.read_bytes())

    def test_politique_invalide_aucune_sortie_ni_cle(self):
        self.politique['groupes']['K3'].append('intrus.py')
        with self.assertRaisesRegex(ErreurSecurite, 'GROUPES_INVALIDES'):
            self.exporter()
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.editeur.exists())
        self.assertFalse(self.coffre.cles)

    def test_politique_privee_interdite_comme_ressource(self):
        self.source.joinpath('plan.json').write_bytes(octets_json(self.politique))
        with self.assertRaisesRegex(ErreurSecurite, 'RESSOURCE_INTERDITE'):
            self.exporter(ressources=['plan.json'])
        self.assertFalse(self.coffre.cles)

    def test_annulation_apres_enregistrement_partiel(self):
        compte_existant = secrets.token_hex(16)
        self.coffre.ajouter(compte_existant, secrets.token_bytes(32))
        avant = dict(self.coffre.cles)
        ajouter = self.coffre.ajouter
        def interrompre(identifiant, cle):
            if len(self.coffre.cles) >= 3:
                raise ErreurSecurite('TROUSSEAU_ECHEC')
            ajouter(identifiant, cle)
        with patch.object(self.coffre, 'ajouter', interrompre):
            with self.assertRaisesRegex(ErreurSecurite, 'TROUSSEAU_ECHEC'):
                self.exporter()
        self.assertEqual(self.coffre.cles, avant)
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.editeur.exists())

    def test_annulation_apres_echec_publication(self):
        with patch('eclatement.export_securise.publier', side_effect=ErreurSecurite('DESTINATION_EXISTANTE')):
            with self.assertRaisesRegex(ErreurSecurite, 'DESTINATION_EXISTANTE'):
                self.exporter()
        self.assertFalse(self.coffre.cles)
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.editeur.exists())

    def test_document_affectation_alteree_refusee(self):
        self.exporter()
        p = self.lecteur()
        self.addCleanup(p.fermer)
        document = copy.deepcopy(p.document)
        oid = next(iter(document['cles_objets']))
        document['cles_objets'][oid] = '0'*32
        with self.assertRaisesRegex(ErreurSecurite, 'GROUPES_INVALIDES'):
            verifier_document(document)

    def test_fermeture_libere_references_aux_cles(self):
        self.exporter()
        p = self.lecteur()
        info = next(iter(p.lire_description()['composantes'].values()))
        p.lire_fragment(info)
        p.fermer()
        self.assertIsNone(p._cle)
        self.assertFalse(p._cles_groupes)
        with self.assertRaisesRegex(ErreurSecurite, 'PAQUET_FERME'):
            p.lire_fragment(info)

    def test_compatibilite_export_v1_sans_option_groupes(self):
        rapport = exporter(self.source, self.sortie, self.editeur, 'fichier1', trousseau=self.coffre, cle_unique=True)
        self.assertEqual(len(self.coffre.cles), 1)
        self.assertEqual(rapport['format'], 1)
        self.assertEqual(json.loads((self.sortie/'.eclatement/index.json').read_bytes())['format'], FORMAT)
        self.assertEqual(self.sortie_programme(), '12\n')

    def test_commande_cli_avec_politique_json(self):
        from eclatement.__main__ import main
        politique = self.base/'groupes.json'
        politique.write_bytes(octets_json(self.politique))
        def exporter_test(*args, **kwargs):
            return exporter(*args, **kwargs, trousseau=self.coffre)
        arguments = ['eclatement', 'exporter-securise', str(self.source), str(self.sortie),
                     '--editeur', str(self.editeur), '--module', 'fichier1', '--groupes', str(politique)]
        with patch.object(sys, 'argv', arguments), patch('eclatement.__main__.exporter', exporter_test):
            with contextlib.redirect_stdout(io.StringIO()):
                main()
        self.assertEqual(len(self.coffre.cles), 4)
        self.assertEqual(self.sortie_programme(), '12\n')

    def test_commande_cli_json_avec_doublons_refuse(self):
        from eclatement.__main__ import main
        politique = self.base/'invalide.json'
        politique.write_text('{"format":1,"groupes":{},"groupes":{}}')
        arguments = ['eclatement', 'exporter-securise', str(self.source), str(self.sortie),
                     '--editeur', str(self.editeur), '--module', 'fichier1', '--groupes', str(politique)]
        with patch.object(sys, 'argv', arguments), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as contexte:
                main()
        self.assertNotEqual(contexte.exception.code, 0)
        self.assertFalse(self.coffre.cles)
        self.assertFalse(self.sortie.exists())

    def test_nettoyage_partiel_signale_et_tous_retraits_tentes(self):
        ajout = self.coffre.ajouter
        comptes = []
        def ajouter(identifiant, cle):
            if len(comptes) == 2:
                raise ErreurSecurite('TROUSSEAU_ECHEC')
            ajout(identifiant, cle)
            comptes.append(identifiant)
        with patch.object(self.coffre, 'ajouter', ajouter), patch.object(
                self.coffre, 'supprimer', side_effect=ErreurSecurite('TROUSSEAU_ECHEC')) as retirer:
            with self.assertRaisesRegex(ErreurSecurite, 'NETTOYAGE_TROUSSEAU_INCOMPLET'):
                self.exporter()
        self.assertEqual(retirer.call_count, 2)
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.editeur.exists())

    def test_echec_seconde_publication_retire_editeur_et_toutes_cles(self):
        from eclatement.publication import publier
        appels = []
        def publier_test(source, destination):
            appels.append(destination)
            if len(appels) == 2:
                raise ErreurSecurite('DESTINATION_EXISTANTE')
            return publier(source, destination)
        with patch('eclatement.export_securise.publier', publier_test):
            with self.assertRaisesRegex(ErreurSecurite, 'DESTINATION_EXISTANTE'):
                self.exporter()
        self.assertFalse(self.coffre.cles)
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.editeur.exists())

    def test_fournisseur_cle_groupe_trop_courte_refuse(self):
        self.exporter()
        p = self.lecteur()
        self.addCleanup(p.fermer)
        p._fournisseur_groupes = lambda gid: b'court'
        info = next(iter(p.lire_description()['composantes'].values()))
        with self.assertRaisesRegex(ErreurSecurite, 'CLE_INVALIDE'):
            p.lire_fragment(info)

    def test_capture_autorisee_reste_possible(self):
        self.exporter()
        captures = []
        lire = ProgrammeProtege.lire_fragment
        def capturer(paquet, info):
            texte = lire(paquet, info)
            captures.append(texte)
            return texte
        with patch.object(ProgrammeProtege, 'lire_fragment', capturer):
            self.assertEqual(self.sortie_programme(), '12\n')
        self.assertTrue(any('return 12' in t for t in captures))
        self.assertFalse((self.sortie/'capture.py').exists())

    def test_docstring_ou_code_ajoute_au_graphe_v2_refuse(self):
        self.exporter()
        p = self.lecteur()
        self.addCleanup(p.fermer)
        document = copy.deepcopy(p.document)
        info = next(iter(document['dependances']['composantes'].values()))
        info['entete'] = 'def code_non_autorise(): pass'
        with self.assertRaisesRegex(ErreurSecurite, 'DESCRIPTION_INVALIDE'):
            verifier_document(document)

    def test_source_affectee_a_mauvais_groupe_refusee(self):
        self.exporter()
        p = self.lecteur()
        self.addCleanup(p.fermer)
        document = copy.deepcopy(p.document)
        info = next(i for i in document['dependances']['composantes'].values() if i['source'] == 'fichier3.py')
        info['source'] = 'fichier4.py'
        with self.assertRaisesRegex(ErreurSecurite, 'GROUPES_INVALIDES'):
            verifier_document(document)

    def test_collision_identifiants_groupes_annule_sans_inscription(self):
        with patch('eclatement.groupes.secrets.token_hex', return_value='a'*32):
            with self.assertRaisesRegex(ErreurSecurite, 'IDENTIFIANT_DUPLIQUE'):
                self.exporter()
        self.assertFalse(self.coffre.cles)
        self.assertFalse(self.sortie.exists())

    def test_classes_fermetures_decorateurs_et_generateur_en_v2(self):
        self.source.joinpath('fichier3.py').write_text(
            'def decorer(f):\n'
            '    def enveloppe(*args, **kwargs):\n'
            '        return f(*args, **kwargs) + 1\n'
            '    return enveloppe\n'
            'class Base:\n'
            '    def valeur(self):\n'
            '        return 3\n'
            'class Calcul(Base):\n'
            '    def calculer(self, x=2):\n'
            '        def ajouter(y):\n'
            '            return y + x\n'
            '        return ajouter(super().valeur())\n'
            'def flux():\n'
            '    yield 1\n'
            '    yield 2\n'
            '@decorer\n'
            'def calculer():\n'
            '    return Calcul().calculer() + sum(flux())\n')
        self.exporter()
        self.assertEqual(self.sortie_programme(), '9\n')

    def test_appels_concurrents_ne_redemandent_pas_les_cles(self):
        from concurrent.futures import ThreadPoolExecutor
        import importlib
        self.exporter()
        with ouvrir(self.sortie, self.publique, self.coffre):
            module = importlib.import_module('fichier2')
            with ThreadPoolExecutor(max_workers=4) as pool:
                resultats = list(pool.map(module.choisir, [True, False] * 10))
            self.assertEqual(resultats, [12, 90] * 10)
            self.assertEqual(self.coffre.lectures, 4)

    def test_groupe_avec_fichier_vide(self):
        self.source.joinpath('vide.py').write_text('')
        self.politique['groupes']['VIDE'] = ['vide.py']
        self.exporter()
        self.assertEqual(controler(self.sortie, self.publique, self.coffre)['groupes_verifies'], 4)
        self.assertEqual(self.sortie_programme(), '12\n')
