"""Règles publiques d'un paquet distribuable, sans clef ni graphe métier."""
import re
from pathlib import Path, PurePosixPath

from .contrats import ErreurSecurite

SUPPORT = '_support_protege'
RUNTIME = ('execution.py', 'dependances.py', 'contrats.py', 'protection.py',
           'programme_protege.py', 'trousseau.py', 'distribution.py', 'runtime_securise.py',
           'execution_chainee.py', 'chainage.py', 'orchestration.py', 'gestion_cles.py', 'plateformes.py', 'activation.py')
TECHNIQUES = {'lancer.py', 'requirements_moteur.txt', 'README_UTILISATION.md', SUPPORT + '/__init__.py',
              *(SUPPORT + '/' + nom for nom in RUNTIME)}
TECHNIQUES_CHAINAGE = TECHNIQUES - {SUPPORT + '/plateformes.py', SUPPORT + '/activation.py'}
TECHNIQUES_HISTORIQUES = TECHNIQUES_CHAINAGE - {SUPPORT + '/' + n for n in (
    'execution_chainee.py', 'chainage.py', 'orchestration.py', 'gestion_cles.py')}
DOSSIERS_EXCLUS = {'.git', '.venv', 'venv', '__pycache__', 'node_modules', 'tests', 'test',
                  '__tests__', 'instance', 'docs', 'exemples', 'examples', 'outils',
                  '.pytest_cache', '.mypy_cache', '.ruff_cache', 'composantes',
                  '_moteur_eclate', '_support_protege'}
SUFFIXES_INTERDITS = {'.py', '.pyc', '.pyo', '.key', '.pem', '.p12', '.pfx', '.db', '.sqlite', '.sqlite3'}
NOMS_INTERDITS = {'manifest.json', 'dependances.json', 'credentials.json', 'secrets.json',
                 'id_rsa', 'id_ed25519', '.ds_store'}


def exclu(relatif):
    p = PurePosixPath(relatif)
    return (any(part.casefold() in DOSSIERS_EXCLUS or part.startswith('.') for part in p.parts)
            or p.name.casefold().startswith(('test_', 'tester_')) or p.name.casefold().endswith('_test.py')
            or p.name.casefold() == 'conftest.py')


def ressource_autorisee(relatif):
    p = PurePosixPath(relatif)
    bas = p.name.lower()
    return (not p.is_absolute() and '..' not in p.parts and '\\' not in relatif
            and bool(p.parts) and not exclu(relatif) and p.suffix.lower() not in SUFFIXES_INTERDITS
            and bas not in NOMS_INTERDITS and not bas.startswith('.env')
            and not bas.endswith(('.sqlite3-wal', '.sqlite3-shm', '.db-wal', '.db-shm'))
            and p.parts[0].casefold() not in {SUPPORT, '.eclatement'} and p.name.casefold() != 'lancer.py')


def controler_distribution(dossier, ressources=(), historique=False, avant_multios=False):
    """Audit de fichiers, pas preuve de l'absence de secrets dans un contenu arbitraire."""
    dossier = Path(dossier).resolve()
    techniques = TECHNIQUES_HISTORIQUES if historique else TECHNIQUES_CHAINAGE if avant_multios else TECHNIQUES
    attendus = set(ressources)
    if any(not ressource_autorisee(r) for r in attendus):
        raise ErreurSecurite('RESSOURCE_INTERDITE')
    dossiers = {'.eclatement', '.eclatement/objets', SUPPORT}
    for nom in techniques | attendus:
        dossiers.update(p.as_posix() for p in PurePosixPath(nom).parents if p.as_posix() != '.')
    anomalies, fichiers, objets = [], 0, 0
    if any(not (dossier/n).is_file() for n in techniques | {'.eclatement/index.json', '.eclatement/signature.bin'}):
        raise ErreurSecurite('DISTRIBUTION_CONTENU_INTERDIT')
    for p in dossier.rglob('*'):
        relatif = p.relative_to(dossier).as_posix()
        if p.is_symlink():
            anomalies.append(relatif)
        elif p.is_file():
            fichiers += 1
            objet = re.fullmatch(r'\.eclatement/objets/[a-f0-9]{32}\.bin', relatif)
            if objet:
                objets += 1
            elif relatif not in techniques | {'.eclatement/index.json', '.eclatement/signature.bin'} | attendus:
                anomalies.append(relatif)
        elif not p.is_dir() or relatif not in dossiers:
            anomalies.append(relatif)
    if anomalies:
        raise ErreurSecurite('DISTRIBUTION_CONTENU_INTERDIT')
    return {'fichiers': fichiers, 'objets_chiffres': objets, 'fichiers_inattendus': 0,
            'limite': 'Contrôle de structure ; les ressources explicitement retenues doivent être revues par l’éditeur.'}


def manifeste_natif(dossier, publique):
    """Valider l'inventaire natif signé ET son lien avec l'index du paquet chiffré."""
    import hashlib
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from .contrats import json_strict
    from .protection import MAX_INDEX, lire_limite, chemin_interne
    dossier = Path(dossier).resolve()
    manifeste, signature = dossier/'natif.json', dossier/'natif.sig'
    if not manifeste.exists() and not signature.exists():
        return None
    brut = lire_limite(manifeste, MAX_INDEX)
    try:
        Ed25519PublicKey.from_public_bytes(publique).verify(lire_limite(signature, 64), brut)
    except (InvalidSignature, ValueError):
        raise ErreurSecurite('SIGNATURE_INVALIDE') from None
    document = json_strict(brut)
    if (type(document) is not dict or set(document) != {'format','index_sha256','inventaire','cible','compilation'}
            or document['format'] != 1 or type(document['inventaire']) is not dict
            or not document['inventaire'] or document['compilation'] != 'moteur_uniquement'):
        raise ErreurSecurite('PAQUET_INVALIDE')
    if hashlib.sha256(lire_limite(dossier/'.eclatement/index.json', MAX_INDEX)).hexdigest() != document['index_sha256']:
        raise ErreurSecurite('OBJET_ALTERE')
    for relatif, attendu in document['inventaire'].items():
        if type(attendu) is not str or not re.fullmatch('[a-f0-9]{64}', attendu):
            raise ErreurSecurite('PAQUET_INVALIDE')
        cible = chemin_interne(dossier, relatif)
        if (dossier/relatif).is_symlink() or not cible.is_file():
            raise ErreurSecurite('OBJET_ALTERE')
        h = hashlib.sha256()
        with cible.open('rb') as fichier:
            for bloc in iter(lambda: fichier.read(1024*1024), b''):
                h.update(bloc)
        if h.hexdigest() != attendu:
            raise ErreurSecurite('OBJET_ALTERE')
    # Les données créées par l'application restent possibles ; un nouveau fichier
    # de code ne doit pas contourner l'inventaire signé lors d'un lancement normal.
    for fichier in dossier.rglob('*'):
        relatif = fichier.relative_to(dossier).as_posix()
        if fichier.is_file() and fichier.suffix.lower() in {'.py','.pyc','.pyo','.pyd','.so','.dylib','.dll','.exe','.bin'}:
            objet_chiffre = re.fullmatch(r'\.eclatement/objets/[a-f0-9]{32}\.bin',relatif)
            if relatif not in document['inventaire'] and not objet_chiffre and relatif != '.eclatement/signature.bin':
                raise ErreurSecurite('DISTRIBUTION_CONTENU_INTERDIT')
    return document


def controler_natif(dossier, document):
    dossier = Path(dossier).resolve()
    attendus = set(document['inventaire']) | {'natif.json', 'natif.sig', '.eclatement/index.json', '.eclatement/signature.bin'}
    for p in dossier.rglob('*'):
        rel = p.relative_to(dossier).as_posix()
        if p.is_symlink() or (p.is_file() and rel not in attendus and not re.fullmatch(r'\.eclatement/objets/[a-f0-9]{32}\.bin', rel)):
            raise ErreurSecurite('DISTRIBUTION_CONTENU_INTERDIT')
    return {'fichiers_inattendus': 0, 'moteur_compile': True, 'compilation_metier': False}
