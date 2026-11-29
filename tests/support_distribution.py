"""Coffre de test uniquement : jamais embarqué dans une distribution."""
from eclatement.contrats import ErreurSecurite
from eclatement.trousseau import verifier_identifiant


class CoffreMemoire:
    def __init__(self):
        self.cles = {}
        self.lectures = 0

    def ajouter(self, identifiant, cle):
        verifier_identifiant(identifiant)
        if identifiant in self.cles:
            raise ErreurSecurite('CLE_TROUSSEAU_EXISTANTE')
        self.cles[identifiant] = cle

    def lire(self, identifiant):
        self.lectures += 1
        if identifiant not in self.cles:
            raise ErreurSecurite('CLE_TROUSSEAU_ABSENTE')
        return self.cles[identifiant]

    def supprimer(self, identifiant):
        return self.cles.pop(identifiant, None) is not None
