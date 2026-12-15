# Administration technique

Cette partie s'adresse aux personnes qui **installent, configurent et exploitent** un serveur CICADA, ou le hub d'exploration fédérée. Pour les réglages faits depuis l'application (*Administration › Paramètres*), voir la [notice de l'administrateur d'une instance](../admin-instance/index.md).

## Installer et exploiter une instance

<div class="tiles">

<a href="installation/" class="tile--yellow">
<strong>Installation</strong>
Installer, publier derrière Apache, mettre à jour, sauvegarder, restaurer, dépanner.
</a>

<a href="configuration/">
<strong>Référence de la configuration</strong>
Tous les réglages du <code>.env</code>, les fichiers du serveur et les commandes utiles.
</a>

<a href="securite-supervision/" class="tile--salmon">
<strong>Sécurité et supervision</strong>
Sessions, limites de connexion, HTTPS, secrets, alertes, tâches planifiées et journaux.
</a>

<a href="infrastructure/">
<strong>Infrastructure</strong>
Qui parle à qui : instance, serveur de bases, dépôt APT et suivi, hub, registre d'images.
</a>

<a href="referentiels/" class="tile--yellow">
<strong>Référentiels et nomenclatures</strong>
Ce qui se charge au démarrage, TaxRef, HabRef, CAMPanule, découpage administratif, nouvelles versions.
</a>

<a href="email/">
<strong>Envoi des emails</strong>
Brancher le serveur SMTP de la structure, vérifier, dépanner.
</a>

<a href="mesure-audience/" class="tile--salmon">
<strong>Mesure d'audience</strong>
Raccorder l'instance à un Matomo, sans cookie.
</a>

<a href="champs-additionnels/">
<strong>Champs additionnels</strong>
Où sont rangés les champs propres à l'instance, et leur accès par l'API.
</a>

</div>

## Connexion des utilisateurs

<div class="tiles">

<a href="connexion-geonature/" class="tile--green">
<strong>Connexion par GeoNature</strong>
Ouvrir la connexion aux comptes d'un GeoNature / UsersHub.
</a>

<a href="fournisseurs-identite/">
<strong>Connexion par un fournisseur d'identité</strong>
Keycloak, Microsoft Entra ID et tout fournisseur OpenID Connect.
</a>

</div>

## Exploration nationale

<div class="tiles">

<a href="rejoindre-exploration-nationale/" class="tile--green">
<strong>Rejoindre l'exploration nationale</strong>
Pour une instance : ce que cela engage, l'adhésion, la publication de nuit, le retrait.
</a>

<a href="hub/">
<strong>Exploiter le hub d'exploration fédérée</strong>
Pour l'opérateur du hub : installation, enrôlement des instances, supervision.
</a>

</div>

## Publier une version

<div class="tiles">

<a href="releases/" class="tile--yellow">
<strong>Publier une version</strong>
Pour les mainteneurs : tag, images, paquet, dépôt APT, notes de version, CI.
</a>

</div>

!!! note "Documentation des développeurs"

    La création de modules externes et les guides dédiés aux développeurs sont rassemblés dans la partie [Développement](../developpement/index.md). Le fonctionnement interne du code (règles métier, tests, design system, banc multi-instances) est aussi décrit dans le dossier [`docs/`](https://github.com/RNF-SI/Cicada/tree/develop/docs) du dépôt, à partir de `CONTRIBUTING.md`.
