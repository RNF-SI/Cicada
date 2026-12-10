# 4.13. Le module Mes inventaires et suivis

**Le module « Mes inventaires et suivis » recense les inventaires et suivis scientifiques, qu'ils soient inscrits ou non dans un plan de gestion.** Il s'ouvre depuis la page d'accueil de l'outil, sur la page « Inventaires et suivis scientifiques ». La liste peut être filtrée par statut, par site et par date de début (« Début à partir du »), et interrogée par la barre de recherche. « **Détails fiche** » ouvre la fiche d'un suivi, qui indique notamment le plan de gestion lié et le nombre d'actions qui s'y rattachent.

Le bouton « **Ajouter un inventaire/suivi** » ouvre le formulaire « Nouveau suivi / inventaire » : intitulé, type d'action (un type CS du référentiel), inscription ou non dans le plan de gestion, indicateur suivi, objectif et cible principaux (et secondaires), taxons ou habitats suivis, date de lancement, statut, fréquence, protocoles (« Ajouter un protocole » : plusieurs possibles, standardisés ou non) et bancarisation de la donnée. Ce formulaire s'utilise aussi de façon autonome, pour décrire un suivi sans passer par la saisie d'un plan de gestion.

Pour un protocole non standardisé, la liste « **Période de suivi** » commence par « **Tout sélectionner** » : un clic coche les douze mois, utile pour un suivi mené toute l'année. Quand tous les mois sont cochés, la même ligne devient « **Tout désélectionner** » et les décoche tous.

Le bouton « **Générer** » télécharge la liste au format Excel (« inventaires-suivis-*date*.xlsx »), telle qu'elle est affichée : mêmes filtres, même recherche, toutes pages confondues. Une ligne par inventaire ou suivi : intitulé, type d'action, statut, plan de gestion, sites et nombre d'actions liées, objectifs, cibles, taxon et habitats, indicateur, protocoles, dates, fréquence, outils de bancarisation et de saisie, transmission de la donnée, prix indicatif et commentaires.

## 4.13.1. Un suivi partagé avec la fiche d'une action

Une action de suivi (type CS) d'un plan de gestion porte un inventaire ou suivi ([§ 4.8.1](actions.md#481-la-saisie-dune-action-de-gestion)). Ce suivi est **le même** dans la fiche de l'action et dans ce module : il n'existe qu'une fois, et ce que vous modifiez à un endroit se retrouve à l'autre.

Dans le formulaire de l'action, la question « **Inventaire ou suivi déjà saisi dans le module Mes inventaires et suivis ?** » décide du lien :

- « Oui » : choisissez le suivi dans la liste, qui propose les suivis du même type d'action. Ses protocoles s'affichent alors en lecture seule dans l'action : ils se modifient depuis la fiche du suivi, dans ce module ;
- « Non » : renseignez l'intitulé et le détail du suivi dans l'action. Le suivi est créé avec l'action et apparaît dans ce module. Répondre « Non » sur une action qui était rattachée à un suivi existant crée un **nouveau** suivi : celui déjà partagé n'est pas modifié.

**La fiche de l'action fait référence.** Le suivi prend le type d'action de l'action. Le module demande les mêmes informations obligatoires que la fiche de l'action : intitulé, type d'action, objectif principal, cible principale, et si le protocole est standardisé (avec, le cas échéant, le protocole choisi) ; le reste est facultatif. Une action qui cesse d'être une action de suivi (son type n'est plus CS) se détache de son suivi, qui reste dans ce module.

Un suivi rattaché à un plan de gestion ne se modifie, comme le reste du plan, que lorsque ce plan est en brouillon. Un suivi autonome, sans plan, se modifie à tout moment.

<figure markdown="span">
![Module Inventaires et suivis scientifiques](../assets/figures/fig56.webp){ loading=lazy }
<figcaption>Figure 56 : Module Inventaires et suivis scientifiques</figcaption>
</figure>
