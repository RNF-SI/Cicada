# 6.3. Gérer les rédacteurs généraux

<p class="lead">Qu'est-ce qu'un rédacteur général ?</p>

Le rédacteur général est un utilisateur qui a **accès en lecture et en écriture à l'ensemble des plans, sites et organismes** de l'instance, toutes structures confondues.

## 6.3.1. Ce que le rôle permet

Le rédacteur général :

- consulte et modifie tous les plans de gestion, leurs enjeux, leurs actions, leurs indicateurs et leurs documents, comme s'il en était référent ;
- gère le cycle de vie de tous les plans (valider, archiver, lancer une évaluation…) ([§ 4.4](../referent/cycle-de-vie.md)) ;
- lie directement un site à un plan, sans demande de validation ;
- voit, dans l'espace d'administration, les mêmes pages que l'administrateur d'organisme, sur toutes les structures ([§ 5.1](../admin-organisme/espace-administration.md)) ;
- ne devient pas référent des plans qu'il crée : il a déjà tous les droits sur eux.

Le rédacteur général ne peut toutefois pas supprimer un site, ni accéder aux pages réservées au super administrateur (tableau de bord, modules, journaux d'erreurs et du serveur, RGPD, paramètres, rédacteurs généraux, référentiels, mise à jour).

## 6.3.2. Attribuer le rôle

Seul le super administrateur attribue ce rôle.

1. Ouvrez « **Rédacteurs généraux** » dans le menu de l'espace d'administration. La page liste les rédacteurs généraux actuels, avec leur email et leur organisme.
2. Cliquez sur « **Ajouter un rédacteur général** ».
3. Saisissez au moins deux lettres du nom ou de l'email de la personne.
4. Cliquez sur la personne dans les résultats (son rôle actuel est rappelé à côté de son nom), puis confirmez avec « **Attribuer le rôle** ». Les super administrateurs et les rédacteurs généraux n'apparaissent pas dans les résultats.

!!! warning "Un administrateur d'organisme promu perd son rôle d'administrateur"
    Un compte n'a qu'un rôle. Promouvoir un administrateur d'organisme en rédacteur général remplace son rôle d'administrateur d'organisme ; lui retirer ensuite le rôle de rédacteur général en fait un simple utilisateur, pas de nouveau un administrateur d'organisme. Il faut alors le promouvoir de nouveau depuis la page « Utilisateurs » ([§ 6.2](utilisateurs.md)).

## 6.3.3. Retirer le rôle

Cliquez sur « **Retirer le rôle** » en face du rédacteur général, puis confirmez. La personne redevient simple utilisateur : elle ne garde que les accès liés à son organisme, à ses sites et aux plans dont elle est référente ou membre.
