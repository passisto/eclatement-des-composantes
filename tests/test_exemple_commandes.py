"""Vérifier l'exemple métier complet sur des copies temporaires."""

import contextlib
import hashlib
import io
import itertools
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from eclatement.execution import Moteur
from eclatement.extraction import extraire_projet


class ExempleCommandesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporaire = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporaire.cleanup)
        cls.source = Path(temporaire.name) / "source"
        cls.archive = Path(temporaire.name) / "archive"
        exemple = Path(__file__).resolve().parents[1] / "exemples" / "projet_commandes"
        shutil.copytree(exemple, cls.source)
        cls.composantes = extraire_projet(cls.source, cls.archive)

    def executer(self, **options):
        moteur = Moteur(self.archive)
        return moteur.executer("principal", "executer", options), moteur

    def reference(self, **options):
        commande = [sys.executable, "-B", str(self.source / "principal.py")]
        for cle, valeur in options.items():
            commande.extend([f"--{cle}", valeur])
        resultat = subprocess.run(commande, capture_output=True, text=True, check=True)
        return json.loads(resultat.stdout)

    def noms(self, moteur):
        return [item["nom"] for item in moteur.trace["fonctions_chargees"]]

    def test_equivalence_pour_les_douze_combinaisons(self):
        combinaisons = itertools.product(
            ("standard", "erreurs", "vide"), ("standard", "express"), ("fidelite", "aucune")
        )
        for scenario, livraison, remise in combinaisons:
            options = {"scenario": scenario, "livraison": livraison, "remise": remise}
            with self.subTest(**options):
                resultat, _ = self.executer(**options)
                self.assertEqual(resultat, self.reference(**options))

    def test_montants_metier_connus(self):
        for options, total in (({}, 11920), ({"livraison": "express"}, 14620),
                               ({"remise": "aucune"}, 13000)):
            with self.subTest(**options):
                rapport, _ = self.executer(**options)
                self.assertEqual(rapport["bilan"]["total_centimes"], total)
                self.assertEqual(rapport["bilan"]["articles"], 9)
                self.assertEqual(rapport["bilan"]["acceptees"], 3)

    def test_standard_ne_charge_pas_express_ni_sans_remise(self):
        _, moteur = self.executer()
        noms = self.noms(moteur)
        self.assertIn("calculer_standard", noms)
        self.assertIn("appliquer_fidelite", noms)
        self.assertNotIn("calculer_express", noms)
        self.assertNotIn("TarifExpress.calculer", noms)
        self.assertNotIn("sans_remise", noms)

    def test_express_sans_remise_prend_uniquement_ses_branches(self):
        _, moteur = self.executer(livraison="express", remise="aucune")
        noms = self.noms(moteur)
        self.assertIn("calculer_express", noms)
        self.assertIn("TarifExpress.calculer", noms)
        self.assertIn("TarifStandard.calculer", noms)  # Appelé par super().
        self.assertIn("sans_remise", noms)
        self.assertNotIn("calculer_standard", noms)
        self.assertNotIn("appliquer_fidelite", noms)
        self.assertNotIn("fabriquer_remise", noms)

    def test_fonctions_imbriquees_methodes_et_generateur(self):
        rapport, moteur = self.executer()
        noms = self.noms(moteur)
        for nom in ("Commande.depuis_donnees", "Commande.iter_lignes",
                    "LigneCommande.sous_total", "operation", "compter_articles",
                    "fabriquer_remise.<locals>.appliquer",
                    "fabriquer_remise.<locals>.appliquer.<locals>.calculer_reduction"):
            self.assertIn(nom, noms)
            self.assertEqual(noms.count(nom), 1)
        self.assertEqual([c["reduction_centimes"] for c in rapport["commandes"]], [330, 750, 0])

    def test_erreurs_isolees_et_finally_execute(self):
        rapport, _ = self.executer(scenario="erreurs")
        self.assertEqual(rapport["bilan"]["acceptees"], 2)
        self.assertEqual(rapport["bilan"]["refusees"], 4)
        self.assertEqual(rapport["bilan"]["total_centimes"], 10220)
        self.assertEqual([c["id"] for c in rapport["commandes"]], ["COM-001", "COM-002"])
        for erreur in rapport["erreurs"]:
            identifiant = erreur["id"]
            for action in ("debut", "erreur", "fin", "traitee"):
                self.assertIn(f"{action}:{identifiant}", rapport["evenements"])
            self.assertNotIn(f"acceptee:{identifiant}", rapport["evenements"])

    def test_lot_vide_evite_les_traitements_inutiles(self):
        rapport, moteur = self.executer(scenario="vide")
        self.assertEqual(rapport["bilan"], {
            "acceptees": 0, "refusees": 0, "articles": 0,
            "total_centimes": 0, "total_affiche": "0,00 €",
        })
        self.assertEqual(rapport["evenements"], [])
        for nom in ("valider_commande", "Commande.__init__", "operation", "calculer_facture"):
            self.assertNotIn(nom, self.noms(moteur))

    def test_description_couvre_modules_et_blocs(self):
        moteur = Moteur(self.archive)
        self.assertEqual(len(moteur.modules), 10)
        types = {item["type"] for item in self.composantes}
        self.assertTrue({"Import", "ImportFrom", "ClassDef", "FunctionDef", "For", "While", "If", "Try"} <= types)
        liens = moteur.description["imports"]
        self.assertTrue(any(
            lien["source"] == "atelier/traitement.py" and lien["module_local"] == "atelier.livraison"
            for lien in liens
        ))
        for item in self.composantes:
            compile(item["code"], item["fichier"], "exec")

    def test_mode_script_et_arguments(self):
        moteur = Moteur(self.archive)
        capture = io.StringIO()
        with contextlib.redirect_stdout(capture):
            moteur.executer("principal", argv=["--scenario", "erreurs", "--livraison", "express"])
        self.assertEqual(json.loads(capture.getvalue()), self.reference(scenario="erreurs", livraison="express"))

    def test_source_inchangee_apres_executions(self):
        def empreintes():
            return {
                p.relative_to(self.source).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.source.rglob("*") if p.is_file()
            }
        avant = empreintes()
        self.executer()
        self.executer(scenario="erreurs")
        self.assertEqual(empreintes(), avant)
