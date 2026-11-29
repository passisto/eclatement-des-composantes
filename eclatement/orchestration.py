"""Chaîne de jetons à usage unique et clés de composantes renouvelées localement."""

from collections import deque
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass
import hashlib
import hmac
import secrets
import threading

from .contrats import ErreurSecurite, octets_json
from .gestion_cles import GestionnaireCles


class ArretOrchestration(BaseException):
    """Ne pas laisser un simple except Exception métier absorber un refus."""

    def __init__(self, code):
        super().__init__(str(ErreurSecurite(code)))


@dataclass(frozen=True, repr=False)
class Jeton:
    session: str
    numero: int
    alea: str
    precedent: str
    evenement: str
    preuve: str


@dataclass(frozen=True, repr=False)
class SortieComposante:
    valeur: object
    jeton: Jeton


class SessionOrchestration:
    def __init__(self, gestionnaire=None, composantes=None, limite=None, fermer_gestionnaire=True):
        if limite is not None and (type(limite) is not int or limite <= 0):
            raise ValueError('La limite facultative doit être un entier positif.')
        self.gestionnaire = gestionnaire or GestionnaireCles()
        self.limite = limite
        self._fermer_gestionnaire = fermer_gestionnaire
        # Cette clé de liaison dure une session et ne chiffre pas les fragments.
        self._cle = secrets.token_bytes(32)
        self._session = secrets.token_hex(16)
        self._numero = 0
        self._jeton = self._creer_jeton(0, '', 'demarrage')
        self._attendu = self._jeton
        self._pile = []
        self._trace = deque(maxlen=256)
        self._erreur = None
        self._fermee = False
        self._fil = threading.get_ident()
        if composantes is not None:
            try:
                self.configurer_composantes(composantes)
            except BaseException:
                self.fermer()
                raise

    def configurer_composantes(self, composantes):
        self._disponible()
        try:
            self.gestionnaire.configurer(composantes)
        except ErreurSecurite as erreur:
            self._arreter(str(erreur))

    @property
    def jeton(self):
        self._disponible()
        return self._jeton

    @property
    def trace(self):
        return deepcopy(list(self._trace))

    @property
    def derniere_transition(self):
        return dict(self._trace[-1]) if self._trace else None

    def bilan(self):
        return {'transitions': self._numero, 'trace_conservee': len(self._trace),
                'cles': self.gestionnaire.bilan()}

    def _arreter(self, code):
        if self._erreur is None:
            self._erreur = code
            self.gestionnaire.revoquer_tout()
        raise ArretOrchestration(self._erreur)

    def _disponible(self):
        if self._erreur:
            raise ArretOrchestration(self._erreur)
        if self._fermee:
            self._arreter('SESSION_TERMINEE')
        if threading.get_ident() != self._fil:
            self._arreter('ORCHESTRATION_NON_SUPPORTEE')

    def _creer_jeton(self, numero, precedent, evenement):
        contenu = {'session': self._session, 'numero': numero,
                   'alea': secrets.token_hex(32), 'precedent': precedent,
                   'evenement': evenement}
        preuve = hmac.digest(self._cle, octets_json(contenu), 'sha256').hex()
        return Jeton(**contenu, preuve=preuve)

    def verifier_jeton(self, jeton):
        self._disponible()
        if type(jeton) is not Jeton:
            self._arreter('JETON_INVALIDE')
        contenu = asdict(jeton)
        preuve = contenu.pop('preuve')
        if type(contenu['numero']) is not int or any(type(v) is not str for k,v in contenu.items() if k!='numero') or type(preuve) is not str:
            self._arreter('JETON_INVALIDE')
        try:
            attendu = hmac.digest(self._cle, octets_json(contenu), 'sha256').hex()
            valide = hmac.compare_digest(preuve, attendu)
            valide = valide and hmac.compare_digest(octets_json(asdict(jeton)),octets_json(asdict(self._attendu)))
        except (ValueError, TypeError, UnicodeError):
            self._arreter('JETON_INVALIDE')
        if not valide:
            self._arreter('JETON_INVALIDE')

    def transition(self, jeton_entree, composante, genre, phase):
        self.verifier_jeton(jeton_entree)
        if self.limite is not None and self._numero >= self.limite:
            self._arreter('LIMITE_TRANSITIONS')
        if (type(composante) is not str or not composante
                or type(genre) is not str or genre not in {'module','appel','composante'}
                or type(phase) is not str or phase not in {'entree','sortie','exception'}):
            self._arreter('ORDRE_INVALIDE')
        if phase!='entree' and (not self._pile or self._pile[-1][:2]!=(composante,genre)):
            self._arreter('ORDRE_INVALIDE')
        try:
            if phase=='entree':
                autorisation = self.gestionnaire.ouvrir(composante,self._session,self._numero+1)
                self.gestionnaire.verifier(autorisation)
            else:
                autorisation = self._pile[-1][2]
                self.gestionnaire.verifier(autorisation,pour_sortie=True)
            evenement = secrets.token_hex(16)
            precedent = hashlib.sha256(octets_json(asdict(jeton_entree))).hexdigest()
            prochain = self._creer_jeton(self._numero+1,precedent,evenement)
            if phase=='entree':
                self._pile.append((composante,genre,autorisation))
            else:
                self.gestionnaire.terminer(autorisation)
                self._pile.pop()
        except ErreurSecurite as erreur:
            self._arreter(str(erreur))
        except Exception:
            self._arreter('CLES_INDISPONIBLES')
        self._numero += 1
        self._jeton = self._attendu = prochain
        self._trace.append({'numero': self._numero, 'composante': composante,
                            'genre': genre, 'phase': phase, 'version': autorisation.version,
                            'profondeur': len(self._pile)})
        return self._jeton

    @contextmanager
    def etape(self, composante, genre='composante'):
        self.transition(self.jeton,composante,genre,'entree')
        try:
            yield
        except BaseException:
            if self._erreur is None:
                self.transition(self.jeton,composante,genre,'exception')
            raise
        else:
            self.transition(self.jeton,composante,genre,'sortie')

    def executer_composante(self, jeton_entree, composante, action, genre='appel'):
        self.verifier_jeton(jeton_entree)
        with self.etape(composante,genre):
            valeur = action()
        sortie = SortieComposante(valeur,self.jeton)
        self.verifier_sortie(sortie)
        return sortie

    def verifier_sortie(self, sortie):
        if type(sortie) is not SortieComposante:
            self._arreter('JETON_INVALIDE')
        self.verifier_jeton(sortie.jeton)

    def verifier_fin(self):
        self.verifier_jeton(self.jeton)
        if self._pile:
            self._arreter('ORDRE_INVALIDE')
        try:
            self.gestionnaire.verifier_etat()
        except ErreurSecurite as erreur:
            self._arreter(str(erreur))

    def fermer(self):
        if self._fermer_gestionnaire:
            self.gestionnaire.fermer()
        self._cle = self._jeton = self._attendu = None
        self._pile.clear()
        self._fermee = True

    def __enter__(self):
        self._disponible()
        return self

    def __exit__(self,*args):
        self.fermer()
