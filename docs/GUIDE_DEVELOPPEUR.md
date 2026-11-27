# Guide du développeur

Les commandes du quotidien et le dépannage de l'environnement local. Pour lancer le projet la première fois, voir le [README](../README.md#lancer-cicada-en-local) ; pour les règles de contribution (branches, commits, migrations, documentation à mettre à jour), [CONTRIBUTING.md](../CONTRIBUTING.md).

## 1. Les services

`docker compose up -d` lance tout le nécessaire, code monté en volume et rechargement à chaud :

| Service | Rôle | Adresse |
|---|---|---|
| `web` | Django (runserver) | http://localhost:8000 |
| `frontend` | Angular (`ng serve`) | http://localhost:4200 |
| `db`, `redis` | PostgreSQL / PostGIS, cache et file Celery | — |
| `celery-worker`, `celery-beat` | tâches de fond et planifiées | — |
| `mailpit` | capture des emails | http://localhost:8025 |
| `docs` | site d'aide (à lancer : `docker compose up docs`) | http://localhost:8001 |

Au démarrage, `web` applique les migrations et charge les référentiels ; le détail est dans [20-referentiels.md](fonctionnalites/20-referentiels.md) (côté exploitant : [Référentiels](../documentation/docs/administration/referentiels.md)). Le premier lancement télécharge TaxRef et HabRef (plusieurs minutes) : `TAXREF_IMPORT_OPTS=--lite` dans `.env` le réduit à ~8 000 taxons.

**Reconstruire l'image** (`docker compose up -d --build`) n'est utile qu'après un changement du `Dockerfile`, des dépendances (`requirements.txt`, `package.json`) ou de `backend/docker/entrypoint.sh`. Pour le reste, `up -d` suffit.

## 2. Commandes du quotidien

```bash
# Backend
docker compose exec web python manage.py makemigrations
docker compose exec web python manage.py migrate
docker compose exec web python manage.py shell
docker compose exec web pytest tests/                        # voir TESTING.md

# Jeu d'essai (comptes, plans, suivis) — détail : fonctionnalites/13-seeders.md
docker compose exec web python manage.py seed_testdata
docker compose exec web python manage.py seed_testdata --reset
docker compose exec web python manage.py seed_testdata --only=users,plans

# Frontend
cd frontend
npm test                    # Jest
npx tsc --noEmit            # contrôle de types, E2E compris
npm run build:prod          # build de production, budgets compris

# Schéma de l'API, après tout changement d'endpoint
scripts/export-openapi.sh
```

Comptes du jeu d'essai : `admin@test.fr`, `referent.camargue@test.fr`, `user.rnf@test.fr`… mot de passe `Test123!` (liste dans [13-seeders.md](fonctionnalites/13-seeders.md)).

## 3. Journaux

```bash
docker compose logs -f web                                   # tout
docker compose logs -f web | grep -E "(Request|AUDIT|ERROR)" # requêtes et erreurs
```

| Variable | Rôle | Défaut |
|---|---|---|
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` | `INFO` |
| `LOG_SQL` | journaliser les requêtes SQL | `false` |
| `LOG_DIR` | dossier des fichiers de journaux (production) | `/app/logs` |

Chaque requête reçoit un identifiant (`X-Correlation-ID`) repris dans toutes les lignes qu'elle produit : il suffit de le chercher pour suivre une requête de bout en bout. Les erreurs vont aussi en base, lues par *Administration › Logs d'erreur*.

## 4. Dépannage

| Symptôme | Cause probable | Que faire |
|---|---|---|
| `web` en `Exit 1` | migration en échec, erreur Python au démarrage, base injoignable | `docker compose logs web \| grep -A 20 Traceback` |
| `frontend` en `Exit 127` | dépendances npm absentes | `docker compose exec frontend npm install`, puis `docker compose restart frontend` |
| `TS2307` sur un composant chargé à la demande tout juste créé | le compilateur de `ng serve` n'a pas vu le nouveau fichier | `docker compose restart frontend` |
| Port déjà pris (80, 5432, 8000…) | un service local occupe le port | copier `.env.example` en `.env` et changer `FRONTEND_PORT`, `POSTGRES_EXTERNAL_PORT`, `DJANGO_PORT`… |
| L'exploration ne trouve rien | index de recherche vide | `docker compose exec web python manage.py rebuild_search_index` |
| Une variable du `.env` n'est pas prise en compte | `restart` ne relit pas le `.env` | `docker compose up -d <service>` |

Pour aller plus loin : `docker compose ps` (état et santé des services), `docker compose exec web python manage.py check`, `docker compose exec web python manage.py showmigrations`.

⚠️ **Fédération en local** : ne lancez pas `docker-compose.hub.yml` à la main, sans son nom de projet il détruit la base de l'instance principale. Passez par `scripts/federation.sh` ([MULTI_INSTANCE_LOCAL.md](guides/MULTI_INSTANCE_LOCAL.md)).
