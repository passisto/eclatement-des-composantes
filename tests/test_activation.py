"""Régressions pour applications à callbacks et imports différés."""
from concurrent.futures import ThreadPoolExecutor
import importlib
import importlib.resources
import pkgutil
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from eclatement.execution import ExecutionError, Moteur
from eclatement.extraction import extraire_projet
from outils.preparer_application_flask import preparer


class ActivationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='activation-fragments-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.source = self.base/'source'
        self.source.mkdir()
        self.sortie = self.base/'resultat'

    def construire(self, fichiers):
        for nom, texte in fichiers.items():
            p = self.source/nom
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(texte)
        extraire_projet(self.source, self.sortie)
        for nom in fichiers:
            if not nom.endswith('.py'):
                p = self.sortie/nom
                p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(self.source/nom, p)
        shutil.rmtree(self.source)
        return Moteur(self.sortie)

    def test_origine_spec_et_fichier_au_niveau_des_ressources(self):
        moteur = self.construire({'paquet/__init__.py':'def f():\n return 3\n', 'paquet/data.txt':'contenu'})
        with moteur.activer():
            module = importlib.import_module('paquet')
            attendu = self.sortie.resolve()/'paquet/__init__.py'
            self.assertEqual(module.__spec__.origin, str(attendu))
            self.assertEqual(module.__file__, str(attendu))
            self.assertFalse(attendu.exists())
            self.assertEqual(module.f(), 3)

    def test_ressources_importlib_pkgutil_et_fichier(self):
        moteur = self.construire({'paquet/__init__.py':'from pathlib import Path\ndef f():\n return Path(__file__).with_name("data.txt").read_text()\n', 'paquet/data.txt':'ressource'})
        with moteur.activer():
            module = importlib.import_module('paquet')
            self.assertEqual(module.f(), 'ressource')
            self.assertEqual(importlib.resources.files(module).joinpath('data.txt').read_text(), 'ressource')
            self.assertEqual(pkgutil.get_data('paquet','data.txt'), b'ressource')

    def test_import_differe_dans_callback_tardif(self):
        moteur = self.construire({'paquet/__init__.py':'def fabriquer():\n def callback():\n  from .outils import f\n  return f()\n return callback\n', 'paquet/outils.py':'def f():\n return 42\n'})
        with moteur.activer():
            module = importlib.import_module('paquet')
            callback = module.fabriquer()
            self.assertNotIn('paquet.outils', sys.modules)
            self.assertEqual(callback(), 42)
            self.assertIn('paquet.outils', sys.modules)

    def test_compilation_unique_pour_appels_concurrents(self):
        moteur = self.construire({'paquet/__init__.py':'def calcul(x):\n return x*x\n'})
        with moteur.activer():
            module = importlib.import_module('paquet')
            with ThreadPoolExecutor(max_workers=8) as pool:
                self.assertEqual(list(pool.map(module.calcul, range(80))), [x*x for x in range(80)])
            self.assertEqual(len(moteur.cache_codes), 1)
            self.assertEqual(len(moteur.trace['fonctions_chargees']), 1)

    def test_restauration_apres_exception(self):
        moteur = self.construire({'paquet/__init__.py':'X = 1\n'})
        ancien = type(sys)('paquet')
        avant = sys.modules.get('paquet')
        sys.modules['paquet'] = ancien
        meta, chemins = list(sys.meta_path), list(sys.path)
        try:
            with self.assertRaises(RuntimeError):
                with moteur.activer():
                    self.assertIsNot(importlib.import_module('paquet'), ancien)
                    raise RuntimeError('test')
            self.assertIs(sys.modules['paquet'], ancien)
            self.assertEqual(sys.meta_path, meta)
            self.assertEqual(sys.path, chemins)
            with moteur.activer():
                self.assertEqual(importlib.import_module('paquet').X, 1)
        finally:
            if avant is None:
                sys.modules.pop('paquet', None)
            else:
                sys.modules['paquet'] = avant

    def test_activations_simultanees_refusees(self):
        moteur = self.construire({'paquet/__init__.py':'X = 1\n'})
        with moteur.activer():
            with self.assertRaises(ExecutionError):
                with moteur.activer():
                    pass
            self.assertEqual(importlib.import_module('paquet').X, 1)

    def test_ressources_et_modules_exterieurs_refuses(self):
        moteur = self.construire({'paquet/__init__.py':'X = 1\n'})
        with self.assertRaises(OSError):
            moteur.get_data(str(self.base/'interdit'))
        moteur.modules['paquet']['source'] = '../interdit.py'
        with self.assertRaises(ExecutionError):
            moteur.get_filename('paquet')

    def test_lanceurs_autonomes_sans_source_metier_reconstituee(self):
        self.construire({'paquet/__init__.py':'def f():\n return 1\n'})
        chemins = preparer(self.sortie, 'paquet')
        self.assertEqual(len(chemins), 3)
        self.assertTrue((self.sortie/'_moteur_eclate/execution.py').is_file())
        self.assertFalse((self.sortie/'paquet/__init__.py').exists())
        for nom in ('lancer_application.py','tester_application.py'):
            compile((self.sortie/nom).read_text(), nom, 'exec')
        self.assertNotIn(str(Path(__file__).resolve().parents[1]), (self.sortie/'lancer_application.py').read_text())

    def test_preparation_sans_ecrasement(self):
        self.construire({'paquet/__init__.py':'X = 1\n'})
        (self.sortie/'lancer_application.py').write_text('a conserver')
        with self.assertRaises(FileExistsError):
            preparer(self.sortie, 'paquet')
        self.assertEqual((self.sortie/'lancer_application.py').read_text(), 'a conserver')
        self.assertFalse((self.sortie/'_moteur_eclate').exists())

    def test_module_absent_refuse(self):
        self.construire({'paquet/__init__.py':'X = 1\n'})
        with self.assertRaises(ValueError):
            preparer(self.sortie, 'absent')
        self.assertFalse((self.sortie/'_moteur_eclate').exists())
