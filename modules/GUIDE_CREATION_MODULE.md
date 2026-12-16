# Guide de création et d'intégration d'un module externe CICADA

Ce document explique comment fonctionne le système de **modules externes Docker** dans CICADA, la **structure de projet recommandée** (cohérente avec le dépôt principal CICADA), les conventions techniques et de sécurité à respecter, le modèle d'accès aux données (PostgreSQL/PostGIS cloisonné + pont HTTP lecture seule), les règles d'intégration front-end (iframe, sandbox, navigation, cartographie) ainsi que la procédure complète pour développer, tester et mettre à jour un module.

---

## 1. Principe général et architecture

Un module CICADA est une **application web autonome packagée dans une image Docker** (quel que soit le langage : Python, Node.js, Go, Rust, PHP, etc.), développée dans son **propre dépôt indépendant** (ex. `cicada-module-zonages-reglementaires/`).

Le noyau CICADA pilote son cycle de vie via Docker et l'intègre dans son interface sans qu'il soit nécessaire de modifier le code source de CICADA pour chaque nouveau module.

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                         Navigateur utilisateur                          │
│   Hôte CICADA (cicada.domaine.fr/modules/<code>)                        │
│   └─► iframe isolée Cross-Origin (CICADA_MODULES_ORIGIN = modules...)   │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ Ticket 30s usage unique -> Cookie HttpOnly
                                │ host-only + CSP + anti-CSRF Origin
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                     Noyau CICADA (conteneur cicada_web)                 │
│                                                                         │
│  1. Proxy inverse authentifié : /api/modules/proxy/<code>/<subpath>     │
│     • Exige l'hôte dédié CICADA_MODULES_ORIGIN (Same-Origin Policy)     │
│     • Liste blanche d'en-têtes entrants + X-Cicada-Internal-Secret      │
│     • Injecte X-Cicada-User-* et X-Cicada-Bridge-Token (RO 5 min)       │
│     • Borne uploads (= instance), concurrence (8/mod) et flux (60 s)    │
│                                                                         │
│  2. Pont noyau lecture seule : /api/modules/bridge/<ressource>/         │
│     • Strictement GET / HEAD (aucune écriture possible)                 │
│     • Filtre selon les droits réels de l'utilisateur connecté           │
│                                                                         │
│  3. Pilotage Docker : via `cicada-module-agent` cloisonné               │
└───────────────┬─────────────────────────────────────▲───────────────────┘
                │ Réseau dédié cicada_mod_net_<code>  │ GET + X-Cicada-Bridge-Token
                │ (Internal: true, zéro Internet/ICC) │
                ▼                                     │
┌─────────────────────────────────────────────────────────────────────────┐
│              Conteneur du module (cicada_mod_<code>)                    │
│   512 Mo RAM / 1 vCPU · USER non-root · ReadonlyRootfs · CapDrop ALL    │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ Connexion PostgreSQL (rôle cicada_mod_<code>
                                │ 10 conn · timeout 20s · temp 64M · wm 8M)
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                PostgreSQL / PostGIS (conteneur cicada_db)               │
│                                                                         │
│  • Schéma propre mod_<code>  ──► LECTURE + ÉCRITURE complètes           │
│  • Référentiels publics      ──► LECTURE SEULE (SELECT)                 │
│  • general / t_roles         ──► ACCÈS INTERDIT                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### Invariants d'architecture

1. **Aucune modification du code CICADA** n'est requise pour introduire un nouveau module : CICADA découvre les métadonnées depuis les labels OCI de l'image Docker.
2. **Noyau CICADA immuable** : un module ne peut **jamais** créer, modifier ou supprimer de données appartenant au noyau CICADA (garantie à la fois côté API HTTP et côté rôles PostgreSQL).
3. **Données du module persistantes** : lorsqu'un module déclare PostgreSQL, ses tables résident dans son schéma dédié `mod_<code>` et survivent aux redémarrages, mises à jour d'image (`update-docker`) ou réinstallations.
4. **Isolation du démon Docker en production** : `cicada_web` ne monte pas `/var/run/docker.sock` ; il dialogue avec le service `cicada-module-agent` (`CICADA_MODULE_AGENT_URL` + `CICADA_MODULE_AGENT_TOKEN`), qui restreint toutes les opérations aux conteneurs `cicada_mod_*` et aux registres autorisés (`CICADA_ALLOWED_MODULE_REGISTRIES`, défaut `ghcr.io/rnf-si/`).

---

## 2. Structure recommandée d'un module (cohérence CICADA)

Pour faciliter la lecture et la maintenance entre le noyau et les modules externes, organisez chaque module sur le **même modèle que le dépôt principal CICADA** (`backend/` + `frontend/`), tout en gardant un **`Dockerfile` unique à la racine** (point de build de l'image du module).

Exemple de référence basé sur le module `cicada-module-zonages-reglementaires` :

```text
cicada-module-<nom>/
├── Dockerfile                          # Image unique du module (labels OCI CICADA)
├── .dockerignore                       # Exclut tests, __pycache__, .git, data/, README.md
├── .gitignore
├── README.md                           # Rôle, architecture, build local, tests
├── backend/
│   ├── manage.py                       # Point d'entrée CLI (runserver, init_db, reset_demo…)
│   ├── requirements.txt                # Dépendances Python (ex. psycopg[binary])
│   ├── config/
│   │   ├── __init__.py
│   │   └── settings.py                 # Variables d'environnement, chemins, limites
│   ├── apps/
│   │   ├── __init__.py
│   │   ├── core/                       # Socle transverse (miroir de Cicada/backend/apps/core/)
│   │   │   ├── __init__.py
│   │   │   ├── bridge.py               # Client lecture seule vers /api/modules/bridge/
│   │   │   ├── db.py                   # Connexion PostgreSQL/PostGIS & initialisation schéma
│   │   │   ├── http_utils.py           # Validation des entrées & types MIME statiques
│   │   │   └── sql/
│   │   │       └── schema.sql          # DDL des tables métier + index GIST dans mod_<code>
│   │   ├── referentiel/                # Référentiels & nomenclatures propres au module
│   │   │   ├── __init__.py
│   │   │   ├── data/                   # Fichiers CSV / JSON de référence (jamais en dur dans app.py)
│   │   │   ├── loader.py
│   │   │   └── nomenclatures.py
│   │   └── <domaine>/                  # Domaine métier (ex. zonages/)
│   │       ├── __init__.py
│   │       ├── geo_utils.py            # Validation WGS84 (EPSG:4326)
│   │       ├── repository.py           # Requêtes SQL & sérialisation
│   │       ├── seed.py                 # Jeu de démonstration idempotent
│   │       ├── services_export.py      # Exports (JSON, CSV, GeoJSON…)
│   │       └── views.py                # Routes HTTP (/health, /static/*, /api/*)
│   └── tests/
│       └── test_module.py              # Tests unitaires (référentiel, WGS84, HTTP, SQL)
└── frontend/
    └── src/
        ├── index.html                  # Charge ./static/styles.css et ./static/app/main.js
        ├── styles.css                  # Variables & composants alignés sur le Design System CICADA
        ├── app/
        │   ├── main.js                 # Bootstrap, navigation, bandeau contexte CICADA
        │   ├── core/                   # api.js (fetch relatif), state.js, actions.js
        │   ├── shared/                 # ui.js (modales HTML, toasts, badges), map-layers.js
        │   └── features/               # Un sous-dossier par vue/onglet métier
        │       ├── <vue-1>/
        │       └── <vue-2>/
        └── assets/
            └── vendor/                 # Librairies embarquées localement (leaflet, leaflet-draw…)
```

### Repères de cohérence avec CICADA

| Dossier du module | Équivalent dans le noyau CICADA | Rôle |
|---|---|---|
| `backend/config/settings.py` | `backend/config/settings/` | Centralise toute lecture de `os.environ` et les chemins (`FRONTEND_DIR`, `DOCS_DIR`). |
| `backend/apps/core/` | `backend/apps/core/` | Socle technique réutilisable (connexion PG, pont lecture seule CICADA, helpers HTTP, DDL SQL). |
| `backend/apps/<domaine>/` | `backend/apps/plans/`, `apps/users/` | Logique métier, requêtes SQL, validation géographique (`geo_utils.py`), exports (`services_export.py`). |
| `backend/apps/referentiel/data/` | `backend/apps/campanule/data/`, `apps/geo/data/` | Données tabulaires (CSV/JSON) séparées du code Python. |
| `frontend/src/app/{core,shared,features}/` | `frontend/src/app/{core,shared,features}/` | Séparation client API / état, briques UI partagées (dont modale de confirmation), et vues métier. |
| `frontend/src/assets/vendor/` | `frontend/src/assets/` | Dépendances front-end embarquées dans l'image Docker (aucun CDN externe requis). |

> **Éviter la racine « fourre-tout »** : ne laissez à la racine du dépôt que le `Dockerfile`, les fichiers `.dockerignore` / `.gitignore` et la documentation (`README.md`). Si le module utilise une autre stack (Node.js, Go, Django…), conservez la même séparation claire `backend/` + `frontend/` + `Dockerfile` à la racine.

---

## 3. Contrat Docker à respecter (`Dockerfile`)

### 3.1. Labels OCI obligatoires et optionnels

CICADA inspecte automatiquement les images Docker possédant le label `org.cicada.module.code` (cf. `backend/apps/core/docker_modules.py`).

| Label OCI | Requis | Format / Valeurs valides | Rôle dans CICADA |
|---|---|---|---|
| `org.cicada.module.code` | **Oui** | `^[a-z][a-z0-9_-]{1,49}$` | Identifiant unique du module (route `/modules/<code>`, conteneur `cicada_mod_<code>`, schéma `mod_<code>`) |
| `org.cicada.module.name` | Recommandé | Texte (max 100 car.) | Nom affiché sur la tuile d'accueil et dans la barre du viewer |
| `org.cicada.module.description` | Recommandé | Texte court | Description affichée dans l'administration et sur la tuile |
| `org.cicada.module.version` | Recommandé | SemVer (ex. `0.2.0`) | Version affichée en badge dans l'interface |
| `org.cicada.module.icon` | Optionnel | `^fi-rr-[a-z0-9-]+$` (police Uicons 2.6.0) | Icône de la tuile (défaut `fi-rr-box`) |
| `org.cicada.module.color` | Optionnel | `primary`, `terra-cotta`, `salmon`, `yellow` | Couleur de la tuile sur `/accueil` (défaut `primary`) |
| `org.cicada.module.port` | Optionnel | Entier `1 - 65535` | Port HTTP interne écouté par le serveur (défaut `8080`) |
| `org.cicada.module.requires_access` | Optionnel | `true` / `false` | Si `true`, active par défaut le mode « Accès sur demande » à l'installation (défaut `false`) |
| `org.cicada.module.access_mode` | Optionnel | `module` / `resource` | Mode de contrôle d'accès lorsque `requires_access=true` : **`module`** *(défaut sécurisé)* bloque le conteneur côté proxy CICADA tant que l'accès global n'est pas validé ; **`resource`** ouvre l'iframe et délègue le filtrage fin au module via `/bridge/access/` et `/_cicada/resources/<id>` |
| `org.cicada.module.database` | Optionnel | `postgres` ou omis | Si `postgres`, CICADA provisionne automatiquement le rôle `cicada_mod_<code>` et le schéma `mod_<code>` |
| `org.cicada.module.storage` | Optionnel | `volume` ou omis | Si `volume`, CICADA monte un volume Docker nommé persistant `cicada_mod_data_<code>` sur `/module/data` (survit aux mises à jour d'image, aucun bind hôte) |
| `org.cicada.module.memory` | Optionnel | `256M`, `512M`, `1G`… (entier ou `M`/`G`) | RAM maximale demandée (défaut `512M`, bornée entre `128M` et `CICADA_MODULE_MAX_MEMORY_MB` = `2048M`) |
| `org.cicada.module.cpus` | Optionnel | Nombre décimal (ex. `0.5`, `1.0`, `2.0`) | vCPU max demandés (défaut `1.0`, borné entre `0.25` et `CICADA_MODULE_MAX_CPUS` = `2.0`) |

### 3.2. Contraintes d'exécution et optimisation mémoire (SIG)

Lors du démarrage d'un conteneur de module, CICADA (ou `cicada-module-agent`) applique automatiquement les paramètres suivants :

- **Réseau isolé par module** : chaque conteneur est attaché à son propre réseau Docker interne `cicada_mod_net_<code>` (`Internal: true`, sans accès Internet sortant, sans visibilité sur `redis`, `frontend`, `celery` ni sur les autres `cicada_mod_*`). Seul `cicada_web` (et `cicada_db` — ou le relais TCP cloisonné `cicada-module-db-relay` en cas de base externe — uniquement si `database="postgres"`) y est raccordé. **Aucun port n'est publié sur l'hôte**. Le serveur doit écouter sur `0.0.0.0:$PORT`.
- **Ressources configurables et bornées** :
  - **Défaut** : **512 Mo RAM**, **1,0 vCPU**, **256 processus max** (`PidsLimit: 256`, `RestartPolicy: unless-stopped`).
  - Un module gourmand (exports PDF/Excel, GDAL, GeoPandas, gros GeoJSON/shapefiles) peut demander davantage via `LABEL org.cicada.module.memory="1G"` et `LABEL org.cicada.module.cpus="2.0"`.
  - Par sécurité, CICADA borne toujours la valeur demandée par le plafond défini par l'administrateur d'instance (`CICADA_MODULE_MAX_MEMORY_MB`, défaut `2048` Mo ; `CICADA_MODULE_MAX_CPUS`, défaut `2.0`).
- **Durcissement conteneur strict** : `Privileged: False`, `ReadonlyRootfs: True` (système de fichiers racine en lecture seule avec `/tmp` en `tmpfs` `64m` `noexec,nosuid,nodev`), `CapDrop: ['ALL']`, `SecurityOpt: ['no-new-privileges:true']`, rotation des journaux Docker bornée (`json-file`, `10m × 5`), aucun montage hôte (`Binds`). Seul un volume Docker nommé dédié (`cicada_mod_data_<code>` sur `/module/data`) est monté en écriture si l'image déclare `org.cicada.module.storage="volume"` (sinon un `tmpfs` éphémère de `16m` est monté sur `/module/data`). **L'image DOIT déclarer un utilisateur non-root (`USER moduleuser`)** : `cicada-module-agent` refuse de démarrer toute image exécutée en `root` (`uid=0`) ou dont le label `org.cicada.module.code` ne correspond pas au module.
- **Taille des uploads, concurrence et streaming proxy** : le proxy inverse CICADA borne les corps `POST`/`PUT`/`PATCH` à la **limite d'upload configurée sur l'instance CICADA** (`SiteConfiguration.taille_max_document_mo`, **20 Mo** par défaut, réglable par le super-administrateur entre 1 et 1024 Mo dans *Administration > Paramètres*, surchargeable côté serveur via `CICADA_MODULE_MAX_UPLOAD_MB`), la concurrence à `CICADA_MODULE_MAX_CONCURRENT_REQUESTS` (**8** requêtes simultanées par module, avec attente de grâce de `1,5 s` pour absorber les rafales SPA avant `503 Retry-After`), et la durée totale d'un flux en streaming à `CICADA_MODULE_PROXY_MAX_STREAM_S` (**60 s** par défaut). La valeur active est transmise au module dans l'en-tête `X-Cicada-Max-Upload-MB` et sur `GET /api/modules/bridge/me/` (`max_upload_mb`).
- **Surveillance du stockage** : l'empreinte cumulée (`mod_<code>` + volume `/module/data`) est consultable par un super administrateur sur `GET /api/modules/{id}/storage/` et contrôlée toutes les heures par Celery (`CICADA_MODULE_STORAGE_WARN_MB` = `512` Mo). Si un quota dur `CICADA_MODULE_MAX_STORAGE_MB` est configuré et dépassé, les écritures proxy (`POST`/`PUT`/`PATCH`) renvoient `507 Insufficient Storage` tout en laissant la lecture et `DELETE` accessibles.
- **Sonde de santé (`HEALTHCHECK`)** : exposez une route `GET /health` renvoyant `200 OK` (JSON `{"status": "ok"}`) et déclarez un `HEALTHCHECK` dans le `Dockerfile`.

> **Bonnes pratiques d'optimisation mémoire pour les modules SIG / GeoJSON :**
> - Déléguez les calculs spatiaux à **PostGIS** plutôt qu'à la RAM Python/Node : `ST_Area(geom::geography)`, `ST_Intersects`, `ST_SimplifyPreserveTopology(geom, tolerance)` pour l'affichage carte, et filtrage par emprise (`geom && ST_MakeEnvelope(...)`).
> - Paginez les listes de géométries et évitez de charger des couches nationales entières en mémoire dans le conteneur.
> - Pour les imports volumineux (GeoJSON, Shapefile, GeoPackage), streamez l'écriture entité par entité dans PostgreSQL et validez la taille maximale côté serveur (ex. 10–15 Mo par upload).

### 3.3. Modèle de `Dockerfile` conforme

```dockerfile
FROM python:3.12-slim

# Métadonnées OCI détectées automatiquement par CICADA
LABEL org.cicada.module.code="mon_module"
LABEL org.cicada.module.name="Mon module métier"
LABEL org.cicada.module.description="Description courte du module."
LABEL org.cicada.module.version="0.1.0"
LABEL org.cicada.module.icon="fi-rr-layers"
LABEL org.cicada.module.color="primary"
LABEL org.cicada.module.port="8080"
LABEL org.cicada.module.requires_access="false"
LABEL org.cicada.module.access_mode="module"
LABEL org.cicada.module.database="postgres"
LABEL org.cicada.module.storage="volume"
LABEL org.cicada.module.memory="512M"
LABEL org.cicada.module.cpus="1.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/module/backend \
    PORT=8080 \
    DATA_DIR=/module/data

WORKDIR /module

COPY backend/requirements.txt /module/backend/requirements.txt
RUN pip install --no-cache-dir -r /module/backend/requirements.txt

COPY backend /module/backend
COPY frontend /module/frontend

RUN mkdir -p /module/data && \
    useradd -r -u 10001 -s /sbin/nologin moduleuser && \
    chown -R moduleuser:moduleuser /module

USER moduleuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')" || exit 1

CMD ["python3", "/module/backend/manage.py"]
```

---

## 4. Variables d'environnement et en-têtes injectés par CICADA

### 4.1. Variables d'environnement au démarrage du conteneur

| Variable | Condition | Exemple / Rôle |
|---|---|---|
| `CICADA_MODULE_CODE` | Toujours | `zonages_reglementaires` — code du module |
| `CICADA_BASE_PATH` | Toujours | `/api/modules/proxy/<code>/` — préfixe public du proxy |
| `CICADA_CORE_API_URL` | Toujours | `http://web:8000/api/modules/bridge/` — URL interne du pont lecture seule |
| `CICADA_INTERNAL_SECRET` | Toujours | Secret HMAC 256 bits propre au module permettant d'authentifier que les requêtes HTTP proviennent bien de `cicada_web` (`X-Cicada-Internal-Secret`) |
| `PORT` | Toujours | `8080` — port HTTP interne sur lequel écouter |
| `MODULE_DB_HOST` / `PORT` / `NAME` | Si `database="postgres"` | `db` / `5432` / `cicada` |
| `MODULE_DB_USER` / `PASSWORD` | Si `database="postgres"` | Rôle cloisonné `cicada_mod_<code>` + mot de passe HMAC 160 bits |
| `MODULE_DB_SCHEMA` | Si `database="postgres"` | `mod_<code>` (`search_path` déjà défini sur `mod_<code>, public`) |
| `DATABASE_URL` | Si `database="postgres"` | Chaîne de connexion PostgreSQL complète |

### 4.2. En-têtes HTTP transmis à chaque requête par le proxy

Le proxy `ModuleProxyView` vérifie le cookie de session signé (`cicada_mod_session`, `HttpOnly`, 1 h avec **renouvellement glissant automatique** à mi-vie) puis ajoute ces en-têtes vers le conteneur :

- `X-Cicada-Module-Code`, `X-Cicada-Base-Path`, `X-Forwarded-Prefix` : contexte de routage.
- `X-Cicada-User-Id` et `X-Cicada-User-Name` : identité de l'utilisateur authentifié (reconstruite sur liste blanche stricte : aucun en-tête `X-Cicada-*` client n'est jamais relayé).
- `X-Cicada-Host-Origin` : origine parente CICADA **certifiée côté serveur** (ex. `https://cicada.exemple.fr`) à injecter dans le HTML (`<meta name="cicada-host-origin" content="…">`) ou `/api/context` pour cibler `postMessage` sans jamais se fier à un paramètre d'URL (`?host_origin=`).
- `X-Cicada-Internal-Secret` : secret HMAC 256 bits correspondant à `CICADA_INTERNAL_SECRET` (à vérifier en temps constant côté module sur toutes les routes hors `/health`).
- `X-Cicada-Bridge-Token` : **jeton signé éphémère (valable 5 min)** permettant au backend du module d'interroger le pont lecture seule CICADA pour le compte de cet utilisateur.
- `X-Cicada-Max-Upload-MB` : taille maximale d'upload en Mo active sur l'instance (alignée sur `SiteConfiguration.taille_max_document_mo`), permettant au module d'adapter dynamiquement ses contrôles et son interface sans redémarrer.
- En-têtes HTTP standards relayés pour la performance : `Accept`, `Accept-Language`, `If-None-Match`, `If-Modified-Since`, `Range` (active le cache navigateur `304 Not Modified` sur les assets statiques du module). **Les WebSockets (`Upgrade`) ne sont pas supportés** par le proxy synchrone.
- Protection CSRF et CSP automatiques : `ModuleProxyView` vérifie `Origin` / `Sec-Fetch-Site` sur `POST`/`PUT`/`PATCH`/`DELETE` et applique une `Content-Security-Policy` stricte (`default-src 'self'`, `script-src 'self' 'wasm-unsafe-eval'`, `style-src 'self' 'unsafe-inline'`, `img-src 'self' data: blob: https://data.geopf.fr https://*.basemaps.cartocdn.com`, `connect-src 'self' https://data.geopf.fr https://*.basemaps.cartocdn.com`, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors <origine CICADA>`).
- Les redirections relatives (`Location: /chemin` sur `301`/`302`/`303`/`307`/`308`) renvoyées par le module sont automatiquement réécrites sous `/api/modules/proxy/<code>/chemin`.

> **Sécurité** : le proxy supprime automatiquement de toute réponse sortante vers le navigateur les en-têtes sensibles (`Set-Cookie`, `X-Frame-Options`, `X-User-*`, `X-Cicada-Bridge-Token`, `X-Cicada-Internal-Secret`, `Content-Security-Policy`, en-têtes CORS). Un module ne doit jamais exposer `X-Cicada-Bridge-Token` ni `X-Cicada-Internal-Secret` côté navigateur.

---

## 5. Accès aux données : PostgreSQL cloisonné et pont lecture seule

### 5.1. Schéma dédié PostgreSQL / PostGIS (`database="postgres"`)

Lorsque l'image déclare `LABEL org.cicada.module.database="postgres"`, CICADA exécute automatiquement `provisionner_schema_module_pg(code)` au démarrage du conteneur :

| Ressource PostgreSQL | Droits du rôle `cicada_mod_<code>` (`CONNECTION LIMIT 10`, `statement_timeout = '20s'`, `lock_timeout = '5s'`, `idle_in_transaction_session_timeout = '30s'`, `temp_file_limit = '64MB'`, `work_mem = '8MB'`) |
|---|---|
| Schéma `mod_<code>` | **Propriétaire (`ALL`)** : `CREATE TABLE`, `INDEX GIST`, `INSERT`, `UPDATE`, `DELETE`, `ALTER`, `DROP` |
| Schéma `public` | `USAGE` uniquement (fonctions PostGIS et `spatial_ref_sys`), **`CREATE` révoqué** (y compris sur `PUBLIC`) |
| `ref_geo`, `ref_nomenclatures`, `taxonomie`, `ref_habitats`, `ref_inpg`, `ref_campanule` | **Lecture seule stricte (`USAGE` + `SELECT`)** — toute écriture échoue (`InsufficientPrivilege`) |
| `referentiels.t_espace_protege`, `referentiels.cor_ep_og` | **Lecture seule (`SELECT`)** (`referentiels.cor_redacteur_site` interdit) |
| `utilisateurs.bib_organismes` | **Lecture seule (`SELECT`)** |
| `general` (plans de gestion, opérations, budgets), `fichiers`, `ccd_*`, `utilisateurs.t_roles` | **Strictement interdit** (`InsufficientPrivilege` — utilisez `/api/modules/bridge/plans/` filtré par utilisateur) |
| Schémas des autres modules (`mod_autre`) | **Interdit** (et rôle basculé en `NOLOGIN` à la désinstallation du module) |

**Bonnes pratiques SQL :**
- Stockez le DDL dans `backend/apps/core/sql/schema.sql` et appliquez-le de façon idempotente au démarrage (`CREATE TABLE IF NOT EXISTS ...`), ou utilisez un outil de migration propre au module (Alembic, Django migrations, Flyway…).
- Stockez les géométries en **EPSG:4326** (`geometry(Geometry, 4326)`) avec un index **GIST** et validez les coordonnées WGS84 (`±180° / ±90°`).
- **Ne posez pas de contrainte `FOREIGN KEY` directe vers une table du noyau CICADA** (le privilège `REFERENCES` est révoqué) : utilisez des clés logiques (`id_site INTEGER`, `uuid_plan UUID`) pour ne jamais bloquer les migrations ou suppressions CICADA.

### 5.2. Pont HTTP lecture seule (`/api/modules/bridge/`)

Pour lire les données métier en **respectant automatiquement les droits de l'utilisateur connecté** et **sans coupler le module au schéma SQL interne de CICADA**, le backend du module appelle `CICADA_CORE_API_URL` avec l'en-tête `X-Cicada-Bridge-Token`. Chaque réponse renvoie l'en-tête `X-Cicada-Bridge-Version: 1` et supporte la pagination optionnelle `?limit=<1..500>&offset=<0..>` (avec `count` et `total`).

| Endpoint (`GET` uniquement) | Paramètres optionnels | Données retournées | Filtrage des droits |
|---|---|---|---|
| `GET .../me/` | — | Identité, rôle et organisme de l'utilisateur courant | Compte actif + accès au module |
| `GET .../access/` | — | Drapeau `requires_access` en direct, `access_mode` (`module` / `resource`), `is_super_admin`, `has_module_wide_access`, et liste des `ValidationRequest` (`module_access`) de l'utilisateur pour ce module (`resource_id`, `resource_label`, `status`, `comment`, `validated_at`) | Compte actif + module courant uniquement |
| `GET .../sites/` | `?geom=0`, `?id_site=1,2`, `?search=…`, `?limit=&offset=` | Sites actifs (`id_site`, `slug`, `nom_site`, `type_site`, `id_inpn`, `id_local`, `surf_off`, `marin`, `outre_mer`, `organismes`, `geom`, `geom_pt` en GeoJSON EPSG:4326) | `user.accessible_site_ids()` |
| `GET .../plans/` | `?id_pg=1,2`, `?id_site=1`, `?statut=…`, `?search=…`, `?limit=&offset=` | Plans de gestion (`id_pg`, `uuid_plan`, `nom`, `slug`, `statut`, `annee_debut`, `annee_fin`, `rang`, `site_ids`) — sans budgets ni données sensibles | `scope_by_plan()` |
| `GET .../organismes/` | `?search=…`, `?limit=&offset=` | Organismes gestionnaires (`id_organisme`, `nom_organisme`, `ville_organisme`, `type_organisme`) | Utilisateur authentifié |
| `GET .../nomenclatures/` | `?type=…`, `?prefix=…`, `?search=…`, `?limit=&offset=` | Nomenclatures actives (`id_nomenclature`, `cd_nomenclature`, `mnemonique`, `label`, `definition`, `hierarchy`, `type_mnemonique`, `type_label`) | Utilisateur authentifié |

Toute tentative de `POST`, `PUT`, `PATCH` ou `DELETE` sur `/api/modules/bridge/` est rejetée (`405 Method Not Allowed`).

### 5.3. Contrôle d'accès : mode global (`module`) ou par ressource (`resource`)

CICADA propose deux modes de contrôle d'accès configurés par `org.cicada.module.access_mode` (et ajustables à l'installation) lorsque `requires_access=true` :

- **Mode `module` *(défaut sécurisé — recommandé pour les modules « tout ou rien »)*** : la tuile reste masquée sur `/accueil` et le proxy inverse CICADA **bloque l'ouverture du conteneur (`403`)** tant que l'utilisateur n'a pas d'accès global approuvé. L'utilisateur soumet sa demande depuis la page du module ou *Mes demandes*, sans que le module n'ait besoin d'implémenter `/_cicada/resources/*` ni de gérer d'écran verrouillé.
- **Mode `resource` *(accès granulaire par objet)*** : la tuile reste visible sur `/accueil` pour tous les utilisateurs connectés et le proxy autorise l'ouverture de l'iframe dès que le compte est actif ; le basculeur **« Ouvert à tous / Accès sur demande »** (`requires_access`) pilote alors le contrôle d'accès **aux ressources métier à l'intérieur du module** (sur le modèle de *Mes plans de gestion*).

#### Partage des responsabilités en mode `resource` : noyau CICADA vs développeur du module

En mode `resource`, parce que le noyau CICADA ne connaît ni le schéma interne `mod_<code>` ni ce que représente une « ressource » dans chaque module (texte réglementaire, projet, jeu de données, couche SIG…), le système fonctionne sur un **modèle coopératif** : **CICADA gère l'annuaire et le circuit de validation des accès ; le module filtre ses propres données.**

| Responsabilité | Noyau CICADA | Développeur du module |
|---|---|---|
| Authentification & session proxy (`cicada_mod_session`, `X-Cicada-*`) | Géré automatiquement | Consomme les en-têtes injectés |
| Mode *Ouvert à tous* ↔ *Accès sur demande* (`requires_access`) | Configuré par le super admin | Lit l'état en direct via `/bridge/access/` |
| Circuit de demandes (modale, anti-spam, notifications, *Mes demandes*, *Validations*, révocation) | Géré nativement (aucune table locale à créer) | Déclenche la modale via `postMessage` |
| Définition et certification des ressources demandables | Appelle `GET /_cicada/resources/<resource_id>` | Expose `/_cicada/resources/<resource_id>` |
| Filtrage réel des données (listes, détails, écritures, exports, fichiers) | Expose la source de vérité (`/bridge/access/`) | **Implémente le filtrage serveur anti-IDOR** |

> **Point d'attention critique (mode `resource`)** : lorsque `access_mode="resource"` est activé, le proxy CICADA laisse entrer un utilisateur connecté dans l'iframe du module. Si ce module n'implémente pas la lecture de `/api/modules/bridge/access/` et le filtrage côté serveur, **ses données resteront accessibles même si `requires_access=true`**. Si votre module n'a pas besoin de granularité par objet, laissez `access_mode="module"` afin que CICADA verrouille directement le proxy.

#### Contrat technique à implémenter dans le module

- **Aucune gestion des accès locale** : un module externe ne doit **jamais** créer sa propre table de demandes d'accès ni un onglet d'administration des accès. Toutes les demandes passent par le circuit de validation natif CICADA (*Mes demandes* côté utilisateur, *Administration › Validations* et *Administration › Accès modules* côté administrateur).
- **Lecture en direct et *fail-closed* de `GET /api/modules/bridge/access/`** :
  - Appelez `/api/modules/bridge/access/` **sans cache long** pour que toute validation, révocation ou bascule *Ouvert à tous ↔ Accès sur demande* prenne effet quasi immédiatement. Pour absorber les rafales de requêtes parallèles au chargement d'une page (cartes, onglets, couches SIG), un **micro-cache mémoire très court de 5 secondes** par jeton (`X-Cicada-Bridge-Token`, uniquement sur les réponses valides `available == True`) est recommandé côté module, en complément du micro-cache 5 s déjà géré côté Django (invalidé instantanément à chaque validation ou révocation).
  - Si `requires_access == False` ou si `has_module_wide_access == True` (super administrateur, ou accès global au module octroyé directement par un super admin), toutes les données du module sont consultables sans demande supplémentaire.
  - Sinon (`requires_access == True`), n'autorisez une ressource `resource_id` que si l'utilisateur dispose d'un rôle global reconnu par le module (ex. `redacteur_principal`), d'un droit métier légitime (ex. créateur de la ressource, ou `admin_og` sur les ressources liées aux sites de son organisme via `/bridge/me/` et `/bridge/sites/`), ou d'une entrée `status == 'approved'` pour ce `resource_id` dans `items`.
  - **Principe *fail-closed*** : si le pont `/api/modules/bridge/access/` est indisponible ou renvoie une erreur, considérez `requires_access = True` et **refusez l'accès** (`403`) sur les données sensibles — ne jamais ouvrir par défaut.
  - **Anti-IDOR côté serveur** : appliquez le filtre sur les listes **et** vérifiez individuellement l'accès sur chaque route de détail (`GET /<id>`), écriture (`PUT`/`PATCH`/`DELETE`), export (JSON/CSV/GeoJSON/PDF) et téléchargement de pièce jointe.
- **Certification serveur-à-serveur obligatoire (`GET /_cicada/resources/<resource_id>`)** :
  - Lorsqu'un utilisateur soumet une demande via `POST /api/validations/request_module_access/`, le noyau CICADA **exige** un `resource_id` conforme (`^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,119}$`, sans `..`), plafonne les demandes en attente (20 max par utilisateur et par module), et appelle directement le conteneur du module sur le réseau Docker interne :
    ```http
    GET /_cicada/resources/<resource_id>
    X-Cicada-Internal-Call: 1
    X-Cicada-Internal-Secret: <CICADA_INTERNAL_SECRET>
    X-Cicada-Module-Code: <code>
    X-Cicada-User-Id: <id_role>
    ```
  - Le préfixe `/_cicada/` est **strictement bloqué (`403`)** par `ModuleProxyView` : aucun navigateur ne peut l'appeler. Par défense en profondeur, le module doit également exiger `X-Cicada-Internal-Call: 1` et vérifier en temps constant `X-Cicada-Internal-Secret` contre `CICADA_INTERNAL_SECRET` (sinon `403`).
  - Le module renvoie `200 OK` avec `{"resource_id": "texte:1", "label": "Libellé officiel", "requestable": true}`, ou `404` si la ressource n'existe pas. CICADA **ignore tout libellé fourni par le navigateur** et enregistre exclusivement le `label` certifié par le module (protection contre l'usurpation de libellé dans *Administration › Validations*).
- **Exposition optionnelle de référentiels sur la page CICADA `/referentiels`** (`GET /_cicada/referentiels/` et `GET /_cicada/referentiels/<code_ref>/csv/`) :
  - Tout module Docker installé, actif et démarré peut exposer ses propres référentiels téléchargeables en CSV (UTF-8 BOM, séparateur `;`) dans la page **Référentiels de données** (`/referentiels`) de CICADA, sans modifier le noyau :
    - `GET /_cicada/referentiels/` (exige `X-Cicada-Internal-Call: 1` + `X-Cicada-Internal-Secret`) renvoie `{"referentiels": [{"code": "MON_REF", "libelle": "Mon référentiel", "version": {"code": "MON_REF_V1", "libelle": "v1"}, "nombre": 42, "source_url": null}]}`.
    - `GET /_cicada/referentiels/<code_ref>/csv/` renvoie le flux CSV (`Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="mon_ref_v1.csv"`).
  - Si un module n'implémente pas ces routes (`404`), CICADA l'ignore silencieusement. Dès que le module est désinstallé, désactivé ou arrêté, ses référentiels disparaissent automatiquement de `/referentiels`.
- **Déclenchement côté front-end (iframe isolée → hôte CICADA)** :
  - L'iframe étant servie sur une **origine dédiée** (`CICADA_MODULES_ORIGIN`, ex. `https://modules.cicada.exemple.fr`) pour isoler le `localStorage` de CICADA via la *Same-Origin Policy*, CICADA transmet son origine parente certifiée dans l'en-tête HTTP serveur **`X-Cicada-Host-Origin`** (et **jamais** dans un paramètre d'URL `?host_origin=`). Injectez-la côté backend dans `<meta name="cicada-host-origin" content="…" />` (et/ou dans `GET /api/context`), puis utilisez-la comme `targetOrigin` et pour vérifier **`event.origin` et `event.source === window.parent`** à la réception :
    ```js
    const resolveHostOrigin = () => {
      const fromMeta = document
        .querySelector('meta[name="cicada-host-origin"]')
        ?.getAttribute('content')
        ?.trim();
      if (fromMeta) return fromMeta;
      try {
        if (document.referrer) return new URL(document.referrer).origin;
      } catch { /* ignore */ }
      return window.location.origin;
    };
    const hostOrigin = resolveHostOrigin();

    window.parent.postMessage(
      { type: 'cicada:module:request-access', resourceId: 'texte:1', resourceLabel: 'Décret RNN Camargue' },
      hostOrigin
    );

    window.addEventListener('message', (event) => {
      if (event.source !== window.parent || event.origin !== hostOrigin) return;
      if (event.data?.type === 'cicada:host:access-requested') {
        // Rafraîchir l'état affiché dans le module
      }
    });
    ```
  - `ModuleViewerComponent` vérifie `event.origin === moduleOrigin` **et** `event.source === moduleIframe.contentWindow`, ouvre la modale native CICADA, puis renvoie `{ type: 'cicada:host:access-requested', moduleCode, resourceId }` à l'iframe une fois la demande créée afin qu'elle rafraîchisse son affichage.
  - Un lien *« Voir dans Mes demandes »* peut envoyer `{ type: 'cicada:module:navigate-requests' }` pour naviguer vers `/mes-demandes`.

#### Compatibilité avec tous les modules externes et cas particuliers

- **Agnostique du langage et du métier** : le protocole repose uniquement sur HTTP/JSON et `postMessage`, et `resource_id` est une chaîne libre (`texte:1`, `projet:42`, `dataset:abc`, etc.). Il fonctionne donc pour **tout module développé pour CICADA** (Python, Node.js, Go, PHP…), sans aucune modification du noyau. Référence complète : `cicada-module-zonages-reglementaires/backend/apps/core/access.py`.
- **Modules « tout ou rien » (sans granularité par ressource)** : conservez le mode par défaut **`LABEL org.cicada.module.access_mode="module"`** avec `requires_access="true"`. Le proxy CICADA refuse alors directement l'accès (`403`) tant que la demande globale (`POST /api/validations/request_module_access/` sans `resource_id`) n'est pas approuvée par un super administrateur — aucune route `/_cicada/resources/*` n'est nécessaire.
- **Applications tierces non modifiées** : en mode `access_mode="module"`, une application tierce empaquetée en conteneur Docker bénéficie directement du verrouillage d'accès global au niveau du proxy CICADA ; seul un filtrage granulaire (`access_mode="resource"`) nécessite une couche d'adaptation pour `/bridge/access/`, `/_cicada/resources/<id>` et `postMessage`.
- **Rôle des validateurs** : les demandes `module_access` dans CICADA sont validées par les **super administrateurs** (un module reste libre d'ouvrir d'office certaines ressources selon ses règles métier, par exemple aux `admin_og` pour les sites de leur organisme).

---

## 6. UX de l'iframe, sandbox, navigation, cartographie et Design System

### 6.1. Comportement de l'iframe (hauteur, scroll et `postMessage`)
- **Affichage pleine hauteur** : CICADA monte l'iframe dans `ModuleViewerComponent` en pleine largeur et pleine hauteur restante sous la barre de navigation (`min-height: calc(100vh - 125px)`, `flex: 1`, sans bordure).
- **Gestion du scroll** : le conteneur parent CICADA est calé sur la hauteur du viewport ; **le défilement s'effectue donc uniquement à l'intérieur de l'iframe**, ce qui évite les doubles scrollbars imbriquées.
- **Communication légère avec le parent (`postMessage` inter-origines)** : CICADA n'effectue pas de redimensionnement dynamique d'iframe (concevez le module pleine hauteur), mais `ModuleViewerComponent` écoute des messages strictement issus de l'**origine dédiée du module** (`CICADA_MODULES_ORIGIN`) **et** de l'iframe active (`event.source === iframe.contentWindow`). Côté module, ciblez systématiquement l'origine parente certifiée (`X-Cicada-Host-Origin`) et vérifiez `event.origin === hostOrigin && event.source === window.parent` à la réception :
  - `{ type: 'cicada:module:request-access', resourceId, resourceLabel }` : ouvre la modale native CICADA de demande d'accès à la ressource (cf. § 5.3) et répond `{ type: 'cicada:host:access-requested', moduleCode, resourceId }`.
  - `{ type: 'cicada:module:session-expired' }` : si un appel `./api/...` renvoie `401`, CICADA renouvelle le cookie `cicada_mod_session` en arrière-plan sans recharger l'iframe puis répond `{ type: 'cicada:host:session-refreshed', moduleCode }`.
  - `{ type: 'cicada:module:notify', message: '…', duration: 3500 }` : affiche une notification unifiée dans le snackbar CICADA (`message` 300 car. max ; `duration` entre 1500 et 8000 ms).
  - `{ type: 'cicada:module:navigate-requests' }` : redirige vers `/mes-demandes`.
  - `{ type: 'cicada:module:navigate-home' }` : redirige vers `/accueil`.
  - `{ type: 'cicada:module:navigate-admin-modules' }` : redirige vers `/administration/modules` (super administrateur uniquement).
  - `{ type: 'cicada:module:reload' }` : recharge la session et l'iframe du module.

### 6.2. Navigation interne, historique navigateur et rechargement (`F5`)
- **URL hôte fixe** : l'adresse affichée dans le navigateur reste `/modules/<code>`. Les appels internes `window.history.pushState()` dans l'iframe ne modifient pas l'URL de la page parente CICADA et peuvent créer des entrées d'historique surprenantes au clic sur *Précédent*.
- **Comportement sur `F5` / bouton « Recharger »** : rafraîchir la page (ou cliquer sur **Recharger** dans la barre supérieure CICADA) recharge systématiquement `/api/modules/proxy/<code>/?_r=<n>&color=<color>&name=<name>&icon=<icon>`, c'est-à-dire la racine `/` du module.
- **Recommandation** : privilégiez une navigation par onglets/vues internes ou par hash (`#...` avec `window.history.replaceState`), et sauvegardez si besoin le contexte courant (onglet actif, texte sélectionné, filtres) dans `sessionStorage` pour le restaurer après un `F5`.
- **Isolation du stockage navigateur (`sessionStorage` / `localStorage`)** : par défaut, tous les modules partagent l'origine unique `CICADA_MODULES_ORIGIN` (`https://modules.<domaine>`). **Préfixez systématiquement toutes vos clés** par votre code de module (ex. `mon_module:active_tab`, `mon_module:filters`) et n'y stockez **jamais** de secret ni l'origine hôte (`cicada_host_origin`). Pour une étanchéité navigateur totale entre modules tiers, l'administrateur d'instance peut configurer un gabarit par sous-domaine `CICADA_MODULES_ORIGIN=https://{code}.modules.<domaine>` (chaque `_` du code est converti en `-` dans le label DNS, ce qui nécessite un enregistrement DNS wildcard `*.modules.<domaine>` et un certificat TLS wildcard).

### 6.3. Sandbox iframe, chemins relatifs, modules ES, cartographie et Design System

- **Sandbox iframe strict** : CICADA applique `sandbox="allow-scripts allow-forms allow-same-origin allow-downloads"`.
  - Les formulaires et téléchargements (`<a download>`) fonctionnent.
  - **Interdit / bloqué silencieusement** :
    - `window.open()` (popups bloquées).
    - **`window.confirm()`, `window.alert()` et `window.prompt()`** : `allow-modals` est volontairement désactivé. Un appel à `confirm()` renvoie immédiatement `false` sans rien afficher (ce qui rend par exemple inopérant un bouton « Supprimer » protégé par `confirm()`). **Utilisez systématiquement des modales HTML internes et des toasts** (ex. `confirmDialog()` dans `frontend/src/app/shared/ui.js`).
- **Chemins strictement relatifs** : `./static/styles.css`, `./static/app/main.js`, `./static/assets/vendor/...` et `fetch('./api/...', { credentials: 'same-origin' })` (jamais de chemin commençant par `/`).
- **Types MIME explicites pour les modules ES (`<script type="module">`)** : les images minimales (`python:3.12-slim`) peuvent ne pas embarquer `/etc/mime.types`. Forcez explicitement `Content-Type: application/javascript; charset=utf-8` pour les `.js` (et `text/css; charset=utf-8` pour `.css`) côté serveur statique afin que le navigateur charge correctement les modules ES.
- **Fonds de carte & librairies (compatibilité CSP)** : embarquez Leaflet dans l'image Docker (`frontend/src/assets/vendor/`) plutôt qu'un CDN externe. La CSP stricte du proxy autorise uniquement les tuiles **IGN Géoplateforme** (`https://data.geopf.fr` : Plan IGN v2, Photographies aériennes) et **CARTO** (`https://*.basemaps.cartocdn.com` : CARTO Voyager, Positron). N'utilisez pas `tile.openstreetmap.org`, qui est **bloqué par la CSP** du proxy (et souvent rejeté en `403` dans une iframe).
- **Design System CICADA** : police `Nunito`, primaire `#025359`, accent `#B74D5D` (terra-cotta), fond `#F8F5F1` (beige), cartes `#FFFFFF`, texte `#343433` / secondaire `#746F6E`, contraste WCAG AA (texte noir `#343433` sur tous les tags pastel et fonds clairs).

---

## 7. Procédure : développer, installer, mettre à jour et distribuer un module

### 7.1. Développement et test en local

1. **Créer le dépôt du module** (en dehors du dépôt noyau CICADA, ex. `cicada-module-mon-module/`) en suivant l'arborescence de la section 2 et le `Dockerfile` de la section 3.3. Référence complète : `cicada-module-zonages-reglementaires` (PostgreSQL/PostGIS + carte IGN + pont lecture seule + modales HTML compatibles sandbox).
2. **Construire et vérifier l'image Docker localement** :
   ```bash
   cd cicada-module-mon-module
   docker build -t cicada-module-mon-module:latest .
   docker inspect --format '{{json .Config.Labels}}' cicada-module-mon-module:latest
   ```
3. **Installer et démarrer dans CICADA (mode développement, `DEBUG=True`)** :
   - Démarrez la stack (`docker compose up -d`).
   - Connectez-vous en super administrateur (`admin@test.fr`) et ouvrez **Administration › Accès modules** (`/administration/modules`).
   - Sélectionnez l'image détectée automatiquement (ou saisissez son nom puis cliquez sur **Inspecter l'image**), puis cliquez sur **Installer et démarrer**.
   - La tuile apparaît sur `/accueil` et ouvre `/modules/<code>`.
4. **Mettre à jour un module sans perte de données** :
   - Reconstruisez l'image (ou poussez une nouvelle version sur le registre).
   - Dans `/administration/modules`, cliquez sur **Mettre à jour** (`POST /api/modules/{id}/update-docker/`) : CICADA recrée le conteneur sur la nouvelle image **en conservant les données PostgreSQL (`mod_<code>`) et les accès utilisateurs déjà accordés**.
5. **Consulter les journaux** : bouton **Journaux** dans `/administration/modules` ou `docker logs -f cicada_mod_<code>`.

### 7.2. Publication pour la production (registre autorisé)

En production (`DEBUG=False`), CICADA et `cicada-module-agent` refusent les images locales non vérifiées : l'image doit provenir d'un préfixe déclaré dans `CICADA_ALLOWED_MODULE_REGISTRIES` (par défaut `ghcr.io/rnf-si/`). L'instance doit également configurer :

- `CICADA_MODULES_ORIGIN` (obligatoire en production, ex. `https://modules.<domaine>` ou gabarit wildcard `https://{code}.modules.<domaine>` via la surcouche Traefik `docker-compose.traefik-modules-wildcard.yml`, **sous-domaine même-site** du domaine principal afin que le cookie `SameSite=Lax` fonctionne dans l'iframe) ;
- `CICADA_MODULE_PROXY_TIMEOUT_S` (défaut `15` s), `CICADA_MODULE_PROXY_MAX_STREAM_S` (défaut `60` s), `CICADA_MODULE_MAX_CONCURRENT_REQUESTS` (défaut `8`) et `CICADA_MODULE_PROXY_SLOT_WAIT_S` (défaut `1.5` s) ;
- `CICADA_MODULE_STORAGE_WARN_MB` (défaut `512` Mo) et `CICADA_MODULE_MAX_STORAGE_MB` (défaut `0`, quota dur optionnel bloquant les écritures en `507`) ;
- `CICADA_MODULE_PG_TEMP_FILE_LIMIT` (`64MB`) et `CICADA_MODULE_PG_WORK_MEM` (`8MB`) ;
- le rôle PostgreSQL dédié configuré par `cicada-prepare-db` (`+cicada_modules`) si le module utilise `database="postgres"`, accompagné si besoin de la surcouche `docker-compose.module-db-relay.yml` (`CICADA_MODULE_DB_HOST=db`, `CICADA_MODULE_DB_PORT=5432`) pour conserver `Internal: true` même sur une base PostgreSQL externe.

Avant de pousser ou de charger une image en production, exécutez le script de pré-vérification automatisée fourni dans le dépôt CICADA :

```bash
python3 scripts/verifier-module.py ghcr.io/rnf-si/cicada-module-mon-module:0.2.0
```

Ce script contrôle les labels OCI, l'utilisateur non-root, l'absence de secrets codés en dur, démarre l'image dans un bac à sable durci identique à `cicada-module-agent` (tests `/health`, rejet sans `X-Cicada-Internal-Secret`, anti-fuite des jetons canaris dans les réponses/logs, protection `/_cicada/resources/*`) et exécute `trivy image` s'il est installé.

```bash
docker build -t ghcr.io/rnf-si/cicada-module-mon-module:0.2.0 .
docker push ghcr.io/rnf-si/cicada-module-mon-module:0.2.0
```

L'administrateur d'instance installe ou met ensuite à jour le module en indiquant cette référence d'image (avec téléchargement `pull`).

---

## 8. Checklist de validation avant livraison

- [ ] **Structure propre et cohérente avec CICADA** : `Dockerfile` + `README.md` à la racine, code séparé en `backend/` (`config/`, `apps/`, `manage.py`, `requirements.txt`, `tests/`) et `frontend/src/` (`app/{core,shared,features}/`, `assets/vendor/`).
- [ ] **Labels OCI complets** dans le `Dockerfile` (`code`, `name`, `description`, `version`, `icon`, `color`, `port`, et si besoin `requires_access`, `access_mode`, `database="postgres"`, `storage="volume"`, `memory`, `cpus`).
- [ ] **Sécurité conteneur** : exécuté en utilisateur **non-root** (`USER moduleuser`), compatible `ReadonlyRootfs` (`tmpfs` `/tmp`), `CapDrop ALL`, `no-new-privileges`, `PidsLimit 256`, réseau isolé sans accès Internet sortant, dimensionnement mémoire adapté (défaut `512M`, plafond admin `2048M`), aucun port publié sur l'hôte.
- [ ] **Sonde de santé** : route `GET /health` opérationnelle (`200 OK`, sans exiger `X-Cicada-Internal-Secret`) + directive `HEALTHCHECK`.
- [ ] **Assets & réseau front** : chemins strictement **relatifs** (`./api/...`, `./static/...`) avec `credentials: 'same-origin'`, types MIME explicites pour `.js`/`.css`, librairies embarquées (aucun CDN bloqué).
- [ ] **Compatibilité sandbox iframe & `postMessage`** : **aucun** appel à `window.confirm()`, `window.alert()`, `window.prompt()` ni `window.open()` ; confirmations gérées via modale HTML interne ; comportement propre sur `F5` ; origine parente certifiée lue depuis `X-Cicada-Host-Origin` (via `<meta>` ou `/api/context`, jamais `?host_origin=`) et vérification de `event.origin` + `event.source === window.parent`.
- [ ] **Cloisonnement données** : toutes les écritures dans `mod_<code>` ou `/module/data` (`storage="volume"`), aucune écriture vers les schémas noyau CICADA, aucune clé étrangère SQL vers les tables CICADA, aucun accès SQL au schéma `general`, `X-Cicada-Bridge-Token` et `X-Cicada-Internal-Secret` jamais exposés au navigateur.
- [ ] **Contrôle d'accès & canal interne (sécurité)** : aucune gestion d'accès locale ; vérification en temps constant de `X-Cicada-Internal-Secret` sur toutes les routes hors `/health` ; en mode `access_mode="module"` *(défaut)*, verrouillage assuré directement par le proxy CICADA ; en mode `access_mode="resource"`, lecture en direct *fail-closed* de `/api/modules/bridge/access/` (`requires_access`, `access_mode`, `has_module_wide_access`, `items`), filtrage serveur anti-IDOR sur toutes les routes (détails, écritures, exports, documents), endpoint interne `GET /_cicada/resources/<resource_id>` vérifiant `X-Cicada-Internal-Call: 1` et `X-Cicada-Internal-Secret`, et demandes déclenchées via `postMessage` (`cicada:module:request-access`).
- [ ] **Vérification automatisée** : `python3 scripts/verifier-module.py <image_ref>` passe sans erreur (`OK`).
- [ ] **SIG & PostGIS** : géométries validées et stockées en **EPSG:4326** avec index GIST, calculs lourds délégués à PostGIS, fonds de carte compatibles CSP (`data.geopf.fr` IGN / `*.basemaps.cartocdn.com` CARTO).
- [ ] **Qualité & accessibilité** : contrastes WCAG AA respectés, gestion propre des erreurs API dans l'interface, tests unitaires présents et verts.
