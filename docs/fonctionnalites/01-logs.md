# 01. Logs

## En bref

- Trois journaux fichier, en JSON une ligne par événement : `django.log` (général), `error.log` (erreurs), `audit.log` (écritures de l'API et connexions).
- Chaque requête porte un identifiant de corrélation (`X-Correlation-ID`), repris dans toutes ses lignes et dans la réponse d'erreur.
- Les erreurs (`apps`, `django.request`, `celery`) vont **aussi** en base (`ErrorLog`), lue par *Administration › Logs d'erreurs* — production comprise (#848).
- Un super admin lit les fichiers depuis *Administration › Logs serveur* (#456).

## Règles

### Identifiant de corrélation

`RequestLoggingMiddleware` (`apps/core/middleware/logging.py`, premier des middlewares maison) reprend l'en-tête `X-Correlation-ID` reçu, ou tire un UUID. Il le range dans un thread-local (`get_correlation_id()`), que le filtre `CorrelationIdFilter` ajoute à chaque ligne, et le renvoie dans l'en-tête de la réponse. Le gestionnaire d'exceptions DRF (`apps/core/exception_handler.py`) l'ajoute au corps des réponses d'erreur : un utilisateur peut le transmettre, on retrouve alors toutes les traces de sa requête.

### Audit

`AuditMiddleware` (`apps/users/middleware.py`) écrit dans le logger `audit` **chaque** `POST`, `PUT`, `PATCH`, `DELETE` sous `/api/` : compte, e-mail, méthode, chemin, IP (`echecs.adresse()`, qui tient compte de `NUM_PROXIES`), code de réponse, et `impersonator_id` en impersonation. Il agit **après** la vue : l'utilisateur d'une requête JWT n'est connu qu'une fois DRF passé. Les écritures anonymes réussies (inscription…) ne sont pas journalisées ; les refusées le sont. Les connexions ont leur propre journal (`apps/authentication/journal_connexion.py`), dans le même fichier.

### Erreurs en base

`DatabaseLogHandler` (`apps/core/logging_handlers.py`, handler `db_errors`) écrit `ErrorLog` depuis un fil d'arrière-plan, recréé dans chaque processus (workers Celery en prefork). `production.py` redéfinit les listes de handlers : `db_errors` doit y rester sur `apps`, `django.request` et `celery`, sinon la page reste vide (#848). Purge quotidienne par `core.cleanup_old_error_logs` : 30 jours une fois acquittées, 90 sinon.

### Fichiers et rotation

Handlers `WatchedFileHandler` (#846) : plusieurs processus (gunicorn, Celery) écrivent dans les mêmes fichiers, la rotation se fait sur l'hôte (`/etc/logrotate.d/cicada`, `copytruncate`). Seule `AdminLogsView` lit ces fichiers, limitée aux noms de `_ALLOWED_LOG_FILES`. Réglages `LOG_LEVEL`, `LOG_DIR`, `LOG_SQL` : [Guide développeur](../GUIDE_DEVELOPPEUR.md). Emplacements, rotation et lecture côté serveur : [Sécurité et supervision § 7](../../documentation/docs/administration/securite-supervision.md#7-journaux).

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/core/middleware/logging.py` | identifiant de corrélation, journal des requêtes |
| `backend/apps/users/middleware.py` (`AuditMiddleware`) | `audit.log` |
| `backend/apps/core/logging_handlers.py` | handler `db_errors` → `ErrorLog` |
| `backend/apps/core/exception_handler.py` | erreurs DRF journalisées, `correlation_id` dans la réponse |
| `backend/config/settings/base.py`, `production.py` | `LOGGING` |
| `backend/apps/core/views.py` (`ErrorLogViewSet`, `AdminLogsView`) | `/api/admin/error-logs/` (acquittement), `/api/admin/logs/` (fichiers) — super admin |
| `backend/apps/core/tasks.py` | `cleanup_old_error_logs` |
| `frontend/src/app/features/admin/admin-logs/`, `admin-server-logs/` | pages *Logs d'erreurs* et *Logs serveur* ; `core/services/error-log.service.ts` (badge rafraîchi chaque minute) |

## Tests

- `backend/tests/apps/users/test_middleware.py` (`TestAuditMiddleware`)
- `backend/tests/config/test_journal_des_erreurs.py` (#848 : `db_errors` en production, fil par processus)

## Page d'aide liée

[Consulter les journaux d'erreurs et du serveur](../../documentation/docs/admin-instance/journaux.md)

---

← | [Index](../FONCTIONNALITES.md) | [Notifications](02-notifications.md) →
