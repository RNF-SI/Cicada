# 20. Référentiels (importés et versionnés)

## En bref

- **Référentiels importés** : nomenclatures, TaxRef, HabRef, INPG, protocoles standardisés (CAMPanule, MhéO, RNF), découpage administratif. Chargés par les commandes `import_*` à chaque démarrage du conteneur `web` (`backend/docker/entrypoint.sh`), chacune sautant ce qui est déjà en place. Voir [Référentiels importés](#référentiels-importés).
- **Référentiels versionnés** : les plans s'appuient sur des référentiels nationaux qui évoluent : types d'action (Eden 62 puis GestRef), pressions (PressRef), taxons (TaxRef), habitats (HabRef). Changer de version ne doit ni casser les plans existants ni décider à la place des gestionnaires. Le passage se fait **instance par instance**, sur décision d'un super admin.

## Une version = un dossier

```
backend/nomenclatures_data/referentiels_types_action/<version>/   (types d'action, README)
backend/nomenclatures_data/referentiels_versions/<ref>/<version>/ (PressRef, TaxRef, HabRef, README)
    version.json                    code, libellé, « depuis », « tables », versions provisoires, catégories écartées
    referentiel.csv                 code, libellé, mots-clés
    correspondance.csv              table depuis la version « depuis »
    correspondance_<VERSION>.csv    table depuis une autre version de départ
```

Colonnes :

| Fichier | Colonnes |
|---|---|
| `referentiel.csv` | `code,libelle,mots_cles`. Gestref : niveau 1 (`CS`) = catégorie (titre de groupe), niveaux 2 et 3 (`CS.1`, `CS.1.1`) = types ; `mots_cles` séparés par `\|`. Obligatoire pour PressRef (nomenclature), facultatif pour TaxRef / HabRef (codes alors vérifiés dans la base importée) |
| `correspondance*.csv` | `ancien_code,nouveau_code,confiance,options,note` ; `confiance` ∈ `sure`, `probable`, `a_arbitrer` ; `options` : équivalents séparés par `\|`. Ne lister que les codes qui changent : un code absent de la table et présent dans la nouvelle version est repris tel quel |

Exemple de `version.json` pour une version suivante, rejointe depuis deux versions de départ :

```json
{
  "code": "GESTREF_V2", "libelle": "Gestref V2", "depuis": "GESTREF_V1",
  "tables": {"GESTREF_V1": "correspondance.csv", "EDEN62": "correspondance_EDEN62.csv"}
}
```

Sans `tables`, `correspondance.csv` est la table de `depuis`. Entre deux versions officielles, les conversions s'enchaînent (chaque objet part du code qu'il porte) ; `versions_provisoires` ne sert qu'à une version dont les conversions automatiques ne valaient pas (une bêta).

- **Jamais lus au démarrage.** Seul un passage change les données : `manage.py passage_types_action <version>` ou `passage_referentiel <ref> <version>` (simulation par défaut, `--appliquer [--sans-email]`, `--annuler`), ou la page d'administration. Tant qu'on ne le lance pas, une instance reste sur sa version.
- **Un seul dossier par référentiel** : celui du dernier passage (#791). Une nouvelle version remplace le précédent.
- **Une table par version de départ** (`tables`) : toutes les instances ne partent pas du même point. La version en service choisit sa table (`version_de_depart()`, `moteur._depart()`). Sans table pour elle, le passage se fait **sans table** (`sans_table`) : rien n'est converti d'office, tout code absent de la nouvelle version devient « à actualiser ». Seul un passage vers la version déjà en service est refusé.
- **La table passe avant le code** : d'une version à l'autre, un même code peut désigner autre chose. `_correspondance()` consulte la table avant de tenir un code pour repris tel quel ; `_creer_lignes_version()` donne alors à la version sa propre ligne, l'ancienne garde son libellé, désactivée.
- **Versions provisoires** (`versions_provisoires`) : leurs conversions automatiques ne sont pas reprises. Un objet converti d'office vers une version provisoire, non retouché, repart de son type d'origine (journal) et suit la table de cette origine ; un type choisi à la main suit la table de la version provisoire (`_Origines`). C'est le cas de la bêta Gestref d'octobre 2026 (`GESTREF_BETA`, migration `plans.0156`), dont la table depuis Eden 62 n'était qu'un essai : ne jamais s'en servir.
- **Mots-clés** (Gestref) : le niveau 4 n'est pas fait de types. Ses libellés sont rangés dans la définition du type de niveau 3 (`definition_du_type()`, « Comprend : … ») et servent à retrouver ce type (#914) :
  - le sélecteur de types cherche dans la définition ;
  - l'index de l'exploration porte les précisions du type principal et des types complémentaires (`precisions_du_type()`, `_documents_actions()`) ; le hub reçoit ce texte tel quel ;
  - l'import d'un classeur accepte une précision à la place du type, si un seul type actif la porte (`ResolveurTypesImport._par_precision()`).
- Les nomenclatures créées par un passage prennent leur identifiant à partir de `REFERENTIEL_ID_BASE`, pour ne jamais croiser les identifiants explicites de `import_nomenclatures` (qui les ignore en `--prune`). `import_nomenclatures --force` réapplique la version en service (`reappliquer_version_courante()`).

## Le passage

1. **Simulation** : objets convertis automatiquement, objets à choisir, table utilisée ou passage sans table.
2. **Application** :
   - correspondance **sûre ou probable** → nouveau code, informatif et modifiable ;
   - **à arbitrer** → l'objet garde son ancien code (cohabitation, #776), devient « à actualiser » avec ses équivalents proposés (`options`) ; le lien au suivi est conservé ;
   - plans validés **et archivés** compris ;
   - anciens codes **désactivés**, jamais supprimés : l'historique et l'annulation en ont besoin ;
   - une notification `referentiel_actions` par référent et par passage (à défaut l'admin de l'organisme), jamais une par action. Quand un autre référent actualise, notification de suivi regroupée (`referentiel_actions_suivi`).
3. **Annulation** : revient à la version de départ du dernier passage, à partir du journal. Refusée si un passage suivant a eu lieu : l'annuler d'abord. Les choix des référents (lignes « actualisé ») sont défaits avec le reste ; les suivis créés lors d'un choix restent. À l'écran, une case « J'ai compris » est exigée dès qu'un choix serait défait (`acknowledgeText` de `ConfirmDialogComponent`).
   - **Notifications (#920)** : seules celles **du passage** sont retirées, reconnues à `Notification.reference` (`reference_passage()`, `retirer_notifications()`) ; celles d'avant #920, sans référence, à leur date et au début de leur titre. Chaque destinataire reçoit `referentiel_annule` (dans l'application, sans e-mail, `notifier_annulation()`) : choix conservés, ou plus rien à actualiser.
4. **Réapplication vers la même version (#920)** : les choix du dernier passage annulé vers cette version sont repris (`_Reprises`, moteur compris) si l'objet porte encore le type d'avant ce choix (personne n'y a touché depuis l'annulation) et si le type choisi est un type de la version. Une action que le choix avait fait passer en CS garde son suivi ; supprimé depuis, le choix n'est pas repris. Repris : ligne « actualisé » avec auteur et date d'origine, `precedent` vers la ligne annulée, note « Repris du passage annulé du … » ; sinon l'objet suit la table et la note dit pourquoi. La simulation compte `choix_repris` / `choix_non_repris`, la notification du passage compte les choix repris, la page « à actualiser » les marque (`repris`). Types complémentaires : un choix fait dans le formulaire de l'action n'est pas défait par l'annulation (seules les conversions automatiques le sont), il se retrouve donc tel quel. Vers une **autre** version (#921) : un passage annulé parti de la version en service, vers une version dont la nouvelle a une table (`tables`), voit ses choix convertis par cette table et repris s'ils y ont un équivalent unique (`enchainement.reprendre()`, `_Reprises.conversion`) ; note « Repris du passage annulé vers … ».
5. **Version suivante avant la fin des choix (#921)** — `apps/plans/referentiels/enchainement.py`, utilisé par les deux moteurs :
   - **tables gardées en base** : chaque passage écrit dans `VersionReferentielActions.tables` les tables de sa version (`tables_en_json()`), puisque seul le dernier dossier est livré ; la migration `plans.0165` relève celles des versions déjà appliquées dont le dossier est encore livré (`relever_tables_livrees()`) ;
   - **élément encore « à actualiser »** dans le passage en service (`_Enchainement.attente()`, `moteur._Attentes`) : une table livrée depuis la version de son code passe avant ; sinon `traduire_aides()` convertit ses options (ordre gardé, sans doublon), garde la suggestion si son équivalent est unique, retire une option sans équivalent (note si c'était la suggestion), met les notes bout à bout (« A → B : … · B → C : … »). Il reste à arbitrer. Nouvelle ligne avec `precedent` vers l'ancienne, qui passe `reporte` (hors listes, bandeau, vue de suivi) ; `en_attente_depuis()` donne la date du premier passage de la suite (page des référents) ;
   - **objet sans ligne au journal** dont le type vient d'une version plus ancienne (types d'action : `_Enchainement.ancienne()`, version retrouvée par l'identifiant de la nomenclature dans `lignes`) : `Graphe.etapes()` trouve le chemin de tables gardées jusqu'à la nouvelle version, `enchainer()` le suit — posé d'office si chaque étape est sûre ou probable et mène à un seul code ;
   - **notifications** : celles du passage précédent sont retirées à l'application (une seule par référent), la nouvelle compte les éléments reportés ; **simulation** : `attente` (total, version et date du passage en attente, options gardées, suggestions perdues, par plan) ;
   - **annulation** : `reprendre_attentes()` remet `a_actualiser` les lignes reportées par ce passage ; `notifier_annulation()` le dit.

Journal commun : `PassageReferentielObjet` (cible, objet, ancien et nouveau code, qui a actualisé). Les versions de tous les référentiels vivent dans `VersionReferentielActions`, distinguées par `referentiel` : toute requête sur les types d'action filtre `referentiel='TYPE_ACTION'`.

### Ce que le passage ne touche jamais

- La **catégorie d'action réserve** (`CATEGORIE_ACTION_RESERVE`, les 9 domaines CT88) est hors du référentiel versionné (#788) : aucun passage, actualisation ni annulation ne la crée, la désactive ou la modifie.
  - Les catégories d'une version (CS, IP, GE… de Gestref) sont de simples titres de groupe (`GROUPE_TYPE_ACTION`), sans nomenclature, lues par `libelles_groupes()` (sélecteur, CSV, repli du Bilan).
  - Une instance passée avant #788 est réparée automatiquement, une seule fois, par la migration `plans.0146_reparer_categories_reserve` (`categories_reserve.reparer()`). Une mise à jour ne demande jamais de commande ni de SQL manuels.
  - `reparer_categories_reserve` (sans option : simulation ; `--appliquer`) montre ce que fait la réparation : 9 catégories réactivées avec leurs libellés d'origine, catégories créées par le passage (≥ `REFERENTIEL_ID_BASE`) désactivées, catégorie d'avant le passage rendue à chaque action du journal sauf choix manuel depuis ; elle liste ce qu'elle ne peut retrouver (actions portant une catégorie Gestref sans trace au journal, actions sans type ni catégorie).
- Les **types complémentaires** (#792) sont convertis un par un (`_convertir_complementaires()`, ancien type noté pour l'annulation). À arbitrer, ils sont gardés, signalés « ancienne version » dans le formulaire, et n'entrent pas dans « Actions à actualiser ».

## Objets à actualiser

- **Bandeau non refermable** sur toutes les pages tant qu'un objet attend (`GET …/referentiel-actions/a-actualiser/compte/`, qui compte aussi les autres référentiels).
- **Page `/actions-a-actualiser`** : un onglet par référentiel. Choisir un code, ou accepter les propositions (« … de ce plan » dans chaque bloc, « … de tous les plans » en tête quand plusieurs plans sont concernés ; `plan` passé à `accepter-propositions/`) : seules les actions à équivalent unique, et qui ne deviendraient pas CS sans suivi. Chaque bloc renvoie au plan.
- Le choix est **permis hors brouillon**, type seul : c'est la seule modification d'un plan validé ou archivé (#248).
- **Concurrence** : `actualiser-type` répond 409 `type_deja_modifie` (et l'actualisation générique 409 `code_deja_modifie`) si le type a changé entre-temps ; le `PATCH` du formulaire accepte `id_type_action_attendu` (400 si périmé).
- Une action qui **devient CS** sans suivi en reçoit un, existant ou nouveau (400 `suivi_requis` sinon). Un complémentaire CS suffit à garder le suivi (`devient_cs()`, `actualiser_type()`). Au passage, une correspondance sûre ou probable vers CS est appliquée d'office, sans suivi : la simulation les compte à part (`devient_cs.automatiques`).

## Référentiels génériques (#779)

PressRef, TaxRef et HabRef suivent le même moteur : `apps/plans/referentiels/moteur.py` (charger, simuler, appliquer, annuler, actualiser, accepter) et `cibles.py` (ce que chaque référentiel touche) :

| Référentiel | Ce qui est remappé | Version de départ (relevée en base au premier passage) |
|---|---|---|
| PressRef | type de pression des pressions (nomenclature `TYPE_PRESSION`) et leurs codes complémentaires (`CorPressionTypePression`, cible `pression_complementaire`, #929 : un complémentaire devenu identique au principal ou à un autre complémentaire est retiré) | `PRESSREF_CARET_V1` |
| TaxRef | taxons des enjeux (`CorEnjeuTaxon`) et des responsabilités de site (`CorResponsabiliteTaxon`) | `TAXREF_V<version importée>` |
| HabRef | habitats des enjeux, des responsabilités de site et des suivis (`SuiviInventaire.habitats`) | `HABREF_V<version importée>` |

TaxRef / HabRef : **importer d'abord** la nouvelle version (`import_taxref --taxref-version …`) ; le passage remappe ensuite les codes, et deux anciens taxons fusionnés dans un même enjeu n'y laissent qu'une ligne.

**Journal et éléments à actualiser (#835).** Le journal (`PassageReferentielObjet`) désigne l'élément par `objet_id`, sans clé étrangère :
- les formulaires d'enjeu et de responsabilité mettent leurs taxons et habitats à jour **en place**, par code (`synchroniser_taxons()`, `synchroniser_habitats()`, `serializers_enjeux.py`) : jamais supprimer puis recréer une ligne suivie, sa clé changerait ;
- supprimer l'élément (taxon, habitat, pression, suivi) clôt ses lignes « à actualiser » (statut `retire`, signal `clore_lignes_du_journal`) : elles sortent du bandeau et des listes (`objets_courants()`). Les lignes déjà orphelines ont été rattachées à la ligne recréée ou closes par la migration `plans.0160` ;
- `appliquer` et `annuler` (moteur et types d'action) prennent d'abord un verrou consultatif PostgreSQL par référentiel (`moteur.verrouiller()`), avant le contrôle « déjà en service » : un second clic attend le premier passage puis est refusé.

## Consultation, administration, hub

- **Administration › Référentiels** (`/administration/referentiels`, #777, super admin) : version en service, versions livrées, simulation → application → progression → annulation (`views_referentiels_admin.py`, qui délègue aux types d'action ou au moteur).
  - **Versions à décider (#956)** : versions livrées dont le code n'est pas celui en service (`referentiels/livraison.py`, `versions_a_decider()`, même règle que `applicable`). Pastille sur l'entrée du menu (`GET …/referentiels/admin/a-decider/`, lue à l'ouverture de l'administration puis recalculée par la page à chaque état ou passage). Annonce `referentiel_disponible` aux super admins, dans l'application, **une fois par version** : `annoncer_referentiels` au démarrage (`entrypoint.sh`), annonce notée dans `AnnonceVersionReferentiel` (ne revient ni après la purge des notifications lues, ni après une annulation) ; sans super admin actif, rien n'est noté. Notes de version : section « Nouvelle version de référentiel » (`scripts/notes-de-version.py`, par code).
  - **Vue de suivi (#921)** : `GET …/referentiels/admin/<ref>/attente/` liste, par plan, les lignes « à actualiser » du passage en service et leurs destinataires (`attente_par_plan()`), plans sans destinataire signalés ; `POST …/relancer/` (`{plan?}`) envoie une notification `referentiel_actions` **avec e-mail** par destinataire, tous plans confondus (`relancer_referents()`, référence du passage : retirée avec lui à l'annulation).
- **Référentiels de données** (`/referentiels`, #778, tout connecté) : version en service et téléchargement CSV (`;`, UTF-8 BOM, en flux) (`views_referentiels_donnees.py`).
- **Hub** (#780) : chaque document d'index porte `codes_referentiel` (`TYPE_ACTION:…`, `PRESSREF:…`, `TAXREF:…`, `HABREF:…`). Le hub garde **toutes** les versions et correspondances : une recherche par type d'action retrouve les actions d'une instance restée sur une version antérieure. `equivalences.py` existe en **deux exemplaires** (CICADA lit les fichiers, le hub sa base) : même calcul des deux côtés. Limite : les équivalences sont par code, sans version ; une instance encore en bêta rapproche trop largement les séries renumérotées.
- **Import d'un classeur d'actions écrit avec une ancienne version** : voir [19. Exports et imports](19-exports-imports.md#2-actions-786).

## Référentiels importés

Les structures (noms de schémas et de tables) suivent GeoNature, mais CICADA les crée et les remplit dans **sa propre base**. Schémas et extensions : migrations + `docker/postgres/init.sql` (repris par `cicada-prepare-db` pour une base externe).

### Démarrage

`backend/docker/entrypoint.sh` : `migrate` → `import_nomenclatures` → `import_habref` → `import_taxref ${TAXREF_IMPORT_OPTS}` → `import_inpg` → `import_campanule` → `import_ref_geo` → `rebuild_search_index --if-stale` → `collectstatic` → `check`. Chaque import est **non bloquant** (`|| echo "WARN: …"`). `TAXREF_IMPORT_OPTS` est transmis au conteneur `web` par les deux compose (développement et paquet, #903).

### Nomenclatures (`ref_nomenclatures`)

- Tables : `bib_nomenclatures_types` (`id_type`, `mnemonique`, `label`, `definition`), `t_nomenclatures` (`id_nomenclature`, `id_type`, `cd_nomenclature`, `mnemonique`, `label`, `definition`, `hierarchy`, `actif`). Modèles `TypeNomenclature`, `Nomenclature` (`apps/core/models.py`).
- Fichiers : `backend/nomenclatures_data/types_inserts.sql`, `nomenclatures_inserts.sql` (identifiants explicites, jamais ≥ `REFERENTIEL_ID_BASE`).
- `import_nomenclatures` : sans option, ne fait rien si les tables comptent au moins autant de lignes **d'identifiant inférieur à `REFERENTIEL_ID_BASE`** que les fichiers ont d'`INSERT` (#905 : les nomenclatures créées par un passage ne masquent plus une valeur ajoutée aux fichiers) ; base partielle → upsert. `--force` : upsert `INSERT … ON CONFLICT DO UPDATE` (ajoute, met à jour libellés / définitions / hiérarchies, ne supprime rien), puis `reappliquer_version_courante()` et `reappliquer_versions_courantes()`. `--prune` (implique `--force`) : supprime les entrées absentes des fichiers, sauf celles référencées (avertissement) et la plage des passages.
- Après modification des fichiers SQL : `import_nomenclatures --force` en local ; sur les instances, la donnée doit arriver par une migration ou par le rechargement du démarrage (jamais une commande à lancer après la mise à jour).
- API : `GET /api/nomenclatures/?type=<mnémonique>` (`search`, `prefix`, `ordering`), `GET /api/nomenclatures/{id}/`.

### TaxRef (`taxonomie`)

- Tables : `taxref` (PK `cd_nom`), `bib_taxref_rangs`, `bib_taxref_habitats`, `bib_taxref_statuts`, `t_meta_taxref` (version, `taxref` ou `taxref_lite`), vue matérialisée `vm_taxref_list_forautocomplete` (noms valides, `search_name` = nom latin + vernaculaire). Modèles `Taxref`, `TMetaTaxref` (`apps/taxonomy/`).
- `import_taxref` (`--taxref-version`, `--force`, `--lite`, `--cache-dir`) : archive téléchargée depuis `geonature.fr` à l'adresse de `TAXREF_VERSIONS` (`adresse_taxref()` ; une version absente de la table est refusée, aucune adresse n'est devinée, #905), gardée dans `<tmp>/cicada_taxref_cache/TAXREF_v<version>.zip` ; puis, dans une transaction : référentiels annexes, `COPY FROM STDIN` du CSV (WIN1252, tabulation), vue matérialisée, index trigramme (`gin_trgm_ops`), métadonnées. Une version `lite` installée est rechargée en complet dès qu'on lance l'import sans `--lite`.
- Index sans accents : `ALTER FUNCTION public.unaccent(text) IMMUTABLE` puis index sur `unaccent(search_name)`, dans un SAVEPOINT : si l'application n'est pas propriétaire de `unaccent`, l'index est sauté sans annuler l'import.
- `--lite` : noms de référence seulement, rangs espèce et supérieurs (`LITE_RANGS_ALLOWED`), plafond par groupe INPN (`LITE_GROUP_CAPS`, défaut `LITE_DEFAULT_CAP`).
- **Nouvelle version** : changer `DEFAULT_VERSION` (et ajouter son URL dans `TAXREF_VERSIONS`), livrer le dossier `referentiels_versions/taxref/<version>/`. Chaque instance télécharge la nouvelle version au démarrage qui suit sa mise à jour ; le super admin fait ensuite le passage.
- **Pas de FK vers `taxonomie.taxref`** : les plans stockent `cd_nom` et une copie du nom (`nom_complet`, `nom_vern`), ce qui permet de vider et recharger la table (`TRUNCATE … CASCADE`).
- `refresh_taxref_views` : `REFRESH MATERIALIZED VIEW CONCURRENTLY`.

### HabRef (`ref_habitats`)

- Tables : `typoref`, `habref` (PK `cd_hab`), `habref_corresp_hab`, `habref_corresp_taxon`, `autocomplete_habitat` (dénormalisée). Modèles `Habref`, `Typoref` (`apps/habitats/`).
- `import_habref` (`--habref-version`, `--force`, `--cache-dir`) : adresse de `HABREF_VERSIONS` (`adresse_habref()`), version chargée notée dans `ref_habitats.t_meta_habref` ; « installé » = `habref` non vide **à cette version** (une instance chargée avant #905, sans version notée, a la v50). **Nouvelle version**, comme TaxRef : l'ajouter à `HABREF_VERSIONS`, changer `DEFAULT_VERSION`, livrer `referentiels_versions/habref/<version>/` ; chaque instance la charge au démarrage qui suit sa mise à jour, puis le super admin fait le passage. Pas de FK vers `habref` (les plans stockent `cd_hab`) : le rechargement ne touche pas leurs données.

### INPG (`ref_inpg`)

- Table `inpg` (PK `id_inpg`, `id_metier`, `lb_site`, `geom` MultiPolygon 4326, région, départements, communes, intérêt géologique, typologies…). Modèle `Inpg` (`apps/geology/`).
- Données : `backend/inpg_data/inpg_inserts.sql`, extrait du « projet socle » (base INPG de l'INPN), sites à `niveau_de_diffusion = 'Public'` seulement. Mise à jour : réexporter la table filtrée, remplacer le fichier, `import_inpg --force`.

### Protocoles standardisés (`ref_campanule`)

- Tables : `protocoles`, `methodes`, `techniques`, `attributs` (vocabulaire : `DOMAINE`, `OBJECTIF`, `TYPE_CIBLE`, `MATERIEL`, `COLLECTE`, `GPE_GRAND_PUBLIC`), `prot_echantillonnage`, `docs_web`, tables N-N `prot_*_rel`, `meth_*_rel`, `tech_*_rel`, `autocomplete_protocole` (protocoles non obsolètes). Modèles `apps/campanule/models.py`.
- Catalogue CAMPanule v1 (septembre 2022) : CSV UTF-8 dans `backend/apps/campanule/data/`. Mise à jour : exporter les tables du `.accdb` publié par l'INPN (Access ou `mdbtools`), convertir en UTF-8 (`iconv -f CP1252 -t UTF-8`), remplacer les CSV, adapter modèles et migration si le schéma change, `import_campanule --force`.
- **MhéO** (`data_mheo.py`, codes à partir de `MHEO_BASE` = 900000) et **RNF** (`data_rnf.py`, à partir de `RNF_BASE`) : définis en Python, chargés dans les mêmes tables. `import_campanule` les ajoute en complément (*top-up*) dès qu'un protocole attendu manque ou que sa fiche a changé (`_mheo_installed()` compare chaque champ). Hors INPN : pas de `url_perm`, références dans `docs_web` / `prot_biblio_rel` (codes > 900000), informations pratiques dans `protocoles.infos_complementaires`.
- À l'écran : « protocole standardisé », jamais « Campanule ».

### Découpage administratif (`ref_geo`)

- Tables (modèles Django ordinaires, `apps/geo/migrations/0001_initial.py`, `db_table` qualifié) : `bib_areas_types` (`AreaType` : `REG`, `DEP`), `l_areas` (`LArea` : `area_code` INSEE, `area_name`, `geom` et `centroid` en 4326, `id_area_parent` = région du département), `cor_site_area` (`CorSiteArea`, avec `source`).
- Écarts avec GeoNature : géométries en 4326 (comme les sites, pas de reprojection), colonne `id_area_parent` et table `cor_site_area` ajoutées, types `REG` / `DEP` seulement, colonnes réduites.
- `import_ref_geo` : lit `apps/geo/data/departements.geojson` (source et procédure de mise à jour : `apps/geo/data/README.md`, versionné pour les serveurs sans accès sortant), crée les départements, fabrique les régions par `ST_Union`, puis rattache les sites (`--no-link` pour s'en dispenser).
- Rattachement (`apps/geo/services.py`, déclenché par `apps/geo/signals.py` à la création et au changement de géométrie) : départements touchés par le contour (à défaut le point) et leurs régions → `intersect` ; sinon le plus proche à moins de `NEAREST_MAX_DEGREES` (≈ 110 km) → `nearest` ; un lien `manual` n'est jamais écrasé. Un échec n'empêche pas d'enregistrer le site (`refresh_site_areas --missing`).
- Filtre de l'exploration : `queryset.filter(sites__site__areas__id_area__in=zones)` (`apps/search/filters.py`) ; options du filtre : `GET /api/geo/zones/`. Vers le hub, les zones partent en codes (`DEP:38`, `REG:84`), `id_area` étant local.
- Réutiliser `apps.geo` ailleurs : remplacer `users.Site` (dans `CorSiteArea` et `signals.py`), ajouter `ref_geo` au `search_path`. Sur une base qui a déjà le `ref_geo` de GeoNature, la migration ne convient pas : modèles `managed = False` sans `id_area_parent`, et `ST_Transform` de la géométrie du site vers la projection locale.

### Recherche dans les listes

TaxRef, HabRef, INPG et protocoles : au moins 2 caractères (paramètre `search`), trigrammes (`pg_trgm`) + `unaccent()`, tri par `similarity()`, `limit` par défaut 20 (max 100). TaxRef, HabRef et INPG ont un `validate-bulk` (codes ou noms mélangés, suggestions pour les entrées non trouvées), utilisé par l'import Excel. Référence de l'API : page d'aide [API › Référentiels](../../documentation/docs/api/referentiels.md).

## Où dans le code

| Sujet | Fichier |
|-------|---------|
| Types d'action | `apps/plans/referentiel_actions.py`, `models_referentiel.py`, `views_referentiel.py` |
| Autres référentiels | `apps/plans/referentiels/` |
| Catégorie réserve | `apps/plans/categories_reserve.py` |
| Groupes du sélecteur | `apps/core/action_type_groups.py` (`get_action_group`) |
| Imports | `apps/core/management/commands/import_nomenclatures.py`, `apps/taxonomy/…/import_taxref.py`, `refresh_taxref_views.py`, `apps/habitats/…/import_habref.py`, `apps/geology/…/import_inpg.py`, `apps/campanule/…/import_campanule.py`, `apps/geo/…/import_ref_geo.py`, `refresh_site_areas.py` |
| Écrans | page `/actions-a-actualiser`, `ActualiserTypeDialogComponent`, `ChoisirCodeDialogComponent`, `AdminReferentielsComponent`, `ReferentielsDonneesComponent` |

## Tests

`tests/integration/test_referentiel_types_action.py`, `test_gestref_v1.py`, `test_referentiels_generiques.py`, `test_referentiels_admin.py`, `test_referentiels_donnees.py` ; `tests/apps/search/test_equivalences_referentiel.py`, `hub/tests/test_referentiels.py`.

## Page d'aide liée

Exploitation : [administration › Référentiels](../../documentation/docs/administration/referentiels.md). Référent : notice, [§ 4.8.3 Les types d'action à actualiser](../../documentation/docs/referent/actions.md#483-les-types-daction-à-actualiser).

---

← [Exports et imports d'un plan](19-exports-imports.md) | [Index](../FONCTIONNALITES.md) | [Exploration fédérée et hub](21-federation.md) →
