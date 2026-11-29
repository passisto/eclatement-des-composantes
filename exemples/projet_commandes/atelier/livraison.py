"""Deux branches de livraison et héritage avec appel à super()."""


class TarifStandard:
    seuil_gratuite = 5000
    forfait = 500

    def calculer(self, montant):
        if montant >= self.seuil_gratuite:
            return 0
        return self.forfait


class TarifExpress(TarifStandard):
    supplement = 900

    def calculer(self, montant):
        return super().calculer(montant) + self.supplement


def calculer_standard(montant):
    return TarifStandard().calculer(montant)


def calculer_express(montant):
    return TarifExpress().calculer(montant)
