# 04. Historique d'activité

## En bref

- `ActivityLog` trace les actions sur les entités (site, plan, utilisateur, organisme, validation, instance) : un journal permanent, consulté par entité ou par rôle.
- À ne pas confondre avec les notifications ([02](02-notifications.md)) : une notification informe un destinataire et se purge ; une activité décrit ce qui est arrivé à une entité et reste.
- La plupart des lignes viennent de signaux Django ; les gestes qu'aucun signal ne voit passent par `ActivityService`.
- Chaque ligne a une **visibilité** (`public`, `admin`, `system`) qui, avec le rôle du lecteur, décide qui la voit.
- Page `/activite` : timeline à onglets selon le rôle.

## Règles

### Ce qui est tracé

| Entité | Actions | Source |
|---|---|---|
| Site | création, modification, suppression | signaux sur `Site` |
| Plan de gestion | création, modification, suppression, changement de statut | signaux sur `PlanGestion` |
| Membre d'un site | ajout, retrait, nomination référent | signaux sur `CorRoleSite` |
| Référent de plan | ajout, retrait | `m2m_changed` sur `PlanGestion.referents` |
| Utilisateur | activation, désactivation, changement de rôle | signaux sur `Role` |
| Organisme | création, modification, suppression | signaux sur `BibOrganismes` |
| Validation | approbation, rejet | signaux sur `ValidationRequest` |
| RGPD | demande, annulation, anonymisation (`rgpd_*`) | vues RGPD ([09](09-rgpd.md)) |
| Instance (`entity_type='instance'`) | réglage de la connexion GeoNature, fournisseurs d'identité, passage du référentiel des types d'action — visibilité `system` | `apps/authentication/reglages.py`, `views_oidc.py`, `apps/plans/referentiel_actions.py` |

Les signaux sont dans `apps/core/activity_signals.py`. Pour un geste qu'ils ne voient pas (action d'une vue, réglage), écrire par `ActivityService` (`apps/core/services.py`) : `log_activity()` ou ses raccourcis `log_site_activity()`, `log_plan_activity()`, `log_user_activity()`, `log_organisme_activity()`, `log_validation_activity()`, `log_member_change()`, `log_plan_referent_change()`, `log_rgpd_activity()`.

L'anonymisation d'un compte remplace son nom et son e-mail dans l'historique par « Utilisateur anonymisé » (`Role._effacer_traces_nominatives()`, [09](09-rgpd.md)).

### Qui voit quoi

`ActivityLogViewSet.get_queryset()` (`apps/core/views.py`) :

| Lecteur | Lignes visibles |
|---|---|
| Super admin | toutes |
| Rédacteur principal | toutes, sauf `system` et `rgpd_*` |
| Admin organisme | `public` et `admin`, dans son organisme : ses sites, les plans auxquels il accède, ses comptes, lui-même |
| Autre utilisateur | `public`, liées à ses sites (`CorRoleSite`), aux plans dont il est référent, à lui-même ou faites par lui |

Les routes dédiées suivent la même borne : `rgpd` et `system` sont réservées au super admin, `validations` aux admins OG et au-dessus.

### Page `/activite`

Onglets selon le rôle : Tout, Mes sites, Mes plans, Mes droits, Notifications pour tous ; + Validations (admin OG et au-dessus) ; + RGPD, Système (super admin). « Mes droits » (`my_rights`) rassemble les changements de droits de l'utilisateur : membre ou référent d'un site ou d'un plan, activation du compte, demandes validées ou rejetées. Les lignes sont groupées par période, avec pagination par défilement ; `tabs_counts` alimente les compteurs des onglets.

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/core/models.py` (`ActivityLog`) | modèle, visibilités |
| `backend/apps/core/services.py` (`ActivityService`) | écriture |
| `backend/apps/core/activity_signals.py` | journalisation automatique |
| `backend/apps/core/views.py` (`ActivityLogViewSet`) | `/api/activity/` et ses routes `my_sites`, `my_plans`, `my_rights`, `validations`, `rgpd`, `system`, `stats`, `tabs_counts` |
| `frontend/src/app/features/activity/` | page `/activite` |
| `frontend/src/app/core/services/activity.service.ts`, `core/models/activity.model.ts` | appels et modèles ; clés `activity.*` |

## Tests

- `backend/tests/apps/core/test_activity.py` (modèle, service, API, signaux, compteurs, filtres)
- E2E : `frontend/e2e/tests/features/activity.spec.ts`

## Page d'aide liée

[La page Activité (notice utilisateur § 3.3.3)](../../documentation/docs/utilisateur/notice/en-tete.md#333-la-page-activité) · endpoints : [API › Notifications, validations et activité](../../documentation/docs/api/notifications.md)

---

← [Validations](03-validations.md) | [Index](../FONCTIONNALITES.md) | [Impersonation](05-impersonnation.md) →
