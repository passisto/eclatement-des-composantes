> Ce guide décrit les anciennes commandes `extraire` / `executer`. Pour exporter un logiciel avec ses ressources et conserver les cas particuliers, utiliser `transformer`, décrit dans le [README actuel](../README.md).

# Éclatement des composantes

L'outil sépare un projet Python en fichiers de composantes, puis peut l'exécuter depuis ces fragments en reconstruisant les fonctions **au moment de leur appel**. Il ne reconstitue pas tous les corps des fonctions à l'avance et ne recopie aucun fichier source complet pour les exécuter.

L'extraction ne lance et ne modifie jamais le projet analysé. La commande d'exécution, elle, lance réellement son code : utiliser uniquement du code de confiance, avec les mêmes précautions que pour le programme original. Le moteur n'est pas un bac à sable.

Un premier parcours protégé est disponible : JSON et fragments chiffrés, paquet signé, chargement du code en mémoire et contrôleur d'opérations déclarées. Une commande est fournie dans un fichier d'**intention JSON** : il précise l'opération voulue et ses paramètres. Le contrôleur vérifie cette demande, puis le moteur charge les fragments nécessaires à son exécution. Voir [SECURITE.md](../SECURITE.md) pour les commandes, le modèle de confiance et les limites.

Le [mode d'orchestration avec jetons](../ORCHESTRATION.md) ajoute la commande `executer-orchestre`. Un gestionnaire local attribue aux composantes des clés d'autorisation valables une heure, renouvelées toutes les quinze minutes. Un contrôleur vérifie les entrées et les sorties ; Python conserve les conditions, les appels et les retours. Les renouvellements se font en arrière-plan et les appels déjà autorisés peuvent terminer avec leur version. L'exemple A/B/C, les tests de pannes et la simulation de huit heures documentent ce fonctionnement. Le parcours habituel reste disponible.

## Prérequis

Python **3.15.2**, version utilisée pour les vérifications. Exécuter les commandes depuis le dossier `eclatement-des-composantes`. L'extraction et l'exécution de développement reposent sur la bibliothèque standard. Le parcours protégé et la suite de tests complète utilisent `cryptography`, dont les versions installées sont fixées dans `requirements.txt`.

```bash
python3.15 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

Si `.venv` est déjà préparé, ne pas le recréer. Les commandes ci-dessous utilisant `python3.15` pour le mode de développement peuvent également être exécutées avec `.venv/bin/python`.

## Les deux étapes

### 1. Éclater et enregistrer les dépendances

```bash
python3.15 -B -m eclatement extraire /chemin/du/projet /chemin/du/resultat
```

Le dossier de sortie doit être inexistant, extérieur à la source, avec un parent déjà présent. Aucun fichier existant n'est écrasé. Entourer de guillemets les chemins qui contiennent des espaces. L'ancienne commande à deux chemins (`python3.15 -B -m eclatement source sortie`) reste acceptée.

Résultat :

- `composantes/<chemin_source.py>/0001_Type.py` : chaque instruction ou définition isolée.
- `manifest.json` : inventaire des composantes et de leur origine.
- `dependances.json` : description exploitable par le moteur, format 2. Elle contient les modules, les imports possibles, les identifiants uniques, les enfants dans leur ordre d'origine, les signatures et les contextes lexicaux des fonctions. Les appels possibles et noms lus sont des informations statiques ; ils ne prédisent pas le chemin d'exécution.

Les anciens résultats d'extraction doivent être recréés dans un nouveau dossier pour bénéficier de l'exécution. Utiliser la même version majeure et mineure de Python pour extraire et exécuter : une archive extraite en 3.15 doit être exécutée en 3.15.

### 2. Exécuter à la demande

```bash
python3.15 -B -m eclatement executer /chemin/du/resultat principal --fonction A --arguments '{"X": true}' --trace trace-true.json
```

`principal` désigne `principal.py` à la racine du projet analysé ; `paquet.principal` désigne `paquet/principal.py`. `--arguments` reçoit un objet JSON d'arguments nommés. Le résultat de la fonction est affiché avec sa représentation Python.

Pour lancer un module comme un script avec sa condition `if __name__ == '__main__'` :

```bash
python3.15 -B -m eclatement executer /chemin/du/resultat principal --trace trace-script.json --argv argument1 argument2
```

`--argv` se place en dernier. Les chemins de données relatifs restent relatifs au répertoire courant, comme pour une commande Python habituelle. Le moteur ne copie pas les fichiers de données du projet.

## Démonstration A / B / C sur deux fichiers

Un exemple prêt à extraire est fourni dans `exemples/projet_demo/` :

```python
# principal.py
from traitements import B, C

def A(X):
    if X:
        return B()
    return C()
```

`traitements.py` définit B et C, qui renvoient respectivement `Branche B` et `Branche C`.

```bash
python3.15 -B -m eclatement extraire exemples/projet_demo resultats-demo
python3.15 -B -m eclatement executer resultats-demo principal --fonction A --arguments '{"X": true}' --trace trace-true.json
python3.15 -B -m eclatement executer resultats-demo principal --fonction A --arguments '{"X": false}' --trace trace-false.json
```

Avec `true`, le résultat est `'Branche B'` et `fonctions_chargees` contient A puis B, pas C. Avec `false`, le résultat est `'Branche C'` et cette liste contient A puis C, pas B. Choisir de nouveaux noms si les dossiers ou traces existent déjà.

La trace JSON distingue :

- `modules_initialises` : modules dont les instructions de démarrage ont été exécutées ;
- `fonctions_chargees` : corps effectivement reconstruits et compilés ;
- `fragments_lus` : fichiers d'instructions lus pour ces opérations, identifiés par leur ID dans `dependances.json`.

Un test vérifie même que A(True) fonctionne après retrait des fragments du corps de C et suppression du projet source temporaire. Les fonctions ne sont compilées qu'une fois par instance du moteur ; leurs appels suivants réutilisent le code compilé, avec le contexte approprié.

## Ce qui est différé, ce qui conserve son ordre Python

Les signatures et des relais légers des fonctions sont définis au chargement du module. Le corps est reconstruit uniquement à l'appel ; les fonctions imbriquées reçoivent elles aussi des relais. Les méthodes d'une classe sont chargées à leur premier appel.

Les instructions de niveau module, les valeurs par défaut, les décorateurs et la création des classes peuvent produire des effets immédiatement. Ils gardent cet ordre pour préserver le fonctionnement du programme. Ainsi, `from traitements import B, C` initialise normalement le module `traitements`, mais ne reconstruit pas les corps B et C. Un import placé dans une branche non parcourue n'est pas exécuté.

Le moteur reconstitue **le corps entier de la fonction appelée**, y compris ses blocs complets, pas seulement ses lignes finalement parcourues. Une classe conserve sa création normale et ses attributs ; c'est le corps de ses méthodes qui est différé. Il ne s'agit pas d'un interpréteur instruction par instruction.

## Règles d'éclatement conservées

- Chaque instruction directe produit un fichier. `import os, sys` est une seule instruction d'import.
- Chaque classe, fonction, fonction asynchrone et méthode est isolée avec un corps `pass`. Les instructions directes de son corps sont extraites séparément.
- Boucles, `if`, `with`, `try/except` et autres blocs comme `match` restent complets. Leurs définitions internes ne sont pas extraites à nouveau : le chargement différé ne descend pas à l'intérieur de ces blocs conservés.
- Une enveloppe technique est ajoutée autour des fragments `return`, `await`, etc. qui nécessitent un contexte syntaxique. Le moteur retire cette enveloppe lors de leur insertion dans la fonction.
- Les commentaires et la mise en forme originale ne sont pas conservés. Les décorateurs sont conservés avec leurs définitions ; les docstrings sont préservées à l'exécution.
- Les dossiers cachés, `.venv`, `venv`, `__pycache__`, `node_modules` et les liens symboliques sont exclus. Seuls les fichiers `.py` sont analysés. Les paquets locaux avec `__init__.py` et les paquets implicites sont pris en charge.

## Tests

```bash
.venv/bin/python -B -m unittest discover -v
```

Les tests n'utilisent que des dossiers temporaires. Ils couvrent notamment les deux branches A/B/C, les projets multi-fichiers, l'indépendance du projet source, les fermetures de fonctions imbriquées, les méthodes et `super()`, les décorateurs, les signatures et valeurs par défaut, les appels récursifs, les imports relatifs et circulaires, les coroutines, les générateurs synchrones et l'interface en ligne de commande.

## Architecture

```text
eclatement-des-composantes/
├── eclatement/
│   ├── __init__.py
│   ├── __main__.py       Commandes extraire et executer
│   ├── extraction.py     Analyse et séparation des composantes
│   ├── dependances.py    Description des modules, imports et liens
│   ├── execution.py      Chargeur de modules et de fonctions à la demande
│   ├── contrats.py       Validation des intentions et politiques
│   ├── protection.py     Paquets chiffrés et signés
│   ├── controleur.py     Opérations autorisées et projection de sortie
│   ├── orchestration.py  Chaîne de jetons et vérification des appels
│   ├── gestion_cles.py   Clés par composante et renouvellement local
│   ├── execution_orchestree.py Enveloppes des composantes synchrones
│   └── interface_securisee.py Commandes du parcours protégé
├── exemples/projet_demo/ Exemple A/B/C sur deux fichiers
├── exemples/projet_commandes/ Exemple métier multi-fichiers
├── exemples/securite/    Politique fictive et intentions JSON
├── exemples/orchestration/ Exemple A/B/C protégé et rapport de mesure
├── outils/               Évaluation locale et simulation de continuité
├── tests/                Tests automatisés
├── AGENTS.md             Règles de collaboration
├── .gitignore
├── requirements.txt      Versions exactes des dépendances
├── SECURITE.md           Guide du prototype protégé
├── ORCHESTRATION.md      Protocole des jetons, démonstration et limites
└── README.md
```

L'extraction utilise `ast` pour analyser la structure sans la lancer. À l'exécution, `importlib` relie les modules locaux archivés ; Python gère les conditions, les appels et les imports externes. Un fichier de dépendances n'ordonne pas artificiellement B et C : la branche réellement parcourue choisit la fonction à charger.

## Limites de cette première version exécutable

- Compatibilité non garantie avec tout programme Python arbitraire. Les cas détectés comme non pris en charge sont refusés explicitement : `nonlocal`, paramètres de types génériques, noms privés de classe transformés (`__attribut`), appels directs à `exec`/`eval`, générateurs asynchrones et utilisation du nom réservé `_eclatement_runtime`. Certains refus interviennent à l'extraction, d'autres au chargement du module.
- Les fonctions, variables et ressources créées par du code dynamique ou des extensions, l'introspection du code (`__code__`, pile d'appels, récupération des sources), la sérialisation des fonctions et les détails internes des annotations ne bénéficient pas d'une garantie d'équivalence. Les cadres d'appels et numéros de ligne changent.
- Les fichiers de données ne sont pas archivés. `__file__` désigne l'emplacement virtuel du module dans les fragments, pas le fichier d'origine. Les programmes qui utilisent ce chemin pour lire des ressources nécessitent une adaptation future.
- Le point d'entrée appelé peut être une coroutine, exécutée jusqu'à son résultat. Il doit consommer ses générateurs avant de retourner. L'API de lancement est prévue pour un processus dédié, pas pour des exécutions simultanées ni un environnement où une boucle asyncio tourne déjà.
- Les bibliothèques externes doivent déjà être installées dans le Python utilisé ; aucune installation automatique. Les modules locaux ne peuvent pas utiliser les noms des modules intégrés de Python ni `eclatement`.
- L'archive contient le code du projet et peut donc contenir ses secrets. Ne pas publier automatiquement les résultats. Ne pas modifier manuellement les métadonnées ou signatures sans refaire l'extraction.

Les principes techniques suivent la documentation officielle de [ast](https://docs.python.org/3/library/ast.html), [importlib](https://docs.python.org/3/library/importlib.html) et [types](https://docs.python.org/3/library/types.html).

Ce projet est indépendant de l'application Flask. Aucun dépôt Git n'est initialisé automatiquement. Branche proposée : `feature/chargement-a-la-demande` ; aucun commit ni push sans autorisation.
