"""Les intentions JSON sont des entrées non fiables à vérifier avant exécution."""

from copy import deepcopy
import itertools
import json
from pathlib import Path
from unittest.mock import patch
import unittest

from eclatement.contrats import (
    ErreurSecurite, json_strict, octets_json, valider_intention,
    verifier_descripteur, verifier_valeur,
)
from eclatement.controleur import Controleur, lire_intention
from eclatement.execution import Moteur
from tests.support_securite import AvecPaquet


class ControleurTests(AvecPaquet, unittest.TestCase):
    def test_resultats_equivalents_pour_douze_combinaisons(self):
        for scenario, livraison, remise in itertools.product(
            ("standard", "erreurs", "vide"), ("standard", "express"), ("fidelite", "aucune")
        ):
            with self.subTest(scenario=scenario, livraison=livraison, remise=remise):
                arguments = {"scenario": scenario, "livraison": livraison, "remise": remise}
                reference = Moteur(self.archive).executer("principal", "executer", arguments)
                demande = octets_json({"operation": "traiter_commandes", "arguments": arguments})
                resultat = Controleur(self.ouvrir()).executer(demande)
                self.assertEqual(resultat, {"bilan": reference["bilan"]})

    def test_sortie_limitee_aux_champs_declares(self):
        resultat = Controleur(self.ouvrir()).executer('{"operation":"traiter_commandes","arguments":{}}')
        self.assertEqual(set(resultat), {"bilan"})
        self.assertEqual(set(resultat["bilan"]), {"acceptees", "refusees", "articles", "total_centimes", "total_affiche"})
        self.assertNotIn("evenements", json.dumps(resultat))
        self.assertNotIn("atelier", json.dumps(resultat))

    def test_valeurs_par_defaut_de_la_politique(self):
        resultat = Controleur(self.ouvrir()).executer('{"operation":"traiter_commandes","arguments":{}}')
        self.assertEqual(resultat["bilan"]["total_centimes"], 11920)

    def test_operation_inconnue_refusee_avant_execution(self):
        controleur = Controleur(self.ouvrir())
        with patch.object(Moteur, "executer", side_effect=AssertionError("Ne doit pas être appelé")):
            with self.assertRaisesRegex(ErreurSecurite, "OPERATION_INTERDITE"):
                controleur.executer('{"operation":"os.system","arguments":{}}')

    def test_parametre_inconnu_ou_code_libre_refuse(self):
        controleur = Controleur(self.ouvrir())
        for arguments in ({"code": "print('INTERDIT')"}, {"module": "os"}, {"chemin": "../secret"}):
            with self.subTest(arguments=arguments), patch.object(Moteur, "executer", side_effect=AssertionError):
                with self.assertRaisesRegex(ErreurSecurite, "INTENTION_INVALIDE"):
                    controleur.executer(octets_json({"operation": "traiter_commandes", "arguments": arguments}))

    def test_champs_intention_fermes(self):
        controleur = Controleur(self.ouvrir())
        for demande in ({}, {"operation": "traiter_commandes"},
                        {"operation": "traiter_commandes", "arguments": {}, "plan": []},
                        {"operation": "traiter_commandes", "arguments": []}):
            with self.subTest(demande=demande), self.assertRaises(ErreurSecurite):
                controleur.executer(octets_json(demande))

    def test_enum_et_types_stricts(self):
        controleur = Controleur(self.ouvrir())
        for valeur in (True, 1, None, "inconnue", "__import__('os')", ["standard"]):
            with self.subTest(valeur=valeur), self.assertRaisesRegex(ErreurSecurite, "INTENTION_INVALIDE"):
                controleur.executer(octets_json({"operation": "traiter_commandes", "arguments": {"livraison": valeur}}))

    def test_doublons_nan_et_json_invalide(self):
        for texte in ('{"operation":"a","operation":"b"}', '{"x":NaN}', '{"x":Infinity}', '{', b'\xff'):
            with self.subTest(texte=texte), self.assertRaisesRegex(ErreurSecurite, "JSON_INVALIDE"):
                lire_intention(texte)

    def test_intention_trop_longue(self):
        with self.assertRaisesRegex(ErreurSecurite, "INTENTION_TROP_LONGUE"):
            lire_intention(" " * (16 * 1024 + 1))

    def test_catalogue_public_sans_chemins_fonctions_ni_reference_mutable(self):
        controleur = Controleur(self.ouvrir())
        catalogue = controleur.catalogue_public()
        self.assertEqual(set(catalogue["traiter_commandes"]), {"description", "parametres"})
        self.assertNotIn("principal", json.dumps(catalogue))
        catalogue["traiter_commandes"]["parametres"]["livraison"]["enum"].append("interdite")
        with self.assertRaisesRegex(ErreurSecurite, "INTENTION_INVALIDE"):
            controleur.executer('{"operation":"traiter_commandes","arguments":{"livraison":"interdite"}}')

    def test_entiers_booleens_bornes_et_obligations(self):
        politique = deepcopy(self.politique)
        politique["operations"]["traiter_commandes"]["parametres"] = {
            "nombre": {"type": "integer", "minimum": 1, "maximum": 5},
            "actif": {"type": "boolean", "default": False},
        }
        for arguments in ({}, {"nombre": True}, {"nombre": 0}, {"nombre": 6}, {"nombre": 1, "actif": "true"}):
            with self.subTest(arguments=arguments), self.assertRaises(ErreurSecurite):
                valider_intention({"operation": "traiter_commandes", "arguments": arguments}, politique)
        _, arguments = valider_intention({"operation": "traiter_commandes", "arguments": {"nombre": 3}}, politique)
        self.assertEqual(arguments, {"nombre": 3, "actif": False})

    def test_descripteurs_invalides_refuses(self):
        for spec in ({"type": "python"}, {"type": "integer", "minimum": 5, "maximum": 2},
                     {"type": "string", "enum": []}, {"type": "string", "default": 3},
                     {"type": "boolean", "enum": [1]}, {"type": "string", "commande": "libre"},
                     {"type": "string", "description": 42}, {"type": "string", "description": "x" * 513}):
            with self.subTest(spec=spec), self.assertRaisesRegex(ErreurSecurite, "POLITIQUE_INVALIDE"):
                verifier_descripteur(spec)

    def test_borne_negative_sans_minimum_valide(self):
        spec = {"type": "integer", "maximum": -1}
        verifier_descripteur(spec)
        self.assertEqual(verifier_valeur(-3, spec), -3)

    def test_code_signe_print_non_transmis_et_sortie_filtre(self):
        paquet = self.construire_code("def operation():\n print('REGLE_CONFIDENTIELLE')\n return {'public': 42, 'secret': 'REGLE_CONFIDENTIELLE'}\n")
        controleur = Controleur(paquet)
        with patch("sys.stdout.write") as ecriture:
            resultat = controleur.executer('{"operation":"tester","arguments":{}}')
        self.assertEqual(resultat, {"public": 42})
        ecriture.assert_not_called()

    def test_erreur_metier_ne_revele_pas_message_interne(self):
        paquet = self.construire_code("def operation():\n raise RuntimeError('SEUIL_CONFIDENTIEL_123')\n")
        with self.assertRaises(ErreurSecurite) as erreur:
            Controleur(paquet).executer('{"operation":"tester","arguments":{}}')
        self.assertEqual(str(erreur.exception), "EXECUTION_ECHOUEE")

    def test_erreur_securite_ne_transmet_pas_message_libre(self):
        paquet = self.construire_code("from eclatement.contrats import ErreurSecurite\ndef operation():\n raise ErreurSecurite('SEUIL_CONFIDENTIEL_123')\n")
        with self.assertRaises(ErreurSecurite) as erreur:
            Controleur(paquet).executer('{"operation":"tester","arguments":{}}')
        self.assertEqual(str(erreur.exception), "OPERATION_ECHOUEE")

    def test_sortie_manquante_ou_mauvais_type_refusee(self):
        paquet = self.construire_code("def operation():\n return {'public': True}\n")
        with self.assertRaisesRegex(ErreurSecurite, "SORTIE_INVALIDE"):
            Controleur(paquet).executer('{"operation":"tester","arguments":{}}')

    def test_parametre_texte_ne_devient_jamais_du_code(self):
        marqueur = self.temp / "interdit"
        contenu = f"__import__('pathlib').Path({str(marqueur)!r}).touch()"
        paquet = self.construire_code(
            "def operation(texte):\n return {'public': len(texte)}\n",
            parametres={"texte": {"type": "string", "maxLength": 1024}},
        )
        resultat = Controleur(paquet).executer(octets_json({"operation": "tester", "arguments": {"texte": contenu}}))
        self.assertEqual(resultat, {"public": len(contenu)})
        self.assertFalse(marqueur.exists())
