# Exécuter une application Flask depuis les fragments

Ce parcours s'applique à une extraction **en clair**. Il permet de garder le moteur actif pendant les requêtes et les commandes Flask, avec les fichiers HTML, CSS et SQL à leurs emplacements habituels. Il a été vérifié sur l'application de réservation : 17 modules et 804 composantes, sans recréer les fichiers source Python complets.

## Ce qui a été corrigé

Flask utilise le nom et l'origine de son module pour retrouver ses ressources et son dossier `instance/`. Le chargeur précédent ne renseignait pas l'origine et plaçait `__file__` sous les fragments : la création de l'application échouait.

Le moteur fournit maintenant `get_filename`, une origine de module cohérente et un accès aux ressources par `importlib.resources`, `pkgutil` et `__file__`. Le chemin logique d'un module correspond à son emplacement original dans l'export, même si son fichier `.py` complet n'existe pas sur disque.

Le contexte `with moteur.activer():` garde le chargeur et les modules disponibles pendant toute la durée des callbacks. Il doit entourer aussi les appels du client de test ou du serveur, pas seulement la création de l'application. Le cache de compilation est protégé par un verrou ; le code métier s'exécute hors de ce verrou.

## Préparer les lanceurs

Depuis la racine de l'outil :

```bash
.venv/bin/python -B outils/preparer_application_flask.py \
  /chemin/extraction --module reservations
```

Le dossier doit déjà contenir `dependances.json`, les fragments et les ressources copiées. Le script ajoute uniquement :

- `_moteur_eclate/` : copie autonome du moteur et de la description des dépendances ;
- `lancer_application.py` : commandes Flask exécutées dans un contexte actif ;
- `tester_application.py` : tests chargés depuis les modules `tests.test_` du JSON.

Aucun fichier existant n'est remplacé ; aucun serveur n'est démarré. Flask et les dépendances de l'application doivent être disponibles dans le Python utilisé. Le moteur de ce parcours ne demande que la bibliothèque standard et n'utilise pas `cryptography`.

## Utiliser l'application préparée

Depuis le dossier éclaté :

```bash
.venv/bin/python -B tester_application.py
.venv/bin/python -B lancer_application.py --help
.venv/bin/python -B lancer_application.py routes
.venv/bin/python -B lancer_application.py run --host 127.0.0.1 --port 5002 --no-reload
```

Ces commandes supposent qu'un environnement propre à l'application a été préparé avec ses dépendances. Pour créer un administrateur si nécessaire : `lancer_application.py create-admin`. La commande `init-db` reste disponible, sans suppression des données existantes. Il n'est pas nécessaire de relancer l'initialisation pour tester.

`tester_application.py --rapport /chemin/nouveau-bilan.json` peut écrire un bilan de tests. Il refuse un nom de fichier déjà existant. Le bilan contient des nombres et les chemins logiques des modules, sans mot de passe ni contenu de réservation.

## Garanties vérifiées

Les tests de l'application sont eux-mêmes lus depuis leurs fragments. Le testeur vérifie que tous les modules métier et de test initialisés portent le moteur courant et proviennent du dossier éclaté. Les bases des tests restent temporaires. Le projet original n'est pas nécessaire pour les imports métier, seulement les dépendances installées dans un environnement Python compatible.

Les fonctions sont compilées au premier appel. Le moteur garde le code compilé en mémoire, avec des contextes de fermeture distincts pour chaque appel. Les conditions restent exécutées par Python. Les fichiers `reservations/auth.py`, etc., ne sont pas reconstitués sur disque.

Un seul contexte d'export peut être actif par processus. Plusieurs threads de cette application peuvent appeler les fonctions ; fermer le contexte uniquement après la fin de ces appels. Le lancement Flask garde le contexte ouvert pendant la commande. Le rechargement automatique et les déploiements WSGI externes ne font pas partie de la validation ; utiliser `--no-reload` pour le lancement local décrit ici.

## Périmètre de sécurité

Les contrôles de connexion, de session, de droits et CSRF appartiennent toujours au code de l'application et sont couverts par ses tests. Ce parcours **n'active pas** le chiffrement ni les autorisations temporaires de `MoteurOrchestre`. Les fragments et le JSON restent lisibles et doivent être de confiance.

Le mode mixte protégé `transformer` conserve sa règle prudente pour les frameworks et la concurrence. Cette correction ne prétend pas lever les limites de son orchestration, ni rendre tout projet Flask ou toute extension compatible. Introspection, débogueurs, numéros de ligne et sérialisation de fonctions peuvent différer. Aucun nouveau niveau de protection contre un administrateur local n'est revendiqué.

Les protocoles de chargement suivent la documentation officielle de [Python importlib](https://docs.python.org/3/library/importlib.html) et le fonctionnement des ressources de [Flask](https://flask.palletsprojects.com/en/stable/api/#flask.Flask).
