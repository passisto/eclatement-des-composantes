"""Diagnostics, accords par cible et sorties séparées, sans exécuter les sources."""
import json
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from eclatement.compatibilite import analyser_compatibilite
from eclatement.contrats import ErreurSecurite
from eclatement.multios import fabriquer_multios, AvertissementsAValider
from eclatement.plateformes import Cible, lire_cible
from eclatement.runtime_securise import ouvrir
from tests.support_distribution import CoffreMemoire


class MultiOSTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='test-multios-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.source = self.base/'source'; self.source.mkdir()
        self.sortie, self.editeur = self.base/'sorties', self.base/'editeur'
        self.coffre = CoffreMemoire()
        self.cibles = [Cible('macos','arm64'), Cible('windows','x86_64'), Cible('linux','x86_64')]

    def fichier(self, code, nom='main.py'):
        p = self.source/nom; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(code)

    def analyse(self, code, os='windows'):
        self.fichier(code)
        return analyser_compatibilite(self.source, [lire_cible(os)])['cibles'][0]

    def codes(self, diagnostic):
        return {p['code'] for p in diagnostic['diagnostic'] if p['niveau']=='avertissement'}

    def fabriquer(self, validations=(), **options):
        return fabriquer_multios(self.source, self.sortie, self.editeur, 'main', self.cibles,
                                 validations=validations, trousseau=self.coffre, **options)

    def test_os_et_architectures_explicites(self):
        self.assertEqual(lire_cible('windows'), Cible('windows','x86_64'))
        self.assertEqual(lire_cible('linux:arm64'), Cible('linux','arm64'))
        self.assertEqual(lire_cible('macos'), Cible('macos','arm64'))
        for texte in ('android','linux:mips','windows:a:b','../linux'):
            with self.assertRaisesRegex(ErreurSecurite,'CIBLE_INVALIDE'): lire_cible(texte)

    def test_module_windows_sur_linux_et_macos(self):
        for os in ('macos','linux'):
            self.assertIn('MODULE_OS_INCOMPATIBLE', self.codes(self.analyse('import winreg\n',os)))

    def test_module_unix_sur_windows(self):
        d=self.analyse('import fcntl\n')
        self.assertIn('MODULE_OS_INCOMPATIBLE',self.codes(d))
        self.assertEqual(d['diagnostic'][0]['ligne'],1)

    def test_module_macos_sur_windows_et_linux(self):
        for os in ('windows','linux'):
            self.assertIn('MODULE_OS_INCOMPATIBLE', self.codes(self.analyse('import AppKit\n',os)))

    def test_commande_linux_sur_windows_et_macos(self):
        for os in ('windows','macos'):
            self.assertIn('COMMANDE_OS_INCOMPATIBLE',self.codes(self.analyse('import os\nos.system("systemctl status fictif")\n',os)))

    def test_gardes_sys_platform_alias_et_elif(self):
        code='import sys as s\nif s.platform == "win32":\n import winreg\nelif s.platform == "darwin":\n import AppKit\nelse:\n import fcntl\n'
        for os in ('windows','macos','linux'):
            self.assertFalse(self.codes(self.analyse(code,os)))

    def test_gardes_os_name_et_platform_system(self):
        for code in ('from os import name as n\nif n != "nt":\n import fcntl\n',
                     'import platform as p\nif p.system() == "Windows":\n import winreg\n'):
            for os in ('windows','macos','linux'):
                self.assertFalse(self.codes(self.analyse(code,os)))

    def test_startswith_et_combinaisons(self):
        code='import sys\nif sys.platform.startswith("linux") or sys.platform == "darwin":\n import fcntl\nelse:\n import winreg\n'
        for os in ('windows','macos','linux'):
            self.assertFalse(self.codes(self.analyse(code,os)))

    def test_condition_inconnue_analyse_deux_branches(self):
        d=self.analyse('if choix_inconnu:\n import winreg\nelse:\n import fcntl\n')
        self.assertIn('MODULE_OS_INCOMPATIBLE',self.codes(d))

    def test_import_facultatif_et_typage(self):
        code='from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n import AppKit\ntry:\n import fcntl\nexcept ImportError:\n import winreg\n'
        self.assertFalse(self.codes(self.analyse(code)))

    def test_module_local_non_confondu_avec_dependance_externe(self):
        self.fichier('X=1\n','winreg.py')
        self.assertFalse(self.codes(self.analyse('import winreg\n','linux')))

    def test_dependance_tierce_et_requirements_non_certifies(self):
        self.fichier('flask==3.1.3\n','requirements.txt')
        d=self.analyse('import flask\n')
        self.assertIn('DEPENDANCE_A_VERIFIER',self.codes(d))
        self.assertIn('DEPENDANCES_CIBLE_NON_TESTEES',self.codes(d))
        self.assertFalse(d['compatibilite_certifiee'])

    def test_source_jamais_executee(self):
        sentinelle=self.base/'NE_DOIT_PAS_EXISTER'
        self.analyse(f'from pathlib import Path\nPath({str(sentinelle)!r}).write_text("interdit")\nraise RuntimeError("interdit")\n')
        self.assertFalse(sentinelle.exists())

    def test_chemin_absolu_detecte_sans_divulguer_valeur(self):
        d=self.analyse('CHEMIN="/home/utilisateur-personnel/fichier"\n')
        self.assertIn('CHEMIN_OS_A_ADAPTER',self.codes(d))
        self.assertNotIn('utilisateur-personnel',json.dumps(d))

    def test_import_et_commande_dynamiques_a_verifier(self):
        d=self.analyse('import importlib,subprocess\nimportlib.import_module(nom)\nsubprocess.run(commande)\n')
        self.assertTrue({'IMPORT_DYNAMIQUE','COMMANDE_DYNAMIQUE'} <= self.codes(d))

    def test_nom_reserve_windows(self):
        from eclatement.compatibilite import nom_windows_invalide
        self.assertTrue(nom_windows_invalide('CON.py'))
        self.assertFalse(nom_windows_invalide('main.py'))

    def test_garde_linux_explicite_declenche_avertissement_autres_os(self):
        code='import sys\nif not sys.platform.startswith("linux"):\n    raise RuntimeError("Linux requis")\n'
        self.assertIn('PLATEFORME_REFUSEE_PAR_SOURCE',self.codes(self.analyse(code,'windows')))
        self.assertIn('PLATEFORME_REFUSEE_PAR_SOURCE',self.codes(self.analyse(code,'macos')))
        self.assertFalse(self.codes(self.analyse(code,'linux')))

    def test_syntaxe_non_analysee_est_avertissement(self):
        self.assertIn('SYNTAXE_NON_ANALYSEE',self.codes(self.analyse('def !!!')))

    def test_avertissement_sans_accord_ne_cree_rien(self):
        self.fichier('import winreg\n')
        with self.assertRaises(AvertissementsAValider): self.fabriquer()
        self.assertFalse(self.sortie.exists()); self.assertFalse(self.editeur.exists()); self.assertFalse(self.coffre.cles)

    def test_validation_pour_un_os_ne_valide_pas_les_autres(self):
        self.fichier('import winreg\n')
        with self.assertRaises(AvertissementsAValider): self.fabriquer(['linux-x86_64'])
        self.assertFalse(self.coffre.cles)

    def test_apres_validation_decomposition_meme_si_incompatible(self):
        self.fichier('import winreg\n')
        r=self.fabriquer(['linux-x86_64','macos-arm64'])
        self.assertEqual(len(r['cibles']),3)
        for c in self.cibles:
            self.assertTrue((self.sortie/c.identifiant/'application/lancer.py').exists())
            self.assertTrue((self.sortie/c.identifiant/'construction.sig').exists())
        self.assertTrue(all(not d['compatibilite_certifiee'] for d in r['cibles']))

    def test_trois_dossiers_distincts_et_cles_distinctes(self):
        self.fichier('print("exemple")\n')
        r=self.fabriquer()
        self.assertEqual({p.name for p in self.sortie.iterdir() if p.is_dir()},{c.identifiant for c in self.cibles})
        self.assertEqual(len(self.coffre.cles),len(set(self.coffre.cles.values())))
        for d in r['cibles']:
            self.assertEqual(d['tests_cible'],'non_effectues')
            self.assertEqual(d['construction_native'],'a_effectuer_sur_la_cible')
        self.assertFalse((self.sortie/'compatibilite.json').exists())
        self.assertTrue((self.editeur/'compatibilite.json').exists())

    def test_cible_signee_refuse_lancement_sur_autre_os(self):
        self.fichier('print("ne pas executer")\n');self.fabriquer()
        from eclatement.plateformes import cible_locale
        autre = 'linux-x86_64' if cible_locale().os == 'windows' else 'windows-x86_64'
        with self.assertRaisesRegex(ErreurSecurite,'CIBLE_INCOMPATIBLE'):
            with ouvrir(self.sortie/autre/'application',self.editeur/autre/'verification.pub',self.coffre): pass

    def test_empreinte_changee_demande_nouvelle_validation(self):
        self.fichier('X=1\n')
        avant=analyser_compatibilite(self.source,self.cibles)['empreinte_sources']
        self.fichier('X=2\n')
        with self.assertRaisesRegex(ErreurSecurite,'SOURCE_NON_PROTEGEABLE'):
            self.fabriquer(empreinte_validee=avant)
        self.assertFalse(self.coffre.cles)

    def test_echec_cible_retire_cles_inserees_et_garde_existant(self):
        from eclatement.multios import exporter
        self.fichier('pass\n')
        existant=secrets.token_hex(16);self.coffre.ajouter(existant,secrets.token_bytes(32))
        avant=dict(self.coffre.cles);appels=[]
        def erreur(*args,**kwargs):
            appels.append(1)
            if len(appels)==3: raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
            return exporter(*args,**kwargs)
        with patch('eclatement.multios.exporter',erreur):
            with self.assertRaises(ErreurSecurite): self.fabriquer()
        self.assertEqual(self.coffre.cles,avant)
        self.assertFalse(self.sortie.exists());self.assertFalse(self.editeur.exists())

    def test_destination_existante_non_ecrasee(self):
        self.fichier('pass\n');self.sortie.mkdir()
        with self.assertRaisesRegex(ErreurSecurite,'DESTINATION_EXISTANTE'): self.fabriquer()
        self.assertFalse(self.coffre.cles)
