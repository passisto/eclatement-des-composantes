"""Transport signé des clés vers le coffre du client, sans fichier AES en clair.

L'identité du demandeur doit être vérifiée par l'éditeur par un canal de confiance.
X25519 protège le transport ; ce n'est pas une attestation matérielle du poste.
"""
import hashlib
from pathlib import Path
import secrets

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .contrats import ErreurSecurite, json_strict, octets_json
from .plateformes import cible_locale, verifier_cible_document
from .protection import lire_limite, MAX_INDEX
from .trousseau import coffre_systeme, verifier_identifiant

FORMAT = 'eclatement-activation-1'


def _ecrire(chemin, donnees):
    with Path(chemin).open('xb') as fichier:
        fichier.write(donnees)


def _octets(texte, longueur):
    try:
        resultat = bytes.fromhex(texte)
    except (ValueError, TypeError):
        raise ErreurSecurite('ACTIVATION_INVALIDE') from None
    if len(resultat) != longueur:
        raise ErreurSecurite('ACTIVATION_INVALIDE')
    return resultat


def _derivee(privee, publique, sel):
    try:
        partage = privee.exchange(X25519PublicKey.from_public_bytes(publique))
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=sel,
                    info=FORMAT.encode('ascii')).derive(partage)
    except ValueError:
        raise ErreurSecurite('ACTIVATION_INVALIDE') from None


def demander_activation(sortie, trousseau=None):
    coffre = trousseau if trousseau is not None else coffre_systeme()
    sortie = Path(sortie)
    if sortie.exists() or not sortie.parent.is_dir():
        raise ErreurSecurite('DESTINATION_EXISTANTE')
    poste = secrets.token_hex(16)
    privee = X25519PrivateKey.generate()
    publique = privee.public_key().public_bytes_raw()
    demande = {'format': FORMAT, 'poste': poste, 'publique': publique.hex(), 'cible': cible_locale().document()}
    coffre.ajouter(poste, privee.private_bytes_raw())
    try:
        _ecrire(sortie, octets_json(demande))
    except BaseException:
        coffre.supprimer(poste)
        raise
    return {'demande': str(sortie), 'empreinte_publique': hashlib.sha256(publique).hexdigest(), 'poste': poste}


def preparer_activation(editeur, demande, sortie, trousseau=None):
    editeur, sortie = Path(editeur).resolve(), Path(sortie).absolute()
    if sortie.exists() or not sortie.parent.is_dir():
        raise ErreurSecurite('DESTINATION_EXISTANTE')
    demande = json_strict(lire_limite(Path(demande), MAX_INDEX))
    if type(demande) is not dict or set(demande) != {'format','poste','publique','cible'} or demande['format'] != FORMAT:
        raise ErreurSecurite('ACTIVATION_INVALIDE')
    verifier_identifiant(demande['poste'])
    verifier_cible_document(demande['cible'])
    publique = _octets(demande['publique'], 32)
    rapport = json_strict(lire_limite(editeur/'rapport_editeur.json', MAX_INDEX))
    paquet = rapport['paquet_id']
    verifier_identifiant(paquet)
    if 'cible' in rapport and rapport['cible'] != demande['cible']:
        raise ErreurSecurite('CIBLE_INCOMPATIBLE')
    comptes = [paquet, *rapport.get('cles_trousseau', {}).get('groupes', {}).values()]
    if len(comptes) > 257 or len(set(comptes)) != len(comptes):
        raise ErreurSecurite('ACTIVATION_INVALIDE')
    for compte in comptes:
        verifier_identifiant(compte)
    coffre = trousseau if trousseau is not None else coffre_systeme(editeur=rapport.get('usage_coffre') == 'editeur')
    ephemere = X25519PrivateKey.generate()
    sel, nonce = secrets.token_bytes(32), secrets.token_bytes(12)
    entete = {'format': FORMAT, 'paquet_id': paquet, 'poste': demande['poste'], 'cible': demande['cible'],
              'ephemere': ephemere.public_key().public_bytes_raw().hex(), 'sel': sel.hex(), 'nonce': nonce.hex()}
    cle = _derivee(ephemere, publique, sel)
    contenu = {'cles': {compte: coffre.lire(compte).hex() for compte in comptes}}
    chiffre = AESGCM(cle).encrypt(nonce, octets_json(contenu), octets_json(entete))
    enveloppe = {**entete, 'chiffre': chiffre.hex()}
    signature = Ed25519PrivateKey.from_private_bytes(lire_limite(editeur/'signature.key', 32))
    enveloppe['signature'] = signature.sign(octets_json(enveloppe)).hex()
    _ecrire(sortie, octets_json(enveloppe))
    return {'activation': str(sortie), 'paquet_id': paquet, 'cles_protegees': len(comptes),
            'empreinte_destinataire': hashlib.sha256(publique).hexdigest()}


def installer_activation(entree, verification, paquet_id, valider, trousseau=None):
    enveloppe = json_strict(lire_limite(Path(entree), MAX_INDEX))
    attendus = {'format','paquet_id','poste','cible','ephemere','sel','nonce','chiffre','signature'}
    if type(enveloppe) is not dict or set(enveloppe) != attendus or enveloppe['format'] != FORMAT:
        raise ErreurSecurite('ACTIVATION_INVALIDE')
    signature = _octets(enveloppe['signature'], 64)
    signe = {k: v for k, v in enveloppe.items() if k != 'signature'}
    try:
        Ed25519PublicKey.from_public_bytes(lire_limite(Path(verification), 32)).verify(signature, octets_json(signe))
    except (InvalidSignature, ValueError):
        raise ErreurSecurite('SIGNATURE_INVALIDE') from None
    if enveloppe['paquet_id'] != paquet_id or verifier_cible_document(enveloppe['cible']) != cible_locale():
        raise ErreurSecurite('ACTIVATION_INVALIDE')
    verifier_identifiant(enveloppe['poste'])
    coffre = trousseau if trousseau is not None else coffre_systeme()
    privee = X25519PrivateKey.from_private_bytes(coffre.lire(enveloppe['poste']))
    cle = _derivee(privee, _octets(enveloppe['ephemere'], 32), _octets(enveloppe['sel'], 32))
    entete = {k: v for k, v in signe.items() if k != 'chiffre'}
    try:
        brut = bytes.fromhex(enveloppe['chiffre'])
        contenu = json_strict(AESGCM(cle).decrypt(_octets(enveloppe['nonce'], 12), brut, octets_json(entete)))
    except (InvalidTag, ValueError, TypeError):
        raise ErreurSecurite('ACTIVATION_INVALIDE') from None
    if type(contenu) is not dict or set(contenu) != {'cles'} or type(contenu['cles']) is not dict or not 1 <= len(contenu['cles']) <= 257:
        raise ErreurSecurite('ACTIVATION_INVALIDE')
    cles = {}
    for compte, texte in contenu['cles'].items():
        verifier_identifiant(compte)
        cles[compte] = _octets(texte, 32)
    valider(cles)  # Authentifier les objets du paquet avant toute insertion.
    inscrits = []
    try:
        for compte, valeur in cles.items():
            coffre.ajouter(compte, valeur)
            inscrits.append(compte)
    except BaseException:
        erreur = False
        for compte in reversed(inscrits):
            try:
                coffre.supprimer(compte)
            except Exception:
                erreur = True
        if erreur:
            raise ErreurSecurite('NETTOYAGE_TROUSSEAU_INCOMPLET')
        raise
    coffre.supprimer(enveloppe['poste'])
    return {'activation': 'installee', 'cles_installees': len(inscrits), 'paquet_id': paquet_id}
