# 16. Arborescence d'un plan de gestion

L'arborescence est le cœur d'un plan : elle relie ce que l'on veut préserver (les enjeux) à ce que l'on fait (les actions) et à ce que l'on mesure (les indicateurs).

> Usage pas à pas : notice référent, [§ 4.5 Les enjeux](../../documentation/docs/referent/enjeux.md), [§ 4.6 Indicateurs et métriques](../../documentation/docs/referent/indicateurs-metriques.md), [tableau d'arborescence](../../documentation/docs/referent/tableau-arborescence.md).

## Les deux branches

```
                         Plan de gestion
                    ┌──────────┴───────────┐
            Enjeu (état)          Facteur clé de réussite (FCR)
                 │                         │
   Objectif à long terme (OLT)   Facteur d'influence → Pression
                 │                         │
     Niveau d'exigence (NE)      Objectif opérationnel (OO)
                 │                         │
   Indicateur d'état → Métriques  Résultat attendu (RA)
                                           │
                                 Indicateur de pression → Métriques
                 └──────────────┬──────────┘
                             Actions
```

| Niveau | Modèle | Rôle |
|--------|--------|------|
| Enjeu / FCR | `Enjeu` (catégorie `ENJEU` ou `FCR`, `is_enjeu()` / `is_fcr()`) | Ce que le plan protège, ou ce qui conditionne sa réussite |
| Facteur d'influence, pression | `FacteurInfluence`, `Pression` | Ce qui agit sur l'enjeu (pressions typées PressRef) |
| OLT, NE | `ObjectifLongTerme`, `NiveauExigence` | État visé à long terme et seuil mesurable |
| OO, RA | `ObjectifOperationnel`, `ResultatAttendu` | Réponse opérationnelle à une pression, et résultat attendu |
| Indicateur | `Indicateur` (`type_indicateur` : ÉTAT, PRESSION, RÉPONSE) | Ce que l'on suit |
| Métrique, mesure | `Metrique`, `Mesure` | La grandeur et ses valeurs datées |

Les liens transverses sont des tables `Cor…` : un facteur ou un OO peut servir plusieurs enjeux (`CorFacteurEnjeu`, `CorOoEnjeu`), un OO répond à des pressions (`CorOoPression`). Un OO de FCR relié à aucune pression déclenche une alerte persistante dans « Stratégie opérationnelle » (#731).

Un enjeu porte aussi ses taxons (TaxRef), habitats (HabRef), objets géologiques et documents (`CorEnjeu…`).

## Métriques et grilles de scores

- Une métrique a un **format** (valeur simple ou grille, nomenclature `FORMAT_METRIQUE`), une unité, un sens de variation et un état de référence.
- Sa **grille de scores** (`MetriqueScoreBlock`) range une valeur dans l'un des niveaux « Très mauvais » à « Très bon ». Les règles de la grille sont centralisées dans `apps/plans/grille_metrique.py` (`erreurs_grille()`), utilisées par le serializer et l'import.
- Les indicateurs de **réponse** se rattachent aux actions et se saisissent dans leur fiche ; ils ne comptent pas dans le Bilan des indicateurs.

## Codes affichés

Les enjeux, FCR, OLT, OO et actions ont un code calculé (« Enjeu 2 », « FCR 1 », « CS3 »…) d'après leur rang dans le plan. Les actions prennent le préfixe de leur catégorie d'action réserve, sinon de leur type d'action ; le numéro peut être fixé à la main (`numero_manuel`).

## Lecture et écriture

- Tout utilisateur lié au plan lit toute l'arborescence (#610), un plan validé s'ouvre en lecture d'exploration à tout utilisateur connecté, sans données sensibles (#683).
- Seuls les référents du plan et les gestionnaires écrivent, et **seulement en brouillon** (#248). Voir [23. Rôles et droits](23-droits.md).
- Le périmètre de lecture est centralisé dans `apps/plans/access.py` (`scope_by_plan()`), à réutiliser dans tout nouveau ViewSet.
- Chaque modèle de l'arborescence porte `get_plan_de_gestion()` : c'est par elle que le verrou brouillon (`CanModifyOnlyDraftPlan`) et le droit d'écrire retrouvent le plan. Les ViewSets de l'arborescence portent `IsReferentOrReadOnly` + `CanModifyOnlyDraftPlan`. Mesures et réalisations n'ont pas le verrou : elles se saisissent sur un plan validé. Détail : [14. Plans § Verrouillage](14-plans.md#verrouillage-et-suppressions).

## Supprimer

- Supprimer un enjeu, un facteur, une pression, un OLT, un NE, un OO, un RA, un indicateur, une métrique ou une action est refusé (**409 `porte_du_suivi`**) si la cascade emporterait du suivi réalisé : `SuppressionSansPerteDeSuiviMixin` (`apps/plans/suivi_porte.py`, #829). Les `unlink` qui suppriment le dernier rattachement d'un facteur ou d'un OO font le même contrôle (`refuser_si_suivi()`). La réponse dit quoi effacer d'abord et où.
- Le prévu (programmation, ajustements annuels) part avec l'action.
- Écran : `ouvrirSiSuppressionRefusee()` dans chaque gestionnaire d'erreur de suppression. Tests : `tests/integrite/test_suppression_suivi.py`.

## Copier, lier, importer

- **Copier** une branche ou un élément vers un autre endroit du plan : `ElementCopyService` (`apps/plans/element_copy.py`). La copie part sans lien `origine`, donc sans suivi.
- **Nouvelle version** du plan : tout le contenu est copié (`PlanDuplicationService.copy_content()`) et chaque action, indicateur, métrique et poste copié pointe sur son original (`origine`) — c'est ce lien qui fait passer le suivi d'une version à l'autre au même rang (#803). Voir [14. Plans § Versions et rangs](14-plans.md#versions-et-rangs).
- **Import Excel** de l'arborescence et réimport : voir [19. Exports et imports](19-exports-imports.md).

## Performance de la page de l'arborescence

Une édition en ligne dans `enjeux-list` (libellé ou description d'un facteur, d'une pression, d'un état actuel, d'un OLT ; création ou suppression d'un OLT) ne recharge pas tout le plan : après la réponse de l'API, le signal `planEnjeuxData` et le cache d'`EnjeuService` sont mis à jour sur place (`patchPlanEnjeuxData()`, `mapEnjeuInResponse()`, `EnjeuService.updatePlanEnjeuxCache()`). Les changements de structure (création ou suppression d'un facteur, d'une pression, d'un état actuel, et toute opération sur les enjeux, NE, indicateurs et actions) rappellent `loadPlanData()`.
