# 4.10. Le tableau d'arborescence

Le **tableau d'arborescence** offre une vue d'ensemble cartographiée du plan : du plan vers les enjeux, les objectifs, les indicateurs et les actions. Il se lit de gauche à droite, une colonne par niveau ; chaque case porte le type de l'élément (Enjeu, FCR, Facteur d'influence, Objectif long terme, Indicateur d'état, Action…), sa couleur et son nom. Tout utilisateur qui consulte le plan peut l'ouvrir.

Un indicateur placé sous un niveau d'exigence y est un « Indicateur d'état », un indicateur placé sous un résultat attendu un « Indicateur de pression ». Les indicateurs de réponse appartiennent à leur action : ils ne forment pas de colonne et se lisent dans la fiche de l'action ([§ 4.8](actions.md)).

Un facteur clé de réussite se saisit sans facteur d'influence ni pression obligatoires ([§ 4.5](enjeux.md)). Son objectif opérationnel s'affiche alors dans la colonne des objectifs opérationnels, comme les autres : les colonnes « Facteur d'influence » et « Pression » restent vides devant lui.

Sous un enjeu, les lignes suivent **l'ordre des objectifs opérationnels**, celui de la page de l'enjeu ([§ 4.5](enjeux.md)), et non l'ordre des facteurs d'influence. Le facteur d'influence et la pression d'un objectif s'affichent à sa gauche. Deux objectifs qui se suivent sous la même pression partagent ses cases ; un facteur d'influence réapparaît plus bas si un autre s'intercale entre deux de ses objectifs. Une pression sans objectif opérationnel, ou un facteur d'influence sans pression, s'affiche en fin d'enjeu.

Un objectif opérationnel rattaché à plusieurs pressions ([§ 4.6](lier-copier.md)) ne s'affiche qu'une fois, à sa place dans cet ordre, avec tout ce qui en dépend : ses couples facteur d'influence / pression se répètent à sa gauche, un par ligne.

!!! tip "Le premier facteur d'influence saisi n'est pas en haut du tableau ?"
    Le tableau suit l'ordre des objectifs opérationnels. Pour changer l'ordre des lignes, déplacez les objectifs opérationnels par glisser-déposer dans la page de l'enjeu ([§ 4.5](enjeux.md)).

Ouvrez-le depuis la barre latérale (« **Tableau d'arborescence** ») ou par le bouton « **Voir le tableau d'arborescence** » de la vue d'ensemble du plan.

## 4.10.1. Deux sens de lecture

En haut du tableau, deux boutons changent le sens de lecture :

- « **Enjeux → Actions** » part des enjeux et des FCR et descend jusqu'aux actions : c'est la lecture du plan tel qu'il est construit ([§ 4.5](enjeux.md)) ;
- « **Actions → Enjeux** » part de chaque action et remonte vers les indicateurs, les objectifs et les enjeux auxquels elle répond. Une action liée à plusieurs métriques ([§ 4.6](lier-copier.md)) y montre toutes ses branches.

## 4.10.2. Naviguer dans le tableau

- **Survolez** une case pour lire le nom complet de l'élément ;
- **cliquez** sur une case pour zoomer dessus : seule sa branche reste affichée, et le nom de l'élément s'affiche au-dessus du tableau. Cliquez de nouveau sur la même case pour remonter d'un niveau, ou sur « **Vue d'ensemble** » pour revenir à tout le plan ;
- **double-cliquez** sur une case pour ouvrir l'élément : la fiche d'une action, la page d'un enjeu ou d'un FCR, ou la page de l'enjeu à l'endroit de l'élément pour un objectif, un indicateur ou une métrique ;
- le chevron d'une case la replie ou la déplie (« Replier », « Déplier ») ;
- « **Tout déplier** » affiche tous les niveaux ; « **Tout replier** » ne garde visibles que les éléments de premier niveau.

Pour imprimer ou partager l'arborescence, « **Exporter l'arborescence (présentation)** » produit un classeur Excel lisible, un onglet par enjeu et par FCR. Il est proposé par le bouton « **Générer** » de la page du plan et de la page « Détails et saisie », réservé aux référents et aux gestionnaires du plan ([§ 4.12](exports.md)). Le classeur présente l'arborescence comme le tableau : les lignes y suivent l'ordre des objectifs opérationnels, et un objectif opérationnel rattaché à plusieurs pressions n'y est écrit qu'une fois, ses couples facteur d'influence / pression répétés à sa gauche.

<figure markdown="span">
![Tableau d'arborescence](../assets/figures/fig54.webp){ loading=lazy }
<figcaption>Figure 54 : Tableau d'arborescence</figcaption>
</figure>
