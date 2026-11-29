"""Diagnostic statique prudent : ne jamais importer ni exécuter les sources analysées."""
import ast
import hashlib
import json
from pathlib import Path
import re
import sys
import tokenize

from .contrats import ErreurSecurite, octets_json
from .export_securise import _selection_python
from .plateformes import Cible

MODULES_OS = {
    **{n: {'macos', 'linux'} for n in ('fcntl', 'pwd', 'grp', 'termios', 'resource', 'posix')},
    **{n: {'windows'} for n in ('winreg', 'msvcrt', 'winsound', '_winapi', 'win32api', 'win32com')},
    **{n: {'macos'} for n in ('AppKit', 'Foundation', 'objc')},
}
COMMANDES = {'systemctl': {'linux'}, 'apt-get': {'linux'}, 'osascript': {'macos'},
             'powershell': {'windows'}, 'powershell.exe': {'windows'}, 'cmd.exe': {'windows'}}
INCONNU = object()


def nom_windows_invalide(relatif):
    reserves={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}
    return any(p.split('.')[0].upper() in reserves or any(c in p for c in '<>:"|?*')
               or p.endswith(('.', ' ')) for p in relatif.split('/'))


class Inspecteur:
    def __init__(self, cible, source, locaux):
        self.cible, self.source, self.locaux = cible, source, locaux
        self.alias = {}
        self.problemes = []

    def signaler(self, code, node, message, niveau='avertissement'):
        self.problemes.append({'code': code, 'fichier': self.source,
                               'ligne': getattr(node, 'lineno', None),
                               'niveau': niveau, 'message': message})

    def nom(self, node):
        if isinstance(node, ast.Name):
            return self.alias.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return self.nom(node.value) + '.' + node.attr
        return ''

    def valeur(self, node):
        if isinstance(node, ast.Constant):
            return node.value
        nom = self.nom(node)
        if nom == 'sys.platform':
            return {'macos': 'darwin', 'windows': 'win32', 'linux': 'linux'}[self.cible.os]
        if nom == 'os.name':
            return 'nt' if self.cible.os == 'windows' else 'posix'
        if nom in {'typing.TYPE_CHECKING', 'TYPE_CHECKING'}:
            return False
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            valeurs = [self.valeur(e) for e in node.elts]
            return INCONNU if any(v is INCONNU for v in valeurs) else valeurs
        if isinstance(node, ast.Call) and not node.args and not node.keywords:
            if self.nom(node.func) == 'platform.system':
                return {'macos': 'Darwin', 'windows': 'Windows', 'linux': 'Linux'}[self.cible.os]
            if self.nom(node.func) == 'platform.machine':
                # Ne pas prétendre connaître la casse réelle de chaque interpréteur.
                return INCONNU
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'startswith' and len(node.args) == 1:
            valeur, prefixe = self.valeur(node.func.value), self.valeur(node.args[0])
            if type(valeur) is str and type(prefixe) is str:
                return valeur.startswith(prefixe)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            valeur = self.valeur(node.operand)
            return INCONNU if valeur is INCONNU else not valeur
        if isinstance(node, ast.BoolOp):
            valeurs = [self.valeur(v) for v in node.values]
            if isinstance(node.op, ast.And):
                return False if any(v is not INCONNU and not v for v in valeurs) else (INCONNU if INCONNU in valeurs else True)
            return True if any(v is not INCONNU and v for v in valeurs) else (INCONNU if INCONNU in valeurs else False)
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            a, b = self.valeur(node.left), self.valeur(node.comparators[0])
            if a is INCONNU or b is INCONNU:
                return INCONNU
            try:
                op = node.ops[0]
                if isinstance(op, ast.Eq): return a == b
                if isinstance(op, ast.NotEq): return a != b
                if isinstance(op, ast.In): return a in b
                if isinstance(op, ast.NotIn): return a not in b
            except TypeError:
                return INCONNU
        return INCONNU

    def visiter(self, node, optionnel=False):
        if isinstance(node, ast.If):
            condition = self.valeur(node.test)
            test_os = any(self.nom(n) in {'sys.platform','os.name','platform.system'} for n in ast.walk(node.test))
            if condition is True and test_os and any(isinstance(n, ast.Raise) for n in node.body):
                self.signaler('PLATEFORME_REFUSEE_PAR_SOURCE', node, 'Une garde du programme peut refuser explicitement cet OS.')
            branches = node.body if condition is True else node.orelse if condition is False else node.body + node.orelse
            for enfant in branches:
                self.visiter(enfant, optionnel)
            return
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                nom = alias.name if isinstance(node, ast.Import) else (node.module or '') + '.' + alias.name
                self.alias[alias.asname or (alias.name.split('.')[0] if isinstance(node, ast.Import) else alias.name)] = nom
                racine = (alias.name if isinstance(node, ast.Import) else node.module or '').split('.')[0]
                if isinstance(node, ast.ImportFrom) and node.level:
                    continue
                if racine in self.locaux:
                    continue
                if racine in MODULES_OS and self.cible.os not in MODULES_OS[racine]:
                    self.signaler('MODULE_OS_INCOMPATIBLE', node, 'Module spécifique à une autre plateforme : ' + racine,
                                  'information' if optionnel else 'avertissement')
                elif racine and racine not in sys.stdlib_module_names and racine not in MODULES_OS:
                    self.signaler('DEPENDANCE_A_VERIFIER', node, 'Disponibilité et version à vérifier sur la cible : ' + racine,
                                  'information' if optionnel else 'avertissement')
        if isinstance(node, (ast.Try, ast.TryStar)):
            facultatif = any(h.type is None or any(isinstance(n, ast.Name) and n.id in {'ImportError', 'ModuleNotFoundError', 'Exception'} for n in ast.walk(h.type)) for h in node.handlers)
            for enfant in node.body:
                self.visiter(enfant, optionnel or facultatif)
            for enfant in [*node.handlers, *node.orelse, *node.finalbody]:
                self.visiter(enfant, optionnel)
            return
        if isinstance(node, ast.Call):
            nom = self.nom(node.func)
            if nom.startswith('ctypes.windll') and self.cible.os != 'windows':
                self.signaler('API_OS_INCOMPATIBLE', node, 'API Windows utilisée sur une autre cible.')
            if nom in {'subprocess.run', 'subprocess.call', 'subprocess.check_call', 'subprocess.check_output', 'subprocess.Popen', 'os.system'} and node.args:
                valeur = self.valeur(node.args[0])
                commande = valeur[0] if isinstance(valeur, list) and valeur else valeur
                if type(commande) is str:
                    commande = commande.split()[0] if commande.split() else ''
                    if commande in COMMANDES and self.cible.os not in COMMANDES[commande]:
                        self.signaler('COMMANDE_OS_INCOMPATIBLE', node, 'Commande propre à une autre plateforme : ' + commande)
                else:
                    self.signaler('COMMANDE_DYNAMIQUE', node, 'Commande construite dynamiquement : contrôle manuel nécessaire.')
            if nom in {'__import__', 'importlib.import_module'}:
                self.signaler('IMPORT_DYNAMIQUE', node, 'Import dynamique : disponibilité non prouvée par cette analyse.')
        if isinstance(node, ast.Constant) and type(node.value) is str:
            if self.cible.os == 'windows' and node.value.startswith(('/home/', '/Users/', '/dev/', '/tmp/')):
                self.signaler('CHEMIN_OS_A_ADAPTER', node, 'Chemin absolu de type Unix détecté ; valeur non reproduite dans le rapport.')
            if self.cible.os != 'windows' and re.match(r'^[A-Za-z]:[\\/]', node.value):
                self.signaler('CHEMIN_OS_A_ADAPTER', node, 'Chemin Windows détecté ; valeur non reproduite dans le rapport.')
        for enfant in ast.iter_child_nodes(node):
            self.visiter(enfant, optionnel)


def analyser_compatibilite(source, cibles, exclusions=()):
    source = Path(source).resolve()
    if not source.is_dir() or not cibles or any(type(c) is not Cible for c in cibles) or len(set(cibles)) != len(cibles):
        raise ErreurSecurite('CIBLE_INVALIDE')
    fichiers, ignores = _selection_python(source, exclusions)
    locaux = {p.split('/')[0].removesuffix('.py') for p in fichiers}
    rapports = []
    for cible in cibles:
        problemes = []
        casse = {}
        for relatif in fichiers:
            if cible.os in {'macos', 'windows'}:
                precedent = casse.setdefault(relatif.casefold(), relatif)
                if precedent != relatif:
                    problemes.append({'code': 'COLLISION_CASSE', 'fichier': relatif, 'ligne': None, 'niveau': 'avertissement', 'message': 'Deux chemins ne diffèrent que par la casse.'})
            if cible.os == 'windows' and nom_windows_invalide(relatif):
                problemes.append({'code': 'NOM_FICHIER_WINDOWS', 'fichier': relatif, 'ligne': None, 'niveau': 'avertissement', 'message': 'Nom de fichier non portable vers Windows.'})
            try:
                with tokenize.open(source/relatif) as fichier:
                    arbre = ast.parse(fichier.read(), filename=relatif)
                inspecteur = Inspecteur(cible, relatif, locaux)
                inspecteur.visiter(arbre)
                problemes.extend(inspecteur.problemes)
            except (SyntaxError, UnicodeError, LookupError):
                problemes.append({'code': 'SYNTAXE_NON_ANALYSEE', 'fichier': relatif, 'ligne': None, 'niveau': 'avertissement', 'message': 'Syntaxe ou encodage non analysable avec le Python courant.'})
        for nom in ('requirements.txt', 'pyproject.toml'):
            chemin = source/nom
            if chemin.is_file() and not chemin.is_symlink():
                # Ne jamais importer un backend de construction ou évaluer des marqueurs.
                problemes.append({'code': 'DEPENDANCES_CIBLE_NON_TESTEES', 'fichier': nom, 'ligne': None, 'niveau': 'avertissement', 'message': 'Les dépendances déclarées nécessitent une installation et des tests sur cette cible ; aucune installation effectuée.'})
        uniques = {json.dumps(p, sort_keys=True): p for p in problemes}
        problemes = sorted(uniques.values(), key=lambda p: (p['fichier'], p['ligne'] or 0, p['code']))
        avertissements = sum(p['niveau'] == 'avertissement' for p in problemes)
        rapports.append({'cible': cible.document(), 'identifiant': cible.identifiant,
                         'etat': 'avertissements' if avertissements else 'aucune_incompatibilite_statique_detectee',
                         'avertissements': avertissements, 'diagnostic': problemes,
                         'construction': 'non_effectuee', 'tests_cible': 'non_effectues',
                         'compatibilite_certifiee': False})
    empreintes = dict(fichiers)
    for nom in ('requirements.txt', 'pyproject.toml'):
        if (source/nom).is_file() and not (source/nom).is_symlink():
            empreintes[nom] = hashlib.sha256((source/nom).read_bytes()).hexdigest()
    return {'format': 1, 'empreinte_sources': hashlib.sha256(octets_json(empreintes)).hexdigest(),
            'python_analyse': list(sys.version_info[:2]), 'cibles': rapports,
            'limite': 'Analyse statique sans exécution ; seules des constructions et des tests réels peuvent vérifier les environnements annoncés.'}
