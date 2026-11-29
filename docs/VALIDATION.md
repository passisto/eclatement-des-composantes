# Validation avant la première publication open source

Contrôles réalisés le 29 novembre 2026 sur macOS ARM64, avec Python 3.15.2. Ce document est une synthèse ; les traces brutes restent privées et ne sont pas publiées.

| Contrôle | Résultat |
|---|---|
| Suite complète du framework | 386 tests réussis ; aucun échec ni erreur |
| Cohérence des dépendances d'exécution (`pip check`) | Aucune incohérence détectée |
| Application Flask de démonstration : source | 73/73 scénarios réussis |
| Même application : fragments chiffrés sous Python | 73/73 scénarios réussis |
| Même application : validateur privé du moteur compilé | 73/73 scénarios réussis |
| Binaire macOS effectivement livré pour cette démonstration | Activation, signatures, intégrité et commande Flask `routes` vérifiées |
| Conservation du projet de démonstration d'origine | Empreintes des 37 fichiers inchangées, y compris la base et le secret de session |
| Publication propre | Contrôle local des fichiers candidats puis de l'index Git ; inventaire local séparé |

Les 73 scénarios sont rejoués dans trois configurations : il ne s'agit pas de 219 scénarios différents. Le validateur natif privé utilise les mêmes 14 fichiers source du moteur et les mêmes fragments, mais son point d'entrée diffère du binaire livré. Le binaire livré reçoit les contrôles séparés indiqués dans le tableau. Aucun test ni projet de démonstration complet n'est embarqué dans une distribution client.

Une première compilation a révélé l'absence de SQLite : les imports contenus dans les fragments chiffrés étaient invisibles au compilateur. Le constructeur inclut désormais explicitement les imports externes statiques du job signé, y compris ceux de la bibliothèque standard (`sqlite3`, `zoneinfo`). Cinq tests de non-régression ont été ajoutés pour ce correctif, avant les tests du garde-fou de publication.

Les tests applicatifs utilisent exclusivement des bases temporaires. Aucun serveur n'est lancé par la suite ordinaire. Les essais réels de coffres créent et nettoient seulement leurs propres éléments de test, sans afficher les secrets. Les clés d'une livraison activée restent dans son coffre et ne font pas partie du dépôt du framework.

## Ce qui reste à valider

- Windows et Linux : essais natifs des coffres, permissions, compilation et activation ; les doubles d'API ne suffisent pas.
- Les autres architectures et versions d'OS, les imports dynamiques et les cas Python particuliers.
- Les performances sur des projets représentatifs et des postes plus modestes.
- Un audit indépendant du moteur, de la cryptographie et du modèle de distribution.
- Les signatures système/notarisation et les besoins commerciaux de licence ou d'attestation matérielle.

Le garde-fou local cherche des motifs connus, des noms de fichiers sensibles et certaines constantes Python ; une revue humaine complète ces contrôles. L'absence de signalement ne constitue pas une preuve universelle d'absence de secret ou de vulnérabilité. Les rapports locaux ne sont pas ajoutés à Git.
