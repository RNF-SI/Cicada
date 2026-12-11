# 06. Modules

## En bref

- Un module est une partie de l'application ouverte par une tuile de l'accueil : une ligne `Module` (`ccd_commons.t_modules`) avec `code`, nom, icône, couleur, route, ordre, deux drapeaux `requires_access` et `is_active`, et un type `module_type` (`builtin` pour les modules intégrés, `docker` pour un module externe en conteneur).
- Trois modules intégrés de base (`plans`, `sites`, `inventaires`, ouverts à tous) ; l'ancien module fictif `zonages` est supprimé par la migration `core.0025_remove_legacy_zonages_module` au profit de modules Docker externes installables à la demande.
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

- Un module externe est empaqueté dans une image Docker qui déclare ses métadonnées par labels OCI (`org.cicada.module.code`, `name`, `description`, `version`, `icon`, `color`, `port`, `requires_access`). Le guide de développement d'un module est disponible dans `modules/GUIDE_CREATION_MODULE.md`.
- Dans cette version, seule la source **`local`** (image déjà présente sur l'hôte Docker) est activée ; les sources `ghcr` et `url` sont réservées pour la suite.
- Le backend pilote le démon Docker via l'agent cloisonné `cicada-module-agent` (ou via la socket Unix `/var/run/docker.sock` en repli dev, client sans dépendance dans `apps/core/docker_modules.py`) : détection des images locales (`local-images`), inspection (`inspect-image`), installation (`install-docker`), démarrage/arrêt (`start`, `stop`), mise à jour (`update-docker`), journaux (`logs`) et désinstallation (`uninstall`, refusée pour les modules `builtin`).
- Le conteneur tourne sur le réseau interne Docker de CICADA, sans port publié sur l'hôte, avec limites de mémoire/CPU et `no-new-privileges`.
- L'affichage dans `/modules/:code` (`ModuleViewerComponent`) n'expose **jamais de JWT dans l'URL** : `launch-session` pose un cookie `HttpOnly` signé (`cicada_mod_session`, borné à `/api/modules/proxy/{code}/`), contrôlé à chaque requête par `ModuleProxyView`. `SecurityHeadersMiddleware` autorise `X-Frame-Options: SAMEORIGIN` uniquement sous `/api/modules/proxy/` (`DENY` partout ailleurs).

### À savoir

Le mode d'accès (`requires_access` : ouvert à tous ou sur demande) d'un module installé est modifiable à tout moment depuis *Administration › Accès modules* (`PATCH /api/modules/{id}/`), et prend effet immédiatement sur l'accueil comme dans le proxy serveur.

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/core/models.py` (`Module`) | définition des modules intégrés et Docker |
| `backend/apps/core/migrations/0003_seed_modules.py` | les quatre modules livrés |
| `backend/apps/core/docker_modules.py` | client Docker Unix socket (inspection, cycle de vie, journaux) |
| `backend/apps/core/views_modules_docker.py` | contrôle d'accès serveur et proxy inverse authentifié `ModuleProxyView` |
| `backend/apps/core/views.py` (`ModuleViewSet`) | `/api/modules/` : accès, installation et pilotage Docker |
| `backend/apps/notifications/views.py` (`ValidationRequestViewSet`) | `request_module_access`, `grant_module_access`, `revoke_module_access`, `my_module_access` |
| `modules/GUIDE_CREATION_MODULE.md` | guide de création et d'intégration d'un module Docker |
| `frontend/src/app/core/services/module.service.ts` | appels API |
| `frontend/src/app/features/admin/admin-modules/` | *Administration › Accès modules* (installation Docker + droits d'accès) |
| `frontend/src/app/features/modules/` | vue `/modules/:code` (`ModuleViewerComponent`) |
| `frontend/src/app/features/my-requests/`, `features/home/` | demande d'accès, tuiles de l'accueil |

## Tests

- `backend/tests/integration/test_api_validations_full.py` (`TestModuleAccessRequest`, `TestGrantModuleAccess`, `TestRevokeModuleAccess`)
- `backend/tests/apps/core/test_docker_modules.py` (labels OCI, droits super admin, cycle Docker, proxy authentifié)

## Page d'aide liée

[Gérer les modules (notice administrateur d'instance § 6.4)](../../documentation/docs/admin-instance/modules.md)

---

← [Impersonation](05-impersonnation.md) | [Index](../FONCTIONNALITES.md) | [Sites](07-sites.md) →
