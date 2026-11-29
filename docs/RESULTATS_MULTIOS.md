> Archive des premiers essais multi-OS, avant le correctif SQLite et la préparation open source. Voir les [résultats actuels](VALIDATION.md).

# Résultats du lot multiplateforme

Essais du 29 novembre 2026 sur le Mac ARM64 de développement, avec Python 3.15.2. Nuitka 4.4 a été installé après accord dans un environnement de construction séparé et temporaire. L'environnement Python du projet et ses dépendances d'exécution sont inchangés.

| Vérification | Résultat |
|---|---|
| Suite complète de l'outil | **373 tests réussis**, 0 échec, 0 erreur ; **59 nouveaux tests** |
| Fonctionnalités précédentes | Les 314 tests antérieurs sont conservés |
| Référence Flask sur fragments chiffrés | **73 tests réussis**, 10 modules métier chargés depuis les fragments ; bases temporaires |
| Jetons de la référence | 84134 transitions contrôlées ; aucune autorisation restante |
| Compatibilité OS | Modules, gardes d'OS, chemins, commandes, imports dynamiques, dépendances et noms Windows couverts par des cas de test |
| Avertissements | Sans accord : aucun export ni clé ; avec accord ciblé : décomposition permise et avertissements conservés |
| Matrice | Trois dossiers séparés, cibles signées et clés distinctes |
| Coffres Windows/Linux | Contrats testés avec doubles d'API ; **pas de certification native de ces OS** |
| Activation | Transport chiffré/signé, refus d'un autre destinataire, mauvais secret, signature altérée, rejeu et écrasement d'une clé existante |
| Moteur natif macOS ARM64 | Compilation réelle, activation réelle, résultats 11 et 21 dans deux branches, contrôle natif réussi |
| Protocole conservé dans cet exécutable | Signature valide, intégrité valide, groupes vérifiés et orchestration active |
| Maître natif macOS ARM64 | Compilation réelle, démarrage, analyse de trois cibles et production de trois dossiers vérifiés |
| Nettoyage des essais natifs finaux | 8 identifiants nettoyés pour l'essai moteur ; 6 pour l'essai maître |
| `pip check` | Aucune incohérence dans les environnements d'exécution et de construction |

Le test moteur utilise un programme fictif temporaire. Le premier essai avait montré un refus de suppression de clés entre deux identités de programme ; les cinq entrées concernées ont été identifiées par les métadonnées de leur application créatrice, sans lire leurs secrets, puis supprimées. Le nettoyage a été corrigé et le nouvel essai s'est terminé sans clé de test restante.

Les fichiers de diagnostic ne contiennent aucune clé. Aucun serveur n'a été lancé, aucune application existante n'a été transformée de manière permanente, aucun commit ou push n'a été effectué. Le rapport machine reste local, hors du dépôt public.

## Ce qui reste à vérifier ou à développer

- Exécuter l'outil de validation sur des agents Windows et Linux réels, puis compiler et tester les applications sur ces plateformes. Les dossiers préparés ne sont pas présentés comme des exécutables natifs déjà validés.
- Vérifier sur Windows réel Credential Manager et les DACL privées ; sur Linux réel Secret Service/libsecret, la session D-Bus, le compilateur et les bibliothèques système.
- Fixer les versions minimales d'OS/distributions et architectures effectivement prises en charge. Le succès sur le Mac courant ne certifie pas toutes les versions de macOS.
- Configurer les signatures système de distribution. La signature Ed25519 de l'inventaire n'est ni Developer ID/notarisation Apple ni Authenticode Windows.
- La compilation du code métier, Secure Enclave/TPM et la licence commerciale complète ne font pas partie du périmètre validé de ce lot. Le métier reste fragmenté, chiffré au repos et lisible en mémoire pendant son exécution autorisée.

Les prototypes natifs vérifient la faisabilité de cette architecture ; ils ne constituent pas une livraison commerciale certifiée. Le [guide multiplateforme](MULTIOS.md) fournit les commandes, le schéma et les limites.
