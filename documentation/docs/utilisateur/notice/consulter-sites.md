# 3.4. Consulter les sites

Le module « **Mes sites** » présente une carte (à gauche) et un tableau (à droite). **Par défaut, sont affichés dans le tableau vos sites.** La fiche d'un site est accessible en cliquant sur « **Voir** » dans le tableau des sites. Pour accéder à un site qui n'est pas encore le vôtre, ou en créer un, utilisez « **Rechercher ou créer** » ([§ 3.5](rejoindre-creer-site.md)).

<figure markdown="span" class="figure--medium">
![Page d'accueil du module « Mes sites »](../../assets/figures/fig13.webp){ loading=lazy }
<figcaption>Figure 13 : Page d'accueil du module « Mes sites »</figcaption>
</figure>

Cette fiche détaille les informations générales du site, ses organismes gestionnaires, les utilisateurs rattachés et les plans de gestion associés. Depuis la fiche, vous pouvez aussi :

- demander à devenir référent du site, par le bouton « **Devenir référent** » (« Demande en cours » tant qu'elle n'est pas traitée) : un référent modifie les informations du site, gère ses utilisateurs et valide les demandes d'accès ;
- demander l'accès à l'un de ses plans de gestion, par « **Demander l'accès à un plan** » ([§ 3.6](consulter-plans.md)).

Vos demandes se suivent dans la page « Mes demandes » ([§ 3.3.4](en-tete.md#334-mes-demandes-daccès)).

Un site qui a cessé d'exister (classement arrivé à échéance, convention terminée) peut être **archivé** par ses référents et par les administrateurs de son organisme gestionnaire ([§ 5.3.7](../../admin-organisme/sites.md#537-archiver-un-site)). Sa fiche affiche alors « Archivé depuis le … » et ses plans de gestion restent consultables. Un site archivé est masqué du tableau : cochez « **Afficher les sites archivés** », au-dessus du tableau, pour le retrouver.

<figure markdown="span">
![Page détaillée d'un site](../../assets/figures/fig14.webp){ loading=lazy }
<figcaption>Figure 14 : Page détaillée d'un site</figcaption>
</figure>

!!! tip "Exporter des sites"
    Le bouton « **Exporter (GeoJSON)** » de la fiche d'un site télécharge son périmètre et ses attributs (nom, code INPN, code local, type, surface, organismes gestionnaires). Dans le module « Mes sites », « **Exporter les sites affichés (GeoJSON)** » fait de même pour les sites du tableau, selon l'onglet et la recherche en cours. Le fichier s'ouvre dans un SIG et se réimporte tel quel par l'[import en masse de sites](../../admin-organisme/import-masse.md), sur cette instance ou sur une autre. Les utilisateurs rattachés au site ne sont pas exportés.
