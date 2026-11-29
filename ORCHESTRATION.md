# Exécution contrôlée et renouvellement local des clés

Cette page décrit le prototype historique `executer-orchestre`, dont le périmètre synchrone est conservé. Le nouvel export strict intègre maintenant ces contrôles avec les groupes aléatoires, les générateurs et les coroutines déjà pris en charge par le moteur. Consulter [le guide du parcours intégré](docs/CHAINAGE_ET_GROUPES_ALEATOIRES.md).

## Fonctionnement

Le moteur conserve les conditions, les appels, les retours et les exceptions Python. Un gestionnaire local prépare les clés des composantes ; un contrôleur vérifie chaque entrée et chaque sortie. Tout reste dans le processus Python, avec un thread auxiliaire pour entretenir les clés. Aucun modèle ou serveur externe n'est nécessaire.

```text
Politique et dépendances du paquet signé
    → liste fermée de composantes autorisées
    → gestionnaire de clés par composante et version
    → contrôleur des appels et de la chaîne de jetons
    → moteur Python : uniquement les branches réellement parcourues
    → résultat limité aux champs approuvés
```

Une composante inconnue, une autorisation altérée ou révoquée, un jeton faux ou réutilisé et un retour dans le mauvais ordre arrêtent la session avec un code technique. Le contrôleur ne déduit pas des contrôles réussis qu'aucune intrusion n'existe.

## Paramètres retenus

Ces valeurs sont des réglages initiaux du prototype, pas une certification ou un optimum universel :

| Paramètre | Valeur |
|---|---|
| Validité pour autoriser de nouveaux appels | 1 heure |
| Renouvellement normal | Toutes les 15 minutes |
| Reprises après échec du renouvellement | 5 s, 30 s, 1 min, puis 5 min entre tentatives |
| Versions remplacées | Conservées jusqu'à expiration ; ensuite uniquement pour les retours d'appels déjà autorisés |
| Nouveaux appels | Utilisent la version courante encore valide |
| Appel commencé avant expiration | Peut terminer avec son autorisation initiale, sauf révocation |
| Limite automatique du nombre de transitions | Aucune par défaut |
| Diagnostic conservé | Les 256 dernières transitions, sans les clés ni les jetons |

Les règles figurent dans `PolitiqueCles`, dans `eclatement/gestion_cles.py`. Il n'existe pas d'option de commande permettant à une intention métier de changer ces durées ou d'élargir la liste des composantes autorisées.

Le gestionnaire renouvelle un lot complet de clés, puis l'active d'un seul coup. Un lot partiellement généré n'est jamais publié. Un échec conserve la version précédente si elle est encore utilisable ; une réussite ultérieure rétablit le rythme normal. Si aucune clé valide ne reste disponible, aucun nouvel appel n'est autorisé. Une clé expirée n'est jamais prolongée pour masquer une panne.

Le thread d'entretien est arrêté à la fermeture de la session. Les entrées de composantes vérifient aussi le besoin de renouvellement : après une veille ou un retard de l'ordonnanceur, les clés sont actualisées avant le nouvel appel. Ce mécanisme n'offre pas de garantie de temps réel sous toutes les contraintes du système ou du code natif.

## Trois mécanismes distincts

1. **Chiffrement et signature du paquet** : la clé AES protège les fragments stockés ; la signature de l'éditeur authentifie le paquet. Ces clés ne sont pas renouvelées automatiquement par ce lot.
2. **Clés d'autorisation des composantes** : chaque composante possède une clé aléatoire de 256 bits différente dans chaque version conservée. Un HMAC-SHA-256 lie l'autorisation à la composante, la session, le numéro d'entrée et les dates. Les doublons détectés pendant la création d'un lot sont refusés.
3. **Chaîne de jetons** : chaque transition consomme le jeton attendu et fournit le suivant. La clé HMAC de cette chaîne est propre à la session et conservée jusqu'à sa fermeture. Un jeton est un reçu d'étape à usage unique, pas une clé de composante valable une heure.

Les clés sont créées avec le générateur cryptographique `secrets` de Python. Aucune valeur secrète n'est écrite dans un fichier ou dans les résultats. La liste des composantes provient des métadonnées du paquet vérifié ; elle ne peut pas être étendue pendant la session. Les trois familles de clés ont des usages séparés.

Une clé de composante peut expirer pendant un long appel. Le contrôleur conserve alors uniquement l'autorisation de cet appel pour vérifier sa sortie. Cela ne permet pas d'ouvrir un nouvel appel avec l'ancienne clé. La version expirée est libérée quand ses dernières autorisations sont fermées. En régime normal, les quatre versions non expirées sont conservées ; un appel très long peut retenir une version plus ancienne jusqu'à sa fin.

Une révocation interdit aussi de terminer sous l'autorisation révoquée : la session s'arrête au contrôle suivant. Il ne s'agit pas d'une interruption forcée du CPU au milieu d'une instruction.

## Appels imbriqués et jetons

Une fonction conserve sa signature et son résultat métier. Une enveloppe interne ajoute le protocole :

```text
executer_composante(jeton_entree, composante, action)
    → SortieComposante(valeur_metier, jeton_sortie)
```

Le jeton de sortie d'une étape devient exactement le jeton d'entrée de la suivante. Une pile retient les appels en cours et leur version d'autorisation :

```text
Entrée A → étapes de A → entrée B → étapes de B → sortie B
         → reprise de A → sortie A
```

Un renouvellement pendant B ne modifie pas rétroactivement les autorisations déjà accordées à A et B. Les appels suivants prennent la version fraîche. Les tests couvrent notamment un appel A traversant plusieurs renouvellements tout en appelant B, puis la libération de l'ancienne version de A.

Les instructions des fragments sont entourées de contrôles en mémoire. Elles restent dans leur contexte Python pour préserver variables locales, captures, `return` et exceptions. Les docstrings et directives `__future__` conservent leur position. Les blocs complets restent complets : ce mode ne produit pas une nouvelle fonction autonome pour chaque instruction interne d'une boucle ou d'un `if`.

## Horloge et reprise

L'horloge locale combine l'heure système et une durée monotone : un recul ordinaire de l'heure système ne prolonge pas la validité des clés existantes. Un saut vers l'avant fait avancer les échéances ; une version fraîche peut être créée immédiatement. Les clés d'exécution restent en mémoire et une nouvelle exécution crée une nouvelle session, sans restaurer d'anciennes autorisations depuis le disque.

Cette horloge n'est pas une attestation d'heure fournie par une autorité indépendante. Un administrateur qui contrôle le programme ou ses sources de temps reste hors de la garantie du prototype.

## Démonstration et commandes

`exemples/orchestration/programme` contient A dans `principal.py`, B et C dans `traitements.py`. A appelle B pour X=true, sinon C, puis ajoute 1 après le retour :

| Entrée | Résultat |
|---|---|
| X=true | `{"branche":"B","valeur":11}` |
| X=false | `{"branche":"C","valeur":21}` |

Pour X=true, le corps de C n'est ni déchiffré ni compilé ; pour X=false, le corps de B reste chiffré. Les relais légers des deux fonctions sont néanmoins définis au chargement du module.

Depuis la racine du projet :

```bash
.venv/bin/python -B -m unittest discover -v
.venv/bin/python -B outils/evaluer_orchestration.py --rapport rapport-orchestration.json
```

L'évaluation crée des clés et un paquet fictifs dans un dossier temporaire, compare les deux branches au Python original et simule huit heures de renouvellements sans attendre. Le rapport ne contient aucun secret. Choisir un nouveau nom si le rapport existe déjà.

Un essai local historique (rapport brut exclu de la publication) mesure environ 3,7 à 6,6 ms pour l'exemple orchestré, avec 22 transitions par parcours, sur le Mac M5 disponible. La simulation de huit heures réussit 32 renouvellements et libère toutes les autorisations à la fin. Ces résultats portent sur cet exemple et ne garantissent pas la compatibilité avec tout programme.

Pour préparer et utiliser le paquet de cet exemple, choisir des noms de sortie encore inexistants. Les clés de démonstration sont créées hors du projet, comme expliqué dans [SECURITE.md](SECURITE.md) :

```bash
ECLATEMENT_CLES="$HOME/.local/share/eclatement/cles-orchestration-v1"
.venv/bin/python -B -m eclatement generer-cles "$ECLATEMENT_CLES"
mkdir -p resultats-demo
.venv/bin/python -B -m eclatement extraire exemples/orchestration/programme resultats-demo/orchestration-conception
.venv/bin/python -B -m eclatement proteger resultats-demo/orchestration-conception resultats-demo/orchestration-v1.paquet \
  --politique exemples/orchestration/politique.json \
  --cle-chiffrement "$ECLATEMENT_CLES/chiffrement.key" \
  --cle-signature "$ECLATEMENT_CLES/signature.key"
.venv/bin/python -B -m eclatement executer-orchestre resultats-demo/orchestration-v1.paquet \
  --cle-dechiffrement "$ECLATEMENT_CLES/chiffrement.key" \
  --cle-verification "$ECLATEMENT_CLES/verification.pub" \
  --intention exemples/orchestration/intention_true.json --mesures
```

Utiliser `intention_false.json` pour l'autre branche. Le résultat métier est écrit sur la sortie standard. `--mesures` ajoute uniquement les compteurs, les durées et l'état général du gestionnaire sur la sortie d'erreur. La commande exécute réellement le programme ; elle ne démarre aucun serveur.

## Limites maintenues

- Ce mode reste synchrone. Les générateurs et fonctions asynchrones identifiés sont refusés ; un contrôle supplémentaire existe à la compilation. Les programmes utilisant des threads métier, du code dynamique, l'introspection de la pile ou des extensions particulières n'ont pas de garantie générale d'équivalence.
- Une clé ou un jeton valide ne prouve pas la justesse mathématique du calcul. Ce lot n'ajoute pas de certification de sécurité, d'attestation matérielle ni de détection universelle d'intrusion.
- Un contrôle échoué mémorise un refus définitif pour la session. Il ne rend pas du code hostile inoffensif : le code signé reste de confiance et peut avoir les droits du processus.
- Un refus à la sortie n'annule pas des effets déjà produits dans un fichier, une base ou sur le réseau. Il n'existe pas de transaction générale ou de bac à sable.
- Les clés sont libérées des structures du gestionnaire à leur retrait ou à sa fermeture. Python ne permet pas ici de prouver l'effacement de toutes les copies en mémoire, du swap ou des dumps.
- Aucune licence, liaison matérielle, expiration commerciale ou révocation distante n'est ajoutée. Les règles d'autorisation locales ne résistent pas à un administrateur qui peut modifier le moteur ou sa mémoire.
