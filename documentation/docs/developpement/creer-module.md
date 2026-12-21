# Créer un module externe (Docker)

<p class="lead">À qui s'adresse ce guide ?</p>

Ce guide s'adresse aux **développeurs** et aux équipes techniques qui souhaitent **concevoir, empaqueter et intégrer un nouveau module externe** dans CICADA. Pour installer, démarrer ou gérer les accès d'un module déjà prêt, consultez [§ 6.4. Gérer les modules](../admin-instance/modules.md).

Un module externe CICADA est une **application web autonome empaquetée dans une image Docker**, écrite dans le **langage de votre choix** (Python, Node.js, Go, Rust, PHP, C++/WebAssembly…), dans un dépôt indépendant de celui de CICADA. Le noyau CICADA découvre ses métadonnées depuis les labels OCI de l'image, pilote son conteneur et l'intègre dans son interface sans aucune modification du code source de CICADA.

<p class="lead">Ce que vous devrez mettre en place pour créer un module conforme :</p>

<ul class="checklist" markdown>
- Structurer un dépôt indépendant avec un `Dockerfile` unique à la racine et les **labels OCI** `org.cicada.module.*` ;
- Respecter les **contraintes d'exécution** du conteneur (utilisateur non-root, écoute sur `0.0.0.0:$PORT`, route `GET /health`, aucun port hôte) ;
- Consommer le **contexte injecté par le proxy CICADA** (variables d'environnement, en-têtes `X-Cicada-*`) ;
- Stocker vos données dans votre **schéma PostgreSQL dédié** (`mod_<code>`) et/ou dans un **volume persistant** (`/module/data`), et lire le noyau via le **pont HTTP lecture seule** (`/api/modules/bridge/`) ;
- Choisir le mode de **contrôle d'accès** (`access_mode="module"` bloqué nativement par le proxy CICADA, ou `access_mode="resource"` avec `bridge/access/`, `/_cicada/resources/<id>` et `postMessage`) ;
- Concevoir une interface compatible avec l'**iframe sandboxée** de CICADA (chemins relatifs, pas de `alert`/`confirm`, communication `postMessage`) ;
- Construire, tester, installer et mettre à jour l'image sans perte de données.
</ul>

---

## 1. Architecture et garanties de sécurité

Lorsque l'utilisateur ouvre la tuile d'un module externe sur la page d'accueil (`/modules/<code>`), CICADA ouvre une **session proxy signée** puis affiche l'application du module dans une iframe pleine hauteur. Le navigateur ne communique **jamais** directement avec le conteneur du module.

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                         Navigateur utilisateur                          │
│   Hôte CICADA (cicada.domaine.fr/modules/<code>)                        │
│   └─► iframe isolée Cross-Origin (CICADA_MODULES_ORIGIN = modules...)   │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ Ticket 30s usage unique → Cookie HttpOnly
                                │ host-only + CSP + anti-CSRF Origin
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                     Noyau CICADA (conteneur cicada_web)                 │
│                                                                         │
│  1. Proxy inverse authentifié : /api/modules/proxy/<code>/<subpath>     │
│     • Exige l'hôte dédié CICADA_MODULES_ORIGIN (Same-Origin Policy)     │
│     • Liste blanche d'en-têtes + X-Cicada-Internal-Secret               │
│     • Injecte X-Cicada-User-* et X-Cicada-Bridge-Token (RO 5 min)       │
│     • Plafonne uploads (25 Mo), concurrence (8/mod) et flux (60 s)      │
│                                                                         │
│  2. Pont noyau lecture seule : /api/modules/bridge/<ressource>/         │
│     • Strictement GET / HEAD (aucune écriture possible)                 │
│     • Filtre automatiquement selon les droits de l'utilisateur          │
│                                                                         │
│  3. Pilotage Docker via cicada-module-agent cloisonné                   │
└───────────────┬─────────────────────────────────────▲───────────────────┘
                │ Réseau dédié cicada_mod_net_<code>  │ GET + X-Cicada-Bridge-Token
                │ (Internal: true, zéro Internet/ICC) │
                ▼                                     │
┌─────────────────────────────────────────────────────────────────────────┐
│              Conteneur du module (cicada_mod_<code>)                    │
│   512 Mo RAM / 1 vCPU · USER non-root · ReadonlyRootfs · CapDrop ALL    │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ Connexion PostgreSQL (cicada_mod_<code>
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

Quatre principes ne changent jamais :

1. **Aucune modification de CICADA** : le noyau découvre automatiquement votre module via ses labels Docker OCI.
2. **Noyau CICADA immuable** : un module ne peut **jamais** créer, modifier ni supprimer de données appartenant au noyau CICADA, ni par HTTP ni par SQL.
3. **Persistance des données** : les tables créées dans `mod_<code>` et les fichiers écrits dans le volume `/module/data` survivent aux redémarrages, aux mises à jour d'image et aux réinstallations.
4. **Isolation Docker en production** : le conteneur `cicada_web` ne monte pas `/var/run/docker.sock` ; il passe par l'agent cloisonné `cicada-module-agent`, qui limite strictement les actions aux conteneurs `cicada_mod_*` et aux registres autorisés.

---

## 2. Organiser son projet

Développez votre module dans **son propre dépôt Git**, séparé du dépôt CICADA (par exemple `cicada-module-mon-module/`). Pour faciliter la maintenance, conservez une séparation claire entre `backend/` et `frontend/`, avec un **`Dockerfile` unique à la racine** :

```text
cicada-module-mon-module/
├── Dockerfile                 # Image unique du module + labels OCI CICADA
├── .dockerignore              # Exclut .git, tests, caches, fichiers locaux
├── .gitignore
├── README.md                  # Rôle, architecture, build local, tests
├── backend/                   # Serveur HTTP (Python, Node.js, Go, Rust, C++…)
│   ├── config/                # Lecture des variables d'environnement
│   ├── core/                  # Client pont CICADA, connexion PG, schéma SQL, accès
│   ├── <domaine>/             # Routes métier (/health, /_cicada/resources/*, /api/*)
│   └── tests/                 # Tests automatisés du module
└── frontend/                  # Interface web servie par le backend (HTML/JS, Angular, Vue, Wasm…)
    └── src/
        ├── index.html         # Point d'entrée (chemins strictement relatifs)
        ├── styles.css         # Styles alignés sur la charte CICADA
        └── assets/vendor/     # Librairies embarquées localement (aucun CDN)
```

!!! tip "Choix de la pile technique"
    Le contrat CICADA repose uniquement sur HTTP, JSON, Docker et PostgreSQL : vous êtes libre de la technologie utilisée (serveur Python léger + Angular, Node.js/Express, Go, Rust, binaire C++20 + WebAssembly en build multi-étapes…). Si votre front-end nécessite une compilation (Angular, React, TypeScript, WebAssembly), utilisez un **`Dockerfile` multi-étapes** afin que l'image finale reste légère et ne contienne pas les outils de build.

---

## 3. Construire le `Dockerfile` et déclarer les labels OCI

### Les labels OCI reconnus par CICADA

CICADA détecte automatiquement les images portant le label `org.cicada.module.code` et préremplit le formulaire d'installation dans *Administration › Accès modules* à partir de ces métadonnées :

| Label OCI | Requis | Format / Valeurs acceptées | Rôle dans CICADA |
|-----------|--------|----------------------------|------------------|
| `org.cicada.module.code` | **Oui** | `^[a-z][a-z0-9_-]{1,49}$` | Identifiant unique du module : route `/modules/<code>`, conteneur `cicada_mod_<code>`, schéma `mod_<code>`, volume `cicada_mod_data_<code>`. |
| `org.cicada.module.name` | Recommandé | Texte (100 car. max) | Libellé affiché sur la tuile d'accueil et dans l'administration. |
| `org.cicada.module.description` | Recommandé | Texte court | Description affichée sur la tuile et dans la liste des modules. |
| `org.cicada.module.version` | Recommandé | SemVer (ex. `0.2.0`, 50 car. max) | Badge de version affiché dans l'interface (défaut `0.1.0`). |
| `org.cicada.module.icon` | Optionnel | `^fi-rr-[a-z0-9-]+$` (Uicons 2.6.0) | Icône de la tuile sur l'accueil (défaut `fi-rr-box`). |
| `org.cicada.module.color` | Optionnel | `primary`, `terra-cotta`, `salmon`, `yellow` | Couleur de la tuile d'accueil (défaut `primary`). |
| `org.cicada.module.port` | Optionnel | Entier `1` à `65535` | Port HTTP interne écouté par le module (défaut `8080`, ou premier port `EXPOSE`). |
| `org.cicada.module.requires_access` | Optionnel | `true` / `false` | Active par défaut le mode « Accès sur demande » à l'installation (défaut `false`). |
| `org.cicada.module.access_mode` | Optionnel | `module` / `resource` | Mode de contrôle d'accès lorsque `requires_access=true` : **`module`** *(défaut sécurisé)* bloque le conteneur côté proxy CICADA tant que l'accès global n'est pas approuvé ; **`resource`** ouvre l'iframe et délègue le filtrage fin au module via `/bridge/access/` et `/_cicada/resources/<id>`. |
| `org.cicada.module.database` | Optionnel | `postgres` ou omis | Si `postgres`, CICADA provisionne automatiquement le rôle `cicada_mod_<code>` et le schéma `mod_<code>` au démarrage. |
| `org.cicada.module.storage` | Optionnel | `volume` ou omis | Si `volume`, CICADA monte le volume Docker nommé `cicada_mod_data_<code>` sur `/module/data`. |
| `org.cicada.module.memory` | Optionnel | `256M`, `512M`, `1G`… (entier ou `M`/`G`) | Mémoire RAM demandée (défaut `512M`, bornée entre `128M` et `CICADA_MODULE_MAX_MEMORY_MB` = `2048M`). |
| `org.cicada.module.cpus` | Optionnel | Décimal (ex. `0.5`, `1.0`, `2.0`) | Limite vCPU demandée (défaut `1.0`, bornée entre `0.25` et `CICADA_MODULE_MAX_CPUS` = `2.0`). |

### Contraintes d'exécution imposées au conteneur

Au démarrage de votre module, CICADA (ou `cicada-module-agent`) applique automatiquement des règles de durcissement que votre image doit supporter :

- **Réseau interne dédié par module** : le conteneur est attaché à son propre réseau isolé `cicada_mod_net_<code>` (`Internal: true`, sans accès Internet sortant ni visibilité sur les autres modules ou `redis`), sans aucun port publié sur l'hôte. Votre serveur HTTP doit écouter sur `0.0.0.0:$PORT` (et non `127.0.0.1`).
- **Utilisateur non-root obligatoire** : créez un utilisateur dédié dans le `Dockerfile` (`USER moduleuser`) et donnez-lui les droits sur son répertoire de travail (`/module`, `/module/data`). `cicada-module-agent` refuse toute image tournant en `root` (`uid=0`).
- **Durcissement noyau** : `Privileged: False`, `ReadonlyRootfs: True` (racine en lecture seule, `/tmp` en `tmpfs` `64m` `noexec,nosuid,nodev`), `CapDrop: ['ALL']`, `SecurityOpt: ['no-new-privileges:true']`, `PidsLimit: 256`, `RestartPolicy: unless-stopped`, rotation des journaux Docker bornée (`10 Mo × 5 fichiers`), aucun montage de répertoire hôte (`Binds`).
- **Ressources plafonnées** : par défaut `512 Mo` RAM et `1,0 vCPU`. Un module gourmand (traitements SIG, exports PDF/Excel) peut demander davantage via `org.cicada.module.memory` et `org.cicada.module.cpus`, toujours plafonné par les limites de l'administrateur d'instance (`CICADA_MODULE_MAX_MEMORY_MB` et `CICADA_MODULE_MAX_CPUS`).
- **Taille maximale des requêtes** : le proxy CICADA borne les corps `POST` / `PUT` / `PATCH` à la **limite d'upload de l'instance** (`SiteConfiguration.taille_max_document_mo`, **20 Mo** par défaut, réglable entre 1 et 1024 Mo dans *Administration > Paramètres*, surchargeable via `CICADA_MODULE_MAX_UPLOAD_MB`, erreur `413` au-delà). La limite active est transmise au conteneur via l'en-tête `X-Cicada-Max-Upload-MB` et exposée dans `GET .../me/` (`max_upload_mb`).
- **Sonde de santé (`HEALTHCHECK`)** : exposez une route `GET /health` renvoyant `200 OK` (ex. `{"status": "ok"}`) et déclarez un `HEALTHCHECK` dans le `Dockerfile`.

### Exemple de `Dockerfile` conforme

```dockerfile
FROM python:3.12-slim

# Métadonnées OCI détectées automatiquement par CICADA
LABEL org.cicada.module.code="mon_module"
LABEL org.cicada.module.name="Mon module métier"
LABEL org.cicada.module.description="Description courte affichée sur la tuile d'accueil."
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

## 4. Variables d'environnement et en-têtes HTTP injectés

### Variables d'environnement au démarrage du conteneur

CICADA injecte automatiquement les variables suivantes lors de la création du conteneur :

| Variable | Quand elle est présente | Exemple / Rôle |
|----------|-------------------------|----------------|
| `CICADA_MODULE_CODE` | Toujours | `mon_module` — identifiant du module. |
| `CICADA_BASE_PATH` | Toujours | `/api/modules/proxy/mon_module/` — préfixe public du proxy. |
| `CICADA_CORE_API_URL` | Toujours | `http://web:8000/api/modules/bridge/` — URL interne du pont lecture seule. |
| `CICADA_INTERNAL_SECRET` | Toujours | Secret HMAC 256 bits propre au module vérifié via l'en-tête `X-Cicada-Internal-Secret`. |
| `PORT` | Toujours | `8080` — port HTTP interne sur lequel écouter. |
| `MODULE_DB_HOST`, `MODULE_DB_PORT`, `MODULE_DB_NAME` | Si `database="postgres"` | Paramètres de connexion à la base CICADA (`db`, `5432`, `cicada`). |
| `MODULE_DB_USER`, `MODULE_DB_PASSWORD` | Si `database="postgres"` | Rôle cloisonné `cicada_mod_<code>` et mot de passe HMAC 160 bits dérivé automatiquement. |
| `MODULE_DB_SCHEMA` | Si `database="postgres"` | `mod_<code>` (`search_path` déjà configuré sur `mod_<code>, public`). |
| `DATABASE_URL` | Si `database="postgres"` | Chaîne de connexion PostgreSQL complète (`postgresql://...`). |

### En-têtes HTTP transmis à chaque requête par le proxy

Avant de relayer une requête vers votre conteneur, le proxy inverse vérifie le cookie de session signé (`cicada_mod_session`, `HttpOnly`, valable 1 h avec **renouvellement glissant automatique** à mi-vie) puis ajoute les en-têtes suivants :

| En-tête reçu par le module | Contenu |
|----------------------------|---------|
| `X-Cicada-Module-Code` | Code du module (`mon_module`). |
| `X-Cicada-Base-Path` | Préfixe public avec barre finale (`/api/modules/proxy/mon_module/`). |
| `X-Forwarded-Prefix` | Préfixe public sans barre finale (`/api/modules/proxy/mon_module`). |
| `X-Cicada-User-Id` | Identifiant numérique (`id_role`) de l'utilisateur authentifié. |
| `X-Cicada-User-Name` | Nom complet (ou e-mail) de l'utilisateur authentifié (150 car. max). |
| `X-Cicada-Host-Origin` | Origine parente CICADA **certifiée côté serveur** (ex. `https://cicada.domaine.fr`). À injecter côté backend dans le HTML (`<meta name="cicada-host-origin" content="…">`) ou `/api/context` afin de cibler `postMessage` sans jamais se fier à un paramètre d'URL. |
| `X-Cicada-Internal-Secret` | Secret HMAC 256 bits correspondant à `CICADA_INTERNAL_SECRET` : authentifie que la requête provient bien de `cicada_web` (à vérifier en temps constant hors `GET /health`). |
| `X-Cicada-Bridge-Token` | **Jeton signé éphémère (valable 5 min)** permettant au backend du module d'interroger le pont lecture seule `/api/modules/bridge/` pour le compte de cet utilisateur. |

Le proxy utilise une **liste blanche stricte** d'en-têtes entrants (aucun en-tête `X-Cicada-*` client n'est jamais relayé), vérifie `Origin` / `Sec-Fetch-Site` contre le CSRF sur `POST`/`PUT`/`PATCH`/`DELETE`, applique une `Content-Security-Policy` stricte (`default-src 'self'`, `script-src 'self' 'wasm-unsafe-eval'`, `style-src 'self' 'unsafe-inline'`, `img-src 'self' data: blob: https://data.geopf.fr https://*.basemaps.cartocdn.com`, `connect-src 'self' https://data.geopf.fr https://*.basemaps.cartocdn.com`, `object-src 'none'`, `base-uri 'self'`, `frame-ancestors <origine CICADA>`) et relaie `Content-Type`, `Accept`, `Accept-Language`, `If-None-Match`, `If-Modified-Since` et `Range` (cache `304` et streaming). Les redirections relatives (`Location: /chemin` sur `301`/`302`/`303`/`307`/`308`) sont réécrites sous `/api/modules/proxy/<code>/chemin`. Les **WebSockets (`Upgrade`) ne sont pas supportés**.

!!! warning "Ne jamais exposer `X-Cicada-Bridge-Token` ni `X-Cicada-Internal-Secret` au navigateur"
    Ces jetons sont strictement réservés aux échanges **serveur à serveur** entre `cicada_web` et votre conteneur. Ne les renvoyez jamais dans une réponse JSON ou HTML. Par sécurité, le proxy CICADA supprime aussi automatiquement des réponses sortantes les en-têtes `Set-Cookie`, `X-Frame-Options`, `X-User-*`, `X-Cicada-Bridge-Token`, `X-Cicada-Internal-Secret`, `Content-Security-Policy` et les en-têtes CORS.

---

## 5. Stocker ses données et lire les données de CICADA

### Base de données PostgreSQL / PostGIS (`database="postgres"`)

Dès que votre image déclare `LABEL org.cicada.module.database="postgres"`, CICADA provisionne automatiquement un rôle et un schéma dédiés dans la base PostgreSQL/PostGIS de l'instance :

| Ressource PostgreSQL | Droits accordés au rôle `cicada_mod_<code>` (`CONNECTION LIMIT 10`, `statement_timeout = '20s'`, `temp_file_limit = '64MB'`, `work_mem = '8MB'`) |
|----------------------|---------------------------------------------|
| Schéma `mod_<code>` | **Propriétaire complet (`ALL`)** : `CREATE TABLE`, index `GIST`, `INSERT`, `UPDATE`, `DELETE`, `ALTER`, `DROP`. |
| Schéma `public` | `USAGE` uniquement (fonctions PostGIS) et `SELECT` sur `public.spatial_ref_sys`. `CREATE` est révoqué. |
| `ref_nomenclatures`, `ref_geo`, `taxonomie`, `ref_habitats`, `ref_inpg`, `ref_campanule` | **Lecture seule stricte (`USAGE` + `SELECT`)**. Toute écriture échoue (`InsufficientPrivilege`). |
| `referentiels.t_espace_protege`, `referentiels.cor_ep_og` | **Lecture seule (`SELECT`)** (`cor_redacteur_site` interdit). |
| `utilisateurs.bib_organismes` | **Lecture seule (`SELECT`)**. |
| `general` (plans, opérations, budgets), `utilisateurs.t_roles` | **Strictement interdit** (passez par `/api/modules/bridge/plans/` filtré par utilisateur). |
| Schémas des autres modules (`mod_autre`) | **Interdit** (et rôle verrouillé `NOLOGIN` à la désinstallation). |

Bonnes pratiques à respecter pour votre base :

- **Initialisation idempotente** : appliquez votre script DDL au démarrage (`CREATE TABLE IF NOT EXISTS ...`) ou utilisez un outil de migrations propre au module (Alembic, Django migrations, Flyway…).
- **Pas de clé étrangère SQL vers le noyau** : le privilège `REFERENCES` est volontairement révoqué sur les schémas CICADA pour ne jamais bloquer les migrations ou suppressions de l'application principale. Stockez des clés logiques (`id_site INTEGER`, `uuid_plan UUID`, `id_organisme INTEGER`).
- **Données géographiques (SIG / PostGIS)** : stockez les géométries en **EPSG:4326** (`geometry(Geometry, 4326)`) avec un index **GIST**, validez les bornes WGS84 (`±180° / ±90°`) et déléguez les calculs lourds à PostGIS (`ST_Area(geom::geography)`, `ST_Intersects`, `ST_SimplifyPreserveTopology`, filtrage par emprise `geom && ST_MakeEnvelope(...)`) plutôt qu'à la RAM du conteneur.

### Stockage persistant de fichiers (`storage="volume"`)

Si votre module doit stocker des fichiers (pièces jointes, caches générés, exports), déclarez `LABEL org.cicada.module.storage="volume"`. CICADA monte alors automatiquement un volume Docker nommé dédié (`cicada_mod_data_<code>`) sur `/module/data`. Ce volume survit aux redémarrages et aux mises à jour de l'image. Si ce label est omis, le système de fichiers racine étant en lecture seule (`ReadonlyRootfs`), seul un `tmpfs` éphémère de `16 Mo` (`noexec,nosuid,nodev`) est monté sur `/module/data`.

### Pont HTTP lecture seule (`/api/modules/bridge/`)

Pour lire les données métier de CICADA **en respectant automatiquement le périmètre de droits de l'utilisateur connecté** et sans dépendre de la structure SQL interne du noyau, appelez `CICADA_CORE_API_URL` depuis le backend de votre module en transmettant l'en-tête `X-Cicada-Bridge-Token`.

- Seules les méthodes `GET` et `HEAD` sont autorisées (toute autre méthode renvoie `405 Method Not Allowed`).
- Chaque réponse inclut l'en-tête `X-Cicada-Bridge-Version: 1`.
- Les listes supportent la pagination optionnelle `?limit=<1..500>&offset=<0..>` et retournent `count` et `total`.

| Endpoint (`GET` uniquement) | Paramètres optionnels | Données retournées | Filtrage appliqué par CICADA |
|-----------------------------|-----------------------|--------------------|------------------------------|
| `GET .../me/` | — | Identité, niveau de rôle (`role_level`), organisme de l'utilisateur courant et limite d'upload active (`max_upload_mb`). | Compte actif. |
| `GET .../access/` | — | État en direct de `requires_access`, `access_mode` (`module` / `resource`), `is_super_admin`, `has_module_wide_access`, et liste `items` des demandes `module_access` de l'utilisateur pour ce module (`resource_id`, `resource_label`, `status`, `justification`, `comment`, `created_at`, `validated_at`). | Compte actif, limité au module courant. |
| `GET .../sites/` | `?geom=0`, `?id_site=1,2`, `?search=…`, `?limit=&offset=` | Sites actifs (`id_site`, `slug`, `nom_site`, `type_site`, `id_inpn`, `id_local`, `surf_off`, `marin`, `outre_mer`, `organismes`, `geom` et `geom_pt` en GeoJSON EPSG:4326). | Sites accessibles à l'utilisateur (`accessible_site_ids()`). |
| `GET .../plans/` | `?id_pg=1,2`, `?id_site=1`, `?statut=…`, `?search=…`, `?limit=&offset=` | Plans de gestion (`id_pg`, `uuid_plan`, `nom`, `slug`, `statut`, `annee_debut`, `annee_fin`, `rang`, `site_ids`) — sans budgets ni données sensibles. | Plans accessibles à l'utilisateur (`scope_by_plan()`). |
| `GET .../organismes/` | `?search=…`, `?limit=&offset=` | Organismes gestionnaires (`id_organisme`, `nom_organisme`, `ville_organisme`, `type_organisme`). | Utilisateur authentifié. |
| `GET .../nomenclatures/` | `?type=…`, `?prefix=…`, `?search=…`, `?limit=&offset=` | Nomenclatures actives (`id_nomenclature`, `cd_nomenclature`, `mnemonique`, `label`, `definition`, `hierarchy`, `type_mnemonique`, `type_label`). Alias reconnus pour `type` : `TYPE_SITE`, `TYPE_EVALUATION`, `TYPE_REDACTEUR`, `TYPE_DOCUMENT_PLAN`. | Utilisateur authentifié. |

---

## 6. Implémenter le contrôle d'accès (global ou par ressource)

CICADA propose deux modes de contrôle d'accès configurés par `org.cicada.module.access_mode` (et modifiables à l'installation) lorsque `requires_access=true` :

- **Mode `module` *(défaut sécurisé — recommandé pour les modules « tout ou rien »)*** : le proxy CICADA **bloque l'ouverture du conteneur (`403`)** tant que l'utilisateur n'a pas un accès global approuvé (et la tuile reste masquée sur l'accueil). L'utilisateur soumet sa demande depuis la page du module ou *Mes demandes*, sans que le développeur n'ait besoin d'implémenter `/_cicada/resources/*`.
- **Mode `resource` *(accès granulaire par objet)*** : la tuile reste visible sur l'accueil et le proxy autorise l'ouverture de l'iframe dès que le compte est actif ; le contrôle porte sur les ressources métier **à l'intérieur du module** (textes réglementaires, projets, jeux de données, couches SIG…).

En mode `resource`, CICADA et le module fonctionnent selon un **modèle coopératif** :

| Responsabilité | Noyau CICADA | Développeur du module |
|----------------|--------------|-----------------------|
| Authentification & session proxy | Géré automatiquement (`cicada_mod_session`, `X-Cicada-*`). | Consomme les en-têtes injectés. |
| Mode *Ouvert à tous* ↔ *Accès sur demande* | Configuré par le super administrateur. | Lit l'état en direct via `/bridge/access/`. |
| Circuit de demandes, notifications, validations et révocation | Géré nativement (*Mes demandes*, *Administration › Validations*). | Ouvre la modale CICADA via `postMessage`. |
| Définition et certification des ressources | Appelle `GET /_cicada/resources/<resource_id>`. | Expose `/_cicada/resources/<resource_id>`. |
| Filtrage réel des données | Expose `/bridge/access/` comme source de vérité. | **Implémente le filtrage serveur anti-IDOR.** |

!!! warning "Point de sécurité indispensable"
    Si votre module n'interroge pas `GET /api/modules/bridge/access/` et ne filtre pas ses réponses côté serveur, **toutes ses données resteront accessibles même lorsque l'administrateur d'instance active le mode « Accès sur demande »**.

### Les quatre règles à implémenter

1. **Aucune gestion locale des demandes d'accès** : ne créez pas votre propre table de demandes ni d'écran d'administration des accès. Toutes les demandes passent par le circuit natif CICADA (*Mes demandes* côté utilisateur, *Administration › Validations* et *Administration › Accès modules* côté super administrateur).
2. **Lecture en direct et *fail-closed* de `/api/modules/bridge/access/`** :
   - Interrogez `GET ${CICADA_CORE_API_URL}access/` **sans cache long** pour qu'une validation, une révocation ou un changement de mode prenne effet quasi immédiatement. Pour absorber les rafales d'appels parallèles au chargement d'une page (cartes, couches SIG, tableaux de bord), un **micro-cache mémoire de 5 secondes** par jeton (`X-Cicada-Bridge-Token`, uniquement pour les réponses valides `available == true`) est toléré côté module, en complément du micro-cache de 5 s déjà géré côté Django (invalidé instantanément à chaque validation ou révocation).
   - Si `requires_access == false` ou `has_module_wide_access == true` (super administrateur ou accès global accordé au module), toutes les ressources sont consultables.
   - Sinon (`requires_access == true`), n'autorisez une ressource `resource_id` que si l'utilisateur dispose d'une entrée `status == "approved"` pour ce `resource_id` dans `items`, ou d'un droit métier propre au module (par exemple créateur de la ressource, ou administrateur d'organisme sur les sites de son organisme vérifiés via `/bridge/me/` et `/bridge/sites/`).
   - **Principe *fail-closed*** : si le pont est injoignable ou renvoie une erreur, considérez `requires_access = true` et refusez l'accès (`403`) — n'ouvrez jamais par défaut.
   - **Protection anti-IDOR** : appliquez le contrôle sur les listes **et** sur chaque route de détail (`GET /<id>`), de modification (`POST`/`PUT`/`PATCH`/`DELETE`), d'export (CSV/JSON/GeoJSON/PDF) et de téléchargement de fichier.
3. **Endpoint interne de certification `GET /_cicada/resources/<resource_id>`** :
   - Lorsqu'un utilisateur demande l'accès à une ressource, CICADA valide le format de `resource_id` (`^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,119}$`, sans `..`), plafonne à **20 demandes en attente** par utilisateur et par module, puis appelle directement le conteneur sur le réseau interne :
     ```http
     GET /_cicada/resources/<resource_id>
     X-Cicada-Internal-Call: 1
     X-Cicada-Internal-Secret: <CICADA_INTERNAL_SECRET>
     X-Cicada-Module-Code: <code>
     X-Cicada-User-Id: <id_role>
     ```
   - Le préfixe `/_cicada/` est **bloqué (`403`)** par le proxy public : aucun navigateur ne peut l'appeler. Par défense en profondeur, vérifiez aussi `X-Cicada-Internal-Call == "1"` et `X-Cicada-Internal-Secret == CICADA_INTERNAL_SECRET` en temps constant dans votre module (sinon renvoyez `403`).
   - Retournez `200 OK` avec un JSON contenant le libellé officiel (ou `404` si la ressource n'existe pas, ou `"requestable": false` si elle ne peut pas être demandée) :
     ```json
     {
       "resource_id": "texte:42",
       "label": "Décret RNN de Camargue",
       "requestable": true
     }
     ```
   - CICADA ignore tout libellé envoyé par le navigateur et enregistre uniquement le `label` certifié par cet endpoint.
4. **Déclenchement de la modale CICADA côté front-end (inter-origines)** :
   - L'iframe étant servie sur une **origine dédiée** (`CICADA_MODULES_ORIGIN`), CICADA transmet son origine parente certifiée dans l'en-tête HTTP serveur **`X-Cicada-Host-Origin`** (et **jamais** dans un paramètre d'URL falsifiable). Injectez-la côté backend dans `<meta name="cicada-host-origin" content="…" />` (et/ou dans `GET /api/context`), puis utilisez-la comme `targetOrigin` et pour vérifier **`event.origin` ainsi que `event.source === window.parent`** à la réception :
     ```javascript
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
       {
         type: 'cicada:module:request-access',
         resourceId: 'texte:42',
         resourceLabel: 'Décret RNN de Camargue',
       },
       hostOrigin
     );

     window.addEventListener('message', (event) => {
       if (event.source !== window.parent || event.origin !== hostOrigin) return;
       if (event.data?.type === 'cicada:host:access-requested') {
         // Rafraîchir l'affichage du module
       }
     });
     ```
   - Quand l'utilisateur valide la modale, CICADA renvoie `{ type: 'cicada:host:access-requested', moduleCode, resourceId }` à votre iframe afin que vous rafraîchissiez l'état affiché (ex. badge *« Demande en attente »*).

!!! tip "Module « tout ou rien » (sans ressources individuelles)"
    Si votre module ne gère pas de droits fins par objet, conservez le mode par défaut **`LABEL org.cicada.module.access_mode="module"`** avec `requires_access="true"` : le proxy CICADA bloque lui-même l'accès en `403` tant que l'administrateur n'a pas validé la demande globale de l'utilisateur, sans que vous ayez besoin d'implémenter `/_cicada/resources/*` ni d'écran verrouillé côté module.

---

## 7. Intégrer l'interface dans l'iframe CICADA

### Sandbox strict et pièges courants

CICADA affiche votre module dans une iframe pleine hauteur (`min-height: calc(100vh - 125px)`) avec l'attribut :

```html
sandbox="allow-scripts allow-forms allow-same-origin allow-downloads"
```

À retenir absolument lors du développement front-end :

- **Popups et boîtes de dialogue natives interdites** : `window.open()`, **`window.confirm()`, `window.alert()` et `window.prompt()`** sont bloqués silencieusement (`allow-modals` est volontairement désactivé). En particulier, `confirm()` retourne immédiatement `false` sans rien afficher. Remplacez-les systématiquement par des **modales HTML internes** et des notifications (ou le message `cicada:module:notify` ci-dessous).
- **Chemins strictement relatifs** : votre module est servi sous `/api/modules/proxy/<code>/`. Utilisez toujours `./static/styles.css`, `./static/app.js` et `fetch('./api/...', { credentials: 'same-origin' })` — jamais de chemin commençant par `/`.
- **Types MIME explicites** : sur les images minimales (ex. `python:3.12-slim` sans `/etc/mime.types`), forcez `Content-Type: application/javascript; charset=utf-8` pour les fichiers `.js` et `text/css; charset=utf-8` pour les `.css`, sinon les modules ES (`<script type="module">`) seront rejetés par le navigateur.
- **Navigation et touche `F5`** : l'URL visible dans le navigateur reste `/modules/<code>`. Un rechargement (`F5`) recharge la racine `/` du module (avec les paramètres `?_r=<n>&color=<color>&name=<name>&icon=<icon>`). Privilégiez une navigation par onglets internes ou par hash (`#...` avec `window.history.replaceState`), et sauvegardez si besoin le contexte actif dans `sessionStorage`.
- **Clés `sessionStorage` / `localStorage` préfixées** : par défaut, tous les modules partagent l'origine dédiée `CICADA_MODULES_ORIGIN` (`https://modules.<domaine>`). Préfixez systématiquement toutes vos clés par votre code de module (ex. `mon_module:active_tab`) et n'y stockez jamais de secret ni l'origine hôte. Pour une étanchéité navigateur totale entre modules tiers, l'instance peut activer le gabarit par sous-domaine `CICADA_MODULES_ORIGIN=https://{code}.modules.<domaine>` (nécessite un DNS wildcard `*.modules.<domaine>` et un certificat TLS wildcard).
- **Scroll** : concevez votre interface pour défiler à l'intérieur de l'iframe (ne tentez pas de redimensionner la hauteur de l'iframe parente).

### Communication entre l'iframe et CICADA (`postMessage`)

CICADA vérifie strictement que chaque message provient de l'**origine dédiée du module** (`CICADA_MODULES_ORIGIN`) et de l'iframe active (`event.source === iframe.contentWindow`). Côté module, utilisez systématiquement l'origine parente certifiée par **`X-Cicada-Host-Origin`** (et jamais `window.location.origin` ni un paramètre d'URL) comme `targetOrigin`, et vérifiez `event.origin === hostOrigin && event.source === window.parent` à la réception. Voici les messages reconnus :

| Message envoyé par le module (`window.parent.postMessage`) | Effet dans CICADA | Réponse envoyée à l'iframe |
|------------------------------------------------------------|-------------------|----------------------------|
| `{ type: 'cicada:module:request-access', resourceId, resourceLabel }` | Ouvre la modale native CICADA de demande d'accès à la ressource. | `{ type: 'cicada:host:access-requested', moduleCode, resourceId }` (si soumise). |
| `{ type: 'cicada:module:session-expired' }` | Renouvelle en arrière-plan le cookie `cicada_mod_session` (utile si un `fetch('./api/...')` renvoie `401`). | `{ type: 'cicada:host:session-refreshed', moduleCode }`. |
| `{ type: 'cicada:module:notify', message, duration }` | Affiche une notification dans le snackbar CICADA (`message` 300 car. max ; `duration` entre 1500 et 8000 ms, défaut 3500 ms). | — |
| `{ type: 'cicada:module:navigate-requests' }` | Redirige l'utilisateur vers `/mes-demandes`. | — |
| `{ type: 'cicada:module:navigate-home' }` | Redirige l'utilisateur vers la page d'accueil `/accueil`. | — |
| `{ type: 'cicada:module:navigate-admin-modules' }` | Redirige vers `/administration/modules` (super administrateur uniquement). | — |
| `{ type: 'cicada:module:reload' }` | Recharge la session et l'iframe du module. | — |

### Cartographie et charte graphique

- **Librairies embarquées** : embarquez Leaflet (et vos autres bibliothèques front-end) directement dans l'image Docker plutôt que de dépendre d'un CDN externe.
- **Fonds de carte compatibles CSP & iframe** : la CSP du proxy autorise uniquement les tuiles **IGN Géoplateforme** (`https://data.geopf.fr` : Plan IGN v2, Photographies aériennes) et **CARTO** (`https://*.basemaps.cartocdn.com` : CARTO Voyager, Positron). N'utilisez pas `tile.openstreetmap.org`, qui est **bloqué par la CSP** du proxy (et souvent rejeté en `403` dans une iframe).
- **Charte CICADA** : police `Nunito`, couleur primaire `#025359`, accent terra-cotta `#B74D5D`, fond beige `#F8F5F1`, cartes `#FFFFFF`, texte `#343433` / secondaire `#746F6E`, contrastes WCAG AA. L'iframe reçoit également la couleur configurée pour la tuile dans le paramètre d'URL `?color=…`.

---

## 8. Construire, installer, tester et mettre à jour un module

### 1. Construire et vérifier l'image localement

Depuis le répertoire de votre module :

```bash
docker build -t cicada-module-mon-module:0.1.0 .
docker inspect --format '{{json .Config.Labels}}' cicada-module-mon-module:0.1.0
```

Vérifiez que tous vos labels `org.cicada.module.*` apparaissent bien, notamment `org.cicada.module.code`.

### 2. Installer dans CICADA

1. Connectez-vous en **super administrateur** et ouvrez **Administration › Accès modules** (`/administration/modules`).
2. Ouvrez l'onglet **Installer un module** :
   - **En développement local** : choisissez **Image locale**, cliquez sur **Utiliser** face à votre image détectée (ou saisissez son nom puis cliquez sur **Inspecter l'image**), puis cliquez sur **Installer le module**.
   - **Depuis le catalogue officiel** : dans l'onglet **Catalogue officiel** (actif par défaut), cliquez directement sur **Télécharger et installer**.
3. Le conteneur `cicada_mod_<code>` démarre et la tuile apparaît immédiatement sur la page d'accueil.

### 3. Consulter les journaux et diagnostiquer

- Depuis le tableau **Modules installés**, cliquez sur **Journaux** pour afficher les dernières lignes de sortie standard/erreur du conteneur (jusqu'à 500 lignes).
- Depuis le serveur hôte : `docker logs -f cicada_mod_<code>`.

### 4. Mettre à jour un module sans perte de données

1. Reconstruisez votre image (ou poussez une nouvelle version sur le registre autorisé).
2. Dans **Administration › Accès modules**, onglet **Modules installés**, cliquez sur **Mettre à jour** sur la ligne du module.

CICADA recrée le conteneur avec la nouvelle image tout en **conservant intégralement** le schéma PostgreSQL `mod_<code>`, le volume Docker `/module/data` et tous les accès utilisateurs déjà accordés.

---

## 9. Publier au catalogue et préparer la mise en production

En environnement de production (`DEBUG=False` et `ALLOW_LOCAL_IMAGES=false` sur `cicada-module-agent`), les images locales non vérifiées sont **refusées** : l'image doit être publiée sur un registre autorisé (`CICADA_ALLOWED_MODULE_REGISTRIES`, par défaut `ghcr.io/rnf-si/`, complétable par les super administrateurs via **Organisations autorisées** sauf si `CICADA_LOCK_MODULE_REGISTRIES=true`).

```bash
docker build -t ghcr.io/rnf-si/cicada-module-mon-module:0.1.0 .
docker push ghcr.io/rnf-si/cicada-module-mon-module:0.1.0
```

### Référencer le module dans le catalogue officiel CICADA

Le catalogue public est publié sur [rnf-si.github.io/cicada-catalogue-modules](https://rnf-si.github.io/cicada-catalogue-modules/) (et son index `catalog.json` est consommé directement par l'onglet **Catalogue officiel** de CICADA) :

1. Publiez votre dépôt GitHub et son package GHCR en visibilité **Public**.
2. Créez une **GitHub Release** contenant l'archive hors-ligne `.tar.gz` (`docker save … | gzip -9`) et son empreinte `.sha256`.
3. Soumettez votre module via le [formulaire « Proposer un module »](https://github.com/RNF-SI/cicada-catalogue-modules/issues/new?template=proposer-module.yml). Une fois validé dans `registry.json`, les nouvelles releases sont synchronisées automatiquement chaque jour à 05:00 UTC (ou sur lancement manuel du workflow GitHub Pages du catalogue).
4. *(Optionnel — mise à jour immédiate du catalogue à chaque release)* : pour les modules officiels disposant du secret d'organisation ou de dépôt **`CATALOG_DISPATCH_TOKEN`** (Fine-grained PAT limité au dépôt `RNF-SI/cicada-catalogue-modules` avec la permission **Contents : Read and write**), ajoutez en fin de job `publish` un appel `repository_dispatch` de type `module-released` :

```yaml
- name: Notifier le catalogue des modules CICADA
  env:
    CATALOG_DISPATCH_TOKEN: ${{ secrets.CATALOG_DISPATCH_TOKEN }}
    MODULE_VERSION: ${{ steps.meta.outputs.version }}
    MODULE_REPO: ${{ github.repository }}
  run: |
    if [ -z "$CATALOG_DISPATCH_TOKEN" ]; then
      echo "::notice::Secret CATALOG_DISPATCH_TOKEN absent : synchronisation différée au prochain cron."
      exit 0
    fi
    payload=$(python3 -c 'import json, os; print(json.dumps({"event_type": "module-released", "client_payload": {"repository": os.environ["MODULE_REPO"], "version": os.environ["MODULE_VERSION"], "tag": "v" + os.environ["MODULE_VERSION"]}}))')
    curl --fail-with-body --silent --show-error -X POST \
      -H "Accept: application/vnd.github+json" \
      -H "Authorization: Bearer ${CATALOG_DISPATCH_TOKEN}" \
      -H "X-GitHub-Api-Version: 2022-11-28" \
      https://api.github.com/repos/RNF-SI/cicada-catalogue-modules/dispatches \
      -d "$payload"
```

!!! note "Cache côté instance CICADA"
    Une fois `catalog.json` redéployé sur GitHub Pages, les instances CICADA mettent le catalogue en cache pendant 10 minutes : cliquez sur le bouton d'actualisation dans **Administration › Modules** pour forcer le rafraîchissement immédiat.

### Paramètres serveur de l'instance (`.env`)

L'exploitant de l'instance peut ajuster les limites et la politique des modules dans le fichier `.env` du serveur :

| Variable | Valeur par défaut | Rôle |
|----------|-------------------|------|
| `CICADA_MODULE_AGENT_URL` | `http://module-agent:9090` | Adresse interne de l'agent Docker cloisonné `cicada-module-agent`. |
| `CICADA_MODULE_AGENT_TOKEN` | *(secret généré)* | Jeton partagé entre `cicada_web` et `cicada-module-agent`. |
| `CICADA_MODULES_ORIGIN` | `https://modules.<domaine>` | **Recommandé en production** : origine dédiée sur laquelle le proxy sert les iframes des modules (isole le `localStorage` et le DOM de CICADA via la *Same-Origin Policy*). Supporte un sous-domaine mutualisé (`https://modules.<domaine>`), un gabarit wildcard par module (`https://{code}.modules.<domaine>`), ou un **second port HTTPS sur le même domaine** (`https://<domaine>:8443`, sans création DNS, en réutilisant le même certificat TLS). Doit rester **même-site** (*same-site*) par rapport au domaine principal afin que le cookie `SameSite=Lax` (`cicada_mod_session`) soit transmis dans l'iframe. |
| `CICADA_ALLOW_SAME_ORIGIN_MODULES` | `false` | **Mode opt-in même-origine** pour les déploiements sans accès DNS ni reverse proxy (domaine et port `443` uniques). Lorsque vaut `true` (et que `CICADA_MODULES_ORIGIN` est vide ou égal à `SITE_URL`), les modules sont servis sur `/api/modules/proxy/<code>/` sur la même origine que CICADA (`X-Frame-Options: SAMEORIGIN`, `CSP frame-ancestors 'self'`). **À réserver exclusivement aux instances n'exécutant que des modules internes/audités de confiance** (ex. `ghcr.io/rnf-si/`), car le `localStorage` et le DOM ne sont plus isolés entre CICADA et l'iframe. |
| `CICADA_ALLOWED_MODULE_REGISTRIES` | `ghcr.io/rnf-si/` | Liste système (séparée par des virgules) des préfixes de registres Docker autorisés par défaut. |
| `CICADA_LOCK_MODULE_REGISTRIES` | `false` | Mis à `true`, interdit l'ajout ou le retrait d'organisations autorisées depuis l'interface d'administration (seul `CICADA_ALLOWED_MODULE_REGISTRIES` fait foi). |
| `CICADA_MODULE_CATALOG_URL` | `https://rnf-si.github.io/cicada-catalogue-modules/catalog.json` | URL de l'index JSON du catalogue affiché dans **Administration › Modules**. Laisser vide (`CICADA_MODULE_CATALOG_URL=`) ou `none` sur une instance hors-ligne. |
| `CICADA_ALLOW_LOCAL_MODULE_IMAGES` | `false` en prod (`true` en dev) | Autorise ou non l'utilisation d'images construites localement hors registre. |
| `CICADA_MODULE_MAX_MEMORY_MB` | `2048` | Plafond maximal de RAM (Mo) qu'un module peut obtenir via son label `memory`. |
| `CICADA_MODULE_MAX_CPUS` | `2.0` | Plafond maximal de vCPU qu'un module peut obtenir via son label `cpus`. |
| `CICADA_MODULE_MAX_UPLOAD_MB` | *(héritée de `taille_max_document_mo`, 20 Mo par défaut)* | Surcharge optionnelle de la taille maximale (Mo) d'une requête `POST`/`PUT`/`PATCH` relayée par le proxy (sinon alignée sur le paramètre *Taille maximale d'un document* de l'instance, 1–1024 Mo). |
| `CICADA_MODULE_PROXY_TIMEOUT_S` | `15` | Délai maximal (en secondes) entre deux morceaux d'une requête relayée vers le conteneur du module. |
| `CICADA_MODULE_PROXY_MAX_STREAM_S` | `60` | Durée murale maximale (en secondes) d'une réponse en streaming proxy (empêche un module lent de bloquer un worker). |
| `CICADA_MODULE_MAX_CONCURRENT_REQUESTS` | `8` | Plafond de requêtes proxy simultanées par module (avec attente de grâce avant `503 Retry-After` si le conteneur reste bloqué). |
| `CICADA_MODULE_PROXY_SLOT_WAIT_S` | `1.5` | Délai de grâce maximal (en secondes) avant qu'une requête excédentaire ne reçoive `503` (absorbe les rafales normales de chargement SPA). |
| `CICADA_MODULE_STORAGE_WARN_MB` | `512` | Seuil d'alerte disque (Mo, schéma PG + volume `/module/data`) contrôlé toutes les heures par Celery et consultable sur `GET /api/modules/{id}/storage/`. |
| `CICADA_MODULE_MAX_STORAGE_MB` | `0` *(désactivé)* | Quota dur optionnel (Mo) : au-delà, le proxy bloque les écritures `POST`/`PUT`/`PATCH` en `507` tout en laissant la lecture et `DELETE` ouverts. |
| `CICADA_MODULE_PG_TEMP_FILE_LIMIT` | `64MB` | Plafond des fichiers temporaires PostgreSQL par requête pour le rôle `cicada_mod_<code>`. |
| `CICADA_MODULE_PG_WORK_MEM` | `8MB` | Mémoire de travail PostgreSQL (`work_mem`) par opération pour le rôle `cicada_mod_<code>`. |
| `CICADA_MODULE_DB_HOST`, `CICADA_MODULE_DB_PORT` | *(hérités de `POSTGRES_*`)* | Hôte et port PostgreSQL injectés dans les conteneurs de modules (positionnés automatiquement sur `db:5432` par `docker-compose.module-db-relay.yml`). |

!!! tip "Durcissement optionnel en production (multi-modules et BDD externe)"
    - **Isolation navigateur stricte entre modules tiers** : activez le gabarit `CICADA_MODULES_ORIGIN=https://{code}.modules.<domaine>` avec la surcouche Traefik `docker-compose.traefik-modules-wildcard.yml` (nécessite un DNS wildcard `*.modules.<domaine>` et un certificat TLS wildcard).
    - **Réseau `Internal: true` préservé avec une base PostgreSQL externe** : ajoutez la surcouche `docker-compose.module-db-relay.yml` (relais TCP minimaliste `cicada-module-db-relay` raccordé sur l'alias `db:5432`), afin que les conteneurs de modules restent 100 % coupés d'Internet même sans conteneur PostgreSQL local.

!!! note "Provisionnement PostgreSQL en production (`cicada-prepare-db`)"
    Pour les bases PostgreSQL externes préparées avec `cicada-prepare-db`, le script crée le rôle de groupe `cicada_modules` (`NOLOGIN NOINHERIT`, autorisé via `+cicada_modules` dans `pg_hba.conf`), accorde `CREATEROLE` et `ADMIN OPTION` sur `cicada_modules` au compte applicatif (`cicada_user`) pour provisionner automatiquement les rôles `cicada_mod_<code>` et les schémas `mod_<code>`, et révoque `CREATE ON SCHEMA public FROM PUBLIC`.

---

## 10. Liste de contrôle avant mise en service

Vous pouvez lancer la vérification automatisée de conformité et de sécurité avant tout déploiement en production :

```bash
python3 scripts/verifier-module.py ghcr.io/rnf-si/cicada-module-mon-module:0.1.0
```

Ce script inspecte les labels OCI, l'utilisateur non-root, l'absence de secrets codés en dur, démarre le conteneur dans un bac à sable durci identique à `cicada-module-agent` (tests `/health`, rejet sans `X-Cicada-Internal-Secret`, contrôle anti-fuite des jetons canaris dans les réponses et les logs, protection `/_cicada/resources/*`) et exécute `trivy image` s'il est installé.

Avant de rendre un nouveau module disponible aux utilisateurs de votre instance, vérifiez chaque point :

<ul class="checklist" markdown>
- **Labels OCI complets** : `code`, `name`, `description`, `version`, `icon`, `color`, `port` (et si besoin `requires_access`, `access_mode`, `database="postgres"`, `storage="volume"`, `memory`, `cpus`).
- **Durcissement conteneur** : processus exécuté en utilisateur **non-root** (`USER`, vérifié au démarrage), écoute sur `0.0.0.0:$PORT`, aucun port publié sur l'hôte, compatible `ReadonlyRootfs` (`tmpfs` `/tmp`), `CapDrop ALL`, `no-new-privileges`, `PidsLimit 256` et réseau isolé sans accès Internet sortant.
- **Sonde de santé** : `GET /health` répond `200 OK` (sans exiger `X-Cicada-Internal-Secret`) et un `HEALTHCHECK` est déclaré dans le `Dockerfile`.
- **Base de données et persistance** : toutes les écritures ont lieu dans `mod_<code>` (ou `/module/data` avec `storage="volume"`), aucune `FOREIGN KEY` SQL vers les tables CICADA, aucun accès SQL au schéma `general`, `X-Cicada-Bridge-Token` et `X-Cicada-Internal-Secret` jamais renvoyés au navigateur.
- **Contrôle d'accès & canal interne** : aucune gestion locale des demandes ; vérification en temps constant de `X-Cicada-Internal-Secret` hors `/health` ; en mode `access_mode="module"` *(défaut)*, le proxy CICADA bloque directement le conteneur tant que l'accès global n'est pas validé ; en mode `access_mode="resource"`, lecture en direct *fail-closed* de `/api/modules/bridge/access/`, filtrage anti-IDOR sur toutes les routes (listes, détails, écritures, exports, documents), endpoint interne `GET /_cicada/resources/<resource_id>` vérifiant `X-Cicada-Internal-Call: 1` et modale déclenchée via `cicada:module:request-access` vers l'origine parente certifiée par **`X-Cicada-Host-Origin`** (avec vérification de `event.origin` + `event.source === window.parent`).
- **Compatibilité iframe sandboxée** : chemins strictement relatifs (`./api/...`, `./static/...`) avec `credentials: 'same-origin'`, types MIME explicites pour `.js`/`.css`, aucun appel à `alert()`/`confirm()`/`prompt()`/`window.open()`, rechargement `F5` propre.
- **Cartographie et accessibilité** : librairies embarquées sans CDN, géométries en EPSG:4326 avec index GIST, fonds de carte compatibles iframe (IGN / CARTO), contrastes WCAG AA.
- **Tests et mise à jour vérifiés** : tests automatisés passants, mise à jour via le bouton **Mettre à jour** testée sans perte de données.
</ul>
