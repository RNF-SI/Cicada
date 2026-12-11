# 4.7. Les indicateurs et les métriques

Sous chaque niveau d'exigence, vous définissez des indicateurs d'état ; sous chaque résultat attendu, des indicateurs de pression ; les indicateurs de réponse se saisissent dans l'action ([§ 4.8.1](actions.md#481-la-saisie-dune-action-de-gestion)). Chaque indicateur porte une ou plusieurs métriques : c'est la mesure concrète qui sera suivie dans le temps.

Une métrique comporte : un intitulé, une unité, une pondération, un état de référence et un type de grille (obligatoire), qui définit comment une valeur mesurée est convertie en score de 1 (très mauvais) à 5 (très bon) :

| Type de grille | Principe |
|----------------|----------|
| **Intervalle numérique** | Des valeurs limites séparent les niveaux. Vous choisissez le sens (croissant ou décroissant) et, pour chaque limite, à quel niveau elle appartient (borne incluse ou exclue). |
| **Chiffre** | Une valeur chiffrée par niveau. |
| **Texte** | Un libellé par niveau (ex. « absent », « présent », « abondant »). |
| **Indéterminé** | La grille sera définie plus tard, une fois le type de mesure précisé. |

<p style="text-align:center"><em style="color:#025359;font-size:0.78rem">Figure 42 : Les différents types de grilles de métriques</em></p>

Vous pouvez désactiver les niveaux inutiles (« Non utilisé »). Dans une grille « Intervalle numérique », les deux valeurs limites d'un niveau désactivé n'en font plus qu'une, entre ses voisins : celle de gauche est conservée (celle de droite si la première était vide). Vérifiez-la avant d'enregistrer.

**Métriques à plusieurs blocs.** Avec une grille « Intervalle numérique », le bouton « Ajouter un bloc » permet de combiner plusieurs mesures (ex. hauteur ET densité). Chaque bloc a son intitulé, son unité et sa grille ; les blocs sont reliés par ET (on retient le moins bon score) ou OU (on retient le meilleur), avec des parenthèses si besoin.

**Une métrique refusée à l'enregistrement.** Si CICADA refuse une métrique (une grille de scores incohérente, par exemple), votre saisie n'est pas perdue : en modification, la fenêtre de l'indicateur reste ouverte ; en création, l'indicateur est enregistré et la fenêtre passe en modification de cet indicateur. La métrique refusée se déplie avec le message qui explique le refus. Corrigez-la puis cliquez à nouveau sur « **Enregistrer** » ; les métriques déjà enregistrées ne sont pas créées une seconde fois. Cela vaut sous un niveau d'exigence comme sous un résultat attendu.

**Suivre et supprimer.** Les mesures de chaque métrique se saisissent au suivi, une fois le plan validé ([§ 4.9.1](suivi.md#491-le-tableau-de-bord-et-le-suivi-des-indicateurs-état-et-pression)). Un indicateur ou une métrique qui porte déjà des mesures ou des scores ne peut pas être supprimé tant que ce suivi n'est pas effacé : voir [§ 4.5.1](enjeux.md#451-supprimer-un-élément-qui-porte-du-suivi). Pour copier un indicateur ailleurs dans le plan, utilisez « Dupliquer cet indicateur » ([§ 4.6](lier-copier.md)) : ses métriques sont copiées, ses mesures restent sur l'indicateur d'origine.

<figure markdown="span">
![Saisie de la vision à long terme](../assets/figures/fig43.webp){ loading=lazy }
<figcaption>Figure 43 : Saisie de la vision à long terme</figcaption>
</figure>

<figure markdown="span">
![Planche explicative de la saisie de la grille de métrique : exemple d'une métrique de type « intervalle numérique » décroissant et exemple d'une métrique de type textuel](../assets/figures/fig44a.webp){ loading=lazy }
![Planche explicative de la saisie de la grille de métrique : exemple d'une métrique de type multi-blocs croissants](../assets/figures/fig44.webp){ loading=lazy }
<figcaption>Figure 44 : Planche explicative de la saisie de la grille de métrique des indicateurs</figcaption>
</figure>
