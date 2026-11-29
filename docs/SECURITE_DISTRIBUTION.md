# Export strict chiffré et signé avec Trousseau macOS

Ce parcours prépare un logiciel Python pour une distribution locale : tous les modules retenus sont éclatés et chiffrés. Le JSON des dépendances est lui aussi chiffré. Aucun module métier n'est conservé en clair en cas de difficulté : l'export échoue.

Il reste un prototype de protection **des fichiers au repos**. Un processus autorisé obtient le code déchiffré en mémoire. Le test de capture livré avec le projet montre volontairement cette limite.

## Groupes de chiffrement

Le mode par défaut est désormais le format 3 : groupes aléatoires par composante et contrôle des jetons d'entrée/sortie. Voir [le guide intégré](CHAINAGE_ET_GROUPES_ALEATOIRES.md). Les commandes de ce guide restent valides ; les descriptions ci-dessous d'une clé AES unique correspondent au choix explicite `--cle-unique`. Avec `--groupes`, le nouveau format 2 utilise une clé indépendante par groupe de sources et une autre pour la description. Ses règles, son schéma d'architecture et les limites de confidentialité sont décrits dans [GROUPES_CHIFFREMENT.md](GROUPES_CHIFFREMENT.md). Le contrôle complet vérifie alors toutes les clés, même celles d'un groupe inutilisé par un scénario d'exécution.

## Préparation rapide

Le poste vérifié utilise Python 3.15.2 et macOS. Les bibliothèques nécessaires sont déjà fixées dans `requirements.txt` ; ce lot n'ajoute aucune dépendance Python. L'accès au Trousseau utilise les API natives Security et CoreFoundation avec `ctypes`, fourni avec Python.

Depuis la racine de l'outil, choisir des destinations nouvelles, hors de la source, avec des parents existants :

```bash
.venv/bin/python -B -m eclatement exporter-securise \
  /chemin/projet-source /chemin/nouveau-paquet \
  --editeur /chemin/prive/nouvel-editeur \
  --module principal
```

`principal` désigne `principal.py`, exécuté comme un script. Le programme source n'est jamais lancé pendant la fabrication.

Les ressources non Python doivent être choisies explicitement :

```bash
.venv/bin/python -B -m eclatement exporter-securise \
  /chemin/projet-source /chemin/nouveau-paquet \
  --editeur /chemin/prive/nouvel-editeur \
  --module mon_application --flask \
  --ressource mon_application/templates \
  --ressource mon_application/static \
  --ressource mon_application/schema.sql \
  --ressource requirements.txt \
  --commande-flask init-db --commande-flask create-admin
```

Ces chemins illustrent la commande ; adapter les noms au projet réel. Ce lot améliore l'outil et n'installe pas automatiquement une version protégée des applications déjà présentes.

## Options et exclusions

| Option | Rôle |
|---|---|
| `--module` | Module d'entrée réellement présent dans les sources retenues |
| `--flask` | Utiliser les commandes Flask au lieu d'exécuter le module comme script |
| `--ressource` | Fichier ou dossier explicitement copié, répétable ; aucun motif implicite |
| `--exclure` | Motif `fnmatch` sur les chemins Python relatifs, répétable |
| `--commande-flask` | Commande autorisée en plus de `run`, répétable ; `shell` interdit |
| `--editeur` | Nouveau dossier privé extérieur à la source, à la sortie, à l'outil et à tout dépôt Git |

Les dossiers techniques, environnements virtuels, caches, tests, documentation de développement, exemples et `instance/` sont exclus du code source distribué. Les fichiers `test_*.py`, `tester_*.py`, `*_test.py` et `conftest.py` sont également exclus. Un import statique vers un module local explicitement exclu entraîne un refus.

Les ressources déclarées ne peuvent pas être du Python, un fichier `.env`, une base SQLite, une clé privée ou un manifeste de dépendances en clair. Les liens symboliques et les collisions avec les fichiers techniques sont refusés. Un `requirements.txt` copié doit contenir des versions `nom==version`, sans URL ni identifiant intégré.

**Ce filtrage ne prouve pas l'absence de secrets dans un contenu arbitraire.** Une ressource texte ou JSON peut contenir des informations sensibles sous un autre nom. L'éditeur doit relire les ressources retenues et ne pas coder de secrets dans son programme. Les ressources choisies, dont le SQL et les templates, restent lisibles : leur contenu ne bénéficie pas de la confidentialité des fragments Python.

## Résultat de la fabrication

```text
nouveau-paquet/
├── lancer.py                   Lanceur public, sans nom métier codé en dur
├── README_UTILISATION.md       Instructions génériques du destinataire
├── requirements_moteur.txt     Versions des dépendances cryptographiques
├── _support_protege/           Moteur et lecteur techniques, lisibles
├── ...                         Ressources déclarées, à leur chemin d'origine
└── .eclatement/
    ├── index.json              Format, identifiants opaques, tailles et empreintes
    ├── signature.bin           Signature Ed25519 de l'index
    └── objets/<id>.bin         Fragments et description chiffrés individuellement

nouvel-editeur/                  Hors du paquet et hors de Git, droits 0700
├── signature.key               Clé privée Ed25519, droits 0600
├── verification.pub            Référence publique à transmettre séparément
└── rapport_editeur.json        Inventaire de fabrication réservé à l'éditeur

Trousseau macOS du fabricant
└── local.eclatement-des-composantes.aes.v1 / <paquet_id>
    └── Clé AES de 32 octets ; jamais écrite dans un fichier par cet export
```

Le paquet ne contient ni tests, ni archive d'extraction en clair, ni base locale, ni clé privée de signature, ni fichier de clé AES. Le rapport éditeur reste hors du paquet ; il contient des chemins de ressources et des nombres, pas de clé AES.

Chaque objet a un identifiant aléatoire sans numéro de composante ni type de nœud. L'ordre d'écriture des fragments est mélangé. La description chiffrée contient les modules, les imports, les signatures, l'ordre réel et la correspondance avec les objets. Les tailles, le nombre d'objets et l'identité technique du paquet restent visibles. Il n'y a pas de remplissage pour masquer les tailles.

La clé privée de signature est ici un fichier brut protégé par les permissions du système ; organiser sa sauvegarde privée. Ne jamais l'envoyer au client. La clé publique est publique, mais sa provenance doit être fiable : une clé reçue avec un paquet inconnu ne prouve pas son origine.

## Vérifier et exécuter

Sur le Mac où la clé a été inscrite dans le Trousseau :

```bash
.venv/bin/python -B -m eclatement controler-distribution \
  /chemin/nouveau-paquet --verification /chemin/confiance/verification.pub
```

Cette commande vérifie signature, chiffrés, contenu attendu et intégrité des fichiers, sans lancer le métier. Le nom `controler-distribution` correspond à un paquet **prêt à livrer** : des fichiers ajoutés après utilisation, tels que bases ou environnements, le font refuser.

Le paquet est autonome vis-à-vis du dépôt de l'outil. Avec un environnement Python compatible et les dépendances de l'application et du moteur :

```bash
python -B /chemin/nouveau-paquet/lancer.py \
  --verification /chemin/confiance/verification.pub -- argument1 argument2
```

Pour Flask, seuls les noms de commandes approuvés à la fabrication sont acceptés :

```bash
python -B /chemin/nouveau-paquet/lancer.py \
  --verification /chemin/confiance/verification.pub -- run --host 127.0.0.1 --port 5003
```

Le lanceur désactive le débogueur et le rechargement automatique. Il refuse le shell Flask, le changement de module, les fichiers d'environnement passés par le lanceur et les options de débogage. Ces restrictions retirent des fonctions de développement de la distribution ; elles ne constituent pas une frontière contre un lecteur que le propriétaire du poste pourrait remplacer.

La même version majeure/mineure Python que lors de la fabrication est imposée. Les bibliothèques externes restent nécessaires. Aucun environnement virtuel n'est copié dans le paquet. Aucune installation ni aucun serveur ne sont lancés automatiquement.

## Ce qui se passe à l'ouverture

1. Le lecteur reçoit la clé publique externe, lit l'index et **vérifie sa signature avant de demander la clé AES**.
2. Il prend l'identifiant authentifié du paquet et demande sa clé de description dans le service du Trousseau propre à l'outil. Les formats 2 et 3 demandent ensuite les clés de groupes selon les besoins ; le contrôle complet les vérifie toutes.
3. Il vérifie les empreintes de tous les objets chiffrés, puis déchiffre la description.
4. Il vérifie les fichiers techniques et les ressources déclarées à partir de l'inventaire authentifié.
5. Le moteur initialise les modules et leurs relais. Les corps de fonctions sont déchiffrés et compilés lorsqu'ils sont appelés, avec un cache protégé entre threads.
6. À la fermeture, le lecteur libère ses références. Cela ne démontre pas l'effacement de toutes les copies du code ou des clés en mémoire.

AES-256-GCM authentifie chaque objet avec un nonce distinct. Les données associées lient l'objet à son paquet, son identifiant et son rôle. Ed25519 signe l'index, dont les empreintes couvrent les objets. Le format s'appuie sur la bibliothèque `cryptography`, pas sur un chiffrement maison.

Les ressources signées sont considérées comme immuables. Les données que le logiciel doit modifier doivent être séparées des ressources distribuées. Une application peut créer son dossier d'état pendant l'utilisation ; ne jamais redistribuer cette copie utilisée avec ses comptes ou ses bases.

## Trousseau : protection effective et limites

Le service dédié est `local.eclatement-des-composantes.aes.v1`, avec un compte égal à l'identifiant opaque du paquet. Les opérations ne recherchent ni ne listent les autres secrets de l'utilisateur. Une entrée existante n'est jamais remplacée.

Les appels passent directement par Security.framework et CoreFoundation : aucune clé dans les arguments d'une commande, dans les variables d'environnement ou dans les sorties. Les boîtes de dialogue sont désactivées pendant ces appels pour éviter de bloquer une commande invisible ; l'ancien réglage est restauré. Si macOS exige une interaction, déverrouiller ou autoriser l'accès via les outils système, puis réessayer. Ne pas donner son mot de passe de session à ce projet.

Cette version utilise le Trousseau classique du compte macOS pour un outil Python local. **Elle ne fournit pas une identité d'application signée forte, une liaison matérielle ou une clé AES utilisable uniquement par une enclave.** Un autre code exécuté par un interpréteur autorisé peut demander ou observer le secret. Le Trousseau améliore le stockage au repos par rapport à un fichier AES brut ; il ne protège pas contre tous les actes du propriétaire du poste.

La fabrication active la clé sur **le Mac courant**. Le provisionnement d'un autre Mac, une licence, une activation distante, une révocation et la gestion d'une identité d'éditeur durable ne sont pas fournis dans ce lot. Il ne faut pas envoyer le dossier éditeur pour contourner ce besoin. En cas de perte de la clé AES, la clé de signature ne permet pas de la retrouver : reconstruire un nouveau paquet à partir des sources préservées et organiser le provisionnement avant une distribution multi-postes.

## Deux modèles de menace, deux résultats différents

| Situation | Résultat du test |
|---|---|
| Lecture des seuls fichiers de distribution | Aucun fragment ni marqueur métier du programme fictif détecté en clair |
| Lancement sans élément AES dans le Trousseau | Refus avant exécution métier |
| Mauvaise clé, mauvais signataire, index ou objet altéré | Refus par le lecteur de confiance |
| Ressource ou moteur sur disque modifiés | Refus si le lecteur de confiance réalise les vérifications |
| Instrumentation d'une exécution autorisée | **Capture de texte déchiffré réussie**, limite attendue et mesurée |
| Lanceur, moteur ou clé publique de confiance remplacés par le propriétaire du poste | Hors de la garantie ; l'auto-vérification n'est pas une racine de confiance |

Une signature ne rend pas un moteur Python inviolable. Le runtime fait partie de l'hypothèse de confiance. Le cas de capture autorisée ne nécessite pas de casser AES : le processus doit recevoir le code pour l'exécuter et peut observer ce passage.

Un client qui obtient la clé AES ou un lecteur autorisé peut également déchiffrer les fragments qui ne sont jamais appelés. Le chargement à la demande limite le travail normal du moteur ; il ne limite pas l’accès d’un détenteur de la clé. La mesure vérifie aussi cette lecture complète autorisée.

La décomposition et les noms opaques ne sont pas présentés comme une garantie cryptographique supplémentaire. Aucun pourcentage de couverture ni durée de résistance à un attaquant n'est inventé. Nuitka, une VM, l'obfuscation des variables et l'externalisation d'une logique sur serveur ne sont pas ajoutés par ce lot.

## Tests reproductibles

Suite habituelle, avec clés en mémoire réservées aux tests :

```bash
.venv/bin/python -B -m unittest discover -v
```

Ces fournisseurs en mémoire ne sont ni accessibles depuis le lanceur client ni inclus dans les distributions. Ils vérifient le protocole sans lire le Trousseau à chaque test.

Test réel et éphémère du Trousseau macOS :

```bash
.venv/bin/python -B outils/tester_trousseau_macos.py
```

Ce test crée, lit et supprime un seul élément aléatoire dans le service de l'outil. Il vérifie aussi le refus d'écrasement et ne consulte aucun élément existant.

Lancement autonome réel, programme fictif et suppression de sa clé :

```bash
.venv/bin/python -B outils/tester_distribution_native.py
```

Mesure des deux modèles de menace, programme fictif et rapport sans code capturé :

```bash
.venv/bin/python -B outils/evaluer_distribution.py --rapport /chemin/nouveau-bilan.json
```

Le rapport contient le nombre de fragments observés et des temps locaux d'exécution instrumentée. Ces temps **ne mesurent pas le temps nécessaire à un attaquant pour découvrir l'attaque**. Aucun code capturé ni clé ne sont sauvegardés.

Pour conserver les tests métier chez l'éditeur tout en les exécutant contre un paquet chiffré :

```bash
python -B outils/tester_paquet_avec_tests_editeur.py /chemin/paquet \
  --verification /chemin/confiance/verification.pub \
  --tests /chemin/source/tests --rapport /chemin/prive/nouveau-bilan-tests.json
```

Ce Python doit disposer des bibliothèques de l'application et du moteur. Les tests doivent être de confiance et travailler sur des données temporaires. Le paquet n'est pas modifié et les tests ne lui sont jamais ajoutés.

## Architecture du nouveau parcours

```mermaid
flowchart TD
    S[Sources Python et ressources déclarées] --> E[export_securise.py : sélection et extraction stricte]
    E --> P[programme_protege.py : AES-GCM et signature Ed25519]
    E --> A[distribution.py : audit du contenu livré]
    P --> B[Paquet : objets opaques et runtime public]
    E --> K[trousseau.py : clé AES dans le Trousseau macOS]
    E --> ED[Dossier privé éditeur : signature et référence publique]
    B --> R[runtime_securise.py : vérifier puis demander la clé]
    K --> R
    ED -->|Clé publique transmise séparément| R
    R --> M[execution.py : imports, ressources et corps à la demande]
    M --> X[Exécution Python avec les droits du processus]
```

## Diagnostic

| Code | Vérification utile |
|---|---|
| `SOURCE_NON_PROTEGEABLE` | Module d'entrée, import vers du code exclu, nom réservé ou limite de l'extraction (`nonlocal`, `exec`, etc.) |
| `RESSOURCE_INTERDITE` | Chemin, type de fichier, lien symbolique ou contenu de requirements non admis |
| `CLE_TROUSSEAU_ABSENTE` | La clé n'a pas été activée sur ce compte Mac, ou a été supprimée |
| `TROUSSEAU_INTERACTION_REQUISE` | Le Trousseau nécessite un déverrouillage ou une autorisation système |
| `TROUSSEAU_INDISPONIBLE` | L'API macOS n'est pas accessible ; aucun repli sur un fichier de clé |
| `SIGNATURE_INVALIDE` | Mauvaise référence publique ou paquet altéré ; ne pas désactiver le contrôle |
| `OBJET_ALTERE` | Objet, ressource ou fichier technique différent de la version authentifiée |
| `DISTRIBUTION_CONTENU_INTERDIT` | Fichier ou dossier inattendu, ou élément technique manquant dans le paquet prêt à livrer |
| `COMMANDE_NON_AUTORISEE` | Commande Flask non approuvée ou option de développement interdite |

## Références

- [Apple : SecItemAdd](https://developer.apple.com/documentation/security/secitemadd(_:_:)) et [SecItemCopyMatching](https://developer.apple.com/documentation/security/secitemcopymatching(_:_:)). Les signatures C utilisées sont également vérifiées dans les en-têtes du SDK macOS installé.
- [Apple : protection des données du Trousseau](https://support.apple.com/fr-fr/guide/security/secb0694df1a/web).
- [PyCA : AES-GCM](https://cryptography.io/en/stable/hazmat/primitives/aead/) et [Ed25519](https://cryptography.io/en/stable/hazmat/primitives/asymmetric/ed25519/).
