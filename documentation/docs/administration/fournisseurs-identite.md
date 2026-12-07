# Connexion par un fournisseur d'identité (Keycloak, Entra ID…)

Une instance peut proposer, sur sa page de connexion, des boutons « Se connecter avec … » vers un ou plusieurs **fournisseurs d'identité** OpenID Connect : Keycloak, Microsoft Entra ID, LemonLDAP::NG, Google… La personne s'identifie chez le fournisseur, puis CICADA la rattache à son compte CICADA et ouvre une session CICADA ordinaire. **Ses rôles et ses droits restent ceux de CICADA** : le fournisseur dit qui est la personne, et éventuellement si elle a le droit d'entrer, jamais ce qu'elle peut faire dans CICADA.

## En bref

- Déclarer CICADA comme client chez le fournisseur, avec l'**adresse de retour** affichée par CICADA ([exemple Keycloak](#exemple-keycloak)).
- Le déclarer dans CICADA : *Administration › Paramètres › Connexion*, section « Fournisseurs d'identité » (super admin). Aucun fichier à modifier, aucun redémarrage. L'usage côté écran est décrit dans la [notice de l'administrateur d'instance](../admin-instance/parametres.md).
- Réserver l'accès par un **rôle ou groupe exigé**, revérifié à chaque connexion et à chaque rafraîchissement de la session.
- Une fois le fournisseur éprouvé, le formulaire de mot de passe peut être retiré ; secours : `connexion_locale`.

| | |
|---|---|
| Protocole | OpenID Connect, « authorization code » avec PKCE (S256) |
| Nombre de fournisseurs | autant que voulu, un bouton chacun |
| Mot de passe CICADA | conservé par défaut ; masquable une fois le fournisseur éprouvé |
| Connexion GeoNature / UsersHub | inchangée, compatible : les boutons s'ajoutent au formulaire |
| Rattachement d'un compte | par l'identifiant du fournisseur (`sub`), sinon par l'adresse email, si le fournisseur ne la dit pas non vérifiée |
| Personne sans compte CICADA | refusée par défaut ; compte créé si le réglage l'autorise |
| Accès réservé | « rôle ou groupe exigé », revérifié à chaque connexion et à chaque rafraîchissement de la session |

## Prérequis

- Le serveur CICADA joint le fournisseur en **HTTPS** (l'adresse du fournisseur doit commencer par `https://`).
- L'**adresse publique** de l'instance est connue : c'est elle qui entre dans l'adresse de retour (encadré ci-dessous).

## Exemple : Keycloak {#exemple-keycloak}

Dans la console d'administration de Keycloak, dans le royaume (*realm*) de la structure :

1. **Clients › Create client** : type *OpenID Connect*, identifiant `cicada` ;
2. **Capability config** : *Client authentication* activé (client confidentiel), *Standard flow* coché, le reste décoché ;
3. **Login settings** : recopier les deux adresses affichées par CICADA dans la fenêtre du fournisseur :
    - *Valid redirect URIs* : l'**adresse de retour**, de la forme `https://cicada.example.org/api/auth/oidc/<code>/retour/` ;
    - *Valid post logout redirect URIs* : l'**adresse après déconnexion**, `https://cicada.example.org/auth/login` ;
4. **Credentials** : copier le *Client secret* ;
5. **Accès réservé** (facultatif, recommandé) : dans le client `cicada`, onglet *Roles*, créer un rôle `cicada` et l'attribuer aux personnes (ou à un groupe) qui doivent entrer. Pour ouvrir à tout le royaume plus tard, l'ajouter aux rôles par défaut, ou vider le champ dans CICADA.

Puis, dans CICADA, « Ajouter un fournisseur » :

| Champ | Valeur |
|-------|--------|
| Libellé du bouton | `Compte Réseau` (le bouton affiche « Se connecter avec Compte Réseau ») |
| Code | `reseau` : court et stable, il entre dans l'adresse de retour. Ne se modifie plus dès qu'un compte s'est connecté |
| Adresse du fournisseur | l'adresse du royaume : `https://keycloak.example.org/realms/reseau` |
| Identifiant / secret du client | `cicada` et le secret copié à l'étape 4. Le secret n'est jamais réaffiché ; laissé vide en modification, il reste inchangé |
| Portées demandées | `openid email profile` (défaut) ; `openid` est obligatoire. Microsoft Entra ID ne délivre de jeton de rafraîchissement qu'avec `offline_access` : ajoutez-la, sinon les sessions sont bornées à 8 heures (Keycloak en délivre par défaut) |
| Rôle ou groupe exigé | `cicada` (rôle du client ou du royaume, ou nom de groupe) ; vide = toute personne connue du fournisseur |
| Créer le compte d'une personne inconnue de CICADA | coché si l'accès est réservé par le rôle ; sinon, laissé décoché |
| Se déconnecter aussi du fournisseur | coché (défaut), voir [Déconnexion](#deconnexion) |
| Actif | le bouton apparaît sur la page de connexion |

« Tester » vérifie que le fournisseur répond, qu'il se déclare bien sous l'adresse saisie (erreurs fréquentes : `http` au lieu de `https`, nom du royaume), et indique s'il propose la déconnexion. Il n'authentifie personne : essayez ensuite le bouton depuis une fenêtre de navigation privée.

!!! tip "L'adresse de retour doit être l'adresse publique"
    CICADA la calcule à partir de l'**adresse publique** de l'instance (*Paramètres › Exploration fédérée › Identité de l'instance*, ou `CICADA_PUBLIC_URL`), à défaut de l'adresse sous laquelle la page est vue. Si l'adresse affichée n'est pas celle par laquelle les utilisateurs arrivent, renseignez l'adresse publique avant de la déclarer chez le fournisseur.

### Autres fournisseurs

| Fournisseur | Adresse du fournisseur (issuer) | Accès réservé |
|-------------|---------------------------------|---------------|
| Microsoft Entra ID | `https://login.microsoftonline.com/<id du locataire>/v2.0` | rôle d'application (*App roles*), revendication `roles` |
| LemonLDAP::NG | `https://auth.example.org` | groupe, revendication `groups` |
| Google | `https://accounts.google.com` | non disponible : laisser vide et ne pas créer les comptes inconnus |

Les rôles et groupes sont lus dans l'id_token et le jeton d'accès (où Keycloak range les siens) : revendications `roles`, `groups` (un chemin de groupe `/structure/cicada` vaut aussi `cicada`), `realm_access.roles` et `resource_access.<client>.roles`.

## Qui entre, et avec quel compte

À chaque connexion, dans l'ordre :

1. **Rôle exigé** : absent → refus (« Votre compte ne donne pas accès à CICADA ») ;
2. **Compte déjà relié** à cette identité chez ce fournisseur → ce compte, même si l'adresse email a changé chez le fournisseur ;
3. Sinon, **compte CICADA de même adresse email** → relié, à condition que le fournisseur ne déclare pas cette adresse non vérifiée : sans cette règle, se déclarer l'adresse d'un administrateur suffirait à prendre son compte ;
4. Sinon, **compte créé** si le réglage l'autorise : simple utilisateur, sans organisme ni droit, sans mot de passe CICADA ; les super administrateurs sont prévenus de sa première connexion. Refus sinon (« Aucun compte CICADA ne correspond »).

Puis : un compte **désactivé**, **anonymisé** ou **en attente de validation** est refusé, quel que soit le fournisseur. Le nom et le prénom sont repris du fournisseur, l'adresse email aussi si elle est libre ; **le rôle CICADA, l'organisme, les sites et les plans ne sont jamais modifiés**.

Un compte CICADA ne se relie qu'à une identité par fournisseur. L'anonymisation d'un compte (RGPD) efface ses liens : il ne peut plus être retrouvé. Elle ne touche pas au compte chez le fournisseur, à supprimer de son côté si besoin.

**Retirer l'accès** : retirer le rôle chez le fournisseur, ou fermer la session de la personne chez lui, ferme aussi sa session CICADA au rafraîchissement suivant, dans la demi-heure. CICADA garde pour cela, chiffré côté serveur, le jeton de rafraîchissement que délivre le fournisseur, et le présente à chaque rafraîchissement ; un fournisseur qui n'en délivre pas borne la session à 8 heures. Fournisseur injoignable : les sessions continuent une heure après leur dernière vérification réussie, puis s'arrêtent. Pour couper l'accès immédiatement, désactiver le compte dans CICADA (*Administration › Utilisateurs*) : il est refusé dès sa requête suivante.

### Comptes existants

Le rattachement par adresse email couvre le cas courant : une personne qui a déjà un compte CICADA le retrouve, avec ses droits, à sa première connexion par le fournisseur. Pour un compte dont l'adresse diffère de celle du fournisseur, corriger l'adresse du compte CICADA (*Administration › Utilisateurs*) avant sa première connexion.

### Ouvrir l'accès à toute une structure {#ouvrir-a-toute-une-structure}

Quand le fournisseur décide seul qui entre (rôle exigé), ouvrir CICADA à toute une structure se fait en quatre gestes :

1. **Chez le fournisseur**, donnez le rôle exigé aux personnes concernées. Avec Keycloak, le plus simple est de le porter par un groupe et d'y ajouter les comptes ;
2. **Dans CICADA**, cochez « Créer le compte d'une personne inconnue de CICADA » sur le fournisseur, puis enregistrez ;
3. **Prévenez les personnes** : l'adresse de CICADA et le bouton « Se connecter avec … » à utiliser. Une personne qui a déjà un compte CICADA à la même adresse email retrouve ce compte et ses droits ;
4. **Rattachez les nouveaux comptes.** Un compte créé à la première connexion n'a ni organisme, ni site, ni plan : la personne ne voit que les plans validés, en lecture d'exploration, sans données sensibles. Chaque première connexion sans organisme crée une notification « **Première connexion : …** » pour les super administrateurs, dans la cloche de CICADA (pas d'email). Dans *Administration › Utilisateurs*, la colonne « Organisme » de ces comptes affiche « Aucun organisme » : « **Assigner un organisme** », puis donnez les sites, les plans et, si besoin, le rôle, par les gestes habituels.

Tant que le rattachement n'est pas fait, la personne n'a aucun moyen de le demander depuis CICADA : convenez avec elle d'un contact (email de l'administrateur de l'instance).

## Masquer le formulaire de mot de passe

La case « Proposer la connexion par identifiant et mot de passe » (cochée par défaut), une fois décochée, retire le formulaire de la page de connexion ; « Mot de passe oublié », l'inscription dans CICADA et le changement de mot de passe sont alors fermés, côté écran comme côté API. L'inscription sur une plateforme externe (*Fonctionnalités*), elle, reste proposée.

Pour ne pas enfermer tout le monde dehors, CICADA refuse de masquer le formulaire tant qu'aucun fournisseur n'est actif, ou tant que le super administrateur qui le demande ne s'est pas lui-même connecté une fois par un fournisseur actif ; il refuse aussi de désactiver ou de supprimer le dernier fournisseur actif quand le formulaire est masqué.

!!! warning "Secours"
    Si le fournisseur devient injoignable alors que le formulaire est masqué, la commande suivante, sur le serveur, le rétablit sans redémarrage :

    ```bash
    sudo docker exec cicada_prod_web python manage.py connexion_locale
    ```

    Elle remet aussi la connexion par comptes CICADA si l'instance était en connexion GeoNature / UsersHub ([secours](connexion-geonature.md#secours)). Les comptes créés par le fournisseur n'ont pas de mot de passe CICADA : « Mot de passe oublié ».

## Déconnexion {#deconnexion}

Si « Se déconnecter aussi du fournisseur » est coché (par défaut), quitter CICADA ferme aussi la session chez le fournisseur, puis ramène sur la page de connexion de CICADA (l'adresse après déconnexion, à déclarer chez le fournisseur). Sans cela, « Se connecter avec … » rouvrirait CICADA sans rien demander sur un poste partagé. « Tester » indique si le fournisseur propose cette déconnexion.

La même case règle ce qui se passe quand **CICADA refuse une personne que le fournisseur vient d'identifier** (rôle exigé absent, compte inconnu, désactivé…). Cochée, CICADA ferme aussitôt sa session chez le fournisseur, puis affiche la raison du refus sur la page de connexion : à l'essai suivant, le fournisseur redemande l'identifiant et le mot de passe, et la personne peut choisir un autre compte. Elle est alors aussi déconnectée des autres applications ouvertes avec ce compte chez le fournisseur.

Décochée, la session du fournisseur reste ouverte : chaque nouvel essai ramène le même compte, donc le même refus. Pour changer de compte, la personne doit d'abord se déconnecter chez le fournisseur.

## Cas d'erreur

Un refus ramène sur la page de connexion avec un message ; l'adresse porte la raison (`/auth/login?sso_erreur=<raison>`). Après un refus prononcé par CICADA sur une personne identifiée, le retour passe par la [déconnexion du fournisseur](#deconnexion) et l'adresse devient `/auth/login?state=sso_erreur.<raison>`. Chaque connexion ou refus est aussi écrit dans `/var/log/cicada/audit.log`, avec son motif et l'adresse du poste.

| Raison | Cause probable | Que faire |
|--------|----------------|-----------|
| `fournisseur_inconnu` | fournisseur supprimé ou désactivé | — |
| `fournisseur_injoignable` | le serveur CICADA ne joint pas le fournisseur | réseau, DNS, pare-feu sortant ; « Tester » |
| `configuration_invalide` | adresse du fournisseur fausse ou découverte incomplète | « Tester » donne l'adresse sous laquelle le fournisseur se déclare |
| `refus_fournisseur` | la personne a annulé, ou le fournisseur a refusé | côté fournisseur |
| `session_expiree` | plus de 10 min chez le fournisseur, connexion commencée dans un autre navigateur ou rejouée | recommencer |
| `echange_refuse` | le fournisseur refuse l'échange du code | secret du client, adresse de retour déclarée chez le fournisseur |
| `jeton_invalide` | la réponse du fournisseur ne se vérifie pas | identifiant du client, horloge du serveur CICADA |
| `acces_refuse` | rôle ou groupe exigé absent | l'attribuer chez le fournisseur |
| `email_absent` | le fournisseur ne transmet pas d'adresse email | portée `email`, adresse renseignée chez le fournisseur |
| `email_non_verifie` | adresse déclarée non vérifiée | la faire vérifier chez le fournisseur |
| `compte_deja_lie` | le compte CICADA est déjà relié à une autre identité de ce fournisseur | un administrateur vérifie de quelle personne il s'agit |
| `compte_inconnu` | aucun compte CICADA à cette adresse, création non autorisée | créer le compte, ou autoriser la création |
| `compte_desactive` / `compte_en_attente` | compte CICADA désactivé ou non encore validé | *Administration › Utilisateurs* |

## Sécurité

| Protection | Comment |
|------------|---------|
| Réponse forgée ou rejouée | état (`state`) et `nonce` aléatoires, vérificateur PKCE, liés au navigateur qui a cliqué par un cookie signé (10 min) |
| id_token | signature vérifiée avec les clés publiées du fournisseur, émetteur, audience (= identifiant du client), expiration, nonce |
| Session CICADA | jamais dans une adresse : le retour remet un **ticket** signé, à usage unique, valable une minute, lié au navigateur, échangé par la page contre les jetons CICADA |
| Redirection après connexion | un chemin de l'application seulement (`/plans/…`), jamais une autre adresse |
| Secret du client | chiffré en base (clé dérivée de la `SECRET_KEY`), jamais renvoyé par l'API ni journalisé |
| Journal | chaque connexion ou refus dans `audit.log` ; chaque changement de réglage dans l'historique d'activité (onglet « Système ») |

Les routes de l'API (connexion, retour, déclaration des fournisseurs) sont décrites dans [API › Authentification](../api/auth.md).

---

Pour les développeurs : règles, code et tests dans la [fiche « Connexion et sessions »](https://github.com/RNF-SI/Cicada/blob/develop/docs/fonctionnalites/24-connexion.md).
