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

## 6.4.4. Installer un module externe (image Docker)

La section « **Modules externes** » permet d'installer un module autonome empaqueté dans une image Docker locale et de l'intégrer directement à la page d'accueil de CICADA.

1. Vérifiez que le badge « **Docker actif** » s'affiche en haut de la section.
2. Dans « **Images CICADA détectées localement** », cliquez sur « **Sélectionner** » sur une image reconnue, ou saisissez une « **Référence de l'image Docker** » puis cliquez sur « **Inspecter l'image** » pour préremplir les champs.
3. Ajustez si besoin le nom, la couleur de tuile ou l'option « **Accès sur demande** », puis cliquez sur « **Installer le module** ».
4. Le module apparaît dans « **Modules installés** » et sa tuile s'affiche sur la page d'accueil. Depuis le tableau, cliquez sur « **Ouvrir** », « **Démarrer** », « **Arrêter** », « **Mettre à jour** », « **Journaux** » ou « **Désinstaller** ».

!!! info "Prérequis d'exploitation en production et effet de « Désinstaller »"
    - **Production** : l'instance doit disposer d'une origine dédiée même-site pour les modules (`CICADA_MODULES_ORIGIN`, ex. `https://modules.<domaine>` ou second port HTTPS `https://<domaine>:8443`), ou activer explicitement le mode même-origine (`CICADA_ALLOW_SAME_ORIGIN_MODULES=true`, réservé aux déploiements sans accès DNS ni proxy et aux modules de confiance uniquement), du service d'isolation `cicada-module-agent` et d'images publiées sur un registre autorisé (`CICADA_ALLOWED_MODULE_REGISTRIES`) exécutées sous un utilisateur **non-root**.
    - **Désinstaller** supprime le conteneur et le réseau isolé du module puis verrouille son rôle PostgreSQL (`NOLOGIN`), tout en **préservant** le schéma de base de données (`mod_<code>`) et le volume persistant (`cicada_mod_data_<code>`) afin d'éviter toute perte de données accidentelle.

!!! note "Vous souhaitez développer votre propre module externe ?"
    La procédure complète de création d'un module Docker (labels OCI, base PostgreSQL cloisonnée, pont lecture seule, contrôle d'accès par ressource, contraintes d'iframe et mise en production) est détaillée dans la partie Développement : [Créer un module externe (Docker)](../developpement/creer-module.md).

!!! tip "Pourquoi les sources GHCR et URL sont-elles marquées « Bientôt » ?"
    Dans cette version, seule l'installation à partir d'une « **Image locale Docker** » est activée. Les sources distantes (GHCR et registre privé / URL) seront activées dans une prochaine version.
