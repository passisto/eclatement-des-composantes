# Guide détaillé : export mixte d'un logiciel Python

## 1. Objectif et vocabulaire

Un **module** est un fichier Python. Un **paquet** est un ensemble de modules importables, généralement avec un fichier `__init__.py`. Une **composante** est ici une définition de fonction, une classe ou une instruction isolée par l'analyse. Un **fragment** est le contenu enregistré pour une composante.

La commande `transformer` reçoit un dossier de logiciel source et crée un nouveau dossier. Elle conserve les chemins des modules et des ressources. Les modules compatibles sont remplacés par de petits fichiers relais ; leurs fragments sont stockés sous forme chiffrée. Les autres modules restent entiers.

Ce fonctionnement n'utilise ni LLM, ni serveur, ni génération probabiliste de règles. Les conditions du logiciel original restent des conditions Python. Le moteur ne choisit pas une branche à la place du programme.

## 2. Les fichiers de l'outil et leurs dépendances

| Fichier | Rôle | Utilise principalement |
|---|---|---|
| `eclatement/__main__.py` | Lire les arguments de la commande et afficher le bilan | `transformation.py` ; anciennes interfaces |
| `eclatement/transformation.py` | Inventorier, copier, préparer les relais et publier un nouvel export | `analyse_mixte.py`, `programme_protege.py`, `protection.py`, `publication.py` |
| `eclatement/analyse_mixte.py` | Décider quels modules éclater ou conserver, avec les raisons | `extraction.py`, `dependances.py`, module standard `ast` |
| `eclatement/extraction.py` | Séparer les définitions et les instructions sans les exécuter | `ast`, `dependances.py` |
| `eclatement/dependances.py` | Décrire modules, imports, relations parent/enfants, signatures et variables capturées | `ast` |
| `eclatement/programme_protege.py` | Chiffrer et lire les fragments et la description ; vérifier l'export | `cryptography`, validations de `contrats.py` et `protection.py` |
| `eclatement/publication.py` | Rendre visible un dossier terminé sans remplacer une destination existante | appels système via `ctypes`, fourni avec Python |
| `eclatement/runtime_export.py` | Initialiser un module dans son espace Python réel et lancer un script ou module exporté | `programme_protege.py`, `execution_orchestree.py` |
| `eclatement/execution.py` | Construire un relais puis charger le corps d'une fonction à son premier appel | fragments et description des dépendances |
| `eclatement/execution_orchestree.py` | Entourer les composantes synchrones de contrôles d'entrée et sortie | `execution.py`, `orchestration.py` |
| `eclatement/orchestration.py` | Vérifier la succession des autorisations et les appels imbriqués | `gestion_cles.py` |
| `eclatement/gestion_cles.py` | Générer et renouveler les clés temporaires par composante | aléatoire cryptographique, horloges et thread de maintenance |
| `eclatement/protection.py` | Fonctions communes de validation, clés et ancien format protégé | `cryptography`, `contrats.py` |
| `eclatement/contrats.py` | Erreurs techniques, JSON strict et contrats du prototype d'opérations | bibliothèque standard |
| `eclatement/controleur.py`, `interface_securisee.py` | Ancien parcours avec opérations explicitement autorisées et intentions JSON | `protection.py`, `execution_orchestree.py` |
| `tests/test_transformation.py` | Vérifier le nouveau parcours complet et les refus de sécurité | `unittest`, programmes fictifs temporaires |
| `exemples/logiciel_mixte/` | Démonstration multi-fichiers avec ressource JSON et générateur | bibliothèque standard uniquement |

`ast` lit la structure de Python : par exemple, il distingue une fonction d'une boucle. `cryptography` fournit les primitives de chiffrement et signature déjà présentes dans le projet. Aucune nouvelle bibliothèque n'est nécessaire pour ce lot.

```mermaid
flowchart LR
    CLI[Commande transformer] --> T[transformation.py]
    T --> A[analyse_mixte.py]
    A --> E[extraction.py]
    A --> D[dependances.py]
    T --> P[programme_protege.py]
    T --> U[publication.py]
    P --> C[cryptography]
    O[Dossier généré] --> R[runtime_export.py]
    T --> O
    R --> P
    R --> EO[execution_orchestree.py]
    EO --> M[execution.py]
    EO --> S[orchestration.py]
    S --> K[gestion_cles.py]
```

## 3. Commande de transformation

Depuis la racine de l'outil :

```bash
.venv/bin/python -B -m eclatement transformer \
  /chemin/source /chemin/nouvel-export \
  --cles /chemin/prive/nouvelles-cles
```

- `source` : dossier existant. Il est lu et compilé pour analyse, **jamais exécuté pendant cette commande**.
- `nouvel-export` : dossier inexistant et extérieur à la source. Son parent doit exister.
- `--cles` : nouveau dossier extérieur aux sources, à la sortie, à l'outil et à tout dépôt Git. Son parent doit exister. Sans cette option, le nom est celui de la sortie suivi de `.cles`, dans le même parent.
- `--conserver 'motif/*.py'` : demander une conservation explicite ; répétable. Les motifs portent sur les chemins relatifs à la source, avec `/`. Ils sont comparés avec `fnmatch` : `*` peut aussi correspondre à `/`. Un motif sans correspondance est refusé. Les guillemets empêchent le terminal de développer le motif avant l'outil.
- `-B` : éviter la création de caches `.pyc` par ces lancements Python.

L'outil refuse d'écraser un dossier existant. Il prépare la sortie à côté de sa destination, vérifie que la source n'a pas changé, puis publie les dossiers terminés. Un échec de publication tente de retirer uniquement les clés qu'il vient lui-même de créer et dont le contenu n'a pas changé. Une interruption brutale du système peut laisser des dossiers temporaires ou de clés à examiner ; il n'existe pas de transaction unique couvrant les deux dossiers.

Cette protection contre le remplacement de destination utilise les opérations système disponibles sur macOS, Linux et Windows. Seul macOS est vérifié dans cet environnement ; les autres plateformes demandent leurs propres tests.

## 4. Règles du mode mixte

### Modules éclatés

Le cas principal est du Python synchrone : fonctions, fonctions imbriquées, classes, méthodes, héritage, appels, imports et instructions ordinaires.

Chaque instruction directe est une composante. Une fonction ou classe est représentée par une définition avec `pass`, reliée à ses composantes enfants. Les blocs `for`, `while`, `if`, `with`, `try/except` et `match` restent complets, comme convenu. Le découpage ne descend pas à l'intérieur de ces blocs complets. Un `import a, b` reste une instruction unique.

Les commentaires et la mise en forme des modules éclatés ne sont pas reproduits. Les modules conservés, eux, gardent leurs octets d'origine.

### Modules conservés automatiquement

| Cas détecté | Décision actuelle |
|---|---|
| Générateur (`yield`, `yield from`, expression génératrice) | Conserver son module entier |
| Asynchrone, threads, processus ou framework connu à callbacks | Conserver le module et son groupe d'imports locaux lié |
| `nonlocal`, attributs privés de classe transformés, paramètres de types ou autre limite déjà détectée par le moteur | Conserver le module concerné |
| Imports de `inspect`, `importlib`, `runpy`, `ctypes`, appels directs à `exec`, `eval`, etc., introspection détectée | Conserver tous les modules Python du projet |
| Conservation demandée avec `--conserver` | Conserver aussi le groupe de modules liés |
| Fichier non analysable ou ambiguïté de noms de modules | Conserver et signaler le problème ; ce n'est pas une réparation du logiciel |

Le **groupe lié** est calculé sans sens de circulation : un module importé et celui qui l'importe sont reliés, ainsi que leurs parents de paquet. Cette prudence peut conserver une grande partie du projet, voire tout le projet. Le bilan annonce alors zéro module éclaté ; il ne prétend pas avoir protégé le code natif.

L'analyse est statique : elle lit le code sans connaître toutes les valeurs futures. Elle ne détecte pas forcément un appel indirect à `eval`, un import construit à l'exécution, une extension native ou un thread lancé par une bibliothèque inconnue. Pour ces cas, demander explicitement la conservation de leur groupe et comparer avec l'original. L'équivalence universelle n'est pas démontrée.

### Autres fichiers

Les fichiers non Python sont copiés octet pour octet, avec leurs permissions usuelles et dates via `copy2`. Les `.py` conservés bénéficient du même traitement. Le stockage applicatif, les images, le HTML, le CSS et les fichiers de configuration restent donc présents.

Exceptions techniques : `.git`, `.venv`, `venv`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.pyc` et `.pyo` ne sont pas copiés. L'environnement virtuel se recrée ; on ne le transporte pas. `node_modules` est copié comme dépendance vendoriée, sans éclater les Python qu'il pourrait contenir.

Les liens symboliques vers des fichiers de données sont recopiés comme liens, sans copier leur cible. Un lien absolu peut donc rester dépendant d'une ressource extérieure. Les liens de dossiers, les liens Python et les fichiers spéciaux (tube, socket…) sont refusés. Les ACL, attributs de sécurité étendus et environnements de déploiement ne bénéficient pas d'une garantie de reproduction universelle.

Noms réservés à la racine de sortie : `_eclatement_support`, `.eclatement`, `lancer_eclate.py`, `rapport_transformation.json`, `requirements_eclatement.txt`. Si la source les utilise déjà, la commande s'arrête.

## 5. Dossiers produits

```text
nouvel-export/
├── principal.py                 Petit relais si le module est éclaté
├── metier.py                    Petit relais si le module est éclaté
├── flux.py                      Module conservé entier, lisible
├── articles.json                Ressource inchangée
├── ...                          Autres fichiers et sous-dossiers source
├── lancer_eclate.py              Lanceur avec contrôle initial
├── rapport_transformation.json   Modes, raisons, nombres, exclusions et limites
├── requirements_eclatement.txt   Dépendances supplémentaires du moteur
├── _eclatement_support/          Copie autonome des modules du moteur
└── .eclatement/
    ├── index.json               Identifiants opaques, tailles et empreintes
    ├── signature.bin            Signature Ed25519 de l'index
    └── objets/*.bin             Description et fragments AES-256-GCM

nouvel-export.cles/               Hors de l'export et hors de Git
├── chiffrement.key              Secret AES ; nécessaire à l'exécution
├── verification.pub             Clé publique ; nécessaire à l'exécution
└── signature.key                Clé privée d'éditeur ; inutile pour exécuter
```

La description chiffrée contient les dépendances, l'ordre des composantes, la correspondance entre fragments et objets, ainsi que les empreintes du code exporté. Il n'y a pas de `dependances.json` en clair dans ce nouveau format. Le rapport lisible montre les chemins de modules et les raisons de conservation, mais pas le graphe détaillé ni le contenu des fragments.

Chaque fragment a son propre objet chiffré. Les clés temporaires d'autorisation décrites plus loin ne sont pas les clés AES et Ed25519 de ces fichiers.

## 6. Préparer l'exécution

Sur le poste de destination, installer les dépendances originales du logiciel et celles de `requirements_eclatement.txt`, dans le même environnement Python compatible. Le fichier `requirements.txt` original est conservé s'il existe ; il n'est pas réécrit.

Le moteur embarqué retrouve par défaut les clés dans le dossier frère `<nom-export>.cles`. Si vous déplacez ou renommez l'export, utilisez un chemin explicite :

```bash
export ECLATEMENT_CLES="/chemin/prive/cles-runtime"
```

Cette variable contient un **chemin**, jamais le contenu d'une clé. Le répertoire doit contenir `chiffrement.key` et `verification.pub`. Il doit rester extérieur à l'export. La clé publique doit provenir de l'éditeur par un canal de confiance ; accepter une clé publique fournie par un inconnu ne prouve pas l'origine du logiciel.

Pour une distribution, garder `signature.key` chez l'éditeur et fournir séparément les deux fichiers utiles à l'exécution. Ne pas distribuer le répertoire complet de développement contenant la clé de signature. Les clés sont ici des fichiers bruts avec droits privés, pas un coffre matériel ni un mécanisme de licence.

L'export n'embarque ni le Python de l'éditeur, ni ses bibliothèques externes, ni le projet de l'outil. Il embarque uniquement les modules de moteur nécessaires. La même version majeure/mineure Python est imposée à la lecture du format.

## 7. Lancer le logiciel exporté

Depuis le dossier de l'outil, pour un script :

```bash
.venv/bin/python -B /chemin/export/lancer_eclate.py \
  --script principal.py -- argument1 argument2
```

Pour un paquet avec `__main__.py`, ou un module :

```bash
.venv/bin/python -B /chemin/export/lancer_eclate.py \
  --module mon_paquet -- argument1
```

Le `--` sépare les options du lanceur des arguments du logiciel. `--module` vise un module ou paquet présent à partir de la racine exportée. Un agencement `src/`, un module installé en mode éditable ou un lanceur créé par `pip` demandent un environnement et une validation spécifiques ; l'outil ne refait pas le packaging d'une distribution.

Le répertoire courant ne change pas. Comme pour le logiciel original, les chemins de fichiers relatifs sont interprétés depuis ce répertoire. Les ressources calculées avec `__file__` pointent vers l'emplacement physique du module dans l'export.

Les commandes habituelles restent possibles : `python principal.py`, `python sous_dossier/script.py`, `python -m mon_paquet`. Un module éclaté charge alors automatiquement le moteur. **Un point d'entrée conservé entier peut démarrer sans contrôle initial tant qu'il n'importe pas de module éclaté.** Utiliser le lanceur généré pour demander la vérification avant tout début du logiciel, y compris lorsque tous ses modules sont conservés.

## 8. Ce qui se passe pendant l'exécution

1. Le lecteur utilise la clé publique externe pour vérifier la signature de l'index.
2. Il lit et vérifie les empreintes de tous les objets chiffrés, même inutilisés. Il déchiffre la description et contrôle les empreintes des modules conservés, relais, moteur et rapport.
3. Les imports utilisent le mécanisme habituel de Python. Un relais initialise son module dans son propre espace de variables, avec son nom et ses chemins normaux.
4. Le moteur construit des relais de fonctions. Les instructions de niveau module, décorateurs, valeurs par défaut et créations de classes gardent leur effet immédiat.
5. Lorsqu'une fonction est appelée, son corps entier est chargé et compilé, puis mis en cache. Ses branches restent exécutées par Python. Une fonction jamais appelée n'a pas besoin de son corps compilé.
6. Les entrées et sorties des composantes synchrones éclatées sont contrôlées par des autorisations locales. Un rejet arrête l'exécution avec un code technique.

Exemple : `A(True)` appelle `B()` et `A(False)` appelle `C()`. Les signatures A/B/C peuvent exister après l'import, mais un appel `A(True)` charge les corps A et B, sans constituer C. En revanche, le corps **entier de A**, avec ses deux branches, est chargé. Ce n'est pas un interpréteur qui déchiffre uniquement chaque ligne parcourue.

Les contrôles initiaux lisent tout le chiffré. « À la demande » concerne le déchiffrement des fragments et la compilation des corps, pas l'absence de toute lecture de disque.

## 9. Autorisations temporaires et continuité

Le gestionnaire local attribue des clés distinctes par composante et version, valables **une heure**, renouvelées toutes les **quinze minutes**. Il utilise l'aléatoire cryptographique du système. Un thread de maintenance et des contrôles à l'entrée déclenchent les renouvellements.

Le nouveau lot de clés devient disponible uniquement lorsqu'il est complet. Si son renouvellement échoue temporairement, le lot précédent reste utilisable tant qu'il est valide. Des reprises sont prévues à 5, 30, 60 puis 300 secondes. Un appel déjà autorisé peut terminer avec sa version, sauf révocation ; une clé expirée ne permet pas d'ouvrir un nouvel appel. La chaîne de jetons à usage unique est un contrôle distinct.

Cette continuité concerne le fonctionnement du gestionnaire. Elle ne détecte pas toute intrusion et ne garantit pas l'exécution face à une panne du système ou un administrateur hostile. Les paramètres et les simulations sont détaillés dans `ORCHESTRATION.md`.

## 10. Sécurité réelle et limites

- AES-256-GCM chiffre les fragments et la description. Ed25519 authentifie l'index. Des empreintes détectent des modifications de fichiers si le moteur et les clés de confiance restent intacts.
- Le code et le graphe déchiffrés existent en mémoire. Le moteur conserve du code compilé. Il n'est pas démontré que toute copie mémoire soit effacée après utilisation.
- Un administrateur local peut observer la mémoire ou remplacer le moteur, le lanceur et les clés. L'auto-vérification ne constitue pas une racine de confiance matérielle. Les contrôles ne sont pas continus sur les modules natifs déjà chargés.
- Les modules conservés et les ressources sont en clair. Les fichiers de données restent modifiables : l'intégrité de ces données n'est pas imposée par le lecteur, afin de laisser le logiciel enregistrer son travail.
- Le logiciel peut afficher ses données et messages d'erreur habituels. Le nouveau lanceur général n'applique pas la projection de sortie de l'ancien contrôleur d'opérations : ce serait changer le comportement original.
- Aucune licence commerciale, limitation de postes, échéance de deux ans, liaison matérielle, enclave, révocation distante ou protection contre le retour à une ancienne version n'est implémentée ici.
- L'introspection du code, les traces et numéros de lignes, les annotations internes, la sérialisation de fonctions, les débogueurs, les extensions natives et les callbacks non détectés nécessitent des essais propres au logiciel. Les cadres d'appels changent.
- L'export exécute du code avec les droits de l'utilisateur ; ce n'est pas un bac à sable pour du code malveillant. L'analyse ne le lance pas, mais elle n'est pas un analyseur de logiciels malveillants.

Un fichier `.env`, une clé ou une base présents dans les **sources du logiciel cible** restent copiés en tant que ressources. Ils ne doivent pas devenir publics. Le dépôt partageable contient l'outil et ses données fictives, pas ces exports.

## 11. Tests et démarche de validation

```bash
.venv/bin/python -B -m unittest discover -v
.venv/bin/python -m pip check
```

Les tests antérieurs restent exécutés. Le nouveau parcours vérifie notamment : comparaison original/export, arguments, ressources, effets sur fichiers, imports relatifs et sous-dossiers, classes et fermetures, générateurs conservés, groupes asynchrones et threads, conservation manuelle, export sans source, chargement A/B sans C, refus de fichiers altérés, clés absentes ou incorrectes, absence d'écrasement et annulation en cas d'échec.

Les essais utilisent des programmes fictifs et des dossiers temporaires. Aucun logiciel client n'est lancé implicitement. Pour un véritable logiciel, exécuter ses tests métier sur une copie et comparer sorties, codes de retour et fichiers produits. N'utiliser aucune base réelle pour les essais destructifs.

## 12. Partager le projet avec des développeurs

Le dossier du projet est un dépôt local à préparer pour GitHub : pas de publication automatique et pas de clé ni export privé à y ajouter. La branche de travail est dédiée. Voir `CONTRIBUTING.md` pour les vérifications.

Les anciens parcours `extraire`, `executer`, `proteger` et `executer-orchestre` restent disponibles. Le [guide historique](MOTEUR_HISTORIQUE.md) décrit leurs limites propres, notamment l'absence de copie de ressources dans l'ancienne commande `extraire`. Ces limites ne doivent pas être confondues avec le nouveau parcours `transformer`.
