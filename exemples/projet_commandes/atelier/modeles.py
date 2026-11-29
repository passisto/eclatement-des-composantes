"""Objets métier : une commande contient plusieurs lignes de produits."""


class Produit:
    def __init__(self, reference, libelle, prix_centimes):
        self.reference = reference
        self.libelle = libelle
        self.prix_centimes = prix_centimes


class LigneCommande:
    def __init__(self, produit, quantite):
        self.produit = produit
        self.quantite = quantite

    @property
    def sous_total(self):
        return self.produit.prix_centimes * self.quantite

    def decrire(self):
        return f"{self.quantite} × {self.produit.libelle}"


class Commande:
    def __init__(self, identifiant, fidele, lignes):
        self.identifiant = identifiant
        self.fidele = fidele
        self.lignes = lignes

    @classmethod
    def depuis_donnees(cls, donnees, catalogue):
        lignes = []
        for ligne in donnees["lignes"]:
            reference = ligne["reference"]
            fiche = catalogue[reference]
            produit = Produit(reference, fiche["libelle"], fiche["prix_centimes"])
            lignes.append(LigneCommande(produit, ligne["quantite"]))
        return cls(donnees["id"], donnees["fidele"], lignes)

    def iter_lignes(self):
        """Générateur : fournir les lignes une par une."""
        for ligne in self.lignes:
            yield ligne

    def total_brut(self):
        return sum(ligne.sous_total for ligne in self.iter_lignes())

    def etiquettes(self):
        return [ligne.decrire() for ligne in self.iter_lignes()]
