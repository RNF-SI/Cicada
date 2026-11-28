# 4.15. Rédiger un plan en tant que rédacteur externe

Cette page s'adresse aux bureaux d'études (ou à toute autre structure) missionnés par un gestionnaire pour rédiger son plan de gestion. Votre compte a le rôle de **rédacteur externe** : il vous donne accès aux seuls plans que l'on vous confie, pour les rédiger.

## 4.15.1. Ce que voit un rédacteur externe

- **Aucun plan par défaut** : ni votre organisme ni un site ne vous ouvrent de plan. Le module « **Mes plans de gestion** » ne liste que les plans auxquels vous avez été rattaché ;
- vous ne voyez pas les plans de votre propre organisme, et vos collègues ne voient pas ceux qui vous sont confiés ;
- vous ne créez pas de plan de gestion : vous rédigez celui que le gestionnaire a créé.

## 4.15.2. Trouver un plan et demander l'accès en saisie

Sur la page « Plans de gestion », la section « **Trouver un plan à rédiger** » remplace la demande d'accès des autres utilisateurs :

1. Tapez le nom du plan, le nom d'un de ses sites ou son code INPN (3 caractères au moins), puis cliquez sur « **Rechercher** ». Les plans terminés ne sont pas proposés ;
2. Chaque plan trouvé affiche ses sites, ses organismes gestionnaires et sa période, mais jamais son contenu ;
3. Cliquez sur « **Demander l'accès en saisie** ». Dans la fenêtre « Demander l'accès à un plan », le type d'accès « Référent » est choisi d'office ; ajoutez si vous le souhaitez une justification (votre mission, par exemple), puis cliquez sur « **Envoyer la demande** ».

Le plan porte ensuite le tag « Demande en attente », puis « Accès accordé » une fois la demande acceptée.

**Qui valide votre demande ?** Elle est adressée aux référents du plan, aux référents de ses sites et aux administrateurs des organismes gestionnaires. Ils la traitent dans leur page « Validations » ([§ 5.6](../admin-organisme/validations.md)), en vous accordant l'accès comme référent (« Approuver (référent) ») ou comme simple utilisateur (« Approuver (utilisateur) »).

Un référent du plan peut aussi vous rattacher directement, sans demande, depuis la fenêtre « Gérer les utilisateurs du plan » ([§ 4.14.5](utilisateurs-plan.md#4145-rattacher-un-rédacteur-externe)).

## 4.15.3. Ce que vous faites une fois référent du plan

Une fois référent, vous travaillez sur le plan comme tout référent :

- vous saisissez son contenu tant qu'il est en brouillon : enjeux, objectifs, indicateurs, actions ([§ 4.5](enjeux.md) à [§ 4.8](actions.md)) ;
- vous accédez à son paramétrage : imports, postes et financeurs ([§ 4.3](parametrage.md)) ;
- vous faites avancer son cycle de vie, jusqu'à sa validation ([§ 4.4](cycle-de-vie.md)) ;
- vous gérez ses utilisateurs ([§ 4.14](utilisateurs-plan.md)) ;
- vous exportez ses documents : fiche plan de gestion, arborescence, fiches action, budget et RH prévisionnels ([§ 4.12](exports.md)).

**Vous n'accédez jamais aux suivis** : le menu « Suivis » (« Bilan », « Suivi des actions », « Ajustement planification annuelle », « Tableau de bord ») ne vous est pas proposé, la fiche action n'affiche ni la réalisation ni le bouton « Voir le suivi de l'action », et les exports qui contiennent du suivi (suivi budgétaire, suivi RH, fiches de suivi des actions, planification annuelle) ne vous sont pas proposés. Vous ne créez pas non plus de plan : le bouton « **Créer un plan de gestion** » ne vous est pas proposé.

**Votre organisme** apparaît parmi les « Autres organismes rédacteurs » du plan ([§ 4.1](creer-plan.md)). Il n'en devient jamais gestionnaire, et ce lien n'ouvre le plan à aucun autre utilisateur de votre organisme. Le gestionnaire peut retirer votre organisme de cette liste sans vous retirer l'accès au plan.

## 4.15.4. Comment le rôle est attribué, et jusqu'à quand

Le rôle de rédacteur externe est attribué :

- par le super administrateur, depuis la liste des utilisateurs de l'instance, action « **Passer en rédacteur externe (bureau d'étude…)** » ([§ 6.2](../admin-instance/utilisateurs.md)) ;
- ou par un référent du plan, quand il vous rattache au plan avec la case « Ajouter en tant que rédacteur externe » ([§ 4.14.5](utilisateurs-plan.md#4145-rattacher-un-rédacteur-externe)).

Votre accès à un plan dure jusqu'à ce qu'un référent ou un gestionnaire vous en retire. Vous gardez alors votre rôle pour d'autres missions. Si le super administrateur vous repasse en utilisateur simple (« **Repasser en utilisateur simple** »), vous gardez les plans dont vous êtes référent, retrouvez l'accès à leurs suivis et voyez de nouveau les plans de votre organisme.

!!! tip "La mission est terminée : faut-il supprimer le compte du bureau d'études ?"

    Non. Retirez-le du plan depuis « Gérer les utilisateurs du plan » (« Révoquer l'accès de ce rédacteur externe ») : il n'a plus accès au plan, et son compte reste disponible pour une autre mission.
