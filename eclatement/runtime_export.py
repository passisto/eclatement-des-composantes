"""Moteur embarqué d'un export : imports Python normaux, corps différés et ressources."""

import ast
import atexit
import importlib.machinery
import os
from pathlib import Path
import sys
import types

from .contrats import ErreurSecurite
from .dependances import NOM_MOTEUR
from .execution_orchestree import MoteurOrchestre
from .orchestration import ArretOrchestration,SessionOrchestration
from .programme_protege import ProgrammeProtege
from .protection import chemin_interne,lire_limite

_ETATS = {}


class MoteurExport(MoteurOrchestre):
    def initialiser_namespace(self,namespace,source):
        nom = next(n for n,m in self.modules.items() if m['source']==source)
        info = self.modules[nom]
        chemin = self.stockage.racine/source
        def action():
            namespace['__file__'] = str(chemin)
            namespace[NOM_MOTEUR] = self
            if info['paquet']:
                namespace['__path__'] = [str(chemin.parent)]
            self.trace['modules_initialises'].append(nom)
            instructions = [node for racine in info['racines'] for node in self.construire(racine)]
            arbre = ast.fix_missing_locations(ast.Module(instructions,type_ignores=[]))
            exec(compile(arbre,str(chemin),'exec',flags=info['flags_futurs'],dont_inherit=True),namespace)
        sortie = self.session.executer_composante(self.session.jeton,'module:'+nom,action,genre='module')
        self.session.verifier_sortie(sortie)


class EtatExport:
    def __init__(self,racine):
        self.racine = Path(racine).resolve()
        dossier_cles = Path(os.environ.get('ECLATEMENT_CLES',str(self.racine.parent/(self.racine.name+'.cles')))).resolve()
        if dossier_cles.is_relative_to(self.racine):
            raise ErreurSecurite('CLES_DANS_PROJET_INTERDITES')
        self.session = None
        self.paquet = ProgrammeProtege(self.racine,
            lire_limite(dossier_cles/'chiffrement.key',32),
            lire_limite(dossier_cles/'verification.pub',32))
        description = self.paquet.lire_description()
        if description['python']!=list(sys.version_info[:2]):
            self.paquet.fermer()
            raise ErreurSecurite('DESCRIPTION_INVALIDE')
        self.moteur = None
        if description['modules']:
            self.session = SessionOrchestration()
            try:
                self.moteur = MoteurExport(self.paquet.dossier,self.session,stockage=self.paquet)
            except BaseException:
                self.fermer()
                raise
        atexit.register(self.fermer)

    def fermer(self):
        if self.session is not None:
            self.session.fermer()
        if self.paquet is not None and not self.paquet.ferme:
            self.paquet.fermer()
        atexit.unregister(self.fermer)


def obtenir_etat(racine):
    cle = str(Path(racine).resolve())
    if cle not in _ETATS:
        _ETATS[cle] = EtatExport(cle)
    return _ETATS[cle]


def charger(namespace,source,racine):
    try:
        etat = obtenir_etat(racine)
        if source not in etat.paquet.document['modules'] or etat.paquet.document['modules'][source]['mode']!='eclate' or etat.moteur is None:
            raise ErreurSecurite('FRAGMENT_INTERDIT')
        etat.moteur.initialiser_namespace(namespace,source)
    except (ErreurSecurite,ArretOrchestration) as erreur:
        raise SystemExit('Erreur eclatement : '+str(erreur)) from None


def lancer(racine,arguments):
    import argparse
    parser = argparse.ArgumentParser(description='Lancer un script du logiciel exporté après vérification.')
    entree = parser.add_mutually_exclusive_group(required=True)
    entree.add_argument('--script')
    entree.add_argument('--module', help='Équivalent de python -m pour un module du dossier exporté')
    parser.add_argument('arguments',nargs=argparse.REMAINDER)
    args = parser.parse_args(arguments)
    racine = Path(racine).resolve()
    try:
        etat = obtenir_etat(racine)
        if args.module:
            if not all(p.isidentifier() for p in args.module.split('.')):
                raise ErreurSecurite('FRAGMENT_INTERDIT')
            chemin_module = args.module.replace('.', '/')
            possibles = (chemin_module+'.py', chemin_module+'/__main__.py')
            if not any(p in etat.paquet.document['modules'] for p in possibles):
                raise ErreurSecurite('FRAGMENT_INTERDIT')
        else:
            cible = (racine/args.script).absolute()
            relatif = cible.resolve().relative_to(racine).as_posix()
            if relatif not in etat.paquet.document['modules']:
                raise ErreurSecurite('FRAGMENT_INTERDIT')
            chemin_interne(racine,relatif)
    except (ErreurSecurite,ValueError) as erreur:
        code = str(erreur) if isinstance(erreur,ErreurSecurite) else 'FRAGMENT_INTERDIT'
        raise SystemExit('Erreur eclatement : '+code) from None
    transmis = args.arguments[1:] if args.arguments[:1]==['--'] else args.arguments
    if args.module:
        import runpy
        sys.argv = [args.module,*transmis]
        sys.path.insert(0,str(racine))
        runpy.run_module(args.module,run_name='__main__',alter_sys=True)
        return
    sys.argv = [args.script,*transmis]
    # Comme python chemin/script.py : son dossier est en tête, le cwd reste inchangé.
    sys.path.insert(0,str(cible.parent))
    principal = types.ModuleType('__main__')
    principal.__file__ = str(cible)
    principal.__package__ = None
    principal.__spec__ = None
    principal.__loader__ = importlib.machinery.SourceFileLoader('__main__',str(cible))
    sys.modules['__main__'] = principal
    if etat.paquet.document['modules'][relatif]['mode']=='eclate':
        charger(principal.__dict__,relatif,racine)
    else:
        code = principal.__loader__.get_code('__main__')
        exec(code,principal.__dict__)
