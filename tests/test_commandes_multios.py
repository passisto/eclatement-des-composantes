"""La CLI bloque les avertissements sans accord explicite et garde les anciens choix."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from eclatement.__main__ import main
from tests.support_distribution import CoffreMemoire


class CommandesTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name).resolve();self.source=self.base/'source';self.source.mkdir()
        self.coffre=CoffreMemoire()

    def test_analyse_stdout_sans_creer_de_fichier(self):
        (self.source/'main.py').write_text('import winreg\n')
        sortie=io.StringIO()
        with patch.object(sys,'argv',['outil','analyser-compatibilite',str(self.source),'--cible','linux']),contextlib.redirect_stdout(sortie): main()
        self.assertEqual(json.loads(sortie.getvalue())['cibles'][0]['avertissements'],1)
        self.assertEqual({p.name for p in self.base.iterdir()},{'source'})

    def arguments(self):
        return ['outil','exporter-multios',str(self.source),str(self.base/'sorties'),
                '--editeur',str(self.base/'editeur'),'--module','main','--cible','windows']

    def test_mode_non_interactif_ne_valide_rien_automatiquement(self):
        (self.source/'main.py').write_text('import fcntl\n')
        with patch.object(sys,'argv',self.arguments()),patch('sys.stdin.isatty',return_value=False),contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as r: main()
        self.assertNotEqual(r.exception.code,0)
        self.assertFalse((self.base/'sorties').exists())

    def test_accord_explicite_par_cible_permet_decomposer(self):
        (self.source/'main.py').write_text('import fcntl\n')
        with patch.object(sys,'argv',self.arguments()+['--accepter-avertissements','windows']),patch('eclatement.multios.coffre_systeme',return_value=self.coffre),contextlib.redirect_stdout(io.StringIO()): main()
        self.assertTrue((self.base/'sorties/windows-x86_64/application/lancer.py').exists())

    def test_confirmation_interactive_exacte(self):
        (self.source/'main.py').write_text('import fcntl\n')
        with patch.object(sys,'argv',self.arguments()),patch('sys.stdin.isatty',return_value=True),patch('builtins.input',return_value='CONTINUER windows-x86_64'),patch('eclatement.multios.coffre_systeme',return_value=self.coffre),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()): main()
        self.assertTrue((self.base/'sorties/windows-x86_64/application/lancer.py').exists())
