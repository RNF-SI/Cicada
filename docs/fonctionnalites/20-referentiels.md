# 20. Référentiels versionnés (GestRef, PressRef, TaxRef, HabRef)

## En bref

Les plans s'appuient sur des référentiels nationaux qui évoluent : types d'action (Eden 62 puis GestRef), pressions (PressRef), taxons (TaxRef), habitats (HabRef). Changer de version ne doit ni casser les plans existants ni décider à la place des gestionnaires. Le passage se fait **instance par instance**, sur décision d'un super admin.

## Une version = un dossier

```
backend/nomenclatures_data/referentiels_types_action/<version>/   (types d'action, README)
backend/nomenclatures_data/referentiels_versions/<ref>/<version>/ (PressRef, TaxRef, HabRef, README)
    version.json                    code, libellé, « depuis », « tables », versions provisoires, catégories écartées
    referentiel.csv                 code, libellé, mots-clés
    correspondance.csv              table depuis la version « depuis »
    correspondance_<VERSION>.csv    table depuis une autre version de départ
```

- **Jamais lus au démarrage.** Seul un passage change les données : `manage.py passage_types_action <version>` ou `passage_referentiel <ref> <version>` (simulation par défaut, `--appliquer [--sans-email]`, `--annuler`), ou la page d'administration. Tant qu'on ne le lance pas, une instance reste sur sa version.
- **Un seul dossier par référentiel** : celui du dernier passage (#791). Une nouvelle version remplace le précédent.
- **Une table par version de départ** (`tables`) : toutes les instances ne partent pas du même point. La version en service choisit sa table (`version_de_depart()`, `moteur._depart()`). Sans table pour elle, le passage se fait **sans table** (`sans_table`) : rien n'est converti d'office, tout code absent de la nouvelle version devient « à actualiser ». Seul un passage vers la version déjà en service est refusé.
- **La table passe avant le code** : d'une version à l'autre, un même code peut désigner autre chose. `_correspondance()` consulte la table avant de tenir un code pour repris tel quel ; `_creer_lignes_version()` donne alors à la version sa propre ligne, l'ancienne garde son libellé, désactivée.
- **Versions provisoires** (`versions_provisoires`) : leurs conversions automatiques ne sont pas reprises. Un objet converti d'office vers une version provisoire, non retouché, repart de son type d'origine (journal) et suit la table de cette origine ; un type choisi à la main suit la table de la version provisoire (`_Origines`). C'est le cas de la bêta Gestref d'octobre 2026 (`GESTREF_BETA`, migration `plans.0156`), dont la table depuis Eden 62 n'était qu'un essai : ne jamais s'en servir.
- **Mots-clés** (Gestref) : le niveau 4 n'est pas fait de types. Ses libellés sont rangés dans la définition du type de niveau 3 (`definition_du_type()`) et cherchés par le sélecteur.
- Les nomenclatures créées par un passage prennent leur identifiant à partir de `REFERENTIEL_ID_BASE`, pour ne jamais croiser les identifiants explicites de `import_nomenclatures` (qui les ignore en `--prune`). `import_nomenclatures --force` réapplique la version en service (`reappliquer_version_courante()`).

## Le passage

1. **Simulation** : objets convertis automatiquement, objets à choisir, table utilisée ou passage sans table.
2. **Application** :
   - correspondance **sûre ou probable** → nouveau code, informatif et modifiable ;
   - **à arbitrer** → l'objet garde son ancien code (cohabitation, #776), devient « à actualiser » avec ses équivalents proposés (`options`) ; le lien au suivi est conservé ;
   - plans validés **et archivés** compris ;
   - anciens codes **désactivés**, jamais supprimés : l'historique et l'annulation en ont besoin ;
   - une notification `referentiel_actions` par référent et par passage (à défaut l'admin de l'organisme), jamais une par action. Quand un autre référent actualise, notification de suivi regroupée (`referentiel_actions_suivi`).
3. **Annulation** : revient à la version de départ du dernier passage, à partir du journal. Refusée si un passage suivant a eu lieu : l'annuler d'abord.

Journal commun : `PassageReferentielObjet` (cible, objet, ancien et nouveau code, qui a actualisé). Les versions de tous les référentiels vivent dans `VersionReferentielActions`, distinguées par `referentiel` : toute requête sur les types d'action filtre `referentiel='TYPE_ACTION'`.

### Ce que le passage ne touche jamais

- La **catégorie d'action réserve** (`CATEGORIE_ACTION_RESERVE`, les 9 domaines CT88) est hors du référentiel versionné (#788) : aucun passage, actualisation ni annulation ne la crée, la désactive ou la modifie.
  - Les catégories d'une version (CS, IP, GE… de Gestref) sont de simples titres de groupe (`GROUPE_TYPE_ACTION`), sans nomenclature, lues par `libelles_groupes()` (sélecteur, CSV, repli du Bilan).
  - Une instance passée avant #788 est réparée automatiquement, une seule fois, par la migration `plans.0146_reparer_categories_reserve` (`categories_reserve.reparer()`). Une mise à jour ne demande jamais de commande ni de SQL manuels.
- Les **types complémentaires** (#792) sont convertis un par un (`_convertir_complementaires()`, ancien type noté pour l'annulation). À arbitrer, ils sont gardés, signalés « ancienne version » dans le formulaire, et n'entrent pas dans « Actions à actualiser ».

## Objets à actualiser

- **Bandeau non refermable** sur toutes les pages tant qu'un objet attend (`GET …/referentiel-actions/a-actualiser/compte/`, qui compte aussi les autres référentiels).
- **Page `/actions-a-actualiser`** : un onglet par référentiel. Choisir un code, ou « Accepter toutes les propositions » : seules les actions à équivalent unique, et qui ne deviendraient pas CS sans suivi.
- Le choix est **permis hors brouillon**, type seul : c'est la seule modification d'un plan validé ou archivé (#248).
- **Concurrence** : `actualiser-type` répond 409 `type_deja_modifie` (et l'actualisation générique 409 `code_deja_modifie`) si le type a changé entre-temps ; le `PATCH` du formulaire accepte `id_type_action_attendu` (400 si périmé).
- Une action qui **devient CS** sans suivi en reçoit un, existant ou nouveau (400 `suivi_requis` sinon). Un complémentaire CS suffit à garder le suivi (`devient_cs()`, `actualiser_type()`).

## Référentiels génériques (#779)

PressRef, TaxRef et HabRef suivent le même moteur : `apps/plans/referentiels/moteur.py` (charger, simuler, appliquer, annuler, actualiser, accepter) et `cibles.py` (ce que chaque référentiel touche : type de pression, taxons et habitats des enjeux, des responsabilités et des suivis).

## Consultation, administration, hub

- **Administration › Référentiels** (`/administration/referentiels`, #777, super admin) : version en service, versions livrées, simulation → application → progression → annulation (`views_referentiels_admin.py`, qui délègue aux types d'action ou au moteur).
- **Référentiels de données** (`/referentiels`, #778, tout connecté) : version en service et téléchargement CSV (`;`, UTF-8 BOM, en flux) (`views_referentiels_donnees.py`).
- **Hub** (#780) : chaque document d'index porte `codes_referentiel` (`TYPE_ACTION:…`, `PRESSREF:…`, `TAXREF:…`, `HABREF:…`). Le hub garde **toutes** les versions et correspondances : une recherche par type d'action retrouve les actions d'une instance restée sur une version antérieure. `equivalences.py` existe en **deux exemplaires** (CICADA lit les fichiers, le hub sa base) : même calcul des deux côtés. Limite : les équivalences sont par code, sans version ; une instance encore en bêta rapproche trop largement les séries renumérotées.
- **Import d'un classeur d'actions écrit avec une ancienne version** : voir [19. Exports et imports](19-exports-imports.md#2-actions-786).

## Où dans le code

| Sujet | Fichier |
|-------|---------|
| Types d'action | `apps/plans/referentiel_actions.py`, `models_referentiel.py`, `views_referentiel.py` |
| Autres référentiels | `apps/plans/referentiels/` |
| Catégorie réserve | `apps/plans/categories_reserve.py` |
| Groupes du sélecteur | `apps/core/action_type_groups.py` (`get_action_group`) |
| Écrans | page `/actions-a-actualiser`, `ActualiserTypeDialogComponent`, `ChoisirCodeDialogComponent`, `AdminReferentielsComponent`, `ReferentielsDonneesComponent` |

## Tests

`tests/integration/test_referentiel_types_action.py`, `test_gestref_v1.py`, `test_referentiels_generiques.py`, `test_referentiels_admin.py`, `test_referentiels_donnees.py` ; `tests/apps/search/test_equivalences_referentiel.py`, `hub/tests/test_referentiels.py`.

## Page d'aide liée

Exploitation : [administration › Référentiels](../../documentation/docs/administration/referentiels.md). Référent : notice, [§ 4.8.3 Les types d'action à actualiser](../../documentation/docs/referent/actions.md#483-les-types-daction-à-actualiser).
