"""Ce module est conservé entier car il contient un générateur."""

def lignes(articles):
    for article in articles:
        yield f"{article['nom']} : {article['quantite']}"
