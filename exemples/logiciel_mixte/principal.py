"""Exemple fictif : calcul synchrone et générateur conservé entier."""
import argparse
import json
from pathlib import Path

from flux import lignes
from metier import Facture


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--remise', action='store_true')
    args = parser.parse_args()
    dossier = Path(__file__).parent
    donnees = json.loads((dossier/'articles.json').read_text(encoding='utf-8'))
    facture = Facture(donnees)
    for ligne in lignes(donnees):
        print(ligne)
    print(f'Total : {facture.total(args.remise)} centimes')


if __name__ == '__main__':
    main()
