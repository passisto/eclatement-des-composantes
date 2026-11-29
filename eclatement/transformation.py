"""Exporter un logiciel complet sans exécuter son code et sans modifier la source."""

import fnmatch
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile

from .analyse_mixte import analyser
from .programme_protege import ecrire_programme,empreinte
from .protection import generer_cles,lire_cle
from .publication import publier
from .modeles import source_moteur

SUPPORT = '_eclatement_support'
RESERVES = {SUPPORT,'.eclatement','lancer_eclate.py','rapport_transformation.json','requirements_eclatement.txt'}
EXCLUS = {'.git','.venv','venv','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache'}
EMBARQUES = ('execution.py','dependances.py','execution_orchestree.py','orchestration.py',
             'gestion_cles.py','contrats.py','protection.py','programme_protege.py','runtime_export.py')

AMORCE = r'''def _eclatement_amorce():
    import sys as _sys
    import os as _os
    _ns = _eclatement_amorce.__globals__
    _ns.pop("_eclatement_amorce", None)
    _racine = _os.path.abspath(_ns["__file__"]).replace("\\", "/").rsplit("/", PROFONDEUR)[0]
    _anciens = _sys.path[:]
    def _normaliser(p):
        return p.replace("\\", "/").rstrip("/").casefold() if _sys.platform == "win32" else p.replace("\\", "/").rstrip("/")
    _r = _normaliser(_racine)
    _prefixes = [_normaliser(_sys.prefix), _normaliser(_sys.base_prefix)]
    def _fiable(p):
        n = _normaliser(p)
        absolu = n.startswith("/") or len(n) > 2 and n[1] == ":"
        return absolu and (not (n == _r or n.startswith(_r + "/")) or any(n == x or n.startswith(x + "/") for x in _prefixes))
    _sys.path[:] = [p for p in _anciens if _fiable(p)]
    try:
        import importlib.util as _util
        import hashlib as _hashlib
        _nom = "_eclatement_support_" + _hashlib.sha256(_racine.encode()).hexdigest()[:16]
        if _nom not in _sys.modules:
            _spec = _util.spec_from_file_location(_nom, _racine + "/_eclatement_support/__init__.py", submodule_search_locations=[_racine + "/_eclatement_support"])
            _module = _util.module_from_spec(_spec)
            _sys.modules[_nom] = _module
            try:
                _spec.loader.exec_module(_module)
            except BaseException:
                _sys.modules.pop(_nom, None)
                raise
        _module = _sys.modules[_nom]
    except ModuleNotFoundError as _erreur:
        if (_erreur.name or "").split(".")[0] in {"cryptography", "cffi", "_cffi_backend"}:
            raise SystemExit("Installer les dependances de requirements_eclatement.txt dans ce Python.") from None
        raise
    finally:
        _sys.path[:] = _anciens
    ACTION
_eclatement_amorce()
'''


class TransformationError(ValueError):
    pass


def inventorier(source):
    fichiers = {}
    repertoires = []
    ignores = []
    for parent,dirs,noms in os.walk(source,followlinks=False):
        dirs.sort()
        noms.sort()
        parent = Path(parent)
        for nom in list(dirs):
            p = parent/nom
            rel = p.relative_to(source).as_posix()
            if nom in EXCLUS:
                dirs.remove(nom)
                ignores.append(rel+'/')
            elif p.is_symlink():
                raise TransformationError('Lien de dossier non pris en charge : '+rel)
            else:
                repertoires.append(rel)
        for nom in noms:
            p = parent/nom
            rel = p.relative_to(source).as_posix()
            if nom in EXCLUS or p.suffix in {'.pyc','.pyo'}:
                ignores.append(rel)
                continue
            if p.is_symlink():
                if p.suffix=='.py' or p.resolve().suffix=='.py':
                    raise TransformationError('Lien Python non pris en charge : '+rel)
                fichiers[rel] = {'type':'lien','cible':os.readlink(p)}
            elif p.is_file():
                fichiers[rel] = {'type':'fichier','sha256':empreinte(p),'mode':stat.S_IMODE(p.stat().st_mode)}
            else:
                raise TransformationError('Fichier spécial non pris en charge : '+rel)
    return fichiers,sorted(repertoires),sorted(ignores)


def verifier_emplacement_cles(cles,source,sortie):
    outil = Path(__file__).resolve().parents[1]
    for racine in (source,sortie.resolve(),outil):
        if cles.is_relative_to(racine):
            raise TransformationError('Les clés doivent être hors des sources, de la sortie et du programme d’éclatement. Utiliser --cles.')
    if any((p/'.git').exists() for p in (cles,*cles.parents)):
        raise TransformationError('Les clés doivent être hors de tout dépôt Git. Utiliser --cles.')
    if cles.exists() or cles.is_symlink():
        raise TransformationError('Le dossier de clés existe déjà : choisir un nouveau nom avec --cles.')
    if not cles.parent.is_dir():
        raise TransformationError('Le parent du dossier de clés doit exister.')


def transformer(source,sortie,cles=None,conserver=()):
    source = Path(source).resolve()
    sortie = Path(sortie).absolute()
    if not source.is_dir():
        raise TransformationError('Le dossier source n’existe pas.')
    if sortie.exists() or sortie.is_symlink():
        raise TransformationError('La sortie existe déjà : aucun écrasement autorisé.')
    if sortie.resolve().is_relative_to(source) or not sortie.parent.is_dir():
        raise TransformationError('La sortie doit être extérieure à la source et son parent doit exister.')
    cles = Path(cles).resolve() if cles else sortie.resolve().with_name(sortie.name+'.cles')
    verifier_emplacement_cles(cles,source,sortie)
    if any((source/nom).exists() or (source/nom).is_symlink() for nom in RESERVES):
        raise TransformationError('La source utilise un nom réservé à l’export : '+', '.join(sorted(RESERVES)))
    inventaire,repertoires,ignores = inventorier(source)
    python = {nom:source/nom for nom,info in inventaire.items() if nom.endswith('.py') and info['type']=='fichier' and 'node_modules' not in Path(nom).parts}
    if not python:
        raise TransformationError('Aucun fichier source Python retenu.')
    for motif in conserver:
        if not any(fnmatch.fnmatchcase(nom,motif) for nom in python):
            raise TransformationError('Aucun fichier Python ne correspond à --conserver '+motif)
    decisions,description,fragments = analyser(python,conserver)
    # Les dépendances vendoriées sont copiées telles quelles, jamais analysées.
    for nom,info in inventaire.items():
        if nom.endswith('.py') and nom not in decisions:
            decisions[nom] = {'mode':'conserve','raisons':['Dépendance vendoriée conservée entière.']}
    rapport = {'format':1,'python':list(sys.version_info[:2]),'modules':decisions,
               'fichiers_copies':[nom for nom in inventaire if nom not in decisions or decisions[nom]['mode']=='conserve'],
               'exclusions_techniques':ignores,
               'modules_eclates':sum(d['mode']=='eclate' for d in decisions.values()),
               'modules_conserves':sum(d['mode']=='conserve' for d in decisions.values()),
               'composantes':len(description['composantes']),
               'limites':['Analyse statique conservatrice, sans preuve pour tout Python.',
                          'Modules conservés lisibles ; contrôle détaillé limité aux modules éclatés.',
                          'Les dépendances externes et l’environnement doivent rester compatibles.',
                          'Introspection, auto-modification, packaging et callbacks indirects demandent une validation spécifique.']}
    cles_publiees = False
    attendu_cles = {}
    try:
        with tempfile.TemporaryDirectory(prefix='.export-',dir=sortie.parent) as tmp, tempfile.TemporaryDirectory(prefix='.cles-',dir=cles.parent) as tmp_cles:
            preparation = Path(tmp)/'logiciel'
            preparation.mkdir()
            for relatif in repertoires:
                (preparation/relatif).mkdir(parents=True,exist_ok=True)
            for relatif,info in inventaire.items():
                src,cible = source/relatif,preparation/relatif
                cible.parent.mkdir(parents=True,exist_ok=True)
                if relatif in decisions and decisions[relatif]['mode']=='eclate':
                    action = '_module.charger(_ns, '+repr(relatif)+', _racine)'
                    code = AMORCE.replace('PROFONDEUR',str(len(Path(relatif).parts))).replace('ACTION',action)
                    with src.open('rb') as f:
                        premiere = f.readline()
                    cible.write_bytes((premiere if premiere.startswith(b'#!') else b'')+code.encode('utf-8'))
                    shutil.copystat(src,cible)
                elif info['type']=='lien':
                    cible.symlink_to(info['cible'])
                else:
                    shutil.copy2(src,cible)
                    if empreinte(cible)!=info['sha256']:
                        raise TransformationError('La copie diffère de la source : '+relatif)
            support = preparation/SUPPORT
            support.mkdir()
            (support/'__init__.py').write_text('from .runtime_export import charger, lancer\n',encoding='utf-8')
            for nom in EMBARQUES:
                shutil.copy2(source_moteur(nom),support/nom)
            lanceur = AMORCE.replace('PROFONDEUR','1').replace('ACTION','_module.lancer(_racine, _sys.argv[1:])')
            (preparation/'lancer_eclate.py').write_text(lanceur,encoding='utf-8')
            (preparation/'requirements_eclatement.txt').write_text((Path(__file__).resolve().parents[1]/'requirements.txt').read_text(),encoding='utf-8')
            (preparation/'rapport_transformation.json').write_text(json.dumps(rapport,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            proteges = {nom:empreinte(preparation/nom) for nom in decisions}
            for p in support.rglob('*.py'):
                proteges[p.relative_to(preparation).as_posix()] = empreinte(p)
            for nom in ('lancer_eclate.py','requirements_eclatement.txt','rapport_transformation.json'):
                proteges[nom] = empreinte(preparation/nom)
            privees = Path(tmp_cles)/'cles'
            generer_cles(privees)
            ecrire_programme(preparation/'.eclatement',description,fragments,proteges,decisions,
                             lire_cle(privees/'chiffrement.key',privee=True),lire_cle(privees/'signature.key',privee=True))
            if inventorier(source)!=(inventaire,repertoires,ignores):
                raise TransformationError('La source a changé pendant la conversion ; recommencer sur une source stable.')
            for relatif in reversed(repertoires):
                shutil.copystat(source/relatif,preparation/relatif)
            attendu_cles = {p.name:empreinte(p) for p in privees.iterdir()}
            publier(privees,cles)
            cles_publiees = True
            publier(preparation,sortie)
    except BaseException:
        # Ne retirer que nos trois clés, jamais un dossier modifié par un tiers.
        if cles_publiees and cles.is_dir() and {p.name for p in cles.iterdir()}==set(attendu_cles):
            if all(p.is_file() and not p.is_symlink() and empreinte(p)==attendu_cles[p.name] for p in cles.iterdir()):
                for p in cles.iterdir():
                    p.unlink()
                cles.rmdir()
        raise
    return {**rapport,'sortie':str(sortie),'cles':str(cles)}
