# 6.4. Gérer les modules

<p class="lead">À quoi sert un module ?</p>

Un module est une partie de l'application qui s'ouvre par une tuile de la page d'accueil (« Mes plans de gestion », « Mes sites », modules externes installés…).

- En mode **Ouvert à tous**, les données du module sont directement accessibles à tous les utilisateurs connectés sans demande préalable.
- En mode **Accès sur demande**, pour tout **module externe Docker**, la tuile reste visible sur la page d'accueil de tous les utilisateurs mais les droits internes au module sont contrôlés par ressource ou par rôle (par exemple, dans *Zonages réglementaires*, la consultation reste ouverte à tous tandis que l'édition est contrôlée par rôle réglementaire par site ou organisme gestionnaire) : l'utilisateur ouvre le module et demande l'accès aux ressources ou rôles dont il a besoin, sur le même principe que pour les plans de gestion.

La page « **Gestion des accès aux modules** » (entrée « Accès modules » du menu de l'espace d'administration) sert à installer/piloter les modules externes, basculer entre **Ouvert à tous** et **Accès sur demande**, et gérer les accès. Elle est réservée au super administrateur.

!!! tip "Pourquoi un encadré « Fonctionnalité en cours de développement » ?"
    La gestion des accès aux modules en est à ses débuts et ne couvre pas encore tous les cas d'usage. L'encadré le rappelle en haut de la page.

## 6.4.1. Comment un utilisateur demande l'accès

- **Pour un module externe Docker en mode « Accès sur demande »** : l'utilisateur clique sur la tuile du module depuis la page d'accueil, puis clique sur « **Demander l'accès** » face à la ressource souhaitée (texte, jeu de données, etc.). Une fenêtre CICADA s'ouvre pour saisir un motif facultatif et soumettre la demande. Celle-ci apparaît aussitôt dans « **Mes demandes** » ([§ 3.3.4](../utilisateur/notice/en-tete.md#334-mes-demandes-daccès)).
- **Pour un module natif sur demande** (si activé) : la section « Demander l'accès à d'autres modules » dans « **Mes demandes** » permet d'effectuer la demande.

## 6.4.2. Traiter les demandes

Les demandes d'accès apparaissent dans **Administration › Validations** ainsi que dans la section « **Demandes en attente** » de cette page, avec le demandeur, le module et la ressource demandée, la date et la justification.

- « **Valider** » accorde immédiatement l'accès à la ressource (ou au module) ;
- « **Rejeter** » refuse la demande. Le demandeur la voit refusée dans « Mes demandes ».

## 6.4.3. Accorder ou retirer un accès directement

La section « **Modules disponibles** » présente les modules sur demande, avec le nombre d'utilisateurs qui y ont accès. Quand aucun module n'est sur demande, la page l'indique : « Aucun module ne nécessite de demande d'accès ».

1. Cliquez sur « **Gérer les accès** » sous le module.
2. Pour accorder l'accès, recherchez l'utilisateur (nom, prénom ou email), puis cliquez sur « **Donner l'accès** ». Un utilisateur qui a déjà accès porte la mention « A déjà accès », une demande en cours la mention « Demande en cours ».
3. Pour retirer l'accès, cliquez sur l'icône « Retirer l'accès » en face de son nom, dans la liste « Utilisateurs avec accès ».

## 6.4.4. Installer, mettre à jour ou désinstaller un module externe

L'onglet « **Installer un module** » propose trois provenances pour ajouter un module autonome à la page d'accueil de CICADA :

1. **Catalogue officiel** *(onglet par défaut)* : liste les modules référencés sur le [catalogue public CICADA](https://rnf-si.github.io/cicada-catalogue-modules/).
   - Cliquez sur « **Télécharger et installer** » : CICADA télécharge l'image, configure automatiquement le module depuis ses métadonnées OCI et démarre son conteneur.
   - Si une nouvelle version est disponible pour un module déjà installé, le bouton « **Mettre à jour** » apparaît directement sur sa carte (les données PostgreSQL et les accès sont conservés).
   - Si un module du catalogue est publié par une autre organisation partenaire (badge *Externe*), un clic sur « **Autoriser l'organisation et installer** » vous demande confirmation avant d'ajouter cette organisation à votre liste de confiance et de lancer l'installation.
2. **Image locale** *(environnements hors-ligne ou développement)* : après avoir chargé une archive `.tar.gz` téléchargée depuis le catalogue public (`docker load -i <archive>.tar.gz`), sélectionnez l'image détectée dans « **Images CICADA détectées localement** » (ou inspectez sa référence), puis cliquez sur « **Installer le module** ».
3. **Registre personnalisé / URL** : permet de télécharger un module hébergé sur un registre Docker d'une organisation autorisée (avec ou sans préfixe `https://`).

Depuis le tableau « **Modules installés** », cliquez sur « **Ouvrir** », « **Démarrer** », « **Arrêter** », « **Mettre à jour** », « **Journaux** » ou « **Désinstaller** ».

### Gérer les organisations autorisées

Le bouton « **Organisations autorisées** » (en haut à droite de la page, à côté d'« **Actualiser** ») permet au super administrateur d'ajouter ou retirer une organisation partenaire (par exemple un simple nom d'organisation GitHub ou l'adresse d'un registre privé `domaine.tld/organisation/`) sans modifier la configuration serveur.

- Par défaut, `ghcr.io/rnf-si/` est autorisée et ne peut pas être retirée.
- Par sécurité, les jokers (`*`), les registres entiers sans organisation et les adresses locales/IP privées sont toujours refusés.
- Un hébergeur peut verrouiller cette liste côté serveur via `CICADA_LOCK_MODULE_REGISTRIES=true`.

!!! info "Prérequis d'exploitation en production et effet de « Désinstaller »"
    - **Production** : l'instance doit disposer d'une origine dédiée même-site pour les modules (`CICADA_MODULES_ORIGIN`, ex. `https://modules.<domaine>` ou second port HTTPS `https://<domaine>:8443`), ou activer explicitement le mode même-origine (`CICADA_ALLOW_SAME_ORIGIN_MODULES=true`, réservé aux déploiements sans accès DNS ni proxy et aux modules de confiance uniquement), du service d'isolation `cicada-module-agent` et d'images exécutées sous un utilisateur **non-root**.
    - **Désinstaller** arrête et supprime le conteneur et le réseau isolé du module. Par défaut, son rôle PostgreSQL est verrouillé (`NOLOGIN`) tout en **conservant** son schéma de base de données (`mod_<code>`) en cas de réinstallation ultérieure. Si vous souhaitez repartir à zéro, cochez l'option « **Supprimer également la base de données du module** » dans la fenêtre de confirmation (action irréversible).

!!! note "Vous souhaitez développer ou proposer un module externe ?"
    La procédure complète de création et de référencement au catalogue d'un module Docker (labels OCI, base PostgreSQL cloisonnée, pont lecture seule, contrôle d'accès par ressource, contraintes d'iframe et mise en production) est détaillée dans la partie Développement : [Créer un module externe (Docker)](../developpement/creer-module.md).
