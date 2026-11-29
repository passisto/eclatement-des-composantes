"""Remise de fidélité : fonctions imbriquées et variable capturée."""


def fabriquer_remise(taux):
    """Créer une fonction qui conserve le taux dans son contexte."""
    def appliquer(montant):
        def calculer_reduction():
            return montant * taux // 100
        reduction = calculer_reduction()
        return montant - reduction, reduction
    return appliquer


def appliquer_fidelite(commande, montant):
    if not commande.fidele:
        return montant, 0
    reduction = fabriquer_remise(10)
    return reduction(montant)


def sans_remise(commande, montant):
    return montant, 0
