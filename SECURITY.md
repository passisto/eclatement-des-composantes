# Sécurité et modèle de confiance

## Statut

Ce projet est expérimental. Ses contrôles automatisés et essais locaux ne constituent ni une certification ni un audit indépendant de sa cryptographie ou de son moteur. La première publication couvre le code du framework, ses tests et des exemples fictifs. Elle ne contient aucun projet client ni clé permettant de déchiffrer un logiciel utilisateur.

## Menaces et limites

Le parcours strict protège les fragments Python et la description des dépendances **au repos**. Il vérifie leur authenticité avec une clé publique fournie séparément. Il contrôle les jetons d'entrée/sortie dans un moteur supposé de confiance. Il n'utilise pas de LLM.

Le code est déchiffré en mémoire pour être exécuté. Un propriétaire du poste, un administrateur, un débogueur ou un processus suffisamment privilégié peut l'observer ou contourner un moteur modifié. Un coffre de compte utilisateur n'est pas une frontière absolue entre applications du même compte. La signature interne ne remplace pas la confiance dans le lecteur, la clé publique et les mises à jour du logiciel.

Le projet ne fournit pas de bac à sable pour du Python non fiable, d'attestation matérielle, de licence commerciale complète, de Secure Enclave/TPM ni de signature système de distribution. N'exécutez que des programmes et tests de confiance, avec les droits adaptés.

Les anciens parcours en clair ou mixtes ont des propriétés différentes. Le parcours strict refuse les cas non pris en charge et ne doit pas basculer silencieusement vers des sources métier en clair. Les ressources explicitement sélectionnées (HTML, CSS, SQL, etc.) restent lisibles et doivent être revues par l'éditeur. La compatibilité Windows/Linux reste à confirmer sur de vraies machines.

## Gestion des secrets

- Ne pas ajouter de clé, jeton, mot de passe, fichier `.env`, base réelle, source client, demande ou réponse d'activation au dépôt.
- Conserver les identités éditeur et leurs clés privées hors de tout dépôt Git ; sauvegarder ces éléments par un canal privé adapté.
- Recevoir la clé publique de vérification par un canal de confiance distinct de l'application à vérifier.
- Utiliser le contrôle `python -B outils/verifier_publication.py --index` avant un commit. Son détecteur local complète une revue manuelle et ne couvre pas tous les secrets possibles.
- Si un secret réel est divulgué : le révoquer ou le renouveler auprès de son fournisseur. Le retirer d'un fichier ou de Git ne suffit pas à le rendre inutilisable.

## Signaler une vulnérabilité

Ne publiez pas d'exploit sensible, de clé ou de code client dans une issue publique. Si le dépôt affiche **Security → Report a vulnerability**, utilisez ce canal privé. À défaut, ouvrez seulement une demande de canal privé, sans détail d'exploitation ni pièce jointe sensible. Aucun délai de réponse garanti n'est annoncé pour ce projet communautaire.

Un signalement utile contient, une fois le canal privé établi : version ou commit du framework, OS et architecture, étapes minimales avec données fictives, résultat attendu/observé et impact envisagé. Ne transmettez jamais les secrets du projet affecté.

Le [guide multi-OS](docs/MULTIOS.md) décrit les coffres et l'activation ; le [guide strict](docs/SECURITE_DISTRIBUTION.md) détaille le format. [SECURITE.md](SECURITE.md) décrit le prototype historique à politique d'opérations et ne doit pas être confondu avec ce modèle actuel.
