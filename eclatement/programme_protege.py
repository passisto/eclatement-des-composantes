"""Format de programme exporté : graphe et fragments AES-GCM, index Ed25519."""

import copy
import hashlib
import secrets
import threading
from pathlib import Path

from cryptography.exceptions import InvalidSignature,InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey,Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .contrats import ErreurSecurite,json_strict,octets_json,refuser
from .protection import MAX_INDEX,MAX_OBJET,MAX_OBJETS,lire_limite,chemin_interne,verifier_description

FORMAT = 'eclatement-programme-1'
FORMAT_GROUPES = 'eclatement-programme-2'
FORMAT_COMPOSANTES = 'eclatement-programme-3'
FORMATS = {FORMAT, FORMAT_GROUPES, FORMAT_COMPOSANTES}
DETAILS = {'entete', 'docstring', 'appels_possibles', 'noms_lus'}
STRUCTURE = {'id', 'parent_id', 'enfants', 'type', 'nom', 'parents', 'ligne_debut',
             'ligne_fin', 'contexte_ajoute', 'source', 'fichier', 'variables_libres',
             'qualname', 'generateur', 'generateur_asynchrone'}


def identifiant_valide(valeur):
    return type(valeur) is str and len(valeur) == 32 and all(c in '0123456789abcdef' for c in valeur)


def empreinte(fichier):
    h = hashlib.sha256()
    with Path(fichier).open('rb') as f:
        for bloc in iter(lambda:f.read(1024*1024),b''):
            h.update(bloc)
    return h.hexdigest()


def associees(index, identifiant, groupe=None):
    donnees = {'format': index['format'], 'paquet_id': index['paquet_id'],
               'objet': identifiant, 'description': identifiant == index['description']}
    if index['format'] in {FORMAT_GROUPES, FORMAT_COMPOSANTES}:
        donnees['groupe'] = groupe
    return octets_json(donnees)


def verifier_document(document):
    if type(document) is not dict or type(document.get('format')) is not int or document['format'] not in {1, 2, 3}:
        refuser('PAQUET_INVALIDE')
    permis = {'format', 'dependances', 'fragments', 'inventaire', 'modules'}
    if document['format'] >= 2:
        permis |= {'groupes', 'cles_objets'}
    if set(document) != permis:
        refuser('PAQUET_INVALIDE')
    d = document['dependances']
    if type(d) is not dict or d.get('format')!=2 or type(d.get('modules')) is not dict or type(d.get('composantes')) is not dict:
        refuser('DESCRIPTION_INVALIDE')
    if d['composantes']:
        verifier_description(d)
    elif any(m.get('racines') for m in d['modules'].values()):
        refuser('DESCRIPTION_INVALIDE')
    if type(document['inventaire']) is not dict or type(document['modules']) is not dict:
        refuser('DESCRIPTION_INVALIDE')
    attendus = {i['fichier'] for i in d['composantes'].values()}
    if type(document['fragments']) is not dict or set(document['fragments'])!=attendus:
        refuser('FRAGMENT_INVALIDE')

    if any(not identifiant_valide(v) for v in document['fragments'].values()):
        refuser('FRAGMENT_INVALIDE')
    if document['format'] >= 2:
        verifier_groupes_document(document)


def verifier_groupes_document(document):
    groupes, objets = document['groupes'], document['cles_objets']
    if (type(groupes) is not dict or not 0 <= len(groupes) <= 256
            or type(objets) is not dict or set(objets) != set(document['fragments'].values())):
        refuser('GROUPES_INVALIDES')
    if document['format'] == 3:
        verifier_groupes_composantes(document)
        return
    sources, noms = {}, set()
    for gid, groupe in groupes.items():
        if (not identifiant_valide(gid) or type(groupe) is not dict or set(groupe) != {'nom', 'sources'}
                or type(groupe['nom']) is not str or not groupe['nom'] or groupe['nom'] in noms
                or type(groupe['sources']) is not list or not groupe['sources']):
            refuser('GROUPES_INVALIDES')
        noms.add(groupe['nom'])
        for source in groupe['sources']:
            if type(source) is not str or source not in document['modules'] or source in sources:
                refuser('GROUPES_INVALIDES')
            sources[source] = gid
    if set(sources) != set(document['modules']):
        refuser('GROUPES_INVALIDES')
    for info in document['dependances']['composantes'].values():
        if set(info) - STRUCTURE:
            refuser('DESCRIPTION_INVALIDE')
        objet = document['fragments'][info['fichier']]
        if info.get('source') not in sources or objets[objet] != sources[info['source']]:
            refuser('GROUPES_INVALIDES')


def verifier_groupes_composantes(document):
    affectations, noms = {}, set()
    elements = document['dependances']['composantes']
    for gid, groupe in document['groupes'].items():
        if (not identifiant_valide(gid) or type(groupe) is not dict
                or set(groupe) != {'nom', 'composantes'} or type(groupe['nom']) is not str
                or not groupe['nom'] or groupe['nom'] in noms
                or type(groupe['composantes']) is not list or not groupe['composantes']):
            refuser('GROUPES_INVALIDES')
        noms.add(groupe['nom'])
        for cid in groupe['composantes']:
            if type(cid) is not str or cid not in elements or cid in affectations:
                refuser('GROUPES_INVALIDES')
            affectations[cid] = gid
    if set(affectations) != set(elements):
        refuser('GROUPES_INVALIDES')
    for cid, info in elements.items():
        if set(info) - STRUCTURE:
            refuser('DESCRIPTION_INVALIDE')
        oid = document['fragments'][info['fichier']]
        if document['cles_objets'][oid] != affectations[cid]:
            refuser('GROUPES_INVALIDES')


def isoler_details(description, fragments):
    """Le graphe seul ne doit pas livrer signatures Python, défauts ou docstrings."""
    description = copy.deepcopy(description)
    resultat = {}
    for info in description['composantes'].values():
        if set(info) - (STRUCTURE | DETAILS):
            refuser('DESCRIPTION_INVALIDE')
        details = {nom: info.pop(nom) for nom in DETAILS if nom in info}
        resultat[info['fichier']] = octets_json({
            'format': 1, 'code': fragments[info['fichier']].decode('utf-8'), 'details': details})
    for liaison in description.get('imports', []):
        liaison.pop('instruction', None)
    return description, resultat


def ecrire_programme(destination,description,fragments,inventaire,modules,cle,signature,
                     groupes=None, cles_groupes=None, aleatoire=False):
    if groupes is not None:
        if type(cles_groupes) is not dict or set(cles_groupes) != set(groupes):
            refuser('GROUPES_INVALIDES')
        valeurs = [cle, *cles_groupes.values()]
        if any(type(c) is not bytes or len(c) != 32 for c in valeurs) or len(set(valeurs)) != len(valeurs):
            refuser('CLE_INVALIDE')
        description, fragments = isoler_details(description, fragments)
    destination = Path(destination)
    destination.mkdir()
    (destination/'objets').mkdir()
    correspondance = {nom:secrets.token_hex(16) for nom in sorted(fragments)}
    document_id = secrets.token_hex(16)
    if len(set(correspondance.values())|{document_id})!=len(correspondance)+1:
        refuser('IDENTIFIANT_DUPLIQUE')
    if len(correspondance)+1>MAX_OBJETS:
        refuser('TAILLE_EXCESSIVE')
    index = {'format': FORMAT_COMPOSANTES if aleatoire else (FORMAT_GROUPES if groupes is not None else FORMAT),'paquet_id':secrets.token_hex(16),'description':document_id,'objets':{}}
    if groupes and index['paquet_id'] in groupes:
        refuser('IDENTIFIANT_DUPLIQUE')
    if aleatoire:
        affectations = {cid: gid for gid, g in groupes.items() for cid in g['composantes']}
        par_fichier = {i['fichier']: affectations[i['id']] for i in description['composantes'].values()}
    else:
        sources = {s: gid for gid, g in (groupes or {}).items() for s in g['sources']}
        par_fichier = {i['fichier']: sources[i['source']] for i in description['composantes'].values()} if groupes else {}
    objets_groupes = {oid: par_fichier[nom] for nom, oid in correspondance.items()} if groupes is not None else {}
    nonces = set()
    def objet(identifiant,donnees,groupe=None):
        if len(donnees)>MAX_OBJET-28:
            refuser('TAILLE_EXCESSIVE')
        nonce = secrets.token_bytes(12)
        for _ in range(16):
            if nonce not in nonces:
                break
            nonce = secrets.token_bytes(12)
        else:
            refuser('CLE_INVALIDE')
        nonces.add(nonce)
        chiffrement = cle if groupe is None else cles_groupes[groupe]
        chiffre = nonce+AESGCM(chiffrement).encrypt(nonce,donnees,associees(index,identifiant,groupe))
        (destination/'objets'/f'{identifiant}.bin').write_bytes(chiffre)
        index['objets'][identifiant] = {'taille':len(chiffre),'sha256':hashlib.sha256(chiffre).hexdigest()}
    ordre = list(correspondance.items())
    secrets.SystemRandom().shuffle(ordre)
    for nom,identifiant in ordre:
        objet(identifiant,fragments[nom],objets_groupes.get(identifiant))
    document = {'format': 3 if aleatoire else (2 if groupes is not None else 1),'dependances':description,'fragments':correspondance,
                'inventaire':inventaire,'modules':modules}
    if groupes is not None:
        document.update(groupes=groupes, cles_objets=objets_groupes)
    verifier_document(document)
    objet(document_id,octets_json(document))
    brut = octets_json(index)
    if len(brut)>MAX_INDEX:
        refuser('TAILLE_EXCESSIVE')
    (destination/'index.json').write_bytes(brut)
    (destination/'signature.bin').write_bytes(Ed25519PrivateKey.from_private_bytes(signature).sign(brut))


class ProgrammeProtege:
    def __init__(self,racine,cle,publique,fournisseur_groupes=None, inventaire_natif=None):
        self.racine = Path(racine).resolve()
        self.dossier = self.racine/'.eclatement'
        self._cle = cle
        self._fournisseur_groupes = fournisseur_groupes
        self._cles_groupes = {}
        self._details = {}
        self._verrou = threading.RLock()
        self.ferme = False
        self.fragments_dechiffres = []
        brut = lire_limite(self.dossier/'index.json',MAX_INDEX)
        signature = lire_limite(self.dossier/'signature.bin',64)
        try:
            Ed25519PublicKey.from_public_bytes(publique).verify(signature,brut)
        except (InvalidSignature,ValueError):
            raise ErreurSecurite('SIGNATURE_INVALIDE') from None
        self.index = json_strict(brut)
        index = self.index
        if type(index) is not dict or set(index)!={'format','paquet_id','description','objets'} or type(index['format']) is not str or index['format'] not in FORMATS:
            refuser('PAQUET_INVALIDE')
        identifiant = identifiant_valide
        if not identifiant(index['paquet_id']) or not identifiant(index['description']) or type(index['objets']) is not dict or not 1<=len(index['objets'])<=MAX_OBJETS:
            refuser('PAQUET_INVALIDE')
        if index['description'] not in index['objets']:
            refuser('PAQUET_INVALIDE')
        for nom,info in index['objets'].items():
            if not identifiant(nom) or type(info) is not dict or set(info)!={'taille','sha256'}:
                refuser('PAQUET_INVALIDE')
            if type(info['taille']) is not int or not 28<=info['taille']<=MAX_OBJET or type(info['sha256']) is not str or len(info['sha256'])!=64:
                refuser('PAQUET_INVALIDE')
            self.lire_chiffre(nom)
        self.document = json_strict(self.dechiffrer(index['description']))
        verifier_document(self.document)
        if {1: FORMAT, 2: FORMAT_GROUPES, 3: FORMAT_COMPOSANTES}[self.document['format']] != index['format']:
            refuser('PAQUET_INVALIDE')
        if self.document['format'] >= 2 and index['paquet_id'] in self.document['groupes']:
            refuser('GROUPES_INVALIDES')
        valeurs = list(self.document['fragments'].values())
        if len(set(valeurs))!=len(valeurs) or set(valeurs)!=set(index['objets'])-{index['description']}:
            refuser('PAQUET_INVALIDE')
        # Code uniquement : les données applicatives peuvent être modifiées par le logiciel.
        for relatif,attendu in self.document['inventaire'].items():
            if inventaire_natif is not None:
                from .distribution import TECHNIQUES
                if relatif in TECHNIQUES:
                    continue
            if (self.racine/relatif).is_symlink():
                refuser('OBJET_ALTERE')
            cible = chemin_interne(self.racine,relatif)
            if cible.is_symlink() or not cible.is_file() or empreinte(cible)!=attendu:
                refuser('OBJET_ALTERE')

    def lire_chiffre(self,identifiant):
        info = self.index['objets'][identifiant]
        if (self.dossier/'objets'/f'{identifiant}.bin').is_symlink():
            refuser('PAQUET_INVALIDE')
        cible = chemin_interne(self.dossier,f'objets/{identifiant}.bin')
        if cible.is_symlink():
            refuser('PAQUET_INVALIDE')
        contenu = lire_limite(cible,info['taille'])
        if len(contenu)!=info['taille'] or hashlib.sha256(contenu).hexdigest()!=info['sha256']:
            refuser('OBJET_ALTERE')
        return contenu

    def dechiffrer(self,identifiant):
        if self.ferme:
            refuser('PAQUET_FERME')
        chiffre = self.lire_chiffre(identifiant)
        groupe = None
        cle = self._cle
        if self.index['format'] in {FORMAT_GROUPES, FORMAT_COMPOSANTES} and identifiant != self.index['description']:
            groupe = self.document['cles_objets'][identifiant]
            cle = self.cle_groupe(groupe)
        try:
            return AESGCM(cle).decrypt(chiffre[:12],chiffre[12:],associees(self.index,identifiant,groupe))
        except (InvalidTag,ValueError):
            raise ErreurSecurite('DECHIFFREMENT_REFUSE') from None

    def lire_description(self):
        if self.ferme:
            refuser('PAQUET_FERME')
        return self.document['dependances']

    def cle_groupe(self, identifiant):
        with self._verrou:
            if self.ferme:
                refuser('PAQUET_FERME')
            if identifiant not in self._cles_groupes:
                if self._fournisseur_groupes is None:
                    refuser('CLE_GROUPE_ABSENTE')
                cle = self._fournisseur_groupes(identifiant)
                if type(cle) is not bytes or len(cle) != 32:
                    refuser('CLE_INVALIDE')
                self._cles_groupes[identifiant] = cle
            return self._cles_groupes[identifiant]

    def lire_fragment(self, info):
        if self.ferme:
            refuser('PAQUET_FERME')
        identifiant = self.document['fragments'].get(info['fichier'])
        if identifiant is None:
            refuser('FRAGMENT_INTERDIT')
        try:
            texte = self.dechiffrer(identifiant).decode('utf-8')
        except UnicodeError:
            raise ErreurSecurite('FRAGMENT_INVALIDE') from None
        if self.document['format'] >= 2:
            enveloppe = json_strict(texte)
            if (type(enveloppe) is not dict or set(enveloppe) != {'format', 'code', 'details'}
                    or type(enveloppe['format']) is not int or enveloppe['format'] != 1
                    or type(enveloppe['code']) is not str or type(enveloppe['details']) is not dict
                    or set(enveloppe['details']) - DETAILS):
                refuser('FRAGMENT_INVALIDE')
            details = enveloppe['details']
            if info['type'] in {'FunctionDef', 'AsyncFunctionDef', 'ClassDef'} and (
                    type(details.get('entete')) is not str
                    or (details.get('docstring') is not None and type(details['docstring']) is not str)):
                refuser('FRAGMENT_INVALIDE')
            with self._verrou:
                self._details[info['id']] = details
            texte = enveloppe['code']
        if info['id'] not in self.fragments_dechiffres:
            self.fragments_dechiffres.append(info['id'])
        return texte

    def preparer_information(self, info):
        if self.ferme:
            refuser('PAQUET_FERME')
        if self.document['format'] >= 2:
            with self._verrou:
                if info['id'] not in self._details:
                    self.lire_fragment(info)
                info.update(self._details[info['id']])
        return info

    def verifier_cles_groupes(self):
        """Contrôle explicite complet : aucune instruction métier n'est exécutée."""
        if self.document['format'] >= 2:
            for gid in self.document['groupes']:
                self.cle_groupe(gid)
            for oid in self.document['cles_objets']:
                self.dechiffrer(oid)

    def fermer(self):
        self.ferme = True
        self._cle = None
        self._cles_groupes.clear()
        self._details.clear()
        self._fournisseur_groupes = None
        self.document = None
        self.fragments_dechiffres.clear()
