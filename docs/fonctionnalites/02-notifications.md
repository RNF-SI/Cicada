# 02. Notifications

## En bref

- Une notification est une ligne `Notification` (destinataire, type, priorité, titre, message, objets liés, `action_url`), lue dans la cloche de l'en-tête.
- L'e-mail part si `send_email=True` **ou** si la priorité est `high` ou `critical` : `send_email=False` n'empêche pas l'e-mail d'une notification `high`.
- Tout e-mail est mis en file **après le commit** (`mettre_en_file_apres_commit()`, #831), puis envoyé par le worker Celery avec relances.
- Beaucoup de notifications naissent de signaux Django ; les gestes d'une vue passent par `NotificationService`.
- Les états persistants (site orphelin, plan sans site) ne font plus l'objet d'audits hebdomadaires par e-mail (#328) : ils se consultent dans *Administration › Orphelins*.

## Règles

### Créer une notification

Toujours par `NotificationService.create_notification()` (`apps/notifications/services.py`), qui crée la ligne puis met l'e-mail en file selon la règle ci-dessus. Raccourcis : `notify_validators()`, `notify_validation_result()`, `notify_other_validators()`, `notify_super_admins()`, `notify_site_orphaned()`, `notify_organisme_no_admin()`, `notify_first_login()`, `notify_site_deleted()`, `notify_plan_deleted()`, `notify_csrpn_transition()`… Les types sont la liste `Notification.NOTIFICATION_TYPES` (`apps/notifications/models.py`) ; un nouveau type s'y ajoute (migration) avant d'être émis.

| Priorité | E-mail d'office | Usage |
|---|:-:|---|
| `low`, `medium` | non | informations, associations |
| `high` | oui | demandes et résultats de validation, suppressions, circuit CSRPN |
| `critical` | oui | compte désactivé, organisme sans administrateur |

### Envoi des e-mails (#831)

- **Toute mise en file passe par `mettre_en_file_apres_commit(tache, *args)`** (`apps/notifications/tasks.py`, `transaction.on_commit`). Jamais `.delay()` dans une transaction : le worker ne verrait pas encore la notification ou le compte que l'e-mail décrit, et une transaction annulée enverrait quand même. Une file injoignable ne fait pas échouer la requête : l'échec est consigné.
- Les tâches d'envoi partagent `OPTIONS_TACHE_EMAIL` : relances espacées par `delai_relance_email()` et plafonnées par `DELAI_RELANCE_EMAIL_PLAFOND`, sous la visibilité du broker Redis (au-delà, la tâche serait redistribuée et l'e-mail partirait deux fois) ; durée de la tâche bornée. `EMAIL_TIMEOUT` borne chaque appel SMTP.
- Une notification introuvable (transaction pas encore validée) n'est relancée que quelques fois (`RELANCES_NOTIFICATION_INTROUVABLE`).
- Tâches d'envoi : `send_notification_email`, `send_registration_pending_email`, `send_registration_approved_email`, `send_registration_rejected_email`, `send_password_reset_email`.

Le worker Celery exécute ces envois : sans lui, aucun e-mail ne part. Beat ne sert qu'aux tâches planifiées (ci-dessous). Panne SMTP, délais, configuration : [administration › Envoi des e-mails](../../documentation/docs/administration/email.md).

### Signaux

- `apps/notifications/signals.py` : ajout ou retrait d'un site (`CorRoleSite`), désactivation d'un compte et changement d'organisme (`Role`), nouvelle demande de validation et son résultat, nouveau membre d'un plan (prévient ses référents, `CorRolePlan`), nouveau référent de plan (`m2m_changed` sur `PlanGestion.referents`).
- `apps/users/signals.py` : détection en temps réel — organisme sans admin (rétrogradation, désactivation ou suppression d'un admin OG), site sans utilisateur (retrait d'un membre, désactivation d'un compte), suppression d'un site ou d'un organisme.

Les seeders coupent ces signaux (`signals_disabled()`, voir [13. Données de test](13-seeders.md)).

### Qui reçoit quoi

| Événement | Destinataire | Type | E-mail |
|---|---|---|:-:|
| Nouvelle demande de validation | ses validateurs ([03](03-validations.md)) | `validation_request` (high) | oui |
| Demande approuvée / rejetée | demandeur | `validation_approved` / `validation_rejected` (high) ; inscription : `welcome` + e-mails dédiés | oui |
| Demande traitée par un autre | autres validateurs | `info` (low) ; leurs notifications de la demande passent en lues | non |
| Accès module accordé / révoqué | utilisateur | `validation_approved` / `validation_rejected` (medium) | non |
| Ajout / retrait d'un site, ajout comme référent de plan | utilisateur | `user_associated_site`, `user_removed_site`, `user_associated_plan` (medium) | non |
| Organisme ou utilisateur ajouté à un site par un référent | admins OG concernés, référents du site, super admins | `info` (medium / low) | non |
| Lien plan–site créé (validé ou direct) | référents du plan | `info` (medium) | non |
| Compte désactivé | l'utilisateur (critical, avec e-mail, **sans le motif**) ; les autres super admins (medium, dans l'application seulement) | `account_deactivated` | utilisateur : oui |
| Organisme modifié par un admin | l'utilisateur | `organisme_changed` (high) | oui |
| Site devenu orphelin | super admins, admins OG de l'organisme principal (à défaut de principal, de chaque organisme rattaché, #522) | `site_orphaned` (medium) | non |
| Organisme sans administrateur | super admins | `organisme_no_admin` (critical) | oui |
| Site / plan supprimé | référents, admins OG liés | `site_deleted`, `plan_deleted` (high) | oui |
| Plan dont le site a disparu (rejet d'une création de site) | admins OG de l'organisme, référents des plans, super admins | `plan_needs_reassignment` (high) | oui |
| Première connexion (#706) | admins OG de son organisme, à défaut super admins | `user_first_login` (low) | non |
| Étape du circuit CSRPN (#277) | référents du plan, sauf l'auteur | `plan_csrpn_transition` (high) | oui |
| Passage de référentiel (#751) | référents des plans concernés, à défaut admin OG | `referentiel_actions` puis `referentiel_actions_suivi` (medium) | au choix du passage |
| Passage de référentiel annulé (#920) | les mêmes | `referentiel_annule` (low) | non |
| Relance du super admin (#921) | les mêmes, pour les éléments encore en attente | `referentiel_actions` (medium) | oui |
| Nouvelle version de CICADA publiée (#957) | super admins actifs, une fois par version (tâche horaire, d'après le heartbeat) | `mise_a_jour_disponible` (medium) | non |
| Version de référentiel livrée, pas en service (#956) | super admins actifs, une fois par version (au démarrage qui suit la mise à jour) | `referentiel_disponible` (medium) | non |
| Demande RGPD et sa suite | voir [09. RGPD](09-rgpd.md) | `system_alert` (medium), `account_deactivated` (high) | selon priorité |

`plans_orphaned_summary` n'est plus émis (audits hebdomadaires supprimés). Depuis #908 : `account_activated` (high, donc e-mail) prévient la personne dont le compte est réactivé (`notify_user_deactivation`, `NotificationService.notify_user_reactivated()`) ; `user_removed_plan` (medium) prévient la personne retirée d'un plan (`notify_user_removed_from_plan`, `post_delete` de `CorRolePlan`), sauf quand la ligne part avec le plan ou le compte supprimé.

### Doublons

`notify_user_site_association` ignore une notification identique créée dans les 30 dernières secondes. Les alertes d'état (site orphelin, organisme sans admin) partent au changement d'état ; `_was_recently_notified()` (`apps/users/signals.py`) évite de renvoyer la même dans les 7 jours.

### La cloche

`NotificationBellComponent` (`shared/components/notification-bell/`), dans `HeaderComponent`. `NotificationService` (`core/services/notification.service.ts`) interroge `GET /api/notifications/poll/?since=` chaque minute et ne rapporte que les nouveautés. Le **badge ne compte que les notifications non lues** (#386) : ouvrir le menu les marque lues et le ramène à 0. Les validations en attente ne « se lisent » pas : elles s'affichent dans le panneau (« N demande(s) à traiter », lien vers *Administration › Validations*) et, sans notification non lue, par un point sur la cloche. « Voir tout » mène à `/activite` ([04](04-activite.md)).

### Tâches planifiées

La liste fait foi dans `CELERY_BEAT_SCHEDULE` (`backend/config/settings/base.py`) ; elle est décrite pour l'exploitant dans [Sécurité et supervision § 6](../../documentation/docs/administration/securite-supervision.md#6-tâches-planifiées). Celles de ce domaine : `cleanup_old_notifications` (notifications **lues** de plus de 90 jours) et `cleanup_expired_pending_users` (inscriptions en attente depuis plus de 30 jours → `expired`, `PendingUser` supprimé). `process_deletion_requests` existe encore mais n'est plus planifiée ([09](09-rgpd.md)).

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/notifications/models.py` | `Notification` (types, priorités) |
| `backend/apps/notifications/services.py` | `NotificationService` (création, destinataires) |
| `backend/apps/notifications/tasks.py` | envoi des e-mails, relances, nettoyages |
| `backend/apps/notifications/signals.py`, `backend/apps/users/signals.py` | notifications automatiques, alertes d'état |
| `backend/apps/notifications/views.py` (`NotificationViewSet`) | `/api/notifications/` (liste, `poll`, `count`, lecture) |
| `backend/apps/notifications/templates/` | gabarits des e-mails |
| `frontend/src/app/core/services/notification.service.ts` | polling, compteurs |
| `frontend/src/app/shared/components/notification-bell/` | cloche et panneau |

## Tests

- `backend/tests/apps/notifications/test_envoi_apres_commit.py` (#831)
- `backend/tests/apps/notifications/test_services.py`, `test_signals.py`, `test_signals_full.py`, `test_tasks.py`, `test_views.py`
- `backend/tests/apps/notifications/test_email_integration.py` (marqueur `email_integration`, envoi réel vers Mailpit)

## Page d'aide liée

[Les notifications (notice utilisateur § 3.3.2)](../../documentation/docs/utilisateur/notice/en-tete.md#332-les-notifications) · exploitation : [Envoi des e-mails](../../documentation/docs/administration/email.md) · endpoints : [API › Notifications, validations et activité](../../documentation/docs/api/notifications.md)

---

← [Logs](01-logs.md) | [Index](../FONCTIONNALITES.md) | [Validations](03-validations.md) →
