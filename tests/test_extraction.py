from tests.support_plateformes import assert_prive, creer_lien
import ast
from pathlib import Path
import tempfile
import unittest

from eclatement.extraction import ExtractionError, extraire_projet


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.racine = Path(dossier.name)
        self.source = self.racine / "source"
        self.source.mkdir()
        self.sortie = self.racine / "sortie"

    def lancer(self, code):
        (self.source / "programme.py").write_text(code, encoding="utf-8")
        return extraire_projet(self.source, self.sortie)

    def test_plusieurs_fichiers_et_imports(self):
        (self.source / "autre.py").write_text("x = 1\n", encoding="utf-8")
        rapport = self.lancer("import os\nfrom pathlib import Path\ny = 2\n")
        self.assertEqual(len(rapport), 4)
        self.assertTrue((self.sortie / "manifest.json").is_file())

    def test_definitions_separees_et_pass(self):
        rapport = self.lancer("class C:\n def methode(self):\n  def interne():\n   return 1\n  return interne()\n")
        definitions = [item for item in rapport if item["type"] in {"ClassDef", "FunctionDef"}]
        self.assertEqual([item["nom"] for item in definitions], ["C", "methode", "interne"])
        for item in definitions:
            self.assertIsInstance(ast.parse(item["code"]).body[0].body[0], ast.Pass)
        for item in rapport:
            compile(item["code"], "test", "exec")

    def test_blocs_complets(self):
        code = "for x in []:\n print(x)\nif True:\n y = 1\nwith open('x') as f:\n print(f)\ntry:\n x = 1\nexcept Exception:\n x = 2\n"
        rapport = self.lancer(code)
        self.assertEqual(len(rapport), 4)
        self.assertIn("print(x)", rapport[0]["code"])

    def test_definition_dans_bloc_conservee(self):
        rapport = self.lancer("if True:\n def fonction():\n  return 1\n")
        self.assertEqual(len(rapport), 1)
        self.assertIn("def fonction", rapport[0]["code"])

    def test_source_inchangee_et_jamais_executee(self):
        code = "raise RuntimeError('ne pas exécuter')\n"
        self.lancer(code)
        self.assertEqual((self.source / "programme.py").read_text(), code)

    def test_erreur_syntaxe_sans_sortie_partielle(self):
        with self.assertRaises(ExtractionError):
            self.lancer("def invalide(\n")
        self.assertFalse(self.sortie.exists())

    def test_refus_ecrasement(self):
        self.sortie.mkdir()
        with self.assertRaises(ExtractionError):
            self.lancer("x = 1\n")

    def test_refus_sortie_dans_source(self):
        self.sortie = self.source / "resultat"
        with self.assertRaises(ExtractionError):
            self.lancer("x = 1\n")

    def test_ignore_environnement_et_liens(self):
        environnement = self.source / ".venv"
        environnement.mkdir()
        (environnement / "invalide.py").write_text("def (", encoding="utf-8")
        creer_lien(self, self.source / "lien.py", environnement / "invalide.py")
        self.assertEqual(len(self.lancer("x = 1\n")), 1)

    def test_nonlocal_signale_sans_sortie(self):
        with self.assertRaises(ExtractionError):
            self.lancer("def f():\n x = 1\n def g():\n  nonlocal x\n  x = 2\n")
        self.assertFalse(self.sortie.exists())
