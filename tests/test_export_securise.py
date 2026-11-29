"""Scénarios d'attaques sur des logiciels fictifs et des clés éphémères."""

from tests.support_plateformes import assert_prive, creer_lien
import contextlib
import io
import json
from pathlib import Path
import secrets
import shutil
import tempfile
import unittest
from unittest.mock import patch

from eclatement.contrats import ErreurSecurite
from eclatement.distribution import controler_distribution
from eclatement.execution import Moteur
from eclatement.export_securise import exporter
from eclatement.publication import publier
from eclatement.programme_protege import ProgrammeProtege
from eclatement.runtime_securise import ouvrir, executer, controler
from tests.support_distribution import CoffreMemoire


class ExportSecuriseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='test-distribution-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base/'source'
        self.source.mkdir()
        self.sortie = self.base/'client'
        self.editeur = self.base/'editeur'
        self.coffre = CoffreMemoire()
        self.publique = self.editeur/'verification.pub'

    def fichier(self, nom, texte):
        cible = self.source/nom
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(texte, encoding='utf-8')
        return cible

    def simple(self):
        self.fichier('principal.py', 'from calcul import A\nprint(A(True))\n')
        self.fichier('calcul.py', 'MARQUEUR = "REGLE_METIER_FICTIVE_NON_PUBLIQUE"\ndef A(x):\n    if x:\n        return B()\n    return C()\ndef B():\n    return 12\ndef C():\n    return 99\n')

    def exporter(self, **options):
        return exporter(self.source, self.sortie, self.editeur, 'principal', trousseau=self.coffre, cle_unique=True, **options)

    def sortie_programme(self):
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            executer(self.sortie, self.publique, trousseau=self.coffre)
        return sortie.getvalue()

    def test_export_et_equivalence_sans_source(self):
        self.simple()
        rapport = self.exporter()
        shutil.rmtree(self.source)
        self.assertEqual(self.sortie_programme(), '12\n')
        self.assertEqual(rapport['modules'], 2)
        self.assertEqual(len(self.coffre.cles), 1)
        assert_prive(self, self.editeur, 0o700)
        assert_prive(self, self.editeur/'signature.key', 0o600)
        self.assertFalse((self.editeur/'chiffrement.key').exists())

    def test_aucun_fragment_graphe_test_base_ou_cle_dans_distribution(self):
        self.simple()
        self.fichier('tests/test_exemple.py', 'raise RuntimeError("NE_PAS_LIVRER_CE_TEST")\n')
        self.fichier('instance/client.sqlite3', 'BASE_REELLE_A_EXCLURE')
        self.fichier('.env', 'SECRET_SOURCE_A_EXCLURE')
        self.fichier('secret.key', 'CLE_SOURCE_A_EXCLURE')
        self.fichier('docs/conception.md', 'DOC_A_EXCLURE')
        self.exporter()
        interdits = [b'REGLE_METIER_FICTIVE_NON_PUBLIQUE', b'NE_PAS_LIVRER_CE_TEST', b'BASE_REELLE_A_EXCLURE',
                     b'SECRET_SOURCE_A_EXCLURE', b'CLE_SOURCE_A_EXCLURE', b'DOC_A_EXCLURE']
        for chemin in self.sortie.rglob('*'):
            if chemin.is_file():
                for marqueur in interdits:
                    self.assertNotIn(marqueur, chemin.read_bytes(), str(chemin))
                for cle in self.coffre.cles.values():
                    self.assertNotIn(cle, chemin.read_bytes(), str(chemin))
        self.assertFalse((self.sortie/'dependances.json').exists())
        self.assertFalse((self.sortie/'manifest.json').exists())
        self.assertFalse((self.sortie/'composantes').exists())
        self.assertFalse(list(self.sortie.rglob('*.key')))
        self.assertEqual(controler(self.sortie, self.publique, self.coffre)['fichiers_inattendus'], 0)

    def test_lecture_sans_cle_refusee(self):
        self.simple()
        self.exporter()
        with self.assertRaisesRegex(ErreurSecurite, 'CLE_TROUSSEAU_ABSENTE'):
            self.sortie_programme_sans_cle()

    def sortie_programme_sans_cle(self):
        executer(self.sortie, self.publique, trousseau=CoffreMemoire())

    def test_mauvaise_cle_aes_refusee(self):
        self.simple()
        self.exporter()
        for identifiant in self.coffre.cles:
            self.coffre.cles[identifiant] = secrets.token_bytes(32)
        with self.assertRaisesRegex(ErreurSecurite, 'DECHIFFREMENT_REFUSE'):
            self.sortie_programme()

    def test_signature_verifiee_avant_demande_de_cle(self):
        self.simple()
        self.exporter()
        (self.sortie/'.eclatement/signature.bin').write_bytes(b'X'*64)
        with self.assertRaisesRegex(ErreurSecurite, 'SIGNATURE_INVALIDE'):
            self.sortie_programme()
        self.assertEqual(self.coffre.lectures, 0)

    def test_index_altere_et_mauvaise_cle_publique_refuses(self):
        self.simple()
        self.exporter()
        bonne = self.publique.read_bytes()
        self.publique.write_bytes(secrets.token_bytes(32))
        with self.assertRaisesRegex(ErreurSecurite, 'SIGNATURE_INVALIDE'):
            self.sortie_programme()
        self.publique.write_bytes(bonne)
        p = self.sortie/'.eclatement/index.json'
        p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ErreurSecurite, 'SIGNATURE_INVALIDE'):
            self.sortie_programme()

    def test_cle_publique_interieure_refusee(self):
        self.simple()
        self.exporter()
        copie = self.sortie/'verification.pub'
        copie.write_bytes(self.publique.read_bytes())
        with self.assertRaisesRegex(ErreurSecurite, 'CLES_DANS_PAQUET_INTERDITES'):
            executer(self.sortie, copie, trousseau=self.coffre)

    def test_objet_altere_meme_inutilise_refuse(self):
        self.simple()
        self.exporter()
        p = next((self.sortie/'.eclatement/objets').iterdir())
        brut = p.read_bytes()
        p.write_bytes(brut[:-1]+bytes([brut[-1]^1]))
        with self.assertRaisesRegex(ErreurSecurite, 'OBJET_ALTERE'):
            self.sortie_programme()

    def test_ressource_et_runtime_alteres_refuses_par_lecteur_de_confiance(self):
        self.simple()
        self.fichier('data.txt', 'ressource')
        self.exporter(ressources=['data.txt'])
        p = self.sortie/'data.txt'
        p.write_text('modification')
        with self.assertRaisesRegex(ErreurSecurite, 'OBJET_ALTERE'):
            self.sortie_programme()
        p.write_text('ressource')
        p = self.sortie/'_support_protege/execution.py'
        p.write_bytes(p.read_bytes()+b'\n# modification\n')
        with self.assertRaisesRegex(ErreurSecurite, 'OBJET_ALTERE'):
            self.sortie_programme()

    def test_capture_autorisee_reussit_limite_explicitement_mesuree(self):
        self.simple()
        self.exporter()
        captures = []
        origine = ProgrammeProtege.lire_fragment
        def capturer(lecteur, info):
            texte = origine(lecteur, info)
            captures.append(texte)
            return texte
        with patch.object(ProgrammeProtege, 'lire_fragment', capturer):
            self.assertEqual(self.sortie_programme(), '12\n')
        self.assertTrue(any('REGLE_METIER_FICTIVE_NON_PUBLIQUE' in t for t in captures))
        # Ne pas écrire le code capturé sur disque ni le confondre avec un échec AES.
        self.assertFalse((self.sortie/'capture.py').exists())

    def test_fonction_non_appelee_non_compilee(self):
        self.simple()
        self.exporter()
        with ouvrir(self.sortie, self.publique, self.coffre) as (moteur, paquet, config):
            import importlib
            module = importlib.import_module('calcul')
            self.assertEqual(module.A(True), 12)
            self.assertEqual([i['nom'] for i in moteur.trace['fonctions_chargees']], ['A', 'B'])

    def test_ressource_explicitement_requise_et_chemins_inchanges(self):
        self.fichier('principal.py', 'from pathlib import Path\nprint(Path(__file__).with_name("data.txt").read_text())\n')
        self.fichier('data.txt', 'contenu fictif')
        self.exporter(ressources=['data.txt'])
        self.assertEqual(self.sortie_programme(), 'contenu fictif\n')

    def test_fichiers_non_python_non_copies_par_defaut(self):
        self.simple()
        self.fichier('data.txt', 'une ressource non déclarée')
        self.exporter()
        self.assertFalse((self.sortie/'data.txt').exists())

    def test_refus_ressources_sensibles_ou_python_ou_traversantes(self):
        self.simple()
        self.fichier('instance/client.db', 'base')
        self.fichier('.env', 'secret')
        self.fichier('cle.key', 'secret')
        for nom in ('principal.py', 'instance/client.db', '.env', 'cle.key', '../ailleurs', '/tmp/ailleurs'):
            with self.subTest(nom=nom), self.assertRaises(ErreurSecurite):
                self.exporter(ressources=[nom])
        self.assertFalse(self.sortie.exists())
        self.assertEqual(self.coffre.cles, {})

    def test_refus_requirements_avec_url_ou_credential(self):
        self.simple()
        self.fichier('requirements.txt', 'https://utilisateur:secret@exemple.invalid/package.whl\n')
        with self.assertRaisesRegex(ErreurSecurite, 'RESSOURCE_INTERDITE'):
            self.exporter(ressources=['requirements.txt'])

    def test_controle_rejette_un_fichier_supplementaire(self):
        self.simple()
        self.exporter()
        (self.sortie/'source_oubliee.py').write_text('X=1')
        with self.assertRaisesRegex(ErreurSecurite, 'DISTRIBUTION_CONTENU_INTERDIT'):
            controler(self.sortie, self.publique, self.coffre)
        (self.sortie/'source_oubliee.py').unlink()
        (self.sortie/'tests').mkdir()
        with self.assertRaisesRegex(ErreurSecurite, 'DISTRIBUTION_CONTENU_INTERDIT'):
            controler(self.sortie, self.publique, self.coffre)

    def test_pas_de_repli_en_clair_si_non_pris_en_charge(self):
        self.fichier('principal.py', 'def f():\n    exec("print(1)")\nf()\n')
        with self.assertRaisesRegex(ErreurSecurite, 'SOURCE_NON_PROTEGEABLE'):
            self.exporter()
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.editeur.exists())
        self.assertEqual(self.coffre.cles, {})

    def test_source_non_executee_pendant_export(self):
        self.fichier('principal.py', 'raise RuntimeError("ne pas executer pendant export")\n')
        self.assertGreater(self.exporter()['composantes'], 0)

    def test_pas_ecrasement_sortie_ou_editeur(self):
        self.simple()
        for dossier in (self.sortie, self.editeur):
            dossier.mkdir()
            with self.assertRaisesRegex(ErreurSecurite, 'DESTINATION_EXISTANTE'):
                self.exporter()
            dossier.rmdir()
        self.assertEqual(self.coffre.cles, {})

    def test_editeur_dans_git_ou_source_interdit(self):
        self.simple()
        depot = self.base/'depot'
        depot.mkdir()
        (depot/'.git').mkdir()
        for dossier in (self.source/'editeur', depot/'editeur'):
            with self.subTest(dossier=dossier), self.assertRaisesRegex(ErreurSecurite, 'CLES_DANS_PROJET_INTERDITES'):
                exporter(self.source, self.sortie, dossier, 'principal', trousseau=self.coffre, cle_unique=True)

    def test_echec_trousseau_ne_publie_rien(self):
        self.simple()
        with patch.object(self.coffre, 'ajouter', side_effect=ErreurSecurite('TROUSSEAU_INTERACTION_REQUISE')):
            with self.assertRaisesRegex(ErreurSecurite, 'TROUSSEAU_INTERACTION_REQUISE'):
                self.exporter()
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.editeur.exists())

    def test_echec_publication_nettoie_sa_cle_et_son_editeur(self):
        self.simple()
        compteur = 0
        def publier_puis_echouer(a, b):
            nonlocal compteur
            compteur += 1
            if compteur == 2:
                raise OSError('échec simulé')
            return publier(a, b)
        with patch('eclatement.export_securise.publier', side_effect=publier_puis_echouer):
            with self.assertRaises(OSError):
                self.exporter()
        self.assertFalse(self.editeur.exists())
        self.assertFalse(self.sortie.exists())
        self.assertEqual(self.coffre.cles, {})

    def test_deux_exports_ont_identifiants_chiffres_et_cles_distincts(self):
        self.simple()
        self.exporter()
        second = self.base/'autre'
        autre_editeur = self.base/'autre-editeur'
        exporter(self.source, second, autre_editeur, 'principal', trousseau=self.coffre, cle_unique=True)
        a = json.loads((self.sortie/'.eclatement/index.json').read_text())
        b = json.loads((second/'.eclatement/index.json').read_text())
        self.assertNotEqual(a['paquet_id'], b['paquet_id'])
        self.assertFalse(set(a['objets']) & set(b['objets']))
        self.assertEqual(len(set(self.coffre.cles.values())), 2)

    def test_liens_symboliques_refuses(self):
        self.simple()
        creer_lien(self, self.source/'lien.py', 'calcul.py')
        with self.assertRaises(ErreurSecurite):
            self.exporter()

    def test_aucune_commande_debug_ou_shell_dans_export_flask(self):
        self.simple()
        with self.assertRaisesRegex(ErreurSecurite, 'COMMANDE_NON_AUTORISEE'):
            self.exporter(flask=True, commandes=['shell'])
        self.exporter(flask=True, commandes=['routes'])
        for arguments in (['shell'], ['--debug'], ['run', '--debug'], ['run', '--app=autre']):
            with self.subTest(arguments=arguments), self.assertRaisesRegex(ErreurSecurite, 'COMMANDE_NON_AUTORISEE'):
                executer(self.sortie, self.publique, arguments, self.coffre)

    def test_dependance_locale_exclue_refusee(self):
        self.fichier('principal.py', 'from tests.service import f\nprint(f())\n')
        self.fichier('tests/service.py', 'def f():\n    return 1\n')
        with self.assertRaisesRegex(ErreurSecurite, 'SOURCE_NON_PROTEGEABLE'):
            self.exporter()

    def test_nom_module_integre_refuse(self):
        self.simple()
        self.fichier('sys.py', 'x=1\n')
        with self.assertRaisesRegex(ErreurSecurite, 'SOURCE_NON_PROTEGEABLE'):
            self.exporter()

    def test_source_changee_annule_sans_inscrire_cle(self):
        self.simple()
        from eclatement.export_securise import _selection_python
        compteur = 0
        def observer(source, exclusions):
            nonlocal compteur
            compteur += 1
            if compteur == 2:
                (self.source/'calcul.py').write_text('changement=1\n')
            return _selection_python(source, exclusions)
        with patch('eclatement.export_securise._selection_python', side_effect=observer):
            with self.assertRaisesRegex(ErreurSecurite, 'SOURCE_NON_PROTEGEABLE'):
                self.exporter()
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.coffre.cles)

    def test_evaluer_retourne_limite_mesuree_sans_ecrire_capture(self):
        from outils.evaluer_distribution import evaluer
        resultat = evaluer(self.coffre)
        self.assertEqual(resultat['marqueurs_en_clair_sur_disque'], 0)
        self.assertTrue(resultat['capture_pendant_execution_autorisee']['marqueur_recupere'])
        self.assertTrue(resultat['lecture_complete_autorisee']['tous_lisibles'])
        self.assertEqual(self.coffre.cles, {})

    def test_syntaxe_python_invalide_refusee_sans_publication(self):
        self.fichier('principal.py', 'def f(:\n')
        with self.assertRaisesRegex(ErreurSecurite, 'SOURCE_NON_PROTEGEABLE'):
            self.exporter()
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.editeur.exists())
        self.assertFalse(self.coffre.cles)
