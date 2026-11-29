"""Le contrôle porte aussi sur les fichiers forcés dans Git et sur l'index réel."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

CHEMIN = Path(__file__).resolve().parents[1] / 'outils/verifier_publication.py'
SPEC = importlib.util.spec_from_file_location('verifier_publication', CHEMIN)
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.racine = Path(self.temp.name).resolve()
        self.git('init', '-q')

    def git(self, *arguments):
        return subprocess.check_output(['git', '-C', str(self.racine), *arguments], stderr=subprocess.DEVNULL)

    def ecrire(self, nom, texte):
        p = self.racine / nom
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(texte)

    def test_sources_normales_sans_secret(self):
        self.ecrire('principal.py', 'print("bonjour")\n')
        self.assertTrue(AUDIT.verifier(self.racine)['succes'])

    def test_fichier_ignore_mais_force_dans_git_refuse(self):
        self.ecrire('.gitignore', '.env\n')
        self.ecrire('.env', 'VALEUR=fictive\n')
        self.git('add', '-f', '.env')
        r = AUDIT.verifier(self.racine)
        self.assertFalse(r['succes'])
        self.assertIn('.env', [p['fichier'] for p in r['signalements']])

    def test_index_audite_meme_si_fichier_local_corrige(self):
        valeur = 'ghp_' + 'X' * 36  # Jeton fictif, jamais envoyé à GitHub.
        self.ecrire('config.txt', valeur)
        self.git('add', 'config.txt')
        self.ecrire('config.txt', 'contenu corrigé')
        self.assertTrue(AUDIT.verifier(self.racine)['succes'])
        r = AUDIT.verifier(self.racine, index=True)
        self.assertFalse(r['succes'])
        self.assertNotIn(valeur, json.dumps(r))

    def test_cle_privee_dans_fichier_ordinaire_refusee(self):
        p, _ = AUDIT.examiner('notes.txt', ('-----BEGIN ' + 'PRIVATE KEY-----').encode())
        self.assertIn('cle_privee', [x['categorie'] for x in p])

    def test_exception_fictive_limitee_au_test_concerne(self):
        url = ('https://' + 'utilisateur:secret' + '@exemple.invalid/package.whl').encode()
        autorises, fictifs = AUDIT.examiner('tests/test_export_securise.py', repr(url.decode()).encode())
        self.assertEqual(autorises, [])
        self.assertGreaterEqual(fictifs, 1)
        refuses, _ = AUDIT.examiner('notes.txt', url)
        self.assertTrue(refuses)

    def test_rapport_local_et_base_ne_sont_pas_publics(self):
        for nom in ['docs/resultats_exemple.json', 'exemples/orchestration/rapport_mesure.json', 'client.sqlite3', 'instance/session.key']:
            with self.subTest(nom=nom):
                p, _ = AUDIT.examiner(nom, b'{}')
                self.assertIn('fichier_hors_perimetre', [x['categorie'] for x in p])

    def test_constante_sensible_refusee_sans_valeur_dans_rapport(self):
        texte = ('SECRET_KEY = ' + repr('VALEUR_FICTIVE_DE_TEST')).encode()
        p, _ = AUDIT.examiner('config.py', texte)
        self.assertIn('constante_sensible_a_revoir', [x['categorie'] for x in p])
        self.assertNotIn('VALEUR_FICTIVE_DE_TEST', json.dumps(p))

    def test_un_sous_dossier_ne_peut_pas_masquer_racine(self):
        sous = self.racine / 'sources'; sous.mkdir()
        with self.assertRaises(ValueError):
            AUDIT.verifier(sous)
