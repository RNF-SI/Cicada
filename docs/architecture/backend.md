# Architecture du backend

La carte à lire avant de toucher au code Django : quelles applications existent, par où passe une requête, et dans quel fichier vit déjà chaque type de règle. Le détail fonctionnel de chaque domaine est dans les [fiches](../FONCTIONNALITES.md) ; la base de données a sa propre page : [Base de données](base-de-donnees.md).

Le backend est un projet Django 5.2 + Django REST Framework : configuration dans `backend/config/`, applications dans `backend/apps/`. Le hub d'exploration fédérée est un **autre projet Django**, avec sa propre base, dans `hub/` ([hub/README.md](../../hub/README.md)).

## Les applications

| Application | Rôle | Ce qu'elle ne fait pas | Fiches |
|---|---|---|---|
| `core` | Nomenclatures, journal d'activité (`ActivityLog`, `ActivityService`), journal des erreurs (`ErrorLog`, handler `db_errors` de `logging_handlers.py`), modules, réglages de l'instance (`SiteConfiguration`), champs additionnels, texte par défaut des CGU (`cgu.py`), journalisation des requêtes (`middleware/logging.py`), gestionnaire d'exceptions DRF, rapport CSP, en-têtes des documents servis (`documents_http.py`), mixins de serializers | aucune règle propre aux plans | [01](../fonctionnalites/01-logs.md), [04](../fonctionnalites/04-activite.md), [06](../fonctionnalites/06-modules.md), [11](../fonctionnalites/11-configuration.md) |
| `users` | Modèle d'utilisateur `Role` (`AUTH_USER_MODEL`), organismes `BibOrganismes`, sites `Site` et leurs liens (`CorRoleSite`, `CorOgSite`, `CorRedacteurSite`), import en masse de sites, permissions par rôle global, contrôle des géométries (`geo_utils.py`), middleware de sécurité et d'audit | ni la connexion (`authentication`), ni les droits sur un plan (`plans/access.py`) | [07](../fonctionnalites/07-sites.md), [08](../fonctionnalites/08-administration.md), [09](../fonctionnalites/09-rgpd.md), [15](../fonctionnalites/15-import-masse.md), [23](../fonctionnalites/23-droits.md) |
| `authentication` | Connexion et sessions JWT (`sessions.py`, `regles.py`, `echecs.py`, `throttles.py`), fournisseurs d'identité (`providers/` : UsersHub, OpenID Connect), réglages de connexion (`reglages.py`), impersonation, dernière activité (`activite.py`), acceptation des CGU | ni les rôles ni l'appartenance aux organismes (`users`) | [05](../fonctionnalites/05-impersonnation.md), [24](../fonctionnalites/24-connexion.md) |
| `plans` | Le métier : plans et versions, arborescence, actions et programmation, suivi, planification annuelle, exports et imports, référentiels versionnés, lecture d'exploration des écrans réels | l'index de recherche et la fédération (`search`) | [14](../fonctionnalites/14-plans.md) à [20](../fonctionnalites/20-referentiels.md) |
| `notifications` | Notifications in-app (`NotificationService`), demandes de validation (`ValidationRequest`, `ValidationService`), inscriptions en attente (`PendingUser`), envoi des e-mails (tâches Celery) | ne décide pas qui lit ou écrit un plan | [02](../fonctionnalites/02-notifications.md), [03](../fonctionnalites/03-validations.md) |
| `search` | Index de recherche (`ContenuIndexe`, `indexing.py`, signaux), API d'exploration, fiche publique (`serializers_fiche.py`), documents publics (`documents.py`, `DocumentPublicView`), publication vers le hub et relais (`push.py`, `relay.py`, `raccordement.py`), identité de l'instance (`identite.py`), écrans des plans distants (`distant.py`, `ecrans.py`) | les droits des écrans réels d'un plan local (`plans/exploration.py`) | [12](../fonctionnalites/12-exploration.md), [21](../fonctionnalites/21-federation.md) |
| `system` | Page *Mise à jour* (`api_views.py` : version, état des sauvegardes), supervision du worker et de beat (`supervision.py`), API de suivi RNF (`tracking.py`) | la mise à jour elle-même, faite par le paquet (`cicada-update`) | [22](../fonctionnalites/22-mise-a-jour.md) |
| `geo` | Régions et départements (`ref_geo`), rattachement site ↔ zone par intersection (`services.py`, `signals.py`) | — | [07](../fonctionnalites/07-sites.md) |
| `taxonomy`, `habitats`, `geology`, `campanule` | Référentiels importés en lecture seule — TaxRef, HabRef, INPG, protocoles standardisés (CAMPanule, MhéO, RNF) — avec autocomplétion et commande d'import | le passage d'une version à l'autre, qui vit dans `plans/referentiels/` | [20](../fonctionnalites/20-referentiels.md) |

## Le parcours d'une requête

1. **URL** : `config/urls.py` monte les `urls.py` de chaque application (routeurs DRF) sous `/api/…`.
2. **Middleware**, dans l'ordre de `MIDDLEWARE` (`config/settings/base.py`) : ceux de Django, puis `RequestLoggingMiddleware` (identifiant de corrélation), `SecurityHeadersMiddleware` (en-têtes de protection ; CORS laissé à `corsheaders`) et `AuditMiddleware` (`apps/users/middleware.py`). L'ordre compte : la journalisation passe avant les autres pour que tout porte l'identifiant ; l'audit écrit **après** la vue, seul moment où l'utilisateur JWT est connu.
3. **Authentification DRF** : `JWTAuthentificationActivite` (`apps/authentication/activite.py`), classe par défaut. Elle refuse un compte désactivé et toute écriture sous impersonation, note la dernière activité et pose l'utilisateur courant lu par les signaux du journal (`utilisateur_courant()`).
4. **Permissions DRF** : `IsAuthenticated` par défaut, puis les classes de la vue (ci-dessous). Une vue ouverte le déclare elle-même.
5. **`get_queryset()`** : borne la lecture au périmètre de l'utilisateur.
6. **Serializer** : validation, puis écriture dans une transaction.
7. **Services et modules de règles** : calculs, copies, transferts (tableau suivant).
8. **Modèles et signaux** : journal d'activité, index de recherche, synchronisation des référents.
9. **Erreurs** : `apps.core.exception_handler.exception_handler` journalise et ajoute l'identifiant de corrélation à la réponse.

## Où placer une règle

Chaque règle a déjà son fichier. La réécrire dans une vue crée une seconde version qui finit par diverger.

| Règle | Fichier | Points d'entrée |
|---|---|---|
| Lire un plan et son contenu | `apps/plans/access.py` | `scope_by_plan()`, `plan_scope_q()`, `accessible_plan_ids()`, `user_can_access_plan()`, `assert_plan_access()` ; chemins vers le plan `INDICATEUR_TO_PG_PATHS`, `OPERATION_TO_PG_PATHS`, `prefix_paths()` |
| Gérer un plan (cycle de vie, exports, suppression, surcharges globales) | `apps/plans/access.py` | `user_can_manage_plan()`, même règle que l'écriture ; exposée par `peut_gerer` / `peut_exporter` du détail du plan |
| Écrire dans un plan | `apps/plans/access.py`, `permissions.py`, `ecriture.py` | `user_can_write_plan()`, `assert_plan_write()` ; permissions `IsReferentOrReadOnly` et `PeutEcrireLePlan`, qui contrôlent le plan de l'objet **et** celui de chaque clé reçue (`plans_vises()`, `plan_de()`) |
| Lire ou saisir le suivi | `apps/plans/access.py` | `suivi_scope_q()`, `scope_suivi_by_plan()`, `user_can_access_suivi()`, `assert_suivi_access()`, paramètre `lecture=` ; une vue de saisie se marque `ecriture_de_suivi = True` |
| Exporter | `apps/plans/access.py`, `views.py`, `views_operations.py` | `user_can_export_plan()`, `PlanGestionViewSet._get_plan_for_export()`, `OperationViewSet._export_fiche()` |
| Créer un plan | `apps/plans/permissions.py` | `CanCreatePlan` |
| Rôles globaux | `apps/users/permissions.py`, `decorators.py`, `models.py` | `IsSuperAdmin`, `IsAdminOrganisme`, `IsReferent`, `@require_super_admin`, `@require_admin_organisme`, méthodes de `Role` (`is_redacteur_principal()`, `peut_administrer_compte()`…) ; un droit **sur un plan** ne se teste jamais par le rôle seul (`apps/plans/access.py`) |
| Verrou hors brouillon | `apps/plans/permissions.py` | `CanModifyOnlyDraftPlan` (`EDITABLE_STATUSES`, `EXEMPT_ACTIONS`), `get_plan_for_payload()` des ViewSets racines (`views_enjeux.py`, `views_indicateurs.py`, `views_operations.py`, `views_suivis.py`), filet `DraftPlanRequiredMixin` |
| Suppression qui emporterait du suivi | `apps/plans/suivi_porte.py` | `SuppressionSansPerteDeSuiviMixin`, `refuser_si_suivi()`, `suivi_emporte()` (409 `porte_du_suivi`, confirmé par `?effacer_suivi=1`, #919) |
| Budget et temps de travail | `apps/plans/services_export_finance.py` | `build_action_finance()`, `build_plan_finance()`, `temps_par_poste()`, `has_type_budget()`, `regles_salaire_prevu()`, `reglages_annee()` ; temps total unique : `rh_total.py` |
| Financeurs | `apps/plans/financeurs.py` | `bilan_financeurs()`, `budget_prevu()` |
| Filtres et totaux du Bilan | `apps/plans/bilan_filtres.py` | `operations_retenues()`, `budget_rh()`, `rh_par_annee()` |
| Planification annuelle | `apps/plans/planification_annuelle.py` | `Planification`, `ecrire()`, `convertir()`, `ajustements_par_annee()`, `prevu_de()`, `est_planifiee()` |
| Grille de scores d'une métrique | `apps/plans/grille_metrique.py` | `erreurs_grille()` |
| Programmation d'une action | `apps/plans/serializers_operations.py` | `OperationCreateSerializer._maj_operation_annees()` : mise à jour **en place**, jamais supprimer puis recréer (le suivi partirait en cascade) |
| Exports | `apps/plans/services_export_*.py` | `arbo`, `budget_rh`, `fiche_action`, `fiche_action_word`, `fiche_suivi`, `grille`, `planification_annuelle`, `word` (document du plan) ; tous calculent par `services_export_finance.py` |
| Imports | `apps/plans/services_import*.py` | `services_import.py` (arborescence), `services_import_actions.py` et `services_import_actions_fiche.py` (actions) |
| Copie d'un plan, nouvelle version | `apps/plans/services.py` | `PlanDuplicationService` : `creer_version()` (tout ou rien), `duplicate_plan()`, `copy_content()`, `build_version_plan()`, `_dup()` |
| Suivi entre versions du même rang | `apps/plans/suivi_version.py` | `transferer_suivi()`, `rendre_suivi()`, `apparier_versions()` |
| Organismes rédacteurs | `apps/plans/redacteurs.py` | `enregistrer_organismes_redacteurs()`, `rattacher_organisme_redacteur()` |
| Référentiel des types d'action | `apps/plans/referentiel_actions.py` | `charger_version()`, `simuler()`, `appliquer()`, `annuler()`, `version_courante()` ; catégories réservées : `categories_reserve.py` ; référentiel propre d'une structure : `appariements_types_action.py` |
| PressRef, TaxRef, HabRef | `apps/plans/referentiels/` | `moteur.py` (`REFERENTIELS`, `charger()`, `simuler()`), `cibles.py` (objets concernés) |
| Exploration et données sensibles | `apps/plans/exploration.py`, `access.py` | `CLES_SENSIBLES`, `elaguer()`, `LectureExplorationMixin`, `q_exploration()` |
| Index de recherche, fiche publique | `apps/search/` | `indexing.py` (`construire_documents()`), `serializers_fiche.py` (`FichePubliqueSerializer`), `filters.py` (existe aussi dans le hub : à garder en parité) |
| Réglages de connexion | `apps/authentication/reglages.py` | `actuels()` — ne jamais lire `settings.AUTH_PROVIDER`, `USERSHUB_DB_*` ni `GEONATURE_AUTH_*` ailleurs |
| Identité de l'instance | `apps/search/identite.py` | `actuelle()`, `instance_id()`, `libelle()`, `url_publique()` — ne jamais lire `settings.CICADA_INSTANCE_ID`, `CICADA_INSTANCE_LABEL` ni `CICADA_PUBLIC_URL` ailleurs |
| Raccordement au hub | `apps/search/raccordement.py` | configuration effective (environnement, adhésion, saisie) |
| Champs additionnels | `apps/core/champs_additionnels.py` | `valider()`, `presenter()`, `reprendre()`, `publiques()` |
| Notifications et e-mails | `apps/notifications/services.py`, `tasks.py` | `NotificationService`, `mettre_en_file_apres_commit()` |
| Géométries | `apps/users/geo_utils.py`, `apps/plans/serializers_operations.py` | `verifier_wgs84()`, `normalize_to_multipolygon()`, `GeoJSONGeometryField` |

Les règles elles-mêmes, et leurs raisons, sont dans les fiches : droits ([23](../fonctionnalites/23-droits.md)), plans et versions ([14](../fonctionnalites/14-plans.md)), actions ([17](../fonctionnalites/17-actions.md)), suivi et planification ([18](../fonctionnalites/18-suivi.md)), exports ([19](../fonctionnalites/19-exports-imports.md)), référentiels ([20](../fonctionnalites/20-referentiels.md)), exploration ([12](../fonctionnalites/12-exploration.md)), fédération ([21](../fonctionnalites/21-federation.md)).

## Conventions transverses

**Écriture.**
- Les serializers d'écriture portent `@transaction.atomic` sur `create()` / `update()` : une erreur en fin d'enregistrement ne laisse rien à moitié supprimé.
- Un serializer d'écriture avec des listes imbriquées hérite de `SansValeurParDefautEnMiseAJourMixin` (`apps/core/serializer_mixins.py`) : un `PUT` qui omet une liste garde l'existant au lieu de la vider.
- Chaque modèle rattaché à un plan expose `get_plan_de_gestion()`. Le verrou brouillon et le contrôle d'écriture (`plan_de()`) s'en servent : un nouveau modèle de l'arborescence doit l'avoir.

**Entrées.** Un paramètre de requête numérique se lit par `entier_borne(params, nom, defaut, mini, maxi)` (`apps/core/parametres.py`), jamais par `int(request.query_params.get(…))` : une valeur vide, non numérique, négative ou énorme donnait un 500 (#841). Une liste d'identifiants (`?zones=…`) : `entiers()` (`apps/search/filters.py`, idem au hub). Dans un classeur d'import, une cellule `inf`, `NaN` ou `1e999` est invalide, et un montant est borné par sa colonne (`numeric(12,2)`, `numeric(8,2)`) : erreur de ligne, pas d'exception à l'écriture.

**Délais (#851).** Rien ne doit bloquer une requête au-delà de quelques secondes quand une dépendance ne répond plus : base principale `connect_timeout` (5 s, `POSTGRES_CONNECT_TIMEOUT`), base UsersHub `statement_timeout` 5 s + keepalives TCP, Celery `CELERY_BROKER_TRANSPORT_OPTIONS` / `CELERY_TASK_PUBLISH_RETRY_POLICY` (une mise en file échoue en ~2 s, broker injoignable) et résultats non stockés (`CELERY_TASK_IGNORE_RESULT`). L'entrypoint attend Redis 60 s au plus, puis démarre sans lui. Délais en cascade (#849) : proxy du frontend 130 s (`ProxyTimeout`, aussi dans le virtual host de l'hôte) > gunicorn 120 s (3 processus × 4 fils, `gthread`) > requête SQL 90 s — garde `packaging/tests/test_delais_849.py`. Relais vers le hub : (3, 10) s et coupe-circuit de 30 s après un échec (`apps/search/relay.py`). Fond de carte des exports : coupe-circuit après 3 tuiles en échec (#850). Archives de référentiels téléchargées au démarrage : `apps/core/telechargement.py` (délai, nom provisoire, cache illisible retéléchargé, #854). Santé : `/api/health/` (processus, volontairement statique) et `/api/health/ready/` (base + Redis, 503).

**Listes (#840).** Le nombre de requêtes SQL d'une liste ne dépend pas du nombre de lignes : `annotate(Exists/Count)` et `Prefetch(..., to_attr=…)` dans le `get_queryset()` de l'action `list`, lus par le serializer quand ils sont là (repli sur la requête pour le détail), et pas de contour (`defer('geom')`) quand seul le point sert. Garde : `tests/integration/test_listes_requetes_840.py` (plans, sites, utilisateurs).

**Journal d'activité.** Les signaux de `apps/core/activity_signals.py` journalisent créations, modifications et changements de membres. Un geste qu'ils ne voient pas (action d'une vue, réglage) s'écrit par `ActivityService` (`apps/core/services.py`). Détail : [04. Historique d'activité](../fonctionnalites/04-activite.md).

**Celery.**
- Chaque application range ses tâches dans son `tasks.py` ; la planification est `CELERY_BEAT_SCHEDULE` (`base.py`), avec un créneau de nuit propre à l'instance (`config/creneau.py`).
- Une tâche lancée depuis une transaction passe par `mettre_en_file_apres_commit()` (`apps/notifications/tasks.py`) : avant le commit, le worker ne verrait pas encore les lignes.
- Les délais de relance restent sous la visibilité du broker Redis (une heure, valeur par défaut de Kombu, non réglée) : au-delà, la tâche est redistribuée et s'exécute deux fois. Voir `delai_relance_email()` et `delai_avant_relance()` (`apps/search/tasks.py`).
- En développement, `CELERY_TASK_ALWAYS_EAGER` vaut vrai par défaut : la tâche s'exécute dans le processus web, pas dans le worker.

**Réglages de l'instance.** Ils vivent en base, dans des singletons : `SiteConfiguration.get_instance()` (`core`), `ConnexionGeoNature.charger()` (`authentication`), `RaccordementHub.charger()` (`search`). Une valeur renseignée dans le `.env` l'emporte et verrouille le champ à l'écran (409 `valeur_environnement`) : voir [Ce qui l'emporte : le fichier ou l'écran](../../documentation/docs/administration/configuration.md#ce-qui-lemporte-le-fichier-ou-lecran).

**Schéma OpenAPI.** Toute vue est décrite par un serializer ou un `@extend_schema` ; après un changement d'endpoint, `scripts/export-openapi.sh` régénère les JSON de `documentation/docs/api/`. Règle complète : [CONTRIBUTING.md § 4](../../CONTRIBUTING.md#4-règles-du-code).

**Migrations.** Réversibles, reprises de données par `RunPython`, cascades et migrations sans retour relues : [CONTRIBUTING.md § 4](../../CONTRIBUTING.md#4-règles-du-code). Les listes relues et les tests qui les gardent : [TESTING.md § 2](../guides/TESTING.md#2-filets-transverses).

**Textes.** Les messages visibles passent par `gettext_lazy` (`from django.utils.translation import gettext_lazy as _`).

## Settings

| Fichier | Rôle |
|---|---|
| `config/settings/base.py` | tout ce qui est commun : applications, middleware, base, DRF, JWT, Celery et sa planification, journaux, réglages lus dans l'environnement |
| `config/settings/development.py` | `DEBUG`, CORS ouvert, e-mails vers la console ou Mailpit, jetons JWT longs, limites de débit coupées, Celery synchrone, impersonation autorisée en écriture |
| `config/settings/production.py` | refuse la `SECRET_KEY` par défaut, HTTPS selon `ENABLE_SSL`, journaux JSON et fichiers, cache Redis, SMTP |

`DJANGO_SETTINGS_MODULE` vaut `config.settings.development` par défaut (`manage.py`, `config/wsgi.py`, `config/celery.py`, `pytest.ini`) ; les compose de production et `backend/Dockerfile.prod` posent `config.settings.production`. Tout ce qui se règle par l'environnement est listé dans la [référence de la configuration](../../documentation/docs/administration/configuration.md) ; ne le recopiez pas ici.
