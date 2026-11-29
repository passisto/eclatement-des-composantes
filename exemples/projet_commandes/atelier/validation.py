"""Validation explicite des données avant de construire les objets."""


class ErreurCommande(ValueError):
    """Une commande invalide ne doit pas interrompre le reste du lot."""


def normaliser_reference(reference):
    if not isinstance(reference, str):
        raise ErreurCommande("La référence du produit doit être un texte.")
    return reference.strip().upper()


def valider_commande(donnees, catalogue):
    identifiant = donnees.get("id", "").strip()
    if not identifiant:
        raise ErreurCommande("L'identifiant de commande est obligatoire.")
    lignes = donnees.get("lignes", [])
    if not lignes:
        raise ErreurCommande("La commande doit contenir au moins une ligne.")

    lignes_valides = []
    for position, ligne in enumerate(lignes, start=1):
        reference = normaliser_reference(ligne.get("reference", ""))
        quantite = ligne.get("quantite")
        if reference not in catalogue:
            raise ErreurCommande(f"Ligne {position} : produit inconnu {reference}.")
        if isinstance(quantite, bool) or not isinstance(quantite, int) or quantite <= 0:
            raise ErreurCommande(f"Ligne {position} : la quantité doit être un entier positif.")
        lignes_valides.append({"reference": reference, "quantite": quantite})
    return {
        "id": identifiant,
        "fidele": bool(donnees.get("fidele", False)),
        "lignes": lignes_valides,
    }
