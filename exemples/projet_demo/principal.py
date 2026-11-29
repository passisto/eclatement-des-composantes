"""Point d'entrée de l'exemple : choisir B ou C selon X."""

from traitements import B, C


def A(X):
    if X:
        return B()
    return C()
