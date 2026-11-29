"""Contrôle local avant partage ; aucune valeur détectée n'est affichée ni envoyée.

Ce garde-fou complète une revue humaine. Il ne constitue pas un audit de sécurité
exhaustif et ne consulte ni le Trousseau ni les identifiants Git.
"""
import argparse
import ast
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit


DOSSIERS_PRIVES = {
    '.git', '.venv', '.venv-construction', 'venv', '__pycache__', '.pytest_cache',
    '.mypy_cache', '.ruff_cache', '.vscode', '.idea', '.codex', '.agents',
    'node_modules', 'instance', 'publication-privee', 'sources-privees',
    'donnees-privees', 'editeur', 'editeurs', 'cles', 'activations',
    'exports', 'exports-multios', 'build', 'dist',
}
SUFFIXES_PRIVES = {
    '.key', '.pem', '.p12', '.pfx', '.pub', '.db', '.sqlite', '.sqlite3', '.log',
    '.pyc', '.pyo', '.bin', '.exe', '.dll', '.dylib', '.so', '.zip', '.7z',
    '.csv', '.xlsx', '.xls', '.pdf', '.docx', '.pptx', '.o', '.a',
}
MOTIFS = {
    'cle_privee': r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----',
    'jeton_github': r'\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{25,})',
    'cle_aws': r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',
    'cle_api_connue': r'\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|AIza[0-9A-Za-z_-]{30,})',
    'url_identifiants': r'[A-Za-z][A-Za-z0-9+.-]*://[^\s/\x27\x22:@]+:[^\s/\x27\x22@]+@[^\s\x27\x22<>]+',
    'chemin_personnel': r'/(?:Users|home)/[^/\s\x27\x22,]+/',
    'email_personnel': r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b',
}
NOM_SECRET = re.compile(r'(?i)^(?:api_key|apikey|password|passwd|secret|secret_key|access_token|auth_token|token|private_key|client_secret)$')


def exemple_fictif(relatif, categorie, valeur):
    """Exceptions précises et auditées, jamais une exclusion générale de tests/."""
    if relatif == 'tests/test_export_securise.py' and categorie in {'url_identifiants', 'email_personnel'}:
        if categorie == 'email_personnel':
            return valeur == 'secret' + '@exemple.invalid'
        url = urlsplit(valeur.removesuffix('\\n'))
        return (url.scheme == 'https' and url.hostname == 'exemple.invalid'
                and url.username == 'utilisateur' and url.password == 'secret'
                and url.path == '/package.whl')
    if relatif == 'tests/test_multios.py' and categorie == 'chemin_personnel':
        return valeur == '/home/' + 'utilisateur-personnel/'
    return categorie == 'email_personnel' and valeur.endswith('@users.noreply.github.com')


def examiner(relatif, contenu):
    p = Path(relatif)
    problemes, exceptions = [], 0

    def signaler(categorie, ligne=None):
        problemes.append({'fichier': relatif, 'categorie': categorie, 'ligne': ligne})

    if (any(part in DOSSIERS_PRIVES or part.endswith(('.build', '.dist', '.cles', '.paquet', '.export')) for part in p.parts)
            or p.suffix.lower() in SUFFIXES_PRIVES or p.name.startswith('.env')
            or p.name.lower() in {'id_rsa', 'id_ed25519', '.netrc', '.npmrc', 'credentials.json', 'secrets.json', '.ds_store'}
            or p.name.endswith(('-wal', '-shm'))
            or (p.parent.as_posix() == 'docs' and p.name.startswith('resultats_') and p.suffix == '.json')
            or relatif == 'exemples/orchestration/rapport_mesure.json'):
        signaler('fichier_hors_perimetre')
    if len(contenu) > 2 * 1024 * 1024:
        signaler('taille_a_revoir')
        return problemes, exceptions
    try:
        texte = contenu.decode('utf-8')
    except UnicodeError:
        signaler('binaire_ou_encodage_a_revoir')
        return problemes, exceptions
    if '\0' in texte:
        signaler('binaire_a_revoir')
        return problemes, exceptions
    for categorie, motif in MOTIFS.items():
        for occurrence in re.finditer(motif, texte):
            if exemple_fictif(relatif, categorie, occurrence.group()):
                exceptions += 1
            else:
                signaler(categorie, texte.count('\n', 0, occurrence.start()) + 1)
    if p.suffix == '.py':
        try:
            arbre = ast.parse(texte)
        except SyntaxError:
            signaler('python_non_analysable')
        else:
            for n in ast.walk(arbre):
                if isinstance(n, (ast.Assign, ast.AnnAssign)):
                    cibles = n.targets if isinstance(n, ast.Assign) else [n.target]
                    if (isinstance(n.value, ast.Constant) and isinstance(n.value.value, (str, bytes))
                            and len(n.value.value) >= 8
                            and any(isinstance(c, ast.Name) and NOM_SECRET.fullmatch(c.id) for c in cibles)):
                        signaler('constante_sensible_a_revoir', n.lineno)
    return problemes, exceptions


def git(racine, *arguments):
    return subprocess.check_output(['git', '-C', str(racine), *arguments], stderr=subprocess.DEVNULL)


def verifier(racine, index=False):
    racine = Path(racine).resolve()
    # L'index doit appartenir au dépôt demandé, pas à un dépôt parent.
    if Path(git(racine, 'rev-parse', '--show-toplevel').decode().strip()).resolve() != racine:
        raise ValueError('La racine doit être celle du dépôt Git.')
    arguments = ['ls-files', '--cached', '-z']
    if not index:
        arguments += ['--others', '--exclude-standard']
    chemins = sorted(set(n.decode() for n in git(racine, *arguments).split(b'\0') if n))
    liens_index = set()
    for ligne in git(racine, 'ls-files', '--stage', '-z').split(b'\0'):
        if ligne:
            entete, nom = ligne.split(b'\t', 1)
            if entete.split()[0] != b'100644' and entete.split()[0] != b'100755':
                liens_index.add(nom.decode())
    problemes, exceptions = [], 0
    for relatif in chemins:
        p = racine / relatif
        if relatif in liens_index or (not index and p.is_symlink()):
            problemes.append({'fichier': relatif, 'categorie': 'lien_ou_sous_module_a_revoir', 'ligne': None})
            continue
        try:
            contenu = git(racine, 'show', ':' + relatif) if index else p.read_bytes()
        except (OSError, subprocess.CalledProcessError):
            problemes.append({'fichier': relatif, 'categorie': 'lecture_impossible', 'ligne': None})
            continue
        trouves, fictifs = examiner(relatif, contenu)
        problemes.extend(trouves)
        exceptions += fictifs
    return {'mode': 'index' if index else 'candidats', 'fichiers_verifies': len(chemins),
            'signalements': problemes, 'exceptions_fictives_reconnues': exceptions,
            'valeurs_detectees_affichees': False, 'connexion_externe': False,
            'succes': bool(chemins) and not problemes,
            'limite': 'Motifs connus, noms sensibles et quelques constantes Python ; revue humaine nécessaire. Historique non parcouru.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--racine', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--index', action='store_true', help='Contrôler les octets réellement préparés pour le commit')
    args = parser.parse_args()
    try:
        bilan = verifier(args.racine, args.index)
    except (OSError, ValueError, subprocess.CalledProcessError):
        parser.exit(2, 'Contrôle impossible : vérifier la racine et la disponibilité de Git.\n')
    print(json.dumps(bilan, ensure_ascii=False, indent=2))
    return 0 if bilan['succes'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
