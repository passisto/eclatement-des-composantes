"""Exporter strictement le Python métier, sans conserver de module en clair."""
import fnmatch
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import sys
import tempfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .contrats import ErreurSecurite, octets_json, json_strict
from .groupes import preparer_groupes, preparer_groupes_aleatoires
from .distribution import SUPPORT, RUNTIME, TECHNIQUES, exclu, ressource_autorisee, controler_distribution
from .extraction import ExtractionError, extraire_projet
from .programme_protege import ecrire_programme, empreinte
from .protection import MAX_OBJET, chemin_interne
from .publication import publier
from .modeles import source_moteur
from .trousseau import coffre_systeme, securiser_dossier_prive

LANCEUR = "from _support_protege.runtime_securise import main\n\nif __name__ == '__main__':\n    main()\n"
NOTICE = '''# Paquet Python protégé

Ce dossier distribue le moteur, des ressources déclarées par l’éditeur et des objets chiffrés.
La clé publique de confiance doit être reçue séparément. Les clés AES sont dans le
coffre du système du poste autorisé ; la clé privée de signature reste chez l’éditeur.
Selon le format choisi, le paquet utilise une clé unique ou des clés indépendantes
par groupe de sources ou de composantes, avec une clé séparée pour les dépendances.
Les nouveaux exports contrôlent les jetons d’entrée et de sortie dans le moteur.

Vérifier, sans lancer le logiciel :
    python lancer.py --verification /chemin/confiance/verification.pub --controler

Exécuter avec les arguments habituels :
    python lancer.py --verification /chemin/confiance/verification.pub -- arguments

Pour un nouveau poste, créer une demande publique :
    python lancer.py --verification /chemin/confiance/verification.pub --demander-activation /chemin/demande.json
Faire vérifier cette demande par l’éditeur, puis importer sa réponse chiffrée et signée :
    python lancer.py --verification /chemin/confiance/verification.pub --activer /chemin/reponse.activation.json
La clé privée de demande reste au coffre du client ; aucune clé AES en clair n’est livrée.

Une application Flask attend une commande autorisée par l’éditeur, par exemple run.
Installer les dépendances de l’application et de requirements_moteur.txt dans un
Python compatible. Aucun environnement ni secret n’est livré dans ce dossier.

Les fichiers chiffrés ne donnent pas le code sans la clé. Un processus autorisé reçoit
le code déchiffré en mémoire et peut l’observer : aucune protection absolue contre le
propriétaire du poste, l’administrateur ou un moteur remplacé n’est revendiquée.
La signature est une garantie d’intégrité uniquement avec un lecteur et une clé publique
de confiance. Les ressources explicitement fournies par l’éditeur restent en clair.

Ne pas redistribuer une copie utilisée : instance/, .venv/, bases et secrets éventuellement
créés pendant l’utilisation doivent rester hors d’un paquet de distribution.
'''


def _selection_python(source, exclusions):
    fichiers = {}
    ignores = []
    for parent, dirs, noms in os.walk(source, followlinks=False):
        parent = Path(parent)
        dirs.sort()
        noms.sort()
        for nom in list(dirs):
            p = parent/nom
            relatif = p.relative_to(source).as_posix()
            if exclu(relatif) or any(fnmatch.fnmatchcase(relatif+'/', m) or fnmatch.fnmatchcase(relatif, m) for m in exclusions):
                dirs.remove(nom)
                ignores.append(relatif+'/')
            elif p.is_symlink():
                raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
        for nom in noms:
            p = parent/nom
            relatif = p.relative_to(source).as_posix()
            if p.suffix != '.py':
                continue
            if exclu(relatif) or any(fnmatch.fnmatchcase(relatif, m) for m in exclusions):
                ignores.append(relatif)
            elif p.is_symlink() or not p.is_file():
                raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
            else:
                fichiers[relatif] = empreinte(p)
    if not fichiers:
        raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
    return fichiers, ignores


def _ressources(source, selection):
    resultat = {}
    for texte in selection:
        p = PurePosixPath(texte)
        if p.is_absolute() or '..' in p.parts or '\\' in texte or not p.parts:
            raise ErreurSecurite('RESSOURCE_INTERDITE')
        cible = source/p
        if not cible.exists() or cible.is_symlink():
            raise ErreurSecurite('RESSOURCE_INTERDITE')
        candidats = [cible] if cible.is_file() else list(cible.rglob('*'))
        for candidat in candidats:
            if candidat.is_symlink():
                raise ErreurSecurite('RESSOURCE_INTERDITE')
            if candidat.is_dir():
                continue
            relatif = candidat.relative_to(source).as_posix()
            if (not candidat.is_file() or not candidat.resolve().is_relative_to(source)
                    or not ressource_autorisee(relatif) or relatif.casefold() in {n.casefold() for n in TECHNIQUES}
                    or candidat.stat().st_size > MAX_OBJET):
                raise ErreurSecurite('RESSOURCE_INTERDITE')
            if candidat.name == 'requirements.txt':
                lignes = candidat.read_text().splitlines()
                if any(l.strip() and not l.lstrip().startswith('#') and not re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+', l.strip()) for l in lignes):
                    raise ErreurSecurite('RESSOURCE_INTERDITE')
            resultat[relatif] = empreinte(candidat)
    return resultat


def _emplacements(source, sortie, editeur):
    outil = Path(__file__).resolve().parents[1]
    if not source.is_dir() or not sortie.parent.is_dir() or not editeur.parent.is_dir():
        raise ErreurSecurite('DESTINATION_INVALIDE')
    if sortie.exists() or sortie.is_symlink() or editeur.exists() or editeur.is_symlink():
        raise ErreurSecurite('DESTINATION_EXISTANTE')
    if sortie.resolve().is_relative_to(source) or source.is_relative_to(sortie.resolve()):
        raise ErreurSecurite('DESTINATION_INVALIDE')
    if any(editeur.is_relative_to(p) or p.is_relative_to(editeur) for p in (source, sortie.resolve(), outil)):
        raise ErreurSecurite('CLES_DANS_PROJET_INTERDITES')
    if any((p/'.git').exists() for p in (editeur, *editeur.parents)):
        raise ErreurSecurite('CLES_DANS_PROJET_INTERDITES')


def _ecrire_prive(dossier, nom, contenu):
    securiser_dossier_prive(dossier)
    fd = os.open(dossier/nom, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as fichier:
        fichier.write(contenu)


def exporter(source, sortie, editeur, module, ressources=(), exclusions=(), flask=False, commandes=(), trousseau=None, groupes=None, cle_unique=False, cible=None, usage_coffre="standard"):
    if usage_coffre not in {'standard', 'editeur'}:
        raise ErreurSecurite('DESCRIPTION_INVALIDE')
    cible_execution = cible
    source, sortie, editeur = Path(source).resolve(), Path(sortie).absolute(), Path(editeur).resolve()
    _emplacements(source, sortie, editeur)
    if type(module) is not str or not all(p.isidentifier() for p in module.split('.')):
        raise ErreurSecurite('DESCRIPTION_INVALIDE')
    commandes = sorted(set(('run', *commandes))) if flask else []
    if any(not re.fullmatch('[a-zA-Z0-9_-]+', c) or c == 'shell' for c in commandes):
        raise ErreurSecurite('COMMANDE_NON_AUTORISEE')
    if type(cle_unique) is not bool or (cle_unique and groupes is not None):
        raise ErreurSecurite('GROUPES_INVALIDES')
    aleatoire = groupes is None and not cle_unique
    fichiers, ignores = _selection_python(source, exclusions)
    donnees = _ressources(source, ressources)
    definition_groupes, cles_groupes = None, {}
    cle = secrets.token_bytes(32)
    if groupes is not None:
        definition_groupes, cles_groupes = preparer_groupes(groupes, fichiers, cle)
        # Une politique privée ne doit pas être livrée comme ressource publique.
        for relatif in donnees:
            if (source/relatif).stat().st_size <= MAX_OBJET:
                try:
                    contenu = json_strict((source/relatif).read_bytes())
                except ErreurSecurite:
                    continue
                if contenu == groupes:
                    raise ErreurSecurite('RESSOURCE_INTERDITE')
    coffre = trousseau if trousseau is not None else coffre_systeme(editeur=usage_coffre == "editeur")
    signature = Ed25519PrivateKey.generate()
    inscrits, publie_editeur = [], False
    identifiant = None
    attendus_editeur = {}
    try:
        with tempfile.TemporaryDirectory(prefix='.export-protege-', dir=sortie.parent) as temp, tempfile.TemporaryDirectory(prefix='.editeur-', dir=editeur.parent) as temp_editeur:
            temp = Path(temp).resolve()
            sources = temp/'sources'
            sources.mkdir()
            for relatif, attendu in fichiers.items():
                cible = sources/relatif
                cible.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source/relatif, cible)
                if empreinte(cible) != attendu:
                    raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
            archive = temp/'archive'
            try:
                extraire_projet(sources, archive)
            except ExtractionError as erreur:
                raise ErreurSecurite('SOURCE_NON_PROTEGEABLE') from erreur
            description = json_strict((archive/'dependances.json').read_bytes())
            if module not in description['modules'] or any(m['limites_execution'] for m in description['modules'].values()):
                raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
            if set(description['modules']) & (set(sys.builtin_module_names) | {'eclatement'}):
                raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
            # Refuser une dépendance statique vers un module local volontairement exclu.
            for liaison in description['imports']:
                demande = liaison['module_demande']
                if not demande:
                    continue
                candidats = [demande.replace('.', '/')]
                if liaison['symbole']:
                    candidats.append((demande + '.' + liaison['symbole']).replace('.', '/'))
                if any((i.endswith('/') and c.startswith(i.rstrip('/') + '/')) or c + '.py' == i
                       or (i.endswith('/') and c == i.rstrip('/')) for i in ignores for c in candidats):
                    raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
            description['execution'] = {'module': module, 'flask': bool(flask), 'commandes': commandes, 'ressources': sorted(donnees), 'orchestration': 1}
            if cible_execution is not None:
                from .plateformes import verifier_cible_document
                verifier_cible_document(cible_execution)
                description['execution']['cible'] = cible_execution
            fragments = {info['fichier']: chemin_interne(archive, info['fichier']).read_bytes() for info in description['composantes'].values()}
            if aleatoire:
                definition_groupes, cles_groupes = preparer_groupes_aleatoires(description, cle)
            preparation = temp/'distribution'
            preparation.mkdir()
            support = preparation/SUPPORT
            support.mkdir()
            (support/'__init__.py').write_text('', encoding='utf-8')
            for nom in RUNTIME:
                shutil.copy2(source_moteur(nom), support/nom)
            (preparation/'lancer.py').write_text(LANCEUR, encoding='utf-8')
            (preparation/'README_UTILISATION.md').write_text(NOTICE, encoding='utf-8')
            (preparation/'requirements_moteur.txt').write_text((Path(__file__).resolve().parents[1]/'requirements.txt').read_text(), encoding='utf-8')
            for relatif, attendu in donnees.items():
                cible = preparation/relatif
                cible.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source/relatif, cible)
                if empreinte(cible) != attendu:
                    raise ErreurSecurite('RESSOURCE_INTERDITE')
            proteges = {p.relative_to(preparation).as_posix(): empreinte(p) for p in preparation.rglob('*') if p.is_file()}
            modules = {nom: {'mode': 'eclate'} for nom in fichiers}
            ecrire_programme(preparation/'.eclatement', description, fragments, proteges, modules,
                             cle, signature.private_bytes_raw(), definition_groupes, cles_groupes, aleatoire)
            audit = controler_distribution(preparation, donnees)
            identifiant = json_strict((preparation/'.eclatement/index.json').read_bytes())['paquet_id']
            if _selection_python(source, exclusions)[0] != fichiers or _ressources(source, ressources) != donnees:
                raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
            prive = Path(temp_editeur).resolve()/'identite'
            prive.mkdir(mode=0o700)
            _ecrire_prive(prive, 'signature.key', signature.private_bytes_raw())
            _ecrire_prive(prive, 'verification.pub', signature.public_key().public_bytes_raw())
            bilan = {'format': 1, 'paquet_id': identifiant, 'modules': len(fichiers), 'composantes': len(fragments),
                     'ressources': sorted(donnees), 'exclusions': sorted(ignores),
                     'cle_aes': 'Trousseau macOS ; aucun fichier AES', 'audit_distribution': audit}
            if definition_groupes is not None:
                bilan['format'] = 3 if aleatoire else 2
                bilan['groupes'] = {g['nom']: g['composantes' if aleatoire else 'sources'] for g in definition_groupes.values()}
                bilan['mode_groupes'] = 'composantes_aleatoires' if aleatoire else 'sources_explicites'
                bilan['cles_trousseau'] = {'description': identifiant, 'groupes': {
                    g['nom']: gid for gid, g in definition_groupes.items()}}
                bilan['cle_aes'] = 'Clés indépendantes dans le Trousseau macOS ; aucun fichier AES'
            # Les imports métier chiffrés sont invisibles au compilateur natif.
            bilan['imports_externes'] = sorted({l['module_demande'].split('.')[0] for l in description['imports']
                if l['module_demande'] and l['etat'] != 'local'})
            bilan['imports_tiers'] = sorted({l['module_demande'].split('.')[0] for l in description['imports']
                if l['module_demande'] and l['etat'] != 'local' and l['module_demande'].split('.')[0] not in sys.stdlib_module_names})
            bilan['usage_coffre'] = usage_coffre
            if cible_execution is not None:
                bilan['cible'] = cible_execution
            bilan['orchestration'] = 'chainage_entrees_sorties_v1'
            _ecrire_prive(prive, 'rapport_editeur.json', octets_json(bilan))
            attendus_editeur = {p.name: empreinte(p) for p in prive.iterdir()}
            coffre.ajouter(identifiant, cle)
            inscrits.append(identifiant)
            for gid, valeur in cles_groupes.items():
                coffre.ajouter(gid, valeur)
                inscrits.append(gid)
            publier(prive, editeur)
            publie_editeur = True
            publier(preparation, sortie)
    except BaseException as erreur:
        nettoyage_editeur_incomplet = False
        try:
            if publie_editeur and editeur.is_dir() and {p.name for p in editeur.iterdir()} == set(attendus_editeur):
                if all(p.is_file() and not p.is_symlink() and empreinte(p) == attendus_editeur[p.name] for p in editeur.iterdir()):
                    for p in editeur.iterdir():
                        p.unlink()
                    editeur.rmdir()
        except OSError:
            nettoyage_editeur_incomplet = True
        # Nettoyer toutes les entrées créées, même si un premier retrait échoue.
        nettoyage_incomplet = False
        for compte in reversed(inscrits):
            try:
                coffre.supprimer(compte)
            except Exception:
                nettoyage_incomplet = True
        if nettoyage_incomplet:
            raise ErreurSecurite('NETTOYAGE_TROUSSEAU_INCOMPLET') from erreur
        if nettoyage_editeur_incomplet:
            raise ErreurSecurite('NETTOYAGE_EXPORT_INCOMPLET') from erreur
        raise
    finally:
        cle = None
        cles_groupes.clear()
    return {**bilan, 'sortie': str(sortie), 'editeur': str(editeur)}
