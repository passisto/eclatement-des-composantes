"""Affectations explicites des sources : les noms de groupes ne sont pas des clés."""
from pathlib import PurePosixPath
import re
import secrets

from .contrats import refuser

MAX_GROUPES = 256


def valider_groupes(politique, sources):
    if (type(politique) is not dict or set(politique) != {'format', 'groupes'}
            or type(politique['format']) is not int or politique['format'] != 1
            or type(politique['groupes']) is not dict
            or not 1 <= len(politique['groupes']) <= MAX_GROUPES):
        refuser('GROUPES_INVALIDES')
    affectations = {}
    for nom, chemins in politique['groupes'].items():
        if (type(nom) is not str or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', nom)
                or type(chemins) is not list or not chemins):
            refuser('GROUPES_INVALIDES')
        for chemin in chemins:
            if (type(chemin) is not str or '\\' in chemin
                    or PurePosixPath(chemin).is_absolute()
                    or any(p in {'', '.', '..'} for p in chemin.split('/'))
                    or chemin not in sources or chemin in affectations):
                refuser('GROUPES_INVALIDES')
            affectations[chemin] = nom
    if set(affectations) != set(sources):
        refuser('GROUPES_INVALIDES')
    return affectations


def nouvelle_cle(prises):
    """Clés AES-256 indépendantes ; une panne de l'aléatoire fait échouer l'export."""
    for _ in range(16):
        cle = secrets.token_bytes(32)
        if len(cle) == 32 and cle not in prises:
            return cle
    refuser('CLE_INVALIDE')


def preparer_groupes(politique, sources, cle_description):
    valider_groupes(politique, sources)
    groupes, cles = {}, {}
    prises = {cle_description}
    for nom, chemins in politique['groupes'].items():
        identifiant = secrets.token_hex(16)
        if identifiant in groupes:
            refuser('IDENTIFIANT_DUPLIQUE')
        groupes[identifiant] = {'nom': nom, 'sources': sorted(chemins)}
        cle = nouvelle_cle(prises)
        prises.add(cle)
        cles[identifiant] = cle
    return groupes, cles


def preparer_groupes_aleatoires(description, cle_description):
    """Tirer le nombre de groupes puis répartir chaque composante exactement une fois."""
    composantes = sorted(description['composantes'])
    if not composantes:
        return {}, {}
    nombre = 1 + secrets.randbelow(min(MAX_GROUPES, len(composantes)))
    secrets.SystemRandom().shuffle(composantes)
    groupes, cles = {}, {}
    prises = {cle_description}
    identifiants = []
    for numero in range(nombre):
        gid = secrets.token_hex(16)
        if gid in groupes:
            refuser('IDENTIFIANT_DUPLIQUE')
        groupes[gid] = {'nom': f'G{numero + 1}', 'composantes': [composantes[numero]]}
        identifiants.append(gid)
        cle = nouvelle_cle(prises)
        prises.add(cle)
        cles[gid] = cle
    for composante in composantes[nombre:]:
        gid = identifiants[secrets.randbelow(nombre)]
        groupes[gid]['composantes'].append(composante)
    return groupes, cles
