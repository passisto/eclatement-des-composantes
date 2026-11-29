# Une clé indépendante par groupe de fichiers

Cette page décrit le regroupement **manuel** de `exporter-securise` avec l'option `--groupes`. Le mode par défaut utilise maintenant les groupes aléatoires par composante et le chaînage d'entrée/sortie ; voir [le guide intégré](CHAINAGE_ET_GROUPES_ALEATOIRES.md).

Avec le regroupement manuel, chaque fichier Python retenu appartient à un groupe ; toutes ses composantes héritent de la clé de ce groupe. Les autres parcours restent inchangés. Aucun LLM n'intervient.

## Exemple demandé

| Sources avant éclatement | Groupe | Clé réelle |
|---|---|---|
| `fichier1.py`, `fichier2.py` | K12 | Une clé aléatoire AES-256 |
| `fichier3.py` | K3 | Une autre clé aléatoire AES-256 |
| `fichier4.py`, `fichier5.py` | K45 | Une troisième clé aléatoire AES-256 |
| Description des dépendances et affectations | Séparé | Une quatrième clé aléatoire AES-256 |

**K12, K3 et K45 sont des étiquettes, jamais les valeurs des clés.** Les quatre secrets de 32 octets sont indépendants ; la clé de la description ne permet pas de calculer celles des groupes. Un nouvel export génère de nouveaux secrets.

Le fichier de configuration contient seulement les affectations :

```json
{
  "format": 1,
  "groupes": {
    "K12": ["fichier1.py", "fichier2.py"],
    "K3": ["fichier3.py"],
    "K45": ["fichier4.py", "fichier5.py"]
  }
}
```

Les chemins sont relatifs au dossier source, avec `/`. Chaque fichier Python **retenu après exclusions** doit apparaître exactement une fois. Une source absente, inconnue, exclue, dupliquée, un groupe vide ou un chemin traversant bloque l'export avant l'inscription de clés. Les motifs tels que `*.py` ne sont pas interprétés. Les noms de groupes acceptent lettres ASCII, chiffres, `_`, `-` et `.`, sur 64 caractères au maximum ; 256 groupes au maximum.

L'exemple complet est dans [`exemples/groupes_chiffrement`](../exemples/groupes_chiffrement). Sa configuration est en dehors du sous-dossier des cinq sources fictives. Ne pas déclarer ce plan privé comme ressource à livrer : l'export refuse une ressource JSON identique à la politique utilisée. Les ressources choisies restent à revoir, car aucun contrôle ne détecte tous les secrets possibles dans un contenu arbitraire.

## Utilisation

Depuis la racine de l'outil, choisir deux nouveaux dossiers dont le parent existe, hors du dépôt pour le dossier éditeur :

```bash
.venv/bin/python -B -m eclatement exporter-securise \
  exemples/groupes_chiffrement/programme \
  /private/tmp/exemple-groupes-client \
  --editeur /private/tmp/exemple-groupes-editeur \
  --module fichier1 \
  --groupes exemples/groupes_chiffrement/groupes.json
```

Cette commande inscrit quatre secrets dans le Trousseau macOS **du Mac qui fabrique le paquet**. Aucun fichier AES n'est créé. La clé privée de signature reste dans le dossier éditeur extérieur à Git. Son rapport `rapport_editeur.json` indique les étiquettes, les sources et les identifiants des entrées du Trousseau, sans leurs valeurs secrètes.

Vérifier tous les groupes sans exécuter le programme :

```bash
.venv/bin/python -B -m eclatement controler-distribution \
  /private/tmp/exemple-groupes-client \
  --verification /private/tmp/exemple-groupes-editeur/verification.pub
```

Exécuter les deux branches fictives avec le même Python et ses dépendances :

```bash
.venv/bin/python -B /private/tmp/exemple-groupes-client/lancer.py \
  --verification /private/tmp/exemple-groupes-editeur/verification.pub -- oui

.venv/bin/python -B /private/tmp/exemple-groupes-client/lancer.py \
  --verification /private/tmp/exemple-groupes-editeur/verification.pub -- non
```

Les résultats sont respectivement **12** et **90**. Pour une application Flask, garder les options `--flask`, les ressources explicites et les commandes autorisées décrites dans le [guide de distribution](SECURITE_DISTRIBUTION.md), puis ajouter `--groupes` avec tous les fichiers Python métier retenus.

## Architecture et exécution

```mermaid
flowchart TD
    S[Sources Python] --> E[Extraction des composantes]
    P[JSON des groupes sans secrets] --> V[Validation des affectations]
    E --> V
    V --> C[Chiffrement et signature]
    T[Trousseau macOS] -->|Secrets indépendants| C
    C --> D[Description chiffrée avec clé dédiée]
    C --> F[Fragments chiffrés avec clé de leur groupe]
    D --> M[Moteur après vérification de signature]
    F --> M
    T -->|Clés demandées selon les besoins| M
    M --> X[Exécution Python des composantes nécessaires]
```

Lors de la fabrication, l'outil génère les clés, les utilise pour chiffrer, puis les inscrit séparément dans le Trousseau avant publication. La description et les objets portent des identifiants aléatoires. L'index public ne donne ni les noms des groupes ni les fichiers sources. La signature Ed25519 couvre l'index et ses empreintes ; AES-GCM lie chaque objet à son paquet, son identifiant, son rôle et son groupe. Un objet déplacé ou une mauvaise clé sont refusés. Les valeurs d'initialisation AES-GCM ne sont pas réutilisées dans un paquet.

À l'ouverture, le lecteur :

1. Vérifie la signature avec une clé publique externe de confiance, avant toute demande de secret.
2. Récupère la clé de description et déchiffre le graphe des dépendances.
3. Vérifie les empreintes de tous les objets chiffrés et des fichiers attendus.
4. Demande les clés de groupe au Trousseau lorsque le moteur lit leurs composantes. Une clé déjà obtenue est gardée en mémoire pendant cette ouverture.
5. Déchiffre en mémoire et laisse Python appliquer les conditions, imports et appels du programme.

Les en-têtes Python, décorateurs, valeurs par défaut et docstrings sont dans les objets de leur groupe, pas en clair dans la description déchiffrée. Celle-ci révèle encore la **structure** : noms, types, relations, modules, sources et numéros de lignes. Elle ne doit donc pas être publiée déchiffrée.

Un import de module peut nécessiter sa clé pour créer ses fonctions ou classes, même si certains corps ne seront jamais appelés. Pour différer l'accès à un autre groupe, l'exemple utilise des imports à l'intérieur des branches. Le mécanisme ne change pas l'ordre des imports de votre programme pour économiser des clés.

Une clé de groupe absente n'empêche pas un chemin qui n'utilise pas ce groupe. Elle bloque dès qu'il devient nécessaire (`CLE_TROUSSEAU_ABSENTE`), sans repli en clair. Une mauvaise clé produit `DECHIFFREMENT_REFUSE`. Le **contrôle complet** demande toutes les clés et authentifie tous les fragments, sans exécuter le métier : il échoue même si le groupe absent serait inutilisé dans un scénario particulier.

## Fichiers responsables

| Fichier | Rôle |
|---|---|
| `eclatement/groupes.py` | Valider les affectations, créer les identifiants et les clés indépendantes |
| `eclatement/__main__.py` | Lire strictement le JSON indiqué par `--groupes` |
| `eclatement/export_securise.py` | Préparer le paquet, inscrire les clés et publier les dossiers |
| `eclatement/programme_protege.py` | Écrire/lire le format 2, isoler les en-têtes et déchiffrer selon le groupe |
| `eclatement/runtime_securise.py` | Ouvrir le paquet signé et fournir l'accès au Trousseau |
| `eclatement/execution.py` | Préparer les définitions et compiler les corps lorsqu'ils sont appelés |
| `eclatement/trousseau.py` | Accès natif au Trousseau ; API existante réutilisée sans nouvelle dépendance |

Si l'inscription ou la publication échoue, l'export tente de retirer toutes les entrées qu'il vient de créer. Il ne supprime pas les entrées préexistantes. Un échec de retrait est signalé par `NETTOYAGE_TROUSSEAU_INCOMPLET` ; un échec de nettoyage des fichiers par `NETTOYAGE_EXPORT_INCOMPLET`. Ce n'est pas une transaction résistante à un arrêt brutal du processus ou à une panne de la machine : conserver le rapport éditeur et traiter explicitement ces incidents.

## Compatibilité et limites

- Avec `--groupes`, le format 2 manuel reste inchangé. Sans option de groupe, l'export utilise maintenant le format 3 aléatoire. `--cle-unique` conserve le format 1. Les nouveaux exports activent tous le chaînage ; les anciens paquets restent lisibles sans être modifiés.
- Les clés de groupes ne sont pas dérivées d'une clé maîtresse. La compromission d'une seule clé ne donne pas les autres **par calcul cryptographique**.
- Le moteur autorisé reçoit les secrets et du code déchiffré en mémoire. Quelqu'un qui contrôle ce processus peut les capturer, et peut demander toutes les clés auxquelles ce compte a accès. Les groupes ne constituent pas des droits d'accès entre utilisateurs et ne protègent pas d'un administrateur local.
- Les clés AES de stockage ne tournent pas automatiquement et n'expirent pas. Le nouveau parcours intègre séparément le renouvellement des autorisations d'exécution ; il n'ajoute ni licence, ni révocation distante, ni provisionnement d'un autre Mac.
- Fermer le lecteur libère ses références aux clés ; Python ne garantit pas leur effacement physique en mémoire. Aucun code source déchiffré n'est écrit dans le paquet pendant l'exécution normale. L'export lui-même utilise un espace temporaire privé pour analyser les sources, puis le supprime.
- Les limites de compatibilité Python et le refus des sources non prises en charge restent ceux du parcours strict. Comparer les tests métier avant de distribuer une nouvelle application.

## Tests

```bash
.venv/bin/python -B -m unittest discover -v
.venv/bin/python -B outils/tester_groupes_natifs.py
```

La première commande utilise des coffres fictifs pour les nouveaux tests ; la seconde fabrique un paquet fictif, crée quatre entrées réelles dans le Trousseau, lance deux sous-processus, teste une clé manquante puis retire uniquement ses entrées de test. Aucun serveur n'est lancé. Voir les [résultats du lot](RESULTATS_GROUPES.md).

Références techniques : [génération des clés OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Cryptographic_Storage_Cheat_Sheet.html#key-generation) et [AES-GCM dans cryptography](https://cryptography.io/en/stable/hazmat/primitives/aead/#cryptography.hazmat.primitives.ciphers.aead.AESGCM).
