"""Analyse avec ast : aucun import ni appel du code analysé."""

import ast
import copy
import json
from pathlib import Path
import tempfile
import tokenize
import types

from .dependances import creer_description


class ExtractionError(ValueError):
    """Entrée invalide ou extraction impossible sans perte silencieuse."""


DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
IGNORES = {".git", ".venv", "venv", "__pycache__", "node_modules"}


def rendre(node):
    """Produire un fichier compilable, avec contexte minimal si nécessaire."""
    code = ast.unparse(ast.fix_missing_locations(node)) + "\n"
    try:
        compile(code, "<composante>", "exec")
        return code, None
    except SyntaxError:
        # return, await, break… nécessitent parfois un contexte Python.
        for declaration in ("def contexte_extraction():", "async def contexte_extraction():"):
            enveloppe = declaration + "\n    while True:\n"
            enveloppe += "".join("        " + line + "\n" for line in code.splitlines())
            enveloppe += "        break\n"
            try:
                compile(enveloppe, "<composante>", "exec")
                return (
                    "# Contexte technique ajouté pour conserver une syntaxe valide.\n" + enveloppe,
                    declaration,
                )
            except SyntaxError:
                continue
    raise ExtractionError(
        f"Ligne {getattr(node, 'lineno', '?')} : composante dépendante d’un contexte "
        "qui ne peut pas être isolée automatiquement (par exemple nonlocal)."
    )


def composantes(arbre, code_module=None):
    """Descendre dans les définitions, conserver les autres blocs complets."""
    resultat = []
    codes = {}

    def indexer(code):
        for valeur in code.co_consts:
            if isinstance(valeur, types.CodeType):
                codes[(valeur.co_name, valeur.co_firstlineno)] = valeur
                indexer(valeur)

    if code_module is not None:
        indexer(code_module)

    def visiter(node, parents, parent_id=None):
        extrait = copy.deepcopy(node)
        nom = getattr(node, "name", type(node).__name__)
        chemin = parents + [nom]
        if isinstance(node, DEFINITIONS):
            # Chaque instruction directe est extraite ; le conteneur reste valide.
            extrait.body = [ast.Pass()]
        code, contexte = rendre(extrait)
        identifiant = f"c{len(resultat) + 1:04d}"
        entree = {
            "id": identifiant, "parent_id": parent_id, "enfants": [],
            "type": type(node).__name__, "nom": nom, "parents": parents,
            "ligne_debut": node.lineno, "ligne_fin": node.end_lineno,
            "code": code, "contexte_ajoute": contexte,
        }
        if isinstance(node, DEFINITIONS):
            entree["entete"] = code
            entree["docstring"] = ast.get_docstring(node, clean=False)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            ligne = min([node.lineno] + [d.lineno for d in node.decorator_list])
            original = codes.get((node.name, ligne))
            if original is not None:
                entree.update(
                    variables_libres=list(original.co_freevars),
                    qualname=original.co_qualname,
                    generateur=bool(original.co_flags & 0x20),
                    generateur_asynchrone=bool(original.co_flags & 0x200),
                )
        resultat.append(entree)
        if isinstance(node, DEFINITIONS):
            for enfant in node.body:
                entree["enfants"].append(visiter(enfant, chemin, identifiant))
        return identifiant

    for node in arbre.body:
        visiter(node, [])
    return resultat


def extraire_projet(source, sortie):
    """Préparer toute l'extraction avant de publier un nouveau dossier."""
    source = Path(source).resolve()
    sortie = Path(sortie).absolute()
    if not source.is_dir():
        raise ExtractionError("Le dossier source n’existe pas.")
    if sortie.exists() or sortie.is_symlink():
        raise ExtractionError("Le dossier de sortie existe déjà : aucun écrasement autorisé.")
    if sortie.resolve() == source or source in sortie.resolve().parents:
        raise ExtractionError("Le dossier de sortie doit être en dehors du projet analysé.")
    if not sortie.parent.is_dir():
        raise ExtractionError("Le dossier parent de la sortie doit déjà exister.")

    rapport = []
    sources = {}
    for fichier in sorted(source.rglob("*.py")):
        relatif = fichier.relative_to(source)
        if any(part in IGNORES or part.startswith(".") for part in relatif.parts):
            continue
        if any(part.is_symlink() for part in (fichier, *fichier.parents) if part != source):
            continue
        try:
            with tokenize.open(fichier) as handle:
                texte = handle.read()
            # Vérifie aussi les contraintes de contexte avant l'analyse.
            code_module = compile(texte, str(relatif), "exec", dont_inherit=True)
            arbre = ast.parse(texte, filename=str(relatif))
            extraits = composantes(arbre, code_module)
        except (SyntaxError, UnicodeError, LookupError, ExtractionError) as error:
            raise ExtractionError(f"{relatif} : {error}") from error
        prefixe = relatif.as_posix() + ":"
        for index, extrait in enumerate(extraits, 1):
            extrait["id"] = prefixe + extrait["id"]
            if extrait["parent_id"] is not None:
                extrait["parent_id"] = prefixe + extrait["parent_id"]
            extrait["enfants"] = [prefixe + enfant for enfant in extrait["enfants"]]
            extrait["source"] = relatif.as_posix()
            extrait["fichier"] = (
                Path("composantes") / relatif / f"{index:04d}_{extrait['type']}.py"
            ).as_posix()
            rapport.append(extrait)
        sources[relatif.as_posix()] = (arbre, code_module.co_flags)
    if not rapport:
        raise ExtractionError("Aucune composante Python trouvée dans les fichiers retenus.")
    try:
        description = creer_description(sources, rapport)
    except ValueError as error:
        raise ExtractionError(str(error)) from error

    # Le dossier temporaire est nettoyé en cas d'échec ; la source est en lecture seule.
    with tempfile.TemporaryDirectory(prefix=".extraction-", dir=sortie.parent) as temporaire:
        preparation = Path(temporaire) / "resultat"
        preparation.mkdir()
        for extrait in rapport:
            cible = preparation / extrait["fichier"]
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_text(extrait["code"], encoding="utf-8")
        manifeste = [{key: value for key, value in item.items() if key != "code"} for item in rapport]
        (preparation / "manifest.json").write_text(
            json.dumps(manifeste, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (preparation / "dependances.json").write_text(
            json.dumps(description, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        if sortie.exists():
            raise ExtractionError("La sortie a été créée entre-temps ; opération annulée.")
        preparation.rename(sortie)
    return rapport
