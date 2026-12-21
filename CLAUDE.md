# CLAUDE.md

Consignes pour les agents qui travaillent sur ce dépôt. Ce fichier ne garde que les **règles à appliquer en codant** et les pièges ; le fonctionnement détaillé est dans la documentation, à lire avant de toucher un domaine.

## Projet et documentation

**CICADA** : application web de saisie, de suivi et de partage des plans de gestion des aires protégées (RNF, FCEN). Dépôt : https://github.com/RNF-SI/Cicada.

| Pour… | Lire |
|---|---|
| où placer une règle, la carte du code et de la base | [docs/architecture/](docs/architecture/backend.md) (backend, frontend, base de données) |
| le fonctionnement d'un domaine (règles, modèles, fichiers) | [docs/FONCTIONNALITES.md](docs/FONCTIONNALITES.md), une fiche par domaine |
| les règles de contribution, la documentation à mettre à jour | [CONTRIBUTING.md](CONTRIBUTING.md) |
| commandes du quotidien, dépannage | [docs/GUIDE_DEVELOPPEUR.md](docs/GUIDE_DEVELOPPEUR.md) |
| les tests | [docs/guides/TESTING.md](docs/guides/TESTING.md) |
| l'interface | [docs/guides/DESIGN_SYSTEM.md](docs/guides/DESIGN_SYSTEM.md) |
| ce que voit l'utilisateur, l'exploitant, l'intégrateur | le site d'aide `documentation/docs/` (servi sous `/aide/` par chaque instance, jamais publié ailleurs) |

**Une information n'est écrite qu'à un endroit.** Quand une fonctionnalité change, mettez à jour sa fiche ou sa page d'aide (tableau de [CONTRIBUTING.md § 5](CONTRIBUTING.md#5-quelle-documentation-mettre-à-jour)), pas ce fichier — sauf si une règle de code nouvelle doit être connue de tous les agents. N'écrivez aucun nombre qui périme (tests, endpoints, lignes).

## Stack

- **Backend** : Django 5.2, Django REST Framework 3.18, Python 3.11+, PostgreSQL 17 / PostGIS 3.5, Celery + Redis.
- **Frontend** : Angular 22, TypeScript 6, Node 22, Angular Material, Leaflet, composants standalone, services-stores à signaux (pas de NgRx).
- **Livraison** : images Docker (GHCR), paquet Debian (`packaging/`), mise à jour par bouton.

## ⚠️ RÈGLE OBLIGATOIRE : Design System

**Avant tout code frontend (Angular / SCSS), lire [docs/guides/DESIGN_SYSTEM.md](docs/guides/DESIGN_SYSTEM.md).** Il fait foi pour les couleurs, la typographie (Nunito, jetons de `_variables.scss`), les boutons, les formulaires, les tags et l'accessibilité WCAG AA. Maquettes : `KitUI/` et Figma (`FIGMA_LINKS.md`, non versionné).

**Combinaisons texte / fond autorisées (WCAG AA) :**

| Fond | Texte |
|------|-------|
| Primary `#025359`, Terra cotta `#B74D5D`, Succès `#04854B`, Erreur `#E12329` | blanc |
| Jaune `#FEC180`, Saumon `#F5B399`, Vert pâle `#C0E3CF` | noir `#343433` ou primary |
| Scores (`#FF7579` `#FA9965` `#F7D35C` `#82DB8A` `#81C9D8`), tags pastel (`$tag-*`) | noir `#343433` |
| Blanc | primary, noir `#343433`, gris foncé `#746F6E` |

**Interdits :**
- une couleur en hex dans un SCSS de composant : `@import 'variables';` et les variables (`$primary-color`, `$black`…) ;
- `mat.$blue-palette` (le thème de `styles.scss` est en `mat.$cyan-palette`), le bleu Material, le noir `#000000` ;
- texte blanc sur fond clair (jaune, saumon, vert pâle, scores, tags) ; texte couleur de score sur fond blanc ;
- `!important` pour recolorer Material dans un composant : passer par ses jetons CSS (`--mat-…: #{$primary-color}`).

**Règles qu'on oublie :**
- **Détection de changements** : sans `changeDetection`, un composant Angular 22 est en `OnPush`. Un nouveau composant qui modifie des champs ordinaires (pas des signaux) pose `ChangeDetectionStrategy.Eager`, sinon l'affichage ne suit pas.
- **Booléens en template** : `[required]="true"` sur `app-form-field` (et tout input booléen déclaré sans `booleanAttribute`). L'attribut nu vaut `""` et casse le build de production (AOT strict), sans que Jest ni `tsc` le voient.
- **Tags** : `<app-tag>` (statut de plan : `<app-status-chip>`), plus de `mat-chip` + `.status-*`. Variante et icône de chaque statut viennent de `shared/utils/tag-icons.ts` (`PLAN_STATUS_TAG`, `getPlanStatusTag()`…) : ne jamais redéfinir ce mapping. Icône seulement sur un statut principal, sinon `neutral` sans icône. Jamais de `$success-color` / `$error-color` comme fond de tag.
- **Pas de tag** pour le type d'aire protégée (RNN, RNR, PNR, ENS…) ni pour la référence d'un site ou d'un organisme (code INPN) : texte simple.
- **Icônes** : Uicons Rounded Regular **2.6.0** (`fi-rr-*`, chargé par `index.html`). Vérifier que le glyphe existe dans cette version : un nom de maquette n'en est pas toujours un (`fi-rr-file-check` → `fi-rr-memo-circle-check`).
- **Modales** : `width: '1300px', maxWidth: '95vw', maxHeight: '90vh'` (pas `600px`).
- **Boutons** : primaire `mat-flat-button color="primary"`, secondaire `mat-stroked-button`, tertiaire `mat-button` ; tailles `.btn-sm` / `.btn-lg`.
- **Mention UE** (`app-eu-funding-notice`) : texte (`euFunding.disclaimer`) et bloc marque UE + LIFE BIODIV'FRANCE contractuels. Ne pas les modifier ni recomposer les logos sans validation de la coordination communication du LIFE BIODIV'FRANCE.
- **Graphiques** : composants de `shared/components/charts` uniquement ; toute couleur vient du tableau « Graphiques » de DESIGN_SYSTEM.md.
- Préférer un composant partagé (`frontend/src/app/shared/components/`) à un équivalent Material ou à un nouveau composant.

**Catalogue des composants** (rôle, sélecteur, inputs, exemple) : [docs/guides/DESIGN_SYSTEM.md § Catalogue des composants](docs/guides/DESIGN_SYSTEM.md#catalogue-des-composants). Classes SCSS globales : § Classes globales.

## Commandes

```bash
docker compose up -d                                         # tout le stack de dev (code monté, rechargement à chaud)
docker compose exec web python manage.py makemigrations
docker compose exec web python manage.py migrate
docker compose exec web python manage.py shell
docker compose exec web python manage.py seed_testdata [--reset] [--only=users,plans]
docker compose exec web python manage.py import_nomenclatures [--force [--prune]]
docker compose exec web python manage.py import_taxref [--lite]   # aussi import_habref, refresh_taxref_views
docker compose logs -f web | grep -E "(Request|AUDIT|ERROR)"
cd frontend && npm test && npx tsc --noEmit && npm run build:prod
scripts/export-openapi.sh                                    # après tout changement d'endpoint
black backend/ && isort backend/ && flake8 backend/          # pas de linter frontend configuré
```

- `TAXREF_IMPORT_OPTS=--lite` dans `.env` accélère le premier démarrage. Port déjà pris : `FRONTEND_PORT`, `DJANGO_PORT`, `POSTGRES_EXTERNAL_PORT`, `REDIS_EXTERNAL_PORT` dans `.env` (port hôte seulement).
- **Fédération en local** : `scripts/federation.sh`, jamais `docker compose` à la main (voir plus bas).
- **Nouveau composant chargé à la demande** : `TS2307` dans `ng serve` → `docker compose restart frontend`.
- Avant un tag : rejouer `npm run build:prod` (budgets), `npx tsc --noEmit` (specs E2E comprises), `makemigrations --check --dry-run`, `packaging/check-installer.sh` — un commit poussé sur `develop` ne voit aucune CI.

## Journaux

- Variables : `LOG_LEVEL`, `LOG_DIR`, `LOG_SQL`. Fichiers de production `django.log`, `error.log`, `audit.log` ; chaque requête porte un `X-Correlation-ID`.
- Plusieurs processus écrivent les mêmes fichiers : handlers `WatchedFileHandler`, rotation par l'hôte (`/etc/logrotate.d/cicada`, `copytruncate`) — jamais de `RotatingFileHandler` (#846).
- Les erreurs (`apps`, `django.request`, `celery`) vont aussi en base (`ErrorLog`, handler `db_errors`) : `production.py` doit **ajouter** ses handlers aux listes, pas les remplacer (#848).
- Limites des compose livrés (journaux Docker, `CELERY_CONCURRENCY`, `stop_grace_period`, `healthcheck`) : vérifiées par `packaging/tests/test_compose_paquet.py`.

## Jeu d'essai et tests

```bash
docker compose exec web python manage.py seed_testdata [--reset | --dry-run | --only=users,plans]
docker compose exec web pytest tests/ [-k motif] [-m unit|integration]
cd frontend && npm test                  # Jest
cd frontend && npm run e2e               # Playwright (stack Docker lancé)
scripts/federation.sh test               # hub + fédération
packaging/check-installer.sh             # paquet Debian (VM : packaging/TESTING.md)
```

**Comptes de test** (mot de passe `Test123!`) :

| Email | Rôle |
|---|---|
| `admin@test.fr` | Super admin (RNF) |
| `admin.rnf@test.fr` / `admin.cen@test.fr` | Admin organisme RNF / CEN AURA |
| `referent.camargue@test.fr` | Référent du site Camargue |
| `user.rnf@test.fr` / `user.cen@test.fr` | Membre de sites, lecture seule |
| `redacteur.principal@test.fr` | Rédacteur principal |
| `redacteur.externe@test.fr` | Rédacteur externe (bureau d'études) |
| `test@example.com` | Tests e-mail ; seul compte sans CGU acceptées |

**Règles à respecter :**

- **Seeders** : idempotents (`update_or_create`), années ancrées sur l'année courante. Comptes et organismes sont désignés par leur index : en ajouter **en fin de liste**. Un nouveau seeder rejoint `SEEDER_CLASSES` après ses dépendances, et son cas de recette va dans `13-seeders.md`.
- **Seeder qui crée des actions** → il doit passer `tests/apps/core/test_seed_coherence_ventilation.py` (règles communes : `seeders/_coherence.py`). Les plans « Ventilation — … » ont des totaux identiques (139 800 €) : un écart entre eux est un bug de la vue.
- `seed_testdata` **refuse les réglages de production** (`--instance-de-production` pour une instance de démonstration).
- **Filet `backend/tests/integrite/`**, à compléter quand on ajoute :
  - un modèle de données saisies → `construire_plan_complet()` (`socle.py`) ;
  - une migration `RunPython` qui touche au suivi ou aux montants → un test dans son état historique (`historique.py`, voir TESTING.md) ;
  - une ressource modifiable → `RESSOURCES` de `test_aller_retour.py` ;
  - une clé sensible → `CLES_SENSIBLES` (sinon le canari la voit sortir vers l'exploration ou le hub) ;
  - une suppression en cascade → la relire, l'ajouter à `cascades_relues.txt` ; une migration sans retour → `migrations_irreversibles.txt`.
- **Serializers d'écriture** : `@transaction.atomic` ; un `PUT` qui omet une liste imbriquée ne la vide pas (`SansValeurParDefautEnMiseAJourMixin`).
- **Base de test privée** pour une session pytest en parallèle d'une autre : `docker compose exec -e TOX_PARALLEL_ENV=<suffixe> web pytest …`.
- **E2E** : prérequis `docker compose up -d`. La suite relance elle-même `seed_testdata --reset` puis le seed (`E2E_SEED_DATA=false` pour l'éviter). Sessions par profil : `e2e/fixtures/auth.fixture.ts` (`superAdminPage`, `referentPage`…). Fédération : `E2E_FEDERATION=1`, banc lancé. `npx tsc --noEmit` contrôle aussi les specs E2E. Donnée absente du jeu d'essai → `jeuDEssai()` (échec), jamais `test.skip` ; pas de `waitForTimeout` dans les objets de page (règles : TESTING.md § 4).

Détails : [docs/fonctionnalites/13-seeders.md](docs/fonctionnalites/13-seeders.md) (comptes, cas de recette, architecture des seeders) et [docs/guides/TESTING.md](docs/guides/TESTING.md) (suites, filets, CI, hors CI).

## Site d'aide (`documentation/`)

MkDocs Material, trois onglets : **Guide utilisateur** (quatre notices), **Administration technique** (exploitant, source unique depuis #743), **API** (pages + OpenAPI). Servi par chaque instance sous `/aide/`.

- **Ton à garder** : vouvoiement et impératif ; libellés exacts de `fr.json` entre « » et en gras ; sections numérotées et renvois « § x.y » cliquables ; figures `<figure markdown="span">` + `<figcaption>Figure NN : …</figcaption>` ; encadrés `!!! tip "Question d'utilisateur ?"` ; une règle courte puis sa conséquence. Vérifiez chaque libellé dans `fr.json` avant de l'écrire.
- **Ajouter une page** : fichier dans le dossier de la notice + entrée `nav:` de `mkdocs.yml`. Le build CI est `mkdocs build --strict` (lien ou ancre cassés = échec) ; `docker compose up docs` pour relire (http://localhost:8001).
- ⚠ Le contexte de build de l'image frontend est **la racine du dépôt** (`context: .`, `file: frontend/Dockerfile`) ; ses exclusions sont dans `frontend/Dockerfile.dockerignore`, pas dans `.dockerignore`.
- `/aide/` est exclu du routage Angular (`httpd.conf` + `.htaccess`) et seul à recevoir `X-Frame-Options: SAMEORIGIN` (Swagger en iframe, #744 ; `DENY` ailleurs, vérifié par `scripts/check-doc-frame-headers.sh`).
- **OpenAPI** : schéma committé dans `documentation/docs/api/openapi.json` et découpé par domaine (`documentation/tools/split_openapi.py`). Toute vue DRF est décrite par un serializer ou un `@extend_schema` (sinon elle disparaît du schéma) ; après un changement d'endpoint, `scripts/export-openapi.sh` et committer les JSON. `/api/schema/` et `/api/docs/` sont ouverts sans connexion (#750), les appels restent protégés.

## Base de données

Schémas compatibles GeoNature / ODASE, préfixe `ccd_` pour ceux propres à CICADA : carte complète dans [docs/architecture/base-de-donnees.md](docs/architecture/base-de-donnees.md). Règles :
- le `search_path` est fixé dans `config/settings/base.py` : un nouveau schéma doit y être ajouté ;
- un `db_table` se qualifie (`'"general"."t_plan_gestion"'`) ;
- géométries en EPSG:4326, jamais reprojetées par le backend (`verifier_wgs84()`) ;
- un identifiant qui sort de l'instance (API publique, hub, documents) est un UUID (`uuid_plan`, `uuid_public`), jamais une séquence locale.

## Internationalisation

- **Erreurs HTTP à l'écran** : toute écriture traite son erreur, message par `messageErreur(err, repli)` (jamais `error.message` brut), `catchError` à l'intérieur d'un `switchMap` de recherche — garde `ecritures-sans-erreur.spec.ts`, détail dans [frontend § 6](docs/architecture/frontend.md#6-appels-à-lapi).
- **Tout texte visible** passe par `frontend/src/assets/i18n/fr.json` (ngx-translate, `| translate` ou `translate.instant()`), clés descriptives groupées par module (`admin.users.messages.deleteSuccess`). Ajoutez la clé avant de l'utiliser et importez `TranslateModule` dans le composant standalone.
- Backend : `gettext_lazy as _` pour les libellés de modèles et les messages d'erreur. Français seul aujourd'hui : pas de fichiers `.po` (`backend/locale/` serait à créer pour une autre langue).

## Plateforme : droits, connexion, notifications, administration

Règles à appliquer en codant. Le détail, les raisons et les fichiers sont dans les fiches citées.

### Rôles et droits ([23](docs/fonctionnalites/23-droits.md))

- Rôles : `super_admin` > `redacteur_principal` (RP, « rédacteur général ») > `admin_og` > `utilisateur` ; `redacteur` = rédacteur externe (#700). **Référent** n'est pas un rôle : référent d'un plan (`PlanGestion.referents`) ou d'un site (`CorRoleSite.referent` + `referent_valid`).
- ⚠️ `is_admin_organisme()` est **vrai pour le RP et le super admin**. Dans un `get_queryset()`, tester `is_super_admin()` / `is_redacteur_principal()` **avant**, sinon le RP est borné à son organisme. Front : jamais `!isSuperAdmin() && isAdminOrganisme()` → `!hasGlobalAccess() && isAdminOrganisme()`.
- **Écrire dans un plan = droit sur CE plan** : `user_can_write_plan()` (`apps/plans/access.py`), jamais `Role.is_referent()`. Vérifié pour l'objet **et** pour le plan de chaque clé reçue (`apps/plans/ecriture.py`), plus le verrou brouillon. Lecture : passer par `scope_by_plan()` / `plan_scope_q()`, ne pas réécrire un filtrage.
- Toute route d'écriture a une garde reconnue (`IsReferentOrReadOnly`, `PeutEcrireLePlan`…) ; sinon elle est relue et inscrite dans `tests/integrite/routes_ecriture_relues.txt`. Vues protégées par défaut (`IsAuthenticated`), une vue ouverte le déclare.
- **Administrer un compte** = `peut_administrer_compte(cible)` (rang strictement supérieur, même organisme hors super admin). Le rôle ne change jamais par la fiche du compte : gestes dédiés ou demande de validation.
- **Référent du plan = deux écritures synchronisées par signaux** (`PlanGestion.referents` ↔ `CorRolePlan(referent=True)`, #789) : écrire l'une suffit. Après `referents.add`, `get_or_create` / `update_or_create`, jamais `objects.create` (contrainte d'unicité).
- **Rédacteur externe : jamais les suivis** (`suivi_scope_q()` vide) ni aucun plan par défaut. Un export qui contient du suivi appelle `assert_suivi_access()` en plus du droit d'export.
- Suppressions physiques (plans, sites, organismes) : garder les garde-fous existants (409) ; un compte se désactive ou s'anonymise, il ne se supprime pas.

### Connexion et sessions ([24](docs/fonctionnalites/24-connexion.md))

- Réglages de connexion : **toujours `apps/authentication/reglages.py`** (`actuels()`). Ne jamais lire `settings.AUTH_PROVIDER`, `settings.USERSHUB_DB_*`, `settings.GEONATURE_AUTH_*`. Le mode enregistré à l'écran, s'il est posé, prime sur `AUTH_PROVIDER` (que l'installeur écrit selon le choix fait au formulaire) ; un champ renseigné dans le `.env` est verrouillé (409 `valeur_environnement`).
- Secrets (UsersHub, clients OIDC) chiffrés en base (Fernet / `SECRET_KEY`), **jamais renvoyés** ni journalisés.
- **Tout émetteur de jetons passe par `reponse_connexion()` ou `sessions.ouvrir()`** : sans les claims `session_debut` / `session_fin`, le jeton ne se rafraîchit pas.
- Désactiver un compte = `Role.active = False` (lu par `regles.compte_autorise()`, refus dès la requête suivante).
- OIDC : jamais de JWT dans une adresse (ticket à usage unique) ; le fournisseur ne modifie jamais les droits CICADA. Deux exceptions seulement, chacune réglée sur le fournisseur et prise **une seule fois** par compte : l'organisme d'un compte **sans organisme** (`providers/oidc_organismes.py`) — jamais sur un compte qui en a un — et le rattachement aux sites qu'il transmet (`providers/oidc_sites.py`) — en ajout seulement, jamais de retrait ni de rétrogradation. La session est revérifiée chez lui à chaque rafraîchissement (`oidc.reverifier()`, jeton de rafraîchissement du fournisseur chiffré dans `SessionFournisseur`, jamais côté navigateur).
- Front : ne clore la session que sur `sessionRefusee()` (refus du rafraîchissement) ; une coupure réseau ou un 5xx ne déconnecte jamais.
- Impersonation : lecture seule **côté serveur** (`activite.py`), une heure au plus ; pas de « dernière activité » notée.
- **CGU** : `CguGateComponent` monté dans `app.component.html`, **pas une MatDialog** (`AppComponent` ferme les modales à chaque navigation). Rendu Markdown par `renderMarkdown()` (échappé).

### Notifications, validations, activité ([02](docs/fonctionnalites/02-notifications.md), [03](docs/fonctionnalites/03-validations.md), [04](docs/fonctionnalites/04-activite.md))

- **E-mails : `mettre_en_file_apres_commit(tache, *args)`** (`apps/notifications/tasks.py`), jamais `.delay()` dans une transaction. Une nouvelle tâche d'envoi prend `OPTIONS_TACHE_EMAIL` et `delai_relance_email()`.
- `NotificationService` envoie l'e-mail si `send_email=True` **ou** priorité `high` / `critical` : `send_email=False` ne suffit pas à le couper.
- Un état persistant (site orphelin, organisme sans admin) se signale au changement d'état et se consulte dans une page ; pas d'audit périodique par e-mail.
- Une demande que le demandeur pourrait accorder lui-même passe par `ValidationService.try_auto_approve()` (reste dans la file en `approved`).
- Journal : signaux de `apps/core/activity_signals.py`, sinon `ActivityService` ; réglage d'instance → `entity_type='instance'`, visibilité `system`.

### Configuration de l'instance ([11](docs/fonctionnalites/11-configuration.md))

- `SiteConfiguration` est un singleton (`get_instance()`) ; un réglage d'instance s'y ajoute, modifiable par le super admin sans redéploiement.
- Taille d'un document : `SiteConfiguration.verifier_taille_document()` côté serveur.
- **Matomo** : traceur **sans cookie**, **jamais `setUserId`** ; événements métier déduits dans `matomoInterceptor` (`matomoTrackingFor()`), pas dans les composants.
- Champs additionnels : toute règle par `apps/core/champs_additionnels.py` ; leurs valeurs ne sortent jamais vers l'exploration ni le hub (`CLES_SENSIBLES`).

### Géométries ([07](docs/fonctionnalites/07-sites.md))

- Stockage EPSG:4326, GeoJSON en sortie. **Le backend ne reprojette jamais** : `verifier_wgs84()` (`apps/users/geo_utils.py`) refuse ce qui sort de ±180 / ±90. La reprojection d'un shapefile se fait côté carte, d'après son `.prj`.

### Mise à jour des instances ([22](docs/fonctionnalites/22-mise-a-jour.md))

- Une instance se met à jour **par le bouton seul** : jamais de SQL ni de `manage.py` à lancer après déploiement. Donnée à reprendre une fois → **migration de données** (réversible ou `noop` au retour) ; contenu livré avec le code → rechargement idempotent au démarrage. Une commande peut simuler, jamais être le seul moyen d'appliquer.
- Toucher au déroulé de mise à jour (`packaging/debian/usr/share/cicada/maintenance/`) : un test par cas d'échec dans `packaging/tests/test_maintenance.py`, et rejouer le banc `packaging/vm-bench/`.

### Pages d'administration ([08](docs/fonctionnalites/08-administration.md))

- Une page réservée au super admin passe par `notAdminOgOnlyGuard` ; le serveur garde ses propres contrôles (le garde ne fait que masquer).

Autres fiches : [05. Impersonnation](docs/fonctionnalites/05-impersonnation.md), [09. RGPD](docs/fonctionnalites/09-rgpd.md) ; exploitation : `documentation/docs/administration/` (connexion-geonature, fournisseurs-identite, installation §§ 6–7, email, mesure-audience, champs-additionnels).

## Plans de gestion

Fiche complète (statuts, versions, validations administratives, verrou, lecture, création) : [docs/fonctionnalites/14-plans.md](docs/fonctionnalites/14-plans.md). Droits : [23-droits.md](docs/fonctionnalites/23-droits.md).

**Statuts** : `draft`, `valide`, `modifie`, `archive`, rien d'autre. Transitions (`change-status`) : `draft → valide` (routé en `modifie` si le parent validé est du même rang, `is_modification()`), `valide/modifie → draft` (feuille de chaîne seulement), `valide/modifie → archive`, `archive → valide`. Pas de validation en cascade. Prolongation (`annees_extension`), révision (`en_revision`), mi-parcours (`is_mi_parcours`, une par chaîne) sont des **attributs** : ils ne changent pas le statut et ne débloquent pas l'édition. Les validations CSRPN ne sont plus des statuts : dates indépendantes (`admin-validation`, #347), réservées aux réserves naturelles (arrêté : RNN seules) ; `csrpn-step` est déprécié.

**Verrou brouillon (#248)**
- Seul `draft` est modifiable. Tout nouveau ViewSet de contenu porte `CanModifyOnlyDraftPlan` (avec `IsReferentOrReadOnly` ou `PeutEcrireLePlan`), et tout nouveau modèle de contenu `get_plan_de_gestion()`. Création : exposer `get_plan_for_payload(data)` ou utiliser `DraftPlanRequiredMixin`.
- Une `@action` qui déclare ses `permission_classes` perd le verrou du ViewSet : le reposer si elle écrit du contenu. Une exemption passe par `CanModifyOnlyDraftPlan.EXEMPT_ACTIONS`, jamais par un contournement dans la vue.
- Hors verrou, parce qu'ils se saisissent sur un plan validé : documents du plan (#713), mesures, réalisations et autres données de suivi.

**Lecture**
- Périmètre par `scope_by_plan()` / `plan_scope_q()` (`apps/plans/access.py`), jamais réécrit dans un `get_queryset()`. Jamais `Q(id_pg__statut='valide')` comme critère de visibilité.
- Lecture d'exploration (#683) : seulement les actions de `actions_exploration`, avec `scope_by_plan(..., exploration=True)`, réponse élaguée de `CLES_SENSIBLES` — jamais pour une écriture ni des données sensibles.
- Suivis : `suivi_scope_q(user, lecture=…)` / `assert_suivi_access()` ; `lecture=True` sur les seuls GET.
- **Parcourir l'arborescence** : un OO tient à son enjeu par ses pressions **ou** directement (`Enjeu.objectifs_operationnels_directs`, FCR sans facteur ni pression, #337) ; suivre les deux chemins, sinon l'OO et ses actions disparaissent (#931). Actions d'un plan : `plan_operation_ids()`. Voir [16-arborescence.md](docs/fonctionnalites/16-arborescence.md).
- **Facteur lié à plusieurs enjeux** : ses pressions peuvent différer d'un enjeu à l'autre (#953) ; il est alors porté par plusieurs lignes `FacteurInfluence` du même `groupe`. Lier, délier, répartir une pression ou supprimer partout passe par `apps/plans/facteur_variantes.py`, jamais par une écriture directe de `CorFacteurEnjeu` ; « les enjeux du facteur » se lit par groupe (`enjeu_ids_du_groupe()`).

**Versions et rangs**
- Rang = autre plan ; version = itération dans un rang. La version repart à 1 à chaque rang : `get_next_version()`, `get_first_version_for_next_rang()`, `renumber_versions_per_rang()` après suppression.
- Un seul brouillon enfant par plan (`has_draft_child()`), et seulement sur un plan déjà validé (`DRAFTABLE_PARENT_STATUSES`).
- Créer une version passe par `PlanDuplicationService` : `creer_version()` (prolongation, rang suivant, mi-parcours) ou `duplicate_plan()`, en **tout ou rien** (#830). `build_version_plan()` recopie toutes les métadonnées sauf statut, `uuid_plan`, géométrie et attributs de cycle de vie. Un nouveau champ de `PlanGestion` propre à un seul document (identifiant externe…) se réinitialise là.
- Mesures et réalisations ne se copient jamais. La copie d'une version pose `origine` sur chaque action, indicateur, métrique et poste ; `_dup()` le remet à `None` (une copie dans le même plan part sans suivi). Un nouveau modèle copié qui porte du suivi doit avoir son `origine`.
- Au même rang, le suivi **se déplace** à la validation (`transferer_suivi()`, `apps/plans/suivi_version.py`, #803). Supprimer un plan appelle `rendre_suivi()` avant `delete()`. Une version marquée `suivi_poursuivi_dans` refuse toute saisie de suivi.
- `plan_parent_id` à la création ou en modification : `_is_valid_rang_parent()` (rang inférieur, un site commun, parent en brouillon admis) + `user_can_write_plan()` sur le parent + `_would_create_cycle()`.

**Suppressions**
- Une version validée ou archivée ne se supprime pas (409 `version_non_brouillon`, sauf super admin) : elle s'archive.
- Supprimer un élément de l'arborescence qui emporterait du suivi réalisé : 409 `porte_du_suivi` par `SuppressionSansPerteDeSuiviMixin` (`apps/plans/suivi_porte.py`, #829), tant que la suppression n'est pas confirmée (`?effacer_suivi=1`, #919 — tracée au journal du plan) ; tout nouveau ViewSet de l'arborescence doit en hériter, et tout `unlink` qui supprime appelle `refuser_si_suivi(…, confirme=confirmation_donnee(request), acteur=request.user)`. Côté écran : `suiviEmporteInterceptor` demande la confirmation et rejoue la requête (annulée, l'appel se termine sans valeur : un `forkJoin` le prévoit par `defaultIfEmpty`) ; `ouvrirSiSuppressionRefusee()` pour un refus qui ne se confirme pas.

**Gérer un plan** (cycle de vie, exports, suppression, documents, surcharges globales du suivi) = `user_can_manage_plan(user, plan)` (`apps/plans/access.py`), même règle que l'écriture : jamais un test sur le seul rôle. **Écran** : `canManageLifecycle()` lit `peut_gerer` du détail du plan, `canEditPlan()` = ce droit **et** `isPlanDraft()` ; lecteur d'exploration (`accesExploration`) = aucun droit.

## Actions, suivi, Bilan, exports, référentiels

Description complète : [17. Actions](docs/fonctionnalites/17-actions.md) · [18. Suivi, Bilan, planification annuelle](docs/fonctionnalites/18-suivi.md) · [19. Exports et imports](docs/fonctionnalites/19-exports-imports.md) · [20. Référentiels versionnés](docs/fonctionnalites/20-referentiels.md).

**Totaux : une seule source par côté.**
- Écran : `shared/utils/operation-budget.ts` (`tempsParPoste`, `rhModeFor`, `salaryOptionAvailable`, `salaryIsComputed`, `yearBudgetPrev/Real`…). Serveur : `apps/plans/services_export_finance.py` (`temps_par_poste`, `regles_salaire_prevu`, `build_action_finance()`). Chaque fonction a son pendant de l'autre côté : corriger une règle des deux côtés.
- Bilan (`/bilan/`, `/bilan-series/`), financeurs (`financeurs.budget_prevu()`) et exports lisent les cellules de `build_action_finance()`. **Jamais de calcul de budget ou de temps dans une vue.** Filtres du Bilan : `apps/plans/bilan_filtres.py` uniquement.
- Exports : colonnes calées sur la ventilation la plus détaillée du plan (`PlanFinance`).

**Programmation.**
- `OperationAnnee.objects` (donc `operation.operation_annees` et ses prefetch) **exclut** la ligne de programmation globale (#735). La lire : `OperationAnnee.tous` ou `operation.annee_globale` ; une copie passe par `tous`.
- La programmation se met à jour **en place** (`OperationCreateSerializer._maj_operation_annees`) : ne jamais supprimer puis recréer les `OperationAnnee`, le suivi part en cascade.
- Sans type de budget (`none`, `by_org`) : aucune distinction fonctionnement / investissement, nulle part. Coût salarial calculé seulement si coûts détaillés **et** temps par poste ; coûts non détaillés = l'enveloppe contient tout, n'y ajouter aucun salaire.
- Réglages du suivi (`*_realise`, #741/#760) : `null` = ceux de la programmation ; côté serveur, lire par `Operation.get_*_realise()`, jamais le champ brut.

**Planification annuelle (#794).** Règles dans `apps/plans/planification_annuelle.py` (`Planification`, `convertir()`, `ecrire()`, `ajustements_par_annee()`, `prevu_de()`) : ne pas les réécrire. Côté écran, `shared/utils/planification-effective.ts` (`operationAjustee()`). Le plan reste la référence ; pas de ligne `AjustementAnnuel` = le plan. Réglages de l'année : `reglages_annee()` / `action_reglee()`. Jamais vers l'exploration ni le hub.

**Exports.**
- Droit : `user_can_export_plan()` (`apps/plans/access.py`), seule règle. Un export qui contient du suivi passe `_get_plan_for_export(suivi=True)` (sinon le rédacteur externe lit le suivi).
- Word = même contenu que la fiche Excel : partir de `actions_a_exporter()` et réutiliser les fonctions de `services_export_fiche_action.py`. Aucun calcul propre dans le module Word.
- Grille d'une métrique : `apps/plans/grille_metrique.py` (`erreurs_grille()`) seule source, pour le serializer et l'import.

**Référentiels versionnés (#751, #779).**
- Les dossiers `nomenclatures_data/referentiels_*` ne sont **jamais lus au démarrage** : seul un passage (`passage_types_action`, `passage_referentiel`, page *Administration › Référentiels*) change les données.
- La **catégorie d'action réserve** (`CATEGORIE_ACTION_RESERVE`, CT88) est hors du référentiel : aucun passage, actualisation ni annulation n'y touche (#788).
- Un même code peut changer de sens d'une version à l'autre : toujours passer par la table (`_correspondance()`), jamais comparer des codes seuls. À l'import, code et libellé en désaccord → suivre le libellé (`ResolveurTypesImport`).
- Toute requête sur les versions de types d'action filtre `referentiel='TYPE_ACTION'`. Nomenclatures d'un passage : à partir de `REFERENTIEL_ID_BASE`.
- Anciens codes désactivés, jamais supprimés. Aucune réparation de données par commande ou SQL manuel : migration de données.
- `equivalences.py` existe en deux exemplaires (CICADA, hub) : les garder alignés.
- **Protocoles CAMPanule** : à l'écran on dit « protocole standardisé », jamais « Campanule ». Les protocoles MhéO et RNF, hors INPN, sont ajoutés dans les mêmes tables (`data_mheo.py`, `data_rnf.py`, codes à partir de `MHEO_BASE` / `RNF_BASE`) ; voir [20-referentiels.md](docs/fonctionnalites/20-referentiels.md).

**Indicateurs : état, pression, réponse.** La sorte d'un indicateur se lit par `sorte_indicateur()` / `libelle_sorte_indicateur()` (`apps/plans/models_indicateurs.py`), jamais par son seul `type_indicateur` (un indicateur créé à l'écran n'en a pas : sa place le qualifie, NE → état, RA → pression) ni par sa seule place (un indicateur de réponse, typé `REPONSE`, est rangé sous le parent de son action). Un affichage qui parcourt l'arborescence par ses indicateurs écarte les indicateurs de réponse (`ids_indicateurs_reponse()`, `apps/plans/access.py`). Voir [16-arborescence.md](docs/fonctionnalites/16-arborescence.md).

**Types d'action (#792).** Le type principal fait le code, le Bilan, les totaux et les exports par catégorie. Un suivi : `Operation.type_de_suivi()` (un seul type CS suffit). Libellé obligatoire dès qu'un type complémentaire est posé.

**Suivi partagé (#715).** La fiche action fait référence pour un `SuiviInventaire`. Renvoyer la liste complète des protocoles, fusionnée par `id_protocole` (`protocolesDepuisAction()`) ; « Suivi existant ? » Oui → Non crée un nouveau suivi, n'écrase jamais.

## Exploration des données et fédération (#636)

Plusieurs instances CICADA déposent leur index sur un **hub** (projet Django distinct, `hub/`, API seule) qui sert la recherche transverse. L'instance va vers le hub, jamais l'inverse ; le navigateur ne parle qu'à son instance, qui relaie.

Documentation : règles et fonctionnement → [docs/fonctionnalites/21-federation.md](docs/fonctionnalites/21-federation.md) · index, filtres, fiche publique, écrans réels (#683) → [docs/guides/RECHERCHE.md](docs/guides/RECHERCHE.md) · API du hub et registre → [hub/README.md](hub/README.md) · banc local et `scripts/federation.sh` → [docs/guides/MULTI_INSTANCE_LOCAL.md](docs/guides/MULTI_INSTANCE_LOCAL.md) · exploiter le hub → [documentation/docs/administration/hub.md](documentation/docs/administration/hub.md) · raccorder une instance → [documentation/docs/administration/rejoindre-exploration-nationale.md](documentation/docs/administration/rejoindre-exploration-nationale.md).

**Invariants à respecter en codant :**

- **Rien n'est identifiant entre instances** (`id_pg`, `id_objet`, `id_site`, `id_organisme`, `id_area`, `slug`, `uuid_organisme`) : `instance_id` entre dans toute clé d'unicité ; un plan se désigne par `instance:slug` (`reference`). Côté front, liens et `track` passent par `referencePlan()` (`exploration.model.ts`), jamais par `id_pg` ni le slug seul. Zones en codes INSEE, sites en codes INPN, organismes par leur nom (colonne de filtrage laissée vide au hub).
- **Identité de l'instance** : toute lecture par `apps/search/identite.py` (`actuelle()`, `instance_id()`, `libelle()`, `url_publique()`), jamais `settings.CICADA_INSTANCE_ID` / `CICADA_INSTANCE_LABEL` / `CICADA_PUBLIC_URL` ; ce qui écrit sous l'identité (index, publication) relit avec `frais=True`. Identité vide interdite.
- **Provenance** : toute réponse de lecture porte `instance_id` + `instance_libelle`, en local (`identite_locale()`) comme au hub ; même forme de réponse des deux côtés (fiche servie à plat). `?instances=` est honoré aussi en local.
- **Pas de repli local** quand le hub ne répond pas : 502 explicite (`relay.py`). En local, une référence d'une autre structure → 404 `autre_structure`, jamais l'homonyme local.
- **Données sensibles** (budget, financement, RH, mesures, réalisations, personnes, champs additionnels) : jamais vers l'exploration d'un autre organisme ni le hub. Toute clé nouvelle de ce type → `CLES_SENSIBLES` (`apps/plans/exploration.py`) ; la fiche publique (`serializers_fiche.py`) est écrite à la main, sans hériter des serializers de `apps.plans`. Garde-fous : `TestFichePubliqueCloisonnement`, `tests/integrite/test_canari.py`, `CLES_DE_GESTION` du hub.
- **Code en deux exemplaires, à garder en parité** : `filters.py`, `equivalences.py`, `surlignage.py` (`backend/apps/search/` ↔ `hub/apps/index/`). Toute modification se reporte des deux côtés ; le banc (`scripts/federation.sh test --bench`) compare local et hub.
- **Consentement** : rien ne sort sans `SiteConfiguration.federation_partage` (faux par défaut : une mise à jour ne décide jamais à la place de la structure). Le retrait passe par `raccordement.retirer_du_hub()` ; `push_federation` refuse un lot vide (retrait voulu ≠ index vide accidentel).
- **Publication** : lot → pages → bascule ; en cas d'échec, abandonner le lot, jamais le basculer. Au hub, l'instance se déduit du jeton, jamais du corps, et la purge reste bornée à l'instance du lot.
- **Réglages de raccordement** (URL, jetons, source, identité) : lus en base à chaque appel, le `.env` prime champ par champ (409 `valeur_environnement`), sauf la source de l'exploration où l'écran prime. Ne pas les lire dans `settings` directement.
- **Relances Celery** : délai plafonné sous la visibilité du broker Redis (`delai_avant_relance()`), avec aléa.
- **Déploiement** : `docker-compose.hub.yml` garde `name: cicada_hub` (sans lui, le `db` du hub détruit la base de l'instance principale) ; `CICADA_INSTANCE_ID` est transmis à `celery-beat`, qui calcule le créneau de nuit (`config/creneau.py`, vérifié par `packaging/tests/test_compose_paquet.py`). Identité changée dans le `.env` → `rebuild_search_index --purge` (la saisie à l'écran ré-estampille seule). Ne pas lancer `docker compose` à la main pour le banc : `scripts/federation.sh`.
- **Après un changement d'index** (extracteur, type de contenu) : incrémenter `INDEX_VERSION` (`apps/search/indexing.py`).
