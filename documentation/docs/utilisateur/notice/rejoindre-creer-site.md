# 3.5. Rejoindre ou créer un nouveau site

Si vous souhaitez avoir accès à un nouveau site, sur la page d'accueil du module « Mes sites », cliquez sur « **Rechercher ou créer** » (Figure 13).

Dans un premier temps il est nécessaire de vérifier si le site que vous souhaitez ajouter existe déjà ou non dans CICADA. Pour cela, allez dans la fenêtre « **Rechercher un site ou en créer un nouveau** ». Vous pouvez rechercher un site existant (Figure 16) :

<div class="figure-row" markdown>
<figure markdown="span">
![Fenêtre rechercher ou créer un nouveau site](../../assets/figures/fig15.webp){ loading=lazy }
<figcaption>Figure 15 : Fenêtre rechercher ou créer un nouveau site</figcaption>
</figure>
<figure markdown="span">
![Rechercher un site existant](../../assets/figures/fig16.webp){ loading=lazy }
<figcaption>Figure 16 : Rechercher un site existant</figcaption>
</figure>
</div>

- Si le site existe déjà au sein de votre organisme mais que vous n'y avez pas accès, vous pouvez **demander l'accès** (simple ou comme référent) (Figure 17) ;
- Si le site existe déjà mais est relié à un autre organisme, vous pouvez demander le **rattachement de votre organisme** (Figure 17) ;
- Si aucun site ne correspond, vous pouvez **créer un nouveau site** (Figure 18).

Les demandes d'accès et de rattachement sont soumises à validation, comme la création d'un site quand elle doit être validée : vous les suivez dans la page « Mes demandes » ([§ 3.3.4](en-tete.md#334-mes-demandes-daccès)). Une fois le site accessible, vous pouvez créer un plan de gestion sur ce site ([§ 4.1](../../referent/creer-plan.md)).

Tant que sa création attend la validation, le site figure sur la page « Mes sites », dans la section « **Sites en attente de validation** » : vous pouvez le compléter ou le corriger (« **Modifier** »), ou « **Annuler la demande** ». Si la demande est refusée, CICADA vous prévient et supprime le site, sauf s'il est déjà rattaché à un plan de gestion. Si la demande a été traitée ou annulée entre-temps (page restée ouverte), CICADA l'indique au moment de modifier le site et met la liste à jour.

<div class="figure-row" markdown>
<figure markdown="span">
![Demande d'accès à un site](../../assets/figures/fig17.webp){ loading=lazy }
<figcaption>Figure 17 : Demande d'accès à un site</figcaption>
</figure>
<figure markdown="span">
![Fenêtre de création d'un nouveau site](../../assets/figures/fig18.webp){ loading=lazy }
<figcaption>Figure 18 : Fenêtre de création d'un nouveau site</figcaption>
</figure>
</div>

Il existe deux possibilités pour intégrer la donnée géospatiale d'un site lors de sa création :

- Vous pouvez importer le fichier directement – formats acceptés :
    - GeoJSON (.geojson, .json), en WGS84 (EPSG:4326) ;
    - Shapefile : fichier ZIP contenant .shp, .shx, .dbf et .prj (toute projection est acceptée : elle est lue dans le .prj) ;
- Vous pouvez dessiner le contour via les outils d'édition sur la carte (Figure 19).

Cliquez sur le bouton **« Tracer un contour »** (icône polygone, sur fond bleu-vert, en haut à gauche de la carte), puis cliquez point par point pour délimiter votre zone. Pour finaliser le contour de votre site, double-cliquez sur le dernier point (ou cliquez sur le premier). Le bouton voisin « Placer un marqueur » pose le point de référence du site. Une fois le contour tracé, le **crayon** sert à le modifier et la **poubelle** à le supprimer : tant qu'aucun contour n'existe, ces deux boutons sont grisés.

<figure markdown="span">
![Visuels d'édition cartographique de la création d'un site](../../assets/figures/fig19.webp){ loading=lazy }
<figcaption>Figure 19 : Visuels d'édition cartographique de la création d'un site</figcaption>
</figure>
