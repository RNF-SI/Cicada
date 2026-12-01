# 03. Validations

## En bref

- Une `ValidationRequest` est une demande qu'une autre personne doit approuver : inscription, accès à un site ou à un plan, création de site, lien site–organisme, changement de rôle d'un admin, accès à un module…
- Statuts : `pending` → `approved` / `rejected` / `cancelled` (par le demandeur) / `expired` (inscription restée 30 jours sans réponse).
- Les validateurs d'une demande sont **tous notifiés en même temps** ; le premier qui répond clôt la demande. Sans validateur trouvé, ce sont les super admins.
- Quand le demandeur a déjà le droit de faire le geste, sa demande est approuvée d'office et reste tracée.
- On ne valide jamais sa propre demande (sauf le super admin).

## Règles

Toutes les règles sont dans `ValidationService` (`apps/notifications/services.py`) : validateurs (`get_validators_for_request()`, `can_validate_request()`), approbation par type (`approve_*`), rejet (`reject_request()`), auto-approbation (`try_auto_approve()`). Ne pas les réécrire dans une vue.

### Types, validateurs et effet

| Type | Qui la crée | Validateurs | Si approuvée |
|---|---|---|---|
| `user_registration` | visiteur (`/auth/register`) | admins OG de l'organisme demandé, à défaut super admins | compte `Role` créé depuis `PendingUser`, e-mail de bienvenue |
| `organisme_creation` (#679) | visiteur, avec l'inscription | super admins | organisme créé et rattaché à l'inscription liée |
| `site_access` | utilisateur connecté (option « comme référent ») | référents validés du site + admins OG de ses organismes gestionnaires | `CorRoleSite` (référent si demandé) |
| `referent_validation` | utilisateur déjà lié au site | mêmes validateurs que `site_access` | `CorRoleSite.referent` et `referent_valid` à vrai |
| `plan_access` | utilisateur connecté, rédacteur externe (option `request_as_referent`) | référents du plan + référents validés de ses sites + admins OG gestionnaires | `CorRolePlan` (référent ou membre) |
| `plan_site_link` | référent ou membre du plan, référent ou membre du site, admin OG | demandeur référent du plan → référents validés du site + admins OG gestionnaires ; sinon → référents du plan | `CorSitePg` ; référents du plan notifiés |
| `site_creation` | tout utilisateur connecté | admins OG de son organisme **et** super admins | site activé, créateur lié (référent ou non), organisme lié — voir [07](07-sites.md) |
| `site_org_link` | utilisateur, pour un site d'un autre organisme | admins OG de **son** organisme **et** super admins | `CorOgSite` non principal |
| `site_org_unlink` | référent ou gestionnaire du site | admins OG de l'organisme à retirer, à défaut super admins | `CorOgSite` supprimé |
| `admin_promotion`, `admin_demotion` | admin OG (comptes de son organisme) | super admins seulement | `role_level` changé |
| `admin_deactivation` | admin OG, pour un autre admin OG | super admins seulement | compte désactivé |
| `module_access` | utilisateur connecté | super admins (repli) | accès au module ([06](06-modules.md)) |
| `invite_org_to_site`, `invite_user_to_site` | — | — | **obsolètes** : l'invitation est devenue directe, types gardés pour l'historique |

**Justification** : exigée par l'API pour `site_access` et `site_org_link` (`request_access`, `request_org_link` : 400 `{"justification": …}` si vide ou blanche, #908), et par la fenêtre de demande dès qu'un site est en jeu (`justificationRequise`) ; facultative pour `plan_access` seul.

Un **super admin** qui demande une promotion ou une rétrogradation l'applique directement (`apply_admin_role_change()`, #655) : il est le validateur final, la trace reste une demande déjà approuvée. De même, il accorde ou révoque un accès module sans demande (`grant_module_access`, `revoke_module_access`).

### Auto-approbation

`try_auto_approve()` crée puis approuve d'office, avec le demandeur pour validateur, les types `AUTO_APPROVABLE_TYPES` (`site_access`, `referent_validation`, `site_org_link`, `site_org_unlink`, `plan_site_link`) :

- super admin et rédacteur principal : toujours ;
- admin OG : si son organisme gère le site visé (lien site–organisme : s'il s'agit de son organisme) ;
- autre utilisateur : jamais. Exception dans la vue `request_plan_site_link` : le référent du plan qui gère aussi le site (`can_manage_site`) lie directement.

Une création de site est validée d'office quand le créateur figure parmi ses validateurs (admin OG, super admin) : voir [07](07-sites.md).

### Traitement

- `approve` et `reject` verrouillent la demande (`select_for_update`) dans une transaction : un second validateur reçoit **409** « déjà traitée par … ».
- Le rejet exige un commentaire (`ValidationRejectSerializer`), transmis au demandeur.
- Le validateur d'un accès (site, plan, création de site) peut accorder un simple accès à qui demandait d'être référent (`override_referent`). L'interface ouvre alors le détail au lieu d'approuver d'un clic.
- Approuver ou rejeter notifie le demandeur et les autres validateurs, dont les notifications de la demande passent en lues ([02](02-notifications.md)).
- Inscription : un rejet garde le `PendingUser` (historique) et envoie l'e-mail de rejet après commit. L'inscription et la création d'organisme liée vont de pair : l'inscription n'aboutit qu'après l'organisme (`pending_organisme_creation()`), rejeter l'une rejette l'autre.
- Rejet d'une création de site : les plans déjà rattachés au site sont signalés (`notify_plans_need_reassignment()`).

### Inscription

Écrans `/auth/register` puis `/auth/registration-pending`. Fermée quand la connexion locale l'est (`InscriptionLocaleOuverte`, voir [24. Connexion et sessions](24-connexion.md)) ; `SiteConfiguration.inscription_url_externe` peut la renvoyer vers un formulaire externe ([11](11-configuration.md)). Sans réponse, `cleanup_expired_pending_users` la passe en `expired` au bout de 30 jours.

### Rédacteur externe (#700)

Il n'a aucun plan par défaut : il trouve le plan par `GET /api/plans/plans/recherche-acces/?q=` (métadonnées seulement, plans archivés exclus) et demande un accès en saisie (`plan_access` + `request_as_referent`). Un référent du plan peut aussi l'ajouter directement (#714, #737). Règles du rôle : [23. Rôles et droits](23-droits.md).

### Qui voit quelles demandes

`get_pending_requests_for_user()` et `get_all_requests_for_user()` (validateurs calculés une fois par groupe de demandes de même type et de même cible, `validateurs_par_demande()` ; un nouveau critère d'un `_get_*_validators` s'ajoute à `CHAMPS_DES_VALIDATEURS`, #908) : le super admin voit tout ; les autres, les demandes en attente qu'ils peuvent valider, celles qu'ils ont traitées et, pour un admin OG, celles qui visent son organisme (`requested_organisme`). Chacun voit les siennes (`my-requests`). Le demandeur annule la sienne tant qu'elle est en attente (`cancel`, sous le même verrou qu'`approve` / `reject`, #838). Une seule demande **en attente** par (demandeur, type, cibles) : contrainte `demande_en_attente_unique` (409 si deux envois simultanés).

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/notifications/models.py` | `ValidationRequest` (`REQUEST_TYPES`, `STATUS_CHOICES`), `PendingUser` |
| `backend/apps/notifications/services.py` | `ValidationService` (validateurs, approbations, rejet, auto-approbation) |
| `backend/apps/notifications/views.py` (`ValidationRequestViewSet`) | `/api/validations/` : `approve`, `reject`, `cancel`, `pending_count`, `my_requests`, `request_plan_access`, `request_plan_site_link`, `request_admin_*`, `request_module_access`, `grant_module_access`, `revoke_module_access` ; `PublicRegistrationView` |
| `backend/apps/users/viewsets_org_sites.py` | demandes liées aux sites (`request_access`, `request_referent`, `request_org_link`, création) |
| `frontend/src/app/features/admin/admin-validations/` | *Administration › Validations* (filtres, détail, approuver / rejeter) |
| `frontend/src/app/features/my-requests/` | « Mes demandes » de l'utilisateur |
| `frontend/src/app/core/services/validation.service.ts` | appels API |

## Tests

- `backend/tests/integration/test_api_validations.py` (types, liste, workflow, accès plan, inscription)
- `backend/tests/integration/test_api_validations_full.py` (lien plan–site direct ou validé, accès module, changements de rôle admin)
- `backend/tests/integration/test_api_site_org_unlink.py`, `test_validations_erreurs.py`
- E2E : `frontend/e2e/tests/admin/validations.spec.ts`, `validation-workflow.spec.ts`

## Page d'aide liée

[Traiter les validations (notice administrateur d'organisme § 5.6)](../../documentation/docs/admin-organisme/validations.md) · endpoints : [API › Notifications, validations et activité](../../documentation/docs/api/notifications.md)

---

← [Notifications](02-notifications.md) | [Index](../FONCTIONNALITES.md) | [Historique d'activité](04-activite.md) →
