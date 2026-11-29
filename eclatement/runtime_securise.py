"""Lecture d'un paquet signé et activation du moteur avec une clé du Trousseau."""
from contextlib import contextmanager
import importlib
from pathlib import Path
import re
import sys
import types

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .contrats import ErreurSecurite, json_strict
from .distribution import controler_distribution, manifeste_natif, controler_natif
from .execution import Moteur
from .execution_chainee import MoteurChaine
from .orchestration import ArretOrchestration
from .programme_protege import FORMATS, ProgrammeProtege
from .protection import MAX_INDEX, lire_limite
from .trousseau import coffre_systeme


def index_authentifie(dossier, publique):
    dossier = Path(dossier).resolve()
    brut = lire_limite(dossier/'.eclatement/index.json', MAX_INDEX)
    signature = lire_limite(dossier/'.eclatement/signature.bin', 64)
    try:
        Ed25519PublicKey.from_public_bytes(publique).verify(signature, brut)
    except (InvalidSignature, ValueError):
        raise ErreurSecurite('SIGNATURE_INVALIDE') from None
    index = json_strict(brut)
    if (type(index) is not dict or type(index.get('format')) is not str or index['format'] not in FORMATS
            or type(index.get('paquet_id')) is not str
            or not re.fullmatch('[a-f0-9]{32}', index['paquet_id'])):
        raise ErreurSecurite('PAQUET_INVALIDE')
    return index


def configuration(description):
    config = description.get('execution')
    attendus = {'module', 'flask', 'commandes', 'ressources'}
    if (type(config) is not dict or set(config) not in (attendus, attendus | {'orchestration'}, attendus | {'orchestration', 'cible'})
            or type(config['module']) is not str or config['module'] not in description['modules']
            or type(config['flask']) is not bool
            or type(config['commandes']) is not list or type(config['ressources']) is not list
            or any(type(c) is not str for c in config['commandes'] + config['ressources'])):
        raise ErreurSecurite('DESCRIPTION_INVALIDE')
    if 'orchestration' in config and (type(config['orchestration']) is not int or config['orchestration'] != 1):
        raise ErreurSecurite('DESCRIPTION_INVALIDE')
    if 'cible' in config:
        from .plateformes import verifier_cible_document
        verifier_cible_document(config['cible'])
    return config


@contextmanager
def ouvrir(dossier, verification, trousseau=None):
    """La signature est vérifiée AVANT toute demande de clé au Trousseau."""
    dossier, verification = Path(dossier).resolve(), Path(verification).resolve()
    if verification.is_relative_to(dossier):
        raise ErreurSecurite('CLES_DANS_PAQUET_INTERDITES')
    publique = lire_limite(verification, 32)
    if len(publique) != 32:
        raise ErreurSecurite('CLE_INVALIDE')
    index = index_authentifie(dossier, publique)
    natif = manifeste_natif(dossier, publique)
    coffre = trousseau if trousseau is not None else coffre_systeme()
    cle = coffre.lire(index['paquet_id'])
    paquet = moteur = None
    try:
        paquet = ProgrammeProtege(dossier, cle, publique, fournisseur_groupes=coffre.lire, inventaire_natif=natif)
        config = configuration(paquet.lire_description())
        if 'cible' in config:
            from .plateformes import cible_locale, verifier_cible_document
            if verifier_cible_document(config['cible']) != cible_locale():
                raise ErreurSecurite('CIBLE_INCOMPATIBLE')
        # La racine logique des modules est celle des ressources, pas .eclatement/.
        if paquet.document['format'] == 3 and config.get('orchestration') != 1:
            raise ErreurSecurite('DESCRIPTION_INVALIDE')
        classe = MoteurChaine if config.get('orchestration') == 1 else Moteur
        moteur = classe(dossier, stockage=paquet)
        with moteur.activer():
            yield moteur, paquet, config
            if isinstance(moteur, MoteurChaine):
                moteur.chaines.verifier_fin()
    finally:
        if isinstance(moteur, MoteurChaine):
            moteur.fermer()
        if paquet is not None:
            paquet.fermer()
        cle = None  # Libérer une référence n'est pas un effacement mémoire garanti.


def controler(dossier, verification, trousseau=None):
    with ouvrir(dossier, verification, trousseau) as (moteur, paquet, config):
        paquet.verifier_cles_groupes()
        natif = manifeste_natif(dossier, Path(verification).read_bytes())
        audit = controler_natif(dossier, natif) if natif else controler_distribution(
            dossier, config['ressources'], historique='orchestration' not in config,
            avant_multios='_support_protege/plateformes.py' not in paquet.document['inventaire'])
        if paquet.document['format'] >= 2:
            audit['groupes_verifies'] = len(paquet.document['groupes'])
        audit['orchestration'] = config.get('orchestration') == 1
        return {**audit, 'signature': 'valide', 'integrite': 'valide',
                'composantes': len(moteur.elements), 'execution_metier': False}


def executer_script(moteur, nom, arguments):
    paquet = nom.rpartition('.')[0]
    if paquet:
        importlib.import_module(paquet)
    principal = types.ModuleType('__main__')
    principal.__package__ = paquet
    principal.__spec__ = moteur.find_spec(nom)
    ancien_main, ancien_argv = sys.modules.get('__main__'), sys.argv
    sys.modules['__main__'] = principal
    sys.argv = [nom, *arguments]
    try:
        moteur.initialiser_module(principal, nom)
    finally:
        sys.argv = ancien_argv
        if ancien_main is None:
            sys.modules.pop('__main__', None)
        else:
            sys.modules['__main__'] = ancien_main


def executer(dossier, verification, arguments=(), trousseau=None):
    with ouvrir(dossier, verification, trousseau) as (moteur, paquet, config):
        if not config['flask']:
            return executer_script(moteur, config['module'], list(arguments))
        # Une distribution n'expose pas le shell et le débogueur de développement.
        if not arguments or arguments[0] not in config['commandes']:
            raise ErreurSecurite('COMMANDE_NON_AUTORISEE')
        interdits = {'--app', '-A', '--debug', '--env-file', '-e', '--reload', '--debugger'}
        if any(a.split('=')[0] in interdits or a.startswith(('-A', '-e')) for a in arguments[1:]):
            raise ErreurSecurite('COMMANDE_NON_AUTORISEE')
        from flask.cli import cli
        args = ['--app', config['module'], '--no-debug', *arguments]
        if arguments[0] == 'run':
            args.extend(['--no-reload', '--no-debugger'])
        return cli.main(args=args, prog_name='lancer.py')


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description='Lancer un paquet protégé avec sa clé publique de confiance externe.')
    parser.add_argument('--verification', required=True, help='Clé publique de confiance, hors du paquet')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--demander-activation', metavar='FICHIER', help='Créer une demande publique sans exécuter le métier')
    actions.add_argument('--activer', metavar='FICHIER', help='Importer une réponse signée de l’éditeur dans le coffre du poste')
    actions.add_argument('--controler', action='store_true', help='Vérifier sans exécuter le métier ; paquet de distribution propre')
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    dossier = Path(__file__).resolve().parents[1]
    transmis = args.arguments[1:] if args.arguments[:1] == ['--'] else args.arguments
    try:
        if args.demander_activation or args.activer:
            from .activation import demander_activation, installer_activation
            publique = lire_limite(Path(args.verification), 32)
            index = index_authentifie(dossier, publique)
            natif = manifeste_natif(dossier, publique)
            if args.demander_activation:
                resultat = demander_activation(args.demander_activation)
            else:
                def valider(cles):
                    if index['paquet_id'] not in cles:
                        raise ErreurSecurite('ACTIVATION_INVALIDE')
                    paquet = ProgrammeProtege(dossier, cles[index['paquet_id']], publique,
                                             fournisseur_groupes=lambda gid: cles[gid], inventaire_natif=natif)
                    try:
                        attendus = {index['paquet_id']} | set(paquet.document.get('groupes', {}))
                        if set(cles) != attendus:
                            raise ErreurSecurite('ACTIVATION_INVALIDE')
                        config = configuration(paquet.lire_description())
                        if 'cible' in config:
                            from .plateformes import cible_locale, verifier_cible_document
                            if verifier_cible_document(config['cible']) != cible_locale():
                                raise ErreurSecurite('CIBLE_INCOMPATIBLE')
                        paquet.verifier_cles_groupes()
                    finally:
                        paquet.fermer()
                resultat = installer_activation(args.activer, args.verification, index['paquet_id'], valider)
            print(json.dumps(resultat, ensure_ascii=False))
        elif args.controler:
            print(json.dumps(controler(dossier, args.verification), ensure_ascii=False))
        else:
            executer(dossier, args.verification, transmis)
    except (ErreurSecurite, ArretOrchestration) as erreur:
        parser.exit(1, f'Erreur : {erreur}\n')
