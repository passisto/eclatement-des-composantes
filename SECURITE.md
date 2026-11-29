> Ce guide décrit le prototype historique à politique d’opérations. Le nouveau parcours strict avec Trousseau macOS est documenté dans [SECURITE_DISTRIBUTION.md](docs/SECURITE_DISTRIBUTION.md).

# Prototype de protection des dépendances et fragments

## État de ce lot

Le projet dispose de deux parcours :

- **Développement** : `extraire` et `executer` utilisent les fragments et dépendances en clair. Ces commandes sont conservées pour concevoir et tester le programme.
- **Prototype protégé** : `proteger`, `catalogue-protege` et `executer-protege` utilisent un paquet chiffré et signé, avec une politique d'opérations approuvées.

Les opérations sont demandées par un fichier d'intention JSON : il indique le nom public de l'opération et ses arguments. L'exécution se fait directement en ligne de commande, sans serveur local. Aucun mécanisme de licence, liaison matérielle, enclave ou anti-retour à une ancienne version n'est encore intégré.

Le mode optionnel `executer-orchestre` ajoute des autorisations à l'entrée et à la sortie des composantes synchrones. Voir [ORCHESTRATION.md](ORCHESTRATION.md). Son gestionnaire crée des clés distinctes par composante et version, valables une heure et renouvelées toutes les quinze minutes. Aucun serveur n'est utilisé. Les renouvellements sont atomiques, les anciennes clés n'ouvrent plus d'appels après expiration et les appels déjà autorisés peuvent terminer avec leur version, sauf révocation. La chaîne de jetons à usage unique reste distincte de ces clés. La rotation ne concerne pas la clé AES du paquet ni la clé de signature de l'éditeur.

## Chaîne proposée

```text
Intention JSON fournie par l'utilisateur ou un programme appelant
    → vérification du paquet et de la politique signée
    → validation de l'opération et de ses arguments
    → moteur Python + chargement partiel depuis les objets chiffrés
    → projection des seuls champs de résultat autorisés
```

Le demandeur choisit une opération du catalogue public et ses paramètres. Son intention est traitée comme une entrée non fiable et vérifiée avant exécution. Le contrôleur ne permet pas au demandeur de fournir un module, une fonction, un chemin de fragment ou du code à exécuter. Il n'accepte pas de plan arbitraire de fragments. L'assemblage exact et les branches du programme restent déterminés par le moteur.

La politique de démonstration expose `traiter_commandes` et ses trois paramètres publics. Son point d'entrée réel `principal.executer` reste dans la partie chiffrée.

## Modèle de confiance

On suppose que l'éditeur est de confiance, que sa clé privée de signature est protégée et que l'exécutant possède la bonne clé publique de l'éditeur par un canal distinct. Une clé publique prise dans le paquet fourni par un inconnu ne prouverait pas son origine ; les commandes protégées refusent ce placement.

Le code signé est du code de confiance : le moteur peut exécuter du Python avec les droits du processus. Une signature ne prouve pas qu'un programme est sans danger. Le contrôleur constitue une frontière d'API pour une intention non fiable, pas un bac à sable du système d'exploitation.

Dans ce prototype, une opération est autorisée si elle figure dans la politique signée. Il n'existe pas encore de distinction entre utilisateurs, de licence ou de révocation. Le détenteur des clés de déchiffrement peut ouvrir les paquets concernés ; le logiciel ne prétend pas empêcher un administrateur local de le modifier ou de l'observer.

## Format du paquet

```text
commandes.paquet/
├── index.json
├── signature.bin
└── objets/
    ├── <identifiant-aleatoire>.bin
    └── ...
```

- Chaque objet reçoit un identifiant aléatoire, sans nom métier.
- Un document chiffré contient `dependances.json`, la politique et la correspondance entre fichiers de fragments et identifiants d'objets. Aucun `manifest.json` en clair n'est distribué.
- Chaque fragment est chiffré séparément avec **AES-256-GCM**. Le nonce de 12 octets est aléatoire, distinct au sein du paquet. Les 16 octets d'authentification sont fournis par la bibliothèque.
- Les données associées authentifiées lient l'objet au format, au paquet, à sa version, à son identifiant et à son rôle. Une substitution entre objets ou versions ne doit pas être acceptée.
- L'index contient uniquement le format, un identifiant de paquet, la version, l'identifiant du document chiffré, les identifiants d'objets, leurs tailles et leurs empreintes SHA-256.
- **Ed25519** signe les octets de l'index. L'empreinte signée de chaque objet permet de contrôler son intégrité avant utilisation.

Le lecteur vérifie la signature avant de parser l'index, puis contrôle tous les objets chiffrés, même ceux dont le code ne sera pas utilisé. Il déchiffre ensuite le document de description. Les corps des fonctions restent chiffrés jusqu'à leur lecture effective. Chaque lecture recontrôle l'objet pour détecter une modification après ouverture.

La vérification initiale lit donc les chiffrés du paquet entier ; le **déchiffrement et la reconstruction du code** restent partiels. Les tailles et le nombre d'objets sont visibles : aucun remplissage destiné à masquer ces informations n'est mis en œuvre.

Les signatures et les contrôles de fichiers ne couvrent pas un attaquant qui peut modifier le processus en mémoire, les clés de confiance ou le moteur lui-même.

## Clés : séparation et limites

Trois fichiers sont utilisés pour le prototype :

| Fichier | Rôle | Destination |
|---|---|---|
| `signature.key` | Clé privée Ed25519 de l'éditeur | Reste chez l'éditeur ; jamais dans le paquet client |
| `verification.pub` | Clé publique Ed25519 | Fournie à l'exécutant par un canal de confiance |
| `chiffrement.key` | Clé secrète AES de 256 bits | Fournie séparément à l'exécutant autorisé |

Le générateur crée un nouveau dossier hors du projet, avec des droits 0700, et des fichiers 0600 sur le Mac utilisé pour ce prototype. Les clés privées sont refusées dans le projet par les commandes fournies. Aucun contenu de clé n'est affiché et les lignes de commande contiennent uniquement leurs chemins.

**Ces fichiers de développement contiennent les clés brutes.** Les permissions limitent les lectures ordinaires mais ne constituent pas un coffre-fort. Le stockage sécurisé, la livraison de clés et les ACL Windows nécessitent un lot dédié. Générer une nouvelle clé AES pour chaque nouvelle publication ; ne pas considérer le nonce aléatoire comme un substitut à une gestion des clés.

Le générateur d'exemple crée aussi une nouvelle identité de signature. En production, la clé de signature de l'éditeur doit avoir son propre cycle de vie, avec sauvegarde, rotation et distribution des clés publiques de confiance.

Les clés ne doivent être ni commitées, ni copiées avec le paquet, ni envoyées dans une conversation. `.gitignore` exclut notamment `*.key`, `*.pem`, `*.p12`, `*.pfx` et `*.paquet/` ; cela ne détecte pas un secret écrit dans un autre fichier.

## Préparation et démonstration sur macOS

Depuis la racine du nouveau projet, utiliser exclusivement son environnement dédié :

```bash
.venv/bin/python -m pip check
.venv/bin/python -B -m unittest discover -v
```

Si cet environnement doit être recréé :

```bash
python3.15 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Choisir des noms encore inexistants pour les sorties. La génération des clés doit se faire hors du dépôt. La variable ci-dessous est un chemin, pas un secret :

```bash
ECLATEMENT_CLES="$HOME/.local/share/eclatement/cles-demo-v1"
.venv/bin/python -B -m eclatement generer-cles "$ECLATEMENT_CLES"
```

Créer l'archive de conception depuis les données fictives :

```bash
mkdir -p resultats-demo
.venv/bin/python -B -m eclatement extraire exemples/projet_commandes resultats-demo/conception-protegee
```

Chiffrer et signer :

```bash
.venv/bin/python -B -m eclatement proteger resultats-demo/conception-protegee resultats-demo/commandes-v1.paquet \
  --politique exemples/securite/politique_commandes.json \
  --cle-chiffrement "$ECLATEMENT_CLES/chiffrement.key" \
  --cle-signature "$ECLATEMENT_CLES/signature.key" \
  --version 1.0.0
```

Afficher le catalogue public, sans point d'entrée interne :

```bash
.venv/bin/python -B -m eclatement catalogue-protege resultats-demo/commandes-v1.paquet \
  --cle-dechiffrement "$ECLATEMENT_CLES/chiffrement.key" \
  --cle-verification "$ECLATEMENT_CLES/verification.pub"
```

Exécuter une intention approuvée :

```bash
.venv/bin/python -B -m eclatement executer-protege resultats-demo/commandes-v1.paquet \
  --cle-dechiffrement "$ECLATEMENT_CLES/chiffrement.key" \
  --cle-verification "$ECLATEMENT_CLES/verification.pub" \
  --intention exemples/securite/intention_standard.json
```

Le résultat JSON ne contient que `bilan` : trois commandes acceptées, neuf articles et un total de **11920 centimes**, soit **119,20 €**. Les commandes détaillées, les erreurs métier et les événements internes ne sont pas renvoyés.

Remplacer le fichier d'intention par `intention_express.json` pour obtenir **157,00 €** (express, sans remise), ou par `intention_interdite.json` pour obtenir `OPERATION_INTERDITE` avec un code de sortie non nul, sans résultat métier.

Pour une véritable distribution, copier uniquement le paquet protégé et les composants exécutants nécessaires. Les exemples source, archives de conception, clés d'éditeur et documents confidentiels doivent rester dans l'environnement de conception. Les exemples livrés ici sont fictifs et volontairement lisibles.

## Contrats des intentions et politiques

Une intention contient exactement `operation` et `arguments`. Le contrôleur rejette les champs supplémentaires, les opérations inconnues, les paramètres inattendus, les mauvais types et les valeurs hors domaine. Un booléen n'est pas accepté à la place d'un entier. Doublons de clés JSON, NaN et Infinity sont refusés.

`exemples/securite/intention.schema.json` documente la structure générale. La validation est réalisée par du code dédié, sans dépendance `jsonschema`. Les paramètres et sorties utilisent un sous-ensemble fermé : `string`, `integer`, `boolean`, domaines `enum`, bornes numériques et longueur maximale ; les objets ne servent qu'à structurer la projection de sortie. Tout paramètre sans `default` est obligatoire. Les valeurs par défaut sont celles approuvées dans la politique ; rien n'est inventé.

Une politique contient `format: 1` et `operations`. Chaque opération désigne un module et une fonction publique réellement définie au niveau module, ses paramètres et ses champs de sortie. Elle est validée et incluse dans le document chiffré et signé. Le catalogue public expose seulement les descriptions et paramètres approuvés ; il faut donc ne pas y placer de descriptions confidentielles.

La projection de sortie sélectionne récursivement les seuls champs déclarés. Tous les champs déclarés doivent exister et respecter leur type. Les `print` Python ordinaires sont absorbés pendant l'exécution, sans conservation de leur contenu. Aucun paramètre `--trace` n'est disponible pour le parcours protégé. Les erreurs publiques sont des codes fixes plutôt que les exceptions ou chemins internes.

Cela ne bloque pas tous les canaux de sortie possibles : code natif, écritures directes sur des descripteurs, threads et bibliothèques avec leurs propres journaux nécessitent une isolation et une revue supplémentaires. Le code signé reste responsable de ne pas divulguer d'information.

## Limites mesurables et travaux suivants

- Le JSON de description et la politique sont déchiffrés en mémoire à l'ouverture ; le code est déchiffré fragment par fragment. Un observateur privilégié du processus peut tenter de les récupérer.
- Le moteur maintient des objets Python et un cache de code compilé pendant l'exécution. `fermer()` libère les références du lecteur ; cela ne prouve pas un effacement de toutes les copies en mémoire. Aucune garantie contre les captures mémoire, le swap ou les dumps.
- Le format de paquet est un prototype applicatif utilisant les primitives de `cryptography`, pas un protocole audité ni une certification de sécurité.
- Les opérations autorisées sont définies par le paquet signé. Aucune authentification utilisateur, licence, liaison à la machine, restriction de fréquence, révocation ou protection anti-retour à une version ancienne n'est encore fournie. La version est authentifiée, mais une ancienne version valide reste acceptée.
- Les bornes actuelles sont 16 Kio par intention, 64 Kio par sortie projetée, 8 Mio pour l'index et 32 Mio par objet chiffré. Cela ne constitue pas une limite CPU/mémoire du code exécuté. Le lancement reste prévu dans un processus dédié, sans exécutions concurrentes.
- Les réponses métier observables peuvent permettre une imitation même si les fichiers sont chiffrés. Aucun niveau de résistance à cette imitation n'a encore été mesuré.
- Les 53 tests historiques sont complétés par les tests de chiffrement, signature, substitution d'objets, contrôle des intentions, projection des sorties, commandes terminal et équivalence métier sur les douze combinaisons de l'exemple.

Prochain lot à définir : licences et provisionnement des clés pour macOS. Le besoin retenu est une licence liée à l'utilisateur et à la machine, avec expiration et nombre de postes paramétrables, vérification pouvant être espacée de deux ans et service d'activation local de démonstration. Ces fonctionnalités ne sont pas encore implémentées. Une licence expirée devra rester expirée même si les deux ans de fonctionnement hors ligne ne sont pas écoulés. Une révocation distante ne pourra être connue d'un poste déconnecté qu'à sa prochaine vérification. Le service de démonstration ne devra pas être présenté comme une autorité de confiance résistante à l'administrateur du client.

## Références techniques

- [PyCA cryptography : chiffrement authentifié](https://cryptography.io/en/stable/hazmat/primitives/aead/)
- [PyCA cryptography : signatures Ed25519](https://cryptography.io/en/stable/hazmat/primitives/asymmetric/ed25519/)

Ne pas remplacer ces primitives par un chiffrement maison. Les signatures exigent une clé publique de confiance et le chiffrement une gestion de clés adaptée à la menace réelle.
