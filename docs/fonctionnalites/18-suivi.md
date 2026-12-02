# 18. Suivi des actions, Bilan et planification annuelle

## En bref

Une fois le plan validé, la programmation est figée. Chaque année, le gestionnaire saisit ce qui a été **réalisé** et peut **ajuster** la planification de l'année. Le volet « Suivis » rassemble la saisie, le suivi des actions, le tableau de bord, l'ajustement de la planification et le Bilan.

## Qui voit, qui saisit (#740)

| | Consulter | Saisir |
|---|---|---|
| Membres du plan, utilisateurs rattachés à un de ses sites | oui | non |
| Référents du plan, référents validés d'un site, admin de l'organisme gestionnaire, rédacteur principal, super admin | oui | oui |
| Rédacteur externe (#700) | non | non |

Le détail du plan expose `peut_voir_suivis` et `peut_saisir_suivis`. Côté serveur : `suivi_scope_q()` et `assert_suivi_access()` (`apps/plans/access.py`), avec `lecture=True` pour les lectures. Détail des rôles : [23. Rôles et droits](23-droits.md).

Le suivi se saisit **plan validé** : c'est une donnée de suivi, pas une modification du plan. Au même rang, le suivi suit la nouvelle version à sa validation (#803, voir [14. Plans](14-plans.md)).

## La saisie annuelle d'une action

Pour une année, `RealisationOperationAnnee` porte :

- le **niveau de réalisation** (terminé, partiel, en cours, reporté…), les opérateurs, le commentaire ;
- les **jours et le budget réalisés**, par organisme si la programmation l'est (`RealisationOperationAnneeOrganisme`) ;
- l'**emprise réalisée** (GeoJSON), comparée à l'emprise prévue sur la carte de la fiche de suivi ;
- les **montants par financeur** de l'année (`RealisationFinanceur`, voir [17. Actions › Financeurs](17-actions.md#financeurs-790)).

**Enregistrement en plusieurs requêtes (#859).** La saisie enchaîne l'année, les organismes puis les mesures des indicateurs de réponse (datées au 31/12 de l'année). Une mesure est **unique par métrique et par date** (contrainte `mesure_unique_metrique_date`, migration `plans.0161` qui a fusionné les doublons) et `POST /api/plans/mesures/` est idempotent : une mesure existant à cette date est mise à jour (200). Après un échec partiel, l'écran donne le motif et relit les mesures du serveur ; le second essai ne crée aucun doublon. Plusieurs mesures à des dates différentes d'une même année restent possibles. Les réglages proposés (#761) ne sont oubliés qu'une fois enregistrés.

Un niveau de réalisation **global** sur la période se calcule (`Operation.compute_niveau_realisation_global()`, sur les années planifiées après ajustement) ou se fixe à la main.

### Réglages du suivi

Le suivi a ses propres réglages, sur `OperationRealisationGlobale`. `null` = ceux de la programmation (voir [17. Actions › Les trois réglages](17-actions.md#les-trois-réglages)).

| Réglage | Champ | Règle |
|---------|-------|-------|
| Déclinaison par type de coût (#741) | `declinaison_par_type_cout_realise` | Peut détailler un réalisé dont le prévu ne l'est pas. Refus 400 de la décocher si la programmation est détaillée. |
| Saisie automatique du coût salarial (#741, #722) | `cout_salarial_auto_realise` | Par défaut celle de la programmation. Décochée, le coût salarial réalisé se **saisit** (`cout_salarial_realise` / `cout_salarial_invest_realise`, sur l'année et par organisme) ; la fiche globale, le suivi des actions et les exports lisent ce montant. |
| Déclinaison par type de poste (#760) | `declinaison_par_poste_realise` | Forcée si le prévu est par poste (refus 400 de la décocher). Une ligne de temps sans poste est alors refusée à l'upsert. |

- Lire les valeurs effectives par `Operation.get_declinaison_par_type_cout_realise()`, `get_cout_salarial_auto_realise()`, `get_declinaison_par_poste_realise()`. Côté écran : `realHasCostDetail()`, `salaryIsComputedReal()`.
- Comme au prévu, le coût salarial réalisé ne se calcule que sur un temps réalisé par poste.
- **Proposition par défaut** (#761) : une action sans réglage posé (`reglages_suivi_definis`) ni suivi saisi se voit proposer les déclinaisons du **premier suivi saisi du plan** (`GET /api/plans/operations/suivi-defaults/{plan_id}/`). Elles s'enregistrent au premier enregistrement ou au premier changement de case (`proposerReglagesDuPlan()`, `persisterReglagesProposes()`).

Endpoints : `POST /api/plans/realisations/upsert/`, `…/realisations-organismes/upsert/`, `…/realisations/effacer/`, `GET|POST …/realisations/suivi-reglages/{operation_id}/`.

## Planification annuelle ajustée (#794)

La programmation du plan reste la **référence**. Chaque année, le gestionnaire revoit chaque action et en ajuste l'année dans une **surcouche** : `AjustementAnnuel` (une ligne par action × année, mêmes champs de coût que `OperationAnnee`, plus statut, année de report, mois, commentaire, date de revue) et ses filles organismes / RH / financeurs (`models_planification.py`). **Pas de ligne = le plan.**

### Règles

Toutes dans `apps/plans/planification_annuelle.py` (`Planification`, `convertir()`, `ecrire()`…) : **ne pas les réécrire ailleurs**.

- **Statuts** d'une année : planifiée, non prévue, reportée. Une année non prévue ou reportée n'a pas de moyens.
- **Report total** : l'année passe « reportée », toute la suite est décalée d'autant, ajustée ou non. Ce qui tombe après `annee_fin_effective` est abandonné, et l'aperçu le dit.
- Une année qui a du **réalisé saisi** (niveau autre que « Reporté ») ne bouge ni ne reçoit (`annee_fixee()`).
- **Report partiel** : l'année cible reçoit en plus le reste à faire (prévu − réalisé). Rien d'autre ne bouge.
- **Concurrence (#838)** : le report relit la planification sous verrou de l'action ; `ecrire()` prend le même verrou — un report et une saisie simultanés se succèdent au lieu de s'écraser.
- **Réalisation en avance** : l'année est simplement planifiée.
- **Revue** : enregistrer (`PUT`) marque l'action revue, même sans changement. Une année modifiée par un décalage perd sa revue.
- **Réglages propres à l'année** (retour 13/11) : déclinaison par type de coût, par poste, coût salarial calculé ou saisi (`null` = ceux de l'action). Les déclinaisons de la fiche action s'imposent : l'année peut en ajouter, pas en retirer (400). Changer un réglage réécrit la saisie à total constant (`convertir()`, `POST …/reglages/`). Passer « par poste » retire le temps saisi sans poste ; un report partiel le garde « à répartir ». Lecture : `reglages_annee()` / `action_reglee()` (`services_export_finance.py`), `reglesDeLAnnee()` côté écran.
- Dans le formulaire, la colonne « Plan de gestion » se lit avec les réglages **du plan**, jamais ceux de l'année (`montantPg()`).
- Totaux : par les fonctions des exports (`regles_salaire_prevu()`, `ajouter_temps_prevu()`, `ajouter_couts_*_prevu()`), comme `build_action_finance()`.
- Écriture sur **plan validé** seulement (409 `plan_non_valide`), avec les droits de saisie du suivi.
- Jamais vers l'exploration ni le hub. Pas copié dans une nouvelle version ; au même rang, déplacé avec le suivi (#803). Poste, organisme ou financeur portant un ajustement : non supprimable.

### Où l'ajustement s'applique

| Lieu | Comment |
|------|---------|
| Suivi des actions | `operationAjustee(op, ranger(ajustements))` (`shared/utils/planification-effective.ts`, pendant de `Planification.effectif()`) : prévu ajusté, réalisé inchangé. Onglets Budget et RH : Prévu PG / Prévu ajusté / Réalisé. |
| Saisie du suivi | Encadré de l'année (`infoAjustementAnnee()`). Année reportée : « Reporté » proposé et pré-sélectionné tant que rien n'est saisi. Réalisé par un organisme absent du plan : ligne créée sans prévu. Montants par financeur (#915) : les financeurs de l'ajustement de l'année s'ajoutent à ceux du plan, colonne « Prévu ajusté » (`financeursAjustesDeLAnnee()`) ; un financeur prévu par le seul ajustement n'est pas « non prévu ». |
| Bilan, niveau global | `ajustements_par_annee()`, `est_planifiee()`, `prevu_de()` ; `build_action_finance(…, ajustements=)` remplace le prévu des années ajustées. Une action globale ajustée perd son prévu « sur la période ». |
| Exports | voir [19. Exports et imports](19-exports-imports.md) |

API (`views_planification_annuelle.py`) : `GET /api/plans/planification-annuelle/plan/{id}/?annee=` (tableau), `…/plan/{id}/ajustements/` (toutes les années), `GET|PUT|DELETE …/operation/{id}/{annee}/`, `POST …/operation/{id}/{annee}/report/` (`partiel`, `apercu`), `POST …/operation/{id}/{annee}/reglages/`.

Écrans : `features/plans/suivis/planification-annuelle/` (page, formulaire `ajustement/` avec `dispositionAjustement()` dans `ajustement-layout.ts`, dialogue de report).

## Les pages de lecture

| Page | Ce qu'elle montre |
|------|-------------------|
| **Suivi des actions** | Tableau par action et par année : icônes de réalisation, planification mensuelle, onglets Budget et RH |
| **Tableau de bord** | Indicateurs d'état et de pression, scores de l'année |
| **Bilan** | Budget, temps de travail, niveaux de réalisation, indicateurs, évolution par année |

### Le Bilan

Endpoints : `/api/plans/realisations/bilan/{plan_id}/`, `…/bilan-indicateurs/{plan_id}/`, `…/bilan-series/{plan_id}/`.

- **Filtres** (#753), communs aux trois endpoints, règles dans `apps/plans/bilan_filtres.py` (ne pas les réécrire dans une vue) :
  - `?enjeu_id=1,2` : choix multiple. Une action ou un indicateur se rattache à ses enjeux par les **deux branches** (NE → OLT → enjeu, RA → OO → enjeu / FCR). La répartition par enjeu ne garde que les enjeux choisis.
  - `?organisme_id=` : les actions ventilées à l'organisme (budget, ou temps par ligne ou par poste), et seulement **leur part** de budget et de temps.
  - `?types=ETAT,PRESSION` : par défaut. Les indicateurs de réponse mesurent les actions : ils restent hors du Bilan.
  - `/bilan/` renvoie aussi la liste stable des `enjeux` (code « Enjeu n » / « FCR n », comme l'arborescence) et des `organismes` : les options des filtres ne dépendent pas du résultat filtré. Les graphiques nomment les enjeux par ce code, le nom en infobulle.
- **Totaux** (#865) : budget et temps de `/bilan/` et `rh_par_annee` de `/bilan-series/` se lisent dans les cellules des exports (`bf.budget_rh()`, `bf.rh_par_annee()` → `build_action_finance()`), filtrés ou non. Jamais de calcul propre dans la vue : il comptait zéro pour les modes « + type de poste » et la programmation globale.
  - Le prévu ne compte que les années suivies, plus la période des actions globales hors vue annuelle.
  - Le prévu est celui de la **planification ajustée**.
- **Catégories** : une action compte dans celle de son **type principal** (#792).
- **Séries par année** (`/bilan-series/`) : années du plan prolongation comprise (`plan.annees_plan()`). Elles portent l'évolution des scores d'indicateurs (moyenne, min, max, écart-type), le temps prévu / réalisé et le croisé prévu × réalisé des actions (`actions_par_annee.statuts`, que tracent les barres ; `niveaux` reste pour les exports). Ces tuiles ne s'affichent qu'en portée globale ou mi-parcours.
- Graphiques : bibliothèque maison `frontend/src/app/shared/components/charts/` (voir `CLAUDE.md`).

## Évolutions prévues

### Indicateurs partagés entre plans (#432, #491)

Deux besoins à venir : un **même indicateur suivi par plusieurs plans** (une station commune à deux plans, éventuellement d'organismes différents), et la **continuité d'un indicateur d'un rang à l'autre** (1er rang, 2e rang…). Aujourd'hui les mesures appartiennent à un nœud d'un seul plan (`Mesure` → `Metrique`, `IndicateurMesure` → `Indicateur`), et `origine` ne relie qu'une copie à son original (un seul parent, perdu si l'original est supprimé).

**Ce qui est posé** : `uuid_serie` sur `Indicateur` et `Metrique`.
- Il est tiré à la création et repris par chaque copie de version ou de rang (`PlanDuplicationService._dup`, voir [14. Plans](14-plans.md#ce-que-la-copie-emporte-377)), mais pas par une copie dans le plan.
- L'existant l'a reçu en remontant `origine` jusqu'à la racine (migration `plans.0157`).
- **Aucun code ne le lit encore.**

**Ce qui reste à construire**, dans cet ordre :
1. **Un seul point d'entrée pour lire les mesures et les scores** (aujourd'hui `views_indicateurs`, `views_operations`, `views_enjeux`, `serializers_indicateurs`, `services_export_fiche_suivi`… lisent `metrique.mesures` / `annual_mesures` directement). Passer de « mesures de cette métrique » à « mesures de la série » ne touchera alors qu'un endroit.
2. **Lien manuel** entre indicateurs qui ne sont pas des copies (#491) : leur donner la même série.
3. **Une table de série**, construite à partir des valeurs distinctes de `uuid_serie`, qui porte ce qu'un indicateur partagé exige : qui saisit, qui lit les mesures d'un autre plan (ce sont des données sensibles, voir [21. Fédération](21-federation.md#ce-qui-sort-ce-qui-ne-sort-jamais)), quel plan est porteur.

**Règles à tenir dès maintenant**
- Ne jamais réutiliser `uuid_serie` comme identifiant d'un nœud : il est partagé par construction. Pour désigner un nœud, utiliser sa clé.
- Un nouveau chemin de copie d'indicateur passe par `_dup()` (ou pose la série selon la même règle).
- #803 (`transferer_suivi()`) reste la règle au même rang : la série ne la remplace pas.

## Où dans le code

| Sujet | Fichier |
|-------|---------|
| Saisie et Bilan (vues) | `apps/plans/views_operations.py` |
| Filtres du Bilan | `apps/plans/bilan_filtres.py` |
| Planification annuelle | `apps/plans/planification_annuelle.py`, `models_planification.py`, `views_planification_annuelle.py` |
| Calculs | `apps/plans/services_export_finance.py`, `shared/utils/operation-budget.ts`, `shared/utils/planification-effective.ts` |
| Écrans | `features/plans/suivis/` |

## Tests

- `tests/apps/plans/test_planification_annuelle.py`, `test_suivi_reglages_realise.py`, `test_suivi_reglages_par_defaut.py`, `test_suivi_declinaison_poste.py`, `test_realisation_globale.py`
- `tests/integration/test_api_bilan_filtres.py`, `test_api_bilan_totaux.py` (mêmes totaux quel que soit le mode de ventilation ; réalisé = export budget suivi)
- `tests/integrite/test_suivi_version.py`
- E2E : `e2e/tests/features/suivi-saisie.spec.ts`, `planification-annuelle.spec.ts`, `bilan.spec.ts`

## Page d'aide liée

Notice référent, [§ 4.9 Le suivi](../../documentation/docs/referent/suivi.md) : saisie (§ 4.9.2), Bilan (§ 4.9.3), ajustement de la planification (§ 4.9.4), suivi d'une version à l'autre (§ 4.9.5).

---

← [Actions de gestion et programmation](17-actions.md) | [Index](../FONCTIONNALITES.md) | [Exports et imports d'un plan](19-exports-imports.md) →
