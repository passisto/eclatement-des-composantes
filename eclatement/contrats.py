"""Contrats fermés pour les intentions et politiques ; aucun code libre."""

import json
import re

CODES_PUBLICS = frozenset({
    "CIBLE_INVALIDE", "CIBLE_INCOMPATIBLE", "AVERTISSEMENTS_A_VALIDER", "ENVIRONNEMENT_CONSTRUCTION_ABSENT",
    "DEPENDANCE_CONSTRUCTION_ABSENTE", "COMPILATION_ECHOUEE", "OUTIL_COMPILATION_ABSENT", "ACTIVATION_INVALIDE",
    "GROUPES_INVALIDES", "CLE_GROUPE_ABSENTE", "NETTOYAGE_TROUSSEAU_INCOMPLET", "NETTOYAGE_EXPORT_INCOMPLET",
    "TROUSSEAU_INDISPONIBLE", "TROUSSEAU_ECHEC", "TROUSSEAU_ACCES_REFUSE",
    "TROUSSEAU_INTERACTION_REQUISE", "CLE_TROUSSEAU_ABSENTE", "CLE_TROUSSEAU_EXISTANTE",
    "IDENTIFIANT_TROUSSEAU_INVALIDE", "DISTRIBUTION_CONTENU_INTERDIT",
    "RESSOURCE_INTERDITE", "SOURCE_NON_PROTEGEABLE", "COMMANDE_NON_AUTORISEE",

    "JSON_INVALIDE", "POLITIQUE_INVALIDE", "INTENTION_INVALIDE", "OPERATION_INTERDITE",
    "SORTIE_INVALIDE", "FICHIER_INACCESSIBLE", "TAILLE_EXCESSIVE", "PAQUET_INVALIDE",
    "DESCRIPTION_INVALIDE", "CLES_DANS_PROJET_INTERDITES", "DESTINATION_EXISTANTE",
    "CLE_INVALIDE", "DESTINATION_INVALIDE", "VERSION_INVALIDE", "IDENTIFIANT_DUPLIQUE",
    "SIGNATURE_INVALIDE", "OBJET_ALTERE", "PAQUET_FERME", "DECHIFFREMENT_REFUSE",
    "FRAGMENT_INTERDIT", "FRAGMENT_INVALIDE", "DEPENDANCE_CRYPTOGRAPHY_ABSENTE",
    "CLES_DANS_PAQUET_INTERDITES", "INTENTION_TROP_LONGUE", "SORTIE_TROP_LONGUE",
    "EXECUTION_ECHOUEE", "OPERATION_ECHOUEE",
    "ORCHESTRATION_REFUSEE", "JETON_INVALIDE",
    "SESSION_TERMINEE", "ORDRE_INVALIDE",
    "LIMITE_TRANSITIONS", "ORCHESTRATION_NON_SUPPORTEE",
    "POLITIQUE_CLES_INVALIDE", "COMPOSANTE_INTERDITE", "HORLOGE_INVALIDE",
    "CLES_INDISPONIBLES", "GESTIONNAIRE_FERME", "AUTORISATION_INVALIDE",
    "CLE_EXPIREE", "CLE_REVOQUEE",
})


class ErreurSecurite(ValueError):
    """Code public fixe : ne pas exposer de contenu métier ou de clé."""

    def __init__(self, code):
        super().__init__(code if type(code) is str and code in CODES_PUBLICS else "OPERATION_ECHOUEE")


def refuser(code):
    raise ErreurSecurite(code)


def json_strict(contenu):
    """Rejeter doublons, NaN et Infinity, même dans les objets imbriqués."""
    def objet(paires):
        resultat = {}
        for cle, valeur in paires:
            if cle in resultat:
                refuser("JSON_INVALIDE")
            resultat[cle] = valeur
        return resultat

    def constante(_):
        refuser("JSON_INVALIDE")

    try:
        return json.loads(contenu, object_pairs_hook=objet, parse_constant=constante)
    except (ValueError, UnicodeError, RecursionError) as erreur:
        raise ErreurSecurite("JSON_INVALIDE") from erreur


def octets_json(objet):
    return json.dumps(objet, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def verifier_descripteur(spec, sortie=False, profondeur=0):
    if profondeur > 8 or not isinstance(spec, dict):
        refuser("POLITIQUE_INVALIDE")
    genre = spec.get("type")
    if sortie and genre == "object":
        if set(spec) != {"type", "properties"} or not isinstance(spec["properties"], dict):
            refuser("POLITIQUE_INVALIDE")
        if not spec["properties"] or len(spec["properties"]) > 64:
            refuser("POLITIQUE_INVALIDE")
        for nom, enfant in spec["properties"].items():
            if not isinstance(nom, str) or not nom or len(nom) > 128:
                refuser("POLITIQUE_INVALIDE")
            verifier_descripteur(enfant, sortie=True, profondeur=profondeur + 1)
        return
    communs = {"type", "enum", "description"} | (set() if sortie else {"default"})
    if "description" in spec and (type(spec["description"]) is not str or len(spec["description"]) > 512):
        refuser("POLITIQUE_INVALIDE")
    if genre == "string":
        permis = communs | {"maxLength"}
        if "maxLength" in spec and (type(spec["maxLength"]) is not int or not 1 <= spec["maxLength"] <= 4096):
            refuser("POLITIQUE_INVALIDE")
    elif genre == "integer":
        permis = communs | {"minimum", "maximum"}
        for borne in ("minimum", "maximum"):
            if borne in spec and type(spec[borne]) is not int:
                refuser("POLITIQUE_INVALIDE")
        if "minimum" in spec and "maximum" in spec and spec["minimum"] > spec["maximum"]:
            refuser("POLITIQUE_INVALIDE")
    elif genre == "boolean":
        permis = communs
    else:
        refuser("POLITIQUE_INVALIDE")
    if set(spec) - permis:
        refuser("POLITIQUE_INVALIDE")
    if "enum" in spec:
        valeurs = spec["enum"]
        if not isinstance(valeurs, list) or not 1 <= len(valeurs) <= 128:
            refuser("POLITIQUE_INVALIDE")
        sans_enum = {k: v for k, v in spec.items() if k not in {"enum", "default"}}
        for valeur in valeurs:
            verifier_valeur(valeur, sans_enum, "POLITIQUE_INVALIDE")
    if "default" in spec:
        verifier_valeur(spec["default"], spec, "POLITIQUE_INVALIDE")


def verifier_valeur(valeur, spec, code="INTENTION_INVALIDE"):
    genre = spec["type"]
    if genre == "string":
        if type(valeur) is not str or len(valeur) > spec.get("maxLength", 4096):
            refuser(code)
    elif genre == "integer":
        # bool est un sous-type de int en Python : le refuser explicitement.
        if type(valeur) is not int:
            refuser(code)
        if "minimum" in spec and valeur < spec["minimum"]:
            refuser(code)
        if "maximum" in spec and valeur > spec["maximum"]:
            refuser(code)
    elif genre == "boolean":
        if type(valeur) is not bool:
            refuser(code)
    else:
        refuser(code)
    if "enum" in spec and not any(type(v) is type(valeur) and v == valeur for v in spec["enum"]):
        refuser(code)
    return valeur


def valider_politique(politique, description):
    """Seule la politique signée fixe les points d'entrée autorisés."""
    if not isinstance(politique, dict) or set(politique) != {"format", "operations"}:
        refuser("POLITIQUE_INVALIDE")
    operations = politique["operations"]
    if type(politique["format"]) is not int or politique["format"] != 1:
        refuser("POLITIQUE_INVALIDE")
    if not isinstance(operations, dict) or not 1 <= len(operations) <= 128:
        refuser("POLITIQUE_INVALIDE")
    for nom, operation in operations.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", nom):
            refuser("POLITIQUE_INVALIDE")
        if not isinstance(operation, dict) or set(operation) != {"module", "fonction", "description", "parametres", "sortie"}:
            refuser("POLITIQUE_INVALIDE")
        module = operation["module"]
        fonction = operation["fonction"]
        if not isinstance(module, str) or module not in description["modules"]:
            refuser("POLITIQUE_INVALIDE")
        if not isinstance(fonction, str) or not fonction.isidentifier() or fonction.startswith("_"):
            refuser("POLITIQUE_INVALIDE")
        racines = description["modules"][module]["racines"]
        definitions = [description["composantes"][i] for i in racines]
        definitions = [c for c in definitions if c.get("nom") == fonction and c.get("type") in {"FunctionDef", "AsyncFunctionDef"}]
        if not definitions:
            refuser("POLITIQUE_INVALIDE")
        if not isinstance(operation["description"], str) or len(operation["description"]) > 512:
            refuser("POLITIQUE_INVALIDE")
        parametres = operation["parametres"]
        if not isinstance(parametres, dict) or len(parametres) > 32:
            refuser("POLITIQUE_INVALIDE")
        for parametre, spec in parametres.items():
            if not parametre.isidentifier() or parametre.startswith("_"):
                refuser("POLITIQUE_INVALIDE")
            verifier_descripteur(spec)
        verifier_descripteur(operation["sortie"], sortie=True)
        if operation["sortie"]["type"] != "object":
            refuser("POLITIQUE_INVALIDE")


def valider_intention(intention, politique):
    if not isinstance(intention, dict) or set(intention) != {"operation", "arguments"}:
        refuser("INTENTION_INVALIDE")
    nom = intention["operation"]
    if not isinstance(nom, str) or nom not in politique["operations"]:
        refuser("OPERATION_INTERDITE")
    operation = politique["operations"][nom]
    arguments = intention["arguments"]
    if not isinstance(arguments, dict) or set(arguments) - operation["parametres"].keys():
        refuser("INTENTION_INVALIDE")
    normalises = {}
    for parametre, spec in operation["parametres"].items():
        if parametre in arguments:
            valeur = arguments[parametre]
        elif "default" in spec:
            valeur = spec["default"]
        else:
            refuser("INTENTION_INVALIDE")
        normalises[parametre] = verifier_valeur(valeur, spec)
    return operation, normalises


def projeter_sortie(resultat, spec):
    """Ne retourner que les champs approuvés ; les autres sont ignorés."""
    if spec["type"] != "object":
        return verifier_valeur(resultat, spec, "SORTIE_INVALIDE")
    if type(resultat) is not dict:
        refuser("SORTIE_INVALIDE")
    sortie = {}
    for nom, enfant in spec["properties"].items():
        if nom not in resultat:
            refuser("SORTIE_INVALIDE")
        sortie[nom] = projeter_sortie(resultat[nom], enfant)
    return sortie
