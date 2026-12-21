# 06. Modules

## En bref

- Un module est une partie de l'application ouverte par une tuile de l'accueil : une ligne `Module` (`ccd_commons.t_modules`) avec `code`, nom, icône, couleur, route, ordre, deux drapeaux `requires_access` et `is_active`, et un type `module_type` (`builtin` pour les modules intégrés, `docker` pour un module externe en conteneur).
- Trois modules intégrés de base (`plans`, `sites`, `inventaires`, ouverts à tous) ; l'ancien module fictif `zonages` est supprimé par la migration `core.0026_remove_legacy_zonages_module` au profit de modules Docker externes installables à la demande.
- L'accès à un module **sur demande** repose sur les demandes `module_access` (`ValidationRequest`) : soit au niveau du module entier (`target_resource = null`), soit au niveau d'une ressource précise du module (`target_resource = "texte:42"`, libellé stocké dans `requested_data.resource_label`). Pas de table de droits à part.
- Seul le super admin accorde ou retire ces accès, et installe/pilote les modules Docker.
- Les droits **dans** les plans et les sites ne relèvent pas des modules : voir [23. Rôles et droits](23-droits.md) et [07. Sites](07-sites.md).

## Règles

### Accès

- `GET /api/modules/my_accessible/` rend les modules actifs sans `requires_access`, tous les modules externes Docker actifs (leur tuile apparaît toujours sur `/accueil` dès qu'ils sont installés), et ceux dont l'utilisateur a une demande `module_access` approuvée (`target_module` = `code`). L'accueil (`features/home/`) affiche ces tuiles.
- `GET /api/modules/{id}/access_status/` (et `GET /api/modules/by-code/{code}/`) donne l'état de la dernière demande de l'utilisateur (`none`, `pending`, `approved`, `rejected`…).
- Un module inactif (`is_active=False`) disparaît pour tous ; `GET /api/modules/all/` les liste tous (super admin).
- Pour un module Docker actif, tout utilisateur authentifié peut ouvrir l'iframe du module (`launch-session` et `/api/modules/proxy/{code}/`). Le module interroge `GET /api/modules/bridge/access/` (en lecture seule) pour connaître le drapeau `requires_access` en temps réel et les demandes `module_access` (globales ou par `resource_id`) de l'utilisateur courant :
  - Si `requires_access=False` (« Ouvert à tous »), toutes les données du module sont consultables sans demande d'accès.
  - Si `requires_access=True` (« Accès sur demande »), le module affiche son catalogue et laisse l'utilisateur demander l'accès aux ressources nécessaires via `postMessage` (`cicada:module:request-access`), qui ouvre la modale native CICADA (`ModuleAccessRequestDialogComponent`) dans le hôte.

### Demander, accorder, retirer

- L'utilisateur demande depuis « Mes demandes » ou depuis un module externe via la modale native (`POST /api/validations/request_module_access/`). Pour tout module Docker, `resource_id` est **obligatoire** (format strict validé, quota de 20 demandes en attente max par module), et `cicada_web` certifie serveur-à-serveur l'existence et le libellé officiel de la ressource via `GET /_cicada/resources/<resource_id>` (préfixe `/_cicada/` bloqué par le proxy public) en ignorant tout libellé fourni par le navigateur. La demande apparaît dans *Mes demandes* et dans *Administration › Validations* (super admins, [03](03-validations.md)).
- Le super admin valide/rejette depuis *Administration › Validations*, ou accorde/retire (`grant_module_access`, `revoke_module_access` global ou par `resource_id`) depuis *Administration › Accès modules*. L'utilisateur est notifié in-app ([02](02-notifications.md)).

### Modules externes Docker

- Un module externe est empaqueté dans une image Docker qui déclare ses métadonnées par labels OCI (`org.cicada.module.code`, `name`, `description`, `version`, `icon`, `color`, `port`, `requires_access`, `database`, `storage`, `memory`, `cpus`). Le guide de développement d'un module est disponible dans `modules/GUIDE_CREATION_MODULE.md` et dans la partie Développement (`documentation/docs/developpement/creer-module.md`).
- Trois sources d'installation sont actives dans l'interface :
  - **Catalogue officiel** (`ghcr`, onglet par défaut) : lit `CICADA_MODULE_CATALOG_URL` (`https://rnf-si.github.io/cicada-catalogue-modules/catalog.json` par défaut, cache 10 min) via `GET /api/modules/catalog/`, indique les modules installés et les mises à jour disponibles, et installe/met à jour en un clic (métadonnées déduites automatiquement des labels OCI).
  - **Image locale** (`local`) : détecte les images déjà présentes ou chargées hors-ligne (`docker load -i <archive>.tar.gz`) sur l'hôte Docker.
  - **Registre personnalisé / URL** (`url`) : télécharge depuis n'importe quel registre Docker figurant dans les organisations autorisées (`https://` normalisé automatiquement).
- **Organisations autorisées** : la liste blanche système (`CICADA_ALLOWED_MODULE_REGISTRIES`, défaut `ghcr.io/rnf-si/`) peut être complétée depuis l'interface par le super administrateur (`GET/POST/DELETE /api/modules/allowed-registries/`, stocké dans `SiteConfiguration.extra_module_registries`, journalisé dans `ActivityLog`) ou autorisée à la volée avec confirmation sur un module externe du catalogue. Django et `cicada-module-agent` interdisent indépendamment les jokers, registres racines sans organisation et hôtes/IP locaux ; un exploitant peut figer la liste avec `CICADA_LOCK_MODULE_REGISTRIES=true`.
- Le backend pilote le démon Docker via l'agent cloisonné `cicada-module-agent` (client sans dépendance dans `apps/core/docker_modules.py`, avec repli socket Unix `/var/run/docker.sock` uniquement en développement) : catalogue (`catalog`), organisations autorisées (`allowed-registries`), détection des images locales (`local-images`), inspection (`inspect-image`, locale ou avec `pull=true`), installation (`install-docker`), démarrage/arrêt (`start`, `stop`), mise à jour (`update-docker`), journaux (`logs`) et désinstallation (`uninstall`, refusée pour les modules `builtin`).
- **Durcissement conteneur & PostgreSQL** :
  - Chaque module s'exécute sur son **propre réseau Docker interne isolé** `cicada_mod_net_<code>` (`Internal: true`, zéro Internet sortant, aucun port publié sur l'hôte, raccordé uniquement à `web` et optionnellement à `db`), avec utilisateur **non-root** obligatoire, `ReadonlyRootfs: True` (`tmpfs` `/tmp` 64 Mo `noexec,nosuid,nodev`), `CapDrop: ['ALL']`, `no-new-privileges`, `PidsLimit: 256`, et un volume nommé `cicada_mod_data_<code>` sur `/module/data` si `storage="volume"` (sinon `tmpfs` éphémère 16 Mo).
  - Si `database="postgres"`, un rôle dédié `cicada_mod_<code>` (`CONNECTION LIMIT 10`, `statement_timeout=20s`, `lock_timeout=5s`) détient uniquement son schéma `mod_<code>` et a un accès `SELECT` strictement borné aux référentiels publics + `referentiels.{t_espace_protege,cor_ep_og}` + `utilisateurs.bib_organismes` (aucun accès à `general`, `utilisateurs.t_roles` ni `referentiels.cor_redacteur_site`). À la désinstallation, par défaut le rôle est verrouillé (`NOLOGIN`) tout en préservant le schéma `mod_<code>` ; si l'option `?drop_database=true` est cochée, le schéma `mod_<code>` (`CASCADE`) et le rôle `cicada_mod_<code>` sont définitivement supprimés.
- **Isolation iframe & proxy inverse** :
  - L'affichage dans `/modules/:code` (`ModuleViewerComponent`) n'expose **jamais de JWT dans l'URL** et isole l'iframe sur une **origine dédiée** (`CICADA_MODULES_ORIGIN`, ex. `https://modules.<domaine>` ou wildcard `https://{code}.modules.<domaine>`, sous-domaine même-site).
  - `POST /api/modules/{id}/launch-session/` émet un ticket signé à usage unique (30 s) échangé en CORS sur `POST /api/modules/proxy/<code>/_cicada_bootstrap/` pour poser un cookie `HttpOnly` host-only (`cicada_mod_session`, borné à `/api/modules/proxy/<code>/`, `SameSite=Lax`), vérifié et renouvelé automatiquement par `ModuleProxyView`.
  - Le proxy applique une protection anti-CSRF (`Origin` / `Sec-Fetch-Site`), une `Content-Security-Policy` stricte (`frame-ancestors` restreint à l'origine CICADA, `img-src`/`connect-src` limités à IGN `data.geopf.fr` et CARTO `*.basemaps.cartocdn.com`), injecte le secret partagé `X-Cicada-Internal-Secret` et l'origine parente certifiée `X-Cicada-Host-Origin` (utilisée par les échanges `postMessage` inter-origines), et supprime tous les en-têtes sensibles en sortie.
  - `SecurityHeadersMiddleware` retire `X-Frame-Options` sous `/api/modules/proxy/` lorsque la CSP `frame-ancestors` gouverne le framing cross-origin (`CICADA_MODULES_ORIGIN` ou `DEBUG=True` hors `testserver`), conserve `SAMEORIGIN` en test même-hôte (`testserver`), et impose `DENY` partout ailleurs.

### À savoir

Le mode d'accès (`requires_access` : ouvert à tous ou sur demande) d'un module installé est modifiable à tout moment depuis *Administration › Accès modules* (`PATCH /api/modules/{id}/`), et prend effet immédiatement sur l'accueil comme dans le proxy serveur.

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/core/models.py` (`Module`) | définition des modules intégrés et Docker |
| `backend/apps/core/migrations/0003_seed_modules.py` | les quatre modules livrés |
| `backend/apps/core/docker_modules.py` | client Docker/agent cloisonné (inspection, cycle de vie, provisionnement PG, journaux) |
| `docker/module-agent/cicada_module_agent.py` | agent Docker cloisonné (non-root, `ReadonlyRootfs`, réseau isolé par module) |
| `backend/apps/core/views_modules_docker.py` | contrôle d'accès serveur, bootstrap cross-origin et proxy inverse authentifié `ModuleProxyView` |
| `backend/apps/core/views.py` (`ModuleViewSet`) | `/api/modules/` : accès, installation et pilotage Docker |
| `backend/apps/notifications/views.py` (`ValidationRequestViewSet`) | `request_module_access`, `grant_module_access`, `revoke_module_access`, `my_module_access` |
| `modules/GUIDE_CREATION_MODULE.md` | guide de création et d'intégration d'un module Docker |
| `frontend/src/app/core/services/module.service.ts` | appels API |
| `frontend/src/app/features/admin/admin-modules/` | *Administration › Accès modules* (catalogue 1-clic, organisations autorisées, installation Docker + droits d'accès) |
| `frontend/src/app/features/modules/` | vue `/modules/:code` (`ModuleViewerComponent`) |
| `frontend/src/app/features/my-requests/`, `features/home/` | demande d'accès, tuiles de l'accueil |

## Tests

- `backend/tests/integration/test_api_validations_full.py` (`TestModuleAccessRequest`, `TestGrantModuleAccess`, `TestRevokeModuleAccess`)
- `backend/tests/apps/core/test_docker_modules.py` (labels OCI, droits super admin, cycle Docker, proxy authentifié)

## Pages d'aide liées

- [Gérer les modules (notice administrateur d'instance § 6.4)](../../documentation/docs/admin-instance/modules.md)
- [Créer un module externe Docker (Développement)](../../documentation/docs/developpement/creer-module.md)

---

← [Impersonation](05-impersonnation.md) | [Index](../FONCTIONNALITES.md) | [Sites](07-sites.md) →
