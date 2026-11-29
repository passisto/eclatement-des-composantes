"""Orchestration du lot ; les options choisissent les fonctions à appeler."""

from .donnees import charger_catalogue, charger_lot
from .journal import operation
from .livraison import calculer_express, calculer_standard
from .modeles import Commande
from .rapport import compter_articles, construire_rapport, formater_euros
from .remises import appliquer_fidelite, sans_remise
from .validation import ErreurCommande, valider_commande


def calculer_facture(commande, reducteur, calcul_livraison, livraison):
    brut = commande.total_brut()
    net, reduction = reducteur(commande, brut)
    frais = calcul_livraison(net)
    return {
        "id": commande.identifiant,
        "lignes": commande.etiquettes(),
        "articles": compter_articles(commande.lignes),
        "brut_centimes": brut,
        "reduction_centimes": reduction,
        "livraison": livraison,
        "frais_centimes": frais,
        "total_centimes": net + frais,
        "total_affiche": formater_euros(net + frais),
    }


def traiter_lot(scenario="standard", livraison="standard", remise="fidelite"):
    if livraison not in {"standard", "express"}:
        raise ValueError("Livraison inconnue : standard ou express attendu.")
    if remise not in {"fidelite", "aucune"}:
        raise ValueError("Remise inconnue : fidelite ou aucune attendu.")
    calcul_livraison = calculer_express if livraison == "express" else calculer_standard
    reducteur = appliquer_fidelite if remise == "fidelite" else sans_remise

    catalogue = charger_catalogue()
    donnees = charger_lot(scenario)
    factures = []
    erreurs = []
    evenements = []
    position = 0
    while position < len(donnees):
        brute = donnees[position]
        position += 1
        identifiant = brute.get("id", "sans-identifiant")
        try:
            with operation(evenements, identifiant):
                valide = valider_commande(brute, catalogue)
                commande = Commande.depuis_donnees(valide, catalogue)
                facture = calculer_facture(commande, reducteur, calcul_livraison, livraison)
                factures.append(facture)
        except ErreurCommande as error:
            erreurs.append({"id": identifiant, "message": str(error)})
        else:
            evenements.append(f"acceptee:{identifiant}")
        finally:
            evenements.append(f"traitee:{identifiant}")

    return construire_rapport(factures, erreurs, evenements, scenario, livraison, remise)
