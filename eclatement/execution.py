"""Exécution depuis les fragments : fonctions reconstruites au premier appel.

Ce moteur exécute du vrai Python, avec les droits du processus courant.
Il n'est pas un bac à sable pour du code non fiable.
"""

import ast
import asyncio
from contextlib import contextmanager
import importlib
import importlib.abc
import importlib.resources.abc
import importlib.util
import json
from pathlib import Path
import sys
import threading
import types

from .dependances import NOM_MOTEUR

_ACTIVATION = threading.Lock()


class RessourcesDossier(importlib.resources.abc.TraversableResources):
    """Les ressources restent sur disque ; les modules Python restent fragmentés."""

    def __init__(self, dossier):
        self.dossier = dossier

    def files(self):
        return self.dossier


class ExecutionError(ValueError):
    """Archive invalide ou construction non prise en charge."""


class Moteur(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Chargeur local : les imports externes restent gérés par Python."""

    def __init__(self, dossier, stockage=None):
        self.dossier = Path(dossier).resolve()
        self.stockage = stockage
        if stockage is None:
            try:
                self.description = json.loads((self.dossier / "dependances.json").read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise ExecutionError("Impossible de lire dependances.json ; refaire l’extraction.") from error
        else:
            self.description = stockage.lire_description()
        if not isinstance(self.description, dict) or self.description.get("format") != 2:
            raise ExecutionError("Format incompatible ; refaire l’extraction.")
        if self.description.get("python") != list(sys.version_info[:2]):
            raise ExecutionError("Utiliser la même version majeure et mineure de Python que pour l’extraction.")
        self.modules = self.description.get("modules")
        self.elements = self.description.get("composantes")
        if not isinstance(self.modules, dict) or not isinstance(self.elements, dict):
            raise ExecutionError("Description incomplète ; refaire l’extraction.")
        conflits = set(self.modules) & (set(sys.builtin_module_names) | {"eclatement"})
        if conflits:
            raise ExecutionError(f"Noms de modules réservés : {', '.join(sorted(conflits))}.")
        self.trace = {"modules_initialises": [], "fonctions_chargees": [], "fragments_lus": []}
        self.cache_codes = {}
        self._verrou_codes = threading.RLock()

    def get_filename(self, fullname):
        """Chemin logique d'origine, au même niveau que HTML, CSS et SQL."""
        info = self.modules[fullname]
        relatif = info['source'] or (fullname.replace('.', '/') + '/__init__.py')
        cible = (self.dossier / relatif).resolve()
        if not cible.is_relative_to(self.dossier):
            raise ExecutionError('Un module pointe en dehors du dossier d’extraction.')
        return str(cible)

    def get_data(self, path):
        cible = Path(path).resolve()
        if not cible.is_relative_to(self.dossier):
            raise OSError('Ressource extérieure au dossier d’extraction.')
        return cible.read_bytes()

    def get_resource_reader(self, fullname):
        if fullname not in self.modules or not self.modules[fullname]['paquet']:
            return None
        return RessourcesDossier(Path(self.get_filename(fullname)).parent)

    def find_spec(self, fullname, path=None, target=None):
        if fullname not in self.modules:
            return None
        return importlib.util.spec_from_loader(
            fullname, self, is_package=self.modules[fullname]["paquet"]
        )

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        self.initialiser_module(module, module.__spec__.name)

    def lire_fragment(self, info):
        try:
            if self.stockage is None:
                cible = (self.dossier / info["fichier"]).resolve()
                if not cible.is_relative_to(self.dossier):
                    raise ExecutionError("Un fragment pointe en dehors du dossier d’extraction.")
                texte = cible.read_text(encoding="utf-8")
                nom = str(cible)
            else:
                texte = self.stockage.lire_fragment(info)
                nom = "<fragment-protege>"
            arbre = ast.parse(texte, filename=nom)
        except (OSError, SyntaxError, UnicodeError) as error:
            raise ExecutionError(f"Fragment illisible ou invalide : {info['fichier']}") from error
        if info["id"] not in self.trace["fragments_lus"]:
            self.trace["fragments_lus"].append(info["id"])
        if info["contexte_ajoute"]:
            # Retirer uniquement l'enveloppe technique signalée par l'extraction.
            try:
                return arbre.body[0].body[0].body[:-1]
            except (IndexError, AttributeError) as error:
                raise ExecutionError("Enveloppe de fragment invalide.") from error
        return arbre.body

    def preparer_information(self, info):
        preparer = getattr(self.stockage, 'preparer_information', None)
        return preparer(info) if preparer is not None else info

    def construire(self, identifiant):
        info = self.elements[identifiant]
        if info["type"] not in {"FunctionDef", "AsyncFunctionDef", "ClassDef"}:
            return self.lire_fragment(info)
        info = self.preparer_information(info)
        node = ast.parse(info["entete"]).body[0]
        if info["type"] == "ClassDef":
            node.body = self.corps(info)
        else:
            if info.get("generateur_asynchrone"):
                raise ExecutionError("Les générateurs asynchrones ne sont pas encore pris en charge.")
            node.body = self.relais(info, node)
        return [node]

    def corps(self, info):
        return [node for enfant in info["enfants"] for node in self.construire(enfant)] or [ast.Pass()]

    def relais(self, info, node):
        """Conserver signature, décorateurs et valeurs par défaut sans lire le corps."""
        args = node.args
        positionnels = [ast.Name(arg.arg, ast.Load()) for arg in args.posonlyargs + args.args]
        if args.vararg:
            positionnels.append(ast.Starred(ast.Name(args.vararg.arg, ast.Load()), ast.Load()))
        cles = [ast.Constant(arg.arg) for arg in args.kwonlyargs]
        valeurs = [ast.Name(arg.arg, ast.Load()) for arg in args.kwonlyargs]
        if args.kwarg:
            cles.append(None)
            valeurs.append(ast.Name(args.kwarg.arg, ast.Load()))
        libres = info.get("variables_libres", [])
        capture = ast.Lambda(
            ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
            ast.Tuple([ast.Name(nom, ast.Load()) for nom in libres], ast.Load()),
        )
        appel = ast.Call(
            ast.Attribute(ast.Name(NOM_MOTEUR, ast.Load()), "invoquer", ast.Load()),
            [ast.Constant(info["id"]), capture, ast.Tuple(positionnels, ast.Load()), ast.Dict(cles, valeurs)],
            [],
        )
        if isinstance(node, ast.AsyncFunctionDef):
            appel = ast.Await(appel)
        elif info.get("generateur"):
            appel = ast.YieldFrom(appel)
        corps = [ast.Return(appel)]
        if info.get("docstring") is not None:
            corps.insert(0, ast.Expr(ast.Constant(info["docstring"])))
        return corps

    def initialiser_module(self, module, nom):
        info = self.modules[nom]
        if info["limites_execution"]:
            raise ExecutionError(f"{nom} : {' '.join(info['limites_execution'])}")
        chemin = Path(self.get_filename(nom))
        module.__file__ = str(chemin)
        module.__dict__[NOM_MOTEUR] = self
        if info["paquet"]:
            module.__path__ = [str(chemin.parent)]
        self.trace["modules_initialises"].append(nom)
        instructions = [node for racine in info["racines"] for node in self.construire(racine)]
        arbre = ast.fix_missing_locations(ast.Module(instructions, type_ignores=[]))
        exec(compile(arbre, str(chemin), "exec", flags=info["flags_futurs"], dont_inherit=True), module.__dict__)

    def compiler_fonction(self, info):
        info = self.preparer_information(info)
        node = ast.parse(info["entete"]).body[0]
        node.body = self.corps(info)
        # Les valeurs par défaut et décorateurs ont déjà été traités par le relais.
        node.decorator_list = []
        node.returns = None
        node.args.defaults = []
        node.args.kw_defaults = [None] * len(node.args.kwonlyargs)
        for argument in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
            argument.annotation = None
        if node.args.vararg:
            node.args.vararg.annotation = None
        if node.args.kwarg:
            node.args.kwarg.annotation = None
        libres = info.get("variables_libres", [])
        # Une fonction englobante compilée (jamais exécutée) préserve les cellules
        # lexicales des fonctions imbriquées et de __class__ pour super().
        fabrique = ast.FunctionDef(
            name="_fabrique_extraction",
            args=ast.arguments(posonlyargs=[], args=[ast.arg(nom) for nom in libres],
                               kwonlyargs=[], kw_defaults=[], defaults=[]),
            body=([ast.Global([node.name])] if node.name not in libres else []) + [node],
            decorator_list=[], type_params=[],
        )
        arbre = ast.fix_missing_locations(ast.Module([fabrique], type_ignores=[]))
        flags = next(m["flags_futurs"] for m in self.modules.values() if m["source"] == info["source"])
        try:
            code_module = compile(arbre, info["fichier"], "exec", flags=flags, dont_inherit=True)
        except SyntaxError as error:
            raise ExecutionError(f"Reconstitution impossible pour {info['nom']} : {error.msg}") from error
        code_fabrique = next(c for c in code_module.co_consts if isinstance(c, types.CodeType))
        code = next(c for c in code_fabrique.co_consts if isinstance(c, types.CodeType) and c.co_name == node.name)
        return code.replace(co_qualname=info.get("qualname", node.name))

    def invoquer(self, identifiant, capture, args, kwargs):
        info = self.elements[identifiant]
        # Verrouiller la compilation, jamais l'exécution des fonctions métier.
        with self._verrou_codes:
            if identifiant not in self.cache_codes:
                self.cache_codes[identifiant] = self.compiler_fonction(info)
                self.trace["fonctions_chargees"].append({
                    "id": identifiant, "source": info["source"],
                    "nom": info.get("qualname", info["nom"]),
                })
            code = self.cache_codes[identifiant]
        cellules = dict(zip(capture.__code__.co_freevars, capture.__closure__ or ()))
        manquantes = set(code.co_freevars) - cellules.keys()
        if manquantes:
            raise ExecutionError(f"Contexte lexical non pris en charge pour {info['nom']} : {sorted(manquantes)}")
        fermeture = tuple(cellules[nom] for nom in code.co_freevars)
        # Réutiliser le code, sans retenir indéfiniment les cellules de chaque appel.
        fonction = types.FunctionType(
            code, capture.__globals__, info["nom"], closure=fermeture or None
        )
        return fonction(*args, **kwargs)

    @contextmanager
    def activer(self):
        """Garder le chargeur disponible pendant toute la vie d'une application.

        Un export par processus ; les requêtes de cet export peuvent être
        concurrentes. Ne fermer le contexte qu'après la fin de ces requêtes.
        """
        if not _ACTIVATION.acquire(blocking=False):
            raise ExecutionError('Un seul contexte d’exécution de fragments peut être actif par processus.')
        racines = {nom.split('.')[0] for nom in self.modules if nom}
        def local(nom):
            return nom.split('.')[0] in racines
        sauvegarde = {nom: valeur for nom, valeur in sys.modules.items() if local(nom)}
        ancien_meta = list(sys.meta_path)
        ancien_path = list(sys.path)
        try:
            for nom in sauvegarde:
                sys.modules.pop(nom, None)
            sys.meta_path.insert(0, self)
            # Le moteur a priorité ; les ressources sont à la racine exportée.
            sys.path.insert(0, str(self.dossier))
            yield self
        finally:
            for nom in list(sys.modules):
                if local(nom):
                    sys.modules.pop(nom, None)
            sys.modules.update(sauvegarde)
            sys.meta_path[:] = ancien_meta
            sys.path[:] = ancien_path
            _ACTIVATION.release()

    def executer(self, module, fonction=None, arguments=None, argv=None):
        """Exécuter un point d'entrée, puis restaurer le registre des imports.

        Cette opération est prévue pour un processus dédié, pas pour des appels
        simultanés dans un serveur multithread.
        """
        if module not in self.modules or not module:
            raise ExecutionError(f"Module d’entrée inconnu : {module!r}.")
        if fonction is None and arguments:
            raise ExecutionError("Les arguments nommés nécessitent --fonction.")
        noms_locaux = set(self.modules) - {""}
        sauvegarde = {nom: valeur for nom, valeur in sys.modules.items() if nom in noms_locaux}
        ancien_main = sys.modules.get("__main__")
        ancien_argv = sys.argv
        for nom in noms_locaux:
            sys.modules.pop(nom, None)
        sys.meta_path.insert(0, self)
        sys.argv = [module] + list(argv or [])
        try:
            if fonction is None:
                paquet = module.rpartition(".")[0]
                if paquet:
                    importlib.import_module(paquet)
                cible = types.ModuleType("__main__")
                cible.__package__ = paquet
                cible.__spec__ = self.find_spec(module)
                sys.modules["__main__"] = cible
                self.initialiser_module(cible, module)
                return None
            cible = importlib.import_module(module)
            appel = getattr(cible, fonction, None)
            if not callable(appel):
                raise ExecutionError(f"Fonction introuvable : {module}.{fonction}.")
            resultat = appel(**(arguments or {}))
            if isinstance(resultat, types.CoroutineType):
                resultat = asyncio.run(resultat)
            if isinstance(resultat, (types.GeneratorType, types.AsyncGeneratorType)):
                raise ExecutionError("Le point d’entrée doit consommer son générateur avant de retourner.")
            return resultat
        finally:
            sys.argv = ancien_argv
            sys.meta_path.remove(self)
            for nom in noms_locaux:
                sys.modules.pop(nom, None)
            sys.modules.update(sauvegarde)
            if ancien_main is None:
                sys.modules.pop("__main__", None)
            else:
                sys.modules["__main__"] = ancien_main

    def ecrire_trace(self, destination):
        cible = Path(destination)
        if cible.exists():
            raise ExecutionError("Le fichier de trace existe déjà ; choisir un nouveau nom.")
        with cible.open("x", encoding="utf-8") as fichier:
            json.dump(self.trace, fichier, ensure_ascii=False, indent=2)
            fichier.write("\n")
