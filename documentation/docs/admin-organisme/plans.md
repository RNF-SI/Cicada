# 5.8. Gérer les plans de gestion

La page « **Plans de gestion** » de l'administration (titre « Gestion des plans de gestion ») rassemble dans un seul tableau les plans dont vous avez la charge. Elle sert à les repérer, à gérer leurs sites et leurs utilisateurs, et à supprimer un brouillon. Le contenu d'un plan, lui, se travaille depuis sa propre page ([Partie 4](../referent/index.md)).

## 5.8.1. Ce que vous voyez selon votre rôle

| Rôle | Plans affichés |
|------|----------------|
| Administrateur d'organisme | « Plans de gestion de votre organisme » : les plans liés aux sites que gère votre organisme |
| Référent d'un site ou d'un plan | « Mes plans de gestion assignés » : les plans de vos sites et ceux dont vous êtes référent ou membre |
| Rédacteur général | « Administration de tous les plans de gestion » : tous les plans de l'instance |
| Super administrateur | « Administration de tous les plans de gestion » : tous les plans de l'instance |

En tête de page, quatre compteurs donnent le nombre de plans : « Total », « Valides » (plans « Validé » et « Modifié »), « Brouillons » et « Terminés ». Ils suivent la recherche et les filtres en cours.

## 5.8.2. Rechercher et filtrer

- La barre de recherche (« Rechercher un plan... ») cherche dans le nom des plans, leur commentaire et le nom du rédacteur ;
- Le filtre « **Statut** » ne garde que les plans « Brouillon », « Validé » (avec les versions « Modifié ») ou « Terminé » ;
- Le super administrateur dispose en plus d'un filtre « **Organisme** ».

« Réinitialiser » retire tous les filtres. La liste s'affiche par pages de 20 plans.

## 5.8.3. Le tableau

Pour chaque plan, le tableau affiche :

- « **Nom du plan** » et son numéro de version ;
- « **Statut** », avec les étiquettes qui s'y ajoutent (prolongation, « En cours de révision », évaluation à mi-parcours) : voir le cycle de vie ([§ 4.4](../referent/cycle-de-vie.md)) ;
- « **Période** » (années de début et de fin) ;
- « **Sites** » : les sites du plan, ou « Aucun site » ;
- « **Utilisateurs** » : les référents (pastille **R**) et les membres du plan, ou « Aucun référent » ;
- « **Dernière MAJ** » : la date de la dernière modification.

Au-delà de deux sites ou de trois utilisateurs, « +N autres » donne la suite au survol.

## 5.8.4. Les actions sur un plan

Le bouton « **Voir le plan** » (icône œil) est proposé sur tous les plans. Les autres actions sont réservées aux administrateurs d'organisme, aux rédacteurs généraux, au super administrateur et aux référents du plan.

**« Voir le plan »** ouvre la page du plan. C'est là que se font les changements de statut — valider, modifier, prolonger, terminer, réactiver — avec leurs règles et leurs confirmations ([§ 4.4](../referent/cycle-de-vie.md)).

**« Gérer les sites »** (icône repère) ouvre la liste des sites du plan :

1. Cherchez un site dans « Ajouter un site » (un administrateur d'organisme se voit proposer les sites de son organisme) ;
2. Retirez un site avec la croix ; un site retiré par erreur se rétablit avec « Restaurer » ;
3. Cliquez sur « **Enregistrer** ». Le retrait d'un site demande une confirmation : il est définitif.

Le site est lié aussitôt si vous gérez ce site (administrateur de son organisme gestionnaire, référent du plan et du site, rédacteur général, super administrateur). Sinon, une demande de validation part vers ses gestionnaires, et le message affiché après l'enregistrement le dit ; vous la suivez dans « Mes demandes » ([§ 3.3.4](../utilisateur/notice/en-tete.md#334-mes-demandes-daccès)).

**« Gérer les utilisateurs du plan »** (icône personne) ouvre la fenêtre « Gérer les utilisateurs du plan » : ajouter ou retirer des référents et des membres, rattacher un rédacteur externe. Son fonctionnement est décrit avec la fiche du plan ([§ 4.2](../referent/fiche-plan.md)).

**« Supprimer le plan »** (icône corbeille) supprime définitivement un plan **en brouillon**. La fenêtre de confirmation rappelle ce qui part avec lui (enjeux, opérations, indicateurs, fichiers) et indique combien de sites seront détachés, et combien de référents et de membres seront prévenus. Les sites et les utilisateurs eux-mêmes restent.

Un plan qui n'est pas en brouillon ne se supprime pas : CICADA répond « Le plan de gestion associé n'est pas en brouillon. Pour modifier ce plan, repassez-le en brouillon ou créez une nouvelle version. » Pour retirer un plan validé de la circulation, terminez-le depuis sa page ([§ 4.4](../referent/cycle-de-vie.md)).

!!! warning "La suppression d'un plan est définitive"

    Tout le contenu du plan (arborescence, actions, documents) est effacé, sans retour possible. Les référents et les membres du plan en sont prévenus.

!!! tip "Où créer un plan de gestion ?"

    Pas sur cette page : ouvrez le module « Mes plans de gestion » depuis la page d'accueil et cliquez sur « **Créer un plan de gestion** » ([§ 4.1](../referent/creer-plan.md)).
