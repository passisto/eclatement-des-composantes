# Éclatement des composantes Python

**Framework open source expérimental pour distribuer des applications Python avec leurs composantes métier et leurs dépendances chiffrées.** Destiné aux indépendants, petits éditeurs et équipes qui veulent étudier et améliorer la protection de leur code livré chez un client.

[English](README.en.md) · [Architecture et guide multi-OS](docs/MULTIOS.md) · [Sécurité](SECURITY.md) · [Contribuer](CONTRIBUTING.md) · [Apache 2.0](LICENSE)

Le framework est ouvert à l'inspection ; les codes métier transformés restent ceux de leurs propriétaires. La fragmentation, le chiffrement au repos et les contrôles d'intégrité augmentent les obstacles à la lecture et à la reconstruction. **Ils ne rendent pas un logiciel installé chez l'utilisateur impossible à observer ou à modifier.** Ce projet n'est pas une solution de protection certifiée ni un système complet de licence commerciale.

## Fonctionnement

1. Lire un projet contenant plusieurs fichiers Python, sans importer ni exécuter son code.
2. Diagnostiquer les incompatibilités détectables avec les OS demandés.
3. Demander un accord distinct pour chaque cible présentant des avertissements.
4. Produire une sortie séparée par OS et architecture, avec des groupes de composantes aléatoires chiffrés et une description des dépendances chiffrée séparément.
5. Construire le moteur natif sur un poste correspondant à chaque cible, avec Nuitka.
6. Activer le paquet sur le poste final, puis charger les composantes nécessaires avec contrôle des jetons d'entrée et de sortie.

Python conserve la décision de suivre les conditions, boucles et appels du programme. **Aucun LLM, service distant ni téléversement de code source n'intervient dans ces commandes.** La lecture initiale de contrôle porte sur l'ensemble des fichiers chiffrés ; le déchiffrement des corps de fonctions reste effectué selon les besoins.

```mermaid
flowchart TD
    S[Projet Python source] --> A[Analyse statique de compatibilité]
    A --> V{Avertissements validés par cible ?}
    V -->|Non| STOP[Arrêt sans sortie]
    V -->|Oui ou aucun avertissement| D[Extraction des composantes et dépendances]
    D --> C[Chiffrement des fragments et des dépendances]
    C --> P[Un paquet signé par OS et architecture]
    P --> B[Compilation du moteur sur chaque cible]
    B --> E[Application cible et fragments chiffrés]
    K[Coffre du système et clé publique externe] --> E
    E --> R[Contrôle des jetons et exécution à la demande]
```

## État des plateformes

| Cible | État vérifié avant la première publication |
|---|---|
| macOS ARM64 / Apple Silicon | Essais réels : maître, moteur compilé, activation et application Flask de démonstration |
| Windows x86-64 / ARM64 | Implémentation et tests d'API simulés ; validation native encore nécessaire |
| Linux x86-64 / ARM64 | Implémentation et tests d'API simulés ; validation native encore nécessaire |
| macOS Intel | Cible configurable ; validation native encore nécessaire |

L'analyse statique ne certifie pas la compatibilité d'un projet. Une construction et des tests métier sur chaque cible restent indispensables. Un Mac ne fabrique pas automatiquement un exécutable Windows ou Linux. Les retours et contributions sur ces environnements sont particulièrement utiles.

## Démarrage rapide : analyser sans transformer

Environnement testé : **Python 3.15.2**. Les dépendances sont fixées dans `requirements.txt`. Git est nécessaire pour cloner et contrôler le dépôt.

```sh
git clone https://github.com/passisto/eclatement-des-composantes.git
cd eclatement-des-composantes
python3.15 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -B -m eclatement --help
.venv/bin/python -B -m eclatement analyser-compatibilite exemples/multios/portable --cible macos --cible windows --cible linux
```

Sous Windows, créer l'environnement avec `py -3.15 -m venv .venv`, puis remplacer `.venv/bin/python` par `.venv\Scripts\python.exe`. Les commandes longues des guides utilisent la syntaxe macOS/Linux ; sous PowerShell, les saisir sur une ligne. L'interface de commande et les diagnostics sont en français.

## Produire un export protégé

Sur un Mac Apple Silicon, depuis la racine du dépôt, avec des emplacements de sortie **nouveaux** et un coffre système accessible :

```sh
.venv/bin/python -B -m eclatement exporter-multios exemples/multios/portable ../sortie-protegee --editeur "$HOME/.local/share/eclatement/editeur-exemple" --module main --cible macos
```

Le dossier éditeur doit rester hors du projet source et hors de tout dépôt Git. Ne pas placer les clés dans les commandes ou dans un fichier de configuration du dépôt. Ne pas utiliser un emplacement temporaire pour une identité éditeur à conserver durablement.

Le [guide multi-OS](docs/MULTIOS.md) détaille les ressources autorisées, la validation des avertissements, la compilation avec Nuitka dans un environnement de construction distinct et l'activation du poste final. Les dépendances du logiciel client doivent être examinées puis installées explicitement dans cet environnement de construction. Les imports statiques des fragments, y compris `sqlite3` et `zoneinfo`, sont explicitement embarqués dans le moteur natif.

## Protection et limites

- Chiffrement authentifié **AES-256-GCM** ; clés indépendantes par groupe et clé séparée pour les dépendances.
- Signatures **Ed25519** pour l'index et les manifestes natifs ; clé publique reçue par un canal de confiance distinct.
- Activation avec **X25519, HKDF et AES-GCM**, réponse signée, sans fichier AES en clair dans le parcours strict.
- Coffres : Trousseau macOS ; Credential Manager Windows ; Secret Service Linux avec `secret-tool` et une session D-Bus. Sans coffre disponible, le parcours strict échoue explicitement.
- Le métier reste du Python déchiffré en mémoire lors de son utilisation. Compiler le moteur ne compile pas le code métier.
- Les jetons détectent des séquences incohérentes dans le moteur de confiance ; ils ne remplacent pas les conditions du programme et n'empêchent pas un administrateur de contourner un moteur modifié.
- Aucune garantie d'équivalence pour tout Python : code dynamique, introspection, générateurs, asynchrone et certains usages de concurrence nécessitent un examen particulier. Le parcours strict refuse les cas qu'il ne sait pas traiter ; il ne les publie pas silencieusement en clair.
- Les ressources explicitement retenues, notamment HTML, CSS et SQL, restent lisibles. La signature ne rend pas un programme fiable ni inoffensif : n'exécuter que du code de confiance.
- Pas de liaison matérielle forte, de Secure Enclave/TPM, de licence commerciale complète avec expiration ni de protection absolue contre le propriétaire du poste. Developer ID/notarisation Apple et signatures système Windows/Linux ne sont pas configurés par ce lot.

Voir le [modèle de confiance](SECURITY.md) et le [détail du parcours strict](docs/SECURITE_DISTRIBUTION.md). Aucun pourcentage de résistance ni délai de rétro-ingénierie n'est revendiqué.

## Autres parcours et compatibilité historique

| Parcours | Usage et différence importante |
|---|---|
| `extraire`, `executer` | Comprendre les fragments et dépendances **en clair** |
| `transformer` | Ancien export mixte : certains modules restent entiers et peuvent rester en clair ; ne pas l'assimiler au parcours strict |
| `exporter-securise` | Export Python strict chiffré et signé avec coffre système |
| `exporter-multios`, `compiler-moteur` | Parcours strict avec sorties par cible et moteur natif |

Les fonctionnalités antérieures sont conservées. Le [guide historique](docs/GUIDE_DETAILLE.md), les [groupes explicites](docs/GROUPES_CHIFFREMENT.md), le [chaînage](docs/CHAINAGE_ET_GROUPES_ALEATOIRES.md) et le [parcours Flask en clair](docs/FLASK_ECLATE.md) restent documentés. Ne jamais publier un export historique sans revue de son contenu : le mode mixte peut copier des fichiers `.env` présents dans sa source.

## Tests et publication propre

```sh
.venv/bin/python -B -m unittest discover -s tests -t . -v
.venv/bin/python -B outils/verifier_publication.py
# Après préparation du commit : auditer les octets exacts de l'index Git.
.venv/bin/python -B outils/verifier_publication.py --index
```

Les tests utilisent des dossiers temporaires et des exemples fictifs. Les tests réels des coffres et de la compilation sont distincts et demandés explicitement. Le contrôle de publication ne communique avec aucun service externe et n'affiche pas les valeurs suspectes ; il complète une revue humaine, sans remplacer un audit spécialisé.

Les derniers résultats sont dans [VALIDATION.md](docs/VALIDATION.md). Les traces brutes, rapports machine locaux, bases, exports clients, identifiants de poste, secrets et environnements de développement ne font pas partie du dépôt public.

## Structure

```text
eclatement/       analyse, extraction, chiffrement, coffres, moteur et commandes
exemples/        programmes courts et données entièrement fictives
tests/           tests automatisés et doubles d'API, sans donnée client
outils/          contrôles de publication et validations complémentaires
docs/            architecture, guides, limites et synthèses de validation
LICENSE          licence Apache 2.0 du framework
SECURITY.md      modèle de confiance et signalement des vulnérabilités
CONTRIBUTING.md  installation, contribution et vérifications
```

## Licence et contributions

Le framework est distribué sous [Apache 2.0](LICENSE), avec ses [mentions](NOTICE). Cette licence n'impose pas la publication de vos propres codes métier. Si vous redistribuez le moteur ou du code du framework, conservez la licence et les mentions requises. Dans un export strict, fournissez-les dans le dossier de livraison **à côté de** l'application signée, pour ne pas altérer son inventaire.

Les idées d'architecture peuvent inspirer un portage vers d'autres langages ; **l'implémentation fournie traite Python uniquement**. Les contributions prioritaires concernent les essais natifs Windows/Linux, les cas Python non pris en charge, les performances et la revue de sécurité. Ne joignez jamais de source client, secret ou donnée personnelle à une issue ou une contribution.
