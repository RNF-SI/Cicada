# Base de données

Chaque instance a sa propre base PostgreSQL 17 / PostGIS 3.5. Les tables sont rangées en **schémas** : ceux hérités de GeoNature et d'ODASE gardent leurs noms et leurs conventions, pour que ces outils puissent lire les mêmes données ; ceux propres à CICADA portent le préfixe `ccd_`. Le hub d'exploration fédérée a sa propre base, décrite dans [hub/README.md](../../hub/README.md).

Pour le code qui lit et écrit ces tables, voir [Architecture du backend](backend.md).

## Les schémas

| Schéma | Origine | Contenu | Application |
|---|---|---|---|
| `utilisateurs` | GeoNature | `t_roles` (`Role`), `bib_organismes` (`BibOrganismes`), `cor_role_ep` (`CorRoleSite` : utilisateur ↔ site) ; et toutes les tables de Django sans schéma propre : `auth_*`, `t_roles_groups`, `t_roles_user_permissions`, `django_migrations`, `django_session`, `django_admin_log`, `django_content_type`, `token_blacklist_*` | `users`, Django |
| `referentiels` | ODASE | `t_espace_protege` (`Site`), `cor_ep_og` (`CorOgSite` : site ↔ organisme gestionnaire), `cor_redacteur_site` | `users` |
| `ref_nomenclatures` | GeoNature | `bib_nomenclatures_types`, `t_nomenclatures` | `core` |
| `ref_geo` | GeoNature, adapté | `bib_areas_types`, `l_areas` (régions et départements), `cor_site_area` (site ↔ zone) | `geo` |
| `general` | ODASE | plans, arborescence, actions, suivi, planification annuelle, référentiels versionnés (détail ci-dessous) | `plans` |
| `fichiers` | ODASE | `t_fichiers` (`CorPgFichier` : documents du plan), `t_enjeu_fichiers` (`CorEnjeuFichier`) | `plans` |
| `ccd_commons` | CICADA | `t_activity_logs`, `t_error_logs`, `t_modules`, `t_site_configuration`, `t_champs_additionnels` (`core`) ; `t_connexion_geonature`, `t_fournisseurs_identite`, `cor_compte_fournisseur`, `t_impersonation_log` (`authentication`) ; `t_bulk_import_jobs` (`users`) | `core`, `authentication`, `users` |
| `ccd_notifications` | CICADA | `t_notifications`, `t_validation_requests`, `t_pending_users` | `notifications` |
| `ccd_search` | CICADA | `t_recherche_contenu` (`ContenuIndexe` : index de l'exploration), `t_raccordement_hub`, `t_publication_hub` | `search` |
| `taxonomie` | GeoNature | `taxref`, `bib_taxref_rangs`, `bib_taxref_habitats`, `bib_taxref_statuts`, `t_meta_taxref`, `vm_taxref_list_forautocomplete` | `taxonomy` |
| `ref_habitats` | GeoNature | `habref`, `typoref`, `habref_corresp_hab`, `habref_corresp_taxon`, `autocomplete_habitat` | `habitats` |
| `ref_inpg` | INPN | `inpg` (sites géologiques) | `geology` |
| `ref_campanule` | INPN | `protocoles`, `methodes`, `techniques`, `attributs`, `prot_echantillonnage`, `docs_web`, tables de liaison `prot_*_rel`, `meth_*_rel`, `tech_*_rel`, `autocomplete_protocole` | `campanule` |
| `public` | PostgreSQL | tables de PostGIS (`spatial_ref_sys`…) et extensions : `postgis`, `pg_trgm`, `unaccent`, `fuzzystrmatch`, `uuid-ossp` | — |

L'image PostGIS de développement crée aussi `tiger` et `topology`, dont CICADA ne se sert pas.

### Le schéma `general`

| Domaine | Tables |
|---|---|
| Plan | `t_plan_gestion`, `t_plan_gestion_referents` (référents), `cor_ep_pg` (plan ↔ site), `cor_role_plan` (membres), `cor_redacteur_plan` (organismes rédacteurs) |
| Arborescence | `t_enjeux`, `t_facteurs_influence`, `t_pressions`, `t_objectifs_long_terme`, `t_niveaux_exigence`, `t_objectifs_operationnels`, `t_resultats_attendus`, `t_indicateurs`, `t_metriques`, `t_metrique_score_blocks`, `t_responsabilites` ; liaisons `cor_facteur_enjeu`, `cor_oo_enjeu`, `cor_oo_pression`, `cor_ra_oo`, `cor_indicateur_ne`, `cor_indicateur_ra`, `cor_indicateur_geologie`, `cor_enjeu_taxon`, `cor_enjeu_habitat`, `cor_enjeu_geologie`, `cor_enjeu_objet_geologique`, `cor_responsabilite_enjeu`, `cor_responsabilite_taxon`, `cor_responsabilite_habitat`, `cor_responsabilite_geologie` |
| Actions et programmation | `t_operations`, `t_operation_annees`, `t_operation_annee_organismes`, `t_operation_annee_rh`, `t_finances_operations`, `t_financeurs`, `t_postes`, `t_fonctions`, `cor_poste_fonction`, `cor_operation_site`, `cor_operation_metrique`, `cor_operation_type_action` |
| Suivi | `t_realisation_operation_annees`, `t_realisation_operation_annee_organismes`, `t_realisation_operation_annee_rh`, `t_realisations_financeurs`, `t_operation_realisation_globale`, `t_mesures`, `t_indicateur_mesures`, `t_indicateur_realisation_globale`, `t_suivi_inventaires`, `t_protocoles`, `cor_suivi_protocole` |
| Planification annuelle | `t_ajustements_annuels`, `t_ajustement_annuel_organismes`, `t_ajustement_annuel_rh`, `t_ajustement_annuel_financeurs` |
| Référentiels versionnés | `t_referentiel_action_versions`, `t_referentiel_action_passages`, `t_referentiel_action_passage_objets` (journal de tous les référentiels, pas seulement des types d'action), `t_appariements_types_action`, `t_referentiel_annonces` (versions livrées déjà annoncées aux super admins, #956) |

Le sens de ces tables est dans les fiches : [plans](../fonctionnalites/14-plans.md), [arborescence](../fonctionnalites/16-arborescence.md), [actions](../fonctionnalites/17-actions.md), [suivi](../fonctionnalites/18-suivi.md), [référentiels](../fonctionnalites/20-referentiels.md).

## Le `search_path`

Il est défini dans `DATABASES['default']['OPTIONS']` de `backend/config/settings/base.py`, dans cet ordre : `utilisateurs`, `referentiels`, `ref_nomenclatures`, `ref_geo`, `general`, `fichiers`, `ccd_commons`, `ccd_notifications`, `ccd_search`, `taxonomie`, `ref_habitats`, `ref_inpg`, `ref_campanule`, `public`.

- **Le premier schéma reçoit les tables sans schéma** : celles de Django et des bibliothèques (`auth_*`, `django_*`, `token_blacklist_*`) sont dans `utilisateurs`. Ne placez jamais un autre schéma en tête : les tables créées ensuite iraient ailleurs que les existantes.
- `public` vient en dernier : il porte PostGIS et les extensions (`similarity()`, `unaccent()`…), que le SQL appelle sans les qualifier.
- Le web peut borner la durée d'une requête (`CICADA_DB_STATEMENT_TIMEOUT_MS`, ajouté aux mêmes options).

**Ajouter un schéma :**
1. le créer dans la première migration de l'application (`CREATE SCHEMA IF NOT EXISTS …`, avec son `reverse_sql`), comme `apps/search/migrations/0001_initial.py` ;
2. l'ajouter au `search_path` de `base.py` ;
3. les schémas historiques sont aussi créés par `docker/postgres/init.sql` (droits par défaut) et listés dans `APP_SCHEMAS` de l'installateur (`packaging/debian/usr/share/cicada/install/install_service.py`, contrôle d'une base existante préparée par `cicada-prepare-db`). Ce n'est pas obligatoire, le rôle de l'application possédant la base : `ccd_search` n'y figure pas. Si vous l'y ajoutez, mettez les deux à jour ;
4. la sauvegarde (`cicada-db`) prend d'elle-même tous les schémas non système.

## Noms des tables

Chaque modèle déclare un `db_table` **qualifié et cité** : `db_table = '"general"."t_enjeux"'`. Sans les guillemets intérieurs, Django créerait une table nommée `general.t_enjeux` dans le premier schéma du `search_path`. Les tables de liaison générées par un `ManyToManyField` héritent du schéma de leur modèle (`"general"."t_plan_gestion_referents"`, `"utilisateurs"."t_roles_groups"`) ; une liaison explicite déclare le sien (`db_table` du champ, comme `cor_suivi_protocole`).

Préfixes, repris de GeoNature : `t_` table principale, `cor_` correspondance, `bib_` liste de référence, `l_` zones (`ref_geo`), `vm_` vue matérialisée.

## Géométries (PostGIS)

- Toutes les géométries sont en **EPSG:4326** (WGS 84), métropole et outre-mer : `Site.geom` et `geom_pt`, `PlanGestion.geometrie`, emprises des actions et du réalisé, `LArea.geom`, `Inpg.geom`. Django crée l'index spatial (GiST) de chaque champ géométrique.
- **Le backend ne reprojette jamais** (#687) : il tient les coordonnées reçues pour du 4326 et refuse tout ce qui sort de ±180 / ±90 (`verifier_wgs84()`, `apps/users/geo_utils.py`), pour la géométrie d'un site (`normalize_to_multipolygon()`), son point de référence et les emprises (`GeoJSONGeometryField`, `apps/plans/serializers_operations.py`). La reprojection d'un fichier importé se fait dans le navigateur. Règles d'import : [07. Sites](../fonctionnalites/07-sites.md).
- L'API échange du GeoJSON.
- Le rattachement d'un site aux régions et départements se calcule par intersection (`apps/geo/services.py`, `compute_areas_for_site()`), rangé dans `cor_site_area` avec sa `source` (`intersect`, `nearest`, `manual`).

## Recherche textuelle

| Table | Nature | Index | Mise à jour |
|---|---|---|---|
| `taxonomie.vm_taxref_list_forautocomplete` | vue matérialisée (modèle `managed = False`) | trigrammes, `unaccent` | `import_taxref`, `refresh_taxref_views` |
| `ref_habitats.autocomplete_habitat` | table dénormalisée | trigrammes, `unaccent` | `import_habref` |
| `ref_campanule.autocomplete_protocole` | table dénormalisée | trigrammes, `unaccent` | `import_campanule` |
| `ccd_search.t_recherche_contenu` | table dénormalisée, colonnes `tsvector` générées (`search_titre`, `search_full`…) | GIN plein texte et trigrammes | signaux de `apps/search/signals.py`, `rebuild_search_index` |

Les colonnes générées de l'index appellent `to_tsvector('public.french_unaccent', …)` : la migration `apps/search/migrations/0001_initial.py` crée cette configuration et les extensions avant la table. L'index de l'exploration est détaillé dans [RECHERCHE.md](../guides/RECHERCHE.md).

## Référentiels et données métier

- **Référentiels** : nomenclatures, TaxRef, HabRef, INPG, protocoles, `ref_geo`. Ils viennent de fichiers du dépôt ou de l'INPN et sont (re)chargés **au démarrage** par `backend/docker/entrypoint.sh` (`import_nomenclatures`, `import_habref`, `import_taxref`, `import_inpg`, `import_campanule`, `import_ref_geo`), qui ne refont le travail que s'il manque quelque chose. On peut les reconstruire ; on ne les modifie pas à la main. Les nomenclatures créées par un passage de référentiel partent de l'identifiant 500 000 (`REFERENTIEL_ID_BASE`) et échappent à `import_nomenclatures --prune`. Détail : [20. Référentiels](../fonctionnalites/20-referentiels.md) ; côté exploitant : [Référentiels](../../documentation/docs/administration/referentiels.md) ; valeurs : [NOMENCLATURES_REFERENCE.md](../reference/NOMENCLATURES_REFERENCE.md).
- **Données métier** : tout le reste (comptes, sites, plans, suivi, journaux). Elles n'existent que dans cette base : une reprise se fait par une migration de données, jamais par du SQL à la main ([CONTRIBUTING.md § 4](../../CONTRIBUTING.md#4-règles-du-code)).

## Identifiants

Les clés primaires (`id_pg`, `id_site`, `id_organisme`, `id_role`…) sont des **séquences locales** : le plan n° 42 d'une instance n'a rien à voir avec le plan n° 42 d'une autre, et un `slug` suit le nom. Ce qui doit rester stable ou sortir de l'instance a son propre identifiant :

| Identifiant | Où | Usage |
|---|---|---|
| `uuid_plan` | `PlanGestion` | identifiant durable pour les applications tierces ; référence publique `cicada:<instance>:<uuid>` (`PlanGestion.reference`, #645) |
| `uuid_public` | `CorPgFichier`, `CorEnjeuFichier` | adresse publique d'un document (`/api/public/documents/<uuid>/`), tirée au sort pour ne pas se deviner (#747) |
| `uuid_organisme` | `BibOrganismes` | clé visée par les liens vers un organisme (`Role.id_organisme`, `CorOgSite`, `CorRedacteurPlan`), comme dans GeoNature. Tiré localement : il ne rapproche pas deux instances |
| codes nationaux | `Site.id_inpn` (unique, facultatif), `LArea.area_code`, `cd_nom`, `cd_hab`, codes et mnémoniques des nomenclatures | ce qui voyage vers le hub, en codes et non en identifiants ([21. Fédération](../fonctionnalites/21-federation.md)) |

## Suppressions

- **Suppression logique : les comptes seulement.** Un compte se désactive (`Role.active`) ou s'anonymise (`Role.anonymize()`, RGPD — [09](../fonctionnalites/09-rgpd.md)) ; `Role` est en `PROTECT` dans les champs d'auteur, sa suppression physique est donc bloquée dès qu'il a écrit quelque chose.
- **Plans, sites, organismes se suppriment physiquement**, d'où des garde-fous dans les vues (version validée, site lié à un plan validé ou partagé : 409) et en base : `PROTECT` sur les nomenclatures, l'organisme qui porte un budget (`OperationAnneeOrganisme`, `AjustementAnnuelOrganisme`), les versions de référentiel d'un passage ; `RESTRICT` sur la fonction d'un poste (`PosteFonction` : la fonction ne se supprime pas seule, mais part avec son plan, #836). Une contrainte violée que la vue n'a pas prévue répond 409 (`element_utilise`, `conflit_de_donnees`), jamais 500 : `apps/core/exception_handler.py`. Un poste ou un financeur qui porte du suivi est refusé par la vue (409). Le champ `Site.active` est un état du site, pas une suppression.
- **Cascades relues** : chaque `CASCADE` / `SET_NULL` des applications `plans`, `users`, `core` et `notifications` figure dans `backend/tests/integrite/cascades_relues.txt` ; `test_cascades.py` échoue sur un chemin nouveau. La suppression d'un élément de l'arborescence qui emporterait du suivi est refusée en amont (`apps/plans/suivi_porte.py`, [14. Plans](../fonctionnalites/14-plans.md)).
