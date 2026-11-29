import argparse
import json
import sys

from .extraction import ExtractionError, extraire_projet
from .execution import ExecutionError, Moteur
from .contrats import ErreurSecurite, json_strict
from .protection import lire_limite, MAX_INDEX
from pathlib import Path
from .interface_securisee import ajouter_commandes, executer_commande
from .transformation import TransformationError, transformer
from .export_securise import exporter
from .runtime_securise import controler
from .commandes_multios import ajouter_commandes as ajouter_multios, executer as executer_multios, COMMANDES as MULTIOS


def main():
    parser = argparse.ArgumentParser(description="Éclater un projet et exécuter ses fonctions à la demande.")
    commandes = parser.add_subparsers(dest="commande", required=True)
    securise = commandes.add_parser('exporter-securise', help='Exporter tout le Python métier en fragments chiffrés, avec clés dans le coffre du système')
    securise.add_argument('source')
    securise.add_argument('sortie')
    securise.add_argument('--editeur', required=True, help='Nouveau dossier privé hors Git et hors du paquet')
    securise.add_argument('--module', required=True, help='Module d’entrée Python, par exemple principal ou mon_application')
    securise.add_argument('--flask', action='store_true', help='Utiliser les commandes Flask plutôt qu’un script')
    securise.add_argument('--ressource', action='append', default=[], help='Fichier ou dossier non Python explicitement retenu ; répétable')
    securise.add_argument('--exclure', action='append', default=[], help='Motif de code source à exclure ; répétable')
    securise.add_argument('--commande-flask', action='append', default=[], help='Commande Flask autorisée en plus de run ; shell interdit')
    modes = securise.add_mutually_exclusive_group()
    modes.add_argument('--cle-unique', action='store_true', help='Conserver le format 1 à clé unique ; le chaînage reste actif')
    modes.add_argument('--groupes', help='JSON privé : affectation explicite de chaque source à un groupe de chiffrement')
    controle = commandes.add_parser('controler-distribution', help='Vérifier signature, chiffrés et contenu sans lancer le métier')
    controle.add_argument('dossier')
    controle.add_argument('--verification', required=True, help='Clé publique de confiance externe')
    transformation = commandes.add_parser("transformer", help="Exporter un logiciel complet en mode mixte protégé")
    transformation.add_argument("source", help="Dossier source, jamais exécuté pendant l'analyse")
    transformation.add_argument("sortie", help="Nouveau dossier extérieur à la source")
    transformation.add_argument("--cles", help="Nouveau dossier de clés extérieur à tout dépôt Git")
    transformation.add_argument("--conserver", action="append", default=[], help="Motif de fichiers Python à conserver entiers (répétable)")
    extraction = commandes.add_parser("extraire", help="Analyser sans exécuter le code")
    extraction.add_argument("source")
    extraction.add_argument("sortie", help="Nouveau dossier, extérieur à la source")
    execution = commandes.add_parser("executer", help="Exécuter du code de confiance depuis les fragments")
    execution.add_argument("dossier")
    execution.add_argument("module", help="Exemple : principal ou paquet.principal")
    execution.add_argument("--fonction", help="Fonction à appeler ; sinon exécuter le module comme un script")
    execution.add_argument("--arguments", default="{}", help="Objet JSON des arguments nommés de la fonction")
    execution.add_argument("--trace", help="Nouveau fichier JSON des chargements réellement effectués")
    execution.add_argument("--argv", nargs=argparse.REMAINDER, default=[], help="Arguments du script (à placer en dernier)")
    ajouter_multios(commandes)
    ajouter_commandes(commandes)
    valeurs = sys.argv[1:]
    # Conserver l'ancienne commande d'extraction à deux chemins.
    if valeurs and valeurs[0] not in {*commandes.choices, "-h", "--help"}:
        valeurs = ["extraire", *valeurs]
    args = parser.parse_args(valeurs)
    try:
        if args.commande in MULTIOS:
            executer_multios(args)
        elif args.commande == 'exporter-securise':
            groupes = json_strict(lire_limite(Path(args.groupes), MAX_INDEX)) if args.groupes else None
            rapport = exporter(args.source, args.sortie, args.editeur, args.module, args.ressource,
                               args.exclure, args.flask, args.commande_flask, groupes=groupes, cle_unique=args.cle_unique)
            print(f"Export protégé : {rapport['sortie']}")
            print(f"{rapport['modules']} modules, {rapport['composantes']} composantes chiffrées.")
            print(f"Dossier éditeur privé : {rapport['editeur']}")
            print('Clés AES : coffre du système ; aucun fichier AES généré.')
            if 'groupes' in rapport:
                print(f"{len(rapport['groupes'])} groupes avec clés indépendantes, plus la clé des dépendances.")
            print('Contrôle des jetons d’entrée et de sortie : actif.')
        elif args.commande == 'controler-distribution':
            print(json.dumps(controler(args.dossier, args.verification), ensure_ascii=False))
        elif args.commande == "transformer":
            rapport = transformer(args.source, args.sortie, args.cles, args.conserver)
            print(f"Export : {rapport['sortie']}")
            print(f"Modules éclatés : {rapport['modules_eclates']} ; conservés : {rapport['modules_conserves']} ; composantes : {rapport['composantes']}.")
            print(f"Clés privées, à garder hors de Git : {rapport['cles']}")
        elif args.commande == "extraire":
            rapport = extraire_projet(args.source, args.sortie)
            print(f"{len(rapport)} composantes extraites dans {args.sortie}.")
        elif args.commande == "executer":
            arguments = json.loads(args.arguments)
            if not isinstance(arguments, dict):
                raise ExecutionError("--arguments doit être un objet JSON.")
            if args.trace:
                trace = Path(args.trace)
                if trace.exists() or trace.is_symlink():
                    raise ExecutionError("Le fichier de trace existe déjà ; choisir un nouveau nom.")
                if not trace.parent.is_dir():
                    raise ExecutionError("Le dossier parent du fichier de trace doit exister.")
            moteur = Moteur(args.dossier)
            try:
                resultat = moteur.executer(args.module, args.fonction, arguments, args.argv)
            finally:
                if args.trace:
                    moteur.ecrire_trace(args.trace)
            if args.fonction:
                print(repr(resultat))
        else:
            executer_commande(args)
    except ErreurSecurite as error:
        journal = getattr(error, 'journal', None)
        if journal:
            print('Journal de construction : ' + str(journal), file=sys.stderr)
        parser.exit(1, f"Erreur : {error}\n")
    except (TransformationError, ExtractionError, ExecutionError, OSError, json.JSONDecodeError) as error:
        if args.commande not in {"extraire", "executer", "transformer"}:
            parser.exit(1, "Erreur : OPERATION_ECHOUEE\n")
        parser.exit(1, f"Erreur : {error}\n")


if __name__ == "__main__":
    main()
