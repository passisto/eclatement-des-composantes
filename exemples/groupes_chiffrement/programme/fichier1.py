"""Point d'entrée fictif : les deux branches importent des groupes différents."""
import sys
from fichier2 import choisir

print(choisir(sys.argv[1] == 'oui'))
