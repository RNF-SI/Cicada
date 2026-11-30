# 4.14. Gérer les utilisateurs du plan

Un plan de gestion a deux sortes d'utilisateurs déclarés : ses **référents** et ses **membres**. Le référent rédige et fait avancer le plan ; le membre le consulte.

| Ce que l'utilisateur peut faire | Référent | Membre |
|---------------------------------|:--------:|:------:|
| Consulter le plan et toute son arborescence | Oui | Oui |
| Saisir le contenu du plan (plan en brouillon) | Oui | Non |
| Accéder au paramétrage (« Paramètres », « Postes / RH / Financeurs ») | Oui | Non |
| Faire avancer le cycle de vie (valider, terminer, créer une nouvelle version…) | Oui | Non |
| Gérer les utilisateurs du plan | Oui | Non |
| Consulter les suivis (bilan, suivi des actions, tableau de bord) | Oui | Oui, en lecture seule |
| Saisir le suivi (plan validé) | Oui | Non |
| Exporter le plan | Oui | Non |

D'autres personnes accèdent au plan sans y être déclarées : les utilisateurs rattachés à l'un de ses sites le consultent, suivis compris, en lecture seule, et les référents de ces sites saisissent en plus le suivi ; les administrateurs d'un organisme gestionnaire, le rédacteur général et le super administrateur ont les mêmes droits qu'un référent. Un **rédacteur externe** déclaré référent a les droits d'un référent, sauf les suivis ([§ 4.15](redacteur-externe.md)).

## 4.14.1. Ouvrir la fenêtre « Gérer les utilisateurs du plan »

- dans la vue d'ensemble du plan, section « Utilisateurs », cliquez sur l'icône crayon « **Gérer les utilisateurs** », quel que soit le statut du plan ;
- ou, dans l'espace Administration, page « Plans de gestion » ([§ 5.8](../admin-organisme/plans.md)), cliquez sur l'icône « **Gérer les utilisateurs du plan** » de la ligne du plan. Elle ouvre la même fenêtre.

Ces deux accès sont réservés aux référents du plan et à ses gestionnaires (administrateurs d'un organisme gestionnaire, rédacteur général, super administrateur).

La fenêtre liste, sous « Utilisateurs du plan », chaque personne avec son adresse e-mail et son rôle sur le plan (« Référent » ou « Membre »). Un compte de bureau d'études porte en plus le tag « Rédacteur externe ».

## 4.14.2. Ajouter un utilisateur

Dans la section « Ajouter un utilisateur » :

1. Choisissez d'abord le rôle : cochez « **Ajouter en tant que référent** » pour un référent ; laissez la case décochée pour un membre. Pour un bureau d'études, cochez « **Ajouter en tant que rédacteur externe** » ([§ 4.14.5](#4145-rattacher-un-rédacteur-externe)) ;
2. Dans « **Rechercher un utilisateur** », tapez un nom ou une adresse e-mail, puis choisissez la personne dans la liste.

La personne s'ajoute à la liste avec la mention « Nouveau ». Les cases valent aussi pour les personnes déjà choisies et pas encore enregistrées : cocher « Ajouter en tant que référent » après coup les fait passer référents.

La recherche propose :

- dans tous les cas, **les comptes des organismes qui gèrent les sites du plan** (en gestion partagée, ceux de chaque organisme) : un référent y trouve ses collègues ;
- les utilisateurs de votre organisme si vous en êtes administrateur ;
- tous les utilisateurs de l'instance si vous êtes rédacteur général ou super administrateur ;
- dans tous les cas, **tous les rédacteurs externes de l'instance**, quel que soit leur organisme.

Sous chaque nom, la proposition rappelle l'adresse e-mail, l'**organisme** et le **rôle** du compte sur l'instance (« Utilisateur », « Administrateur d'organisme », « Rédacteur externe »…), pour choisir sans se tromper de personne.

!!! tip "Je suis référent et la recherche ne me propose pas mon collègue"

    La recherche propose les comptes des organismes qui gèrent les sites du plan. Un collègue d'un autre organisme n'y figure pas : il peut demander lui-même l'accès au plan ([§ 3.6](../utilisateur/notice/consulter-plans.md)), vous recevez sa demande et la validez.

## 4.14.3. Changer de rôle ou retirer un utilisateur

En face de chaque personne :

- la flèche vers le haut, « **Promouvoir en référent** », fait d'un membre un référent ; la flèche vers le bas, « **Rétrograder en membre** », fait d'un référent un membre ;
- la croix, « **Retirer cet utilisateur** » (« **Révoquer l'accès de ce rédacteur externe** » pour un bureau d'études), le retire du plan. La ligne porte alors la mention « Supprimé » ; « **Restaurer** » annule le retrait tant que rien n'est enregistré.

Retirer une personne du plan lui retire son accès déclaré. Si elle est rattachée à l'un des sites du plan, elle le consulte encore en lecture seule.

À l'enregistrement, tout retrait demande une confirmation (« Retirer cet utilisateur du plan ? »), qui rappelle le nom des personnes retirées : le retrait est définitif. Si le plan se retrouve **sans aucun référent** (dernier référent retiré ou rétrogradé en membre), la confirmation le signale : seuls les administrateurs de l'organisme gestionnaire, le rédacteur général et le super administrateur peuvent alors encore modifier le plan et gérer ses utilisateurs.

## 4.14.4. Enregistrer les changements

Rien n'est appliqué tant que vous n'avez pas cliqué sur « **Enregistrer** » : vous pouvez ajouter, retirer et changer plusieurs rôles, puis tout enregistrer d'un coup. « **Annuler** » referme la fenêtre sans rien changer. Depuis la page du plan, le message « Utilisateurs du plan mis à jour » confirme l'enregistrement et la section « Utilisateurs » de la vue d'ensemble se met à jour.

## 4.14.5. Rattacher un rédacteur externe

Un rédacteur externe est le compte d'un bureau d'études (ou d'une autre structure) missionné pour rédiger le plan. Pour le rattacher :

1. Cochez « **Ajouter en tant que rédacteur externe** » ;
2. Recherchez le compte : les rédacteurs externes de l'instance sont proposés avec leur organisme et la mention « Rédacteur externe » ;
3. Cliquez sur « **Enregistrer** ».

Le rédacteur externe devient **référent du plan** : il saisit le contenu, fait avancer le cycle de vie et exporte, mais n'accède jamais aux suivis. Son organisme s'ajoute aux « Autres organismes rédacteurs » du plan ([§ 4.1](creer-plan.md)), sans ouvrir le plan à ses collègues.

Vous pouvez aussi cocher la case pour un utilisateur simple qui n'est pas encore rédacteur externe : l'enregistrement lui attribue ce rôle. Ce n'est possible que s'il n'est rattaché à aucun site ni à aucun autre plan, car le rôle lui retirerait ces accès ; sinon, CICADA le refuse et seul un super administrateur peut le faire.

« Révoquer l'accès de ce rédacteur externe » le retire du plan, sans lui retirer son rôle. Ce que voit et fait un rédacteur externe : [§ 4.15](redacteur-externe.md).
