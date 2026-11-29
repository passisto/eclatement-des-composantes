"""Interface en français ; l'accord porte sur chaque cible, jamais sur toutes implicitement."""
import json
from pathlib import Path
import sys

from .compatibilite import analyser_compatibilite
from .contrats import ErreurSecurite, json_strict
from .multios import AvertissementsAValider, fabriquer_multios
from .plateformes import lire_cible
from .protection import lire_limite, MAX_INDEX


def ajouter_commandes(parser):
    analyse = parser.add_parser('analyser-compatibilite', help='Diagnostic macOS/Windows/Linux sans exécuter le projet')
    analyse.add_argument('source')
    analyse.add_argument('--cible', action='append', required=True, help='macos[:arm64|x86_64], windows[:...], linux[:...] ; répétable')
    analyse.add_argument('--exclure', action='append', default=[])
    multi = parser.add_parser('exporter-multios', help='Un dossier par OS/architecture, avec validation des avertissements')
    multi.add_argument('source')
    multi.add_argument('sortie')
    multi.add_argument('--editeur', required=True)
    multi.add_argument('--module', required=True)
    multi.add_argument('--cible', action='append', required=True)
    multi.add_argument('--accepter-avertissements', action='append', default=[], help='Cible explicitement validée après lecture du diagnostic ; répétable')
    multi.add_argument('--ressource', action='append', default=[])
    multi.add_argument('--exclure', action='append', default=[])
    multi.add_argument('--flask', action='store_true')
    multi.add_argument('--commande-flask', action='append', default=[])
    modes = multi.add_mutually_exclusive_group()
    modes.add_argument('--groupes')
    modes.add_argument('--cle-unique', action='store_true')
    compiler = parser.add_parser('compiler-moteur', help='Construire un dossier cible sur un OS/architecture correspondant avec Nuitka')
    compiler.add_argument('dossier')
    compiler.add_argument('sortie')
    compiler.add_argument('--verification', required=True)
    compiler.add_argument('--cle-signature', required=True)
    compiler.add_argument('--journal', required=True)
    compiler.add_argument('--python-construction', help='Python de l’environnement Nuitka séparé')
    maitre = parser.add_parser('compiler-maitre', help='Construire cette application maître pour le poste de construction courant')
    maitre.add_argument('sortie')
    maitre.add_argument('--journal', required=True)
    maitre.add_argument('--python-construction')
    demande = parser.add_parser('demander-activation', help='Créer une demande publique sur le poste final ; privé conservé au coffre')
    demande.add_argument('sortie')
    reponse = parser.add_parser('preparer-activation', help='Éditeur : envelopper les clés pour la demande publique du client vérifié')
    reponse.add_argument('editeur')
    reponse.add_argument('demande')
    reponse.add_argument('sortie')


COMMANDES = {'analyser-compatibilite', 'exporter-multios', 'compiler-moteur', 'compiler-maitre', 'demander-activation', 'preparer-activation'}


def executer(args):
    if args.commande == 'analyser-compatibilite':
        resultat = analyser_compatibilite(args.source, [lire_cible(c) for c in args.cible], args.exclure)
    elif args.commande == 'exporter-multios':
        cibles = [lire_cible(c) for c in args.cible]
        rapport = analyser_compatibilite(args.source, cibles, args.exclure)
        validations = {lire_cible(c).identifiant for c in args.accepter_avertissements}
        if not validations <= {c.identifiant for c in cibles}:
            raise ErreurSecurite('CIBLE_INVALIDE')
        for diagnostic in rapport['cibles']:
            if diagnostic['avertissements'] and diagnostic['identifiant'] not in validations:
                print(json.dumps(diagnostic, ensure_ascii=False, indent=2), file=sys.stderr)
                if sys.stdin.isatty():
                    cible = diagnostic['identifiant']
                    confirmation = input(f"Saisir CONTINUER {cible} pour décomposer malgré les avertissements, ou Entrée pour annuler : ")
                    if confirmation == 'CONTINUER ' + cible:
                        validations.add(cible)
        if any(c['avertissements'] and c['identifiant'] not in validations for c in rapport['cibles']):
            raise AvertissementsAValider(rapport)
        # L'accord interactif ne survit pas à une modification des sources entre les deux analyses.
        controle = analyser_compatibilite(args.source, cibles, args.exclure)
        if controle != rapport:
            raise ErreurSecurite('SOURCE_NON_PROTEGEABLE')
        groupes = json_strict(lire_limite(Path(args.groupes), MAX_INDEX)) if args.groupes else None
        resultat = fabriquer_multios(args.source, args.sortie, args.editeur, args.module, cibles, validations,
                                    args.ressource, args.exclure, args.flask, args.commande_flask,
                                    groupes, args.cle_unique, empreinte_validee=rapport['empreinte_sources'])
    elif args.commande == 'compiler-moteur':
        from .construction import compiler_job
        resultat = compiler_job(args.dossier, args.sortie, args.verification, args.cle_signature, args.journal, args.python_construction)
    elif args.commande == 'compiler-maitre':
        from .construction import compiler_maitre
        resultat = compiler_maitre(args.sortie, args.journal, args.python_construction)
    elif args.commande == 'demander-activation':
        from .activation import demander_activation
        resultat = demander_activation(args.sortie)
    else:
        from .activation import preparer_activation
        resultat = preparer_activation(args.editeur, args.demande, args.sortie)
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
