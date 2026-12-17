# 4.8. Les actions de gestion

## 4.8.1. La saisie d'une action de gestion

Une action se saisit via son formulaire dédié (bouton « Ajouter une action » ou de modification). Vous y renseignez notamment :

- Le type d'action (obligatoire) choisi dans le référentiel Gestref ; et facultativement la catégorie d'action réserve (l'un des 9 domaines d'activité CT88 : SP, CS, EI, IP, CI, MS, PR, PA, CC). Elle est pré-remplie quand le type choisi a un équivalent évident (type CS… → catégorie CS) et reste modifiable ;
- Des **types d'action complémentaires** (facultatifs), quand l'action relève de plusieurs types Gestref (une fauche qui sert aussi de suivi, par exemple) :
    - le type principal reste celui du Bilan, des totaux par catégorie et du code de l'action ; les types complémentaires s'affichent sur la fiche action et dans les exports, et l'exploration des données les retrouve ;
    - un seul type CS parmi eux suffit pour que l'action porte un suivi ;
    - dès qu'un type complémentaire est choisi, l'**intitulé devient obligatoire** ;
    - au passage à une nouvelle version du référentiel, chacun est converti comme le type principal. S'il n'a pas d'équivalent unique, il est gardé et signalé « Ancienne version du référentiel, à remplacer » dans le formulaire ;
- Le code de l'action, calculé automatiquement (ex. CS1) et affiché en direct ; le champ « Numéro fixé » permet d'imposer son numéro ;
- L'intitulé (s'il reste vide et que l'action n'a qu'un type, il est rempli automatiquement avec le libellé du type d'action Gestref à l'enregistrement, sans son code, déjà affiché à côté de l'action), les métriques associées et la priorité ;
- Pour une action d'inventaire ou de suivi : les détails de l'inventaire ou du suivi (objectif, cible, taxons ou habitats rattachés), les protocoles et la bancarisation de la donnée. Ce suivi est partagé avec le module « Mes inventaires et suivis » ([§ 4.13](inventaires-suivis.md)) ;
- La programmation : sites concernés, années, temps de travail, budget et mois prévus ; opérateurs, partenaires et financeurs. Pour chaque financeur :
    - son nom : ceux du plan sont proposés à la saisie, et un nom nouveau crée le financeur du plan ;
    - sa catégorie ;
    - si vous le souhaitez, un **montant prévu sur l'action**, global, pas année par année.

    La somme des montants s'affiche. Si elle diffère du budget prévu de l'action, une alerte le signale, sans bloquer l'enregistrement ;
- La localisation (emprise spatiale) — une case permet de reprendre l'emprise du ou des sites ; elle reste cochée à la réouverture de l'action, et la décocher retire les contours des sites pour revenir à l'emprise dessinée ou importée auparavant (carte vide s'il n'y en avait pas). Pour dessiner l'emprise, cliquez sur « Dessiner / importer », puis sur **« Tracer un contour »** en haut à gauche de la carte ; pour charger un fichier (GeoJSON ou shapefile en .zip), sur **« Importer »** en haut à droite ;
- Les indicateurs de réponse : un intitulé (obligatoire), puis soit une métrique simple avec une valeur cible, soit une grille de scoring à 5 niveaux (case « Utiliser une grille de scoring »), construite comme celle des métriques des indicateurs état et pression ([§ 4.7](indicateurs-metriques.md)).

Un suivi peut mobiliser plusieurs protocoles : la section « Protocoles » en présente un bloc chacun, le bouton « Ajouter un protocole » en ajoute un et l'icône corbeille retire un bloc (il en reste toujours un). Au-delà de trois protocoles, une mention rappelle que la fiche devient difficile à lire. Pour chaque protocole, il est demandé de préciser s'il est standardisé ou non :

- oui : recherchez-le dans le catalogue des protocoles standardisés (catalogue CAMPanule de l'INPN, les 5 protocoles MhéO, et les protocoles RNF : Diagnostic d'ancrage territorial et Natur'Adapt), consultez sa fiche, puis précisez si vous le respectez strictement (sinon, pourquoi et avec quelles différences).
- non : décrivez votre protocole (nom, ETP par cycle, description, objectif, période d'échantillonnage).

Si l'action est rattachée à un inventaire ou suivi déjà saisi dans le module « Mes inventaires et suivis », ses protocoles s'affichent en lecture seule : ils se modifient depuis la fiche du suivi ([§ 4.13.1](inventaires-suivis.md#4131-un-suivi-partagé-avec-la-fiche-dune-action)). Les postes et les financeurs proposés dans la programmation se définissent dans « Postes / RH / Financeurs » ([§ 4.3.1](parametrage.md#431-les-postes-ressources-humaines)).

La fréquence (ex. 2 fois par an), intégrée pour les actions de suivis, peut être appliquée automatiquement aux années et aux mois avec le bouton « Appliquer aux années ».

**Le mode de ventilation du budget** : Il définit le niveau de détail de la programmation :

| Mode de ventilation | Ce que vous saisissez |
|---------------------|-----------------------|
| **Pas de ventilation** | Un budget et un temps de travail globaux par année |
| **Par organisme** | Le budget et le temps réparti entre les organismes gestionnaires |
| **Par type de budget** | Un distinction du budget par type (fonctionnement / investissement) |
| **Par organisme + type de budget** | Les deux combinés |
| **Par type de budget + type de poste** | Fonctionnement / investissement, et temps de travail par poste |
| **Par organisme + type de budget + type de poste** | Le niveau le plus détaillé |

<p style="text-align:center"><em style="color:#025359;font-size:0.78rem">Figure 45 : Modes de ventilation budgétaire</em></p>

Trois cases complètent le mode de ventilation :

- « **Déclinaison par type de poste** » (au-dessus du tableau du temps de travail) : le temps de travail se saisit **poste par poste** (chaque ligne vise un poste). Décochée, il se saisit en un temps total, ou par organisme si le budget est ventilé par organisme. Elle est cochée d'office, et non décochable, dans les deux modes « + type de poste » ;
- « **Déclinaison par type de coût** » (tous les modes) : détaille le budget en coût salarial, coût stage, coût prestataire et autres coûts. Décochée, seuls les totaux sont saisis : fonctionnement et investissement quand le mode inclut le type de budget, le budget total sinon. Elle ne change pas la saisie du temps de travail ;
- « **Saisie automatique du coût salarial** » (coûts déclinés par type de coût **et** temps décliné par type de poste) : calcule le coût salarial à partir des jours saisis et du coût jour des postes ([§ 4.3.1](parametrage.md#431-les-postes-ressources-humaines)). Décochée — ou sans déclinaison par type de poste, faute de coût jour —, le coût salarial se saisit à la main.

**À la création d'une action**, le mode de ventilation, ces trois cases et le choix « **Par année** » / « **Globale sur la période** » (ci-dessous) reprennent ceux de la dernière action enregistrée du plan, ou de la version précédente si le plan n'a pas encore d'action. Le formulaire le dit sous le mode de ventilation ; vous pouvez les changer pour cette action.

**Sans ventilation par type de budget** (« Pas de ventilation », « Par organisme »), rien ne distingue le fonctionnement de l'investissement : ni le budget, ni le temps de travail (pas de catégorie de dépense), dans la saisie de l'action comme dans son suivi, sa fiche et ses exports.

**La saisie du budget et du temps de travail** se fait « **Par année** » (par défaut) ou « **Globale sur la période** ». En saisie globale, les années programmées restent cochées une à une (périodicité, mois), mais le budget et le temps de travail n'ont plus qu'une colonne « Période », pour toute la durée de l'action : c'est utile quand le budget d'une action est connu pour l'ensemble de sa période sans pouvoir être réparti par année. Les sous-modes de ventilation restent les mêmes. Passer d'une saisie à l'autre demande une confirmation, car une partie de la saisie est perdue :

- par année → globale : les montants et les jours des années sont **additionnés** dans la colonne « Période » ; la répartition par année disparaît ;
- globale → par année : la colonne « Période » est **vidée** ; les montants sont à ressaisir année par année.

Le temps de travail distingue le temps agent (gestionnaire) et le temps partenaire / bénévole (valorisé), sauf en « aucune ventilation » sans déclinaison par type de poste : le temps s'y réduit à un seul « Temps de travail total » par année, sans ligne supplémentaire. Quand le mode inclut le type de budget, chaque ligne porte une catégorie de dépense (fonctionnement, investissement, bénévolat partenariat) ; sinon, le temps d'un poste bénévole ou partenaire est valorisé d'office. Une nouvelle action reprend le paramétrage de ventilation (mode et trois cases) de la dernière action dont la programmation a été enregistrée dans le plan ; un message sous le **« Mode de ventilation »** indique de quelle action il vient. Lier une action existante à un indicateur ne compte pas. Un plan qui n'a encore aucune action reprend celui de sa version précédente. Le choix « par année » ou « globale sur la période » n'est pas repris.

Le formulaire propose deux boutons :

- **Enregistrer le brouillon :** sauvegarde votre saisie sans tout valider et vous laisse sur le formulaire (idéal pour saisir progressivement) ; l'action apparaît alors comme « Brouillon » dans les listes ;
- **Valider** : contrôle que tous les champs requis sont remplis, puis enregistre l'action.

Si vous quittez une fiche modifiée sans l'enregistrer (lien, « Annuler », bouton Précédent, fermeture de l'onglet), CICADA demande confirmation : « **Des modifications ne sont pas enregistrées. Quitter quand même et les perdre ?** ». Une fiche que vous n'avez pas modifiée se quitte sans question.

Une action se supprime depuis l'enjeu, après la confirmation « Supprimer l'action ». Ses indicateurs de réponse sont supprimés avec elle, sauf ceux qu'une autre action porte aussi. Si l'action ou l'un de ces indicateurs porte du suivi saisi (réalisation, mesures), la suppression vous montre ce suivi avant de l'effacer : voir [§ 4.5.1](enjeux.md#451-supprimer-un-élément-qui-porte-du-suivi).

!!! tip "Une action ne correspond à aucun type proposé :"

    Sélectionner un niveau supérieur auquel celle-ci peut se rattacher, à défaut d'être précisé à un niveau fin. Si aucune catégorie (même le niveau le plus large) ne permet d'intégrer votre action, choisissez « autre action de gestion ».

<figure markdown="span">
![Formulaire de saisie d'une action de gestion](../assets/figures/fig46.webp){ loading=lazy }
<figcaption>Figure 46 : Formulaire de saisie d'une action de gestion</figcaption>
</figure>

## 4.8.2. La fiche action

Chaque action peut être visualisée sous le format d'une fiche de consultation qui rassemble toutes ses informations de manière plus visuelle : indicateurs et métriques liés, description, protocole et objectifs, temporalité, acteurs, programmation (budget, détail des coûts, temps de travail, **bilan des coûts par financeur** : prévu sur l'action, réalisé total de toutes les années, écart, et financeurs apparus au seul suivi marqués « non prévu »), indicateurs de réponse, emprise spatiale et réalisation.

Depuis la fiche, vous pouvez :

- « **Voir dans le plan de gestion** » : ouvrir l'enjeu à l'endroit de l'action ;
- « **Voir le suivi de l'action** » ;
- « **Exporter ou imprimer** » : au format Impression / PDF (en choisissant les sections à inclure) ou Excel ;
- « **Modifier l'action** » (plan en brouillon).

<figure markdown="span">
![Fiche action](../assets/figures/fig47.webp){ loading=lazy }
<figcaption>Figure 47 : Fiche action</figcaption>
</figure>

## 4.8.3. Les types d'action à actualiser

Le référentiel des types d'action (codification Eden 62, Gestref) a des versions successives. L'administrateur de l'instance décide du passage d'une version à la suivante. À chaque changement de version, CICADA met à jour les actions déjà saisies, dans tous les plans, terminés compris :

- lorsque l'ancien type a un équivalent certain ou très probable, l'action le reçoit **automatiquement** ; sa catégorie d'action réserve, indépendante du référentiel, ne change pas. Ce changement vous est signalé, et vous pouvez le corriger ;
- sinon, l'action **garde son ancien type** en attendant votre choix : elle devient « à actualiser ». Les deux référentiels cohabitent le temps de la transition, mais seul le nouveau est proposé dans le sélecteur. Quand l'ancienne ligne a plusieurs équivalents, ils vous sont tous proposés.

Chaque référent d'un plan concerné reçoit **une seule notification** pour l'ensemble de ses plans, « Types d'action à actualiser », qui ouvre la page « Référentiels : éléments à actualiser ». Tant qu'il lui reste des actions à actualiser, un **bandeau en haut de toutes les pages** le rappelle, avec le nombre d'actions concernées et un lien « Choisir les nouvelles valeurs ». Le bandeau mentionne aussi, plus discrètement, les actions changées automatiquement. Il ne se ferme pas et disparaît de lui-même une fois tous les types choisis. La page du plan rappelle aussi le nombre d'actions de ce plan.

La page « Référentiels : éléments à actualiser » présente, plan par plan :

- **les actions dont le type est à choisir**, avec leur type actuel (ancien référentiel) et les équivalents proposés. Le bouton « Choisir le type » ouvre une fenêtre où chaque équivalent se choisit en un clic. Une recherche libre dans tout le référentiel reste possible : par code, mot du libellé, catégorie ou précision du type (taper « fauche » propose « Interventions mécaniques sur la végétation », qui la comprend), plusieurs mots à la fois, sans se soucier des accents ;
- en tête de chaque plan, le lien **« Ouvrir le plan de gestion »** et le bouton **« Accepter les propositions de ce plan »**, qui pose d'un coup la proposition des actions de ce plan n'ayant qu'un seul équivalent. Celles qui en ont plusieurs, ou qui deviendraient des suivis, attendent votre choix. Quand plusieurs plans ont des actions à actualiser, le bouton **« Accepter les propositions de tous les plans »**, en haut de la page, fait de même pour tous ;
- **les actions déjà actualisées**, avec la personne qui l'a fait et la date. Une action dont le choix a été « Repris du passage annulé » le précise : l'administrateur avait annulé le passage puis l'a appliqué de nouveau, et votre choix a été conservé. Il reste modifiable ;
- **les actions changées automatiquement** : si l'appariement ne convient pas, le bouton « Modifier » permet d'en choisir un autre.

Le type peut être choisi ou corrigé **même si le plan est validé ou archivé** : c'est la seule modification permise hors brouillon, et elle ne porte que sur le type et ce qui en découle. Si l'action **devient une action de suivi (CS)** sans avoir de suivi, la fenêtre pose les questions du suivi : rattacher un suivi existant, ou renseigner l'intitulé, l'objectif principal, la cible principale et le protocole du nouveau suivi. Comme dans le formulaire de l'action, une cible « Espèces et groupes taxonomiques » ouvre la saisie des taxons suivis, et une cible « Habitats et végétations » celle des habitats. Dans un plan en brouillon, le type peut aussi être choisi depuis le formulaire de l'action, où un encadré rappelle l'ancien type et les équivalents. Depuis la fiche action, le bouton « Choisir le nouveau type » ouvre la même fenêtre.

Les autres référentiels portés par les plans suivent la même règle quand ils changent de version : types de pression (PressRef), taxons (TaxRef) et habitats (HabRef) des enjeux et des suivis. La même page présente alors un onglet par référentiel. Les éléments à reprendre s'y choisissent de la même façon : équivalents proposés, recherche dans tout le référentiel, « Accepter toutes les propositions », et correction d'un changement automatique.

!!! tip "Le passage a été annulé : dois-je refaire mes choix ?"
    Non. Si l'administrateur annule un passage, vous en êtes prévenu par une notification « **Passage de référentiel annulé** », et les actions reprennent leur ancien type. Vos choix sont gardés : s'il applique de nouveau le passage, ils sont repris. Seules les actions modifiées entre-temps redeviennent à actualiser, avec une note qui le dit.

!!! tip "Une nouvelle version arrive avant que j'aie choisi : qu'advient-il de mes actions ?"
    Elles restent à actualiser, avec leur ancien type. Les équivalents qui vous étaient proposés sont traduits dans la nouvelle version, et la proposition est gardée quand elle y a un seul équivalent ; la note de l'action retrace les deux passages. La page indique « **En attente depuis le passage du** … » à côté de l'ancien type. Vous ne recevez qu'une notification, celle du nouveau passage.

!!! tip "Plusieurs référents sur la même action"
    Dès qu'un référent choisit le type d'une action, elle quitte la liste de tous, et les autres référents du plan reçoivent une notification de suivi qui se complète au fil des choix (une seule par plan, tant qu'elle n'est pas lue). Si quelqu'un a choisi le type pendant que vous le choisissiez, CICADA vous le signale et conserve son choix au lieu de l'écraser : rouvrez l'action pour le modifier si besoin.
