"""Identités explicites des cibles ; aucune architecture n'est déduite du code source."""
from dataclasses import asdict, dataclass
import platform
import sys
import sysconfig

from .contrats import ErreurSecurite

SYSTEMES = {'macos', 'windows', 'linux'}
ARCHITECTURES = {'arm64', 'x86_64'}
DEFAUTS = {'macos': 'arm64', 'windows': 'x86_64', 'linux': 'x86_64'}


@dataclass(frozen=True)
class Cible:
    os: str
    architecture: str

    def __post_init__(self):
        if type(self.os) is not str or type(self.architecture) is not str or self.os not in SYSTEMES or self.architecture not in ARCHITECTURES:
            raise ErreurSecurite('CIBLE_INVALIDE')

    @property
    def identifiant(self):
        return self.os + '-' + self.architecture

    def document(self):
        return asdict(self)


def lire_cible(texte):
    if type(texte) is not str:
        raise ErreurSecurite('CIBLE_INVALIDE')
    morceaux = texte.lower().strip().replace('darwin', 'macos').split(':')
    if len(morceaux) == 1 and morceaux[0] in SYSTEMES:
        return Cible(morceaux[0], DEFAUTS[morceaux[0]])
    if len(morceaux) == 2:
        return Cible(*morceaux)
    raise ErreurSecurite('CIBLE_INVALIDE')


def cible_locale():
    os = {'darwin': 'macos', 'win32': 'windows'}.get(sys.platform)
    os = 'linux' if sys.platform.startswith('linux') else os
    plateforme = sysconfig.get_platform().lower()
    architecture = platform.machine().lower()
    if sys.platform == 'win32':
        if 'amd64' in plateforme: architecture = 'x86_64'
        elif 'arm64' in plateforme: architecture = 'arm64'
    architecture = {'aarch64': 'arm64', 'amd64': 'x86_64'}.get(architecture, architecture)
    return Cible(os, architecture)


def verifier_cible_document(document):
    if type(document) is not dict or set(document) != {'os', 'architecture'}:
        raise ErreurSecurite('CIBLE_INVALIDE')
    return Cible(document['os'], document['architecture'])
