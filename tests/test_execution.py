"""Exécution réelle depuis des fragments, dans des projets temporaires."""

import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from eclatement.execution import ExecutionError, Moteur
from eclatement.extraction import extraire_projet


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.racine = Path(dossier.name)
        self.source = self.racine / "source"
        self.source.mkdir()
        self.sortie = self.racine / "resultat"

    def preparer(self, fichiers):
        for chemin, code in fichiers.items():
            cible = self.source / chemin
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_text(code, encoding="utf-8")
        extraire_projet(self.source, self.sortie)
        return Moteur(self.sortie)

    def noms(self, moteur):
        return [item["nom"] for item in moteur.trace["fonctions_chargees"]]

    def test_true_charge_a_b_pas_c_et_ne_depend_plus_de_la_source(self):
        moteur = self.preparer({
            "entree.py": "from traitements import B, C\ndef A(X):\n if X:\n  return B()\n return C()\n",
            "traitements.py": "def B():\n return 'B'\ndef C():\n raise RuntimeError('C ne doit pas être chargée')\n",
        })
        shutil.rmtree(self.source)
        # Même les instructions du corps C peuvent être absentes pour ce chemin.
        c = next(c for c in moteur.elements.values() if c["nom"] == "C")
        for enfant in c["enfants"]:
            (self.sortie / moteur.elements[enfant]["fichier"]).unlink()
        self.assertEqual(moteur.executer("entree", "A", {"X": True}), "B")
        self.assertEqual(self.noms(moteur), ["A", "B"])
        self.assertFalse(set(c["enfants"]) & set(moteur.trace["fragments_lus"]))

    def test_false_charge_a_c_pas_b(self):
        moteur = self.preparer({"entree.py": "def A(X):\n if X:\n  return B()\n return C()\ndef B():\n return 'B'\ndef C():\n return 'C'\n"})
        self.assertEqual(moteur.executer("entree", "A", {"X": False}), "C")
        self.assertEqual(self.noms(moteur), ["A", "C"])

    def test_import_dans_branche_non_prise_ne_charge_pas_module(self):
        moteur = self.preparer({
            "entree.py": "def A(X):\n if X:\n  from choix_b import B\n  return B()\n from choix_c import C\n return C()\n",
            "choix_b.py": "def B():\n return 42\n",
            "choix_c.py": "raise RuntimeError('module inutilisé')\n",
        })
        self.assertEqual(moteur.executer("entree", "A", {"X": True}), 42)
        self.assertNotIn("choix_c", moteur.trace["modules_initialises"])

    def test_initialisations_et_imports_eager_preserves(self):
        moteur = self.preparer({
            "entree.py": "from outils import B\nx = 2\nx += 3\ndef A():\n return B(x)\n",
            "outils.py": "print('initialisation')\ndef B(x):\n return x * 2\n",
        })
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            self.assertEqual(moteur.executer("entree", "A"), 10)
        self.assertEqual(sortie.getvalue(), "initialisation\n")

    def test_recursion_et_compilation_unique(self):
        moteur = self.preparer({"entree.py": "def fact(n):\n if n < 2:\n  return 1\n return n * fact(n - 1)\n"})
        self.assertEqual(moteur.executer("entree", "fact", {"n": 5}), 120)
        self.assertEqual(self.noms(moteur), ["fact"])

    def test_signatures_arguments_et_defaults_evalues_une_fois(self):
        moteur = self.preparer({"entree.py": "compteur = []\ndef valeur():\n compteur.append(1)\n return 3\ndef f(a, /, b=valeur(), *reste, c=4, **autres):\n return [a,b,list(reste),c,autres,len(compteur)]\ndef entree():\n return [f(1,8,9,c=10,z=11), f(2)]\n"})
        self.assertEqual(moteur.executer("entree", "entree"), [[1,8,[9],10,{"z":11},1], [2,3,[],4,{},1]])
        self.assertEqual(self.noms(moteur).count("valeur"), 1)

    def test_decorateur_conserve(self):
        moteur = self.preparer({"entree.py": "def doubler(f):\n def decorer(*args, **kwargs):\n  return 2 * f(*args, **kwargs)\n return decorer\n@doubler\ndef cible(x):\n return x + 1\n"})
        self.assertEqual(moteur.executer("entree", "cible", {"x": 3}), 8)

    def test_fermetures_imbriquees_independantes(self):
        moteur = self.preparer({"entree.py": "def fabrique(x):\n def interne(y):\n  return x + y\n return interne\ndef entree():\n a = fabrique(10)\n b = fabrique(20)\n return [a(1), b(1), a(2)]\n"})
        self.assertEqual(moteur.executer("entree", "entree"), [11,21,12])

    def test_classe_methodes_et_super(self):
        moteur = self.preparer({"entree.py": "class Base:\n def valeur(self):\n  return 3\nclass Fille(Base):\n def valeur(self):\n  return super().valeur() + 2\n def jamais(self):\n  raise RuntimeError('inutilisé')\ndef entree():\n return Fille().valeur()\n"})
        self.assertEqual(moteur.executer("entree", "entree"), 5)
        self.assertIn("Fille.valeur", self.noms(moteur))
        self.assertNotIn("Fille.jamais", self.noms(moteur))

    def test_classmethod_staticmethod_et_property(self):
        moteur = self.preparer({"entree.py": "class C:\n n = 5\n @classmethod\n def a(cls):\n  return cls.n\n @staticmethod\n def b(x):\n  return x + 1\n @property\n def valeur(self):\n  return 7\ndef entree():\n return [C.a(), C.b(2), C().valeur]\n"})
        self.assertEqual(moteur.executer("entree", "entree"), [5,3,7])

    def test_paquets_imports_relatifs_et_implicites(self):
        moteur = self.preparer({
            "paquet/__init__.py": "N = 2\n",
            "paquet/entree.py": "from .calcul import doubler\nfrom espace.outils import plus\ndef A():\n return plus(doubler(3))\n",
            "paquet/calcul.py": "def doubler(x):\n return x * 2\n",
            "espace/outils.py": "def plus(x):\n return x + 1\n",
        })
        self.assertEqual(moteur.executer("paquet.entree", "A"), 7)
        liens = [i["module_local"] for i in moteur.description["imports"]]
        self.assertIn("paquet.calcul", liens)
        self.assertIn("espace.outils", liens)

    def test_import_circulaire_standard(self):
        moteur = self.preparer({
            "entree.py": "import second\ndef A():\n return second.B()\ndef nombre():\n return 6\n",
            "second.py": "import entree\ndef B():\n return entree.nombre()\n",
        })
        self.assertEqual(moteur.executer("entree", "A"), 6)

    def test_generateur_et_coroutine(self):
        moteur = self.preparer({"entree.py": "import asyncio\ndef nombres():\n yield 1\n yield 2\nasync def f():\n await asyncio.sleep(0)\n return sum(nombres())\n"})
        self.assertEqual(moteur.executer("entree", "f"), 3)

    def test_script_main_argv_et_resultat_identique(self):
        code = "import sys\ndef A(x):\n return x * 2\nif __name__ == '__main__':\n print(A(int(sys.argv[1])))\n"
        moteur = self.preparer({"entree.py": code})
        original = subprocess.run([sys.executable, "-B", str(self.source / "entree.py"), "4"], capture_output=True, text=True, check=True)
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            moteur.executer("entree", argv=["4"])
        self.assertEqual(sortie.getvalue(), original.stdout)

    def test_modules_et_argv_restaures_apres_erreur(self):
        moteur = self.preparer({"entree.py": "def A():\n raise RuntimeError('test')\n"})
        avant_modules = dict(sys.modules)
        avant_meta = list(sys.meta_path)
        avant_argv = sys.argv
        with self.assertRaises(RuntimeError):
            moteur.executer("entree", "A")
        self.assertEqual(sys.meta_path, avant_meta)
        self.assertIs(sys.argv, avant_argv)
        self.assertNotIn("entree", sys.modules)
        self.assertIs(sys.modules["__main__"], avant_modules["__main__"])

    def test_trace_sans_ecrasement(self):
        moteur = self.preparer({"entree.py": "def A():\n return 1\n"})
        moteur.executer("entree", "A")
        trace = self.racine / "trace.json"
        moteur.ecrire_trace(trace)
        self.assertEqual(json.loads(trace.read_text())["fonctions_chargees"][0]["nom"], "A")
        with self.assertRaises(ExecutionError):
            moteur.ecrire_trace(trace)

    def test_point_entree_inconnu(self):
        moteur = self.preparer({"entree.py": "x = 1\n"})
        with self.assertRaises(ExecutionError):
            moteur.executer("absent", "A")
        with self.assertRaises(ExecutionError):
            moteur.executer("entree", "A")

    def test_exec_est_refuse_explicitement(self):
        moteur = self.preparer({"entree.py": "def A():\n exec('x = 1')\n"})
        with self.assertRaisesRegex(ExecutionError, "exec/eval"):
            moteur.executer("entree", "A")

    def test_chemin_fragment_exterieur_refuse(self):
        moteur = self.preparer({"entree.py": "x = 1\n"})
        next(iter(moteur.elements.values()))["fichier"] = "../interdit.py"
        with self.assertRaisesRegex(ExecutionError, "en dehors"):
            moteur.executer("entree")

    def test_cli_extraction_execution_et_trace(self):
        (self.source / "entree.py").write_text("def A(X):\n return X\n", encoding="utf-8")
        commande = [sys.executable, "-B", "-m", "eclatement"]
        subprocess.run([*commande, "extraire", str(self.source), str(self.sortie)], capture_output=True, text=True, check=True)
        trace = self.racine / "trace.json"
        resultat = subprocess.run([*commande, "executer", str(self.sortie), "entree", "--fonction", "A", "--arguments", '{"X": true}', "--trace", str(trace)], capture_output=True, text=True, check=True)
        self.assertEqual(resultat.stdout.strip(), "True")
        self.assertTrue(trace.is_file())

    def test_cli_ancienne_syntaxe_et_json_invalide(self):
        (self.source / "entree.py").write_text("def A():\n return 1\n", encoding="utf-8")
        commande = [sys.executable, "-B", "-m", "eclatement"]
        extraction = subprocess.run([*commande, str(self.source), str(self.sortie)], capture_output=True, text=True)
        self.assertEqual(extraction.returncode, 0, extraction.stderr)
        resultat = subprocess.run([*commande, "executer", str(self.sortie), "entree", "--fonction", "A", "--arguments", "[]"], capture_output=True, text=True)
        self.assertEqual(resultat.returncode, 1)
        self.assertIn("objet JSON", resultat.stderr)

    def test_docstrings_et_annotations_simples(self):
        moteur = self.preparer({"entree.py": '"""Module."""\nfrom __future__ import annotations\ndef A(x: int = 2) -> int:\n """Fonction."""\n return x + 1\ndef entree():\n return [A(), A.__doc__, __doc__]\n'})
        self.assertEqual(moteur.executer("entree", "entree"), [3, "Fonction.", "Module."])

    def test_global_conserve_ses_mutations(self):
        moteur = self.preparer({"entree.py": "n = 0\ndef incrementer():\n global n\n n += 1\n return n\ndef entree():\n return [incrementer(), incrementer()]\n"})
        self.assertEqual(moteur.executer("entree", "entree"), [1,2])

    def test_redefinition_et_ancienne_reference(self):
        moteur = self.preparer({"entree.py": "def valeur():\n return 1\nancienne = valeur\ndef valeur():\n return 2\ndef entree():\n return [ancienne(), valeur()]\n"})
        self.assertEqual(moteur.executer("entree", "entree"), [1,2])

    def test_import_etoile_et_alias(self):
        moteur = self.preparer({
            "entree.py": "from outils import *\nimport outils as o\ndef A():\n return B() + o.B()\n",
            "outils.py": "__all__ = ['B']\ndef B():\n return 3\n",
        })
        self.assertEqual(moteur.executer("entree", "A"), 6)
        self.assertEqual(self.noms(moteur), ["A", "B"])

    def test_classe_imbriquee_capture_variable_externe(self):
        moteur = self.preparer({"entree.py": "def fabrique(n):\n class C:\n  def valeur(self):\n   return n\n return C()\ndef entree():\n return fabrique(4).valeur()\n"})
        self.assertEqual(moteur.executer("entree", "entree"), 4)

    def test_boucle_with_try_et_exceptions(self):
        moteur = self.preparer({"entree.py": "from contextlib import nullcontext\ndef A():\n total = 0\n for x in range(5):\n  if x == 2:\n   continue\n  total += x\n try:\n  1 / 0\n except ZeroDivisionError:\n  total += 1\n with nullcontext(total) as resultat:\n  return resultat\n"})
        self.assertEqual(moteur.executer("entree", "A"), 9)

    def test_generateur_send_et_valeur_finale(self):
        moteur = self.preparer({"entree.py": "def gen():\n x = yield 1\n return x + 2\ndef A():\n g = gen()\n premier = next(g)\n try:\n  g.send(3)\n except StopIteration as e:\n  return [premier, e.value]\n"})
        self.assertEqual(moteur.executer("entree", "A"), [1,5])

    def test_noms_prives_refuses(self):
        moteur = self.preparer({"entree.py": "class C:\n def __secret(self):\n  return 1\ndef A():\n return 1\n"})
        with self.assertRaisesRegex(ExecutionError, "privées"):
            moteur.executer("entree", "A")

    def test_parametres_generiques_refuses(self):
        moteur = self.preparer({"entree.py": "def A[T](x: T):\n return x\n"})
        with self.assertRaisesRegex(ExecutionError, "génériques"):
            moteur.executer("entree", "A", {"x": 1})

    def test_generateur_asynchrone_refuse(self):
        moteur = self.preparer({"entree.py": "async def A():\n yield 1\n"})
        with self.assertRaisesRegex(ExecutionError, "générateurs asynchrones"):
            moteur.executer("entree", "A")

    def test_description_invalide_ou_version_incompatible(self):
        self.preparer({"entree.py": "x = 1\n"})
        description = self.sortie / "dependances.json"
        for contenu in ("[]", '{"format": 1}', '{"format": 2, "python": [0, 0]}'):
            description.write_text(contenu, encoding="utf-8")
            with self.subTest(contenu=contenu), self.assertRaises(ExecutionError):
                Moteur(self.sortie)

    def test_equivalence_originale_sur_les_deux_branches(self):
        self.preparer({
            "entree.py": "from outils import B, C\ndef A(X):\n if X:\n  return B()\n return C()\n",
            "outils.py": "def B():\n return 12\ndef C():\n return 34\n",
        })
        for x in (True, False):
            with self.subTest(x=x):
                reference = subprocess.run(
                    [sys.executable, "-B", "-c", f"from entree import A; print(A({x}))"],
                    cwd=self.source, capture_output=True, text=True, check=True,
                )
                moteur = Moteur(self.sortie)
                self.assertEqual(str(moteur.executer("entree", "A", {"X": x})), reference.stdout.strip())
