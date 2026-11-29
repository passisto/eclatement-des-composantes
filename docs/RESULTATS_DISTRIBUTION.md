# Résultats du lot de distribution chiffrée

Ces résultats décrivent le lot initial au **format 1 à clé unique**, avant l’ajout des groupes. Les résultats du nouveau lot sont dans [RESULTATS_GROUPES.md](RESULTATS_GROUPES.md).

Validation réalisée sur le Mac de développement, avec Python 3.15.2 et les dépendances existantes. Aucun serveur n’a été démarré et aucun nouveau paquet permanent d’une application existante n’a été livré.

| Contrôle | Résultat |
|---|---|
| Suite complète de l’outil | **236 tests réussis**, aucun échec ni erreur ; dont 30 nouveaux tests |
| Référence fonctionnelle sur stockage chiffré | **73 tests réussis**, aucun échec ni erreur ; bases temporaires |
| Code de la référence distribué dans le test | 10 modules métier, 331 composantes chiffrées ; tests gardés hors du paquet |
| Trousseau macOS réel | Ajout, lecture, refus d’écrasement et suppression d’un seul élément de test réussis |
| Commande `exporter-securise` réelle | Fabrication d’un programme fictif temporaire réussie |
| Lanceur dans un autre processus | Résultat correct et contrôle de signature réussis |
| Retrait de la clé | Lancement refusé ; clé de test supprimée |
| Lecture des fichiers livrés | Aucun marqueur métier fictif ni fragment en clair détecté |
| Instrumentation d’une exécution autorisée | **Capture du code déchiffré réussie**, limite attendue |
| Lecture complète avec autorisation | **10 fragments sur 10 accessibles**, y compris ceux non appelés |

La mesure fictive a observé 6 lectures de fragments pendant l’exécution instrumentée, pour 530 octets de texte. Ces nombres décrivent cet exemple, pas une estimation de résistance à un attaquant. Les temps observés figurent dans le JSON et ne doivent pas être présentés comme un « temps pour casser » le logiciel.

Les clés natives de test ont été supprimées ; aucun élément préexistant du Trousseau n’a été consulté. Les rapports ne contiennent ni clé ni code capturé. Les fournisseurs de clés en mémoire sont réservés aux tests et ne sont pas distribués.

Le stockage chiffré protège les fichiers sans la clé. Le lecteur, l’interpréteur et le processus autorisés restent des points d’observation du code en mémoire. Les résultats ne démontrent aucune protection contre l’administrateur du poste, une modification du moteur ou une imitation fonctionnelle du logiciel.

Le contrôle de structure de la distribution ne prouve pas l’absence de secrets dans une ressource arbitraire explicitement choisie par l’éditeur. Les ressources restent à examiner. Les signatures supposent une référence publique fiable et un lecteur de confiance.

Le rapport machine reste local, hors du dépôt public ; cette synthèse en décrit les résultats utiles. Les commandes de reproduction et le périmètre sont décrits dans [SECURITE_DISTRIBUTION.md](SECURITE_DISTRIBUTION.md).
