# 19. Exports et imports d'un plan

## En bref

Les exports produisent des documents (Word) et des classeurs (Excel) à partir du plan : arborescence, fiches action, budget et RH, fiches de suivi, planification annuelle. Deux classeurs sont **réimportables** : le contenu du plan (arborescence) et les actions. Format détaillé des classeurs d'import : [IMPORT_PLANS_GUIDE.md](../guides/IMPORT_PLANS_GUIDE.md).

## Qui peut exporter

Un export extrait **tout** le contenu du plan, au-delà de la consultation (#610). Il est réservé aux **référents du plan** et aux gestionnaires (admin organisme, rédacteur principal, super admin).

- **Règle unique** : `user_can_export_plan()` (`apps/plans/access.py`), exposée sur le plan en `peut_exporter`. `PlanGestionViewSet._get_plan_for_export()` et `OperationViewSet._export_fiche()` l'appliquent (403 sinon).
- **Un export qui contient du suivi** (réalisé, planification ajustée) exige en plus le droit de lire le suivi (`_get_plan_for_export(suivi=True)`). Sans cela, le rédacteur externe, référent du plan, lirait par l'export un suivi que l'application lui cache (#700).
- Écran : l'entrée « Exports » de la barre latérale, la page Exports et le bouton « Générer » (#795) ne s'affichent qu'à ces utilisateurs.
- Les classeurs **exemples** (`example-*-xlsx`) restent ouverts à tout utilisateur connecté.

## Les exports

| Export | Endpoint (`/api/plans/plans/{id}/…`) | Module | Suivi |
|--------|--------------------------------------|--------|:-----:|
| Fiche plan de gestion (Word) | `export-plan-docx/` | `services_export_word.py` | |
| Arborescence (présentation) | `export-arborescence-presentation-xlsx/` | `services_export_arbo.py` | |
| Contenu du plan (réimportable) | `export-arborescence-xlsx/` | `services_import.py` | |
| Fiches action (Excel / Word) | `export-fiches-actions-xlsx/`, `-docx/` | `services_export_fiche_action.py`, `…_word.py` | |
| Budget et RH prévisionnels | `export-budget-previsionnel-xlsx/`, `export-rh-previsionnel-xlsx/` | `services_export_budget_rh.py` | |
| Budget et RH du suivi | `export-budget-suivi-xlsx/`, `export-rh-suivi-xlsx/` | `services_export_budget_rh.py` | oui |
| Fiches de suivi d'une année | `export-fiches-suivi-xlsx/?annee=` | `services_export_fiche_suivi.py` | oui |
| Planification annuelle d'une année | `export-planification-annuelle-xlsx/?annee=` | `services_export_planification_annuelle.py` | oui |
| Tableau de bord, suivi des actions (POST) | `export-tableau-de-bord-xlsx/`, `export-suivi-actions-xlsx/` | `services_export_grille.py` | oui |
| Actions (réimportable) | `export-actions-xlsx/` | `services_import_actions.py` | |

Les deux exports en POST reçoivent du client le tableau tel qu'il est affiché, filtres compris : le serveur ne fait que la mise en forme, pour que l'export soit exactement l'écran.

Une seule action : `GET /api/plans/operations/{id}/export-fiche-xlsx/`, `export-fiche-docx/`, `export-fiche-suivi-xlsx/?annee=` — même rendu que l'export du plan, limité à cette action.

### Règles communes

- **Les exports ne recalculent pas à leur façon.** Budget et RH passent par `services_export_finance.py` (`build_action_finance()`), le même calcul que le Bilan et les financeurs (voir [17. Actions](17-actions.md#ventilation-du-budget-et-du-temps-de-travail)).
- **Fiches action Word** (#662) : même contenu que la fiche Excel. Les deux formats partent de `actions_a_exporter()` (mêmes actions, même ordre, codes locaux) et le module Word réutilise les fonctions de données de la fiche Excel (`financeurs_rows()`, `code_referentiel()`, `types_complementaires_txt()`, `cadre_labels()`…). **Ne pas dupliquer un calcul dans le module Word.**
- Les colonnes suivent la ventilation **la plus détaillée** des actions du plan (`PlanFinance` : `is_org_ventilated`, `has_type_budget`, `has_cost_detail`, `par_poste`, `par_poste_suivi`). Sans type de budget dans le plan, pas de colonne fonctionnement / investissement.
- Une action programmée globalement ajoute une colonne « Période (global) » avant le total (#735).
- Les exports de suivi ont trois colonnes par année : prévu du plan, prévu ajusté, réalisé (#794).

### Fiches de suivi (#727)

Une fiche (onglet) par action dont le suivi est saisi l'année choisie (`build_fiche_suivi_workbook()`).

- En tête : rappel de l'indicateur d'état / de pression et de l'objectif, libellés selon la branche (`cadre_labels()`, #766).
- Opérateurs et financeurs **réalisés** seuls. La ligne « Financeurs » nomme ceux prévus par l'action puis ceux ajoutés au suivi de l'année, même sans montant (`_financeurs_de_l_annee()`). L'ancien texte libre `financeurs_realises` n'est lu que pour les suivis antérieurs.
- Prévu / réalisé : temps par poste, budget par poste de dépense (`_budget_postes()`, partagé avec l'onglet « Détail par action » des exports de suivi).
- Résultat de l'indicateur : mesure de l'année, à défaut la dernière antérieure (`_mesure_au_plus_tard()`), rangée dans la colonne de son score.
- Carte : emprise prévue et réalisée (`_geom_png(prevu, realise=…)`).

### Fiche d'une action, bouton « Générer »

- La fiche action a un bouton unique « Exporter ou imprimer » (`ExportFicheActionDialogComponent`) : impression / PDF, Excel ou Word (#642, #662). Le choix des sections ne vaut que pour l'impression.
- Les pages du plan ont un bouton « Générer » (#795, `PlanGenerateMenuComponent`) : les exports de la page, pris dans le catalogue partagé avec la page Exports (`plan-exports.catalog.ts`), « Imprimer / PDF » pour le Bilan et le tableau de bord, et un lien vers tous les exports. Les exports d'une année restent sur la page Exports.

## Les imports

Deux classeurs, à importer dans un plan **en brouillon**, dans cet ordre. Chaque import passe d'abord par une **validation** (rapport d'erreurs et d'avertissements, `…/validate/`), puis s'exécute dans une transaction.

### 1. Contenu du plan (arborescence, #787)

`services_import.py`, format 1.1. Enjeux, objectifs, indicateurs, métriques, et le paramétrage des métriques : format, pondération, état de référence, bloc principal (`Metriques`), blocs complémentaires (`Blocs`) et grille de scores (`Grilles`).

- Les onglets ajoutés en 1.1 sont facultatifs : un classeur 1.0 s'importe encore.
- Seuils de la grille contrôlés par `apps/plans/grille_metrique.py` (`erreurs_grille()`), **source unique des règles de la grille**, utilisée aussi par `MetriqueSerializer.validate`. À l'import, un écart n'est qu'un avertissement : des grilles antérieures aux contrôles existent.
- Les mesures ne font pas l'aller-retour.

### 2. Actions (#786)

`services_import_actions.py` (format, paramétrage budgétaire) et `services_import_actions_fiche.py` (reste de la fiche, références). Création seule : refusé si le plan a déjà des actions. Réimportable **sur une autre instance**.

- Toute la fiche voyage : années et mois, emprises GeoJSON, sites (code INPN), métriques, suivis et protocoles CS, fonctions des postes, réglages (#773), programmation globale (lignes « Période » dans `Budgets` / `RH`), financements, types complémentaires.
- Les références se retrouvent **par leur nom** (indicateur, organisme, métrique) ; un poste absent est créé.
- Les règles de paramétrage suivent `operation-budget.ts` (`_salary_option_available()`, `_rh_target()`). Colonne « déclinaison par type de poste » vide (classeur plus ancien) : cochée dès que les coûts sont détaillés.
- Seule la **programmation** voyage, pas le réalisé.
- **Type d'action** écrit `CODE — libellé` (`libelle_type_action()`). À l'import (`ResolveurTypesImport`) :
  - type d'une version antérieure → converti par la table de la version en service : sûre / probable → équivalent ; à arbitrer → gardé et « à actualiser », inscrit dans le passage en service (`journaliser_import()`) ;
  - code et libellé en désaccord → le libellé est suivi (un même code peut changer de sens d'une version à l'autre, voir [20. Référentiels](20-referentiels.md)) ;
  - type inconnu → erreur.
- **Référentiel de la structure** (#770) : colonne « type d'action (référentiel de la structure) », utilisée seulement si la colonne Gestref est vide. L'étape « Correspondance avec Gestref » (*Paramètres › Import*) envoie les choix dans le champ `appariements` (JSON `{valeur: id}`). Ils sont gardés **par organisme** (gestionnaire du site principal, à défaut celui de l'utilisateur) dans `AppariementTypeAction` et proposés aux imports suivants (`apps/plans/appariements_types_action.py`).

Import en masse de sites : voir [15. Import en masse](15-import-masse.md).

## Tests

- `tests/integration/test_api_exports.py`, `test_api_exports_fiche_action.py`, `test_import_actions_appariement.py`
- `tests/apps/plans/test_export_budget_rh_ventilation.py`, `test_export_fiche_suivi.py`, `test_export_planification_annuelle.py`, `test_export_suivi_detail.py`, `test_import_arborescence.py`, `test_import_arborescence_grilles.py`, `test_import_actions.py`, `test_import_actions_portable.py`, `test_import_actions_referentiel.py`
- `tests/integrite/test_exports_formules.py`
- E2E : `e2e/tests/features/import-plan.spec.ts`, `import-actions.spec.ts`

## Page d'aide liée

Notice référent, [§ 4.12 Les exports](../../documentation/docs/referent/exports.md) et [§ 4.3.2 Importer un plan depuis Excel](../../documentation/docs/referent/parametrage.md#432-importer-un-plan-depuis-un-fichier-excel).
