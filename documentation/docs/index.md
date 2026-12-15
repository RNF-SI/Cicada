---
title: Accueil
hide:
  - navigation
---

# Documentation CICADA

## Contexte et consignes de lecture

CICADA est un outil numérique **open source** destiné à accompagner, entre autres, les gestionnaires d'aires protégées dans la **saisie et le suivi de leurs plans de gestion** selon la méthodologie **CT88**.

<figure markdown="span" class="figure--medium">
![Page d'accueil de CICADA - instance de RNF](assets/figures/fig01.webp){ loading=lazy }
<figcaption>Figure 1 : Page d'accueil de CICADA - instance de RNF</figcaption>
</figure>

Développé par **Réserves Naturelles de France (RNF)** et la **Fédération des Conservatoires d'espaces naturels (FCEN)**, en partenariat avec la Ligue pour la protection des oiseaux (LPO), PatriNat et l'Office français de la biodiversité (OFB) dans le cadre du programme européen **LIFE Biodiv'France**, CICADA vise à structurer le travail des gestionnaires tout en facilitant la remontée et la valorisation des données à l'échelle des réseaux.

À ce jour, l'outil permet la saisie, le suivi et l'exploration des plans de gestion. Le module « Zonages réglementaires » sera développé en 2027. D'autres modules pourront aussi voir le jour ultérieurement, au gré des besoins et moyens disponibles.

Cette documentation rassemble quatre ensembles. La **barre de recherche** en haut de page permet de retrouver directement une fonctionnalité, quel que soit l'ensemble où elle est décrite.

<div class="tiles">

<a href="utilisateur/" class="tile--green">
<strong>Guide utilisateur</strong>
La notice d'utilisation de CICADA : connexion, sites, plans de gestion, saisie, suivi, exploration des données et administration. Quatre notices selon votre profil (ci-dessous).
</a>

<a href="administration/" class="tile--yellow">
<strong>Administration technique</strong>
Installer, mettre à jour et exploiter une instance CICADA : paquet Debian (l'application tourne dans des conteneurs Docker), serveur Apache, hub d'exploration fédérée.
</a>

<a href="developpement/" class="tile--terra">
<strong>Développement</strong>
Créer un module externe Docker, comprendre l'architecture et contribuer au développement de CICADA.
</a>

<a href="api/" class="tile--salmon">
<strong>API</strong>
Authentification, permissions, API publique des métadonnées des plans et référence complète des endpoints REST.
</a>

</div>

## Je veux…

| Je veux… | Où lire |
|----------|---------|
| me connecter, retrouver mon mot de passe | [Se connecter](utilisateur/notice/se-connecter.md) |
| suivre mes demandes d'accès et mes notifications | [L'en-tête : notification, menu et profil](utilisateur/notice/en-tete.md) |
| trouver un site, y demander l'accès ou le créer | [Rejoindre ou créer un nouveau site](utilisateur/notice/rejoindre-creer-site.md) |
| consulter un plan ou y demander l'accès | [Consulter les plans de gestion](utilisateur/notice/consulter-plans.md), [Comprendre la structure d'un plan](utilisateur/notice/structure-plan.md) |
| chercher ce que font d'autres gestionnaires | [Explorer les données](utilisateur/notice/exploration.md) |
| comprendre un terme (OLT, Prévu PG, ventilation…) | [Glossaire](glossaire.md) |
| créer un plan de gestion | [Créer un plan](referent/creer-plan.md) |
| importer un plan depuis Excel | [Importer un plan](referent/parametrage.md#432-importer-un-plan-depuis-un-fichier-excel) |
| saisir les enjeux, objectifs, indicateurs et actions | [Les enjeux](referent/enjeux.md), [Les indicateurs](referent/indicateurs-metriques.md), [Les actions de gestion](referent/actions.md) |
| donner accès au plan à un collègue ou à un bureau d'études | [Gérer les utilisateurs du plan](referent/utilisateurs-plan.md) |
| rédiger un plan pour le compte d'un gestionnaire (bureau d'études) | [Rédiger un plan en tant que rédacteur externe](referent/redacteur-externe.md) |
| valider, prolonger, réviser ou terminer un plan | [Le cycle de vie d'un plan](referent/cycle-de-vie.md) |
| saisir le réalisé d'une année | [Le suivi des actions](referent/suivi.md#492-le-suivi-des-actions-de-gestion) |
| ajuster la planification de l'année | [La planification annuelle](referent/suivi.md#494-lajustement-de-la-planification-annuelle) |
| retrouver le suivi après une nouvelle version | [Le suivi d'une version à l'autre](referent/suivi.md#495-le-suivi-dune-version-à-lautre) |
| télécharger le plan, les fiches, le budget | [Les exports](referent/exports.md) |
| gérer les comptes et les sites de mon organisme | [Gérer les utilisateurs](admin-organisme/utilisateurs.md), [Gérer les sites](admin-organisme/sites.md) |
| valider, terminer ou supprimer les plans de mon organisme | [Gérer les plans de gestion](admin-organisme/plans.md) |
| paramétrer mon instance, partager avec l'exploration nationale | [Paramètres de l'instance](admin-instance/parametres.md) |
| mettre à jour l'application depuis l'administration | [Mettre à jour l'application](admin-instance/mise-a-jour.md) |
| passer à une nouvelle version de Gestref ou d'un autre référentiel | [Changer de version d'un référentiel](admin-instance/referentiels.md) |
| ajouter au plan un champ propre à ma structure | [Champs additionnels](admin-instance/champs-additionnels.md) |
| gérer ou installer un module externe (Docker) | [Gérer les modules](admin-instance/modules.md) |
| créer un module externe (Docker) | [Créer un module externe (Docker)](developpement/creer-module.md) |
| installer CICADA sur un serveur, sauvegarder, revenir en arrière | [Installation](administration/installation.md), [Mettre à jour](administration/installation.md#6-mettre-à-jour), [Sauvegarder et restaurer](administration/installation.md#7-sauvegarder-et-restaurer) |
| brancher une application sur CICADA | [API : prise en main](api/prise-en-main.md), [API publique des métadonnées](api/api-publique-plans.md) |
| développer sur CICADA | [Développement](developpement/index.md), et le dépôt GitHub (`README.md`, `CONTRIBUTING.md`) |

## Les différents rôles et profils

Le guide utilisateur rassemble quatre notices. Chacune s'adresse à un profil d'utilisateur différent. Les profils sont cumulatifs : un administrateur peut faire tout ce que fait un utilisateur simple, en plus des fonctions propres à son rôle.

| Profil | À qui s'adresse la notice | Où lire |
|--------|---------------------------|---------|
| **Utilisateur** | Toute personne disposant d'un compte CICADA | [Notice Utilisateur](utilisateur/notice/index.md) |
| **Référent de plan de gestion** | Personne(s) chargée(s) de saisir et suivre un plan (référent(s) du plan) | [Notice Référent d'un plan de gestion](referent/index.md) |
| **Administrateur d'organisme** | Responsable d'un organisme gestionnaire (CEN, RNF, Parc…) | [Notice Administrateur d'organisme](admin-organisme/index.md) |
| **Administrateur d'une instance** | Super administrateur : pilote l'ensemble de l'outil sur son instance déployée | [Notice Administrateur d'une instance](admin-instance/index.md) et [Administration technique](administration/index.md) |

!!! tip "Il existe deux profils intermédiaires :"

    - **Le rédacteur général :** il peut consulter et modifier tous les plans de gestion et tous les sites de son instance. Il utilise donc les notices [Utilisateur](utilisateur/notice/index.md), [Référent](referent/index.md) et [Administrateur d'organisme](admin-organisme/index.md). Ce rôle n'est attribuable que par le super administrateur.
    - **Le rédacteur externe :** il peut saisir et modifier un plan de gestion sur lequel il a des droits (mais n'a pas accès aux suivis). Ce profil permet à des personnes externes à l'organisme gestionnaire, de rédiger un plan (ex : prestataire). Ce rôle est attribuable par l'administrateur de l'instance ou par un référent du plan concerné.

**Les fonctions de base** (se connecter, gérer son profil, recevoir des notifications, consulter sites et plans, demander un accès) **ne sont décrites qu'une seule fois, dans la [Notice Utilisateur](utilisateur/notice/index.md)**. Les notices suivantes y renvoient et ne détaillent que ce qui est propre à chaque rôle d'administration.

Les développeurs et les intégrateurs (modules externes Docker, contributions à CICADA, application documentaire tierce, connexion GeoNature, scripts) trouveront leur compte dans les parties [Développement](developpement/index.md) et [API](api/index.md) ; l'installation et l'exploitation d'une instance sont décrites dans l'[Administration technique](administration/index.md).
