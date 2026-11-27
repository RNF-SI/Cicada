# 6.4. Gérer les modules

<p class="lead">À quoi sert un module ?</p>

Un module est une partie de l'application qui s'ouvre par une tuile de la page d'accueil (« Mes plans de gestion », « Mes sites »…). La plupart sont ouverts à tous les utilisateurs. Certains sont **sur demande** : leur tuile n'apparaît sur la page d'accueil d'un utilisateur qu'une fois l'accès accordé.

La page « **Gestion des accès aux modules** » (entrée « Acces modules » du menu de l'espace d'administration) sert à accorder et retirer ces accès, et à traiter les demandes. Elle est réservée au super administrateur.

!!! tip "Pourquoi un encadré « Fonctionnalité en cours de développement » ?"
    La gestion des accès aux modules en est à ses débuts et ne couvre pas encore tous les cas d'usage. L'encadré le rappelle en haut de la page.

## 6.4.1. Comment un utilisateur demande l'accès

Dans la page « **Mes demandes** » de son menu utilisateur, la section « Demander l'accès à d'autres modules » liste les modules sur demande auxquels il n'a pas encore accès. Le bouton « **Demander l'accès** » ouvre une fenêtre où il peut justifier sa demande (facultatif), puis « **Envoyer la demande** » ([§ 3.3.4](../utilisateur/notice/en-tete.md#334-mes-demandes-daccès)).

## 6.4.2. Traiter les demandes

La section « **Demandes en attente** » liste les demandes, avec le demandeur, le module, la date de la demande et la justification.

- « **Valider** » accorde l'accès : la tuile du module apparaît sur la page d'accueil du demandeur ;
- « **Rejeter** » refuse la demande. Le demandeur la voit refusée dans « Mes demandes ».

## 6.4.3. Accorder ou retirer un accès directement

La section « **Modules disponibles** » présente les modules sur demande, avec le nombre d'utilisateurs qui y ont accès. Quand aucun module n'est sur demande, la page l'indique : « Aucun module ne nécessite de demande d'accès ».

1. Cliquez sur « **Gérer les accès** » sous le module.
2. Pour accorder l'accès, recherchez l'utilisateur (nom, prénom ou email), puis cliquez sur « **Donner l'accès** ». Un utilisateur qui a déjà accès porte la mention « A déjà accès », une demande en cours la mention « Demande en cours ».
3. Pour retirer l'accès, cliquez sur l'icône « Retirer l'accès » en face de son nom, dans la liste « Utilisateurs avec accès ».
