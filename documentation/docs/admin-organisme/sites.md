# 5.3. Gérer les sites

La page « **Sites** » (titre « Gestion des sites ») liste les sites de votre organisme, ainsi que ceux auxquels vous êtes rattaché. Un référent d'un site y voit ses propres sites.

## 5.3.1. La liste et ses filtres

Le tableau affiche pour chaque site :

- « **Nom du site** » et « **Type** » (RNN, RNR, PNR, ENS…) ;
- « **Organismes** » : les organismes gestionnaires du site. La pastille **P** désigne l'organisme principal ;
- « **Utilisateurs** » : les personnes rattachées au site. La pastille **R** signale un référent ;
- « **Surface** » (en hectares) et « **Plans** » (nombre de plans de gestion liés au site).

La barre de recherche (« Rechercher un site... ») et le filtre « **Type d'aire protégée** » réduisent la liste. Le super administrateur dispose en plus d'un filtre « Organisme ».

Les sites archivés ([§ 5.3.7](#537-archiver-un-site)) sont masqués par défaut : cochez « **Afficher les sites archivés** » pour les voir. Ils portent alors la mention « Archivé » à la suite de leur nom.

## 5.3.2. Créer un site

Cliquez sur « **Ajouter un site** » : la fenêtre de création d'un site s'ouvre (nom, type, code INPN, contour sur la carte…), la même que dans le module « Mes sites » ([§ 3.5](../utilisateur/notice/rejoindre-creer-site.md)). Le site créé est rattaché à votre organisme, qui en devient l'organisme principal (pastille **P**).

- Si le code INPN saisi existe déjà, la création est bloquée : « Ce code INPN est déjà utilisé par un site existant ». Demandez plutôt l'accès au site existant ou le rattachement de votre organisme ([§ 3.5](../utilisateur/notice/rejoindre-creer-site.md)) ;
- Si le nom ressemble à celui d'un site existant, CICADA l'indique (« Des sites avec un nom similaire existent déjà ») et vous les propose, sans bloquer la création ;
- Si votre création doit être validée, un message l'annonce et nomme les personnes qui la valideront.

Pour créer de nombreux sites d'un coup, utilisez l'import en masse ([§ 5.4](import-masse.md)).

## 5.3.3. Modifier un site

La page « Sites » de l'administration ne modifie pas un site. Ouvrez la fiche du site dans le module « Mes sites » ([§ 3.4](../utilisateur/notice/consulter-sites.md)) et cliquez sur « **Modifier** ». Ce bouton s'affiche pour les référents du site, les administrateurs d'un organisme gestionnaire du site, les rédacteurs généraux et le super administrateur.

## 5.3.4. Gérer les utilisateurs d'un site

Le bouton « **Gérer les utilisateurs** » (icône personne +) ouvre la liste des personnes rattachées au site :

1. Pour un utilisateur déjà rattaché, cochez ou décochez la case **R** pour le rendre référent ou simple membre, ou retirez-le du site (icône corbeille) ;
2. Pour en ajouter un, cherchez-le dans « Ajouter un utilisateur » (les utilisateurs proposés sont ceux de votre organisme), en cochant au préalable la case référent s'il doit pouvoir gérer le site et ses plans ;
3. Cliquez sur « **Enregistrer** » pour appliquer.

Un référent du site peut gérer le site et ses plans de gestion ; un membre consulte ses plans en lecture seule.

## 5.3.5. Les organismes gestionnaires d'un site

Seul le super administrateur change les organismes gestionnaires d'un site depuis cette page (bouton « Associer à un organisme »), et lui seul désigne l'organisme principal.

Pour rattacher à votre organisme un site qui n'a pas encore de gestionnaire, utilisez « **Demander un lien** » sur la page « Organismes » ([§ 5.5](organisme.md)). Si le site est déjà géré par un autre organisme, demandez le rattachement depuis le module « Mes sites » ([§ 3.5](../utilisateur/notice/rejoindre-creer-site.md)) : ses gestionnaires valideront la demande.

## 5.3.6. Supprimer un site

Le bouton « **Supprimer** » (icône corbeille) s'affiche pour les administrateurs d'un organisme gestionnaire du site et pour ses référents. Une confirmation rappelle combien de plans de gestion perdront leur association avec ce site et combien d'utilisateurs perdront leur accès.

CICADA refuse la suppression dans deux cas (seul le super administrateur peut alors supprimer le site) :

- le site porte un plan validé, modifié ou terminé : « Ce site porte des plans validés, modifiés ou terminés : il ne peut pas être supprimé. » ;
- le site est aussi géré par un autre organisme : « Ce site est aussi géré par un autre organisme : il ne peut pas être supprimé d'ici. ».

!!! warning "La suppression d'un site est définitive"

    Les plans de gestion liés ne sont pas supprimés, mais ils perdent leur lien avec le site. Un plan qui n'a plus aucun site devient un « plan sans site », signalé au super administrateur et aux rédacteurs généraux ([§ 5.7](orphelins.md)). Si le site a seulement cessé d'exister, archivez-le plutôt ([§ 5.3.7](#537-archiver-un-site)) : ses plans gardent leur site.

## 5.3.7. Archiver un site

Un site peut cesser d'exister (classement arrivé à échéance, convention terminée) alors que ses plans de gestion doivent rester consultables. Dans ce cas, ne le supprimez pas : archivez-le.

1. Ouvrez la fiche du site dans le module « Mes sites » ([§ 3.4](../utilisateur/notice/consulter-sites.md)) ;
2. Cliquez sur « **Archiver le site** » ;
3. Indiquez la « **Date de fin du site** » (le jour où il a cessé d'exister, jamais dans le futur) et, si vous le souhaitez, un « **Motif** » ;
4. Validez par « **Archiver le site** ».

Le bouton s'affiche pour les référents du site, les administrateurs d'un organisme gestionnaire du site, les rédacteurs généraux et le super administrateur. Un site dont la création attend encore sa validation ne s'archive pas.

Une fois le site archivé :

- sa fiche, ses utilisateurs et ses organismes gestionnaires sont conservés ; la fiche affiche « Archivé depuis le … » et le motif saisi ;
- ses plans de gestion restent consultables et modifiables comme avant. Sur la page d'un plan, le site porte la mention « Archivé depuis le … », de même que dans l'exploration des données ;
- il est masqué de la liste des sites, sauf si vous cochez « **Afficher les sites archivés** » ;
- il ne se propose plus quand vous créez un plan de gestion, ni quand vous rattachez un site à un plan ou à un organisme.

Pour revenir en arrière, ouvrez la fiche du site et cliquez sur « **Annuler l'archivage** » : le site redevient un site en cours, sa date de fin et son motif sont effacés.

!!! tip "Faut-il archiver aussi les plans du site ?"

    Non. Archiver un site ne change pas le statut de ses plans. Si un plan est lui aussi arrivé à son terme, terminez-le depuis sa page, comme pour tout autre plan.
