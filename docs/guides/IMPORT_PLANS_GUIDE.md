# Import Excel d'un plan — guide développeur

Ce guide explique comment sont faits les deux classeurs réimportables d'un plan (contenu du plan, puis actions), comment un import se déroule dans le code et où faire évoluer le format. Les **règles** (qui importe, sur quel plan, modes d'import, ce qui voyage ou non, résolution des types d'action) sont dans la fiche [19. Exports et imports](../fonctionnalites/19-exports-imports.md#les-imports) ; elles ne sont pas répétées ici.

| Classeur | Module | Écran |
|---|---|---|
| Contenu du plan (arborescence) | `backend/apps/plans/services_import.py` | *Paramètres du plan* (`plan-settings.component`), grille de correction (`import-grid/`) |
| Actions | `backend/apps/plans/services_import_actions.py` (onglets Actions, Budgets, RH, paramétrage budgétaire) et `services_import_actions_fiche.py` (reste de la fiche, références par nom) | *Paramètres du plan*, étape « Correspondance avec Gestref » (#770) |

## Déroulé d'un import

1. **Lecture** : `parse_workbook()` / `parse_actions_workbook()`. Le classeur passe par `ouvrir_classeur()` : 5 Mo au plus (`TAILLE_MAX_CLASSEUR`), lecture en flux, dimensions déclarées ignorées (un fichier minuscule qui annonce une cellule `XFD1048576` ferait sinon exploser la mémoire). Un onglet ou une colonne obligatoire manquant lève `ArborescenceImportError` (400).
2. **Validation** : `validate_import()` / `validate_actions_import()` remplissent un `ImportReport` — erreurs (bloquantes) et avertissements, chacun situé par onglet, ligne et colonne, plus un décompte de ce qui serait créé. Rien n'est écrit.
3. **Import** : `execute_import()` / `execute_actions_import()` revalident, puis écrivent dans **une transaction**. Si la validation échoue, ils lèvent `ValueError(report)` ; la vue renvoie 400 avec le rapport.

Le rapport (`ImportReport.as_dict()`) porte `can_import`, `n_errors`, `n_warnings`, `issues` (`sheet`, `row`, `column`, `level`, `message`) et `summary`. La validation du contenu du plan y ajoute `data` (les lignes lues, pour la grille de correction) ; celle des actions, `appariements` et `organisme_appariement` (#770).

### Endpoints

Actions du `PlanGestionViewSet`, sous `/api/plans/plans/`. Schéma détaillé : OpenAPI ([référence de l'API](../../documentation/docs/api/plans.md)).

| Méthode | Chemin | Rôle |
|---|---|---|
| GET | `example-arborescence-xlsx/`, `example-actions-xlsx/` | Classeurs exemples fictifs, tout connecté |
| GET | `{id}/export-arborescence-xlsx/` (`?empty=1` : modèle vierge) | Classeur du contenu du plan ; droit d'export |
| GET | `{id}/export-actions-xlsx/` | Classeur des actions ; droit d'export |
| POST | `{id}/import-arborescence/validate/`, `{id}/import-arborescence/` | Validation, import (multipart `file`, `mode`) |
| POST | `{id}/import-arborescence/validate-data/`, `{id}/import-arborescence/import-data/` | Même chose depuis la grille de correction (#9), en JSON |
| GET | `{id}/import-arborescence/existing-summary/` | Ce que le mode `replace` supprimerait |
| GET | `import-arborescence-schema/` | Onglets et colonnes du format (`describe_schema()`), pour la grille |
| POST | `read-xlsx/` | Lit un classeur quelconque pour une correspondance de colonnes (#10) ; l'écran correspondant est désactivé (« Prochainement ») |
| POST | `{id}/import-actions/validate/`, `{id}/import-actions/` | Validation, import (multipart `file`, `appariements`) |

## Conventions communes

- Un onglet `Lisez-moi` en tête ; dans chaque onglet de saisie, une description en ligne 1, les **en-têtes en ligne 2**, les données à partir de la ligne 3.
- Les colonnes se retrouvent **par leur en-tête**, sans tenir compte de la casse ni des accents (`_norm()`) : leur ordre est libre, une colonne inconnue est ignorée.
- **Ligne exemple** : dans le modèle vierge, une première ligne grisée dont la première cellule vaut `(exemple)` ; elle n'est jamais importée (`_is_example_row()`).
- Un onglet `Listes` **masqué** alimente les listes déroulantes des colonnes de nomenclature. Les colonnes de rattachement proposent la liste des codes de l'onglet visé ; pour une cellule à plusieurs valeurs, cette liste n'est qu'une aide.
- Les nomenclatures s'écrivent par leur **libellé** (`_NomenclatureResolver`), les booléens en Oui / Non.
- À l'écriture, `neutraliser_formules()` transforme toute formule en texte (voir la fiche 19).

## Classeur du contenu du plan

Onglets : `Enjeux`, `Facteurs`, `Pressions`, `OLT`, `NE`, `OO`, `RA`, `Indicateurs`, `Metriques`, `Blocs`, `Grilles`, `Taxons`, `Habitats`, `Géologie` (format 1.2, facultatif), `Listes` (masqué). Structure représentée : [16. Arborescence](../fonctionnalites/16-arborescence.md#les-deux-branches).

### Codes logiques

- Chaque ligne porte un **code libre** choisi par le rédacteur (`E1`, `F1`, `P1`, `I1`…), unique dans son onglet. Ces codes ne sont pas gardés en base : ils ne servent qu'à relier les lignes du classeur.
- Un rattachement se fait en reportant le code du parent dans la colonne dédiée (`enjeu`, `facteur`, `olt`…).
- Les liens multiples (un facteur partagé entre plusieurs enjeux, #552 ; un OO rattaché à plusieurs pressions) s'écrivent dans une **cellule à plusieurs valeurs**, séparées par des virgules ou des points-virgules (`E1,E3`).
- **Éléments partagés** (format 1.2) : un niveau d'exigence sous plusieurs OLT (#963), un résultat attendu sous plusieurs OO, un indicateur sous plusieurs niveaux d'exigence ou plusieurs résultats attendus (#585) portent la liste de leurs parents dans la colonne de rattachement (`O1,O3`). Le **premier** code est le parent porteur (`id_olt`, `id_oo`, `id_ne` / `id_resultat_attendu`), les suivants vont dans les tables de liaison (`CorNeOlt`, `CorRaOo`, `CorIndicateurNe` / `CorIndicateurRa`). Un classeur 1.0 ou 1.1, qui n'a qu'un code par cellule, s'importe toujours.

### Aller-retour

Exporter puis réimporter un plan dans un plan vierge redonne les **mêmes classeurs**, cellule par cellule (hors identifiants techniques) : `tests/apps/plans/test_import_aller_retour.py` le vérifie sur un plan qui réunit les partages, un facteur lié à plusieurs enjeux, un OO à double rattachement, la géologie et des métriques homonymes. Toute nouvelle donnée de l'arborescence ou de la fiche action doit entrer dans ce test, sinon elle se perd au voyage. Restent hors du voyage, par choix : les mesures et le réalisé, les responsabilités, l'indicateur de réponse sans action (#970). L'ordre d'affichage n'est pas porté par le classeur : une liste que l'original trie par ordre de saisie (sites ou métriques d'une action, pressions d'un facteur lié à plusieurs enjeux) peut sortir dans l'ordre de l'arborescence.

### Points d'attention

- `Enjeux` : `libellé` unique dans le plan, `intitulé court` de 25 caractères au plus, `catégorie` (Enjeu / FCR) obligatoire. Types écologiques et socio-économiques en cellule à plusieurs valeurs.
- `Facteurs` : un facteur lié à plusieurs enjeux dont les pressions diffèrent d'un enjeu à l'autre (#953) s'écrit en plusieurs lignes, une par jeu de pressions, réunies par la colonne `même facteur que` (code de la première ligne). L'import les réunit par `facteur_variantes.reunir()` ; même libellé obligatoire, et jamais deux lignes du même facteur sous un même enjeu (`_valider_lignes_d_un_facteur()`).
- `OO` : un OO rattaché directement à un enjeu ou un FCR, sans pression, se déclare par la colonne `enjeu (FCR)`, `pressions` vide. Un OO qui a les deux rattachements (#931) garde les deux colonnes remplies.
- `Indicateurs` : les parents sont **soit** des niveaux d'exigence (`N…`), **soit** des résultats attendus (`R…`), jamais les deux. Un indicateur porté à la fois par un NE et un RA (donnée ancienne) n'est écrit qu'une fois, sous son NE.
- `Metriques` (format 1.1, #787) : type, unité, format (Simple / Grille), pondération, état de référence et bloc principal (intitulé, sens, bornes extrêmes, parenthèses ET / OU). Le `nom` est obligatoire, sauf pour une métrique de type « Indéterminé » (#339) et pour la métrique d'un indicateur de **réponse**, enregistrée sans nom à la saisie (#398, #969).
- `Blocs` : blocs complémentaires d'une métrique (`bloc` = 1, 2…, opérateur OU / ET). `Grilles` : une ligne par métrique, bloc (`0` = principal) et palier (1 très mauvais … 5 très bon). Une erreur de forme (nombre, palier, bloc inconnu) bloque ; un seuil incohérent n'est qu'un avertissement (`_valider_grilles()`). Une métrique sans ligne de grille reste « indéterminée ».
- `Taxons` / `Habitats` : rattachés à un enjeu par la colonne `cible`. Les colonnes `cd_nom` / `cd_hab` doivent exister ; une cellule vide est acceptée si le nom (ou, pour un habitat, le code typologique comme « 7110 ») permet de retrouver le code (`_resolve_bio_refs()`, signalé en avertissement). Code introuvable ou ambigu : erreur ; un code typologique partagé par plusieurs habitats (« 1410 ») est départagé par le libellé. Un habitat sans code et absent de HabRef est repris avec son seul libellé (avertissement). Les taxons portent aussi leur `nom vernaculaire` (format 1.2).
- `Géologie` (format 1.2) : une ligne par élément INPG (`identifiant INPG`, `nom / précision`) ou par objet géologique (nomenclature `TYPE_OBJET_GEOLOGIQUE`), rattachée à un enjeu par `cible`.

## Classeur des actions

Il est **généré depuis le plan cible**, parce que les codes logiques de l'arborescence ne sont pas gardés en base : les onglets de référence donnent à chaque indicateur, poste et organisme du plan un code lisible et son identifiant.

| Onglet | Contenu |
|---|---|
| `Indicateurs`, `Postes`, `Organismes` | Référence, **protégés** (lecture seule) : on ne modifie pas la colonne `id` |
| `Listes` | Masqué et protégé |
| `Actions` | Une action par ligne : code, indicateur (code de référence), libellé, types d'action, priorité, années, paramétrage budgétaire, opérateurs, financeurs, et les champs simples de la fiche |
| `Budgets` | Montants par action, année (ou `Période`, #735) et, selon le mode, organisme |
| `RH` | Jours par action et année, sur un poste, un organisme ou l'année, avec la catégorie de dépense (#597) |
| `Annees`, `Emprises`, `Fonctions`, `Financements`, `Suivis`, `Protocoles` | Reste de la fiche (#786), facultatifs à l'import |

### Budgets et RH selon le paramétrage

Le paramétrage d'une action (mode de ventilation, déclinaisons par type de coût et par poste, saisie automatique du coût salarial) vient de l'onglet `Actions`. Une cellule vide est **déduite** des lignes saisies (`_resolve_settings()`) : un poste en RH → mode « + type de poste » ; des coûts, des enveloppes ou du temps en investissement → « par type de budget » ; un organisme → « par organisme » ; sinon aucune ventilation. Colonne « déclinaison par type de poste » vide (classeur plus ancien) : cochée dès que les coûts sont détaillés.

- **Colonnes de `Budgets` lues** (`_allowed_budget_cols()`) : coûts non détaillés → budget total (sans type de budget) ou enveloppes fonctionnement / investissement ; coûts détaillés → le détail des coûts, plus le coût salarial s'il est saisi ; sans type de budget, pas de colonne d'investissement. Une colonne d'organisme dans les modes ventilés par organisme.
- **Cible des lignes de `RH`** (`_rh_target()`) : un poste si le temps est décliné par poste, un organisme dans `by_org` / `by_org_type`, sinon l'année.
- **Erreurs** : montant dans une colonne que le mode n'affiche pas, organisme ou poste manquant ou inattendu, code inconnu ou étranger au plan, ligne de budget en double.
- **Avertissements** : réglage sans effet pour le mode ; année de budget ou de RH hors de la période de l'action (l'année est créée).
- Comme la fiche action, l'import renseigne `OperationAnnee.budget` (total de l'année) et `etp`, marque l'année programmée dès qu'elle porte un montant, et rattache une action ventilée par organisme aux sites du plan que gèrent ses organismes.
- Les emprises sont écrites en GeoJSON, découpées en parties de 30 000 caractères (`TAILLE_PARTIE_GEOJSON`) : une cellule Excel en contient au plus 32 767.

## Faire évoluer le format

**Une colonne du contenu du plan** : ajouter une `Column` à l'onglet voulu dans `_build_schema()` (`services_import.py`) — `key`, `header`, et selon le cas `required`, `nomenclature` (liste déroulante), `boolean`, `multi`, `ref` (codes d'un autre onglet), `value` (pré-remplissage depuis l'objet). La lecture, la grille de correction (`describe_schema()`) et le filtrage des données JSON (`sanitize_parsed()`) la prennent d'eux-mêmes ; il reste à la contrôler dans `validate_import()` et à l'écrire dans `execute_import()`.

**Un onglet** : un nouveau `Sheet` doit être `optional=True`, pour qu'un classeur plus ancien reste importable, et le changement de structure incrémente `FORMAT_VERSION`.

**Un champ simple de la fiche action** (texte, booléen, nombre, date, mois, nomenclature) : ajouter un `Champ` à `CHAMPS_ACTION`, `CHAMPS_SUIVI`, `CHAMPS_PROTOCOLE` ou `CHAMPS_POSTE` (`services_import_actions_fiche.py`). Le `genre` choisit le codec (`vers_cellule()` / `depuis_cellule()`) ; export, validation et import suivent. Une colonne qui touche au paramétrage budgétaire va dans `_ACTION_COLUMNS` (`services_import_actions.py`) et doit suivre les règles de `operation-budget.ts`. Un nouvel onglet de la fiche s'ajoute à `ONGLETS_FICHE`.

Dans tous les cas, un test d'**aller-retour** (export → import → mêmes objets) verrouille le changement, et le classeur exemple (`_example_plan_rows()`, `_actions_example_data()`) montre la nouvelle colonne.

## Tests

- `backend/tests/apps/plans/test_import_arborescence.py`, `test_import_arborescence_grilles.py` : contenu du plan, aller-retour, liens partagés, grilles
- `backend/tests/apps/plans/test_import_actions.py` (aller-retour pour chacun des six modes de ventilation, règles miroir de `operation-budget.ts`), `test_import_actions_portable.py` (autre instance), `test_import_actions_referentiel.py` (types d'action)
- `backend/tests/apps/plans/test_import_endpoints.py` : couche HTTP, verrou brouillon, exemples
- `backend/tests/integration/test_import_actions_appariement.py` (#770)
- E2E : `frontend/e2e/tests/features/import-plan.spec.ts`, `import-actions.spec.ts` (classeur produit à la volée par l'export, pas de fichier binaire versionné)
