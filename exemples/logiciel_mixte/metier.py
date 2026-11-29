"""Classes, fonctions imbriquées, boucles et validation ; données fictives."""

def calculer(prix, quantite):
    def verifier(valeur):
        if valeur < 0:
            raise ValueError('Une valeur ne peut pas être négative.')
        return valeur
    return verifier(prix) * verifier(quantite)


class Document:
    def __init__(self, articles):
        self.articles = articles

    def sous_total(self):
        total = 0
        for article in self.articles:
            total += calculer(article['prix'], article['quantite'])
        return total


class Facture(Document):
    def total(self, remise=False):
        montant = super().sous_total()
        if remise:
            return montant * 90 // 100
        return montant
