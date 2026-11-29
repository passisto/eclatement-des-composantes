"""Agrégations, récursion et présentation des montants sans flottants."""

from collections import Counter


def compter_articles(lignes, position=0):
    """Exemple de récursion sur les petites commandes de démonstration."""
    if position >= len(lignes):
        return 0
    return lignes[position].quantite + compter_articles(lignes, position + 1)


def formater_euros(centimes):
    euros, reste = divmod(centimes, 100)
    return f"{euros},{reste:02d} €"


def construire_rapport(factures, erreurs, evenements, scenario, livraison, remise):
    total = sum(facture["total_centimes"] for facture in factures)
    repartition = Counter(facture["livraison"] for facture in factures)
    return {
        "scenario": scenario,
        "livraison": livraison,
        "remise": remise,
        "commandes": factures,
        "erreurs": erreurs,
        "bilan": {
            "acceptees": len(factures),
            "refusees": len(erreurs),
            "articles": sum(facture["articles"] for facture in factures),
            "total_centimes": total,
            "total_affiche": formater_euros(total),
        },
        "repartition": dict(sorted(repartition.items())),
        "evenements": list(evenements),
    }
