"""Paquet signé et objets AES-GCM indépendants, déchiffrés en mémoire.

Format de prototype : clé de chiffrement fournie par l'hôte, sans TPM/licence.
La clé publique de confiance provient de l'hôte, jamais du paquet lui-même.
"""

import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import tempfile

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .contrats import ErreurSecurite, json_strict, octets_json, refuser, valider_politique

FORMAT = "eclatement-protege-1"
MAX_INDEX = 8 * 1024 * 1024
MAX_OBJET = 32 * 1024 * 1024
MAX_OBJETS = 100000
IDENTIFIANT = re.compile(r"[a-f0-9]{32}")


def lire_limite(chemin, limite):
    try:
        with Path(chemin).open("rb") as fichier:
            donnees = fichier.read(limite + 1)
    except OSError as erreur:
        raise ErreurSecurite("FICHIER_INACCESSIBLE") from erreur
    if len(donnees) > limite:
        refuser("TAILLE_EXCESSIVE")
    return donnees


def chemin_interne(racine, relatif):
    """Les noms archivés sont relatifs et ne doivent pas sortir du dossier."""
    if not isinstance(relatif, str) or "\\" in relatif:
        refuser("PAQUET_INVALIDE")
    chemin = PurePosixPath(relatif)
    if chemin.is_absolute() or ".." in chemin.parts or not chemin.parts:
        refuser("PAQUET_INVALIDE")
    cible = (racine / relatif).resolve()
    if not cible.is_relative_to(racine):
        refuser("PAQUET_INVALIDE")
    return cible


def donnees_associees(index, identifiant):
    """Lier chaque objet à son paquet, à sa version et à son rôle."""
    return octets_json({
        "format": FORMAT, "paquet_id": index["paquet_id"],
        "version": index["version"], "objet": identifiant,
        "role": "description" if identifiant == index["description"] else "fragment",
    })


def verifier_description(description):
    """Vérifier les références structurelles avant toute exécution de code."""
    if not isinstance(description, dict) or description.get("format") != 2:
        refuser("DESCRIPTION_INVALIDE")
    modules = description.get("modules")
    elements = description.get("composantes")
    if not isinstance(modules, dict) or not isinstance(elements, dict) or not elements:
        refuser("DESCRIPTION_INVALIDE")
    if len(elements) > MAX_OBJETS - 1:
        refuser("TAILLE_EXCESSIVE")
    racines = []
    for module in modules.values():
        if not isinstance(module, dict) or not isinstance(module.get("racines"), list):
            refuser("DESCRIPTION_INVALIDE")
        racines.extend(module["racines"])
    visites = set()
    actifs = set()

    def visiter(identifiant, parent, profondeur=0):
        if profondeur > 100 or not isinstance(identifiant, str) or identifiant not in elements:
            refuser("DESCRIPTION_INVALIDE")
        if identifiant in actifs or identifiant in visites:
            refuser("DESCRIPTION_INVALIDE")
        info = elements[identifiant]
        if not isinstance(info, dict) or info.get("id") != identifiant or info.get("parent_id") != parent:
            refuser("DESCRIPTION_INVALIDE")
        if not isinstance(info.get("fichier"), str) or not isinstance(info.get("enfants"), list):
            refuser("DESCRIPTION_INVALIDE")
        actifs.add(identifiant)
        for enfant in info["enfants"]:
            visiter(enfant, identifiant, profondeur + 1)
        actifs.remove(identifiant)
        visites.add(identifiant)

    for identifiant in racines:
        visiter(identifiant, None)
    if visites != elements.keys():
        refuser("DESCRIPTION_INVALIDE")


def generer_cles(destination):
    """Clés de développement hors du projet ; fichiers privés, sans écrasement."""
    destination = Path(destination).resolve()
    projet = Path(__file__).resolve().parents[1]
    if destination.is_relative_to(projet):
        refuser("CLES_DANS_PROJET_INTERDITES")
    if destination.exists():
        refuser("DESTINATION_EXISTANTE")
    signature = Ed25519PrivateKey.generate()
    cles = {
        "chiffrement.key": AESGCM.generate_key(bit_length=256),
        "signature.key": signature.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        ),
        "verification.pub": signature.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw,
        ),
    }
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    destination.chmod(0o700)
    from .trousseau import securiser_dossier_prive
    securiser_dossier_prive(destination)
    for nom, contenu in cles.items():
        descripteur = os.open(destination / nom, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descripteur, "wb") as fichier:
            fichier.write(contenu)


def lire_cle(chemin, privee=False):
    cible = Path(chemin).resolve()
    if privee and cible.is_relative_to(Path(__file__).resolve().parents[1]):
        refuser("CLES_DANS_PROJET_INTERDITES")
    contenu = lire_limite(cible, 32)
    if len(contenu) != 32:
        refuser("CLE_INVALIDE")
    return contenu


def proteger_archive(source, destination, politique, cle_chiffrement, cle_signature, version="1"):
    """Éditeur : préparer un paquet sans JSON ni fragment métier en clair."""
    source = Path(source).resolve()
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        refuser("DESTINATION_EXISTANTE")
    if destination.resolve().is_relative_to(source) or not destination.parent.is_dir():
        refuser("DESTINATION_INVALIDE")
    if type(version) is not str or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", version):
        refuser("VERSION_INVALIDE")
    if len(cle_chiffrement) != 32 or len(cle_signature) != 32:
        refuser("CLE_INVALIDE")
    description = json_strict(lire_limite(source / "dependances.json", MAX_OBJET))
    verifier_description(description)
    try:
        valider_politique(politique, description)
    except (KeyError, TypeError, AttributeError) as erreur:
        raise ErreurSecurite("POLITIQUE_INVALIDE") from erreur
    chemins = {info["fichier"] for info in description["composantes"].values()}
    objets = {chemin: secrets.token_hex(16) for chemin in sorted(chemins)}
    if len(set(objets.values())) != len(objets):
        refuser("IDENTIFIANT_DUPLIQUE")
    description_id = secrets.token_hex(16)
    if description_id in objets.values():
        refuser("IDENTIFIANT_DUPLIQUE")
    index = {
        "format": FORMAT, "paquet_id": secrets.token_hex(16), "version": version,
        "description": description_id, "objets": {},
    }
    aes = AESGCM(cle_chiffrement)
    nonces = set()
    with tempfile.TemporaryDirectory(prefix=".paquet-", dir=destination.parent) as temporaire:
        preparation = Path(temporaire) / "paquet"
        (preparation / "objets").mkdir(parents=True)

        def ecrire(identifiant, contenu):
            if len(contenu) > MAX_OBJET - 28:
                refuser("TAILLE_EXCESSIVE")
            nonce = os.urandom(12)
            while nonce in nonces:
                nonce = os.urandom(12)
            nonces.add(nonce)
            chiffre = nonce + aes.encrypt(nonce, contenu, donnees_associees(index, identifiant))
            (preparation / "objets" / f"{identifiant}.bin").write_bytes(chiffre)
            index["objets"][identifiant] = {
                "taille": len(chiffre), "sha256": hashlib.sha256(chiffre).hexdigest(),
            }

        for chemin, identifiant in objets.items():
            contenu = lire_limite(chemin_interne(source, chemin), MAX_OBJET)
            ecrire(identifiant, contenu)
        document = {"format": 1, "dependances": description, "politique": politique, "fragments": objets}
        ecrire(description_id, octets_json(document))
        donnees_index = octets_json(index)
        if len(donnees_index) > MAX_INDEX:
            refuser("TAILLE_EXCESSIVE")
        (preparation / "index.json").write_bytes(donnees_index)
        signature = Ed25519PrivateKey.from_private_bytes(cle_signature).sign(donnees_index)
        (preparation / "signature.bin").write_bytes(signature)
        if destination.exists():
            refuser("DESTINATION_EXISTANTE")
        preparation.rename(destination)


class PaquetProtege:
    """Lecteur : vérification globale des chiffrés, déchiffrement partiel du code."""

    def __init__(self, dossier, cle_chiffrement, cle_verification):
        self.dossier = Path(dossier).resolve()
        self.ferme = False
        self.fragments_dechiffres = []  # Diagnostic interne, absent des résultats publics.
        self._cle = cle_chiffrement
        if len(cle_chiffrement) != 32 or len(cle_verification) != 32:
            refuser("CLE_INVALIDE")
        brut = lire_limite(self.dossier / "index.json", MAX_INDEX)
        signature = lire_limite(self.dossier / "signature.bin", 64)
        try:
            Ed25519PublicKey.from_public_bytes(cle_verification).verify(signature, brut)
        except (InvalidSignature, ValueError) as erreur:
            raise ErreurSecurite("SIGNATURE_INVALIDE") from erreur
        self.index = json_strict(brut)
        self.verifier_index()
        # Lire tous les chiffrés pour détecter une altération même inutilisée.
        # Aucun corps de fonction n'est déchiffré par cette vérification.
        for identifiant in self.index["objets"]:
            self.lire_chiffre(identifiant)
        document = json_strict(self.dechiffrer(self.index["description"]))
        if not isinstance(document, dict) or set(document) != {"format", "dependances", "politique", "fragments"}:
            refuser("PAQUET_INVALIDE")
        if type(document["format"]) is not int or document["format"] != 1:
            refuser("PAQUET_INVALIDE")
        self.description = document["dependances"]
        self.politique = document["politique"]
        self.fragments = document["fragments"]
        verifier_description(self.description)
        try:
            valider_politique(self.politique, self.description)
        except (KeyError, TypeError, AttributeError) as erreur:
            raise ErreurSecurite("POLITIQUE_INVALIDE") from erreur
        attendus = {info["fichier"] for info in self.description["composantes"].values()}
        if not isinstance(self.fragments, dict) or set(self.fragments) != attendus:
            refuser("PAQUET_INVALIDE")
        if (not all(isinstance(v, str) for v in self.fragments.values())
                or len(set(self.fragments.values())) != len(self.fragments)
                or set(self.fragments.values()) != set(self.index["objets"]) - {self.index["description"]}):
            refuser("PAQUET_INVALIDE")

    def verifier_index(self):
        index = self.index
        if not isinstance(index, dict) or set(index) != {"format", "paquet_id", "version", "description", "objets"}:
            refuser("PAQUET_INVALIDE")
        if index["format"] != FORMAT:
            refuser("PAQUET_INVALIDE")
        for champ in ("paquet_id", "description"):
            if not isinstance(index[champ], str) or not IDENTIFIANT.fullmatch(index[champ]):
                refuser("PAQUET_INVALIDE")
        if not isinstance(index["version"], str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", index["version"]):
            refuser("PAQUET_INVALIDE")
        objets = index["objets"]
        if not isinstance(objets, dict) or not 1 <= len(objets) <= MAX_OBJETS or index["description"] not in objets:
            refuser("PAQUET_INVALIDE")
        for identifiant, info in objets.items():
            if not IDENTIFIANT.fullmatch(identifiant) or not isinstance(info, dict) or set(info) != {"taille", "sha256"}:
                refuser("PAQUET_INVALIDE")
            if type(info["taille"]) is not int or not 28 <= info["taille"] <= MAX_OBJET:
                refuser("PAQUET_INVALIDE")
            if not isinstance(info["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", info["sha256"]):
                refuser("PAQUET_INVALIDE")

    def lire_chiffre(self, identifiant):
        cible = chemin_interne(self.dossier, f"objets/{identifiant}.bin")
        info = self.index["objets"][identifiant]
        contenu = lire_limite(cible, info["taille"])
        if len(contenu) != info["taille"] or hashlib.sha256(contenu).hexdigest() != info["sha256"]:
            refuser("OBJET_ALTERE")
        return contenu

    def dechiffrer(self, identifiant):
        if self.ferme:
            refuser("PAQUET_FERME")
        chiffre = self.lire_chiffre(identifiant)
        try:
            return AESGCM(self._cle).decrypt(
                chiffre[:12], chiffre[12:], donnees_associees(self.index, identifiant)
            )
        except InvalidTag as erreur:
            raise ErreurSecurite("DECHIFFREMENT_REFUSE") from erreur

    def lire_description(self):
        if self.ferme:
            refuser("PAQUET_FERME")
        return self.description

    def lire_fragment(self, info):
        if self.ferme:
            refuser("PAQUET_FERME")
        identifiant = self.fragments.get(info["fichier"])
        if identifiant is None:
            refuser("FRAGMENT_INTERDIT")
        contenu = self.dechiffrer(identifiant)
        if info["id"] not in self.fragments_dechiffres:
            self.fragments_dechiffres.append(info["id"])
        try:
            return contenu.decode("utf-8")
        except UnicodeError as erreur:
            raise ErreurSecurite("FRAGMENT_INVALIDE") from erreur

    def fermer(self):
        # Libérer nos références n'est PAS une garantie d'effacement mémoire.
        self._cle = None
        self.description = None
        self.politique = None
        self.fragments = None
        self.fragments_dechiffres.clear()
        self.ferme = True

    def __enter__(self):
        return self

    def __exit__(self, *erreurs):
        self.fermer()
