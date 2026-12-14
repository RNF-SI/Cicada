# 6.6. Traiter les demandes RGPD

<p class="lead">D'où viennent les demandes ?</p>

Tout utilisateur peut demander la suppression de son compte et de ses données personnelles depuis la page « Mon profil », section « Gestion de mon compte », par « **Demander la suppression de mon compte** » ([§ 3.3.1](../utilisateur/notice/en-tete.md#331-mon-profil)). Il confirme en saisissant son adresse email. Son compte **reste actif** jusqu'à ce que vous traitiez la demande, et rien n'est effacé automatiquement : c'est vous qui décidez.

Le RGPD impose de répondre à une demande de suppression dans un délai d'un mois.

## 6.6.1. La page « Demandes RGPD »

Ouvrez « **RGPD** » dans le menu de l'espace d'administration. La page liste les demandes en cours, avec l'utilisateur, son email, son organisme, la date de la demande, le délai écoulé depuis (en jours, mis en évidence à partir de 25 jours) et l'état du compte (actif ou inactif).

Dans la page « Utilisateurs », ces comptes portent la mention « Suppression en cours » ([§ 6.2](utilisateurs.md)).

Si la connexion GeoNature / UsersHub de votre instance est active ([§ 6.7.5](parametres.md)), un bandeau « **Les comptes de cette instance viennent de GeoNature / UsersHub** » le rappelle en tête de page : désactiver ou anonymiser un compte n'agit que sur sa copie dans CICADA. Pour fermer tout accès à la personne, retirez-lui aussi son profil sur l'application CICADA dans UsersHub.

## 6.6.2. Les trois réponses possibles

Pour chaque demande, trois boutons, chacun précédé d'une confirmation :

| Bouton | Effet | Après coup |
|---|---|---|
| « **Désactiver** » | Le compte est désactivé : la personne ne peut plus se connecter. Ses données sont conservées. Elle est notifiée. | La demande **reste dans la liste**, avec le compte marqué inactif : vous pouvez ensuite l'anonymiser ou rejeter la demande. Le compte se réactive depuis la page « Utilisateurs ». |
| « **Anonymiser** » | Les données personnelles sont **effacées définitivement** (voir ci-dessous) et le compte est désactivé. | Irréversible. |
| « **Rejeter** » | La demande est annulée, le compte reste inchangé. La personne est notifiée. | Elle peut refaire une demande. |

!!! warning "L'anonymisation ne se défait pas"
    Une fois le compte anonymisé, plus rien ne permet de retrouver la personne ni de lui rendre son compte. « Désactiver » est une mesure d'attente : la demande reste ouverte tant que vous ne l'avez pas close par « Anonymiser » ou « Rejeter », et le délai d'un mois continue de courir.

## 6.6.3. Ce que l'anonymisation efface

- L'adresse email, le nom, le prénom et l'identifiant du compte, ainsi que sa description et ses remarques. Le compte prend un nom neutre et porte la mention « Anonymisé » dans la page « Utilisateurs » ;
- le mot de passe, et tout lien avec un compte GeoNature ou un fournisseur d'identité : plus aucune connexion n'est possible ;
- les notifications reçues par la personne ;
- son nom et son email dans l'historique d'activité de l'instance, remplacés par « Utilisateur anonymisé ».

Le contenu des plans de gestion auquel la personne a contribué n'est pas touché.

## 6.6.4. Si l'utilisateur change d'avis

Tant que vous n'avez pas traité sa demande, l'utilisateur peut l'annuler lui-même : la page « Mon profil » affiche « Demande de suppression en cours » et le bouton « **Annuler la suppression** ». La demande quitte alors votre liste.
