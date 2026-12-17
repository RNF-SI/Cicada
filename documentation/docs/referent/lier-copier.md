# 4.6. Lier ou copier un élément

Un même élément peut concerner plusieurs parties du plan (un facteur d'influence commun à deux enjeux, une action qui répond à plusieurs indicateurs…). Plutôt que de le saisir (puis suivre) deux fois, les boutons de partage proposent deux choix :

- **Lier :** l'élément reste unique et s'affiche à plusieurs endroits. Toute modification se répercute partout. Un badge (« Lié à plusieurs enjeux », « Liée à plusieurs métriques »…) le signale. Dépliez une action pour lire ses « **Métriques associées** » : cliquez sur l'une d'elles pour afficher sa ligne dans l'arborescence, y compris quand elle se trouve sous un autre enjeu.
- **Copier** : crée un duplicata indépendant (avec tout son contenu), modifiable séparément.

Sont concernés : les facteurs d'influence, les pressions (liées à un autre facteur d'influence du même plan), les objectifs opérationnels, les résultats attendus, les niveaux d'exigence (liés à un autre objectif à long terme du plan, même sous un autre enjeu : badge « **Lié à plusieurs OLT** »), les actions et les indicateurs (pour un indicateur, la copie se fait par « Dupliquer cet indicateur »). Un élément lié peut être retiré d'un emplacement (« Retirer d'ici ») sans être supprimé des autres. Pour un facteur d'influence ou une pression liés, le bouton de suppression propose les deux choix : la retirer de cet endroit seulement, ou la supprimer partout. Sous un facteur d'influence lié à plusieurs enjeux, une pression peut ne concerner que certains d'entre eux ([§ 4.6.1](#461-des-pressions-propres-à-certains-enjeux)). Pour une action liée à plusieurs métriques, le bouton de suppression propose de même « **Retirer le lien à une métrique** » : l'action disparaît de l'indicateur de chaque métrique déliée et reste sous les autres, ou « **Supprimer l'action entièrement** ». Une pression liée apparaît sous chacun de ses facteurs, avec le badge « **Élément lié** », dans l'arborescence comme dans l'export « Arborescence ». Au rattachement d'un objectif opérationnel, elle n'est proposée qu'une fois, dans un groupe qui nomme tous ses facteurs ; l'objectif cite ensuite tous ces facteurs sous « **Facteur(s) d'influence** ». Retiré de son dernier emplacement, il est supprimé : s'il porte du suivi saisi, le retrait demande la même confirmation qu'une suppression ([§ 4.5.1](enjeux.md#451-supprimer-un-élément-qui-porte-du-suivi)).

Depuis un indicateur, « Ajouter une action » propose de créer une nouvelle action, de lier une action existante ou d'en copier une. Une copie reprend le contenu de l'élément, jamais son suivi : les mesures d'un indicateur dupliqué restent sur l'indicateur d'origine.

Pour copier un plan entier, voir [§ 4.1.1](creer-plan.md#411-partir-dun-plan-existant).

<figure markdown="span">
![Icônes copier ou lier](../assets/figures/fig41.webp){ loading=lazy }
<figcaption>Figure 41 : Icônes copier ou lier</figcaption>
</figure>

## 4.6.1. Des pressions propres à certains enjeux

Un facteur d'influence lié à plusieurs enjeux garde le même intitulé partout, mais ses pressions peuvent différer d'un enjeu à l'autre : un facteur « Pastoralisme » n'exerce pas les mêmes pressions sur des pelouses sèches et sur des milieux aquatiques. Ces gestes ne concernent qu'un facteur qui porte la mention « **Lié à plusieurs enjeux** » : deux facteurs distincts de même intitulé (créés séparément, copiés ou importés) restent indépendants, et leurs pressions ne proposent ni « Enjeux concernés » ni « Retirer d'ici ».

- **Au moment de lier le facteur** (« **Lier à un autre enjeu** ») : sous « **Pressions qui suivent le facteur d'influence** », décochez les pressions qui ne concernent pas l'enjeu choisi.
- **Sur une pression existante** : cliquez sur l'icône « **Enjeux concernés** » (une liste cochée, la première des icônes à droite de l'intitulé de la pression ; son nom s'affiche au survol), puis cochez les enjeux sous lesquels elle doit apparaître. La mention « Sous 1 des 2 enjeux du facteur » signale ensuite une pression qui n'apparaît pas partout.
- **À l'ajout d'une pression** : sous un facteur lié, le formulaire liste ses enjeux sous « **Enjeux concernés** ». Seul l'enjeu affiché est coché : cochez les autres si la pression les concerne aussi.
- **À la suppression d'une pression** présente à plusieurs endroits : choisissez de la retirer sous l'enjeu affiché seulement (« **Retirer d'ici** »), ou « **Supprimer partout** ». Le facteur lié propose le même choix : le retirer de l'enjeu affiché, ou le supprimer de tous ses enjeux.

Une pression présente sous plusieurs enjeux reste une seule pression : ses objectifs opérationnels, ses actions et leur suivi ne sont jamais copiés. Avant d'enregistrer ou de supprimer, la fenêtre affiche côte à côte l'« **Arborescence actuelle** » et l'« **Arborescence proposée** », avec ce qui est ajouté ou retiré sous chaque enjeu. À la suppression, l'arborescence proposée suit le choix coché : vérifiez-la avant de confirmer.

Quand vous modifiez l'intitulé ou la description d'un facteur lié, la fenêtre « **Modifier un facteur d'influence lié** » propose deux choix :

- « **Garder le même facteur d'influence** » : la modification s'applique sous tous ses enjeux ;
- le dupliquer pour l'enjeu affiché : sous cet enjeu, il devient un facteur à part, que vous modifiez sans toucher aux autres. Ses pressions ne sont pas copiées : ce sont les mêmes.

!!! tip "Comment retirer une pression et son objectif opérationnel d'un seul enjeu ?"
    Ouvrez un des enjeux du facteur, cliquez sur l'icône « **Enjeux concernés** » (liste cochée) de la pression et décochez l'enjeu à dégager. La pression, ses objectifs opérationnels et leurs actions restent sous les enjeux cochés.
