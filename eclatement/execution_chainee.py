"""Moteur strict avec contrôles d'entrée/sortie et signatures métier conservées."""
import ast

from .chainage import AttenteChaine, ChainesExecution, ContinuationChaine
from .dependances import NOM_MOTEUR
from .execution import Moteur


class MoteurChaine(Moteur):
    def __init__(self, dossier, stockage=None, gestionnaire=None):
        super().__init__(dossier, stockage=stockage)
        self.chaines = ChainesExecution(
            set(self.elements) | {'module:' + nom for nom in self.modules}, gestionnaire)

    def construire(self, identifiant):
        instructions = super().construire(identifiant)
        resultat = []
        for instruction in instructions:
            # Conserver la sémantique des docstrings et directives de compilation.
            if (isinstance(instruction, ast.ImportFrom) and instruction.module == '__future__') or (
                    isinstance(instruction, ast.Expr) and isinstance(instruction.value, ast.Constant)
                    and isinstance(instruction.value.value, str)):
                resultat.append(instruction)
                continue
            contexte = ast.Call(ast.Attribute(ast.Name(NOM_MOTEUR, ast.Load()), 'etape', ast.Load()),
                                [ast.Constant(identifiant)], [])
            resultat.append(ast.With(items=[ast.withitem(contexte, None)], body=[instruction]))
        return resultat

    def etape(self, identifiant):
        return self.chaines.etape(identifiant)

    def initialiser_module(self, module, nom):
        parent = super().initialiser_module
        sortie = self.chaines.executer_composante(
            self.chaines.session().jeton, 'module:' + nom,
            lambda: parent(module, nom), genre='module')
        self.chaines.verifier_sortie(sortie)
        return sortie.valeur

    def invoquer(self, identifiant, capture, args, kwargs):
        info = self.elements[identifiant]
        parent = super().invoquer
        if info.get('generateur'):
            return ContinuationChaine(self.chaines, identifiant,
                                      lambda: parent(identifiant, capture, args, kwargs))
        if info['type'] == 'AsyncFunctionDef':
            return AttenteChaine(ContinuationChaine(
                self.chaines, identifiant,
                lambda: parent(identifiant, capture, args, kwargs).__await__()))
        sortie = self.chaines.executer_composante(
            self.chaines.session().jeton, identifiant,
            lambda: parent(identifiant, capture, args, kwargs))
        self.chaines.verifier_sortie(sortie)
        return sortie.valeur

    def fermer(self):
        self.chaines.fermer()
