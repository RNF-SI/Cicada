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
- Le **mode** (`ConnexionGeoNature.mode`) l'emporte sur `AUTH_PROVIDER` dès qu'il a été choisi à l'écran ou par `connexion_locale` ; vide, `AUTH_PROVIDER` s'applique. L'installeur écrit `AUTH_PROVIDER=geonature` quand ce mode est choisi à l'installation, `local` sinon.
- Le mot de passe du compte de lecture vient du `.env` dès que `USERSHUB_DB_PASSWORD` y est non vide ; `USERSHUB_DB_SSLROOTCERT`, `GEONATURE_AUTH_TIMEOUT` et `USERSHUB_DB_SCHEMA` ne se lisent que dans `settings`.
- Les autres champs viennent du `.env` quand ils y sont renseignés. Ils sont alors verrouillés à l'écran ; une modification est refusée en 409 `valeur_environnement`.
- Mots de passe et secrets (base UsersHub, client OIDC) sont chiffrés en base (Fernet, clé dérivée de `SECRET_KEY`) et jamais renvoyés par l'API.
- Activer un mode est refusé s'il enfermerait dehors le super admin qui l'active (409 `enfermement`), ou si le test de connexion échoue (`test_echoue`). Secours en ligne de commande : `manage.py connexion_locale`.
- Chaque changement de réglage s'écrit dans le journal de l'instance (`ActivityLog`, `entity_type='instance'`, visibilité `system`).

### GeoNature / UsersHub

- CICADA refait la vérification de pypnusershub en lisant la base UsersHub : identifiant, empreinte bcrypt ou md5, profil sur l'application (`GEONATURE_AUTH_CODE_APPLICATION`, direct ou via un groupe), fiche d'organisme. C'est la seule façon de vérifier un compte : l'ancienne vérification par l'API GeoNature est retirée (#764), car GeoNature n'y contrôlait que le droit sur lui-même.
- Lecture (`providers/usershub_base.py`), comme pypnusershub 3.3 mais sur l'application CICADA :
  1. compte retrouvé par son `identifiant` (`utilisateurs.t_roles`, hors groupes ; un identifiant porté par plusieurs comptes est refusé, comme pypnusershub) ;
  2. mot de passe : bcrypt (`pass_plus`), sinon ancien md5 (`pass`). pypnusershub réécrit un md5 juste en bcrypt ; CICADA non (lecture seule) ;
  3. profil sur l'application `GEONATURE_AUTH_CODE_APPLICATION`, porté par le compte ou un de ses groupes (`cor_role_app_profil` + `cor_roles`) — sinon 403 « n'a pas accès à CICADA » ;
  4. fiche de l'organisme dans `bib_organismes` (dont `uuid_organisme`).
- **Pourquoi pas l'API GeoNature** : `POST <API>/auth/login` ne contrôle jamais le droit sur une autre application que GeoNature. Avec pypnusershub ≤ 3.2.x il ne contrôle rien (bug du filtre par application : tout compte dont le mot de passe est bon entre) ; avec ≥ 3.3.0, il contrôle le droit sur **GeoNature** (son `CODE_APPLICATION`), l'`id_application` transmis devant seulement exister. Aucune route de GeoNature ne contrôle le droit sur une autre application, et pypnusershub (Flask) ne s'intègre pas à Django.
- Rattachement au compte et à l'organisme CICADA : `compte_pour()` et `organisme_pour()` (`providers/usershub.py`). Compte retrouvé par `Role.usershub_id_role` (migration `users/0012`), sinon par email, sinon créé (rôle « utilisateur », actif, sans mot de passe utilisable). Organisme retrouvé par `uuid_organisme`, sinon créé ; le compte y est rattaché (UsersHub fait foi), sauf organisme exclu (sans organisme) ou absent de `bib_organismes` (inchangé). Email déjà porté par un compte relié à un autre `id_role` : 409.
- **Pourquoi l'uuid de l'organisme** : `id_organisme` est une séquence propre à chaque base ; `uuid_organisme` est conservé quand les organismes sont repris de GeoNature. C'est la seule clé commune. Une instance dont des organismes ont été créés à la main avant la bascule doit les réaligner sur l'uuid de UsersHub, sinon la première connexion crée un doublon.
- Compte de lecture : `cicada-usershub-lecture` (`packaging/debian/usr/bin/`, SQL inclus), droits colonne par colonne. Toute colonne lue par le backend doit être accordée par le script : `test_le_test_du_formulaire_lit_les_memes_colonnes_que_le_script` (`packaging/tests/test_install_service.py`). L'écran génère la commande (`commandeCompteLecture()`, `core/services/connexion-geonature.service.ts`, script téléchargé depuis la branche `main`) ; l'installateur web la sert aussi (`/usershub-lecture.sh`) tant qu'il tourne.
- Test et bilan des comptes : `diagnostiquer()` et `bilan_des_comptes()` (`usershub_base.py`), partagés par « Tester » (`reglages.tester()`) et `verifier_usershub`.
- Mode GeoNature sans base configurée : avertissement `authentication.W004` au démarrage, connexion en 503. Base distante sans chiffrement exigé : `authentication.W005`.
- En mode GeoNature, les routes locales (connexion par mot de passe CICADA, mot de passe oublié, inscription) sont fermées : `ConnexionLocaleActive`, `InscriptionLocaleOuverte` (`providers/__init__.py`).
- Un compte retiré ou désactivé dans UsersHub est refusé au rafraîchissement suivant de sa session.

### Fournisseurs OpenID Connect

- Modèle `FournisseurIdentite` ; règles dans `apps/authentication/providers/oidc.py`, sans bibliothèque OIDC (`requests` + PyJWT).
- Code d'autorisation + PKCE S256 ; `state`, `nonce` et vérificateur dans un cookie signé lié au navigateur ; id_token validé (JWKS, émetteur, audience, expiration, nonce).
- Rattachement (`compte_pour()`) : d'abord le lien `CompteFournisseur` (identité `sub`), puis le compte de même adresse e-mail, sauf si le fournisseur la dit non vérifiée (`email_verified: false`), sinon création d'un simple utilisateur si le fournisseur l'autorise. Un compte désactivé, anonymisé ou en attente est refusé. **Les droits CICADA ne sont jamais modifiés** par le fournisseur, aux deux exceptions suivantes près, chacune réglée sur le fournisseur et décochée par défaut.
- **Organisme transmis par le fournisseur** (`providers/oidc_organismes.py`, réglages `FournisseurIdentite.reprendre_organisme` et `creer_organismes`) : première exception. Un compte **sans organisme** reçoit, **une seule fois** par lien (`CompteFournisseur.organisme_pose_le` : retiré ensuite dans CICADA, il ne revient pas), l'organisme que disent les revendications `uuid_organisme`, `nom_organisme` et `id_organisme` du jeton (valeur ou liste ; avec Keycloak, attributs du groupe de l'organisme, hérités par ses membres). L'organisme CICADA est celui de même `uuid_organisme`, sinon celui déjà relié (`BibOrganismes.additional_data['organismes_fournisseur']`, où est retenu ce que le fournisseur transmet), sinon celui de même nom sans casse, accents ni ponctuation (`cle_nom()`). Plusieurs organismes transmis ou plusieurs organismes de ce nom : aucun n'est choisi. Organisme inconnu : créé avec l'uuid et le nom transmis si `creer_organismes`, sinon compte laissé sans organisme. Ces cas préviennent les super admins (`NotificationService.notify_organisme_fournisseur()`, une fois par compte et par constat). Un compte qui a un organisme n'est jamais touché, ni le nom d'un organisme existant.
- **Sites transmis par le fournisseur** (`providers/oidc_sites.py`, réglage `FournisseurIdentite.reprendre_sites`) : seconde exception. Le compte est rattaché (`CorRoleSite`) aux sites que liste une revendication du jeton, **une seule fois** par lien (`CompteFournisseur.sites_poses_le`, daté à la première connexion où au moins un site a pu être rattaché) : ensuite le fournisseur n'est plus écouté pour ce compte, un rattachement retiré dans CICADA ne revient pas et un site ajouté plus tard chez le fournisseur se rattache dans CICADA. Rien n'est propre à un fournisseur : `revendication_sites` dit où lire (`groups` par défaut, chemin pointé admis), `modele_site` et `modele_site_referent` la forme d'une valeur, `{code}` tenant la place du code du site (`/reserves/{code}`, `/reserves/{code}/referent` ; modèle de référent vide = aucun référent), `champ_site` le champ comparé sans casse (`id_local` ou `id_inpn`). Une personne du groupe des référents devient référente **validée**, même déjà simple membre ; le fournisseur ne retire ni ne rétrograde jamais. Seuls les sites actifs sont rattachés ; code inconnu ou porté par plusieurs sites : ce site est laissé, les super admins sont prévenus une fois par fournisseur et par code (`NotificationService.notify_site_fournisseur()`). Un rédacteur externe n'est jamais rattaché. La personne est prévenue de chaque rattachement et le journal du site le trace, par les signaux habituels de `CorRoleSite`.
- **Jamais de JWT dans une adresse** : le retour remet un ticket signé à usage unique, lié au navigateur par un second cookie, que `/auth/retour` (`SsoRetourComponent`) échange contre les jetons.
- **Application installée** (extension QGIS, RFC 8252) : elle ne lit pas le cookie du navigateur. Elle démarre la connexion par `connexion/?application=<port>&defi=<S256(vérificateur)>` (`application_sure()` : port 1024–65535, défi de 43 caractères, sinon `sso_erreur=application_invalide`) ; le fournisseur revient sur CICADA comme d'habitude — **aucune adresse de retour en plus à déclarer** — puis CICADA redirige vers `http://127.0.0.1:<port>/?ticket=…`, ou `?erreur=<code>` pour un refus (sans passer par la fin de session du fournisseur). Ce ticket est lié au défi (`emettre_ticket(defi=)`) et s'échange avec `verificateur` au lieu du cookie (`lire_ticket(verificateur=)`) ; un ticket émis pour le navigateur exige toujours son cookie.
- Changer son mot de passe (#902) : carte « Mot de passe » du profil, affichée si `auth_provider` renvoie `mot_de_passe_modifiable` (`connexion_locale_active()`) ; `change_password` exige l'ancien et renvoie de nouveaux jetons (`reponse_connexion()`) : la session en cours continue, les autres sont fermées (`CHECK_REVOKE_TOKEN`). Les validateurs reçoivent le compte partout (réinitialisation, changement, inscription, création : compte provisoire) ; `UserAttributeSimilarityValidator` compare à `email`, `identifiant`, `nom_role`, `prenom_role`.
- Masquer le formulaire de mot de passe (`ConnexionGeoNature.formulaire_mot_de_passe`) ferme aussi mot de passe oublié, inscription locale et changement de mot de passe ; refusé sans fournisseur actif ou si le super admin n'y est pas relié (409 `enfermement`).
- Rôles lus dans l'id_token, le jeton d'accès (signature vérifiée, audience non) et, seulement quand l'id_token ne porte pas l'email ou le prénom, dans `userinfo` (`roles_de()` : `roles`, `groups` et leur dernier segment, `realm_access.roles`, `resource_access.<client>.roles`).
- Liens d'identité : `CompteFournisseur` (`ccd_commons.cor_compte_fournisseur`, `sub`), effacés par `anonymize()`. Le `code` d'un fournisseur ne change plus dès qu'un compte y est lié (il entre dans l'adresse de retour) ; adresse de retour et adresse après déconnexion calculées par `racine_publique()` (`identite.url_publique()`, à défaut l'hôte de la requête).
- **Session revérifiée chez le fournisseur** : au retour, `ouvrir_session()` garde le jeton de rafraîchissement du fournisseur **chiffré côté serveur** (`SessionFournisseur`, `ccd_commons.t_sessions_fournisseur`), jamais dans le ticket ni le navigateur ; le jeton CICADA ne porte que son identifiant (claim `session_fournisseur`). Au rafraîchissement CICADA, `oidc.reverifier()` (appelée par `RafraichissementSerializer`) le présente au fournisseur (`grant_type=refresh_token`) au plus toutes les 5 min : refus du fournisseur, autre `sub`, rôle exigé absent, lien `CompteFournisseur` effacé ou fournisseur désactivé ferment la session ; jeton tourné s'il en délivre un nouveau. Injoignable : tolérance d'1 h depuis la dernière vérification (`TOLERANCE_INJOIGNABLE`). Sans jeton de rafraîchissement délivré : session bornée à 8 h (`DUREE_SANS_RAFRAICHISSEMENT`). La déconnexion efface la session (`fermer_session()`).
- Erreurs du retour : `/auth/login?sso_erreur=<code>`, libellés `auth.login.sso.erreurs.*`. Refus prononcé **après** l'identification (`compte_pour()`, #952) : le retour passe par la fin de session du fournisseur (`oidc.sortie_apres_refus()`, jeton de la personne en `id_token_hint`), qui ramène sur `/auth/login?state=sso_erreur.<code>` (`PREFIXE_ETAT_REFUS`, lu par `LoginComponent.lireMotif()`), sinon le fournisseur réutilise sa session et rend le même refus sans laisser changer de compte. Sans « Se déconnecter aussi du fournisseur » ou sans `end_session_endpoint` : retour direct, comme avant.
- Écarts voulus avec pypnusershub 3.2 (dont la fonction s'inspire) : identité `sub` retenue et prioritaire sur l'email, email non vérifié refusé pour rattacher un compte existant, compte désactivé refusé, refus rendus lisibles sur la page de connexion, réglage à l'écran plutôt que dans un fichier.
- Endpoints : voir [API › Authentification](../../documentation/docs/api/auth.md).

### Sessions JWT

- Jeton d'accès court, renouvelé seul par `auth.interceptor.ts` sur un 401. Jeton de rafraîchissement avec rotation et liste de révocation : la déconnexion révoque, changer son mot de passe ferme les autres sessions (`CHECK_REVOKE_TOKEN`).
- **Durée absolue d'une session** (`JWT_SESSION_DUREE_MAX_JOURS`, #856) : claims `session_debut` et `session_fin` posés par `sessions.ouvrir()` et recopiés par la rotation. **Tout nouvel émetteur de jetons doit passer par `ouvrir()`** (ou `reponse_connexion()`) : un jeton sans ces claims ne se rafraîchit pas.
- Le rafraîchissement (`RafraichissementSerializer`, `apps/authentication/sessions.py`) refuse aussi un compte désactivé, un jeton antérieur à un changement de mot de passe et, en mode GeoNature, un compte retiré de UsersHub.
- Compte désactivé (`Role.active = False`) : refusé dès la requête suivante (`regles.compte_autorise()`, appliqué par `JWTAuthentificationActivite.get_user`). Django et simplejwt ne lisaient que `is_active`.
- **Côté écran** : seul un refus du rafraîchissement (400, 401, 403 : `sessionRefusee()`, `auth.service.ts`) clôt la session et renvoie à `/auth/login?raison=session-expiree`. Une coupure réseau ou une erreur 5xx ne déconnecte jamais. `SessionEcheanceService` prévient avant `session_fin` (`AuthService.finDeSession()`).
- **Stockage du navigateur** (#864) : `auth.service.ts` n'y accède que par `lire()` / `ecrire()` / `retirer()` / `lireJson()`, qui ne lèvent jamais. Une valeur illisible est purgée et l'application démarre déconnectée ; un stockage bloqué laisse la session en mémoire, sans plus.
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
| UsersHub | `providers/usershub_base.py`, `providers/usershub.py`, `checks.py`, `POST /api/auth/login-geonature/` et `GET /api/auth/mode/` (`views.py`), fermeture des routes locales (`ConnexionLocaleActive`, `providers/__init__.py`), commandes `verifier_usershub`, `connexion_locale` | `features/auth/login.component.*`, `AuthService.login(…, mode)` / `getLoginMode()`, `connexionLocaleGuard` |
| OIDC | `providers/oidc.py`, `views_oidc.py` | `features/auth/sso-retour.component.ts` |
| CGU | `apps/core/cgu.py`, `accepter_cgu_view` | `shared/components/cgu-gate/` |

## Tests

`tests/integration/test_api_auth.py` (jetons, sessions, essais), `test_api_connexion_usershub_base.py` (vrai schéma UsersHub créé dans la base de test), `test_api_connexion_geonature.py`, `test_connexion_oidc.py` (fournisseur simulé, vraie clé RSA), `test_connexion_oidc_session.py` (session revérifiée au rafraîchissement), `test_connexion_oidc_application.py` (application installée), `test_cgu.py`, `tests/apps/authentication/test_derniere_activite.py`, `tests/integrite/test_comptes.py` ; front : `login.component.spec.ts`, `connexion-geonature.component.spec.ts` ; installateur : `packaging/tests/test_install_service.py`.

**Banc VM** (`packaging/vm-bench`, scénario `usershub-base`) : GeoNature et sa base sur le serveur CICADA, compte créé par le script, test du formulaire, installation, puis vraies connexions (profil par un groupe, md5, droit GeoNature seul, aucun droit, compte désactivé, base arrêtée → 502).

## Pages d'aide liées

- [Connexion par GeoNature / UsersHub](../../documentation/docs/administration/connexion-geonature.md) : compte de lecture, `cicada-usershub-lecture`, base distante, test et activation, secours, instances déjà en service.
- [Connexion par un fournisseur d'identité](../../documentation/docs/administration/fournisseurs-identite.md) : déclaration du client, réglages, rôle exigé, masquage du formulaire, cas d'erreur.
- [API › Authentification et permissions](../../documentation/docs/api/authentification.md).

---

← [Rôles et droits](23-droits.md) | [Index](../FONCTIONNALITES.md)
