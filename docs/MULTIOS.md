# Décomposer et préparer une application par OS

Ce parcours ajoute au projet la sélection des cibles, l'analyse de compatibilité et la fabrication de sorties distinctes. Il conserve les fragments chiffrés, les groupes aléatoires par composante, la clé séparée des dépendances et les jetons d'entrée/sortie.

**Périmètre validé de ce lot : compiler le moteur, conserver le métier fragmenté et chiffré.** Il ne s'agit pas encore de compiler le code métier lui-même. Le texte Python métier reste déchiffré en mémoire lors de son utilisation.

L'interface maître est une interface en ligne de commande, en français. Elle reçoit le dossier du projet, le module d'entrée et les cibles ; elle peut aussi demander la confirmation des avertissements dans le terminal. Aucune interface graphique ni aucun serveur n'est ajouté.

## Cibles

Une cible désigne un OS et l'architecture du Python utilisé pour la construction :

| Choix | Valeur par défaut | Variante explicite |
|---|---|---|
| `macos` | `macos:arm64` | `macos:x86_64` |
| `windows` | `windows:x86_64` | `windows:arm64` |
| `linux` | `linux:x86_64` | `linux:arm64` |

Ces valeurs sont des choix de fabrication, **pas une certification sur toutes les versions d'OS**. Le Mac ARM64 disponible a été testé réellement. Les implémentations Windows et Linux ont été testées avec des doubles d'API ; leurs validations natives restent à effectuer sur ces machines. Les distributions Linux et leurs versions de glibc, ainsi que les versions minimales de macOS/Windows, doivent être fixées et testées pour une livraison commerciale.

## Vérifier avant de décomposer

Depuis la racine du dépôt :

```bash
.venv/bin/python -B -m eclatement analyser-compatibilite \
  exemples/multios/linux_seul \
  --cible macos --cible windows --cible linux
```

L'analyse utilise un AST, c'est-à-dire une représentation structurée du code. Elle lit les fichiers sans les importer ni les exécuter. Elle recherche notamment les modules spécifiques à un OS, les gardes `sys.platform`/`os.name`/`platform.system()`, les chemins absolus, certaines commandes système, les imports dynamiques, les dépendances externes et les noms de fichiers réservés à Windows.

Les branches simples de sélection d'OS sont prises en compte, avec leurs alias d'import. Une condition inconnue fait analyser les deux branches. Un import protégé par un `try/except ImportError` est signalé comme facultatif. Les commandes arbitraires et les dépendances tierces ne sont pas exécutées ou installées pour les vérifier.

Le rapport distingue l'absence d'incompatibilité **statique détectée**, les avertissements et les tests non effectués. Il ne déduit jamais « compatible avec les trois OS » de la seule lecture du code.

## Accord par cible

Pour préparer l'exemple Linux pour les trois OS :

```bash
.venv/bin/python -B -m eclatement exporter-multios \
  exemples/multios/linux_seul /private/tmp/exemple-multios \
  --editeur /private/tmp/exemple-multios-editeur \
  --module main \
  --cible macos --cible windows --cible linux
```

Les dossiers de sortie doivent être nouveaux, avec un parent existant. Le dossier éditeur doit être hors du projet et de tout dépôt Git.

Dans un terminal interactif, l'outil montre chaque diagnostic et demande de saisir, par exemple, `CONTINUER windows-x86_64`. Entrée seule annule. Dans une exécution non interactive, l'absence d'accord bloque l'opération sans créer de sortie ni de clés.

Après lecture du diagnostic, l'accord peut aussi être explicite :

```bash
.venv/bin/python -B -m eclatement exporter-multios \
  exemples/multios/linux_seul /private/tmp/exemple-multios \
  --editeur /private/tmp/exemple-multios-editeur \
  --module main \
  --cible macos --cible windows --cible linux \
  --accepter-avertissements macos \
  --accepter-avertissements windows
```

L'accord porte sur la décomposition malgré les avertissements. Il ne corrige pas le programme, ne certifie pas sa compatibilité et ne déclenche aucun repli du code métier en clair. Un code non pris en charge par l'extracteur strict reste refusé.

Le lot est préparé avant publication : toutes les cibles demandées doivent être validées. Pour abandonner une cible et conserver les autres, relancer la commande sans cette cible. Les sources sont contrôlées avant/après ; un changement de sources ou de ressources pendant la fabrication annule le lot.

## Résultat

```text
exemple-multios/
├── bilan.json
├── macos-arm64/
│   ├── application/             # Application Python protégée, cible macOS signée
│   ├── construction.json        # Instructions et empreintes pour le constructeur
│   └── construction.sig
├── windows-x86_64/
│   ├── application/
│   ├── construction.json
│   └── construction.sig
└── linux-x86_64/
    ├── application/
    ├── construction.json
    └── construction.sig
```

Chaque cible possède un paquet, des clés et une identité de signature distincts. La cible OS/architecture est dans la description chiffrée et authentifiée. Le lancement sur une autre cible est refusé par le lecteur.

Le dossier éditeur, séparé et privé, contient un sous-dossier par cible et le rapport détaillé `compatibilite.json`. Le bilan public n'affirme ni construction native réussie ni tests fonctionnels réussis avant leur réalisation. Les ressources sont toujours déclarées explicitement avec `--ressource`, et les options Flask, groupes manuels et clé unique restent disponibles.

## Construire le moteur natif

Nuitka est une dépendance **de construction**, approuvée pour ce lot. L'environnement d'exécution existant n'a pas été modifié. Pour un nouveau poste, créer volontairement un environnement séparé :

```bash
python3.15 -m venv .venv-construction
.venv-construction/bin/python -m pip install -r requirements.txt -r requirements-construction.txt
```

Les blocs multiligne de ce guide utilisent la syntaxe des shells macOS/Linux. Sous PowerShell, saisir les commandes sur une ligne. Sous Windows, l'exécutable est `.venv-construction\Scripts\python.exe`. Installer aussi les dépendances de l'application à distribuer dans cet environnement de construction après les avoir examinées ; elles ne sont jamais installées automatiquement par l'analyseur. Les imports statiques externes au projet, y compris ceux de la bibliothèque standard (par exemple `sqlite3` et `zoneinfo`), sont inscrits dans le dossier de construction signé, vérifiés puis explicitement embarqués avec Nuitka. Le compilateur ne peut pas les découvrir dans les fragments chiffrés. Les modules intégrés à Python ne nécessitent pas de fichier supplémentaire. Les imports dynamiques restent à examiner et à tester sur la cible. Dans la livraison native, Python et les dépendances sont embarqués : aucune installation des requirements n'est nécessaire au lancement.

Exemple de construction sur un Mac ARM64 :

```bash
.venv-construction/bin/python -B -m eclatement compiler-moteur \
  /private/tmp/exemple-multios/macos-arm64 \
  /private/tmp/exemple-natif-macos \
  --verification /private/tmp/exemple-multios-editeur/macos-arm64/verification.pub \
  --cle-signature /private/tmp/exemple-multios-editeur/macos-arm64/signature.key \
  --journal /private/tmp/construction-exemple.log
```

Le constructeur vérifie la signature et les empreintes du dossier, son OS/architecture et la version majeure/mineure du Python de construction. Il ne fabrique pas un faux `.exe` Windows depuis le Mac. Chaque cible doit être construite dans un environnement correspondant. Aucun transfert vers un agent distant ni aucun téléversement de sources n'est automatique.

Un compilateur C est nécessaire : Clang sur macOS, une chaîne C adaptée à Windows, GCC/Clang sur Linux ; d'autres prérequis système de Nuitka, notamment `patchelf` selon le Linux utilisé, peuvent être nécessaires. Les téléchargements automatiques et les interactions bloquantes du compilateur ne sont pas autorisés par le constructeur. Son journal reste extérieur à la distribution.

Le résultat natif contient `application.bin` sur macOS/Linux ou `application.exe` sur Windows, ses bibliothèques nécessaires, les ressources et les objets chiffrés. Les scripts Python du moteur ne sont pas conservés comme fichiers de lancement. Un manifeste `natif.json`, signé par `natif.sig`, lie les fichiers natifs à l'index chiffré d'origine. Les objets chiffrés et leurs clés ne sont pas changés par la compilation.

Le constructeur signe **l'intégrité du paquet avec Ed25519**. Il ne configure pas Developer ID/Hardened Runtime/notarisation Apple, Authenticode Windows ou une politique système Linux. Ces signatures système restent un chantier distinct, nécessitant les identités et les essais correspondants.

## Construire l'application maître

Sur chacun des OS/architectures :

```bash
.venv-construction/bin/python -B -m eclatement compiler-maitre \
  /private/tmp/maitre-natif \
  --journal /private/tmp/construction-maitre.log
```

Le maître compilé conserve des modèles du moteur dans `_sources_moteur/` pour fabriquer les exports. Ce sont les sources techniques de l'outil, pas les sources métier des projets clients. Elles ne contiennent aucune clé.

Une application maître compilée qui doit lancer une nouvelle compilation reçoit `--python-construction /chemin/venv/bin/python` : un environnement Nuitka et un compilateur restent nécessaires pour construire. L'analyse et la décomposition ne nécessitent pas Nuitka. Le chemin de l'interpréteur du venv est conservé, sans résolution du lien symbolique qui ferait perdre cet environnement.

## Activation sur le poste final

Les clés de fabrication sont dans un espace **éditeur** du coffre, distinct de l'espace client. Cela permet de tester le maître et l'application finale sous le même compte sans mélanger leurs entrées. Cette séparation de noms ne constitue pas une frontière entre programmes du même utilisateur.

Sur le client, créer une demande publique avec l'application cible :

```bash
./application.bin --verification /chemin/confiance/verification.pub \
  --demander-activation /chemin/demande.json
```

Sous Windows, utiliser `application.exe`. Pour la version Python protégée, remplacer `./application.bin` par `python lancer.py`.

La clé privée X25519 de cette demande reste dans le coffre client. Transmettre la demande publique à l'éditeur par un canal de confiance et comparer son empreinte : **elle ne prouve pas à elle seule l'identité du demandeur ou une liaison matérielle**.

Chez l'éditeur :

```bash
.venv/bin/python -B -m eclatement preparer-activation \
  /chemin/editeur/windows-x86_64 \
  /chemin/demande.json /chemin/reponse.activation.json
```

Sur macOS, utiliser le même interpréteur ou le même exécutable maître pour fabriquer le paquet et préparer sa réponse d'activation : le Trousseau peut refuser la lecture depuis une autre identité d'application. Une identité de signature système stable reste nécessaire pour une distribution commerciale et ses mises à jour.

La réponse contient les clés protégées par X25519 + HKDF + AES-GCM et une signature Ed25519. Aucune clé AES n'est écrite en clair dans un fichier. La clé publique de vérification doit être transmise séparément par un canal fiable.

Sur le client :

```bash
./application.bin --verification /chemin/confiance/verification.pub \
  --activer /chemin/reponse.activation.json

./application.bin --verification /chemin/confiance/verification.pub --controler
./application.bin --verification /chemin/confiance/verification.pub -- oui
```

La signature est vérifiée avant la lecture du secret client. Les clés sont testées contre le paquet avant leur insertion ; les entrées existantes ne sont pas écrasées. La clé privée temporaire de demande est retirée après réussite. Une réponse destinée à un autre poste ou à un autre paquet est refusée.

## Coffres et permissions

| OS | Implémentation | Validation de ce lot |
|---|---|---|
| macOS | Trousseau natif, espaces éditeur/client distincts | Essais réels avec interpréteur et exécutables compilés |
| Windows | Credential Manager via les API natives | Tests de contrat simulés ; essais Windows requis |
| Linux | Secret Service via `secret-tool`/libsecret | Tests de contrat simulés ; service réel et session D-Bus requis |

Sans coffre disponible, l'opération échoue explicitement ; aucun fichier AES en clair n'est créé en remplacement. Sur Linux sans interface de bureau, Secret Service peut manquer : prévoir et tester ce prérequis.

Les dossiers éditeur sont privés : permissions Unix 0700/0600 ou DACL Windows (liste de permissions) réservée au propriétaire et à SYSTEM avant l'écriture des clés de signature. Le contrôle Windows doit encore être confirmé sur une machine réelle. Un coffre de compte utilisateur n'est pas une frontière contre tous les autres programmes de ce compte ni contre l'administrateur.

Le nettoyage macOS utilise l'API native. Si elle refuse une suppression entre deux identités d'application, l'outil Apple peut retirer l'entrée précise par service/identifiant ; aucun secret n'est passé dans ses arguments.

## Architecture et rôle des fichiers

```mermaid
flowchart TD
    A[Dossier source et cibles choisies] --> B[Analyse statique par cible]
    B --> C{Avertissements validés ?}
    C -->|Non| R[Arrêt sans sortie]
    C -->|Oui ou aucun avertissement| E[Export protégé distinct par cible]
    E --> M[Paquet macOS]
    E --> W[Paquet Windows]
    E --> L[Paquet Linux]
    M --> CM[Constructeur macOS]
    W --> CW[Constructeur Windows]
    L --> CL[Constructeur Linux]
    CM --> N[Moteurs natifs et fragments toujours chiffrés]
    CW --> N
    CL --> N
    P[Coffre éditeur] --> T[Réponse d’activation chiffrée et signée]
    T --> Q[Coffre du client sur son OS]
    Q --> N
    N --> X[Exécution locale avec chaîne de jetons]
```

| Fichier | Rôle |
|---|---|
| `plateformes.py` | OS/architecture, normalisation et contrôle de cible |
| `compatibilite.py` | Diagnostic AST sans exécuter le code |
| `multios.py` | Validation, fabrication séparée et annulation du lot en cas d'échec |
| `commandes_multios.py` | Commandes et confirmation en français |
| `construction.py` | Vérifier les instructions signées puis appeler Nuitka localement |
| `activation.py` | Demande publique, réponse chiffrée et insertion vérifiée des clés |
| `trousseau.py` | Coffres par OS, séparation éditeur/client et permissions privées |
| `distribution.py` | Audit des formats historiques et des manifestes natifs |
| `modeles.py` | Modèles disponibles depuis le maître Python ou compilé |

## Vérification par agent réel et limites restantes

Sur chaque poste Windows/Linux/macOS de confiance :

```bash
python -B outils/valider_agent_multios.py
python -B outils/valider_agent_multios.py --coffre-reel
python -B outils/valider_agent_multios.py --compiler-maitre \
  --python-construction /chemin/venv-construction/bin/python
```

Le test de coffre réel est explicite et crée puis supprime seulement son propre secret aléatoire. Le test de compilation du maître est temporaire. Aucun serveur n'est démarré. Les tests métier du logiciel cible doivent être exécutés séparément sur chaque environnement, avec des données de test isolées.

La compilation du moteur ne supprime pas l'observation du Python métier déchiffré. Elle ne fournit pas de clé non exportable dans Secure Enclave/TPM, d'expiration commerciale, de licence complète ni de garantie contre un administrateur. Les versions historiques restent disponibles et les tests antérieurs sont conservés. Voir [les résultats du lot](RESULTATS_MULTIOS.md).

Références : [manuel Nuitka](https://nuitka.net/user-documentation/user-manual.html), [Credential Manager Windows](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credreadw), [X25519 et HKDF](https://cryptography.io/en/stable/hazmat/primitives/asymmetric/x25519/).
