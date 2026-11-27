# 24. Connexion et sessions

Comment on entre dans CICADA, combien de temps on y reste, et ce qui ferme une session. Côté code ; la mise en service d'un mode de connexion est décrite dans la documentation d'exploitation (liens en fin de page).

## En bref

| Mode | Qui vérifie le mot de passe | Réglage |
|------|-----------------------------|---------|
| **Local** | CICADA (comptes `Role`) | défaut |
| **GeoNature / UsersHub** (#689, #764) | CICADA, en lisant la base UsersHub en lecture seule | *Administration › Paramètres › Connexion* (#769) |
| **Fournisseur OpenID Connect** (#690 : Keycloak, Entra ID…) | le fournisseur ; CICADA ne voit jamais le mot de passe | même onglet, un ou plusieurs fournisseurs, en plus du mode local ou GeoNature |

Quel que soit le mode, la connexion aboutit au même couple de jetons JWT (`reponse_connexion()`, `apps/authentication/serializers.py`).

## Règles

### Réglages de connexion

- **Toute lecture passe par `apps/authentication/reglages.py`** (`actuels()`, une requête, sans redémarrage). Ne pas lire `settings.AUTH_PROVIDER`, `settings.USERSHUB_DB_*` ni `settings.GEONATURE_AUTH_*` ailleurs.
- Le **mode** choisi à l'écran prime sur `AUTH_PROVIDER` : l'installeur écrit toujours `local`.
- Les autres champs viennent du `.env` quand ils y sont renseignés. Ils sont alors verrouillés à l'écran ; une modification est refusée en 409 `valeur_environnement`.
- Mots de passe et secrets (base UsersHub, client OIDC) sont chiffrés en base (Fernet, clé dérivée de `SECRET_KEY`) et jamais renvoyés par l'API.
- Activer un mode est refusé s'il enfermerait dehors le super admin qui l'active (409 `enfermement`), ou si le test de connexion échoue (`test_echoue`). Secours en ligne de commande : `manage.py connexion_locale`.
- Chaque changement de réglage s'écrit dans le journal de l'instance (`ActivityLog`, `entity_type='instance'`, visibilité `system`).

### GeoNature / UsersHub

- CICADA refait la vérification de pypnusershub en lisant la base UsersHub : identifiant, empreinte bcrypt ou md5, profil sur l'application (`GEONATURE_AUTH_CODE_APPLICATION`, direct ou via un groupe), fiche d'organisme. C'est la seule façon de vérifier un compte : l'ancienne vérification par l'API GeoNature est retirée (#764), car GeoNature n'y contrôlait que le droit sur lui-même.
- Rattachement au compte et à l'organisme CICADA : `compte_pour()` et `organisme_pour()` (`providers/usershub.py`).
- Mode GeoNature sans base configurée : avertissement `authentication.W004` au démarrage, connexion en 503. Base distante sans chiffrement exigé : `authentication.W005`.
- En mode GeoNature, les routes locales (connexion par mot de passe CICADA, mot de passe oublié, inscription) sont fermées : `ConnexionLocaleActive`, `InscriptionLocaleOuverte` (`providers/__init__.py`).
- Un compte retiré ou désactivé dans UsersHub est refusé au rafraîchissement suivant de sa session.

### Fournisseurs OpenID Connect

- Modèle `FournisseurIdentite` ; règles dans `apps/authentication/providers/oidc.py`, sans bibliothèque OIDC (`requests` + PyJWT).
- Code d'autorisation + PKCE S256 ; `state`, `nonce` et vérificateur dans un cookie signé lié au navigateur ; id_token validé (JWKS, émetteur, audience, expiration, nonce).
- Rattachement (`compte_pour()`) : d'abord le lien `CompteFournisseur` (identité `sub`), puis le compte de même adresse e-mail, sauf si le fournisseur la dit non vérifiée (`email_verified: false`), sinon création d'un simple utilisateur sans organisme si le fournisseur l'autorise. Un compte désactivé, anonymisé ou en attente est refusé. **Les droits CICADA ne sont jamais modifiés** par le fournisseur.
- **Jamais de JWT dans une adresse** : le retour remet un ticket signé à usage unique, lié au navigateur par un second cookie, que `/auth/retour` (`SsoRetourComponent`) échange contre les jetons.
- Masquer le formulaire de mot de passe (`ConnexionGeoNature.formulaire_mot_de_passe`) ferme aussi mot de passe oublié, inscription locale et changement de mot de passe ; refusé sans fournisseur actif ou si le super admin n'y est pas relié (409 `enfermement`).
- Erreurs du retour : `/auth/login?sso_erreur=<code>`, libellés `auth.login.sso.erreurs.*`.

### Sessions JWT

- Jeton d'accès court, renouvelé seul par `auth.interceptor.ts` sur un 401. Jeton de rafraîchissement avec rotation et liste de révocation : la déconnexion révoque, changer son mot de passe ferme les autres sessions (`CHECK_REVOKE_TOKEN`).
- **Durée absolue d'une session** (`JWT_SESSION_DUREE_MAX_JOURS`, #856) : claims `session_debut` et `session_fin` posés par `sessions.ouvrir()` et recopiés par la rotation. **Tout nouvel émetteur de jetons doit passer par `ouvrir()`** (ou `reponse_connexion()`) : un jeton sans ces claims ne se rafraîchit pas.
- Le rafraîchissement (`RafraichissementSerializer`, `apps/authentication/sessions.py`) refuse aussi un compte désactivé, un jeton antérieur à un changement de mot de passe et, en mode GeoNature, un compte retiré de UsersHub.
- Compte désactivé (`Role.active = False`) : refusé dès la requête suivante (`regles.compte_autorise()`, appliqué par `JWTAuthentificationActivite.get_user`). Django et simplejwt ne lisaient que `is_active`.
- **Côté écran** : seul un refus du rafraîchissement (400, 401, 403 : `sessionRefusee()`, `auth.service.ts`) clôt la session et renvoie à `/auth/login?raison=session-expiree`. Une coupure réseau ou une erreur 5xx ne déconnecte jamais. `SessionEcheanceService` prévient avant `session_fin` (`AuthService.finDeSession()`).
- Impersonation : jetons propres, une heure au plus, lecture seule — voir [05. Impersonnation](05-impersonnation.md).

### Essais de connexion

- Limite par adresse (throttle `auth`). L'adresse est lue derrière les proxys selon `NUM_PROXIES` : sans ce réglage, le client choisissait son adresse.
- Limite **par compte** (`apps/authentication/echecs.py`) en deux compteurs : trop d'échecs d'une adresse sur un compte la ferment pour ce compte ; au-delà d'un seuil d'échecs répartis, seules les adresses fautives sont refusées. Le titulaire entre toujours depuis une adresse sans échec : personne ne peut enfermer dehors un compte dont il connaît l'adresse. La réinitialisation du mot de passe efface les compteurs.
- Chaque connexion ou refus est écrit dans `audit.log` (`journal_connexion.py`).

### Mots de passe locaux

Validateurs Django, longueur minimale relevée (`AUTH_PASSWORD_VALIDATORS`) ; lien de réinitialisation valable une heure (`PASSWORD_RESET_TIMEOUT`), envois limités par compte.

### Dernière activité (#771)

`Role.derniere_activite` est posée par l'authentification de l'API (`JWTAuthentificationActivite`, classe par défaut de DRF), au plus une écriture par quart d'heure, jamais en impersonation, par `update()` (ni signal ni journal). La liste des utilisateurs l'affiche, avec repli sur `last_login` : la session se rafraîchit seule, `last_login` ne bouge plus. L'extension `JWTAuthentificationActiviteScheme` garde le schéma OpenAPI `jwtAuth`.

### Conditions générales d'utilisation (#746)

- Texte : `SiteConfiguration.cgu_texte` (Markdown, texte par défaut dans `apps/core/cgu.py`). `cgu_version` est renouvelée à chaque modification du texte (`SiteConfigurationUpdateSerializer.update`).
- `Role.doit_accepter_cgu()` alimente `cgu_a_accepter` dans `/api/auth/me/` et la réponse de connexion. Acceptation : `POST /api/auth/cgu/accepter/` avec la version lue (409 si le texte a changé, 403 en impersonation).
- Front : `CguGateComponent` (`shared/components/cgu-gate/`), monté dans `app.component.html`. **Pas une MatDialog** : `AppComponent` ferme les modales à chaque navigation. Rendu Markdown échappé par `renderMarkdown()` (`shared/utils/markdown.utils.ts`) ; page publique `/cgu`.
- Le blocage est côté interface : l'API n'est pas verrouillée.

## Où dans le code

| Sujet | Backend | Frontend |
|-------|---------|----------|
| Connexion, jetons | `apps/authentication/serializers.py`, `views.py`, `sessions.py`, `regles.py`, `activite.py` | `core/services/auth.service.ts`, `core/interceptors/auth.interceptor.ts`, `core/services/session-echeance.service.ts` |
| Réglages de connexion | `reglages.py`, modèles `ConnexionGeoNature`, `FournisseurIdentite`, `CompteFournisseur` | `features/admin/admin-settings/connexion-geonature/`, `…/fournisseurs-identite/` |
| UsersHub | `providers/usershub_base.py`, `providers/usershub.py`, `checks.py`, commandes `verifier_usershub`, `connexion_locale` | `features/auth/login.component.*` |
| OIDC | `providers/oidc.py`, `views_oidc.py` | `features/auth/sso-retour.component.ts` |
| CGU | `apps/core/cgu.py`, `accepter_cgu_view` | `shared/components/cgu-gate/` |

## Tests

`tests/integration/test_api_auth.py` (jetons, sessions, essais), `test_api_connexion_usershub_base.py` (vrai schéma UsersHub créé dans la base de test), `test_api_connexion_geonature.py`, `test_connexion_oidc.py` (fournisseur simulé, vraie clé RSA), `test_cgu.py`, `tests/apps/authentication/test_derniere_activite.py`, `tests/integrite/test_comptes.py`.

## Pages d'aide liées

- [Connexion par GeoNature / UsersHub](../../documentation/docs/administration/connexion-geonature.md) : compte de lecture, `cicada-usershub-lecture`, base distante, comptes existants.
- [Connexion par Keycloak et autres fournisseurs](../../documentation/docs/administration/fournisseurs-identite.md) : réglage d'un fournisseur, sécurité, API.
- [API › Authentification et permissions](../../documentation/docs/api/authentification.md).

---

← [Rôles et droits](23-droits.md) | [Index](../FONCTIONNALITES.md)
