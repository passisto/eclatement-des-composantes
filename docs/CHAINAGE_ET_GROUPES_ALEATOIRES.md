# Export avec jetons d'entrée/sortie et groupes aléatoires

Le parcours `exporter-securise` réunit désormais les deux mécanismes : **chiffrer les composantes avec des groupes aléatoires** et **contrôler leur exécution par une chaîne de jetons**. Ces contrôles sont activés pour tous les nouveaux exports stricts. Aucun LLM n'intervient et aucune dépendance n'a été ajoutée.

Le [parcours multiplateforme](MULTIOS.md) ajoute maintenant le diagnostic par OS, sa validation, le transfert de clés et la compilation du moteur sans retirer ce chaînage.

## Deux familles de secrets

| Élément | Utilité | Conservation |
|---|---|---|
| Clé AES-256 d'un groupe | Déchiffrer les composantes de ce groupe | Entrée distincte du Trousseau macOS ; copie en mémoire lors de l'utilisation |
| Clé AES-256 de description | Déchiffrer les dépendances et les affectations | Autre entrée du Trousseau |
| Clés d'autorisation par composante | Signer les autorisations d'entrée et vérifier les sorties | Mémoire du gestionnaire ; renouvellement automatique |
| Secret de session et jetons | Authentifier et chaîner les transitions | Mémoire uniquement ; aucune valeur dans les journaux ou les fragments |

Une clé AES n'est pas transmise comme argument métier à chaque fonction. Une enveloppe interne transporte le jeton d'entrée et un reçu de sortie ; le code appelant continue à recevoir le résultat habituel.

## Chaînage exact des entrées et sorties

Le contrôleur expose ce protocole interne :

```text
executer_composante(jeton_entree, identifiant, action)
    → SortieComposante(valeur_metier, jeton_sortie)
```

Le moteur vérifie le reçu avant de rendre la valeur métier. **Le jeton émis par une transition devient exactement le jeton attendu et présenté à la transition suivante du même contexte.** Une transition d'entrée le consomme et émet le suivant. Il ne peut plus être réutilisé ensuite. Les valeurs concrètes sont générées par un mécanisme cryptographique, pas choisies par le code métier.

Si A appelle B, A reste en cours pendant B :

```text
Entrée A
  → instructions de A
  → entrée B
      → instructions de B
      → sortie B avec le nouveau jeton
  → reprise de A utilisant la suite de cette chaîne
  → sortie A
  → prochaine étape réellement exécutée
```

Les instructions extraites constituent aussi des étapes contrôlées. Il peut donc y avoir des transitions d'instructions entre la sortie d'une fonction et l'entrée de la suivante. Le contrôleur suit l'ordre réel de Python ; il ne transforme pas A, B et C en une liste fixe et n'exécute pas une branche inutilisée pour obtenir un jeton.

Le jeton comprend un identifiant de session, un numéro, un aléa, un lien avec le précédent et une preuve HMAC-SHA-256. Les autorisations de composantes sont liées à leur identifiant, leur version de clé et leur appel. Une pile vérifie les retours des appels imbriqués.

Un jeton falsifié, rejoué, emprunté à une autre session, une composante non autorisée ou un retour hors ordre provoquent un arrêt avec un code technique. Le premier refus est conservé pour cette exécution. `ArretOrchestration` dérive de `BaseException` : un simple `except Exception` métier ne l'absorbe pas. Du code qui contrôle tout le processus pourrait néanmoins contourner le moteur.

Un refus de sortie ne prouve pas que le calcul métier était correct et n'annule pas ses effets déjà produits dans une base, un fichier ou sur le réseau.

## Concurrence, générateurs et fonctions asynchrones

Les capacités du moteur existant sont conservées : fonctions et classes, fonctions imbriquées, fermetures, décorateurs, exceptions, générateurs synchrones et coroutines.

- Chaque thread ou tâche asyncio dispose de sa propre chaîne. Il n'existe pas d'ordre global imposé entre des traitements concurrents ; cela modifierait le comportement du programme.
- Les autorisations de composantes sont gérées et renouvelées par un gestionnaire commun, protégé par un verrou. L'exécution métier n'est pas sérialisée par ce verrou.
- Chaque reprise d'un générateur ou d'une coroutine est contrôlée. Lors d'une suspension, ses cadres d'autorisation sont détachés de la pile du demandeur ; ils sont vérifiés puis rattachés à la reprise. Le demandeur peut continuer avec son jeton de sortie sans conserver une pile d'appels incorrecte.
- `next`, `send`, `throw`, `close`, les retours des générateurs et l'annulation de tâches sont couverts par les tests. Un générateur peut changer de thread entre deux reprises, sans être exécuté simultanément.
- Les docstrings et directives `__future__` gardent leur position ; leur module ou fonction reste contrôlé.

Le contexte `ouvrir(...)` doit rester actif jusqu'à la fin des requêtes, tâches et consommations de générateurs. Il faut terminer ou fermer les continuations avant de fermer le moteur. Reprendre un traitement après sa fermeture est refusé.

Les limites précédentes restent applicables : les générateurs asynchrones, certaines formes de code dynamique ou d'introspection ne sont pas pris en charge. L'équivalence de tout programme Python imaginable n'est pas garantie. Le prototype historique `executer-orchestre` conserve son périmètre synchrone ; ce document décrit le nouveau moteur utilisé par l'export strict.

## Renouvellement conservé

Les clés d'autorisation locales gardent les réglages du gestionnaire existant : validité d'une heure, renouvellement normal toutes les quinze minutes, reprises après échec et conservation des autorisations des appels déjà commencés jusqu'à leur retour, sauf révocation.

Ces durées concernent les **autorisations d'exécution**, pas les clés AES des fichiers. Les clés AES ne sont pas changées pendant l'exécution de ce paquet. La séparation évite de devoir rechiffrer les fragments à chaque renouvellement. Les tests simulent un renouvellement pendant un appel long, sans attendre une heure.

## Tirage des groupes

Le format par défaut est maintenant `eclatement-programme-3` :

1. Extraire les N composantes prises en charge.
2. Tirer un nombre de groupes entre **1 et min(N, 256)** avec le générateur cryptographique de Python.
3. Mélanger les identifiants des composantes.
4. Placer au moins une composante dans chaque groupe, puis affecter aléatoirement les autres.
5. Générer une clé AES-256 indépendante par groupe et une clé indépendante pour la description.

Le tirage est fait à chaque export. Deux composantes issues du même fichier peuvent appartenir à des groupes différents. Une fonction et les instructions de son corps peuvent donc utiliser plusieurs clés. Les groupes restent fixes pendant l'exécution de cet export. Un nouveau tirage peut exceptionnellement produire la même répartition ; les clés sont générées à nouveau.

Un projet sans aucune composante reste refusé, comme auparavant. Les fichiers vides à côté d'autres modules continuent d'être acceptés. Le hasard du nombre de groupes n'est pas une garantie supplémentaire contre un administrateur : la protection repose sur les clés, l'authentification et le lecteur de confiance.

La description chiffrée contient la correspondance composante → groupe → objet. Le rapport privé éditeur conserve les identifiants utiles, sans les secrets. Les en-têtes, valeurs par défaut et docstrings sont chiffrés avec le groupe de leur composante. La description seule révèle encore les noms et la structure ; elle ne doit pas être publiée déchiffrée.

## Commandes et compatibilité

Depuis la racine de l'outil, choisir des destinations encore inexistantes :

```bash
.venv/bin/python -B -m eclatement exporter-securise \
  exemples/groupes_chiffrement/programme \
  /private/tmp/exemple-chaine-client \
  --editeur /private/tmp/exemple-chaine-editeur \
  --module fichier1
```

Cette commande utilise **les groupes aléatoires et le chaînage**, sans option supplémentaire. Pour une application Flask, conserver `--flask`, les ressources explicites et les commandes autorisées du [guide de distribution](SECURITE_DISTRIBUTION.md).

Les autres choix restent disponibles :

| Option de fabrication | Chiffrement | Chaînage des nouveaux exports |
|---|---|---|
| Aucune option de groupe | Format 3, groupes aléatoires par composante | Actif |
| `--groupes /chemin/groupes.json` | Format 2, groupes manuels par fichier source | Actif |
| `--cle-unique` | Format 1, une clé AES unique | Actif |

Les deux options sont mutuellement exclusives. Le format JSON des groupes manuels est inchangé ; voir [GROUPES_CHIFFREMENT.md](GROUPES_CHIFFREMENT.md).

Les anciens paquets des formats 1 et 2 restent lisibles. Leur configuration signée, sans déclaration d'orchestration, conserve leur ancien moteur et leur inventaire technique. Les nouveaux paquets déclarent le contrôle dans leur description authentifiée. Le format 3 refuse une déclaration de chaînage absente ou invalide. Un lecteur ancien ne sait pas lire le format 3.

Vérification et lancement :

```bash
.venv/bin/python -B -m eclatement controler-distribution \
  /private/tmp/exemple-chaine-client \
  --verification /private/tmp/exemple-chaine-editeur/verification.pub

.venv/bin/python -B /private/tmp/exemple-chaine-client/lancer.py \
  --verification /private/tmp/exemple-chaine-editeur/verification.pub -- oui
```

Le contrôle vérifie tous les groupes et confirme `orchestration: true`, sans exécuter le métier. Cela atteste la configuration du paquet et ses contrôles statiques ; les scénarios d'exécution doivent aussi être testés. Le lancement de l'exemple affiche 12 ; avec `non`, il affiche 90.

La fabrication inscrit les secrets sur **le Mac courant**. La distribution sur un autre Mac nécessite un provisionnement distinct, toujours hors du périmètre de cet outil. Ne pas livrer le dossier éditeur ni une copie du Trousseau.

## Architecture

```mermaid
flowchart TD
    A[Sources Python de confiance] --> B[Extraction et dépendances]
    B --> C[Nombre et affectation des groupes tirés au hasard]
    C --> D[Chiffrement AES-GCM et signature Ed25519]
    D --> P[Paquet : objets chiffrés et moteur]
    D --> T[Trousseau : clés AES indépendantes]
    P --> V[Vérification de signature et intégrité]
    T --> V
    V --> M[MoteurChaine]
    G[Gestionnaire : autorisations renouvelées en mémoire] --> J[Contrôleur des jetons et piles]
    M --> J
    J --> E[Composante : entrée contrôlée puis exécution]
    E --> S[Résultat et jeton de sortie vérifiés]
    S -->|Même jeton| J
```

| Fichier | Responsabilité |
|---|---|
| `eclatement/groupes.py` | Groupes manuels historiques et nouveau tirage par composante |
| `eclatement/programme_protege.py` | Formats 1/2/3, validation des affectations et chiffrement authentifié |
| `eclatement/export_securise.py` | Export par défaut au format 3, déclaration signée et inscription des secrets |
| `eclatement/execution_chainee.py` | Instrumentation des composantes et enveloppes des appels |
| `eclatement/chainage.py` | Sessions par contexte, reçus d'entrée/sortie et continuations |
| `eclatement/orchestration.py` | Validation des jetons et de l'ordre des appels ; logique existante réutilisée |
| `eclatement/gestion_cles.py` | Renouvellement et validation des autorisations ; logique existante réutilisée |
| `eclatement/runtime_securise.py` | Choix du moteur selon la configuration authentifiée et fermeture des secrets |
| `eclatement/distribution.py` | Liste des fichiers techniques autorisés, avec compatibilité historique |
| `outils/tester_paquet_avec_tests_editeur.py` | Tests métier hors du paquet, avec le même moteur chaîné |

## Tests et limites de sécurité

```bash
.venv/bin/python -B -m unittest discover -v
.venv/bin/python -m pip check
.venv/bin/python -B outils/tester_export_chaine_natif.py
```

Le dernier outil utilise exclusivement un exemple fictif, ses propres entrées temporaires du Trousseau et des sous-processus. Il retire ses entrées en fin de test. Aucun serveur n'est démarré. Les [résultats détaillés](RESULTATS_CHAINAGE.md) couvrent aussi les tests de l'application Flask de référence sur des bases temporaires.

Les diagnostics ne contiennent ni clé ni jeton : seulement des identifiants de composantes, des phases et des compteurs. Les traces sont bornées à 256 transitions. La fermeture libère les références aux secrets sans promettre un effacement physique de toutes les copies en mémoire.

Le chiffrement protège les fichiers sans les clés ; le chaînage détecte des violations du protocole dans un lecteur de confiance. **Un propriétaire du poste qui remplace le lecteur ou observe sa mémoire peut capturer le code, les secrets ou contourner ces contrôles.** Aucun dispositif de licence, attestation matérielle, détection universelle d'intrusion ou protection absolue contre l'administrateur n'est ajouté.
