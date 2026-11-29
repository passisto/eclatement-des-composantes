"""Horloge de test : simuler des heures sans temporisation réelle."""

import threading


class HorlogeFictive:
    def __init__(self, valeur=1000.0):
        self.valeur = valeur
        self.verrou = threading.Lock()

    def __call__(self):
        with self.verrou:
            return self.valeur

    def avancer(self, secondes):
        with self.verrou:
            self.valeur += secondes
