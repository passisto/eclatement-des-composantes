"""Exemple fictif portable : lancer avec oui ou non pour choisir une branche."""
import sys
from calcul import choisir

print(choisir(sys.argv[1] == 'oui' if len(sys.argv) > 1 else True))
