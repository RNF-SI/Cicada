# 08. Pages d'administration

## En bref

- L'espace `/administration/…` rassemble validations, utilisateurs, organismes, sites, plans, orphelins et les réglages de l'instance.
- Il s'ouvre à partir du niveau « référent » (référent d'au moins un site ou un plan) ; chaque rôle y voit d'autres pages et d'autres données.
- Les gardes Angular ne font que **masquer** : chaque API vérifie ses propres droits, et c'est elle qui borne les données au périmètre du rôle.
- Les pages de l'instance (tableau de bord, modules, logs, RGPD, paramètres, rédacteurs principaux, référentiels, mise à jour) sont réservées au super admin.

## Règles

### Rôles et niveau d'accès

Un **rôle** est porté par le compte (`role_level` : `super_admin`, `redacteur_principal`, `admin_og`, `utilisateur`, `redacteur`) ; **référent** est un niveau d'accès calculé (`is_referent`), pas un rôle. Règles détaillées : [23. Rôles et droits](23-droits.md).

### Pages et accès

| Page | URL | Super admin | Rédacteur principal | Admin OG | Référent |
|---|---|:-:|:-:|:-:|:-:|
| Tableau de bord | `dashboard` | ✅ | | | |
| Validations | `validations` | ✅ | ✅ | ✅ | ✅ |
| Utilisateurs | `utilisateurs` | ✅ | ✅ | ✅ | |
| Organismes | `organismes` | ✅ | ✅ | ✅ | |
| Sites | `sites` | ✅ | ✅ | ✅ | ✅ |
| Plans de gestion | `plans` | ✅ | ✅ | ✅ | ✅ |
| Orphelins | `orphelins` | ✅ | ✅ | ✅ (sites de son organisme) | |
| Accès modules, Logs d'erreurs, Logs serveur, RGPD, Paramètres, Rédacteurs principaux, Référentiels (#777), Mise à jour (#796) | `modules`, `logs`, `logs-serveur`, `rgpd`, `parametres`, `redacteurs-principaux`, `referentiels`, `mise-a-jour` | ✅ | | | |

Routes : `features/admin/admin.routes.ts`. L'espace entier exige `roleGuard` avec `requiredRole: 'referent'` (`AuthService.hasRole()`). Les pages « admin OG » portent `requiredRole: 'admin_og'`, que le rédacteur principal satisfait. Les pages de l'instance portent `notAdminOgOnlyGuard` (`core/guards/auth.guard.ts`), qui renvoie admin OG et rédacteur principal vers *Organismes*. Le menu latéral (`admin-layout.component`) n'affiche que les pages du rôle ; il porte les badges des logs d'erreurs (rafraîchi chaque minute) et des orphelins (toutes les 5 minutes).

`/administration` sans page redirige : référent simple → `validations` ; admin OG et rédacteur principal → `utilisateurs` ; super admin → `dashboard`.

### Données visibles

Le filtrage est fait par les `get_queryset()` des API, pas par l'interface :

| Page | Super admin, rédacteur principal | Admin OG | Référent |
|---|---|---|---|
| Utilisateurs | tous | son organisme | — |
| Organismes | tous | le sien | — |
| Sites | tous | ceux de son organisme | les siens ([07](07-sites.md)) |
| Plans | tous | ceux des sites de son organisme | les siens |
| Validations | toutes (super admin) ; celles qu'il peut valider (RP) | celles qu'il peut valider + celles de son organisme | celles qu'il peut valider ([03](03-validations.md)) |

Le tableau de bord additionne les comptes des listes de l'API (utilisateurs, sites, organismes, plans).

### Utilisateurs

- Liste, recherche, rattachement à un organisme et à des sites (option référent), activation et désactivation, impersonation (super admin, [05](05-impersonnation.md)), rôle de rédacteur externe (super admin) ; le rédacteur principal se gère sur sa page dédiée.
- Désactivation (#897) : `PATCH users/{id}/ {active: false, deactivation_reason}` écrit `deactivated_by`, `deactivated_at` et `deactivation_reason` sur le compte (effacés à la réactivation). Le journal d'activité reprend la raison ; la personne est prévenue une fois, sans le motif (`notify_user_deactivated`).
- Colonne « Dernière activité » (#771) : [24. Connexion et sessions](24-connexion.md).
- Qui agit sur quel compte : `Role.peut_administrer_compte()`, voir [23 › Comptes](23-droits.md#comptes).
- **Promotion / rétrogradation d'un admin OG** : boutons visibles sur un compte actif autre que le sien, du même organisme pour un admin OG. Un admin OG envoie une demande (`request_admin_promotion` / `request_admin_demotion`, justification obligatoire) que seuls les super admins valident ; un **super admin applique directement** (`apply_admin_role_change()`, #655). Une seule demande en attente par compte.

### Organismes

Un admin OG modifie le sien. L'interface ne propose la création qu'au super admin ; l'API l'ouvre aussi à l'admin OG, mais l'organisme créé est alors forcé comme sous-organisme du sien (`OrganismeViewSet.perform_create`). Suppression : super admin, refusée quand l'organisme porte du budget (`PROTECT`).

### Plans de gestion

Liste avec statistiques, filtres par statut, sites liés, référents et actions de cycle de vie. Les règles du cycle de vie et des droits sont dans [14. Plans de gestion](14-plans.md).

### Orphelins

`/administration/orphelins` liste les **sites sans utilisateur** et les **plans sans site** : un état persistant, consulté à la demande.

- Elle remplace l'ancien audit hebdomadaire par e-mail (tâches `check_orphaned_*` supprimées, #328) : renvoyer chaque semaine un état qui ne change pas saturait les boîtes des admins.
- Un site qui **devient** orphelin reste signalé en temps réel par les signaux, **in-app seulement** (`notify_site_orphaned`, priorité `medium`). Rien en temps réel pour les plans.
- Périmètre : super admin et rédacteur principal voient tous les sites et plans orphelins ; l'admin OG, les seuls sites orphelins de son organisme (un plan sans site ne se rattache à aucun organisme).
- `GET /api/admin/orphans/` et `GET /api/admin/orphans/counts/` (compteur du badge), permission `IsAdminOrganisme`.

### Pages de l'instance

- Accès modules : [06](06-modules.md). Logs d'erreurs et logs serveur : [01](01-logs.md). RGPD : [09](09-rgpd.md).
- Paramètres : [11. Configuration de l'instance](11-configuration.md) ; onglet Connexion : [24](24-connexion.md).
- Référentiels : [20. Référentiels versionnés](20-referentiels.md). Mise à jour : [22. Mise à jour sûre](22-mise-a-jour.md).

## Où dans le code

| Fichier | Rôle |
|---|---|
| `frontend/src/app/features/admin/admin.routes.ts` | routes, gardes, redirection |
| `frontend/src/app/core/guards/auth.guard.ts` | `roleGuard`, `notAdminOgOnlyGuard` |
| `frontend/src/app/features/admin/admin-layout.component.*` | menu latéral, badges |
| `frontend/src/app/features/admin/admin-*.component.*`, `admin-*/` | une page par entrée du menu |
| `frontend/src/app/core/services/admin.service.ts`, `orphans.service.ts`, `error-log.service.ts` | appels API |
| `backend/apps/core/views.py` | `AdminOrphansView`, `AdminOrphansCountsView`, `ErrorLogViewSet`, `AdminLogsView` |
| `backend/apps/users/viewsets.py`, `viewsets_org_sites.py` | utilisateurs, organismes, sites |
| `backend/apps/notifications/views.py` | demandes de changement de rôle admin |

## Tests

- `backend/tests/integration/test_api_orphans.py`
- `backend/tests/integration/test_api_users.py`, `test_api_org_sites.py`, `backend/tests/integrite/test_comptes.py`
- `backend/tests/integration/test_api_validations_full.py` (`TestAdminPromotionRequest`, `TestAdminDemotionRequest`, `TestAdminDeactivationRequest`)
- `frontend/src/app/features/admin/admin-layout.component.spec.ts`
- E2E : `frontend/e2e/tests/admin/`, `access/role-access.spec.ts`

## Page d'aide liée

[Accéder à l'espace administration (notice administrateur d'organisme § 5.1)](../../documentation/docs/admin-organisme/espace-administration.md) · [Repérer les sites orphelins](../../documentation/docs/admin-organisme/orphelins.md) · [Notice administrateur d'une instance](../../documentation/docs/admin-instance/index.md)

---

← [Sites](07-sites.md) | [Index](../FONCTIONNALITES.md) | [RGPD](09-rgpd.md) →
