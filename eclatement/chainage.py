"""Chaînage des étapes réelles, isolé par thread ou tâche asyncio.

Les jetons ne sont ni des paramètres métier ni des clés AES. Le gestionnaire
partagé conserve les clés d'autorisation renouvelées ; aucune valeur n'est loguée.
"""
import asyncio
from collections import deque
from contextlib import contextmanager
import threading
import weakref

from .contrats import ErreurSecurite
from .gestion_cles import GestionnaireCles
from .orchestration import ArretOrchestration, SessionOrchestration, SortieComposante


class ChainesExecution:
    def __init__(self, composantes, gestionnaire=None):
        self.gestionnaire = gestionnaire or GestionnaireCles()
        self._sessions = weakref.WeakKeyDictionary()
        self._verrou = threading.RLock()
        self._trace = deque(maxlen=256)
        self._transitions = 0
        self._contextes = 0
        self._ferme = False
        self._erreur = None
        try:
            self.gestionnaire.configurer(composantes)
        except BaseException:
            self.gestionnaire.fermer()
            raise

    def _arreter(self, erreur):
        with self._verrou:
            if self._erreur is None:
                self._erreur = str(erreur)
                self.gestionnaire.revoquer_tout()
        raise ArretOrchestration(self._erreur) from None

    def session(self):
        if self._erreur is not None:
            raise ArretOrchestration(self._erreur)
        if self._ferme:
            raise ArretOrchestration('SESSION_TERMINEE')
        try:
            self.gestionnaire.verifier_etat()
        except ErreurSecurite as erreur:
            self._arreter(erreur)
        try:
            contexte = asyncio.current_task()
        except RuntimeError:
            contexte = None
        contexte = contexte if contexte is not None else threading.current_thread()
        with self._verrou:
            if contexte not in self._sessions:
                self._sessions[contexte] = SessionOrchestration(
                    gestionnaire=self.gestionnaire, fermer_gestionnaire=False)
                self._contextes += 1
            return self._sessions[contexte]

    def transition(self, composante, genre, phase):
        session = self.session()
        # Le jeton émis par la transition précédente est transmis tel quel.
        try:
            suivant = session.transition(session.jeton, composante, genre, phase)
        except ArretOrchestration as erreur:
            self._arreter(erreur)
        with self._verrou:
            self._transitions += 1
            self._trace.append({**session.derniere_transition, 'transition_globale': self._transitions})
        return suivant

    @contextmanager
    def etape(self, composante, genre='composante'):
        self.transition(composante, genre, 'entree')
        try:
            yield
        except BaseException:
            # Résoudre à nouveau le contexte : un générateur peut avoir été repris
            # dans un autre thread. Ses cadres autorisés sont transférés explicitement.
            session = self.session()
            if session._erreur is None:
                self.transition(composante, genre, 'exception')
            raise
        else:
            self.transition(composante, genre, 'sortie')

    def executer_composante(self, jeton_entree, composante, action, genre='appel'):
        try:
            self.session().verifier_jeton(jeton_entree)
        except ArretOrchestration as erreur:
            self._arreter(erreur)
        with self.etape(composante, genre):
            valeur = action()
        sortie = SortieComposante(valeur, self.session().jeton)
        self.verifier_sortie(sortie)
        return sortie

    def verifier_sortie(self, sortie):
        try:
            self.session().verifier_sortie(sortie)
        except ArretOrchestration as erreur:
            self._arreter(erreur)

    def detacher(self, profondeur):
        session = self.session()
        if type(profondeur) is not int or not 0 <= profondeur <= len(session._pile):
            self._arreter('ORDRE_INVALIDE')
        cadres = tuple(session._pile[profondeur:])
        del session._pile[profondeur:]
        return cadres

    def rattacher(self, cadres):
        session = self.session()
        try:
            presents = {c[2].appel for c in session._pile}
            for composante, genre, autorisation in cadres:
                if (composante != autorisation.composante or genre not in {'composante', 'appel', 'module'}
                        or autorisation.appel in presents):
                    self._arreter('ORDRE_INVALIDE')
                self.gestionnaire.verifier(autorisation, pour_sortie=True)
                presents.add(autorisation.appel)
        except ErreurSecurite as erreur:
            self._arreter(erreur)
        except (TypeError, ValueError, AttributeError):
            self._arreter('ORDRE_INVALIDE')
        session._pile.extend(cadres)

    def verifier_fin(self):
        self.session()  # Contrôle aussi une révocation commune à tous les contextes.
        with self._verrou:
            for session in list(self._sessions.values()):
                if session._pile:
                    self._arreter('ORDRE_INVALIDE')

    @property
    def trace(self):
        with self._verrou:
            return [dict(e) for e in self._trace]

    def bilan(self):
        with self._verrou:
            return {'actif': True, 'transitions': self._transitions,
                    'contextes_crees': self._contextes, 'trace_conservee': len(self._trace),
                    'cles': self.gestionnaire.bilan()}

    def fermer(self):
        with self._verrou:
            self._ferme = True
            for session in list(self._sessions.values()):
                session.fermer()
            self._sessions.clear()
            self._trace.clear()
        self.gestionnaire.fermer()


class ContinuationChaine:
    """Contrôler chaque next/send/throw/close sans laisser la pile du demandeur ouverte.

    Les cadres suspendus gardent leurs autorisations d'origine. Les jetons, eux,
    restent ceux du contexte qui reprend réellement le générateur ou la coroutine.
    """
    def __init__(self, chaines, composante, fabrique):
        self.chaines, self.composante = chaines, composante
        self._fabrique = fabrique
        self._iterateur = None
        self._cadres = ()
        self._verrou = threading.Lock()

    def __iter__(self):
        return self

    def __next__(self):
        return self._avancer('__next__')

    def send(self, valeur):
        return self._avancer('send', valeur)

    def throw(self, *args):
        return self._avancer('throw', *args)

    def close(self):
        return self._avancer('close')

    def _avancer(self, methode, *args):
        if not self._verrou.acquire(blocking=False):
            raise ValueError('generator already executing')
        try:
            with self.chaines.etape(self.composante, 'appel'):
                session = self.chaines.session()
                profondeur = len(session._pile)
                self.chaines.rattacher(self._cadres)
                self._cadres = ()
                try:
                    if self._iterateur is None:
                        self._iterateur = self._fabrique()
                        self._fabrique = None
                    return getattr(self._iterateur, methode)(*args)
                finally:
                    self._cadres = self.chaines.detacher(profondeur)
        finally:
            self._verrou.release()


class AttenteChaine:
    def __init__(self, continuation):
        self.continuation = continuation

    def __await__(self):
        return self.continuation
