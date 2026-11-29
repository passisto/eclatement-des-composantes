"""Description statique des modules et des liens possibles, sans exécution."""

import ast
import __future__
import importlib.util
from pathlib import PurePosixPath
import sys

NOM_MOTEUR = "_eclatement_runtime"
FLAGS_FUTURS = sum(
    getattr(__future__, nom).compiler_flag for nom in __future__.all_feature_names
)


def creer_description(sources, composantes):
    modules = {}
    par_source = {}
    for source, (arbre, flags) in sources.items():
        chemin = PurePosixPath(source)
        paquet = chemin.name == "__init__.py"
        morceaux = list(chemin.parts[:-1] if paquet else chemin.with_suffix("").parts)
        # Un __init__.py à la racine désigne le projet lui-même, pas un module nommé.
        nom = ".".join(morceaux)
        if nom in modules:
            raise ValueError(f"Deux fichiers représentent le même module : {nom!r}.")
        raisons = []
        for node in ast.walk(arbre):
            if isinstance(node, ast.Name) and node.id == NOM_MOTEUR:
                raisons.append(f"Le nom {NOM_MOTEUR} est réservé au moteur.")
            if isinstance(node, ast.Attribute) and node.attr.startswith("__") and not node.attr.endswith("__"):
                raisons.append("Les attributs privés avec transformation de nom (__attribut) ne sont pas pris en charge.")
            if isinstance(node, (ast.Name, ast.arg)):
                identifiant = node.id if isinstance(node, ast.Name) else node.arg
                if identifiant.startswith("__") and not identifiant.endswith("__"):
                    raisons.append("Les noms privés avec transformation de nom (__nom) ne sont pas pris en charge.")
            if getattr(node, "type_params", []):
                raisons.append("Les paramètres de type génériques ne sont pas pris en charge.")
            if isinstance(node, ast.Nonlocal):
                raisons.append("nonlocal n’est pas pris en charge.")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in {"exec", "eval"}:
                    raisons.append("Les appels directs à exec/eval ne sont pas pris en charge.")
            if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                if node.name == NOM_MOTEUR:
                    raisons.append(f"Le nom {NOM_MOTEUR} est réservé au moteur.")
                if node.name.startswith("__") and not node.name.endswith("__"):
                    raisons.append("Les définitions privées avec transformation de nom (__nom) ne sont pas prises en charge.")
            if isinstance(node, ast.arg) and node.arg == NOM_MOTEUR:
                raisons.append(f"Le nom {NOM_MOTEUR} est réservé au moteur.")
            if isinstance(node, ast.alias) and (node.asname or node.name.split(".")[0]) == NOM_MOTEUR:
                raisons.append(f"Le nom {NOM_MOTEUR} est réservé au moteur.")
        modules[nom] = {
            "source": source, "paquet": paquet, "flags_futurs": flags & FLAGS_FUTURS,
            "racines": [c["id"] for c in composantes if c["source"] == source and c["parent_id"] is None],
            "limites_execution": sorted(set(raisons)),
        }
        par_source[source] = nom

    # Paquets implicites (sans __init__.py).
    for nom in list(modules):
        morceaux = nom.split(".")
        for fin in range(1, len(morceaux)):
            parent = ".".join(morceaux[:fin])
            if parent in modules and not modules[parent]["paquet"]:
                raise ValueError(f"Le module {parent} entre en conflit avec un paquet.")
            modules.setdefault(parent, {
                "source": None, "paquet": True, "flags_futurs": 0,
                "racines": [], "limites_execution": [],
            })

    imports = []
    for source, (arbre, _) in sources.items():
        nom = par_source[source]
        paquet = nom if modules[nom]["paquet"] else nom.rpartition(".")[0]
        for node in ast.walk(arbre):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            if isinstance(node, ast.Import):
                cibles = [(alias.name, None) for alias in node.names]
            else:
                cible = node.module or ""
                if node.level:
                    try:
                        cible = importlib.util.resolve_name("." * node.level + cible, paquet)
                    except (ImportError, ValueError):
                        cible = None
                cibles = [(cible, alias.name) for alias in node.names]
            for cible, symbole in cibles:
                sous_module = f"{cible}.{symbole}" if cible and symbole else None
                resolu = sous_module if sous_module in modules else cible
                imports.append({
                    "source": source, "ligne": node.lineno,
                    "instruction": ast.unparse(node), "module_demande": cible,
                    "symbole": symbole,
                    "module_local": resolu if resolu in modules else None,
                    "etat": "local" if resolu in modules else "externe_ou_non_resolu",
                })

    elements = {}
    for composante in composantes:
        info = {k: v for k, v in composante.items() if k != "code"}
        # Les références sont des possibilités, pas une prédiction du chemin exécuté.
        fragment = ast.parse(composante["code"])
        info["appels_possibles"] = sorted({
            ast.unparse(node.func) for node in ast.walk(fragment) if isinstance(node, ast.Call)
        })
        info["noms_lus"] = sorted({
            node.id for node in ast.walk(fragment)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        })
        elements[info["id"]] = info
    return {
        "format": 2, "python": list(sys.version_info[:2]),
        "modules": modules, "imports": imports, "composantes": elements,
    }
