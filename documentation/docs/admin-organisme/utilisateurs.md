# 5.2. Gérer les utilisateurs

La page « **Utilisateurs** » (titre « Gestion des utilisateurs ») liste les comptes de votre organisme. Aucun bouton n'y crée de compte : une personne qui demande un compte dans CICADA ([§ 3.1.2](../utilisateur/notice/se-connecter.md#312-créer-un-compte)) vous parvient comme demande d'inscription dans « Validations » ([§ 5.6](validations.md)).

L'encadré dépliable « **Comprendre les rôles** », en haut de la page, rappelle ce que permet chaque rôle (super administrateur, rédacteur général, administrateur d'organisme, utilisateur, rédacteur externe). Être « référent » d'un site ou d'un plan n'est pas un rôle : c'est un droit de saisie sur ce site ou ce plan précis.

## 5.2.1. La liste et ses filtres

Le tableau affiche pour chaque compte :

- « **Utilisateur** » (prénom et nom), « **Identifiant** » et « **Email** » ;
- « **Rôle** » ;
- « **Sites** » et « **Plans de gestion** » : les sites et les plans auxquels la personne est rattachée. La pastille **R** signale qu'elle en est référente ;
- « **Statut** » : « Actif », « Inactif », « Suppression en cours » (la personne a demandé la suppression de son compte, le nombre de jours restants est affiché) ou « Anonymisé » ;
- « **Dernière activité** » : la dernière fois que la personne a utilisé CICADA, ou « Jamais » si elle ne s'est jamais connectée.

La barre de recherche (« Rechercher un utilisateur... ») et les filtres « **Rôle** » et « **Statut** » réduisent la liste. « Réinitialiser » retire tous les filtres.

## 5.2.2. Les actions sur un compte

Les boutons de la colonne « **Actions** » ne s'affichent pas sur votre propre compte, ni sur celui d'un super administrateur ou d'un rédacteur général.

**« Assigner un site (référent) »** ouvre la liste des sites de la personne. Pour chacun, cochez ou décochez la case **R** pour la rendre référente ou simple membre, ou retirez-la du site (icône corbeille). Pour lui en donner un nouveau, cherchez-le sous « **Ajouter un site** » : la liste propose les sites de son organisme. Cliquez sur « **Enregistrer** » pour appliquer.

!!! tip "Comment rattacher un utilisateur à un nouveau site ?"

    Passez par le site : page « Sites », bouton « **Gérer les utilisateurs** » ([§ 5.3](sites.md)), ou bouton « Gérer les utilisateurs » de la fiche du site dans « Mes sites ». Vous y choisissez la personne et son rôle sur le site.

**« Retirer de l'organisme »** détache la personne de votre organisme : **son compte est aussi désactivé**. Une raison vous est demandée (10 caractères au moins) : elle est enregistrée dans l'historique d'activité et n'est pas communiquée à la personne, qui est seulement prévenue que son compte est désactivé. La fenêtre de confirmation annonce la désactivation (« Retirer et désactiver »). Le compte disparaît alors de votre liste : seul le super administrateur peut le réactiver ou le rattacher à un autre organisme ([§ 6.2](../admin-instance/utilisateurs.md)). Le bouton n'est pas proposé sur un autre administrateur d'organisme : demandez d'abord sa rétrogradation.

**« Demander la promotion en admin »** (flèche vers le haut, sur un utilisateur actif de votre organisme) et **« Demander la rétrogradation »** (flèche vers le bas, sur un administrateur d'organisme) ouvrent une fenêtre où une justification est obligatoire (10 caractères au moins). Cliquez sur « **Soumettre la demande** » : la demande part aux super administrateurs, qui la valident. Le rôle ne change qu'après leur accord ; vous suivez la demande dans « Mes demandes » ([§ 3.3.4](../utilisateur/notice/en-tete.md#334-mes-demandes-daccès)).

## 5.2.3. Le rédacteur externe

Le rédacteur externe est le compte d'un bureau d'étude (ou d'une autre structure) missionné pour rédiger un plan de gestion. Il n'a accès à aucun plan par défaut, ni par son organisme ni par un site : il voit seulement les plans auxquels il est rattaché, et jamais leurs suivis.

Vous ne lui attribuez pas ce rôle depuis cette page : c'est le super administrateur qui le fait. Un référent du plan (ou vous, en tant que gestionnaire du plan) peut aussi rattacher un rédacteur externe depuis « Gérer les utilisateurs du plan », avec la case « **Ajouter en tant que rédacteur externe** » ([§ 4.2](../referent/fiche-plan.md)). Une demande d'accès en saisie d'un rédacteur externe à un plan de votre organisme vous parvient dans « Validations » ([§ 5.6](validations.md)).

!!! tip "Un utilisateur n'apparaît pas dans ma liste ?"

    La liste ne montre que les comptes de votre organisme. Un compte sans organisme, ou rattaché à une autre structure, ne s'y affiche pas : adressez-vous au super administrateur de l'instance.
