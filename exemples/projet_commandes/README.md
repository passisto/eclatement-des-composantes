# Exemple complexe : traitement d'un lot de commandes

Ce programme simule un petit atelier : il valide des commandes, construit des objets, calcule les remises et livraisons, puis produit un rapport. Toutes les données sont fictives. Aucun paiement, envoi réel, réseau ou écriture de données métier n'est effectué.

Les montants sont des **centimes entiers**, afin d'éviter les imprécisions des nombres décimaux. Les résultats sont déterministes pour pouvoir comparer le programme original à son exécution depuis les fragments.

## Fichiers et responsabilités

```text
projet_commandes/
├── principal.py             Point d'entrée et arguments du terminal
└── atelier/
    ├── __init__.py          Définit le paquet Python
    ├── donnees.py           Catalogue et lots fictifs
    ├── validation.py        Normalisation et exception métier
    ├── modeles.py           Produit, LigneCommande et Commande
    ├── remises.py           Remises et fonctions imbriquées
    ├── livraison.py         Tarifs standard et express, avec héritage
    ├── journal.py           Journal en mémoire et gestion de contexte
    ├── rapport.py           Récursion, agrégations et affichage en euros
    └── traitement.py        Coordination des étapes
```

```mermaid
flowchart TD
    P["principal.py : executer"] --> T["traitement.py : traiter_lot"]
    T --> D["donnees.py : charger catalogue et commandes"]
    T --> J["journal.py : ouvrir et fermer une opération"]
    T --> V["validation.py : contrôler les données"]
    T --> M["modeles.py : construire les objets"]
    T --> F["traitement.py : calculer_facture"]
    F --> M
    F --> R["remises.py : fidélité OU aucune remise"]
    F --> L["livraison.py : standard OU express"]
    F --> B["rapport.py : quantités et montants"]
    T --> B
```

Les flèches décrivent les principaux appels. Le schéma Mermaid s'affiche dans les lecteurs Markdown compatibles ; le texte reste consultable partout.

## Composantes illustrées

| Construction | Exemple |
|---|---|
| Plusieurs modules et imports relatifs | `atelier/traitement.py` importe `.modeles`, `.livraison`, etc. |
| Fonctions et appels entre fichiers | `executer` → `traiter_lot` → `valider_commande` |
| Fonctions imbriquées sur deux niveaux | `fabriquer_remise` → `appliquer` → `calculer_reduction` |
| Fermeture | La fonction retournée conserve le `taux` défini dans la fonction parente |
| Fonction passée comme argument | `calculer_facture` reçoit le réducteur et le calcul de livraison choisis |
| Classes et composition d'objets | Une Commande contient des LigneCommande, chacune contenant un Produit |
| Méthodes et constructeur | `__init__`, `total_brut`, `etiquettes` |
| Méthode de classe | `Commande.depuis_donnees`, décorée par `@classmethod` |
| Propriété calculée | `LigneCommande.sous_total`, décorée par `@property` |
| Héritage et `super()` | `TarifExpress` réutilise le calcul de `TarifStandard` |
| Boucles `for` et `while` | Validation des lignes et parcours du lot |
| Conditions et sélection de branche | Choix standard/express, fidélité/aucune |
| Générateurs et `yield` | `Commande.iter_lignes` et `journal.operation` |
| Décorateur et `with` | `@contextmanager` pour assurer la fermeture d'une opération |
| `try/except/else/finally` | Une commande invalide est refusée, le lot continue et l'événement final est conservé |
| Exception personnalisée | `ErreurCommande` dérive de `ValueError` |
| Récursion | `compter_articles` s'appelle sur la ligne suivante |
| Compréhensions et agrégations | Listes d'étiquettes, `sum`, `Counter` |
| Données et instructions au niveau module | Catalogue, lots et attributs de classe |
| Point d'entrée d'un script | `if __name__ == '__main__'` et `argparse` |

Les boucles et les blocs complets restent groupés selon les règles validées. Ainsi, le `with` du traitement est à l'intérieur du fragment `while`, plutôt que dans un fichier séparé. Les appels qu'il contient ciblent bien des fonctions ou méthodes différées.

Cet exemple couvre de nombreux cas, pas tout Python. Il n'utilise pas les constructions actuellement refusées par le moteur, comme `nonlocal`, les générateurs asynchrones ou les attributs privés `__attribut`.

## Exécuter le programme original

Depuis la racine de `eclatement-des-composantes` :

```bash
python3.15 -B exemples/projet_commandes/principal.py
python3.15 -B exemples/projet_commandes/principal.py --scenario erreurs --livraison express --remise aucune
```

Le rapport JSON affiche les commandes acceptées, les erreurs, les totaux et le journal de traitement.

## Éclater et exécuter les composantes

Pour garder les résultats dans le dossier de démonstration déjà exclu par `.gitignore`, créer d'abord son dossier parent s'il n'existe pas :

```bash
mkdir -p resultats-demo
python3.15 -B -m eclatement extraire exemples/projet_commandes resultats-demo/commandes
```

L'extraction produit **139 composantes** depuis **10 fichiers Python**, ainsi que `manifest.json` et `dependances.json`. Si `resultats-demo/commandes` existe déjà, choisir un autre dossier de sortie : l'outil refuse de l'écraser.

Cas standard, avec remise de fidélité :

```bash
python3.15 -B -m eclatement executer resultats-demo/commandes principal --fonction executer --arguments '{"scenario":"standard","livraison":"standard","remise":"fidelite"}' --trace trace-commandes-standard.json
```

Cas express, sans remise :

```bash
python3.15 -B -m eclatement executer resultats-demo/commandes principal --fonction executer --arguments '{"scenario":"standard","livraison":"express","remise":"aucune"}' --trace trace-commandes-express.json
```

Lot contenant des erreurs :

```bash
python3.15 -B -m eclatement executer resultats-demo/commandes principal --fonction executer --arguments '{"scenario":"erreurs"}' --trace trace-commandes-erreurs.json
```

Choisir un nouveau nom si un fichier de trace existe déjà. La commande `--fonction` affiche la représentation Python du dictionnaire renvoyé, pas du JSON ; les fichiers de trace sont en JSON.

## Résultats attendus

| Scénario | Livraison | Remise | Acceptées | Refusées | Total |
|---|---|---|---:|---:|---:|
| standard | standard | fidélité | 3 | 0 | 119,20 € |
| standard | express | fidélité | 3 | 0 | 146,20 € |
| standard | standard | aucune | 3 | 0 | 130,00 € |
| standard | express | aucune | 3 | 0 | 157,00 € |
| erreurs | standard | fidélité | 2 | 4 | 102,20 € |
| vide | standard | fidélité | 0 | 0 | 0,00 € |

Le lot d'erreurs contient un produit inconnu, une quantité nulle, une quantité booléenne et une commande vide. Les commandes valides placées avant et après ces erreurs sont traitées normalement.

Dans `fonctions_chargees` :

- En standard, `calculer_express` et `TarifExpress.calculer` sont absents.
- En express, `calculer_standard` est absent, mais `TarifStandard.calculer` est présent : la méthode express l'appelle via `super()`.
- Sans remise, `appliquer_fidelite` et les fonctions imbriquées de `fabriquer_remise` restent non chargées.
- Pour un lot vide, la validation, la construction des commandes et la facturation restent non chargées.

Les modules et classes gardent leurs initialisations habituelles : c'est le **corps des fonctions et méthodes** qui est chargé à la demande.

## Vérifications automatisées

```bash
python3.15 -B -m unittest tests.test_exemple_commandes -v
python3.15 -B -m unittest discover -v
```

Les 10 tests propres à cet exemple utilisent des copies temporaires et vérifient notamment l'équivalence exacte des rapports pour les **12 combinaisons** (3 scénarios × 2 livraisons × 2 remises), les chemins non chargés, les totaux connus, les erreurs, la syntaxe des fragments et la conservation des sources.
