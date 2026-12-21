# 16. Arborescence d'un plan de gestion

## En bref

- L'arborescence est le cœur d'un plan : elle relie ce que l'on veut préserver (enjeux et facteurs clés de réussite) à ce que l'on fait (actions) et à ce que l'on mesure (indicateurs).
- Chaque enjeu ou FCR se décline en **deux branches** : la vision à long terme (OLT → NE → indicateur d'état) et la stratégie opérationnelle (facteur → pression → OO → RA → indicateur de pression).
- Tout utilisateur lié au plan la lit ; seuls les référents et gestionnaires l'écrivent, plan en brouillon (#610, #248).
- Une suppression qui emporterait du suivi réalisé est refusée (409, #829).

## Règles

### Les deux branches

```mermaid
flowchart TD
    E[Enjeu ou FCR] --> OLT[Objectif à long terme] --> NE[Niveau d'exigence] --> IE[Indicateur d'état]
    E --> F[Facteur d'influence] --> P[Pression]
    P --> OO[Objectif opérationnel]
    E --> OO
    OO --> RA[Résultat attendu] --> IP[Indicateur de pression]
    IE --> M[Métriques et mesures]
    IP --> M
    M --> A[Actions]
    A --> IR[Indicateurs de réponse]
```

| Niveau | Modèle | Rôle |
|--------|--------|------|
| Enjeu / FCR | `Enjeu` (catégorie `ENJEU` ou `FCR`, `is_enjeu()` / `is_fcr()`) | Ce que le plan protège, ou ce qui conditionne sa réussite |
| Facteur d'influence, pression | `FacteurInfluence`, `Pression` | Ce qui agit sur l'enjeu (pressions typées PressRef : un code principal `id_type_pression`, seul retenu pour les regroupements — Bilan, exports par catégorie, exploration —, et des codes complémentaires `types_pression_complementaires` / `CorPressionTypePression`, #929, recopiés avec la pression et repris par le classeur d'arborescence, colonne « codes PressRef complémentaires » séparés par « ; ») |
| OLT, NE | `ObjectifLongTerme`, `NiveauExigence` | État visé à long terme et seuil mesurable |
| OO, RA | `ObjectifOperationnel`, `ResultatAttendu` | Réponse opérationnelle à une pression, et résultat attendu |
| Indicateur | `Indicateur` (`type_indicateur` : ÉTAT, PRESSION, RÉPONSE) | Ce que l'on suit |
| Métrique, mesure | `Metrique`, `Mesure` | La grandeur et ses valeurs datées |

Les liens transverses sont des tables `Cor…` : un facteur ou un OO peut servir plusieurs enjeux (`CorFacteurEnjeu`, `CorOoEnjeu`), un OO répond à des pressions (`CorOoPression`). Une pression garde son facteur d'origine (`Pression.id_facteur_influence`) et peut être liée à d'autres facteurs du même plan (`CorPressionFacteur`, qui porte son ordre sous chacun, #932) : tout parcours « facteur → pressions » passe par `pressions_du_facteur()`, et « pression → enjeux » par `enjeu_ids_de_la_pression()` (`models_enjeux.py`), sinon la pression liée et son sous-arbre disparaissent sous l'autre facteur. Un OO de FCR relié à aucune pression déclenche une alerte persistante dans « Stratégie opérationnelle » (#731).

**Pressions propres à certains enjeux (#953).** Pour l'utilisateur, un facteur lié à plusieurs enjeux est un seul facteur dont les pressions peuvent différer d'un enjeu à l'autre. En base, il n'y a pas de relation à trois : le facteur est alors porté par plusieurs lignes `FacteurInfluence` du même `groupe` (UUID), une par jeu de pressions, et les pressions communes sont liées entre ces lignes par `CorPressionFacteur`, jamais copiées. Aucun parcours de l'arbre, export ni calcul ne change. Toute la règle est dans `apps/plans/facteur_variantes.py`, à ne pas réécrire : `repartir()` (enjeux sous lesquels une pression apparaît), `lier_a_un_enjeu()` (avec le choix des pressions), `propager()` (intitulé et description identiques sur toutes les lignes), `detacher()` (« dupliquer pour cet enjeu » : nouveau groupe), `regrouper()` (avant une suppression partout), `fusionner()` (deux lignes au même jeu de pressions redeviennent une). Trois invariants : les lignes d'un groupe ont le même intitulé et la même description ; un enjeu porte au plus une ligne d'un groupe (`CorFacteurEnjeu.save()` le refuse) ; deux lignes d'un groupe n'ont jamais le même jeu de pressions. Ce qui compte « les enjeux d'un facteur » ou « un facteur par document » raisonne donc par groupe (`enjeu_ids_du_groupe()`, `_documents_facteurs()` de l'index de recherche ; à l'écran `enjeux-list/facteur-groupe.ts`, qui calcule aussi l'arborescence actuelle et proposée montrée par `app-arbo-apercu` avant chaque geste : répartition, modification du facteur, suppression d'un facteur lié ou d'une pression présente à plusieurs endroits). Une copie de facteur prend un nouveau groupe ; une copie de version garde les groupes entre copies sans lier les deux plans. Routes : `POST pressions/{id}/repartir/` (`facteur_id`, `enjeu_ids`), `enjeu_ids` à la création d'une pression, `pression_ids` sur `facteurs-influence/{id}/link/`, `POST facteurs-influence/{id}/detacher/`, `DELETE facteurs-influence/{id}/?variantes=1` (toutes les lignes du groupe). L'export au format d'import écrit chaque ligne comme un facteur : réimporté, le plan a des facteurs de même intitulé mais indépendants.

**Un OO tient à son enjeu par deux chemins** (#337) : par ses pressions (OO → pression → facteur → enjeux), ou directement (`ObjectifOperationnel.id_enjeu`, `Enjeu.objectifs_operationnels_directs`) quand un FCR est saisi sans facteur ni pression. Tout parcours de l'arborescence suit **les deux** — tableau d'arborescence, numérotation des actions, copie d'une version, exports — et un OO déjà rencontré sous une pression n'est pas répété. Les actions d'un plan se listent par `plan_operation_ids()` (`apps/plans/access.py`), jamais par un filtre réécrit. Un parcours qui ne suit que les pressions perd l'OO, son résultat attendu, ses indicateurs et ses actions (#931 : ils manquaient au tableau, à la liste des actions, et n'étaient pas copiés dans une nouvelle version ; la migration `plans.0166` a complété les versions en brouillon créées avant le correctif et prévenu les référents des versions validées, laissées telles quelles). Dans le tableau, l'OO direct est l'enfant de son FCR ; l'écran laisse vides les colonnes « facteur » et « pression » (`mindmapOffset()`, `core/models/mindmap.model.ts`). Un OO rattaché à **plusieurs couples facteur / pression** d'un même enjeu n'est pas répété sous chacun (#948) : le serveur en fait un nœud `liens_oo` (ses couples dans `liens`, l'OO en seul enfant), affiché par l'écran avec les couples empilés à gauche de l'OO. **Les OO guident l'ordre des lignes** (retour #948 / #960) : `strategie()` (`apps/plans/strategie_enjeu.py`) donne les OO de l'enjeu dans l'ordre de l'écran des enjeux (`CorOoEnjeu`, sinon `ordre`), chacun une fois avec ses couples facteur / pression, puis ce qui n'a pas d'objectif (pression sans OO, facteur sans pression), en fin d'enjeu. Le tableau (`mindmap`) et son export (`_collect_bottom()`, [19-exports-imports.md](19-exports-imports.md)) en partent tous les deux : deux OO qui se suivent sous le même couple partagent ses cases, un facteur revient plus bas si un autre s'intercale, un OO rattaché directement à l'enjeu prend sa place dans l'ordre.

**Une action se lit une fois sous son indicateur.** Le formulaire rattache une action à son indicateur (`Operation.id_indicateur`) même quand elle passe par une de ses métriques (#367/#398). Tout parcours qui liste les actions d'un indicateur ne garde donc, au niveau de l'indicateur, que celles qu'aucune de ses métriques ne porte : tableau d'arborescence dans ses deux sens (#936), export de l'arborescence (`_leaf_rows_for_indicateurs()`), liste des actions (`serializers_operations.py`). Sinon l'action apparaît deux fois, sous la métrique et sous l'indicateur. Retirer un lien action ↔ métrique (`remove-metrique`, ou les métriques de la fiche action) recale ce rattachement direct quand il venait de la métrique retirée : l'action passe sous l'indicateur de sa première métrique restante, sinon elle resterait affichée sous l'ancien (`apps/plans/indicateur_direct.py`, #964 ; reprise des actions déjà déliées par la migration `plans.0171`). Une action sans métrique garde son indicateur.

Un enjeu porte aussi ses taxons (TaxRef), habitats (HabRef), objets géologiques et documents (`CorEnjeu…`).

### Métriques et grilles de scores

- Une métrique a un **format** (valeur simple ou grille, nomenclature `FORMAT_METRIQUE`), une unité, un sens de variation et un état de référence.
- Sa **grille de scores** (`MetriqueScoreBlock`) range une valeur dans l'un des niveaux « Très mauvais » à « Très bon ». Les règles de la grille sont centralisées dans `apps/plans/grille_metrique.py` (`erreurs_grille()`), utilisées par le serializer et l'import.
- **Inclusivité des bornes** d'une grille numérique : seule la borne supérieure d'un palier porte un drapeau (`score_N_sup_inclusive`) ; la borne inférieure se lit sur le drapeau du voisin **actif** de valeur inférieure — le premier niveau non décoché, précédent en sens croissant, suivant en décroissant (#917). Lu sur un niveau « non utilisé », la valeur limite n'appartenait à aucun niveau. Une seule règle par côté : `inclusivite_palier()` (`apps/plans/metrique_seuils.py`, exports et calcul du score) et `inclusiviteBornes()` (`shared/utils/metrique-bornes.ts`, affichages et score à l'écran).
- Le **score automatique d'un indicateur** pour une année (`auto-score/`, qui pré-remplit la saisie annuelle) est la moyenne des scores de ses métriques pondérée par `ponderation` (1 par défaut). Pour chaque métrique, il retient la mesure la plus récente de l'année, sinon la plus récente toutes années. Une métrique sans score n'entre pas dans la moyenne. Le niveau s'obtient par `arrondi_score()` (`views_indicateurs.py`) : arrondi au plus proche, x,5 vers le haut, borné à 1-5, comme l'écran (`Math.round`). La répartition des indicateurs du Bilan utilise le même arrondi (#867).
- Les indicateurs de **réponse** se rattachent aux actions et se saisissent dans leur fiche ; ils ne comptent pas dans le Bilan des indicateurs.
- **Trois sortes d'indicateurs, une seule règle pour les nommer** : `sorte_indicateur()` / `libelle_sorte_indicateur()` (`models_indicateurs.py`). Le **type saisi** fait foi ; **sans type** — le cas de tout indicateur créé à l'écran —, la place qualifie : sous un niveau d'exigence, indicateur d'**état** ; sous un résultat attendu, indicateur de **pression**. Un indicateur de **réponse** porte toujours le type `REPONSE`, posé à sa création dans l'action (`create-indicator` refuse si la nomenclature manque) : rangé sous le parent de son action pour le contexte, il n'est ni l'un ni l'autre. Lire le seul type fait d'un indicateur d'état un indicateur sans sorte ; lire la seule place fait d'un indicateur de réponse un indicateur d'état. Suivent cette règle : le Bilan (`bilan_filtres.type_indicateur()`), les métriques liées d'une action (`indicateur_type`, d'où l'en-tête de la fiche d'action), l'évaluation globale d'un indicateur, l'index et la fiche publique de l'exploration. Tout affichage qui parcourt l'arborescence par ses indicateurs écarte les indicateurs de réponse : arborescence de l'enjeu (#477), tableau d'arborescence dans ses deux sens (`access.ids_indicateurs_reponse()`), dont la branche des résultats attendus se nomme `pression`.
- **Niveau « non utilisé » d'une grille numérique.** Une valeur limite s'écrit deux fois (borne sup du niveau de gauche, borne inf du prochain niveau actif à droite). Cocher ou décocher un niveau recale donc les bornes sur les limites affichées (`MetriqueBlockComponent.relierBornes()`) : sinon une borne que l'écran ne montre plus part à l'enregistrement, refusée dès qu'elle atteint la borne sup du même niveau.
- **Pastilles « Métriques associées » d'une action** : un clic mène à la ligne de la métrique (`allerAMetrique()`), en ouvrant d'abord l'enjeu qui la porte s'il n'est pas affiché ; l'ancre `metrique-<id>` est aussi celle des liens du tableau d'arborescence.

### Codes affichés

Les enjeux, FCR, OLT, OO et actions ont un code calculé (« Enjeu 2 », « FCR 1 », « CS3 »…) d'après leur rang dans le plan. Les actions prennent le préfixe de leur catégorie d'action réserve, sinon de leur type d'action ; le numéro peut être fixé à la main (`numero_manuel`).

### Lecture et écriture

- Tout utilisateur lié au plan lit toute l'arborescence (#610), un plan validé s'ouvre en lecture d'exploration à tout utilisateur connecté, sans données sensibles (#683).
- Seuls les référents du plan et les gestionnaires écrivent, et **seulement en brouillon** (#248). Voir [23. Rôles et droits](23-droits.md).
- **Créations en ligne** (#864) : un seul envoi à la fois par formulaire (`unSeulEnvoi(cle, () => requete)`, `envoiEnCours(cle)` désactive le bouton) — un double clic sur « Enregistrer » ou « Je n'ai pas de… » ne crée pas deux éléments. Tout nouveau formulaire de création de la page passe par là.
- Le périmètre de lecture est centralisé dans `apps/plans/access.py` (`scope_by_plan()`), à réutiliser dans tout nouveau ViewSet.
- Chaque modèle de l'arborescence porte `get_plan_de_gestion()` : c'est par elle que le verrou brouillon (`CanModifyOnlyDraftPlan`) et le droit d'écrire retrouvent le plan. Les ViewSets de l'arborescence portent `IsReferentOrReadOnly` + `CanModifyOnlyDraftPlan`. Mesures et réalisations n'ont pas le verrou : elles se saisissent sur un plan validé. Détail : [14. Plans § Verrouillage](14-plans.md#verrouillage-et-suppressions).

### Supprimer

- Supprimer un enjeu, un facteur, une pression, un OLT, un NE, un OO, un RA, un indicateur, une métrique ou une action est refusé (**409 `porte_du_suivi`**) si la cascade emporterait du suivi réalisé : `SuppressionSansPerteDeSuiviMixin` (`apps/plans/suivi_porte.py`, #829). Les `unlink` qui suppriment le dernier rattachement d'un facteur ou d'un OO font le même contrôle (`refuser_si_suivi()`). Une action tient à l'arborescence par ses métriques (M2M) : celle que la suppression laisserait sans métrique ni suivi du plan (`actions_detachees()`, #885) bloque la suppression si elle porte du suivi, et part sinon avec l'élément (`supprimer_sans_orphelines()`, aussi dans la purge de l'import « Remplacer »). La réponse dit ce qui porte du suivi ; sur un brouillon, elle propose une nouvelle version du plan plutôt qu'un effacement impossible depuis l'écran (#901).
- Le prévu (programmation, ajustements annuels) part avec l'action.
- **Pas d'orphelin** : un facteur ou un OO tient à ses parents par une table de liaison, que la cascade efface sans lui. Les signaux de `apps/plans/signals.py` suppriment le facteur qui n'est plus lié à aucun enjeu (#552) et l'OO qui n'a plus ni pression ni enjeu direct (#832), avec leur sous-arbre — quel que soit le geste : suppression d'une pression, d'un facteur, d'un enjeu, d'un plan, `unlink`, purge de l'import. La garde du suivi les compte (`_orphelins_par_signal()` dans `suivi_porte.py`, relevé jusqu'à stabilité). Les orphelins antérieurs sont nettoyés par la migration `plans.0159`.
- **Indicateur de réponse** (#970) : il appartient à l'action dans laquelle il a été saisi et tient à elle par sa métrique (`CorOperationMetrique`). Supprimer l'action supprime ceux qu'aucune autre action ne porte (signal `supprimer_indicateurs_reponse_de_l_action`, sur la seule suppression d'une action : délier une métrique, #964, n'y touche pas). Règles dans `apps/plans/indicateurs_reponse.py` (`sans_action()`, `de_ces_actions()`) ; la garde du suivi les compte (`_orphelins_par_signal()`), et un 409 nomme l'indicateur quand sa métrique n'a pas de nom. Les indicateurs de réponse déjà sans action et sans suivi sont supprimés par la migration `plans.0175` ; ceux qui portent du suivi restent, et aucun export ne les écrit.
- **Pression liée** (#932) : supprimer son facteur d'origine ne la supprime pas ; elle passe sous un autre de ses facteurs (`on_delete=garder_les_pressions_liees`, mise à jour programmée dans le `Collector`, donc sans effet pendant la simulation de la garde du suivi). Retirée de son dernier facteur (`unlink`), elle est supprimée avec les garde-fous d'une suppression. À l'écran, le sélecteur de pressions d'un OO ne la propose qu'une fois, dans un groupe qui nomme tous ses facteurs (`regrouperPressions()`, `enjeux-list/oo-pressions.ts`), et le résumé de l'OO cite tous ses facteurs (`PressionLightSerializer.facteurs_influence_libelles`, `facteursDeOO()`).
- **Enfant partagé** (#585) : un RA, un indicateur ou un OO de FCR qui reste lié à un autre parent ne part pas avec son parent porteur — il change de porteur avant la suppression (`reattacher_partages()`, `suivi_porte.py`, appelé par `supprimer_sans_orphelines()` et par le signal des OO orphelins, #832). Le `Collector` arrêtant sa liste avant tout signal, ce rattachement doit précéder `delete()`.
- **Le refus se confirme (#919)** : sur un brouillon, le 409 porte `confirmation` (`effacer_suivi`), le paramètre d'URL à renvoyer. `?effacer_suivi=1` supprime l'élément avec son suivi, actions suivies détachées comprises, et inscrit au journal du plan ce qui a été effacé (`_journaliser_suivi_efface()`). La confirmation ne dispense ni du droit d'écrire le plan ni du verrou brouillon. Le remplacement de toute l'arborescence par import (#907) ne se confirme pas.
- Écran : `suiviEmporteInterceptor` (`core/interceptors/`) ouvre la fenêtre de confirmation (liste du suivi, case « Je comprends… »), chargée à la demande pour rester hors du paquet initial (il reconnaît le refus par `shared/utils/suivi-emporte.ts`, sans dépendance), et rejoue la requête confirmée ; annulée, l'appel se termine sans réponse ni erreur — un flux composé (`forkJoin`) doit le prévoir (`defaultIfEmpty`, cf. `enregistrerMetriques()`). `ouvrirSiSuppressionRefusee()` reste dans les gestionnaires d'erreur pour un refus qui ne se confirme pas.

### Copier, lier, importer

- **Lier** : un même facteur, OO, RA, niveau d'exigence ou indicateur sert plusieurs parents (`POST …/link/` et `…/unlink/` sur `FacteurInfluenceViewSet`, `PressionViewSet` (#932, `copy/` aussi), `ObjectifOperationnelViewSet`, `ResultatAttenduViewSet`, `NiveauExigenceViewSet` (#963, `copy/` aussi), `IndicateurViewSet`). Un NE partagé suit le modèle du RA (#585) : son OLT porteur (`NiveauExigence.id_olt`) sert au plan, aux droits, à la numérotation, au Bilan et à l'index de recherche ; `CorNeOlt` (qui contient toujours le porteur) sert l'affichage sous chaque OLT — arborescence, tableau d'arborescence, exports « Arborescence » (présentation) et Word. L'export au format d'import garde le porteur seul, l'import ne connaissant pas le partage. C'est une seule entité partagée : la modifier la modifie partout. Délier le dernier rattachement d'un facteur ou d'un OO le supprime (d'où le contrôle du suivi ci-dessus) ; un indicateur ne se délie pas de son parent porteur (`id_ne` / `id_resultat_attendu`), il se déplace (`move`) ou se supprime.
- **Copier** une branche ou un élément vers un autre endroit du plan : `ElementCopyService` (`apps/plans/element_copy.py`). La copie part sans lien `origine`, donc sans suivi.
- **Nouvelle version** du plan : tout le contenu est copié (`PlanDuplicationService.copy_content()`) et chaque action, indicateur, métrique et poste copié pointe sur son original (`origine`) — c'est ce lien qui fait passer le suivi d'une version à l'autre au même rang (#803). Voir [14. Plans § Versions et rangs](14-plans.md#versions-et-rangs).
- **Import Excel** de l'arborescence et réimport : voir [19. Exports et imports](19-exports-imports.md).

### Performance de la page de l'arborescence

Certaines éditions en ligne dans `enjeux-list` ne rechargent pas tout le plan : après la réponse de l'API, le signal `planEnjeuxData` et le cache d'`EnjeuService` sont mis à jour sur place (`patchPlanEnjeuxData()`, `mapEnjeuInResponse()`, `EnjeuService.updatePlanEnjeuxCache()`). C'est le cas du libellé ou de la description d'un facteur (non lié : un facteur lié recharge le plan, #953), de la création, de la modification et de la suppression d'un OLT, et du lien ou de la déliaison d'une action avec une métrique (`updateMetriqueOperations()`). Le reste (pressions, enjeux, NE, OO, indicateurs, actions…) rappelle `loadPlanData()`.

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/plans/models_enjeux.py` | Enjeu / FCR, facteurs, pressions, OLT, NE, OO, RA et tables `Cor…` |
| `backend/apps/plans/models_indicateurs.py` | Indicateurs, métriques, blocs de scores, mesures |
| `backend/apps/plans/grille_metrique.py` | Règles de la grille de scores (`erreurs_grille()`) |
| `backend/apps/plans/views_enjeux.py`, `views_indicateurs.py`, `serializers_enjeux.py`, `serializers_indicateurs.py` | API de l'arborescence |
| `backend/apps/plans/access.py`, `permissions.py` | Périmètre de lecture, verrou brouillon |
| `backend/apps/plans/suivi_porte.py` | Refus d'une suppression qui emporterait du suivi |
| `backend/apps/plans/element_copy.py` | Copie d'un élément dans le plan |
| `backend/apps/plans/facteur_variantes.py` | Pressions propres à certains enjeux sous un facteur lié (#953) |
| `backend/apps/plans/models_operations.py` (`compute_code_prefix()`), `serializers_operations.py` (`compute_operation_codes_for_plan()`) | Codes affichés des actions |
| `frontend/src/app/features/plans/enjeux/` | `enjeux-list` (page de l'arborescence), formulaires d'enjeu, de FCR, d'action |

## Tests

- `backend/tests/integration/test_api_enjeux.py`, `test_api_indicateurs.py`, `test_api_oo_ra.py`, `test_api_facteur_unlink.py`, `test_pression_facteurs_lies_932.py`, `tests/apps/plans/test_facteur_pressions_par_enjeu_953.py`, `test_api_element_copy.py`, `test_api_operation_code.py`
- `backend/tests/apps/plans/test_models_enjeux.py`, `test_indicateur_scoring.py`, `test_oo_numeros.py`, `test_ra_partage_oo.py`, `test_indicateur_partage_parents.py`, `test_element_copy.py`
- `backend/tests/integrite/test_suppression_suivi.py`
- `backend/tests/apps/plans/test_sorte_indicateur.py` (état, pression, réponse : la sorte d'un indicateur à l'écran, au Bilan et dans l'exploration)
- E2E : `frontend/e2e/tests/features/enjeux*.spec.ts`, `enjeu-forms.spec.ts`

## Page d'aide liée

Notice référent : [Les enjeux et leur contenu](../../documentation/docs/referent/enjeux.md), [Lier ou copier un élément](../../documentation/docs/referent/lier-copier.md), [Les indicateurs et les métriques](../../documentation/docs/referent/indicateurs-metriques.md), [Le tableau d'arborescence](../../documentation/docs/referent/tableau-arborescence.md).

---

← [Import en masse de sites](15-import-masse.md) | [Index](../FONCTIONNALITES.md) | [Actions de gestion et programmation](17-actions.md) →
