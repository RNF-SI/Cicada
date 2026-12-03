# 4.5. Les enjeux et leur contenu

Le cœur de la saisie se fait dans le menu « Détails et saisie ». Pour chaque enjeu (ou facteur clé de réussite), vous renseignez son intitulé, un intitulé court, sa priorité (1, 2, 3 ou « Non définie »), sa catégorie et des éléments descriptifs optionnels (état de l'enjeu, détails).

Pour un **enjeu de conservation du patrimoine naturel**, vous indiquez à quoi il est lié : habitats, espèces, patrimoine géologique, fonctionnalités des écosystèmes ou autre.

- **Habitats et espèces** : au <u>moins un élément est alors obligatoire</u>. La recherche d'espèces s'appuie sur **TaxRef** ; si votre taxon n'est pas trouvé, le lien « **Je ne trouve pas mon taxon (rechercher dans les synonymes)** » élargit la recherche aux synonymes et rattache le nom valide. La recherche d'habitats s'appuie sur **HabRef et peut être filtrée par typologie**. Une liste de codes peut aussi être importée d'un coup.
- **Patrimoine géologique** : choisissez le site dans l'inventaire du patrimoine géologique, le type de patrimoine (in situ, ex situ, documents, autre) et les objets géologiques concernés dans des listes déroulantes. Le type « Documents » permet de joindre des fichiers ou d'ajouter une référence à un document papier ([§ 4.11.3](documents.md#4113-les-documents-dun-enjeu)).

Pour un **enjeu socio-économique,** vous indiquez s'il est lié à la valeur paysagère, au patrimoine culturel, aux ressources, aux usages, etc.

**Un facteur clé de réussite (FCR)** a sa propre catégorie (connaissance, ancrage territorial, fonctionnement de l'aire protégée, surveillance, autre).

**Numéroter à la main :** Les enjeux, FCR, objectifs à long terme et objectifs opérationnels sont numérotés automatiquement. Le champ « Numéro fixé (facultatif) » permet d'imposer un numéro (pour reprendre la numérotation de votre plan d'origine) : il ne bougera plus et les autres éléments sauteront ce numéro.

Une fois un enjeu ou un FCR créé, son nom court apparaît dans la barre latérale, cliquez dessus. Chacun se décline alors selon trois onglets :

- **Détail enjeu** : les facteurs d'influence → les pressions qui pèsent sur l'enjeu. Le **« Type de pression (PressRef) »** est le code principal de la pression : c'est lui qui la range dans les regroupements (Bilan, exports par catégorie, exploration des données). Les **« Codes PressRef complémentaires »** précisent la pression quand elle relève de plusieurs types ; ils s'affichent sous son intitulé, qu'ils ne changent pas ;
- **Vision à long terme** : la hiérarchie Objectif long terme → Niveau d'exigence → Indicateur d'état → Métrique, puis les actions ;
- **Stratégie opérationnelle** : les objectifs opérationnels (associés à une ou plusieurs pressions), les résultats attendus, les indicateurs de pression et leurs actions.

Pour ajouter un élément à votre arborescence, cliquez sur le bouton correspondant. Les indicateurs et leurs métriques sont détaillés au [§ 4.7](indicateurs-metriques.md), les actions au [§ 4.8](actions.md). Un élément qui concerne plusieurs parties du plan peut être lié ou copié ([§ 4.6](lier-copier.md)). Pour vous retrouver dans l'architecture, ouvrez à tout moment le « Tableau d'arborescence » depuis la barre latérale ([§ 4.10](tableau-arborescence.md)).

**Les boutons « Je n'ai pas de … » :** Lorsqu'un niveau de la hiérarchie n'existe pas dans votre plan, un bouton permet de créer un élément « Non défini » qui tient la place, sans inventer de contenu. Il est préconisé de le renseigner dès que possible. Six boutons existent :

- « Je n'ai pas de facteur d'influence » ;
- « Je n'ai pas de pression » ;
- « Je n'ai pas de niveau d'exigence » ;
- « Je n'ai pas d'indicateur d'état » ;
- « Je n'ai pas de résultat attendu » ;
- « Je n'ai pas d'indicateur de pression ».

**Réorganiser par glisser-déposer :** La grande majorité des éléments peuvent être réorganisés, ce qui modifie leur numérotation automatique. Par exemple, une pression peut être déplacée vers un autre facteur, une action vers un autre indicateur, ou l'ordre de tous les enjeux et FCR peut être revu.

**Supprimer un élément** supprime aussi tout ce qu'il contient, après confirmation. Si son contenu porte du suivi saisi, une seconde confirmation liste le suivi qui sera effacé avec lui : voir [§ 4.5.1](#451-supprimer-un-élément-qui-porte-du-suivi).

<figure markdown="span">
![Détails d'un enjeu](../assets/figures/fig39.webp){ loading=lazy }
<figcaption>Figure 39 : Détails d'un enjeu</figcaption>
</figure>

!!! tip "L'habitat de mon enjeu n'existe pas dans HabRef"

    L'option « Je ne trouve pas mon habitat dans la liste » vous permet de saisir librement un habitat hors référentiel.

<figure markdown="span">
![Planche de gestion des boutons de l'arborescence](../assets/figures/fig40.webp){ loading=lazy }
<figcaption>Figure 40 : Planche de gestion des boutons de l'arborescence</figcaption>
</figure>

## 4.5.1. Supprimer un élément qui porte du suivi

Supprimer un élément de l'arborescence (enjeu, FCR, facteur d'influence, pression, objectif, niveau d'exigence, résultat attendu, indicateur, métrique ou action) supprime aussi tout ce qu'il contient. Pour ne jamais effacer de suivi par mégarde, CICADA **demande une confirmation supplémentaire** quand ce contenu porte du suivi saisi :

- la réalisation d'une action, une année ou plus, ou son niveau de réalisation global ajusté à la main ;
- les mesures d'une métrique ;
- les scores d'un indicateur, ou son évaluation globale ajustée à la main.

La fenêtre « **Supprimer aussi le suivi saisi ?** » s'ouvre alors. Sous « Suivi qui sera effacé : », elle liste chaque élément concerné et ce qui est saisi (les années, le nombre de mesures). Cochez « **Je comprends que ce suivi sera définitivement effacé** », puis cliquez sur « **Supprimer et effacer le suivi** » : l'élément est supprimé avec son suivi, et le journal d'activité du plan en garde la trace. « **Annuler** » ne supprime rien.

Effacer du suivi est définitif. Pour le garder, faites plutôt la suppression dans une nouvelle version du plan ([§ 4.1.1](creer-plan.md#411-partir-dun-plan-existant)) : son brouillon ne porte pas encore le suivi, et le suivi des éléments retirés reste consultable sur la version actuelle ([§ 4.9.5](suivi.md#495-le-suivi-dune-version-à-lautre)). La programmation d'une action et les ajustements de sa planification annuelle ne demandent pas cette confirmation : ils partent avec elle.

La même règle vaut pour « Retirer d'ici » quand l'élément n'a plus d'autre emplacement : le retirer revient à le supprimer ([§ 4.6](lier-copier.md)).

Une action rattachée à plusieurs métriques n'appartient pas qu'à un élément : supprimer l'une de ses métriques, ou un élément qui la contient, la laisse en place tant qu'il lui reste une autre métrique. Si c'était sa dernière, l'action part avec l'élément ; si elle porte du suivi, la fenêtre de confirmation la nomme.

Remplacer tout le contenu d'un plan par un import reste refusé quand le plan porte du suivi ([§ 4.3.2](parametrage.md#432-importer-un-plan-depuis-un-fichier-excel)) : la fenêtre « **Suppression impossible : du suivi est saisi** » dit alors pourquoi.

!!! tip "Et si ce suivi a été saisi par erreur ?"

    Vous pouvez aussi l'effacer sans supprimer l'élément, sur le plan validé : menu « Suivis », « Suivi des actions », saisie de chaque année concernée, bouton « **Effacer la saisie de** » suivi de l'année ([§ 4.9.2](suivi.md#492-le-suivi-des-actions-de-gestion)) ; pour un indicateur, « Tableau de bord », saisie de l'indicateur, même bouton ([§ 4.9.1](suivi.md#491-le-tableau-de-bord-et-le-suivi-des-indicateurs-état-et-pression)). Effacer une saisie de suivi est définitif.
