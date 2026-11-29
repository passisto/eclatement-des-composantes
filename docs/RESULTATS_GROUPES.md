# Résultats : clés indépendantes par groupes

Résultats archivés du lot au format 2, avant intégration du chaînage. Le lot suivant est présenté dans [RESULTATS_CHAINAGE.md](RESULTATS_CHAINAGE.md).

Validation du format `eclatement-programme-2` sur le Mac de développement, avec le Python 3.15.2 de l’environnement existant. Aucune dépendance installée, aucun serveur démarré, aucun nouvel export permanent d’une application existante.

| Vérification | Résultat |
|---|---|
| Suite complète de l’outil | **282 tests réussis**, 0 échec, 0 erreur ; dont **46 nouveaux tests** |
| Compatibilité avec le format 1 à clé unique | Vérifiée par les tests anciens et nouveaux |
| Affectation des cinq sources fictives à K12/K3/K45 | Vérifiée ; doublons, oublis, sources inconnues et chemins invalides refusés |
| Secrets indépendants | 3 clés de groupes et 1 clé de description distinctes, de 32 octets chacune |
| Isolation cryptographique | K12 ne déchiffre ni K3 ni K45 ; la clé de description ne déchiffre pas les fragments |
| En-têtes Python, valeurs par défaut et docstrings | Absents du graphe seul ; protégés par les clés de groupes |
| Classes, fonctions imbriquées, décorateurs, générateurs, appels concurrents | Scénarios de régression réussis avec le format 2 |
| Contrôle complet | Authentifie tous les groupes sans exécuter le métier ; une clé absente le fait refuser |
| Échecs d’inscription ou de publication | Retrait des entrées créées testé ; échec de nettoyage signalé |
| Trousseau macOS réel et lanceur autonome | Fabrication via CLI puis deux branches en sous-processus : 12 et 90 |
| Retrait de K3 pendant le test natif | Branche utilisant K45 fonctionnelle ; branche utilisant K3 et contrôle complet refusés |
| Nettoyage du test natif | **4 entrées de test nettoyées** ; aucune consultation d’entrée préexistante |
| Application Flask de référence | **73 tests réussis**, 0 échec, 0 erreur ; 10 modules métier chargés depuis le paquet chiffré réparti en 3 groupes |
| Bases SQLite des tests Flask | Temporaires ; aucune donnée locale réelle utilisée |
| `pip check` | Aucune incohérence de dépendances |

Le test Flask utilise un paquet temporaire, un coffre fictif en mémoire et les tests éditeur gardés hors du paquet. Il ne constitue pas une nouvelle livraison de l’application. Les tests du Trousseau réel portent uniquement sur les cinq fichiers fictifs fournis avec l’outil.

La capture pendant une exécution autorisée **reste possible et a été vérifiée par un test**. Le découpage par clés limite ce qu’une clé isolée déchiffre ; il n’empêche pas un processus autorisé de demander toutes les clés disponibles ou d’observer le code en mémoire. Aucune protection absolue contre le propriétaire du Mac n’est revendiquée.

Les résultats du lot antérieur à clé unique restent archivés dans [RESULTATS_DISTRIBUTION.md](RESULTATS_DISTRIBUTION.md). Le bilan machine de ce lot reste local, hors du dépôt public. Pour les commandes de reproduction, le schéma et les limites : [GROUPES_CHIFFREMENT.md](GROUPES_CHIFFREMENT.md).
