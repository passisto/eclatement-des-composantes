"""Archives et clés fictives uniquement dans des dossiers temporaires."""

from copy import deepcopy
from pathlib import Path
import shutil
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from eclatement.contrats import json_strict
from eclatement.extraction import extraire_projet
from eclatement.protection import PaquetProtege, proteger_archive


class AvecPaquet:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        dossier = tempfile.TemporaryDirectory()
        cls.addClassCleanup(dossier.cleanup)
        cls.base = Path(dossier.name)
        projet = Path(__file__).resolve().parents[1]
        cls.archive = cls.base / "archive"
        extraire_projet(projet / "exemples" / "projet_commandes", cls.archive)
        cls.politique = json_strict((projet / "exemples" / "securite" / "politique_commandes.json").read_bytes())
        cls.cle = AESGCM.generate_key(bit_length=256)
        signature = Ed25519PrivateKey.generate()
        cls.privee = signature.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
        )
        cls.publique = signature.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        cls.modele = cls.base / "modele.paquet"
        proteger_archive(cls.archive, cls.modele, cls.politique, cls.cle, cls.privee)

    def setUp(self):
        super().setUp()
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.temp = Path(dossier.name)
        self.paquet = self.temp / "essai.paquet"
        shutil.copytree(self.modele, self.paquet)

    def ouvrir(self):
        paquet = PaquetProtege(self.paquet, self.cle, self.publique)
        self.addCleanup(paquet.fermer)
        return paquet

    def construire_code(self, code, parametres=None, sortie=None):
        source = self.temp / "source"
        source.mkdir()
        (source / "main.py").write_text(code, encoding="utf-8")
        archive = self.temp / "archive_code"
        extraire_projet(source, archive)
        politique = {
            "format": 1,
            "operations": {"tester": {
                "module": "main", "fonction": "operation", "description": "Essai fictif",
                "parametres": deepcopy(parametres or {}),
                "sortie": sortie or {"type": "object", "properties": {"public": {"type": "integer"}}},
            }},
        }
        destination = self.temp / "code.paquet"
        proteger_archive(archive, destination, politique, self.cle, self.privee)
        paquet = PaquetProtege(destination, self.cle, self.publique)
        self.addCleanup(paquet.fermer)
        return paquet
