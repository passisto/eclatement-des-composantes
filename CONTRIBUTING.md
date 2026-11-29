# Contribuer au framework

Merci de lire le [README](README.md), le [modèle de confiance](SECURITY.md) et les règles du dépôt dans [AGENTS.md](AGENTS.md).

## Installer et vérifier

Environnement actuellement testé : Python 3.15.2. Depuis la racine du dépôt :

```sh
python3.15 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -B -m unittest discover -s tests -t . -v
```

Ne recréez pas un environnement existant. Sous Windows, utilisez `py -3.15 -m venv .venv` puis `.venv\Scripts\python.exe`. Nuitka n'est nécessaire que pour construire les exécutables ; voir son environnement distinct dans [MULTIOS.md](docs/MULTIOS.md). Les tests ordinaires n'installent rien et utilisent `unittest`, fourni avec Python.

## Proposer une modification

1. Expliquer le problème et le résultat attendu ; proposer un plan court avant un changement important.
2. Créer une branche dédiée et garder les changements lisibles. Ne pas développer directement sur `main`.
3. Conserver les fonctionnalités existantes et ajouter les tests adaptés au comportement concerné.
4. Comparer les sorties, codes de retour et fichiers produits par le logiciel source et son export, avec des données fictives.
5. Documenter les limites, exécuter les vérifications puis soumettre une pull request avec un résumé et les résultats.

Le code source analysé ne doit pas être exécuté pendant l'analyse ou l'export. Ne pas présenter une analyse statique comme une certification de compatibilité. Distinguer les tests d'API simulés et les essais sur un OS réel. Les tests de coffres système et les compilations réelles sont explicites, séparés et limités à leurs propres éléments temporaires.

Une nouvelle dépendance, un commit, push, merge ou déploiement nécessite les autorisations prévues par les règles du projet. Les contributions intentionnellement proposées au projet suivent la licence [Apache 2.0](LICENSE), sauf accord écrit distinct.

## Avant chaque commit ou partage

```sh
.venv/bin/python -B outils/verifier_publication.py
git status --short --untracked-files=all
git diff --check
# Préparer uniquement les fichiers revus, puis :
.venv/bin/python -B outils/verifier_publication.py --index
git diff --cached --check
git diff --cached --stat
```

Examiner aussi les fichiers nouveaux : ils n'apparaissent pas dans un `git diff` ordinaire avant leur ajout. `.gitignore` n'agit pas sur les fichiers déjà suivis ; le contrôle de l'index est donc nécessaire. Ne forcez jamais l'ajout d'une clé ou d'un fichier privé pour contourner une exclusion. Le détecteur ne remplace pas la revue des contenus.

Le dépôt contient le framework, les tests automatisés et les exemples **entièrement fictifs** nécessaires à sa reproduction. Il exclut les bases, identités de poste, secrets, exports clients, journaux et rapports machine locaux. Les synthèses publiques restent dans `docs/`. Le dossier `publication-privee/`, ignoré, est réservé aux brouillons de communication et contrôles locaux ; il ne fait pas partie du produit.

Utilisez une adresse GitHub masquée (`users.noreply.github.com`) dans les métadonnées de commit si vous ne souhaitez pas rendre votre adresse personnelle publique. Ne joignez pas de journal contenant vos chemins personnels, variables d'environnement, comptes ou secrets à une issue.

## Priorités utiles

- Essais natifs Windows et Linux : coffres, permissions, compilation et activation.
- Programmes Python minimaux qui révèlent une différence entre la source et l'export.
- Revue des contrôles cryptographiques et de la gestion de confiance.
- Mesures reproductibles du coût de chargement et du chaînage.
- Documentation et traductions ; les portages vers d'autres langages sont des travaux distincts.

Pour une vulnérabilité, suivre [SECURITY.md](SECURITY.md), sans publier les détails sensibles dans une issue.
