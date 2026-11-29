def choisir(condition):
    """Aucune règle confidentielle réelle dans cet exemple."""
    if condition:
        from fichier3 import calculer
        return calculer()
    from fichier4 import calculer
    return calculer()
