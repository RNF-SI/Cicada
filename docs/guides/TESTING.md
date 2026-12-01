# Tests

Comment les tests de CICADA sont organisés, comment les lancer, et ce que chaque filet protège. Les conventions de contribution (quand écrire un test) sont dans [CONTRIBUTING.md](../../CONTRIBUTING.md).

| Suite | Outil | Où | Lancer |
|---|---|---|---|
| Backend | pytest, pytest-django, Factory Boy | `backend/tests/` | `docker compose exec web pytest tests/` |
| Frontend | Jest, jest-preset-angular | `frontend/src/**/*.spec.ts` | `cd frontend && npm test` |
| E2E | Playwright | `frontend/e2e/` | `cd frontend && npm run e2e` |
| Hub | pytest | `hub/tests/` | `scripts/federation.sh test` |
| Paquet Debian | pytest | `packaging/tests/` | `packaging/check-installer.sh` |
| Banc fédération | script | `tests/federation/bench.py` | `scripts/federation.sh test --bench` (hors CI) |
| Banc VM | Multipass | `packaging/vm-bench/` | voir son [README](../../packaging/vm-bench/README.md) (hors CI) |

Aucun nombre de tests n'est écrit ici : il périme à chaque lot.

## 1. Backend

```bash
docker compose exec web pytest tests/                                   # tout
docker compose exec web pytest tests/integration/test_api_users.py -v   # un fichier
docker compose exec web pytest tests/ -k "bilan and not lent"           # par nom
docker compose exec web pytest tests/ --cov=apps --cov-report=html      # couverture
```

- **Dossiers** : `tests/apps/<app>/` (unitaires, par application), `tests/integration/` (API de bout en bout, vraie base), `tests/integrite/` (filets transverses, § 2), `tests/factories/` ;
- **Marqueurs** (`pytest.ini`, `--strict-markers`) : `unit`, `integration`, `slow`, `email_integration` (envoi réel, voir [Envoi des emails](../../documentation/docs/administration/email.md), § 5) ;
- **Fixtures** (`backend/conftest.py`) : `api_client`, `authenticated_client`, `super_admin_client`, `admin_og_client`, `referent_client`, et une fabrique par modèle courant (`user_factory`, `site_factory`, `plan_factory`…). Celery tourne en mode synchrone pendant les tests ;
- **Base privée** : deux sessions en parallèle partagent sinon la même base de test. Préfixer par `TOX_PARALLEL_ENV=<suffixe>` (pytest-django suffixe alors le nom de la base) ; dans Docker : `docker compose exec -e TOX_PARALLEL_ENV=<suffixe> web pytest …`.

## 2. Filets transverses

Ces tests repèrent une régression **sans connaître le bug d'avance**. Un nouveau développement qui les fait échouer a presque toujours un vrai défaut.

| Fichier | Ce qu'il vérifie |
|---|---|
| `integrite/socle.py` | `construire_plan_complet()` : un plan avec un exemplaire de chaque donnée saisie (arborescence complète, responsabilité du site, poste avec sa fonction…) ; `inventaire()` / `ecarts()` : photographie de toutes les lignes métier. Une géométrie s'y compare à 9 décimales (≈ 0,1 mm) : relue par l'API, une coordonnée calculée en flottants revient arrondie au dernier chiffre, sans rien perdre |
| `integrite/test_aller_retour.py` | `GET` puis `PATCH` / `PUT` du même corps, pour chaque ressource du plan (arborescence, site, saisie du suivi, ajustement annuel compris) : rien ne se perd |
| `integrite/test_aller_retour_ventilations_867.py` | le même aller-retour sur chaque action des plans seedés « Ventilation — … » en brouillon : les six modes de ventilation, coûts détaillés ou non, coût salarial saisi ou calculé, programmation globale |
| `integrite/test_garde_fous.py` | une année ou un organisme qui porte un suivi ne quitte pas la programmation ; pas d'enregistrement à moitié fait ; `seed_testdata` refusé en production |
| `integrite/test_canari.py` | aucune donnée sensible (budget, temps, financeurs, mesures, personnes) ne sort vers l'exploration d'un autre organisme, la fiche publique ni le hub |
| `integrite/test_droits_ecriture.py`, `test_comptes.py` | matrices « qui peut écrire où » et règles des comptes et sessions |
| `integrite/test_suppressions.py`, `test_suppression_suivi.py` | suppressions refusées (409) quand elles emporteraient du suivi ou des données protégées |
| `integrite/test_cascades.py` + `cascades_relues.txt` | toute suppression en cascade a été relue |
| `integrite/test_migrations.py` + `migrations_irreversibles.txt` | toute migration sans retour a été relue |
| `integrite/test_migration_0153_historique_867.py`, `test_migrations_montants_867.py` | les migrations de données qui ont déplacé du suivi ou réécrit des montants (0134, 0137, 0140, 0145, 0153) exécutées **dans leur état historique** : base ramenée juste avant, données créées par les modèles de cet état, migration appliquée, résultat relu (outils : `integrite/historique.py`) |
| `integrite/test_structure.py` | aucun modèle sans sa migration (`makemigrations --check`) ; le schéma OpenAPI committé est celui du code (sinon : `scripts/export-openapi.sh`). Ce second contrôle a besoin du dossier `documentation/` : il tourne en CI et se saute dans le conteneur de développement, où seul `backend/` est monté |
| `apps/core/test_seed_coherence_ventilation.py` | le jeu d'essai respecte les règles actuelles de programmation |

**À faire quand on ajoute** :
- un modèle de données saisies → l'ajouter à `construire_plan_complet()` ;
- une ressource modifiable → l'ajouter à `RESSOURCES` de `test_aller_retour.py` ;
- une clé sensible → l'ajouter à `CLES_SENSIBLES` (le canari la voit sinon sortir) ;
- une cascade ou une migration irréversible → la relire et l'ajouter à sa liste ;
- une migration `RunPython` qui touche au suivi ou aux montants → un test dans son état historique, avec `integrite/historique.py` (`migrer()`, `revenir_au_dernier_etat()`), marqué `django_db(transaction=True, serialized_rollback=True)`. En rollback sérialisé, le `flush` des tests (`backend/conftest.py`) vide aussi les tables qualifiées par leur schéma, puis recharge les données des migrations : un test transactionnel ordinaire, lui, laisse ses lignes dans ces tables ;
- une liste imbriquée dans un serializer d'écriture → un `PUT` qui l'omet ne doit pas la vider (`SansValeurParDefautEnMiseAJourMixin`, `apps/core/serializer_mixins.py`), et l'écriture reste en `@transaction.atomic`.

La programmation d'une action se met à jour **en place** (`OperationCreateSerializer._maj_operation_annees`) : ne jamais « supprimer puis recréer » les `OperationAnnee`, le suivi partirait en cascade.

Le jeu d'essai a ses propres tests (`tests/apps/core/test_seed_*.py`) : voir [Jeu d'essai](../fonctionnalites/13-seeders.md#garde-fous).

## 3. Frontend (Jest)

```bash
cd frontend
npm test                   # tout
npm run test:watch         # en continu
npx jest src/app/core/services/auth.service.spec.ts
```

Les dépendances d'un composant ou d'un service sont remplacées par des doublures dans `TestBed`. Un composant qui modifie des champs ordinaires (pas des signaux) doit déclarer `ChangeDetectionStrategy.Eager`, sinon le test ne voit pas l'affichage changer.

`npx tsc --noEmit` (job `typecheck`) contrôle aussi les specs E2E.

`shared/utils/cles-traduction.spec.ts` vérifie que chaque clé de traduction écrite en dur dans un gabarit ou un composant existe dans `fr.json` (une clé absente s'affiche brute à l'écran). Une clé construite à l'exécution n'est pas vue ; une exception se justifie dans la liste `EXCEPTIONS` du test.

## 4. E2E (Playwright)

Les tests E2E pilotent un vrai navigateur contre le stack Docker complet, avec le jeu d'essai :

```bash
docker compose up -d
docker compose exec web python manage.py seed_testdata
cd frontend
npm run e2e            # headless
npm run e2e:ui         # interface Playwright
npm run e2e -- tests/features/plan-create.spec.ts
```

- **Jeu d'essai** : `global-setup.ts` relance `seed_testdata --reset` puis `seed_testdata` avant la suite, sauf avec `E2E_SEED_DATA=false`. Comptes et cas de recette : [13-seeders.md](../fonctionnalites/13-seeders.md) ;
- **Adresses** : `E2E_FRONTEND_URL` (défaut `http://localhost:4200`), `E2E_API_BASE` (`http://localhost:8000/api`), `E2E_BACKEND_URL` (sonde de santé). Depuis un conteneur, viser `web:8000` et seeder depuis l'hôte (`E2E_SEED_DATA=false`) ;
- **Sessions** : le projet `auth-setup` (`e2e/fixtures/auth.setup.ts`) se connecte une fois par profil du jeu d'essai et garde les jetons dans `.auth/*.json` ; `auth.fixture.ts` fournit une page déjà connectée par profil (`superAdminPage`, `adminRnfPage`, `userRnfPage`…). Chaque page a son propre contexte : un scénario à plusieurs utilisateurs (demande puis validation) se teste sans impersonation ;
- **Aides** : `e2e/helpers/` (appels API authentifiés, attentes), `e2e/pages/` (objets de page) ;
- **Fédération** : `e2e/tests/federation/`, seulement avec `E2E_FEDERATION=1` et le banc lancé ([MULTI_INSTANCE_LOCAL.md](MULTI_INSTANCE_LOCAL.md)) ;
- **Rapports** : `frontend/playwright-report/` (HTML), captures et traces dans `frontend/test-results/` en cas d'échec.

Règles d'écriture (#871) :

- **Donnée absente du jeu d'essai = échec**, jamais un saut : `jeuDEssai(condition, message)` / `jeuDEssaiManquant(message)` (`e2e/helpers/jeu-d-essai.ts`). Le jeu d'essai est déterministe ; un test qui se saute laissait la CI verte sans plus rien vérifier ;
- **Saut lié à l'environnement** (instance relayée vers le hub…) : `test.skip(...)`, et le test s'inscrit dans `e2e/sauts_relus.txt` avec sa raison. Le rapporteur `e2e/reporters/sauts-et-relances.ts` fait échouer la suite pour tout autre test sauté ;
- **Relances** : un test passé seulement en relance est listé à la fin du lancement (avertissement dans GitHub Actions) et dans `frontend/e2e-relances.txt` ;
- **Pas d'attente fixe** (`waitForTimeout`) dans les objets de page ni les aides, et pas de nouvelle dans les specs : attendre un état (`await expect(locator).toBeVisible()`, `toHaveCount`, `toBeHidden`), une réponse (`page.waitForResponse`, armée avant l'action) ou une valeur (`expect.poll`). Une assertion `await expect(...)` attend déjà d'elle-même : une attente fixe avant elle est inutile ;
- **Un test qui écrit travaille sur ses propres objets** (créés par l'API, supprimés en fin de test), jamais sur « la première action » d'un plan du jeu d'essai que d'autres fichiers lisent.

## 5. Ce que lance la CI

Le workflow `Tests` (`.github/workflows/tests.yml`) tourne sur chaque pull request vers `main` / `develop`, à la demande, et avant la publication d'un tag (voir [Releases § 9](../../documentation/docs/administration/releases.md#9-ce-que-fait-la-ci)). Il est sauté quand une pull request ne touche que des `.md` ou `docs/` : c'est alors le workflow `Documentation` (`.github/workflows/documentation.yml`) qui contrôle les liens et ancres des `.md` du dépôt (`scripts/check-doc-links.py`) et construit le site d'aide en mode strict. Rien ne tourne sur un commit poussé directement sur `develop`.

| Job | Contenu |
|---|---|
| `backend-tests` | pytest, avec PostgreSQL / PostGIS (dont `integrite/test_structure.py` : migration oubliée, schéma OpenAPI périmé) |
| `hub-tests` | pytest du hub (`hub/tests/`), avec PostGIS |
| `tracking-api-tests` | tests de l'API de suivi (`manage.py test instances`), avec PostgreSQL |
| `frontend-tests` | Jest |
| `typecheck` | `tsc --noEmit`, specs E2E comprises |
| `e2e-tests` | Playwright contre le stack Docker, après `backend-tests` |
| `installer-check` | `packaging/check-installer.sh` : pyflakes et tests du paquet |
| `docs-build` | `mkdocs build --strict` : un lien ou une ancre cassés font échouer |
| `build` | build de production Angular (budgets compris) |
| `email-tests` | envoi réel par Mailpit, à la demande seulement |
| `smoke-images` | au tag et à la demande seulement (pas sur les pull requests) : `packaging/fumee-images.sh --construire` construit les images de production et les démarre avec le compose du paquet — web sain, worker et beat stables 60 s, une tâche Celery exécutée, accueil, `/api/health/ready/` et `/aide/` servis, journaux `django.log` / `error.log` / `audit.log` ouverts sur l'hôte |

**Planchers de couverture** : Jest (`coverageThreshold` de `frontend/jest.config.js`) et pytest (`--cov-fail-under` de `backend-tests`) échouent si la couverture passe sous le plancher. Les planchers sont posés juste sous le niveau mesuré : les relever quand la couverture monte, ne jamais les baisser pour faire passer un commit.

Le test de fumée se rejoue en local (`--construire` demande BuildKit, `docker buildx`) ; `FUMEE_GARDER=1` laisse la pile en place pour l'inspecter.

Un job en échec bloque la fusion. Avant un tag, rejouer en local ce que la CI ne voit pas sur `develop` : [Releases § 2](../../documentation/docs/administration/releases.md#2-bumper-la-version-et-créer-le-tag).

## 6. Hors CI

- **Paquet Debian** : installation, mise à jour d'une version à l'autre en VM, avant chaque release — [packaging/TESTING.md](../../packaging/TESTING.md) ;
- **Banc VM** : installation et infrastructure complètes (dépôt APT, API de suivi, serveur de bases, hub) — [packaging/vm-bench/README.md](../../packaging/vm-bench/README.md) ;
- **Banc de la fédération** : contrat, scénarios et parité entre CICADA et le hub, sur les trois briques lancées — [MULTI_INSTANCE_LOCAL.md](MULTI_INSTANCE_LOCAL.md).
