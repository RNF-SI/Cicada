# 19. Exports et imports d'un plan

## En bref

- Les exports produisent des documents Word et des classeurs Excel à partir du plan : arborescence, fiches action, budget et RH, fiches de suivi, planification annuelle.
- Ils sont réservés aux **référents du plan et aux gestionnaires** ; un export qui contient du suivi exige en plus le droit de lire le suivi.
- Les exports ne recalculent rien à leur façon : budget et RH passent par le même calcul que le Bilan.
- Deux classeurs sont **réimportables**, dans un plan en brouillon : le contenu du plan (arborescence) puis les actions. Le second se réimporte sur une autre instance.
- Format des classeurs, codes logiques, validation et ajout d'une colonne : [guide de l'import Excel](../guides/IMPORT_PLANS_GUIDE.md).

## Règles

### Qui peut exporter

Un export extrait **tout** le contenu du plan, au-delà de la consultation (#610). Il est réservé aux **référents du plan** et aux gestionnaires (admin organisme, rédacteur principal, super admin).

- **Règle unique** : `user_can_export_plan()` (`apps/plans/access.py`), exposée sur le plan en `peut_exporter`. `PlanGestionViewSet._get_plan_for_export()` et `OperationViewSet._export_fiche()` l'appliquent (403 sinon).
- **Un export qui contient du suivi** (réalisé, planification ajustée) exige en plus le droit de lire le suivi (`_get_plan_for_export(suivi=True)`). Sans cela, le rédacteur externe, référent du plan, lirait par l'export un suivi que l'application lui cache (#700).
- Écran : l'entrée « Exports » de la barre latérale, la page Exports et le bouton « Générer » (#795) ne s'affichent qu'à ces utilisateurs.
- Les classeurs **exemples** (`example-*-xlsx`) restent ouverts à tout utilisateur connecté.

### Les exports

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

Page *Inventaires et suivis* (#828) : `GET /api/inventaires/suivis/export/` (`services_export_inventaires.py`), une ligne par suivi ou inventaire de la liste — même périmètre (`get_queryset`), mêmes filtres et même recherche (`filter_queryset`), sans pagination ; nomenclatures en libellés (même règle que `SuiviLabelsMixin`, chargées en une requête). Pas de mesure ni de réalisation.

Une seule action : `GET /api/plans/operations/{id}/export-fiche-xlsx/`, `export-fiche-docx/`, `export-fiche-suivi-xlsx/?annee=` — même rendu que l'export du plan, limité à cette action.

#### Règles communes

- **Les exports ne recalculent pas à leur façon.** Budget et RH passent par `services_export_finance.py` (`build_action_finance()`), le même calcul que le Bilan et les financeurs (voir [17. Actions](17-actions.md#ventilation-du-budget-et-du-temps-de-travail)).
- **Fiches action Word** (#662) : même contenu que la fiche Excel. Les deux formats partent de `actions_a_exporter()` (mêmes actions, même ordre, codes locaux) et le module Word réutilise les fonctions de données de la fiche Excel (`financeurs_rows()`, `code_referentiel()`, `types_complementaires_txt()`, `cadre_labels()`…). **Ne pas dupliquer un calcul dans le module Word.**
- Les colonnes suivent la ventilation **la plus détaillée** des actions du plan (`PlanFinance` : `is_org_ventilated`, `has_type_budget`, `has_cost_detail`, `par_poste`, `par_poste_suivi`). Sans type de budget dans le plan, pas de colonne fonctionnement / investissement.
- Une action programmée globalement ajoute une colonne « Période (global) » avant le total (#735).
- Les exports de suivi ont trois colonnes par année : prévu du plan, prévu ajusté, réalisé (#794).
- **Aucune cellule n'est une formule** : chaque classeur passe par `neutraliser_formules()` (`export_theme.py`) avant d'être écrit. Un libellé saisi « =HYPERLINK(…) » deviendrait sinon une formule active chez celui qui ouvre l'export. Les exports n'écrivent aucune formule volontaire.
- La couleur des en-têtes suit le réglage de l'instance (`SiteConfiguration.export_color`, voir [11. Configuration](11-configuration.md)).

#### Arborescence (présentation)

Un onglet par enjeu et par FCR (`build_presentation_workbook()`), une ligne par action sous sa métrique ; une action rattachée à une métrique et à son indicateur ne sort qu'une fois, et la grille de lecture suit les lignes de ses métriques.

- **Indicateurs de réponse** (#937) : chacun est écrit en face de **son** action (`_lignes_avec_reponses()`), jamais dans une case fusionnée sur tout le niveau d'exigence ou le résultat attendu. Une action qui en a plusieurs les réunit dans sa case (« ; »). Ils sont lus pour tout le plan (`reponses_par_action()`) : une action rattachée à des métriques de plusieurs niveaux sort sur plusieurs lignes, et chacune porte ses indicateurs de réponse, même si un seul de ces niveaux les range. Un indicateur de réponse **sans action** n'est pas écrit, ni ici ni dans le classeur au format d'import (`_extract_plan()`, `indicateurs_exclus`) : aucun écran ne le montre, et le classeur ne porte jamais une réponse sans action en face (retour du 16/12). Depuis #970, supprimer une action supprime ses indicateurs de réponse ; restent ceux, antérieurs, qui portent du suivi.
- **OO partagé** (#960) : même règle qu'au tableau d'arborescence (#948, [16-arborescence.md](16-arborescence.md)). Un OO rattaché à plusieurs couples facteur / pression de l'enjeu forme un bloc à part, écrit une fois avec son sous-arbre ; ses couples se répètent dans les colonnes facteur et pression, une ligne par couple (le bloc s'allonge s'il a moins de lignes que de couples). **Les OO guident l'ordre des lignes** (retour #960) : `_collect_bottom()` part de `strategie()` (`apps/plans/strategie_enjeu.py`), comme le tableau — OO dans l'ordre de l'enjeu, facteur et pression à gauche (cases fusionnées tant que le couple ne change pas, facteur réécrit plus bas si un autre s'intercale), OO rattaché directement à l'enjeu à sa place dans l'ordre, pressions sans OO et facteurs sans pression en fin de bloc.

#### Fiches de suivi (#727)

Une fiche (onglet) par action dont le suivi est saisi l'année choisie (`build_fiche_suivi_workbook()`).

- En tête : rappel de l'indicateur d'état / de pression et de l'objectif, libellés selon la branche (`cadre_labels()`, #766).
- Opérateurs et financeurs **réalisés** seuls. La ligne « Financeurs » nomme ceux prévus par l'action puis ceux ajoutés au suivi de l'année, même sans montant (`_financeurs_de_l_annee()`). L'ancien texte libre `financeurs_realises` n'est lu que pour les suivis antérieurs.
- Prévu / réalisé : temps par poste, budget par poste de dépense (`_budget_postes()`, partagé avec l'onglet « Détail par action » des exports de suivi).
- « Financement par financeur » : prévu global de l'action et réalisé de l'année ; quand l'ajustement de l'année prévoit des montants par financeur, une colonne « Prévu ajusté » s'intercale et un financeur prévu par le seul ajustement a sa ligne (`_financeurs_avec_ajustement()`, #915).
- Résultat de l'indicateur : mesure de l'année, à défaut la dernière antérieure (`_mesure_au_plus_tard()`), rangée dans la colonne de son score.
- Carte : emprise prévue et réalisée (`_geom_png(prevu, realise=…)`).

#### Fiche d'une action, bouton « Générer »

- La fiche action a un bouton unique « Exporter ou imprimer » (`ExportFicheActionDialogComponent`) : impression / PDF, Excel ou Word (#642, #662). Le choix des sections ne vaut que pour l'impression.
- Les pages du plan ont un bouton « Générer » (#795, `PlanGenerateMenuComponent`) : les exports de la page, pris dans le catalogue partagé avec la page Exports (`plan-exports.catalog.ts`), « Imprimer / PDF » pour le Bilan et le tableau de bord, et un lien vers tous les exports. Les exports d'une année restent sur la page Exports.

### Couches SIG (extension QGIS)

- `/api/sig/` (`apps/plans/sig.py`, `views_sig.py`) sert en GeoJSON EPSG:4326 les sites visibles et les couches d'un plan : sites, périmètre, enjeux, emprises prévues des actions (globales et par année), emprises réalisées. Client : extension QGIS 4, dépôt séparé `cicada-qgis`.
- **Mêmes droits que l'application**, pas ceux des exports : sites par `accessible_site_ids()`, plan par le périmètre de lecture (#610, 404 sinon), emprises réalisées par la lecture des suivis (#740, jamais pour un rédacteur externe). La lecture d'exploration (#683) n'ouvre pas cette API.
- Contrat versionné (`VERSION_CONTRAT`, lu par `GET /api/sig/`) : l'incrémenter dès qu'un client existant lirait mal la réponse. Une couche d'action peut mêler points, lignes et polygones ; le client les répartit.

### Les imports

- Deux classeurs, dans cet ordre : le **contenu du plan**, puis les **actions** (elles se rattachent à ses indicateurs).
- Plan **en brouillon** et droit d'écrire dans **ce** plan (`PeutEcrireLePlan` + `CanModifyOnlyDraftPlan` sur les `POST`, validation comprise) : référents du plan, admin d'un organisme gestionnaire, RP, super admin.
- Chaque import passe d'abord par une **validation** qui n'écrit rien (rapport d'erreurs et d'avertissements, `…/validate/`), puis s'exécute dans **une transaction** : une erreur et rien n'est écrit (400, rapport joint).
- Les classeurs **exemples** (`example-arborescence-xlsx`, `example-actions-xlsx`) sont fictifs et indépendants d'un plan.
- **Le plan lui-même n'est dans aucun classeur** : nom, période, rang, sites et référents se saisissent à sa création. Reprendre un plan d'une autre instance enchaîne donc l'import des sites ([15. Import en masse](15-import-masse.md)), la création du plan, puis les deux classeurs. Parcours : notice référent, [§ 4.3.2](../../documentation/docs/referent/parametrage.md#432-importer-un-plan-depuis-un-fichier-excel). Un export et un import du plan complet en un seul fichier restent à faire (#912).

#### 1. Contenu du plan (arborescence, #787)

`services_import.py`, format 1.2 (`FORMAT_VERSION`). Enjeux et FCR, facteurs, pressions, objectifs, résultats attendus, indicateurs, métriques et leur paramétrage (format, pondération, état de référence, blocs, grille de scores), taxons, habitats et patrimoine géologique des enjeux.

- **Aller-retour fidèle** : exporter puis réimporter dans un plan vierge redonne les mêmes classeurs, cellule par cellule. Le format 1.2 porte pour cela les éléments partagés (NE sous plusieurs OLT #963, RA sous plusieurs OO et indicateur sous plusieurs parents #585 : premier code = porteur), les lignes d'un facteur lié à plusieurs enjeux (#953, colonne « même facteur que », réunies par `facteur_variantes.reunir()`), l'OO rattaché à la fois à des pressions et à un enjeu, la géologie et le nom vernaculaire des taxons. Garde : `tests/apps/plans/test_import_aller_retour.py` — toute donnée nouvelle de l'arborescence ou de la fiche action y entre. Détail : [guide de l'import](../guides/IMPORT_PLANS_GUIDE.md#aller-retour).

- **Trois modes** (`mode`) : `create` (défaut) refuse un plan qui a déjà des enjeux ; `add` ajoute sans toucher à l'existant et refuse un libellé d'enjeu déjà présent ; `replace` supprime toute l'arborescence et ce qui en dépend (actions, budgets, RH) avant de recréer — l'écran demande une confirmation qui liste ce qui sera perdu (`import-arborescence/existing-summary/`). Un plan qui porte du suivi saisi ne se remplace pas (#907) : la vérification passe en erreur (`suivi_bloquant` dans le rapport) et l'import répond 409 `porte_du_suivi`, par la même lecture que la suppression élément par élément (`suivi_emporte_par_remplacement()`, `apps/plans/suivi_porte.py`), qui compte aussi les actions suivies que la purge détacherait du plan.
- Les onglets ajoutés en 1.1 sont facultatifs : un classeur 1.0 s'importe encore.
- Seuils de la grille contrôlés par `apps/plans/grille_metrique.py` (`erreurs_grille()`), **source unique des règles de la grille**, utilisée aussi par `MetriqueSerializer.validate`. À l'import, un écart n'est qu'un avertissement : des grilles antérieures aux contrôles existent.
- Taxons et habitats sont vérifiés dans TaxRef et HabRef ; un code absent est retrouvé par le nom (ou le code typologique d'un habitat). Contrôle neutralisé si le référentiel n'est pas chargé.
- Les mesures ne font pas l'aller-retour ; les responsabilités ne sont pas dans le classeur.

#### 2. Actions (#786)

`services_import_actions.py` (format, paramétrage budgétaire) et `services_import_actions_fiche.py` (reste de la fiche, références). **Création seule** : refusé si le plan a déjà des actions. Réimportable **sur une autre instance**.

- Toute la fiche voyage : années et mois, emprises GeoJSON, sites (code INPN), métriques, suivis et protocoles CS, fonctions des postes, réglages (#773), programmation globale (#735), financements, types complémentaires (#792).
- Les références se retrouvent **par leur nom**, jamais par un identifiant d'une autre instance (`resoudre_references()`) ; un poste absent est créé avec ses fonctions. Une métrique dont le nom est porté par une autre métrique du plan s'écrit suivie du code de son indicateur (« Surface (ha) [I3] », `cellule_metrique()`), sinon l'import rattacherait l'action à l'homonyme.
- L'onglet « Indicateurs » n'a pas l'indicateur de réponse sans action, absent du classeur de l'arborescence (#970).
- Le paramétrage enregistré est **celui que la fiche action enregistrerait** : mêmes règles que `operation-budget.ts` (`_salary_option_available()`, `_salary_is_computed()`, `_rh_target()`). Un montant dans une colonne que le mode n'affiche pas est une erreur : il serait invisible dans la fiche.
- Seule la **programmation** voyage, pas le réalisé.
- **Type d'action** écrit `CODE — libellé` (`libelle_type_action()`). À l'import (`ResolveurTypesImport`) :
  - type d'une version antérieure → converti par la table de la version en service : sûre / probable → équivalent ; à arbitrer → gardé et « à actualiser », inscrit dans le passage en service (`journaliser_import()`) ;
  - code et libellé en désaccord → le libellé est suivi (un même code peut changer de sens d'une version à l'autre, voir [20. Référentiels](20-referentiels.md)) ;
  - ni code ni libellé reconnus, mais un libellé de niveau 4 de Gestref (« Suivis piézométriques », parenthèse facultative) → le type actif qui le porte dans ses précisions, s'il est **seul** à le porter (#914, `_par_precision()`) ;
  - type inconnu, ou précision portée par plusieurs types → erreur.
- **Référentiel de la structure** (#770) : colonne « type d'action (référentiel de la structure) », utilisée seulement si la colonne Gestref est vide ; une valeur sans équivalent est une erreur. L'étape « Correspondance avec Gestref » (*Paramètres › Import*) envoie les choix dans le champ `appariements` (JSON `{valeur: id}`). Ils sont gardés **par organisme** (gestionnaire du site principal, à défaut celui de l'utilisateur) dans `AppariementTypeAction` et proposés aux imports suivants (`apps/plans/appariements_types_action.py`).

Import en masse de sites : voir [15. Import en masse](15-import-masse.md).

## Où dans le code

| Fichier | Rôle |
|---------|------|
| `backend/apps/plans/access.py` (`user_can_export_plan()`), `views.py` (`_get_plan_for_export()`), `views_operations.py` (`_export_fiche()`) | Droit d'exporter |
| `backend/apps/plans/services_export_*.py` | Un module par export (tableau ci-dessus) |
| `backend/apps/plans/services_export_finance.py` | Calcul du budget et du temps, commun aux exports, au Bilan et aux financeurs |
| `backend/apps/plans/export_theme.py` | Mise en forme commune, `neutraliser_formules()` |
| `backend/apps/plans/services_import.py`, `services_import_actions.py`, `services_import_actions_fiche.py` | Classeurs réimportables : écriture, lecture, validation, import |
| `backend/apps/plans/sig.py`, `views_sig.py`, `urls_sig.py` | API des couches SIG |
| `frontend/src/app/features/plans/exports/` | Page Exports (`plan-exports.catalog.ts`), bouton « Générer » (`plan-generate-menu/`) |
| `frontend/src/app/features/plans/plan-settings.component.*`, `import-grid/` | Import depuis *Paramètres du plan*, grille de correction |

## Tests

- `tests/integration/test_api_exports.py`, `test_api_exports_fiche_action.py`, `test_export_actions_branche_pressions.py`, `test_export_couleur_instance.py`, `test_import_actions_appariement.py`
- `tests/apps/plans/test_export_budget_rh_ventilation.py`, `test_export_fiche_suivi.py`, `test_export_planification_annuelle.py`, `test_export_suivi_detail.py`, `test_export_grille_pictogrammes.py`, `test_import_arborescence.py`, `test_import_arborescence_grilles.py`, `test_import_aller_retour.py`, `test_import_actions.py`, `test_import_actions_portable.py`, `test_import_actions_referentiel.py`, `test_import_endpoints.py`
- `tests/integrite/test_exports_formules.py` (aucune formule dans un export)
- `tests/integration/test_api_sig.py` (couches SIG et leurs droits)
- E2E : `e2e/tests/features/import-plan.spec.ts`, `import-actions.spec.ts`

## Page d'aide liée

Notice référent, [§ 4.12 Les exports](../../documentation/docs/referent/exports.md) et [§ 4.3.2 Importer un plan depuis Excel](../../documentation/docs/referent/parametrage.md#432-importer-un-plan-depuis-un-fichier-excel). API : [Plans de gestion](../../documentation/docs/api/plans.md), [Couches SIG](../../documentation/docs/api/sig.md).

---

← [Suivi des actions, Bilan et planification annuelle](18-suivi.md) | [Index](../FONCTIONNALITES.md) | [Référentiels (importés et versionnés)](20-referentiels.md) →
