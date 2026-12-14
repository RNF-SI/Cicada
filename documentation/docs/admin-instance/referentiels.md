# 6.10. Changer de version d'un référentiel

<p class="lead">De quels référentiels s'agit-il ?</p>

Les plans s'appuient sur quatre référentiels nationaux : les types d'action (**Gestref**), les types de pression (**PressRef**), les taxons (**TaxRef**) et les habitats (**HabRef**). Ils évoluent : une nouvelle version renomme, regroupe ou scinde des codes. Les éléments déjà saisis dans les plans doivent alors suivre.

!!! tip "Mettre à jour CICADA change-t-il un référentiel ?"
    Non. Une nouvelle version d'un référentiel est livrée avec l'application, mais elle n'est **jamais appliquée d'elle-même** : tant que vous n'agissez pas, votre instance garde sa version en service. L'ordre est toujours le même : mise à jour de CICADA ([§ 6.9](mise-a-jour.md)), rien ne change ; puis votre décision sur cette page ; puis les choix des référents.

!!! tip "Comment savoir qu'une nouvelle version est arrivée ?"
    Après la mise à jour de CICADA qui l'apporte, chaque super admin reçoit **une seule** notification dans l'application, « **Nouvelle version disponible : …** », qui ouvre cette page (sans e-mail). Tant qu'une version livrée n'est pas en service, une pastille sur l'entrée « **Référentiels** » du menu d'administration en donne le nombre : elle reste tant que vous n'avez pas appliqué le passage. Les notes de version de la release l'annoncent aussi, dans une section « Nouvelle version de référentiel ».

## 6.10.1. La page « Référentiels »

Ouvrez *Administration › Référentiels*. La page présente un bloc par référentiel, avec :

- la version en service (« Version en service : ») ;
- les versions livrées avec l'application (« Versions livrées »), chacune avec la version dont elle part. Quand rien n'est livré, la page l'indique : « Aucune nouvelle version livrée avec cette version de CICADA. » Il n'y a alors rien à faire pour ce référentiel ;
- le passage en cours, s'il y en a un, et sa progression.

## 6.10.2. Passer à une nouvelle version

1. **Simuler.** Cliquez sur « **Simuler** » à côté de la version livrée. Un rapport indique le nombre de changements **sûrs** et **probables**, qui seront posés automatiquement, et le nombre d'éléments **à arbitrer**, qui garderont leur ancienne valeur en attendant le choix des référents. Un tableau détaille ces nombres plan par plan. Le rapport signale aussi les actions qui deviendraient des suivis (CS) : celles dont le changement est sûr ou probable y passent automatiquement, sans suivi rattaché ; pour les autres, le référent répond aux questions du suivi en choisissant le type. Il signale enfin les plans qui n'ont ni référent ni administrateur à prévenir. Si des éléments attendent encore le choix d'un référent depuis le passage précédent, le rapport l'annonce (« … attendent encore un choix du passage vers … depuis le … »), plan par plan, avec le nombre d'éléments qui gardent un équivalent proposé et de ceux qui perdent leur suggestion ([§ 6.10.6](#6106-une-version-arrive-avant-la-fin-de-la-précédente)). Rien n'est écrit : vous pouvez simuler autant de fois que vous le voulez.
2. **Choisir le mode de notification.** Par défaut, les référents qui ont des choix à faire reçoivent une notification dans l'application et un e-mail. Cochez « **Notifications dans l'application seulement** » pour ne pas envoyer d'e-mail.
3. **Appliquer.** Le bouton « **Appliquer le passage** » n'est actif qu'après une simulation. Une fenêtre récapitule le passage et le nombre de changements ; confirmez. C'est seulement à ce moment que les plans changent :
    - correspondance **sûre** ou **probable** : le nouveau code est posé d'office. Le référent peut le corriger ensuite, même dans un plan validé ou archivé ;
    - correspondance **à arbitrer** (plusieurs équivalents possibles, ou aucun) : l'élément garde son ancien code, marqué « à actualiser », avec les équivalents proposés.
4. **Laisser les référents choisir.** Ils sont prévenus, et un bandeau s'affiche en haut de toutes leurs pages tant qu'il leur reste des choix à faire. La page « Référentiels : éléments à actualiser » liste ce qui les attend ; quand un élément n'a qu'un équivalent, ils peuvent accepter toutes les propositions d'un coup ([§ 4.8.3](../referent/actions.md#483-les-types-daction-à-actualiser)).

Tous les plans de l'instance sont concernés, y compris les plans validés et archivés.

## 6.10.3. Suivre la transition

Une fois le passage appliqué, le bloc du référentiel indique la date du passage, puis sa progression : combien d'éléments attendent encore le choix d'un référent, combien ont été changés automatiquement, combien ont été actualisés par les référents.

Pendant ce temps, les éléments non encore actualisés gardent leur ancienne valeur : les deux versions cohabitent. Seule la nouvelle version est proposée dans les sélecteurs.

Tant que des éléments attendent un choix, le bouton « **Voir les plans en attente** » affiche, plan par plan, le nombre d'éléments en attente et les personnes prévenues (référents du plan, à défaut administrateurs de ses organismes gestionnaires). Un plan sans personne à prévenir est signalé en rouge : « **Personne : ni référent ni administrateur d'organisme** ». Désignez-lui un référent, sinon ses éléments resteront en attente. Le nom du plan ouvre la page « Référentiels : éléments à actualiser » limitée à ce plan.

Le bouton « **Relancer les référents** » envoie à chaque personne concernée **une** notification de rappel, avec un e-mail, qui compte ses éléments en attente, tous plans confondus. Relancez-les avant d'appliquer une version suivante : les éléments encore en attente le resteront, avec des équivalents traduits ([§ 6.10.6](#6106-une-version-arrive-avant-la-fin-de-la-précédente)), mais il vaut mieux que les choix soient faits.

## 6.10.4. Annuler un passage

Le bouton « **Annuler le passage** » ramène l'instance à la version de départ, après confirmation. **Les choix et corrections déjà faits par les référents sont défaits**, mais gardés : la fenêtre de confirmation en donne le nombre et demande de cocher « **J'ai compris que ces choix seront défaits jusqu'à une nouvelle application du passage** ». Les suivis créés lors de ces choix restent en place.

Chaque référent concerné reçoit une notification dans l'application, sans e-mail, « **Passage de référentiel annulé** » : elle lui dit que ses choix sont conservés, ou qu'il n'a plus rien à actualiser pour l'instant. Les notifications du passage annulé disparaissent.

**Si vous appliquez de nouveau le passage vers la même version**, les choix sont repris : l'élément reçoit la valeur choisie, avec le nom de son auteur et la date d'origine. Un choix n'est pas repris quand l'élément a été modifié depuis l'annulation, quand la valeur choisie n'existe plus dans la version, ou quand le suivi qu'une action avait reçu à ce moment a été supprimé : l'élément est alors de nouveau à actualiser, et une note dit pourquoi. La simulation annonce combien de choix seront repris et combien ne peuvent plus l'être.

Seul le dernier passage appliqué s'annule. Si une version suivante a été appliquée depuis, annulez-la d'abord.

**Si vous appliquez ensuite une autre version**, partie de la même version que le passage annulé, les choix faits dans ce passage sont repris quand la nouvelle version leur donne un seul équivalent ; la note de l'élément indique « Repris du passage annulé vers … ». Les autres sont à refaire.

## 6.10.5. D'où part votre instance

Toutes les instances ne sont pas dans la même version. Une version livrée contient une table de correspondance pour chaque version de départ prévue, et la page indique la version dont elle part.

- si votre version en service est prévue, la simulation s'appuie sur sa table ;
- sinon, la page l'annonce : « Cette instance est en retard de plusieurs versions… ». Vous pouvez quand même passer, mais **sans aide** : aucun changement n'est posé d'office, et chaque élément dont le code n'existe plus est à actualiser à la main par les référents.

**Types d'action : Gestref V1.** Gestref V1 part de la « Codification unique Eden 62 » : une instance dans cette version y passe directement.

- Le quatrième niveau de Gestref n'est pas proposé comme type d'action : il sert à la **recherche**. Dans une fiche action, taper « fauche » propose « Interventions mécaniques sur la végétation » et indique « Comprend : Fauche » ;
- si votre version en service s'appelle « Gestref bêta (octobre 2026) », il s'agit d'une version d'essai. Passez à Gestref V1 : les actions que la version d'essai avait converties d'office sont reclassées à partir de leur type d'origine, et les types choisis par vos référents sont conservés et traduits.

## 6.10.6. Une version arrive avant la fin de la précédente

Une nouvelle version peut être livrée alors que des référents n'ont pas encore choisi tous les nouveaux codes de la précédente. Vous pouvez l'appliquer : rien n'est perdu.

- **Les éléments en attente le restent.** Ils gardent leur valeur d'origine. Les équivalents qui leur étaient proposés sont traduits par la table de la nouvelle version, dans le même ordre ; la proposition est gardée quand elle y a un seul équivalent. Un équivalent qui n'existe plus est retiré, et la note de l'élément le dit. Si la version livrée a une table qui part directement de la version d'origine de l'élément, c'est elle qui sert.
- **Les référents ne reçoivent qu'une notification**, celle du nouveau passage, qui compte les éléments déjà en attente. Leur page indique « **En attente depuis le passage du** … ».
- **Un élément dont la valeur vient d'une version plus ancienne** (repris d'un ancien classeur, par exemple) suit les tables des versions successives jusqu'à la nouvelle. Il reçoit sa valeur d'office si chaque étape est sûre ou probable et mène à un seul équivalent ; sinon il est à actualiser.
- **Annuler le nouveau passage** remet ces éléments en attente dans la version précédente, avec leurs équivalents d'alors.

Pour cela, chaque passage garde en base les tables de correspondance de sa version : seul le dossier de la dernière version est livré avec CICADA. Les versions appliquées avant cette évolution les reçoivent à la mise à jour de l'instance, sans geste de votre part.

