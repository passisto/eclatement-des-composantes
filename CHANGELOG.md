# Historique des publications

## 0.1.0 — première publication open source expérimentale

- Décomposition de projets Python comportant plusieurs modules, avec chargement à la demande des composantes prises en charge.
- Parcours strict : fragments et dépendances chiffrés, groupes aléatoires ou explicites, signatures et coffres système.
- Contrôle des jetons d'entrée/sortie et conservation des parcours historiques.
- Analyse macOS/Windows/Linux, validation des avertissements par cible et une sortie distincte par OS/architecture.
- Construction du moteur et du maître avec Nuitka sur une cible correspondante ; activation chiffrée et signée.
- Inclusion explicite des imports cachés dans les fragments lors de la construction native, notamment SQLite et zoneinfo.
- Documentation française et présentation anglaise, licence Apache 2.0, politique de sécurité, contribution et garde-fou de publication sans dépendance supplémentaire.

La validation native réalisée concerne macOS ARM64. Windows/Linux ne sont pas annoncés comme validés nativement. Aucune protection absolue contre un administrateur local, aucune licence commerciale complète ni signature système de distribution n'est fournie. Voir [les résultats de validation](docs/VALIDATION.md).
