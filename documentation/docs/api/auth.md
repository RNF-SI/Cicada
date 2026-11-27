# Authentification — référence

Connexion, rafraîchissement, inscription, mot de passe et impersonation. Les règles d'usage sont décrites dans [Authentification et permissions](authentification.md) ; un exemple complet dans [Prise en main](prise-en-main.md).

| Endpoint | Accès | Rôle |
|----------|-------|------|
| `POST /api/auth/login/` | public | Jetons JWT à partir d'un identifiant ou e-mail et d'un mot de passe |
| `POST /api/auth/login-geonature/` | public | Idem avec un compte GeoNature / UsersHub, si l'instance est en mode GeoNature |
| `GET /api/auth/mode/` | public | `local` ou `geonature` : le mode de connexion par mot de passe ; `mot_de_passe` (formulaire proposé) et `fournisseurs` (boutons des fournisseurs d'identité, #690) |
| `GET /api/auth/oidc/{code}/connexion/`, `…/retour/` | public | Connexion par un fournisseur d'identité OpenID Connect (redirections) |
| `POST /api/auth/oidc/ticket/` | public | Ticket à usage unique du retour → mêmes jetons que `login/`, plus `deconnexion` |
| `/api/auth/fournisseurs-identite/`, `PATCH /api/auth/formulaire-mot-de-passe/` | super administrateur | Fournisseurs d'identité et formulaire de mot de passe. Voir [Connexion par un fournisseur d'identité](../administration/fournisseurs-identite.md) |
| `POST /api/auth/refresh/` | public | Nouveau jeton d'accès (le compte doit toujours être actif) |
| `POST /api/auth/logout/` | authentifié | Révoque le jeton de rafraîchissement |
| `GET /api/auth/me/` | authentifié | Profil de l'utilisateur connecté (dont `cgu_a_accepter`) |
| `POST /api/auth/cgu/accepter/` | authentifié (hors impersonation) | Accepte la version des CGU en vigueur (`version` = `cgu_version` de `/api/settings/`) ; 409 si elles ont changé |
| `POST /api/auth/register/` | public | Demande d'inscription (organisme existant ou à créer) |
| `GET /api/auth/registration-status/` | public | Statut d'une inscription par e-mail |
| `POST /api/auth/password-reset/`, `…/confirm/` | public | Réinitialisation du mot de passe |
| `GET /api/auth/stats/` | public | Statistiques générales affichées sur l'accueil |
| `GET /api/auth/health/` | public | Disponibilité du service d'authentification |
| `POST /api/auth/impersonate/{user_id}/` | super administrateur | Jetons de visualisation « en tant que » (lecture seule) |
| `POST /api/auth/stop-impersonation/` | super administrateur | Retour au compte d'origine |
| `GET /api/auth/impersonation-logs/` | super administrateur | Journal des sessions de visualisation |

## Référence interactive

<swagger-ui src="openapi/auth.json"/>
