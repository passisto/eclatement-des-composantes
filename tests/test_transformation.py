"""Tests de l'export complet, exclusivement sur des programmes fictifs temporaires."""

from tests.support_plateformes import assert_prive, creer_lien

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from eclatement.contrats import ErreurSecurite
from eclatement.programme_protege import ProgrammeProtege
from eclatement.publication import publier
from eclatement.transformation import TransformationError, transformer


class TransformationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='test-export-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.source = self.base/'source'
        self.source.mkdir()
        self.sortie = self.base/'logiciel'
        self.cles = self.base/'logiciel.cles'

    def ecrire(self, relatif, texte):
        chemin = self.source/relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(texte, encoding='utf-8')
        return chemin

    def convertir(self, **options):
        return transformer(self.source, self.sortie, **options)

    def lancer(self, racine=None, script='principal.py', args=(), helper=False, env=None):
        racine = racine or self.sortie
        commande = [sys.executable, '-B']
        commande += ['lancer_eclate.py', '--script', script, '--'] if helper else [script]
        environnement = os.environ.copy()
        environnement.pop('PYTHONPATH', None)
        environnement.pop('ECLATEMENT_CLES', None)
        environnement.update(env or {})
        return subprocess.run([*commande, *args], cwd=racine, env=environnement,
                              text=True, capture_output=True, timeout=20)

    def egal(self, original, transforme):
        self.assertEqual((transforme.returncode, transforme.stdout),
                         (original.returncode, original.stdout), transforme.stderr)

    def ouvrir(self):
        paquet = ProgrammeProtege(self.sortie, (self.cles/'chiffrement.key').read_bytes(),
                                 (self.cles/'verification.pub').read_bytes())
        self.addCleanup(paquet.fermer)
        return paquet

    def simple(self):
        self.ecrire('principal.py', 'from calcul import valeur\nprint(valeur(4))\n')
        self.ecrire('calcul.py', 'def valeur(x):\n    return x * 3\n')

    def test_cli_autonome_arguments_ressources_et_effets(self):
        self.ecrire('principal.py', "from pathlib import Path\nimport sys\nfrom calcul import valeur\np = Path(__file__).with_name('data.txt')\nprint(valeur(int(sys.argv[1])), p.read_text())\nPath('resultat.txt').write_text('fait')\n")
        self.ecrire('calcul.py', 'def valeur(x):\n    return x * 3\n')
        self.ecrire('data.txt', 'ressource')
        binaire = self.source/'image.bin'
        binaire.write_bytes(bytes(range(256)))
        original = self.lancer(self.source, args=('7',))
        (self.source/'resultat.txt').unlink()
        rapport = self.convertir()
        self.assertEqual(rapport['modules_eclates'], 2)
        self.egal(original, self.lancer(args=('7',)))
        self.assertEqual((self.sortie/'image.bin').read_bytes(), binaire.read_bytes())
        self.assertEqual((self.sortie/'resultat.txt').read_text(), 'fait')
        self.assertFalse((self.source/'resultat.txt').exists())
        self.egal(original, self.lancer(args=('7',), helper=True))

    def test_melange_generateur_entier_et_fonction_eclatee(self):
        self.ecrire('principal.py', 'from flux import nombres\nfrom calcul import double\nprint([double(x) for x in nombres()])\n')
        self.ecrire('calcul.py', 'def double(x):\n    return 2*x\n')
        original = self.ecrire('flux.py', 'def nombres():\n    yield from range(4)\n').read_bytes()
        rapport = self.convertir()
        self.assertEqual((rapport['modules_eclates'], rapport['modules_conserves']), (2, 1))
        self.assertEqual((self.sortie/'flux.py').read_bytes(), original)
        self.egal(self.lancer(self.source), self.lancer())

    def test_classe_heritage_fermeture_et_appels_imbriques(self):
        self.ecrire('principal.py', 'from modele import creer\nprint(creer(4).calculer(3))\n')
        self.ecrire('modele.py', '''class Base:
    def calculer(self, x):
        return x + 1
class Enfant(Base):
    def calculer(self, x):
        return super().calculer(x) * self.facteur

def creer(n):
    def interne():
        obj = Enfant()
        obj.facteur = n
        return obj
    return interne()
''')
        self.convertir()
        self.egal(self.lancer(self.source), self.lancer())

    def test_paquet_imports_relatifs_et_module_main(self):
        self.ecrire('paquet/__init__.py', 'ETIQUETTE = "ok"\n')
        self.ecrire('paquet/service.py', 'from . import ETIQUETTE\ndef valeur():\n    return ETIQUETTE\n')
        self.ecrire('paquet/__main__.py', 'from .service import valeur\nprint(valeur())\n')
        self.convertir()
        r = subprocess.run([sys.executable, '-B', '-m', 'paquet'], cwd=self.sortie, capture_output=True, text=True, timeout=20)
        self.assertEqual((r.returncode, r.stdout), (0, 'ok\n'), r.stderr)

    def test_script_dans_sous_dossier(self):
        self.ecrire('scripts/principal.py', 'from outil import f\nprint(f())\n')
        self.ecrire('scripts/outil.py', 'def f():\n    return 42\n')
        self.convertir()
        self.egal(self.lancer(self.source, 'scripts/principal.py'), self.lancer(script='scripts/principal.py'))
        self.assertEqual(self.lancer(script='scripts/principal.py', helper=True).stdout, '42\n')

    def test_async_propage_la_conservation_aux_modules_lies(self):
        self.ecrire('principal.py', 'import asyncio\nfrom outil import f\nasync def main():\n    print(f())\nasyncio.run(main())\n')
        self.ecrire('outil.py', 'def f():\n    return 9\n')
        self.ecrire('independant.py', 'def g():\n    return 10\n')
        rapport = self.convertir()
        self.assertEqual(rapport['modules']['outil.py']['mode'], 'conserve')
        self.assertEqual(rapport['modules']['independant.py']['mode'], 'eclate')
        self.egal(self.lancer(self.source), self.lancer(helper=True))

    def test_threads_conservent_le_groupe(self):
        self.ecrire('principal.py', 'import threading\nfrom outil import f\nt = threading.Thread(target=f)\nt.start()\nt.join()\n')
        self.ecrire('outil.py', 'def f():\n    print("thread")\n')
        rapport = self.convertir()
        self.assertEqual(rapport['modules_eclates'], 0)
        self.egal(self.lancer(self.source), self.lancer(helper=True))

    def test_conservation_explicite_et_propagation(self):
        self.simple()
        rapport = self.convertir(conserver=['calcul.py'])
        self.assertEqual(rapport['modules_eclates'], 0)
        self.assertEqual((self.sortie/'principal.py').read_bytes(), (self.source/'principal.py').read_bytes())
        self.egal(self.lancer(self.source), self.lancer(helper=True))

    def test_code_dynamique_conserve_tout(self):
        self.ecrire('principal.py', 'print(eval("2 + 3"))\n')
        self.ecrire('autre.py', 'x = 4\n')
        self.assertEqual(self.convertir()['modules_eclates'], 0)
        self.egal(self.lancer(self.source), self.lancer(helper=True))

    def test_module_vide(self):
        self.ecrire('principal.py', '')
        self.assertEqual(self.convertir()['composantes'], 0)
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_conversion_n_execute_pas_le_programme(self):
        self.ecrire('principal.py', 'raise RuntimeError("ne pas executer")\n')
        self.assertEqual(self.convertir()['modules_eclates'], 1)

    def test_source_supprimee_export_autonome_et_deplacement(self):
        self.simple()
        self.convertir()
        shutil.rmtree(self.source)
        copie = self.base/'copie'
        shutil.copytree(self.sortie, copie)
        r = self.lancer(copie, env={'ECLATEMENT_CLES': str(self.cles)})
        self.assertEqual((r.returncode, r.stdout), (0, '12\n'), r.stderr)

    def test_graphe_et_fragments_ne_sont_pas_en_clair(self):
        self.ecrire('principal.py', 'def metier_confidentiel():\n    return "contenu-confidentiel-unique"\nprint(metier_confidentiel())\n')
        self.convertir()
        for chemin in self.sortie.rglob('*'):
            if chemin.is_file():
                self.assertNotIn(b'contenu-confidentiel-unique', chemin.read_bytes(), str(chemin))
        paquet = self.ouvrir()
        self.assertTrue(paquet.lire_description()['composantes'])
        self.assertEqual(paquet.fragments_dechiffres, [])
        assert_prive(self, self.cles, 0o700)
        assert_prive(self, self.cles/'chiffrement.key', 0o600)

    def test_cles_absentes_refuse_avant_code_metier(self):
        self.simple()
        self.convertir()
        shutil.rmtree(self.cles)
        r = self.lancer(helper=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, '')

    def test_alteration_cipher_inutilise_refuse(self):
        self.simple()
        self.convertir()
        p = next((self.sortie/'.eclatement/objets').iterdir())
        p.write_bytes(p.read_bytes()[:-1]+bytes([p.read_bytes()[-1]^1]))
        r = self.lancer(helper=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('OBJET_ALTERE', r.stderr)
        self.assertEqual(r.stdout, '')

    def test_signature_modifiee_refuse(self):
        self.simple()
        self.convertir()
        (self.sortie/'.eclatement/signature.bin').write_bytes(b'0'*64)
        with self.assertRaisesRegex(ErreurSecurite, 'SIGNATURE_INVALIDE'):
            self.ouvrir()

    def test_mauvaise_cle_aes_refuse(self):
        self.simple()
        self.convertir()
        with self.assertRaisesRegex(ErreurSecurite, 'DECHIFFREMENT_REFUSE'):
            ProgrammeProtege(self.sortie, b'0'*32, (self.cles/'verification.pub').read_bytes())

    def test_module_conserve_modifie_refuse_par_lanceur(self):
        self.ecrire('principal.py', 'print(eval("1 + 2"))\n')
        self.convertir()
        (self.sortie/'principal.py').write_text('print("intrusion")\n')
        r = self.lancer(helper=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('OBJET_ALTERE', r.stderr)
        self.assertEqual(r.stdout, '')

    def test_rapport_modifie_refuse(self):
        self.simple()
        self.convertir()
        (self.sortie/'rapport_transformation.json').write_text('{}')
        self.assertIn('OBJET_ALTERE', self.lancer(helper=True).stderr)

    def test_donnees_applicatives_modifiables(self):
        self.ecrire('principal.py', 'from pathlib import Path\nprint(Path("data.txt").read_text())\n')
        self.ecrire('data.txt', 'avant')
        self.convertir()
        (self.sortie/'data.txt').write_text('apres')
        r = self.lancer()
        self.assertEqual((r.returncode, r.stdout), (0, 'apres\n'), r.stderr)

    def test_permissions_shebang_et_lien_de_donnees(self):
        principal = self.ecrire('principal.py', '#!/usr/bin/env python3\nprint("ok")\n')
        principal.chmod(0o755)
        self.ecrire('data.txt', 'contenu')
        creer_lien(self, self.source/'lien.txt', 'data.txt')
        self.convertir()
        if __import__('os').name != 'nt':
            self.assertEqual((self.sortie/'principal.py').stat().st_mode & 0o777, 0o755)
        self.assertTrue((self.sortie/'principal.py').read_bytes().startswith(b'#!/'))
        self.assertEqual(os.readlink(self.sortie/'lien.txt'), 'data.txt')

    def test_exclusions_techniques_et_fichiers_non_python_intacts(self):
        self.simple()
        self.ecrire('.git/config', 'ne pas copier')
        self.ecrire('.venv/a.py', 'ne pas analyser')
        self.ecrire('__pycache__/a.pyc', 'ne pas copier')
        self.ecrire('.configuration', 'a=1')
        self.ecrire('requirements.txt', 'exemple==1.0\n')
        rapport = self.convertir()
        self.assertIn('.venv/', rapport['exclusions_techniques'])
        self.assertFalse((self.sortie/'.git').exists())
        self.assertEqual((self.sortie/'.configuration').read_bytes(), b'a=1')
        self.assertEqual((self.sortie/'requirements.txt').read_bytes(), b'exemple==1.0\n')

    def test_refuse_ecrasement_sortie_meme_vide(self):
        self.simple()
        self.sortie.mkdir()
        with self.assertRaises(TransformationError):
            self.convertir()
        self.assertFalse(self.cles.exists())

    def test_refuse_cles_existantes(self):
        self.simple()
        self.cles.mkdir()
        (self.cles/'garder').write_text('important')
        with self.assertRaises(TransformationError):
            self.convertir()
        self.assertEqual((self.cles/'garder').read_text(), 'important')
        self.assertFalse(self.sortie.exists())

    def test_refuse_sortie_dans_source(self):
        self.simple()
        with self.assertRaises(TransformationError):
            transformer(self.source, self.source/'sortie')

    def test_refuse_cles_dans_source_ou_git(self):
        self.simple()
        for cles in [self.source/'cles', self.sortie/'cles']:
            with self.subTest(cles=cles), self.assertRaises(TransformationError):
                self.convertir(cles=cles)
        depot = self.base/'depot'
        depot.mkdir()
        (depot/'.git').mkdir()
        with self.assertRaises(TransformationError):
            self.convertir(cles=depot/'cles')

    def test_refuse_noms_reserves_et_absence_python(self):
        self.ecrire('data.txt', 'seulement des donnees')
        with self.assertRaises(TransformationError):
            self.convertir()
        self.simple()
        self.ecrire('lancer_eclate.py', '')
        with self.assertRaises(TransformationError):
            self.convertir()

    def test_refuse_motif_sans_correspondance(self):
        self.simple()
        with self.assertRaises(TransformationError):
            self.convertir(conserver=['absent.py'])

    def test_refuse_lien_python_et_dossier(self):
        self.simple()
        creer_lien(self, self.source/'lien.py', 'calcul.py')
        with self.assertRaises(TransformationError):
            self.convertir()
        (self.source/'lien.py').unlink()
        creer_lien(self, self.source/'lien-dossier', self.base, target_is_directory=True)
        with self.assertRaises(TransformationError):
            self.convertir()

    def test_publication_exclusive_preserve_dossier_vide(self):
        preparation = self.base/'preparation'
        preparation.mkdir()
        (preparation/'garder').write_text('intact')
        self.sortie.mkdir()
        with self.assertRaises(OSError):
            publier(preparation, self.sortie)
        self.assertTrue((preparation/'garder').is_file())
        self.assertEqual(list(self.sortie.iterdir()), [])

    def test_source_changee_annule_export_et_cles(self):
        self.simple()
        from eclatement.transformation import inventorier
        nombre = 0
        def perturber(source):
            nonlocal nombre
            nombre += 1
            if nombre == 2:
                (self.source/'calcul.py').write_text('changement = 1\n')
            return inventorier(source)
        with patch('eclatement.transformation.inventorier', side_effect=perturber):
            with self.assertRaises(TransformationError):
                self.convertir()
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.cles.exists())

    def test_echec_publication_nettoie_uniquement_ses_cles(self):
        self.simple()
        compteur = 0
        def publier_avec_echec(a, b):
            nonlocal compteur
            compteur += 1
            if compteur == 2:
                raise OSError('echec simule')
            return publier(a, b)
        with patch('eclatement.transformation.publier', side_effect=publier_avec_echec):
            with self.assertRaises(OSError):
                self.convertir()
        self.assertFalse(self.sortie.exists())
        self.assertFalse(self.cles.exists())

    def test_commande_transformer(self):
        self.simple()
        r = subprocess.run([sys.executable, '-B', '-m', 'eclatement', 'transformer', str(self.source), str(self.sortie)], capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Modules éclatés : 2', r.stdout)
        self.assertEqual(self.lancer().stdout, '12\n')

    def test_branche_non_appelee_non_reconstituee(self):
        self.ecrire('principal.py', 'from traitements import A\nprint(A(True))\n')
        self.ecrire('traitements.py', 'def A(x):\n    if x:\n        return B()\n    return C()\ndef B():\n    return 10\ndef C():\n    return 20\n')
        self.convertir()
        controle = '''import json, runpy, sys
runpy.run_path('principal.py', run_name='__main__')
runtime = next(m for n,m in sys.modules.items() if n.startswith('_eclatement_support_') and n.endswith('.runtime_export'))
etat = next(iter(runtime._ETATS.values()))
print(json.dumps([i['nom'] for i in etat.moteur.trace['fonctions_chargees']]))
'''
        r = subprocess.run([sys.executable, '-B', '-c', controle], cwd=self.sortie,
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.splitlines()[-1]), ['A', 'B'])

    def test_erreurs_metier_gerees_et_code_de_sortie(self):
        self.ecrire('principal.py', 'import sys\ndef f():\n    raise ValueError("erreur metier")\ntry:\n    f()\nexcept ValueError as erreur:\n    print(erreur)\n    sys.exit(3)\n')
        self.convertir()
        self.egal(self.lancer(self.source), self.lancer())

    def test_lien_de_code_meme_interne_refuse(self):
        self.ecrire('principal.py', 'print(eval("1"))\n')
        self.convertir()
        original = (self.sortie/'principal.py').read_bytes()
        (self.sortie/'copie.txt').write_bytes(original)
        (self.sortie/'principal.py').unlink()
        creer_lien(self, self.sortie/'principal.py', 'copie.txt')
        with self.assertRaisesRegex(ErreurSecurite, 'OBJET_ALTERE'):
            self.ouvrir()

    def test_fichier_special_refuse(self):
        self.simple()
        os.mkfifo(self.source/'tube')
        with self.assertRaises(TransformationError):
            self.convertir()

    def test_lanceur_module_conserve_et_arguments(self):
        self.ecrire('paquet/__init__.py', '')
        self.ecrire('paquet/__main__.py', 'import sys\nprint(eval("2+3"), sys.argv[1:])\n')
        self.assertEqual(self.convertir()['modules_eclates'], 0)
        r = subprocess.run([sys.executable, '-B', 'lancer_eclate.py', '--module', 'paquet', '--', '--option'],
                           cwd=self.sortie, capture_output=True, text=True, timeout=20)
        self.assertEqual((r.returncode, r.stdout), (0, "5 ['--option']\n"), r.stderr)

    def test_lanceur_module_eclate(self):
        self.ecrire('paquet/__init__.py', 'N = 8\n')
        self.ecrire('paquet/__main__.py', 'from . import N\nprint(N)\n')
        self.convertir()
        r = subprocess.run([sys.executable, '-B', 'lancer_eclate.py', '--module', 'paquet'],
                           cwd=self.sortie, capture_output=True, text=True, timeout=20)
        self.assertEqual((r.returncode, r.stdout), (0, '8\n'), r.stderr)

    def test_exemple_mixte_complet_avec_et_sans_remise(self):
        exemple = Path(__file__).resolve().parents[1]/'exemples/logiciel_mixte'
        shutil.copytree(exemple, self.source, dirs_exist_ok=True)
        rapport = self.convertir()
        self.assertEqual((rapport['modules_eclates'], rapport['modules_conserves']), (2, 1))
        for args in [(), ('--remise',)]:
            with self.subTest(args=args):
                self.egal(self.lancer(self.source, args=args), self.lancer(args=args, helper=True))
