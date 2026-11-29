"""Instrumentation des composantes synchrones, sans réinterpréter les conditions."""

import ast

from .dependances import NOM_MOTEUR
from .execution import Moteur
from .orchestration import ArretOrchestration


class MoteurOrchestre(Moteur):
    def __init__(self, dossier, session, stockage=None):
        super().__init__(dossier, stockage=stockage)
        self.session = session
        # Un générateur suspendu ou une coroutine exigerait une pile par tâche.
        # Refuser ce périmètre avant tout début d'exécution métier.
        for info in self.elements.values():
            if info["type"] == "AsyncFunctionDef" or info.get("generateur") or info.get("generateur_asynchrone"):
                raise ArretOrchestration("ORCHESTRATION_NON_SUPPORTEE")
        self.session.configurer_composantes(set(self.elements) | {'module:'+nom for nom in self.modules})

    def construire(self, identifiant):
        instructions = super().construire(identifiant)
        resultat = []
        for instruction in instructions:
            # Les docstrings et imports de directives conservent leur position.
            if (isinstance(instruction, ast.ImportFrom) and instruction.module == "__future__") or (
                isinstance(instruction, ast.Expr) and isinstance(instruction.value, ast.Constant)
                and isinstance(instruction.value.value, str)
            ):
                resultat.append(instruction)
                continue
            contexte = ast.Call(
                ast.Attribute(ast.Name(NOM_MOTEUR, ast.Load()), "etape", ast.Load()),
                [ast.Constant(identifiant)], [],
            )
            resultat.append(ast.With(items=[ast.withitem(contexte, None)], body=[instruction]))
        return resultat

    def etape(self, identifiant):
        return self.session.etape(identifiant)

    def compiler_fonction(self, info):
        code = super().compiler_fonction(info)
        if code.co_flags & (0x20 | 0x80 | 0x200):
            raise ArretOrchestration("ORCHESTRATION_NON_SUPPORTEE")
        return code

    def initialiser_module(self, module, nom):
        parent = super().initialiser_module
        sortie = self.session.executer_composante(
            self.session.jeton, "module:" + nom,
            lambda: parent(module, nom), genre="module",
        )
        self.session.verifier_sortie(sortie)

    def invoquer(self, identifiant, capture, args, kwargs):
        parent = super().invoquer
        sortie = self.session.executer_composante(
            self.session.jeton, identifiant,
            lambda: parent(identifiant, capture, args, kwargs),
        )
        self.session.verifier_sortie(sortie)
        return sortie.valeur

    def executer(self, *args, **kwargs):
        resultat = super().executer(*args, **kwargs)
        self.session.verifier_fin()
        return resultat
