"""Point d'entrée d'une simulation de commandes, sans action extérieure."""

import argparse
import json

from atelier.traitement import traiter_lot


def executer(scenario="standard", livraison="standard", remise="fidelite"):
    """Retourner le rapport ; les arguments choisissent les chemins exécutés."""
    return traiter_lot(scenario, livraison, remise)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Simuler le traitement de commandes fictives.")
    parser.add_argument("--scenario", choices=["standard", "erreurs", "vide"], default="standard")
    parser.add_argument("--livraison", choices=["standard", "express"], default="standard")
    parser.add_argument("--remise", choices=["fidelite", "aucune"], default="fidelite")
    options = parser.parse_args()
    rapport = executer(options.scenario, options.livraison, options.remise)
    print(json.dumps(rapport, ensure_ascii=False, indent=2))
