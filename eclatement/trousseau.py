"""Stockage AES dans le Trousseau macOS par les API natives, sans secret en argv.

Le Trousseau protège le stockage local ; l'identité d'un interpréteur Python
n'est pas une identité applicative forte. Un processus autorisé reçoit la clé.
"""
import ctypes
from contextlib import contextmanager
import re
import sys
import threading

from .contrats import ErreurSecurite

SERVICE = 'local.eclatement-des-composantes.aes.v1'
_VERROU = threading.RLock()


def verifier_identifiant(identifiant):
    if type(identifiant) is not str or not re.fullmatch('[a-f0-9]{32}', identifiant):
        raise ErreurSecurite('IDENTIFIANT_TROUSSEAU_INVALIDE')


class TrousseauMacOS:
    def __init__(self, service=SERVICE):
        self.service = service
        if sys.platform != 'darwin':
            raise ErreurSecurite('TROUSSEAU_INDISPONIBLE')
        try:
            self.cf = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
            self.sec = ctypes.CDLL('/System/Library/Frameworks/Security.framework/Security')
            self._signatures()
        except (OSError, AttributeError):
            raise ErreurSecurite('TROUSSEAU_INDISPONIBLE') from None

    def _signatures(self):
        p = ctypes.c_void_p
        for nom, args, retour in (
            ('CFStringCreateWithCString', [p, ctypes.c_char_p, ctypes.c_uint32], p),
            ('CFDataCreate', [p, p, ctypes.c_long], p),
            ('CFDataGetLength', [p], ctypes.c_long),
            ('CFDataGetBytePtr', [p], p),
            ('CFDictionaryCreate', [p, ctypes.POINTER(p), ctypes.POINTER(p), ctypes.c_long, p, p], p),
            ('CFGetTypeID', [p], ctypes.c_ulong),
            ('CFDataGetTypeID', [], ctypes.c_ulong),
            ('CFRelease', [p], None),
        ):
            fonction = getattr(self.cf, nom)
            fonction.argtypes, fonction.restype = args, retour
        for nom, args in (
            ('SecItemAdd', [p, ctypes.POINTER(p)]),
            ('SecItemCopyMatching', [p, ctypes.POINTER(p)]),
            ('SecItemDelete', [p]),
            ('SecKeychainGetUserInteractionAllowed', [ctypes.POINTER(ctypes.c_ubyte)]),
            ('SecKeychainSetUserInteractionAllowed', [ctypes.c_ubyte]),
        ):
            fonction = getattr(self.sec, nom)
            fonction.argtypes, fonction.restype = args, ctypes.c_int32

    def _constante(self, nom, cf=False):
        return ctypes.c_void_p.in_dll(self.cf if cf else self.sec, nom).value

    @staticmethod
    def _statut(status):
        if status == 0:
            return
        code = {-25300: 'CLE_TROUSSEAU_ABSENTE', -25299: 'CLE_TROUSSEAU_EXISTANTE',
                -25308: 'TROUSSEAU_INTERACTION_REQUISE', -25293: 'TROUSSEAU_ACCES_REFUSE',
                -128: 'TROUSSEAU_ACCES_REFUSE'}.get(status, 'TROUSSEAU_ECHEC')
        raise ErreurSecurite(code)

    @contextmanager
    def _requete(self, identifiant, cle=None, lecture=False):
        verifier_identifiant(identifiant)
        possedes = []
        def chaine(texte):
            ref = self.cf.CFStringCreateWithCString(None, texte.encode('utf-8'), 0x08000100)
            if not ref:
                raise ErreurSecurite('TROUSSEAU_ECHEC')
            possedes.append(ref)
            return ref
        try:
            entrees = [('kSecClass', self._constante('kSecClassGenericPassword')),
                       ('kSecAttrService', chaine(self.service)), ('kSecAttrAccount', chaine(identifiant))]
            if cle is not None:
                if type(cle) is not bytes or len(cle) != 32:
                    raise ErreurSecurite('CLE_INVALIDE')
                buffer = ctypes.create_string_buffer(cle)
                valeur = self.cf.CFDataCreate(None, buffer, len(cle))
                if not valeur:
                    raise ErreurSecurite('TROUSSEAU_ECHEC')
                possedes.append(valeur)
                entrees.extend([('kSecValueData', valeur), ('kSecAttrLabel', chaine('Éclatement · ' + identifiant)),
                                ('kSecAttrSynchronizable', self._constante('kCFBooleanFalse', cf=True))])
            if lecture:
                entrees.extend([('kSecReturnData', self._constante('kCFBooleanTrue', cf=True)),
                                ('kSecMatchLimit', self._constante('kSecMatchLimitOne'))])
            keys = (ctypes.c_void_p * len(entrees))(*(self._constante(k) for k, _ in entrees))
            values = (ctypes.c_void_p * len(entrees))(*(v for _, v in entrees))
            # Pas de callbacks : nos références restent vivantes jusqu'à la fin de l'appel.
            requete = self.cf.CFDictionaryCreate(None, keys, values, len(entrees), None, None)
            if not requete:
                raise ErreurSecurite('TROUSSEAU_ECHEC')
            possedes.append(requete)
            yield requete
        finally:
            for ref in reversed(possedes):
                self.cf.CFRelease(ref)

    @contextmanager
    def _sans_dialogue(self):
        # Empêcher une boîte de dialogue cachée de bloquer une commande ou un test.
        # L'API classique nécessite ce réglage global, restauré dans finally.
        with _VERROU:
            ancien = ctypes.c_ubyte()
            self._statut(self.sec.SecKeychainGetUserInteractionAllowed(ctypes.byref(ancien)))
            self._statut(self.sec.SecKeychainSetUserInteractionAllowed(False))
            try:
                yield
            finally:
                self._statut(self.sec.SecKeychainSetUserInteractionAllowed(ancien.value))

    def ajouter(self, identifiant, cle):
        with self._requete(identifiant, cle=cle) as requete, self._sans_dialogue():
            self._statut(self.sec.SecItemAdd(requete, None))

    def lire(self, identifiant):
        resultat = ctypes.c_void_p()
        try:
            with self._requete(identifiant, lecture=True) as requete, self._sans_dialogue():
                self._statut(self.sec.SecItemCopyMatching(requete, ctypes.byref(resultat)))
            if (not resultat.value or self.cf.CFGetTypeID(resultat) != self.cf.CFDataGetTypeID()
                    or self.cf.CFDataGetLength(resultat) != 32):
                raise ErreurSecurite('CLE_INVALIDE')
            return ctypes.string_at(self.cf.CFDataGetBytePtr(resultat), 32)
        finally:
            if resultat.value:
                self.cf.CFRelease(resultat)

    def supprimer(self, identifiant):
        """Supprimer uniquement cet identifiant dans le service propre à l'outil."""
        with self._requete(identifiant) as requete, self._sans_dialogue():
            status = self.sec.SecItemDelete(requete)
            if status == -25300:
                return False
            if status == -25244:
                # L'outil Apple sait retirer une entrée créée par un autre binaire
                # du même compte. Aucun secret n'est passé en argument ni demandé.
                import subprocess
                try:
                    resultat = subprocess.run(['/usr/bin/security', 'delete-generic-password',
                        '-s', self.service, '-a', identifiant], capture_output=True, timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    raise ErreurSecurite('TROUSSEAU_ECHEC') from None
                if resultat.returncode:
                    raise ErreurSecurite('TROUSSEAU_ECHEC')
                return True
            self._statut(status)
            return True


class CoffreWindows:
    """Credential Manager du compte courant ; jamais une clé dans un fichier livré."""
    def __init__(self, service=SERVICE):
        self.service = service
        if sys.platform != 'win32':
            raise ErreurSecurite('TROUSSEAU_INDISPONIBLE')
        self.api = ctypes.WinDLL('Advapi32.dll', use_last_error=True)
        class FILETIME(ctypes.Structure):
            _fields_ = [('bas', ctypes.c_uint32), ('haut', ctypes.c_uint32)]
        class CREDENTIAL(ctypes.Structure):
            _fields_ = [('Flags', ctypes.c_uint32), ('Type', ctypes.c_uint32),
                        ('TargetName', ctypes.c_wchar_p), ('Comment', ctypes.c_wchar_p),
                        ('LastWritten', FILETIME), ('CredentialBlobSize', ctypes.c_uint32),
                        ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)), ('Persist', ctypes.c_uint32),
                        ('AttributeCount', ctypes.c_uint32), ('Attributes', ctypes.c_void_p),
                        ('TargetAlias', ctypes.c_wchar_p), ('UserName', ctypes.c_wchar_p)]
        self.structure = CREDENTIAL
        self.pointeur = ctypes.POINTER(CREDENTIAL)
        self.api.CredReadW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(self.pointeur)]
        self.api.CredReadW.restype = ctypes.c_int
        self.api.CredWriteW.argtypes = [self.pointeur, ctypes.c_uint32]
        self.api.CredWriteW.restype = ctypes.c_int
        self.api.CredDeleteW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32]
        self.api.CredDeleteW.restype = ctypes.c_int
        self.api.CredFree.argtypes = [ctypes.c_void_p]
        self.api.CredFree.restype = None

    def _nom(self, identifiant):
        verifier_identifiant(identifiant)
        return self.service + ':' + identifiant

    @staticmethod
    def _erreur():
        numero = ctypes.get_last_error()
        raise ErreurSecurite('CLE_TROUSSEAU_ABSENTE' if numero == 1168 else
                            'TROUSSEAU_ACCES_REFUSE' if numero in {5, 1312} else 'TROUSSEAU_ECHEC')

    def lire(self, identifiant):
        resultat = self.pointeur()
        if not self.api.CredReadW(self._nom(identifiant), 1, 0, ctypes.byref(resultat)):
            self._erreur()
        try:
            if not resultat or resultat.contents.CredentialBlobSize != 32:
                raise ErreurSecurite('CLE_INVALIDE')
            return ctypes.string_at(resultat.contents.CredentialBlob, 32)
        finally:
            self.api.CredFree(resultat)

    def ajouter(self, identifiant, cle):
        if type(cle) is not bytes or len(cle) != 32:
            raise ErreurSecurite('CLE_INVALIDE')
        with _VERROU:
            try:
                self.lire(identifiant)
            except ErreurSecurite as erreur:
                if str(erreur) != 'CLE_TROUSSEAU_ABSENTE':
                    raise
            else:
                raise ErreurSecurite('CLE_TROUSSEAU_EXISTANTE')
            tampon = (ctypes.c_ubyte * 32).from_buffer_copy(cle)
            valeur = self.structure(Type=1, TargetName=self._nom(identifiant),
                                    CredentialBlobSize=32, CredentialBlob=tampon, Persist=2, UserName=SERVICE)
            if not self.api.CredWriteW(ctypes.byref(valeur), 0):
                self._erreur()

    def supprimer(self, identifiant):
        if self.api.CredDeleteW(self._nom(identifiant), 1, 0):
            return True
        if ctypes.get_last_error() == 1168:
            return False
        self._erreur()


class CoffreLinux:
    """Secret Service via secret-tool/libsecret ; absence de service = refus explicite."""
    def __init__(self, service=SERVICE):
        self.service = service
        import shutil
        if not sys.platform.startswith('linux'):
            raise ErreurSecurite('TROUSSEAU_INDISPONIBLE')
        self.executable = shutil.which('secret-tool')
        if self.executable is None:
            raise ErreurSecurite('TROUSSEAU_INDISPONIBLE')

    def _commande(self, action, identifiant, entree=None):
        import subprocess
        verifier_identifiant(identifiant)
        arguments = [self.executable, action]
        if action == 'store':
            arguments.append('--label=Éclatement ' + identifiant)
        arguments += ['service', self.service, 'account', identifiant]
        try:
            return subprocess.run(arguments, input=entree, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=10, check=False)
        except subprocess.TimeoutExpired:
            raise ErreurSecurite('TROUSSEAU_INTERACTION_REQUISE') from None
        except OSError:
            raise ErreurSecurite('TROUSSEAU_INDISPONIBLE') from None

    def lire(self, identifiant):
        resultat = self._commande('lookup', identifiant)
        if resultat.returncode:
            raise ErreurSecurite('CLE_TROUSSEAU_ABSENTE' if not resultat.stderr and not resultat.stdout
                                else 'TROUSSEAU_ACCES_REFUSE')
        try:
            cle = bytes.fromhex(resultat.stdout.decode('ascii').strip())
        except (ValueError, UnicodeError):
            raise ErreurSecurite('CLE_INVALIDE') from None
        if len(cle) != 32:
            raise ErreurSecurite('CLE_INVALIDE')
        return cle

    def ajouter(self, identifiant, cle):
        if type(cle) is not bytes or len(cle) != 32:
            raise ErreurSecurite('CLE_INVALIDE')
        with _VERROU:
            try:
                self.lire(identifiant)
            except ErreurSecurite as erreur:
                if str(erreur) != 'CLE_TROUSSEAU_ABSENTE':
                    raise
            else:
                raise ErreurSecurite('CLE_TROUSSEAU_EXISTANTE')
            resultat = self._commande('store', identifiant, cle.hex().encode('ascii') + b'\n')
            if resultat.returncode:
                raise ErreurSecurite('TROUSSEAU_ACCES_REFUSE')

    def supprimer(self, identifiant):
        try:
            self.lire(identifiant)
        except ErreurSecurite as erreur:
            if str(erreur) == 'CLE_TROUSSEAU_ABSENTE':
                return False
            raise
        if self._commande('clear', identifiant).returncode:
            raise ErreurSecurite('TROUSSEAU_ECHEC')
        return True


def coffre_systeme(editeur=False):
    service = SERVICE + '.editeur' if editeur else SERVICE
    if sys.platform == 'darwin':
        return TrousseauMacOS(service)
    if sys.platform == 'win32':
        return CoffreWindows(service)
    if sys.platform.startswith('linux'):
        return CoffreLinux(service)
    raise ErreurSecurite('TROUSSEAU_INDISPONIBLE')


def securiser_dossier_prive(dossier):
    """Avant d'écrire les fichiers éditeur : permissions Unix ou DACL Windows privée."""
    import os
    if sys.platform != 'win32':
        os.chmod(dossier, 0o700)
        return
    advapi = ctypes.WinDLL('Advapi32.dll', use_last_error=True)
    kernel = ctypes.WinDLL('Kernel32.dll', use_last_error=True)
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [ctypes.c_wchar_p,ctypes.c_uint32,ctypes.POINTER(ctypes.c_void_p),ctypes.c_void_p]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = ctypes.c_int
    advapi.SetFileSecurityW.argtypes = [ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_void_p]
    advapi.SetFileSecurityW.restype = ctypes.c_int
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    descripteur = ctypes.c_void_p()
    # Droits complets pour SYSTEM et le propriétaire, hérités par les enfants.
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            'D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;OW)',1,ctypes.byref(descripteur),None):
        raise ErreurSecurite('TROUSSEAU_ACCES_REFUSE')
    try:
        if not advapi.SetFileSecurityW(str(dossier),0x80000004,descripteur):
            raise ErreurSecurite('TROUSSEAU_ACCES_REFUSE')
    finally:
        kernel.LocalFree(descripteur)
