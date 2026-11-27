# Connexion par un fournisseur d'identité (Keycloak, Entra ID…)

Une instance peut proposer, sur sa page de connexion, des boutons « Se connecter avec … » vers un ou plusieurs **fournisseurs d'identité** OpenID Connect : Keycloak, Microsoft Entra ID, LemonLDAP::NG, Google… La personne s'identifie chez le fournisseur, puis CICADA la rattache à son compte CICADA et ouvre une session CICADA ordinaire. **Ses rôles et ses droits restent ceux de CICADA** : le fournisseur dit qui est la personne, et éventuellement si elle a le droit d'entrer, jamais ce qu'elle peut faire dans CICADA.

Le réglage se fait dans *Administration › Paramètres › Connexion*, section « Fournisseurs d'identité ». Aucun fichier à modifier, aucun redémarrage. L'usage côté écran est décrit dans la [notice de l'administrateur d'instance](../admin-instance/parametres.md).

## En bref

| | |
|---|---|
| Protocole | OpenID Connect, « authorization code » avec PKCE (S256) |
| Nombre de fournisseurs | autant que voulu, un bouton chacun |
| Mot de passe CICADA | conservé par défaut ; masquable une fois le fournisseur éprouvé |
| Connexion GeoNature / UsersHub | inchangée, compatible : les boutons s'ajoutent au formulaire |
| Rattachement d'un compte | par l'identifiant du fournisseur (`sub`), sinon par l'adresse email **vérifiée** |
| Personne sans compte CICADA | refusée par défaut ; compte créé si le fournisseur l'autorise |
| Accès réservé | « rôle ou groupe exigé », revérifié à chaque connexion |

## Exemple : Keycloak

Dans la console d'administration de Keycloak, dans le royaume (*realm*) de la structure :

1. **Clients › Create client** : type *OpenID Connect*, identifiant `cicada` ;
2. **Capability config** : *Client authentication* activé (client confidentiel), *Standard flow* coché, le reste décoché ;
3. **Login settings** : recopier les deux adresses affichées par CICADA dans la fenêtre du fournisseur :
    - *Valid redirect URIs* : l'**adresse de retour**, de la forme `https://cicada.exemple.org/api/auth/oidc/<code>/retour/` ;
    - *Valid post logout redirect URIs* : l'**adresse après déconnexion**, `https://cicada.exemple.org/auth/login` ;
4. **Credentials** : copier le *Client secret* ;
5. **Accès réservé** (facultatif, recommandé) : dans le client `cicada`, onglet *Roles*, créer un rôle `cicada` et l'attribuer aux personnes (ou à un groupe) qui doivent entrer. Pour ouvrir à tout le royaume plus tard, l'ajouter aux rôles par défaut, ou vider le champ dans CICADA.

Puis, dans CICADA, « Ajouter un fournisseur » :

| Champ | Valeur |
|-------|--------|
| Libellé du bouton | `Compte RNF` (le bouton affiche « Se connecter avec Compte RNF ») |
| Code | `rnf` : court et stable, il entre dans l'adresse de retour. Figé dès qu'un compte s'est connecté |
| Adresse du fournisseur | l'adresse du royaume : `https://keycloak.exemple.org/realms/rnf` |
| Identifiant / secret du client | `cicada` et le secret copié à l'étape 4 |
| Rôle ou groupe exigé | `cicada` (rôle du client ou du royaume, ou nom de groupe) ; vide = tout le royaume |
| Créer le compte d'une personne inconnue | coché si l'accès est réservé par le rôle ; sinon, laissé décoché |

« Tester » vérifie que le fournisseur répond et qu'il se déclare bien sous l'adresse saisie (une erreur fréquente : `http` au lieu de `https`, ou le nom du royaume). « Activer » fait apparaître le bouton.

!!! tip "L'adresse de retour doit être l'adresse publique"
    CICADA la calcule à partir de l'**adresse publique** de l'instance (*Paramètres › Exploration fédérée › Identité de l'instance*, ou `CICADA_PUBLIC_URL`), à défaut de l'adresse sous laquelle la page est vue. Si l'adresse affichée n'est pas celle par laquelle les utilisateurs arrivent, renseignez l'adresse publique avant de la déclarer chez le fournisseur.

### Autres fournisseurs

| Fournisseur | Adresse du fournisseur (issuer) | Accès réservé |
|-------------|---------------------------------|---------------|
| Microsoft Entra ID | `https://login.microsoftonline.com/<id du locataire>/v2.0` | rôle d'application (*App roles*), revendication `roles` |
| LemonLDAP::NG | `https://auth.exemple.org` | groupe, revendication `groups` |
| Google | `https://accounts.google.com` | non disponible : laisser vide et ne pas créer les comptes inconnus |

Les rôles et groupes sont lus dans l'id_token, le jeton d'accès (où Keycloak range les siens) et le point *userinfo* : revendications `roles`, `groups` (un chemin `/RNF/cicada` vaut aussi `cicada`), `realm_access.roles` et `resource_access.<client>.roles`.

## Qui entre, et avec quel compte

À chaque connexion, dans l'ordre :

1. **Rôle exigé** : absent → refus (« Votre compte ne donne pas accès à CICADA »). Le retirer chez le fournisseur coupe l'accès dès la connexion suivante ;
2. **Compte déjà relié** à cette identité chez ce fournisseur (table `ccd_commons.cor_compte_fournisseur`, identifiant `sub`) → ce compte, même si l'adresse email a changé chez le fournisseur ;
3. Sinon, **compte CICADA de même adresse email** → relié, à condition que le fournisseur ne déclare pas cette adresse non vérifiée (`email_verified: false`) : sans cette règle, se déclarer l'adresse d'un administrateur suffirait à prendre son compte ;
4. Sinon, **compte créé** si le fournisseur l'autorise : simple utilisateur, sans organisme ni droit, sans mot de passe CICADA ; les administrateurs de l'organisme (à défaut les super administrateurs) sont prévenus de sa première connexion. Refus sinon (« Aucun compte CICADA ne correspond »).

Puis : un compte **désactivé**, **anonymisé** ou **en attente de validation** est refusé, quel que soit le fournisseur. Le nom et le prénom sont repris du fournisseur, l'adresse email aussi si elle est libre ; **le rôle CICADA, l'organisme, les sites et les plans ne sont jamais modifiés**.

Un compte CICADA ne se relie qu'à une identité par fournisseur. L'anonymisation d'un compte (RGPD) efface ses liens : il ne peut plus être retrouvé. Elle ne touche pas au compte chez le fournisseur, à supprimer de son côté si besoin.

### Comptes existants

Le rattachement par adresse email couvre le cas courant : une personne qui a déjà un compte CICADA le retrouve, avec ses droits, à sa première connexion par le fournisseur. Pour un compte dont l'adresse diffère de celle du fournisseur, corriger l'adresse du compte CICADA (*Administration › Utilisateurs*) avant sa première connexion.

## Masquer le formulaire de mot de passe

La case « Proposer la connexion par identifiant et mot de passe » (cochée par défaut) retire le formulaire de la page de connexion ; « Mot de passe oublié », l'inscription dans CICADA et le changement de mot de passe sont alors fermés, côté écran comme côté API (403). L'inscription sur une plateforme externe (*Fonctionnalités*), elle, reste proposée.

Pour ne pas enfermer tout le monde dehors, CICADA refuse de masquer le formulaire tant qu'aucun fournisseur n'est actif, ou tant que le super administrateur qui le demande ne s'est pas lui-même connecté une fois par un fournisseur actif ; il refuse aussi de désactiver ou de supprimer le dernier fournisseur actif quand le formulaire est masqué.

!!! warning "Secours"
    Si le fournisseur devient injoignable alors que le formulaire est masqué, la commande suivante, sur le serveur, le rétablit sans redémarrage :

    ```bash
    sudo docker exec cicada_prod_web python manage.py connexion_locale
    ```

## Déconnexion

Si « Se déconnecter aussi du fournisseur » est coché (par défaut), quitter CICADA ferme aussi la session chez le fournisseur (point `end_session_endpoint`), puis ramène sur la page de connexion de CICADA. Sans cela, « Se connecter avec … » rouvrirait CICADA sans rien demander sur un poste partagé.

## Sécurité

| Protection | Comment |
|------------|---------|
| Réponse forgée ou rejouée | état (`state`) et `nonce` aléatoires, vérificateur PKCE, liés au navigateur qui a cliqué par un cookie signé (10 min) |
| id_token | signature vérifiée avec les clés publiées du fournisseur (`jwks_uri`), émetteur, audience (= identifiant du client), expiration, nonce |
| Session CICADA | jamais dans une adresse : le retour remet un **ticket** signé, à usage unique, valable une minute, échangé par la page contre les jetons CICADA, et lié au navigateur par un second cookie |
| Redirection après connexion | un chemin de l'application seulement (`/plans/…`), jamais une autre adresse |
| Secret du client | chiffré en base (clé dérivée de la `SECRET_KEY`), jamais renvoyé par l'API ni journalisé |
| Journal | chaque connexion ou refus est écrit dans `audit.log` (motif, adresse) ; chaque changement de réglage dans le journal de l'instance |

Écarts voulus avec le module d'authentification de GeoNature (pypnusershub 3.2), dont cette fonction s'inspire : identité `sub` retenue et prioritaire sur l'adresse email, adresse non vérifiée refusée pour rattacher un compte existant, compte désactivé refusé, refus du fournisseur rendus lisibles sur la page de connexion, réglage à l'écran plutôt que dans un fichier.

## API

| Endpoint | Accès | Rôle |
|----------|-------|------|
| `GET /api/auth/mode/` | public | `mot_de_passe` (formulaire proposé) et `fournisseurs` (`code`, `libelle` des fournisseurs actifs) |
| `GET /api/auth/oidc/<code>/connexion/?suite=/plans` | public | redirige vers le fournisseur |
| `GET /api/auth/oidc/<code>/retour/` | public | adresse de retour : redirige vers `/auth/retour?ticket=…`, ou `/auth/login?sso_erreur=<raison>` |
| `POST /api/auth/oidc/ticket/` | public | ticket → jetons CICADA (même réponse que `POST /api/auth/login/`, plus `deconnexion`) |
| `/api/auth/fournisseurs-identite/` (+ `{id}/`, `{id}/tester/`) | super administrateur | déclarer, modifier, tester, supprimer |
| `PATCH /api/auth/formulaire-mot-de-passe/` | super administrateur | `{"affiche": false}` ; 409 `enfermement` |

Raisons d'échec (`sso_erreur`) : `fournisseur_inconnu`, `fournisseur_injoignable`, `configuration_invalide`, `refus_fournisseur`, `session_expiree`, `echange_refuse`, `jeton_invalide`, `acces_refuse`, `email_absent`, `email_non_verifie`, `compte_deja_lie`, `compte_inconnu`, `compte_desactive`, `compte_en_attente`.
