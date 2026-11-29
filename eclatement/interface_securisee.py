"""Commandes du prototype protégé ; aucune clé n'est passée en clair en argument."""

from pathlib import Path

from .contrats import ErreurSecurite, json_strict, octets_json, refuser


def ajouter_commandes(commandes):
    cles = commandes.add_parser("generer-cles", help="Créer des clés de développement hors du projet")
    cles.add_argument("destination", help="Nouveau dossier privé, hors du projet")

    protection = commandes.add_parser("proteger", help="Chiffrer et signer une archive extraite")
    protection.add_argument("source")
    protection.add_argument("destination")
    protection.add_argument("--politique", required=True)
    protection.add_argument("--cle-chiffrement", required=True)
    protection.add_argument("--cle-signature", required=True)
    protection.add_argument("--version", default="1")

    for nom, aide in (
        ("executer-protege", "Exécuter une intention validée depuis un paquet signé"),
        ("catalogue-protege", "Afficher uniquement le catalogue public des opérations"),
        ("executer-orchestre", "Exécuter avec jetons et renouvellement local des clés"),
    ):
        commande = commandes.add_parser(nom, help=aide)
        commande.add_argument("paquet")
        commande.add_argument("--cle-dechiffrement", required=True)
        commande.add_argument("--cle-verification", required=True, help="Clé publique de confiance, hors du paquet")
        if nom in {"executer-protege", "executer-orchestre"}:
            commande.add_argument("--intention", required=True, help="Fichier JSON de demande, pas de code libre")
        if nom == "executer-orchestre":
            commande.add_argument("--mesures", action="store_true", help="Afficher les compteurs et durées sur la sortie d'erreur")


def executer_commande(args):
    try:
        from .protection import (
            MAX_OBJET, PaquetProtege, generer_cles, lire_cle, lire_limite, proteger_archive,
        )
        from .controleur import Controleur, MAX_INTENTION
    except ImportError as erreur:
        raise ErreurSecurite("DEPENDANCE_CRYPTOGRAPHY_ABSENTE") from erreur

    if args.commande == "generer-cles":
        generer_cles(args.destination)
        print("Clés de développement créées hors du projet. Conserver signature.key côté éditeur.")
    elif args.commande == "proteger":
        politique = json_strict(lire_limite(args.politique, MAX_OBJET))
        proteger_archive(
            args.source, args.destination, politique,
            lire_cle(args.cle_chiffrement, privee=True),
            lire_cle(args.cle_signature, privee=True), args.version,
        )
        print("Paquet chiffré et signé créé.")
    else:
        racine = Path(args.paquet).resolve()
        for chemin in (args.cle_dechiffrement, args.cle_verification):
            if Path(chemin).resolve().is_relative_to(racine):
                refuser("CLES_DANS_PAQUET_INTERDITES")
        cle = lire_cle(args.cle_dechiffrement, privee=True)
        verification = lire_cle(args.cle_verification)
        # Charger et borner l'intention avant de lire le paquet.
        contenu = None
        if args.commande in {"executer-protege", "executer-orchestre"}:
            contenu = lire_limite(args.intention, MAX_INTENTION)
        with PaquetProtege(racine, cle, verification) as paquet:
            controleur = Controleur(paquet)
            if args.commande == "executer-orchestre":
                resultat = executer_orchestre(args, controleur, contenu)
            else:
                resultat = (controleur.catalogue_public() if contenu is None
                            else controleur.executer(contenu))
        print(octets_json(resultat).decode("utf-8"))


def executer_orchestre(args, controleur, contenu):
    import sys
    import time

    from .orchestration import SessionOrchestration

    # Refuser une intention interdite avant de préparer ses clés d'exécution.
    controleur.valider(contenu)
    with SessionOrchestration() as session:
        debut = time.perf_counter()
        resultat = controleur.executer(contenu, session=session)
        if args.mesures:
            bilan = {**session.bilan(),
                     "secondes_execution": round(time.perf_counter() - debut, 6)}
            print(octets_json(bilan).decode("utf-8"), file=sys.stderr)
        return resultat
