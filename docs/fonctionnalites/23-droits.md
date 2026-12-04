# 23. Rôles et droits

## En bref

- Qui peut voir, saisir, exporter ou faire avancer un plan, et administrer un compte.
- Toutes ces règles sont appliquées **côté serveur** ; l'écran ne fait que masquer ce qui serait refusé.
- Cinq rôles (super admin, rédacteur principal, admin organisme, utilisateur, rédacteur externe) ; **référent** est un niveau d'accès, pas un rôle.
- Voir un plan, c'est voir tout son contenu ; **écrire** demande un droit sur **ce** plan, et le plan en brouillon.
- Le rédacteur principal passe pour un admin organisme dans `is_admin_organisme()` : tester l'accès global d'abord.

## Règles

### Rôles

| Rôle (`role_level`) | Portée |
|------|--------|
| **Super admin** (`super_admin`) | Toute l'instance, y compris les paramètres, le RGPD et les référentiels |
| **Rédacteur principal** (`redacteur_principal`, libellé « Rédacteur général ») | Tous les plans, sites et organismes, en lecture et écriture, cycle de vie compris ; pas les pages réservées au super admin |
| **Admin organisme** (`admin_og`) | Son organisme : ses utilisateurs, ses sites, les plans des sites qu'il gère |
| **Utilisateur** (`utilisateur`) | Les plans de ses sites et de son organisme, ceux dont il est membre ou référent |
| **Rédacteur externe** (`redacteur`, #700) | Aucun plan par défaut ; demande l'accès en saisie à un plan, jamais les suivis |

**Référent** n'est pas un rôle mais un niveau d'accès : référent d'un plan (`PlanGestion.referents`) ou d'un site (`CorRoleSite.referent` et `referent_valid`).

### Le piège du rédacteur principal

- `is_admin_organisme()` est vrai pour l'admin organisme, **le rédacteur principal et le super admin**. Dans un `get_queryset()`, tester `is_super_admin()` ou `is_redacteur_principal()` **avant** `is_admin_organisme()`, sinon le RP est borné à son organisme. `can_manage_site()` et `can_manage_organisme()` laissent passer le RP d'abord (#944) ; la suppression d'un site lui reste refusée à part, celle d'un organisme est réservée au super admin.
- Côté écran, ne jamais écrire `!isSuperAdmin() && isAdminOrganisme()` pour borner à l'organisme : utiliser `!hasGlobalAccess() && isAdminOrganisme()` (`authService.hasGlobalAccess` = super admin ou RP).
- Le rôle de RP s'attribue et se retire par le seul super admin (`set-redacteur-principal`, `remove-redacteur-principal`, page `/administration/redacteurs-principaux`). Le RP lie directement un site à un plan, sans validation.
- La suppression d'un site lui est refusée (403).

### Ce que chacun peut faire sur un plan

| Action | Qui | Où c'est vérifié |
|--------|-----|------------------|
| **Lire** le plan et toute son arborescence | Tout utilisateur lié au plan (membre, rattaché à un site, membre d'un organisme gestionnaire — pas d'un organisme rédacteur, #714) | `apps/plans/access.py` (`plan_scope_q`, `scope_by_plan`), #610 |
| Lire un plan **validé** depuis l'exploration | Tout utilisateur connecté, sans données sensibles | `apps/plans/exploration.py`, #683 |
| **Écrire** dans le plan | Référents du plan, admin d'un organisme gestionnaire, RP, super admin — **en brouillon seulement** | `user_can_write_plan`, `IsReferentOrReadOnly`, `CanModifyOnlyDraftPlan` (#248) |
| **Gérer** : cycle de vie (valider, archiver, nouvelle version…), exports, suppression, surcharges globales du suivi | Référents du plan, admin d'un organisme gestionnaire, RP, super admin | `user_can_manage_plan(user, plan)` dans la vue, même règle que l'écriture ; exposé sur le plan (`peut_gerer`, `peut_exporter`) |
| **Consulter les suivis** | Membres du plan, rattachés à un de ses sites | `suivi_scope_q(lecture=True)`, #740 |
| **Saisir les suivis** | Référents du plan ou d'un site, admin de l'organisme gestionnaire, RP, super admin | `suivi_scope_q()` |
| **Exporter** | Référents du plan et gestionnaires | `user_can_export_plan()` |
| **Créer** un plan | Admin organisme et au-dessus, sur tout site ; tout autre utilisateur rattaché à un site (`CorRoleSite`), sur ses sites seulement ; jamais le rédacteur externe | `CanCreatePlan` |

- **Écrire = droit sur CE plan** (`user_can_write_plan`) : être référent d'un autre plan ou d'un site ne suffit jamais. Le droit est vérifié pour l'objet modifié **et** pour le plan de chaque clé reçue (`id_pg`, `id_olt`, `pression_ids`, `metrique_id`…) : `apps/plans/ecriture.py`, plus le verrou brouillon sur le plan d'arrivée. Les champs de cycle de vie du plan (`statut`, `validation_step`…) sont en lecture seule dans le formulaire.
- Données de suivi (mesures, réalisations, vues `ecriture_de_suivi`) : périmètre de **saisie** des suivis, pas celui d'écriture du plan.
- Le créateur d'un plan en devient référent, sauf le super admin et le RP, qui ont déjà tous les droits (#736) ; `id_utilisateur_ajout` garde la trace.
- Un objet hors périmètre répond 404, pas 403.

### Référent du plan : deux écritures tenues ensemble (#789)

`PlanGestion.referents` et `CorRolePlan(referent=True)` se synchronisent par signaux (`apps/plans/signals.py`) : écrire l'une suffit.

- Retirer le rôle (`referents.remove`) garde la ligne membre, avec `referent=False` ; supprimer la ligne retire le rôle.
- Après `referents.add`, ne jamais créer la ligne `CorRolePlan` par `objects.create` (contrainte d'unicité) : `get_or_create` ou `update_or_create`.
- `remove_member` accepte un utilisateur présent dans l'une ou l'autre.
- Front : retirer le dernier référent demande confirmation (`retireDernierReferent()`, `link-plan-referent-modal`).

### Rédacteur externe (#700, #714, #737, #739)

- **Aucun plan par défaut**, ni par son organisme ni par un site : `plan_scope_q()` ne retient pour lui que `CorRolePlan` et `referents`.
- Il trouve un plan par `GET /api/plans/plans/recherche-acces/?q=` (réservé à ce rôle, métadonnées seulement, plans archivés exclus) et demande l'accès en saisie — voir [03. Validations](03-validations.md).
- Une fois référent : saisie, cycle de vie et exports comme tout référent, **jamais les suivis** (`suivi_scope_q()` vide ; exports contenant du suivi refusés aussi).
- Son organisme devient **organisme rédacteur secondaire** du plan à son rattachement (`apps/plans/redacteurs.py`), jamais gestionnaire, et n'ouvre aucun accès. Il ne remplace pas le rédacteur principal (`CorRedacteurPlan.principal`). Le formulaire du plan fait foi : l'organisme du bureau se retire comme les autres, sans ôter l'accès du rédacteur.
- Attribution : par un super admin (`set-redacteur` / `remove-redacteur`), ou par un référent du plan depuis « Gérer les utilisateurs » (`assign-redacteur-externe`, utilisateur simple uniquement). La recherche de cette fenêtre propose tous les rédacteurs externes actifs de l'instance (`GET …/{id}/redacteurs-externes/`, réservé à qui gère le plan) : `/api/users/` borne l'admin organisme à son organisme.
- L'accès dure jusqu'au retrait du plan (`remove_member`) ; le rôle reste. Front : `authService.isRedacteur()`.

### Comptes

- Administrer un compte (`/api/users/users/`) : `peut_administrer_compte(cible)` — jamais le sien par cette voie, rang strictement supérieur (`Role.rang()` : super admin > RP > admin organisme > autres) et même organisme, hors super admin.
- Le rôle ne change jamais par la fiche du compte : gestes dédiés ou demande de validation (promotion, rétrogradation, désactivation d'un admin).
- Un admin détache un compte de son organisme sans pouvoir le rattacher ailleurs.
- Mot de passe d'autrui : super admin seulement ; le sien, avec `old_password`.
- **Suppression** : logique pour les comptes (désactivation, anonymisation — voir [09. RGPD](09-rgpd.md)) ; physique pour les plans, sites et organismes, d'où des garde-fous : version validée non supprimable sauf par le super admin, site porteur d'un plan validé ou archivé ou géré par un autre organisme non supprimable sauf par le super admin (409 `site_utilise`), organisme portant du budget protégé (`PROTECT`), financeur ou poste portant du suivi non supprimable (409).

### Classes et méthodes disponibles

- Méthodes du compte : `is_super_admin()`, `is_redacteur_principal()`, `is_redacteur()`, `is_admin_organisme()`, `is_referent()`, `can_manage_site(site)`, `can_manage_organisme(organisme)`, `peut_administrer_compte(cible)`.
- Classes DRF : `IsSuperAdmin`, `IsAdminOrganisme`, `IsReferent`, `IsReferentOrReadOnly`, `PeutEcrireLePlan`, `CanCreatePlan`, `CanModifyOnlyDraftPlan`. Décorateurs : `@require_super_admin`, `@require_admin_organisme`.
- Toute vue est protégée par défaut (`IsAuthenticated`) ; une vue ouverte le déclare elle-même. Une route d'écriture sans permission objet reconnue doit être relue et inscrite dans `tests/integrite/routes_ecriture_relues.txt`.
- Diagnostic d'un 403 : `GET /api/users/permissions/`.

### Voir aussi

Sessions (durée, révocation, essais de connexion, compte désactivé) : [24. Connexion et sessions](24-connexion.md). Impersonation : [05](05-impersonnation.md). Demandes d'accès : [03. Validations](03-validations.md). Pages d'administration : [08](08-administration.md).

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/users/models.py` (`Role`) | Méthodes de rôle, `rang()`, `peut_administrer_compte()` |
| `backend/apps/users/permissions.py`, `decorators.py` | Classes DRF et décorateurs génériques |
| `backend/apps/plans/access.py` | Périmètres de lecture, d'écriture, de suivi et d'export d'un plan |
| `backend/apps/plans/ecriture.py` | Droit sur le plan de chaque clé reçue |
| `backend/apps/plans/permissions.py` | `IsReferentOrReadOnly`, `PeutEcrireLePlan`, `CanCreatePlan`, `CanModifyOnlyDraftPlan` |
| `backend/apps/plans/redacteurs.py`, `signals.py` | Organisme rédacteur du rédacteur externe ; synchronisation des référents |
| `frontend/src/app/core/services/auth.service.ts`, `core/guards/auth.guard.ts` | Signaux de rôle, gardes de route |

## Tests

- `tests/integrite/test_droits_ecriture.py` (matrice d'écriture), `test_droits_deuxieme_passe.py`
- `tests/integrite/test_gestion_du_plan.py` (gérer un plan : un admin d'un autre organisme, ou un lecteur d'exploration, ne gère rien)
- `tests/integrite/test_comptes.py` (administration des comptes)
- `tests/integrite/test_routes_ecriture.py` (toute route d'écriture a une garde)

## Page d'aide liée

- API, [Authentification et permissions](../../documentation/docs/api/authentification.md)
- Notice administrateur d'une instance, [Gérer tous les utilisateurs](../../documentation/docs/admin-instance/utilisateurs.md) et [Gérer les rédacteurs généraux](../../documentation/docs/admin-instance/redacteurs-generaux.md)
- Notice référent, [Rédiger un plan en tant que rédacteur externe](../../documentation/docs/referent/redacteur-externe.md)

---

← [Mise à jour sûre](22-mise-a-jour.md) | [Index](../FONCTIONNALITES.md) | [Connexion et sessions](24-connexion.md) →
