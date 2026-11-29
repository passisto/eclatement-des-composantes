# Résultats du lot : chaînage intégré et groupes aléatoires

Ce bilan archive le lot précédent. Le nouveau lot est décrit dans [RESULTATS_MULTIOS.md](RESULTATS_MULTIOS.md).

Validation du 29 novembre 2026 sur le Mac de développement, avec le Python 3.15.2 de l'environnement existant. Aucun serveur démarré, aucune nouvelle dépendance et aucun export permanent d'une application existante.

| Vérification | Résultat |
|---|---|
| Suite complète de l'outil | **314 tests réussis**, 0 échec, 0 erreur ; dont **32 nouveaux tests** |
| Chaînage exact | Le jeton de sortie est le même objet transmis à la transition suivante de son contexte ; vérification pendant une exécution réelle |
| Refus de protocole | Jetons falsifiés, rejoués, d'un autre contexte et reçus de sortie altérés refusés |
| Ordre Python | Appels imbriqués, récursion et conditions conservés ; corps de la branche inutilisée non compilé |
| Générateurs et coroutines | Entrelacement, send, throw, close, retour final, changement de thread, await et annulation testés |
| Compatibilité métier | Classes, fermetures, décorateurs, exceptions, docstrings et directives future testés |
| Renouvellement | Simulation d'un appel traversant l'expiration d'une ancienne clé ; retour autorisé et références libérées |
| Groupes | Bornes 1 et N/256, permutation, couverture complète et absence de groupe vide vérifiées |
| Formats historiques | Ancien paquet sans déclaration d'orchestration lisible et contrôlable ; formats 1 et 2 toujours disponibles à la fabrication |
| Référence Flask | **73 tests réussis**, 0 échec, 0 erreur ; 10 modules métier chargés depuis les fragments chiffrés |
| Chaînage de cette référence | **84134 transitions**, 3 contextes créés, aucune autorisation restante en fin de tests |
| Répartition de cette référence | 33 groupes, plus une clé de description ; secrets exclusivement dans un coffre fictif en mémoire |
| Trousseau réel, exemple fictif | Export CLI au format 3 puis résultats 12 et 90 dans deux sous-processus ; contrôle autonome réussi |
| Clés natives de cet essai | 10 groupes et une clé de description ; **11 entrées temporaires nettoyées** |
| Cohérence des dépendances (`pip check`) | Aucune incohérence |
| Groupe requis absent | Lancement refusé sans repli en clair |

Les nombres de groupes ci-dessus décrivent les tirages de ces essais ; ils peuvent changer à la reproduction. Les transitions de la référence comprennent le code métier **et les tests éditeur**, exécutés par le même moteur. Les tests restent hors du paquet ; leurs bases et le paquet sont temporaires. Aucun élément préexistant du Trousseau n'est consulté par le test natif.

Les 282 tests antérieurs restent présents. Les tests qui vérifient précisément l'ancien format à clé unique demandent maintenant explicitement ce mode ; les nouveaux tests exercent le mode aléatoire par défaut. Les fonctionnalités d'extraction, transformation mixte, chiffrement manuel et orchestration historique restent couvertes.

Ces résultats valident les scénarios testés, pas tout Python ni une résistance à un administrateur local. Un processus autorisé peut toujours observer le code et ses secrets. La vérification des jetons n'annule pas les effets métier déjà produits.

Le [guide intégré](CHAINAGE_ET_GROUPES_ALEATOIRES.md) présente les commandes, l'architecture, le rôle des fichiers et les limites. Le bilan machine reste local et n’est pas distribué ; cette synthèse conserve les résultats utiles sans secret ni jeton.
