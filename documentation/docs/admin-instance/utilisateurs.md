# 6.2. Gérer tous les utilisateurs et l'impersonation

<p class="lead">Que pouvez-vous faire sur les comptes ?</p>

La page « **Utilisateurs** » de l'espace d'administration fonctionne comme celle de l'administrateur d'organisme ([§ 5.2](../admin-organisme/utilisateurs.md)), mais sans limite de périmètre : elle liste « Tous les utilisateurs de la plateforme ». Vous pouvez rechercher un compte et filtrer par « Rôle », « Organisme » et « Statut ». La colonne « Dernière activité » indique quand la personne a utilisé CICADA pour la dernière fois.

L'encadré dépliable « **Comprendre les rôles** », en tête de page, rappelle ce que permet chaque rôle.

## 6.2.1. Les actions sur un compte

Pour chaque utilisateur, les icônes de la colonne « Actions » permettent de :

- « **Assigner un organisme** » : rattacher le compte à un organisme, ou le changer d'organisme ;
- « **Assigner un site (référent)** » : associer l'utilisateur à un site ;
- « **Promouvoir en administrateur d'organisme** » ou « **Retirer les droits d'administrateur d'organisme** » : le changement prend effet immédiatement, sans demande de validation. La justification est facultative. Un administrateur d'organisme, lui, ne peut que demander ce changement : sa demande vous parvient ;
- « **Passer en rédacteur externe (bureau d'étude…)** » ou « **Repasser en utilisateur simple** » : voir ci-dessous ;
- « **Désactiver** » ou « **Activer** » le compte : voir ci-dessous ;
- « **Voir en tant que cet utilisateur** » (icône œil) : voir l'application comme lui ([§ 6.2.4](#624-voir-lapplication-comme-un-utilisateur-impersonation)).

Le rôle de rédacteur général s'attribue depuis sa propre page ([§ 6.3](redacteurs-generaux.md)).

## 6.2.2. Désactiver ou réactiver un compte

« **Désactiver** » retire à la personne l'accès à l'application : elle ne peut plus se connecter, y compris par GeoNature ou par un fournisseur d'identité. Une raison d'au moins 10 caractères est demandée : elle est enregistrée dans l'historique d'activité, avec votre nom et la date, et n'est pas communiquée à la personne. Celle-ci est prévenue que son compte est désactivé, par une notification et par email. Ses plans, ses saisies et ses rattachements sont conservés.

« **Activer** » rouvre le compte aussitôt. Vous êtes le seul à pouvoir réactiver un compte : un administrateur d'organisme qui retire quelqu'un de son organisme le désactive, sans pouvoir le réactiver.

Un compte dont la personne a demandé la suppression porte la mention « Suppression en cours » ; une fois anonymisé, la mention « Anonymisé ». Ces demandes se traitent dans la page RGPD ([§ 6.6](rgpd.md)).

## 6.2.3. Le rédacteur externe

Le rédacteur externe est le compte d'un bureau d'étude (ou d'une autre structure) missionné pour rédiger un plan de gestion. Ce rôle se donne à un utilisateur simple, par « **Passer en rédacteur externe (bureau d'étude…)** ». Un référent peut aussi le donner depuis « Gérer les utilisateurs » de son plan (« Ajouter en tant que rédacteur externe », [§ 4.14](../referent/utilisateurs-plan.md)). Son parcours est décrit au [§ 4.15](../referent/redacteur-externe.md).

- Le rédacteur externe n'a **aucun plan par défaut** : ni son organisme ni un site ne lui ouvrent de plan ;
- il cherche le plan dans « Plans de gestion › Trouver un plan à rédiger », puis demande l'accès en saisie. Les référents du plan ou l'administrateur de l'organisme gestionnaire valident la demande ;
- une fois référent du plan, il saisit, gère le cycle de vie et exporte, mais **n'accède jamais aux suivis** (bilan, suivi des actions, tableau de bord, réalisations) ;
- son organisme devient organisme rédacteur du plan, jamais gestionnaire. Ce lien n'ouvre le plan à aucun autre utilisateur de cet organisme.

L'accès dure jusqu'à ce qu'on le retire du plan. « **Repasser en utilisateur simple** » en fait un utilisateur ordinaire : il garde les plans dont il est référent, retrouve l'accès à leurs suivis et voit de nouveau les plans de son organisme.

## 6.2.4. Voir l'application comme un utilisateur (impersonation)

L'icône œil « **Voir en tant que cet utilisateur** » vous fait **naviguer dans l'application avec le compte d'un autre utilisateur**, pour voir exactement ce qu'il voit : utile pour comprendre une question de droits ou reproduire ce qu'il décrit. Elle n'est proposée ni pour votre propre compte, ni pour un autre super administrateur, ni pour un compte désactivé.

- La visualisation se fait **en lecture seule** : aucune modification n'est possible, l'application la refuse ;
- un bandeau « Mode visualisation » rappelle en permanence le compte que vous visualisez et le vôtre ;
- « **Revenir à mon compte** » y met fin. Se déconnecter y met fin aussi ;
- elle dure **une heure au plus**. Au-delà, la session se ferme et vous vous reconnectez avec votre propre compte.

<figure markdown="span">
![Mode de visualisation impersonation](../assets/figures/fig63.webp){ loading=lazy }
<figcaption>Figure 63 : Mode de visualisation impersonation</figcaption>
</figure>
