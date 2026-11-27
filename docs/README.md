# Documentation développeur

Ce dossier s'adresse aux **développeurs** de CICADA. Les autres publics ont leur documentation sur le site d'aide (`documentation/`, servi par chaque instance sous `/aide/`) :

| Public | Où |
|---|---|
| Utilisateurs, référents, administrateurs d'organisme ou d'instance | site d'aide, onglet **Guide utilisateur** |
| Exploitants d'un serveur | site d'aide, onglet **Administration technique** ([sources](../documentation/docs/administration/index.md)) |
| Intégrateurs de l'API | site d'aide, onglet **API** ([sources](../documentation/docs/api/index.md)) |

Une information n'est écrite qu'à un seul endroit : les autres pages y renvoient.

## Pour commencer, dans l'ordre

1. [README du dépôt](../README.md) : lancer le projet en local, architecture en un schéma ;
2. [CONTRIBUTING.md](../CONTRIBUTING.md) : branches, commits, règles du code, documentation à mettre à jour ;
3. [GUIDE_DEVELOPPEUR.md](GUIDE_DEVELOPPEUR.md) : commandes du quotidien, journaux, dépannage ;
4. [architecture/backend.md](architecture/backend.md) et [architecture/frontend.md](architecture/frontend.md) : où vit chaque chose, où placer une règle ; [architecture/base-de-donnees.md](architecture/base-de-donnees.md) : schémas et tables ;
5. [FONCTIONNALITES.md](FONCTIONNALITES.md) : une fiche par fonctionnalité (règles métier, modèles, fichiers à connaître).

## Par sujet

| Je travaille sur… | Lire |
|---|---|
| l'interface : couleurs, composants, accessibilité | [DESIGN_SYSTEM.md](guides/DESIGN_SYSTEM.md), **avant tout code frontend** |
| les tests | [TESTING.md](guides/TESTING.md) |
| les droits : qui lit, écrit, saisit le suivi | [fonctionnalites/23-droits.md](fonctionnalites/23-droits.md) |
| l'import Excel d'un plan | règles : [fonctionnalites/19-exports-imports.md](fonctionnalites/19-exports-imports.md) ; structure des classeurs et évolution du format : [IMPORT_PLANS_GUIDE.md](guides/IMPORT_PLANS_GUIDE.md) |
| l'exploration et l'index de recherche | [RECHERCHE.md](guides/RECHERCHE.md) |
| la fédération en local (deux instances et le hub) | [MULTI_INSTANCE_LOCAL.md](guides/MULTI_INSTANCE_LOCAL.md), [hub/README.md](../hub/README.md) |
| le jeu d'essai | [fonctionnalites/13-seeders.md](fonctionnalites/13-seeders.md) |
| les valeurs des nomenclatures | [NOMENCLATURES_REFERENCE.md](reference/NOMENCLATURES_REFERENCE.md) |
| publier une version, la CI, l'inventaire des dépendances | [Releases](../documentation/docs/administration/releases.md) (site d'aide) |
| le paquet Debian et l'installateur | [packaging/README.md](../packaging/README.md), [packaging/TESTING.md](../packaging/TESTING.md) |

## Autres fichiers

| Fichier | Rôle |
|---|---|
| [CLAUDE.md](../CLAUDE.md) | consignes aux agents IA qui travaillent sur le dépôt |
| [PRIVACY_POLICY.md](reference/PRIVACY_POLICY.md) | politique de confidentialité ; les CGU de chaque instance se règlent dans *Administration › Paramètres* |
| [NOTICE_UTILISATEUR.md](NOTICE_UTILISATEUR.md) / `.docx` | source de l'ancienne notice Word, arrêtée au 15/10/2026 : **le site d'aide fait foi** |
| `Présentation_projet_CICADA_VF.pdf` | présentation du projet (contexte, objectifs, périmètre) |
| [TESTS.md](../TESTS.md) | liste des vérifications manuelles en attente, tenue par les commandes `/fix-issue` |
