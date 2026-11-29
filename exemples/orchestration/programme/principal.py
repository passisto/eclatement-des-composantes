"""A reprend après B ou C ; les conditions restent exécutées par Python."""

from traitements import B, C


def A(X):
    if X:
        resultat = B()
    else:
        resultat = C()
    return {"branche": resultat["branche"], "valeur": resultat["valeur"] + 1}
