"""Construction simulée et vérification des manifestes ; aucune compilation dans unittest."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from eclatement.contrats import ErreurSecurite, octets_json
from eclatement.construction import verifier_job, commande_nuitka
from eclatement.distribution import manifeste_natif
from eclatement.multios import fabriquer_multios
from eclatement.plateformes import cible_locale, Cible
from tests.support_distribution import CoffreMemoire


class ConstructionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name).resolve();source=self.base/'source';source.mkdir()
        (source/'main.py').write_text('print(12)\n')
        self.cible=cible_locale()
        fabriquer_multios(source,self.base/'sorties',self.base/'editeur','main',[self.cible],trousseau=CoffreMemoire())
        self.job=self.base/'sorties'/self.cible.identifiant
        self.pub=self.base/'editeur'/self.cible.identifiant/'verification.pub'

    def test_job_authentifie_et_cible_locale(self):
        job,pub=verifier_job(self.job,self.pub)
        self.assertEqual(job['cible'],self.cible.document());self.assertEqual(len(pub),32)

    def test_fichier_altere_refuse_avant_compilation(self):
        (self.job/'application/lancer.py').write_text('raise RuntimeError("intrusion")\n')
        with self.assertRaisesRegex(ErreurSecurite,'OBJET_ALTERE'): verifier_job(self.job,self.pub)

    def test_fichier_ajoute_refuse(self):
        (self.job/'application/ajout.py').write_text('X=1')
        with self.assertRaisesRegex(ErreurSecurite,'DISTRIBUTION_CONTENU_INTERDIT'): verifier_job(self.job,self.pub)

    def test_job_modifie_refuse_sans_execution(self):
        p=self.job/'construction.json';p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ErreurSecurite,'SIGNATURE_INVALIDE'): verifier_job(self.job,self.pub)

    def test_autre_os_ne_produit_pas_un_faux_executable(self):
        autre=Cible('windows','x86_64') if self.cible.os!='windows' else Cible('linux','x86_64')
        with patch('eclatement.construction.cible_locale',return_value=autre):
            with self.assertRaisesRegex(ErreurSecurite,'ENVIRONNEMENT_CONSTRUCTION_ABSENT'): verifier_job(self.job,self.pub)

    def test_pas_de_shell_ni_de_telechargement_automatique(self):
        commande=commande_nuitka(self.job/'application/lancer.py',self.base/'build','application.bin')
        self.assertIn('--python-flag=isolated',commande)
        self.assertIn('--mode=standalone',commande)
        self.assertNotIn('--assume-yes-for-downloads',commande)
        self.assertNotIn('shell=True',' '.join(commande))

    def test_interpreteur_de_construction_garde_le_chemin_du_venv(self):
        import json,sys
        from eclatement.construction import python_construction
        python=self.base/'environnement/bin/python'
        infos={'python':list(sys.version_info[:2]),'os':sys.platform,'architecture':self.cible.architecture}
        from subprocess import CompletedProcess
        with patch('subprocess.run',return_value=CompletedProcess([],0,json.dumps(infos),'')) as appel:
            self.assertEqual(python_construction(python),str(python))
        self.assertEqual(appel.call_args.args[0][0],str(python))

    def test_manifeste_natif_lie_index_et_binaire(self):
        application=self.job/'application';exe=application/'application.bin';exe.write_bytes(b'binaire-fictif')
        signature=Ed25519PrivateKey.generate();publique=signature.public_key().public_bytes_raw()
        doc={'format':1,'index_sha256':hashlib.sha256((application/'.eclatement/index.json').read_bytes()).hexdigest(),
             'inventaire':{p.relative_to(application).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in application.rglob('*') if p.is_file() and not p.relative_to(application).as_posix().startswith('.eclatement/')},
             'cible':self.cible.document(),'compilation':'moteur_uniquement'}
        brut=octets_json(doc);(application/'natif.json').write_bytes(brut);(application/'natif.sig').write_bytes(signature.sign(brut))
        self.assertEqual(manifeste_natif(application,publique),doc)
        injection=application/'intrusion.py';injection.write_text('X=1')
        with self.assertRaisesRegex(ErreurSecurite,'DISTRIBUTION_CONTENU_INTERDIT'): manifeste_natif(application,publique)
        injection.unlink()
        exe.write_bytes(b'modifie')
        with self.assertRaisesRegex(ErreurSecurite,'OBJET_ALTERE'): manifeste_natif(application,publique)


class ImportsChiffresConstructionTests(unittest.TestCase):
    def test_imports_standard_et_tiers_embarques(self):
        import sys
        from eclatement.construction import dependances_construction
        options = dependances_construction(sys.executable, ['sqlite3', 'zoneinfo', 'cryptography', 'sys'])
        self.assertIn('--include-package=sqlite3', options)
        self.assertIn('--include-package=zoneinfo', options)
        self.assertIn('--include-package=cryptography', options)
        self.assertFalse(any(o.endswith('=sys') for o in options))

    def test_module_absent_refuse_avant_compilateur(self):
        import sys
        from eclatement.construction import dependances_construction
        with self.assertRaisesRegex(ErreurSecurite, 'DEPENDANCE_CONSTRUCTION_ABSENTE'):
            dependances_construction(sys.executable, ['_eclatement_module_inexistant_test_'])

    def test_nom_import_non_valide_refuse_sans_sous_processus(self):
        import sys
        from eclatement.construction import dependances_construction
        with patch('eclatement.construction.subprocess.run') as lancer:
            with self.assertRaisesRegex(ErreurSecurite, 'PAQUET_INVALIDE'):
                dependances_construction(sys.executable, ['--include-package=intrusion'])
            lancer.assert_not_called()

    def test_job_signe_contient_imports_standard_sans_module_local(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            source = base/'source'; source.mkdir()
            (source/'main.py').write_text('import sqlite3\nfrom zoneinfo import ZoneInfo\nimport local\n')
            (source/'local.py').write_text('VALEUR = 1\n')
            cible = cible_locale()
            fabriquer_multios(source, base/'sorties', base/'editeur', 'main', [cible], trousseau=CoffreMemoire())
            job, _ = verifier_job(base/'sorties'/cible.identifiant, base/'editeur'/cible.identifiant/'verification.pub')
            self.assertEqual(job['imports_externes'], ['sqlite3', 'zoneinfo'])
            self.assertEqual(job['imports_tiers'], [])

    def test_constructeur_transmet_les_imports_au_compilateur(self):
        import sys
        from subprocess import CompletedProcess
        from eclatement.construction import compiler_job
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            source = base/'source'; source.mkdir()
            (source/'main.py').write_text('import sqlite3\nfrom zoneinfo import ZoneInfo\n')
            cible = cible_locale()
            fabriquer_multios(source, base/'sorties', base/'editeur', 'main', [cible], trousseau=CoffreMemoire())
            job = base/'sorties'/cible.identifiant
            editeur = base/'editeur'/cible.identifiant
            executable = 'application.exe' if cible.os == 'windows' else 'application.bin'
            def compiler(commande, **kwargs):
                self.assertIn('--include-package=sqlite3', commande)
                self.assertIn('--include-package=zoneinfo', commande)
                sortie = Path(next(o.split('=', 1)[1] for o in commande if o.startswith('--output-dir=')))/'lancer.dist'
                sortie.mkdir(parents=True)
                (sortie/executable).write_bytes(b'binaire simule')
                return CompletedProcess(commande, 0)
            with patch('eclatement.construction.python_construction', return_value=sys.executable), patch('eclatement.construction.subprocess.run', side_effect=[CompletedProcess([], 0, '{"sqlite3":"package","zoneinfo":"package"}'),]) as sonde:
                # La sonde réelle est vérifiée séparément ; le compilateur C est simulé.
                sonde.side_effect = lambda commande, **kw: CompletedProcess(commande, 0, '{"sqlite3":"package","zoneinfo":"package"}') if '-I' in commande else compiler(commande, **kw)
                compiler_job(job, base/'natif', editeur/'verification.pub', editeur/'signature.key', base/'build.log')
            notice = (base/'natif/README_UTILISATION.md').read_text()
            self.assertIn('bibliothèques nécessaires sont embarqués', notice)
            self.assertNotIn('Installer les dépendances de l’application', notice)
