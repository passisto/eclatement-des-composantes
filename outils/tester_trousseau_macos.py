"""Tester un élément unique et éphémère du Trousseau propre à l'outil."""
import json
from pathlib import Path
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eclatement.trousseau import TrousseauMacOS
from eclatement.contrats import ErreurSecurite


def tester():
    coffre = TrousseauMacOS()
    identifiant, cle = secrets.token_hex(16), secrets.token_bytes(32)
    ajoute = False
    try:
        coffre.ajouter(identifiant, cle)
        ajoute = True
        if not secrets.compare_digest(coffre.lire(identifiant), cle):
            raise RuntimeError('Échec de la relecture de l’élément de test.')
        try:
            coffre.ajouter(identifiant, secrets.token_bytes(32))
        except ErreurSecurite as exc:
            if str(exc) != 'CLE_TROUSSEAU_EXISTANTE':
                raise
        else:
            raise RuntimeError('Écrasement inattendu de l’élément de test.')
    finally:
        if ajoute:
            coffre.supprimer(identifiant)
    try:
        coffre.lire(identifiant)
    except ErreurSecurite as exc:
        if str(exc) != 'CLE_TROUSSEAU_ABSENTE':
            raise
    else:
        raise RuntimeError('Nettoyage de l’élément de test incomplet.')
    return {'test_trousseau_natif': 'reussi', 'element_de_test_supprime': True,
            'elements_existants_consultes': 0, 'secret_affiche': False}


if __name__ == '__main__':
    try:
        print(json.dumps(tester(), ensure_ascii=False))
    except ErreurSecurite as exc:
        raise SystemExit('Erreur : ' + str(exc)) from None
