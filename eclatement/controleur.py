"""Frontière entre une intention non fiable et le moteur de code signé."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io

from .contrats import (
    ErreurSecurite, json_strict, octets_json, projeter_sortie,
    refuser, valider_intention,
)
from .execution import Moteur
from .orchestration import ArretOrchestration

MAX_INTENTION = 16 * 1024
MAX_SORTIE = 64 * 1024


class FluxMuet(io.TextIOBase):
    """Ne pas conserver ni transmettre les print internes du programme."""

    def write(self, texte):
        return len(texte)


def lire_intention(contenu):
    if not isinstance(contenu, (bytes, str)):
        refuser("INTENTION_INVALIDE")
    try:
        taille = len(contenu.encode("utf-8")) if isinstance(contenu, str) else len(contenu)
    except UnicodeError as erreur:
        raise ErreurSecurite("INTENTION_INVALIDE") from erreur
    if taille > MAX_INTENTION:
        refuser("INTENTION_TROP_LONGUE")
    return json_strict(contenu)


class Controleur:
    """Autorisation par catalogue signé ; pas encore d'identité ni de licence."""

    def __init__(self, paquet):
        self.paquet = paquet

    def catalogue_public(self):
        if self.paquet.ferme:
            refuser("PAQUET_FERME")
        return deepcopy({
            nom: {"description": op["description"], "parametres": op["parametres"]}
            for nom, op in self.paquet.politique["operations"].items()
        })

    def valider(self, contenu):
        """Retourner une intention normalisée sans créer le moteur métier."""
        if self.paquet.ferme:
            refuser("PAQUET_FERME")
        intention = lire_intention(contenu)
        _, arguments = valider_intention(intention, self.paquet.politique)
        return {"operation": intention["operation"], "arguments": arguments}

    def executer(self, contenu, session=None):
        intention = self.valider(contenu)
        operation = self.paquet.politique["operations"][intention["operation"]]
        arguments = intention["arguments"]
        try:
            # Ne pas rendre les chemins, sources, événements ou traces internes.
            with redirect_stdout(FluxMuet()), redirect_stderr(FluxMuet()):
                if session is None:
                    moteur = Moteur(self.paquet.dossier, stockage=self.paquet)
                else:
                    from .execution_orchestree import MoteurOrchestre
                    moteur = MoteurOrchestre(self.paquet.dossier, session, stockage=self.paquet)
                resultat = moteur.executer(operation["module"], operation["fonction"], arguments)
                sortie = projeter_sortie(resultat, operation["sortie"])
                if len(octets_json(sortie)) > MAX_SORTIE:
                    refuser("SORTIE_TROP_LONGUE")
                return sortie
        except ArretOrchestration as erreur:
            raise ErreurSecurite(str(erreur)) from None
        except ErreurSecurite:
            raise
        except (Exception, SystemExit) as erreur:
            # L'erreur métier détaillée peut révéler le code ; seul un code fixe sort.
            raise ErreurSecurite("EXECUTION_ECHOUEE") from erreur
