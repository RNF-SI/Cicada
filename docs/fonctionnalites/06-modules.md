# 06. Modules

## En bref

- Un module est une partie de l'application ouverte par une tuile de l'accueil : une ligne `Module` (`ccd_commons.t_modules`) avec `code`, nom, icône, couleur, route, ordre et deux drapeaux `requires_access` et `is_active`.
- Quatre modules créés par la migration `core.0003_seed_modules` : `plans`, `sites`, `inventaires` (ouverts à tous) et `zonages` (sur demande).
- L'accès à un module **sur demande** est binaire : il existe une demande `module_access` approuvée pour cet utilisateur et ce module, ou non. Pas de table de droits à part.
- Seul le super admin accorde ou retire ces accès.
- Les droits **dans** les plans et les sites ne relèvent pas des modules : voir [23. Rôles et droits](23-droits.md) et [07. Sites](07-sites.md).

## Règles

### Accès

- `GET /api/modules/my_accessible/` rend les modules actifs sans `requires_access`, plus ceux dont l'utilisateur a une demande `module_access` approuvée (`target_module` = `code`). L'accueil (`features/home/`) n'affiche que ces tuiles.
- `GET /api/modules/{id}/access_status/` donne l'état de la dernière demande de l'utilisateur (`none`, `pending`, `approved`, `rejected`…).
- Un module inactif (`is_active=False`) disparaît pour tous ; `GET /api/modules/all/` les liste tous (super admin).

### Demander, accorder, retirer

- L'utilisateur demande depuis « Mes demandes » (`POST /api/validations/request_module_access/`, refusée si une demande est déjà en attente). Aucun validateur n'est défini pour ce type : la demande revient aux super admins ([03](03-validations.md)).
- Le super admin accorde ou retire sans demande (`grant_module_access`, `revoke_module_access`), depuis *Administration › Accès modules*. L'utilisateur est notifié in-app ([02](02-notifications.md)).

### À savoir

Seul `zonages` est aujourd'hui sur demande, et aucune route `/zonages` n'existe encore côté interface : l'accès ne fait qu'afficher la tuile. Un futur module sur demande devra vérifier l'accès **côté serveur** (demande approuvée) dans ses propres vues, la tuile n'étant qu'un affichage.

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/core/models.py` (`Module`) | définition des modules |
| `backend/apps/core/migrations/0003_seed_modules.py` | les quatre modules livrés |
| `backend/apps/core/views.py` (`ModuleViewSet`) | `/api/modules/` : `my_accessible`, `requiring_access`, `access_status`, `all` |
| `backend/apps/notifications/views.py` (`ValidationRequestViewSet`) | `request_module_access`, `grant_module_access`, `revoke_module_access`, `my_module_access` |
| `frontend/src/app/core/services/module.service.ts` | appels API |
| `frontend/src/app/features/admin/admin-modules/` | *Administration › Accès modules* |
| `frontend/src/app/features/my-requests/`, `features/home/` | demande d'accès, tuiles de l'accueil |

## Tests

- `backend/tests/integration/test_api_validations_full.py` (`TestModuleAccessRequest`, `TestGrantModuleAccess`, `TestRevokeModuleAccess`)

## Page d'aide liée

[Gérer les modules (notice administrateur d'instance § 6.4)](../../documentation/docs/admin-instance/modules.md)

---

← [Impersonation](05-impersonnation.md) | [Index](../FONCTIONNALITES.md) | [Sites](07-sites.md) →
