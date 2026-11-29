"""Retrouver les modèles de moteur depuis les sources ou l'application maître compilée."""
from pathlib import Path


def source_moteur(nom):
    if Path(nom).name != nom or not nom.endswith('.py'):
        raise ValueError('Nom de modèle invalide.')
    base = Path(__file__).resolve().parent
    for candidat in (base/nom, base.parent/'_sources_moteur'/nom):
        if candidat.is_file():
            return candidat
    raise OSError('Modèle de moteur absent : ' + nom)
