"""Clés par composante, rotation atomique et autorisations d'appels en mémoire."""

from dataclasses import asdict, dataclass
import hmac
import math
import secrets
import threading
import time

from .contrats import ErreurSecurite, octets_json


@dataclass(frozen=True)
class PolitiqueCles:
    validite: float = 3600
    renouvellement: float = 900
    reprises: tuple = (5, 30, 60, 300)

    def __post_init__(self):
        def positif(v):
            return type(v) in (int, float) and math.isfinite(v) and v > 0
        if (not positif(self.validite) or not positif(self.renouvellement)
                or self.renouvellement >= self.validite
                or type(self.reprises) is not tuple or not self.reprises
                or not all(positif(v) for v in self.reprises)):
            raise ErreurSecurite('POLITIQUE_CLES_INVALIDE')


class HorlogeLocale:
    """Avancer sans revenir en arrière, y compris après un ajustement UTC."""

    def __init__(self, murale=time.time, monotone=time.monotonic):
        self.murale, self.monotone = murale, monotone
        self._dernier_mono = monotone()
        self._dernier = murale()

    def __call__(self):
        mono = self.monotone()
        self._dernier = max(self.murale(), self._dernier + max(0, mono-self._dernier_mono))
        self._dernier_mono = mono
        return self._dernier


@dataclass(frozen=True, repr=False)
class Autorisation:
    composante: str
    version: int
    session: str
    numero: int
    appel: str
    creation: float
    expiration: float
    preuve: str


class GestionnaireCles:
    """Les appels déjà autorisés peuvent finir ; aucune clé expirée n'en ouvre un nouveau."""

    def __init__(self, politique=None, horloge=None, generateur=secrets.token_bytes, automatique=True):
        self.politique = politique or PolitiqueCles()
        if type(self.politique) is not PolitiqueCles:
            raise ErreurSecurite('POLITIQUE_CLES_INVALIDE')
        self.horloge = horloge or HorlogeLocale()
        self.generateur = generateur
        self.automatique = automatique
        self._verrou = threading.RLock()
        self._stop, self._reveil = threading.Event(), threading.Event()
        self._thread = None
        self._composantes = None
        self._versions = {}
        self._courante = None
        self._numero = 0
        self._appels = {}
        self._dernier = None
        self._prochain = None
        self._echecs = 0
        self._echecs_consecutifs = 0
        self._ferme = False
        self._defaut = None

    def _disponible(self):
        if self._defaut:
            raise ErreurSecurite(self._defaut)
        if self._ferme:
            raise ErreurSecurite('GESTIONNAIRE_FERME')

    def _instant(self):
        try:
            maintenant = self.horloge()
        except Exception:
            raise ErreurSecurite('HORLOGE_INVALIDE') from None
        if (type(maintenant) not in (int, float) or not math.isfinite(maintenant)
                or self._dernier is not None and maintenant < self._dernier):
            raise ErreurSecurite('HORLOGE_INVALIDE')
        self._dernier = maintenant
        return maintenant

    def configurer(self, composantes):
        noms = frozenset(composantes)
        if not noms or any(type(n) is not str or not n for n in noms):
            raise ErreurSecurite('COMPOSANTE_INTERDITE')
        with self._verrou:
            self._disponible()
            if self._composantes is not None:
                if noms != self._composantes:
                    raise ErreurSecurite('COMPOSANTE_INTERDITE')
                return
            self._composantes = noms
            self._actualiser(self._instant(), initial=True)
            if self._courante is None:
                raise ErreurSecurite('CLES_INDISPONIBLES')
            if self.automatique:
                self._thread = threading.Thread(target=self._boucle, name='renouvellement-cles', daemon=True)
                self._thread.start()

    def _purger(self, maintenant):
        for version, lot in list(self._versions.items()):
            if maintenant >= lot['expiration'] and lot['references'] == 0:
                del self._versions[version]

    def _actualiser(self, maintenant, initial=False):
        self._purger(maintenant)
        if not initial and self._prochain is not None and maintenant < self._prochain:
            return
        # Le lot reste privé jusqu'à sa création complète et sa validation.
        try:
            utilises = {cle for lot in self._versions.values() for cle in lot['cles'].values()}
            cles = {}
            for composante in sorted(self._composantes):
                for tentative in range(3):
                    cle = self.generateur(32)
                    if type(cle) is bytes and len(cle) == 32 and cle not in utilises:
                        break
                else:
                    raise ValueError('Generation indisponible')
                utilises.add(cle)
                cles[composante] = cle
            maintenant = self._instant()
        except ErreurSecurite:
            raise
        except Exception:
            self._echecs += 1
            self._echecs_consecutifs += 1
            delai = self.politique.reprises[min(self._echecs_consecutifs-1, len(self.politique.reprises)-1)]
            instant_echec = self._instant()
            self._purger(instant_echec)
            self._prochain = instant_echec + delai
            return
        self._numero += 1
        self._versions[self._numero] = {
            'cles': cles, 'creation': maintenant,
            'expiration': maintenant+self.politique.validite, 'references': 0, 'revoquee': False,
        }
        self._courante = self._numero
        self._prochain = maintenant+self.politique.renouvellement
        self._echecs_consecutifs = 0

    def entretenir(self):
        with self._verrou:
            self._disponible()
            if self._composantes is not None:
                self._actualiser(self._instant())

    def ouvrir(self, composante, session, numero):
        with self._verrou:
            self._disponible()
            if type(composante) is not str or self._composantes is None or composante not in self._composantes:
                raise ErreurSecurite('COMPOSANTE_INTERDITE')
            if type(session) is not str or not session or type(numero) is not int or numero < 1:
                raise ErreurSecurite('AUTORISATION_INVALIDE')
            maintenant = self._instant()
            self._actualiser(maintenant)
            maintenant = self._instant()
            lot = self._versions.get(self._courante)
            if lot is None or maintenant >= lot['expiration']:
                raise ErreurSecurite('CLES_INDISPONIBLES')
            if lot['revoquee']:
                raise ErreurSecurite('CLE_REVOQUEE')
            contenu = {'composante': composante, 'version': self._courante,
                       'session': session, 'numero': numero, 'appel': secrets.token_hex(16),
                       'creation': maintenant, 'expiration': lot['expiration']}
            preuve = hmac.digest(lot['cles'][composante], octets_json(contenu), 'sha256').hex()
            autorisation = Autorisation(**contenu, preuve=preuve)
            self._appels[autorisation.appel] = autorisation
            lot['references'] += 1
            return autorisation

    def verifier(self, autorisation, pour_sortie=False):
        with self._verrou:
            self._disponible()
            if type(autorisation) is not Autorisation:
                raise ErreurSecurite('AUTORISATION_INVALIDE')
            try:
                attendu = self._appels.get(autorisation.appel)
                lot = self._versions.get(autorisation.version)
                if attendu is None or lot is None:
                    raise ErreurSecurite('AUTORISATION_INVALIDE')
                if lot['revoquee']:
                    raise ErreurSecurite('CLE_REVOQUEE')
                contenu = asdict(autorisation)
                preuve = contenu.pop('preuve')
                tag = hmac.digest(lot['cles'][autorisation.composante], octets_json(contenu), 'sha256').hex()
                if not hmac.compare_digest(preuve, tag) or not hmac.compare_digest(octets_json(asdict(attendu)), octets_json(asdict(autorisation))):
                    raise ErreurSecurite('AUTORISATION_INVALIDE')
            except ErreurSecurite:
                raise
            except (KeyError, TypeError, ValueError, UnicodeError):
                raise ErreurSecurite('AUTORISATION_INVALIDE') from None
            if not pour_sortie and self._instant() >= autorisation.expiration:
                raise ErreurSecurite('CLE_EXPIREE')

    def terminer(self, autorisation):
        with self._verrou:
            self.verifier(autorisation, pour_sortie=True)
            del self._appels[autorisation.appel]
            self._versions[autorisation.version]['references'] -= 1
            self._purger(self._instant())

    def revoquer(self, version):
        with self._verrou:
            self._disponible()
            if version in self._versions:
                self._versions[version]['revoquee'] = True

    def revoquer_tout(self):
        with self._verrou:
            self._defaut = 'CLE_REVOQUEE'
            self._stop.set()
            self._reveil.set()

    def verifier_etat(self):
        with self._verrou:
            self._disponible()

    def bilan(self):
        with self._verrou:
            return {'generations': self._numero, 'renouvellements': max(0,self._numero-1),
                    'versions_conservees': len(self._versions), 'autorisations_en_cours': len(self._appels),
                    'echecs_renouvellement': self._echecs}

    def reveiller(self):
        self._reveil.set()

    def _boucle(self):
        while not self._stop.is_set():
            try:
                with self._verrou:
                    self._disponible()
                    maintenant = self._instant()
                    self._actualiser(maintenant)
                    delai = max(0.01, min(1.0, self._prochain-maintenant))
            except ErreurSecurite as erreur:
                with self._verrou:
                    if not self._ferme:
                        self._defaut = str(erreur)
                break
            self._reveil.wait(delai)
            self._reveil.clear()

    def fermer(self):
        with self._verrou:
            self._ferme = True
            self._stop.set()
            self._reveil.set()
            self._versions.clear()
            self._appels.clear()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)

    def __enter__(self):
        self._disponible()
        return self

    def __exit__(self, *args):
        self.fermer()
