# 05. Impersonation

## En bref

- Un super admin « devient » un autre utilisateur pour voir l'application comme lui : diagnostic, vérification des droits.
- Jamais un autre super admin, jamais soi-même.
- Session **en lecture seule côté serveur** (hors développement), **une heure au plus**, close par « Arrêter » ou la déconnexion.
- Chaque session est consignée (`ImpersonationLog` : auteur, cible, IP, navigateur, motif, début, fin) ; chaque tentative d'écriture va dans `audit.log` avec `impersonator_id` ([01](01-logs.md)).
- Les jetons du super admin sont révoqués au départ : le navigateur ne les garde pas.

## Règles

### Démarrer, arrêter

- `POST /api/auth/impersonate/<id>/` (`start_impersonation_view`) : refusé hors super admin (403), sur soi-même (400) ou sur un super admin (403). Crée l'`ImpersonationLog` (motif `reason` facultatif), révoque le jeton de rafraîchissement du super admin transmis (`refresh`), puis émet des jetons pour la cible qui portent `impersonator_id` et `impersonation_log_id`.
- `POST /api/auth/stop-impersonation/` (`stop_impersonation_view`) : lit l'auteur dans le jeton, clôt le journal, émet de nouveaux jetons pour le super admin — s'il est toujours super admin actif. Le jeton d'impersonation est refusé dès la requête suivante.
- `GET /api/auth/impersonation-logs/` : historique, super admin.

### Contrôle à chaque requête

`impersonation_refusee()` (`apps/authentication/sessions.py`) refuse le jeton si la session est arrêtée, a dépassé `DUREE_IMPERSONATION` (1 h), ou si son auteur n'est plus super admin actif. L'utilisateur impersonné n'en sait rien ; sa « dernière activité » n'est pas mise à jour ([24](24-connexion.md)).

### Lecture seule

`refuser_ecriture_en_impersonation()` (`apps/authentication/activite.py`) refuse tout `POST`, `PUT`, `PATCH`, `DELETE` fait avec un jeton d'impersonation, sauf `ECRITURES_EN_IMPERSONATION` (`stop-impersonation`, `refresh`, `logout`) : un appel direct ne peut pas écrire au nom de la personne. Le réglage `IMPERSONATION_ECRITURE` lève ce blocage — vrai par défaut dans `settings/development.py` seulement. Accepter les CGU est aussi refusé (403). Pour corriger une donnée, utiliser son propre compte.

### Côté interface

L'interface applique la même règle pour prévenir **avant** l'envoi, sans être une protection :

- `impersonation.interceptor.ts` bloque les écritures (mêmes exceptions) et renvoie un 403 local avec un message, sauf si `environment.allowImpersonationModifications` (vrai dans `environment.ts`, faux dans `environment.prod.ts`) ;
- `ImpersonationGuardService` expose `isReadOnly`, `canModify` et `checkCanModify()` : désactiver un bouton par `[disabled]="!canModify()"`, ou appeler `checkCanModify()` au début d'une action ;
- l'en-tête affiche une bannière « Vous impersonnez … », rouge avec la mention « Mode lecture seule » quand les écritures sont bloquées.

Sécurité vue par l'exploitant : [Sécurité et supervision § 1](../../documentation/docs/administration/securite-supervision.md#impersonation).

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/authentication/views.py` | `start_impersonation_view`, `stop_impersonation_view`, `impersonation_logs_view` |
| `backend/apps/authentication/sessions.py` | `DUREE_IMPERSONATION`, `impersonation_refusee()` |
| `backend/apps/authentication/activite.py` | lecture seule, pas de « dernière activité » |
| `backend/apps/authentication/models.py` (`ImpersonationLog`) | journal (`ccd_commons.t_impersonation_log`) |
| `frontend/src/app/core/interceptors/impersonation.interceptor.ts` | blocage préventif des écritures |
| `frontend/src/app/core/services/impersonation-guard.service.ts` | signaux pour les composants |
| `frontend/src/app/shared/components/header/` | bannière |

## Tests

- `backend/tests/integration/test_api_auth.py` (démarrage, arrêt, refus, lecture seule)
- `backend/tests/apps/authentication/test_derniere_activite.py` (jamais en impersonation)
- `backend/tests/integrite/test_comptes.py`
- E2E : `frontend/e2e/tests/features/impersonation.spec.ts`

## Page d'aide liée

[Voir l'application comme un utilisateur (notice administrateur d'instance § 6.2.4)](../../documentation/docs/admin-instance/utilisateurs.md#624-voir-lapplication-comme-un-utilisateur-impersonation)

---

← [Historique d'activité](04-activite.md) | [Index](../FONCTIONNALITES.md) | [Modules](06-modules.md) →
