"""Données fictives et déterministes ; montants exprimés en centimes."""

from copy import deepcopy

CATALOGUE = {
    "CARNET": {"libelle": "Carnet", "prix_centimes": 1200},
    "STYLO": {"libelle": "Stylo", "prix_centimes": 300},
    "SAC": {"libelle": "Sac", "prix_centimes": 2500},
}

COMMANDES = [
    {"id": "COM-001", "fidele": True, "lignes": [
        {"reference": " carnet ", "quantite": 2},
        {"reference": "STYLO", "quantite": 3},
    ]},
    {"id": "COM-002", "fidele": True, "lignes": [
        {"reference": "SAC", "quantite": 3},
    ]},
    {"id": "COM-003", "fidele": False, "lignes": [
        {"reference": "CARNET", "quantite": 1},
    ]},
]


def charger_catalogue():
    return deepcopy(CATALOGUE)


def charger_lot(scenario):
    if scenario == "standard":
        return deepcopy(COMMANDES)
    if scenario == "vide":
        return []
    if scenario == "erreurs":
        erreurs = [
            {"id": "ERR-PRODUIT", "lignes": [{"reference": "INCONNU", "quantite": 1}]},
            {"id": "ERR-QUANTITE", "lignes": [{"reference": "STYLO", "quantite": 0}]},
            {"id": "ERR-BOOLEEN", "lignes": [{"reference": "STYLO", "quantite": True}]},
            {"id": "ERR-VIDE", "lignes": []},
        ]
        return deepcopy([COMMANDES[0], *erreurs, COMMANDES[1]])
    raise ValueError("Scénario inconnu : standard, erreurs ou vide attendu.")
