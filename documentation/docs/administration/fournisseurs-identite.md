# Connexion par un fournisseur d'identité (Keycloak, Entra ID…)

Une instance peut proposer, sur sa page de connexion, des boutons « Se connecter avec … » vers un ou plusieurs **fournisseurs d'identité** OpenID Connect : Keycloak, Microsoft Entra ID, LemonLDAP::NG, Google… La personne s'identifie chez le fournisseur, puis CICADA la rattache à son compte CICADA et ouvre une session CICADA ordinaire. **Ses rôles et ses droits restent ceux de CICADA** : le fournisseur dit qui est la personne, et éventuellement si elle a le droit d'entrer, jamais ce qu'elle peut faire dans CICADA. Seule exception, sur réglage : l'organisme d'un compte qui n'en a pas peut être repris du fournisseur ([Reprendre l'organisme du fournisseur](#organisme-du-fournisseur)).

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
| Organisme d'un compte | celui de CICADA ; repris une fois du fournisseur pour un compte sans organisme, si le réglage le demande |
| Sites d'un compte | ceux de CICADA ; repris une fois du fournisseur, si le réglage le demande |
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
| Reprendre l'organisme transmis par le fournisseur | décoché (défaut) ; coché si le fournisseur transmet l'organisme de la personne : voir [Reprendre l'organisme du fournisseur](#organisme-du-fournisseur) |
| Reprendre les sites transmis par le fournisseur | décoché (défaut) ; coché si le fournisseur transmet les sites de la personne : voir [Reprendre les sites du fournisseur](#sites-du-fournisseur) |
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
4. Sinon, **compte créé** si le réglage l'autorise : simple utilisateur, sans droit, sans mot de passe CICADA, et sans organisme sauf s'il est [repris du fournisseur](#organisme-du-fournisseur) ; les administrateurs de son organisme, à défaut les super administrateurs, sont prévenus de sa première connexion. Refus sinon (« Aucun compte CICADA ne correspond »).

Puis : un compte **désactivé**, **anonymisé** ou **en attente de validation** est refusé, quel que soit le fournisseur. Le nom et le prénom sont repris du fournisseur, l'adresse email aussi si elle est libre ; **le rôle CICADA et les plans ne sont jamais modifiés**, ni l'organisme d'un compte qui en a un ; les sites non plus, sauf s'ils sont [repris du fournisseur](#sites-du-fournisseur), une seule fois et en ajout seulement.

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

Tant que le rattachement n'est pas fait, la personne n'a aucun moyen de le demander depuis CICADA : convenez avec elle d'un contact (email de l'administrateur de l'instance). Si le fournisseur connaît l'organisme ou les sites de ses comptes, CICADA peut faire ce rattachement seul : les deux sections suivantes.

### Reprendre l'organisme du fournisseur {#organisme-du-fournisseur}

Quand le fournisseur connaît l'organisme de chaque personne, CICADA peut le lire à la connexion et y rattacher un compte qui n'a pas d'organisme. Le fournisseur le transmet par trois revendications du jeton, aux noms de GeoNature / UsersHub :

| Revendication | Contenu | Rôle |
|---------------|---------|------|
| `uuid_organisme` | identifiant stable de l'organisme (UUID) | désigne l'organisme ; repris à la création |
| `nom_organisme` | son nom, tel qu'il doit s'afficher | sert à le reconnaître sans `uuid_organisme`, et à le créer |
| `id_organisme` | son identifiant chez le fournisseur | gardé pour mémoire, sans effet |

`uuid_organisme` ou `nom_organisme` suffit ; les trois sont recommandées.

1. **Chez le fournisseur**, faites transmettre ces revendications. Avec Keycloak, si chaque organisme est un groupe qui porte ces trois **attributs**, ses membres en héritent : dans le client `cicada` › *Client scopes* › `cicada-dedicated` › *Add mapper* › *By configuration* › **User Attribute**, créez un mappeur par attribut (*User Attribute* et *Token Claim Name* : `uuid_organisme`, puis `nom_organisme`, puis `id_organisme`), ajouté au jeton d'accès, avec « Multivalued » et « Aggregate attribute values » activés. Ces deux options font apparaître tous les organismes d'une personne membre de plusieurs groupes, au lieu d'en retenir un au hasard. Vérifiez le résultat dans *Client scopes* › *Evaluate*, en choisissant un utilisateur : les trois revendications doivent figurer dans le jeton d'accès généré ;
2. **Dans CICADA**, cochez « **Reprendre l'organisme transmis par le fournisseur** » sur le fournisseur, puis enregistrez.

Dès lors, à chaque connexion d'un compte **sans organisme**, CICADA cherche l'organisme transmis, dans cet ordre :

1. l'organisme CICADA de même `uuid_organisme`, quel que soit son nom ;
2. sinon, l'organisme déjà relié à celui du fournisseur lors d'une connexion précédente ;
3. sinon, l'organisme de **même nom**, sans tenir compte des majuscules, des accents ni de la ponctuation (« lannion tregor communaute » vaut « Lannion-Trégor Communauté »).

Le compte y est rattaché, et la personne en est prévenue. Ce que le fournisseur dit de l'organisme (uuid, nom, identifiant) est alors retenu sur l'organisme CICADA : il peut ensuite être renommé dans CICADA sans perdre le lien. Cela vaut pour les comptes créés à la connexion comme pour ceux déjà venus sans organisme, rattachés à leur connexion suivante.

L'organisme n'est repris qu'**une fois par compte**, et jamais sur un compte qui en a déjà un : un organisme assigné, changé ou retiré dans CICADA n'est pas remis en cause à la connexion suivante. Déplacer une personne d'un organisme à l'autre chez le fournisseur ne change donc pas son organisme dans CICADA : faites-le dans *Administration › Utilisateurs*. Le nom d'un organisme existant n'est jamais modifié non plus.

| Situation | Ce que fait CICADA |
|-----------|--------------------|
| Rien de transmis | le compte reste sans organisme |
| Organisme inconnu de CICADA | le compte reste sans organisme ; créez l'organisme sous ce nom, le compte y sera rattaché à sa connexion suivante. Avec « **Créer l'organisme inconnu de CICADA** » cochée, il est créé avec le nom et l'`uuid_organisme` transmis |
| Plusieurs organismes transmis | aucun n'est choisi : assignez l'organisme à la main |
| Plusieurs organismes CICADA de ce nom | aucun n'est choisi : assignez l'organisme à la main |

Dans ces trois derniers cas, comme à chaque organisme créé, les super administrateurs reçoivent une notification dans la cloche de CICADA, une fois par compte.

!!! warning "Ce réglage confie l'appartenance à un organisme au fournisseur"
    Un membre d'un organisme lit les plans des sites que cet organisme gère. Avec ce réglage, ranger une personne dans un organisme chez le fournisseur lui ouvre donc cette lecture à sa première connexion. Ne l'activez que si cette appartenance est tenue par des administrateurs, pas choisie librement par les personnes.

!!! tip "Avant de cocher la création des organismes"
    Un organisme déjà présent dans CICADA sous un autre `uuid_organisme` **et** un autre nom (un sigle, par exemple) serait créé une seconde fois. Comparez d'abord les organismes du fournisseur à ceux de CICADA (*Administration › Organismes*) et renommez ceux-ci comme chez le fournisseur : vous pourrez leur rendre leur nom une fois le premier compte rattaché.

### Reprendre les sites du fournisseur {#sites-du-fournisseur}

Quand le fournisseur sait à quels sites chaque personne est rattachée, CICADA peut le lire à la connexion et faire ce rattachement lui-même, sans demande d'accès ni validation. Le fournisseur le transmet par une revendication du jeton qui liste des valeurs, le plus souvent les **groupes** de la personne.

1. **Chez le fournisseur**, faites transmettre cette liste. Avec Keycloak, si chaque site est un groupe (`/reserves/RNN41`) et ses référents un sous-groupe (`/reserves/RNN41/referent`) : dans le client `cicada` › *Client scopes* › `cicada-dedicated` › *Add mapper* › *By configuration* › **Group Membership**, avec *Token Claim Name* `groups`, « Full group path » activé, ajouté au jeton d'accès. Vérifiez le résultat dans *Client scopes* › *Evaluate*.
2. **Dans CICADA**, cochez « **Reprendre les sites transmis par le fournisseur** » sur le fournisseur. Quatre réglages apparaissent, qui disent où lire et comment reconnaître un site :

| Réglage | Valeur par défaut | Rôle |
|---------|-------------------|------|
| Revendication qui liste les sites | `groups` | la revendication à lire. Un chemin pointé est admis : `resource_access.cicada.roles` pour des rôles du client |
| Valeur qui rattache à un site | `/reserves/{code}` | la forme d'une valeur ; `{code}` tient la place du code du site. Pour une liste de codes seuls : `{code}` |
| Valeur qui nomme référent du site | `/reserves/{code}/referent` | même principe ; vide, le fournisseur ne nomme aucun référent |
| Le code transmis désigne | l'identifiant local du site | le champ du site auquel comparer le code, sans tenir compte des majuscules : identifiant local ou identifiant INPN |

Les valeurs qui n'ont pas cette forme (autres groupes, rôles) sont ignorées. Le code ne traverse pas les niveaux d'un chemin : `/reserves/RNN41/equipe` ne rattache à rien.

Dès lors, à la connexion, le compte est rattaché à chaque site transmis que CICADA connaît : **simple membre**, ou **référent validé** si la valeur est celle des référents. Une personne déjà membre du site dans CICADA en devient référente si le fournisseur le dit. Elle est prévenue de chaque rattachement, tracé dans l'activité du site. Cela vaut pour les comptes créés à la connexion comme pour ceux déjà venus, rattachés à leur connexion suivante.

Les sites ne sont repris qu'**une fois par compte**, à la première connexion où au moins un site a pu être rattaché. Ensuite, le fournisseur n'est plus écouté pour ce compte : un rattachement retiré dans CICADA ne revient pas, un référent redevenu simple membre le reste, et une personne ajoutée plus tard à un autre site chez le fournisseur se rattache dans CICADA, par les gestes habituels. Le fournisseur ne retire jamais rien : sortir quelqu'un d'un groupe chez lui ne le détache pas du site.

| Situation | Ce que fait CICADA |
|-----------|--------------------|
| Rien de transmis | aucun rattachement ; la connexion suivante regarde de nouveau |
| Code inconnu de CICADA, ou site inactif | ce site est laissé, les autres sont rattachés. Si aucun site n'a pu être rattaché, la connexion suivante réessaie : créez le site ou renseignez son identifiant. Sinon, rattachez la personne à la main |
| Plusieurs sites CICADA portent ce code | personne n'y est rattaché : corrigez l'identifiant de l'un des sites |
| Compte de rédacteur externe | jamais rattaché à un site par le fournisseur |

Dans les deuxième et troisième cas, les super administrateurs reçoivent une notification dans la cloche de CICADA, une fois par code, quel que soit le nombre de personnes concernées.

!!! warning "Ce réglage confie le rattachement aux sites, et le statut de référent, au fournisseur"
    Une personne rattachée à un site peut y créer un plan de gestion ; un référent validé gère le site et ses utilisateurs, et saisit les suivis. Avec ce réglage, ranger une personne dans le groupe d'un site chez le fournisseur lui donne donc ces droits à sa première connexion. Ne l'activez que si ces groupes sont tenus par des administrateurs, pas choisis librement par les personnes.

!!! tip "Avant de cocher : comparez les codes"
    Le rattachement repose sur l'égalité entre le code transmis et l'identifiant du site dans CICADA. Relevez quelques codes chez le fournisseur et retrouvez-les dans *Sites* : si la forme diffère (`RNN41` d'un côté, `FR3600041` de l'autre), choisissez l'autre identifiant, ou alignez celui des sites, avant d'activer le réglage. Sinon chaque première connexion vous signalera un site inconnu.

## Masquer le formulaire de mot de passe

La case « Proposer la connexion par identifiant et mot de passe » (cochée par défaut), une fois décochée, retire le formulaire de la page de connexion ; « Mot de passe oublié », l'inscription dans CICADA et le changement de mot de passe sont alors fermés, côté écran comme côté API. L'inscription sur une plateforme externe (*Fonctionnalités*), elle, reste proposée.

Pour ne pas enfermer tout le monde dehors, CICADA refuse de masquer le formulaire tant qu'aucun fournisseur n'est actif, ou tant que le super administrateur qui le demande ne s'est pas lui-même connecté une fois par un fournisseur actif ; il refuse aussi de désactiver ou de supprimer le dernier fournisseur actif quand le formulaire est masqué.

!!! warning "Secours"
    Si le fournisseur devient injoignable alors que le formulaire est masqué, la commande suivante, sur le serveur, le rétablit sans redémarrage :

    ```bash
    sudo docker exec cicada_prod_web python manage.py connexion_locale
    ```

    Elle remet aussi la connexion par comptes CICADA si l'instance était en connexion GeoNature / UsersHub ([secours](connexion-geonature.md#secours)). Les comptes créés par le fournisseur n'ont pas de mot de passe CICADA : « Mot de passe oublié ».

## Passer de GeoNature / UsersHub à un fournisseur d'identité {#depuis-geonature}

Une instance en connexion GeoNature / UsersHub peut passer à un fournisseur d'identité sans couper l'accès. Dans *Administration › Paramètres › Connexion*, dans cet ordre :

1. **Déclarer, essayer et activer le fournisseur** : son bouton s'ajoute à la page de connexion, à côté du formulaire. Connectez-vous une fois par lui ;
2. **Masquer le formulaire de mot de passe** ([ci-dessus](#masquer-le-formulaire-de-mot-de-passe)) : on n'entre plus que par le fournisseur ;
3. **« Désactiver la connexion GeoNature »**, dans la section GeoNature / UsersHub. La confirmation le dit : UsersHub ne sera plus consulté, les réglages de la base sont conservés.

Pourquoi la dernière étape : tant que le mode GeoNature est actif, CICADA revérifie dans UsersHub, à chaque renouvellement de session, les comptes qui y sont reliés, même quand la personne est entrée par le fournisseur. Un compte retiré de UsersHub serait refusé, et une base UsersHub injoignable bloquerait le renouvellement. Une fois le mode désactivé, seuls CICADA et le fournisseur décident.

L'encadré en tête de l'onglet (« Comment on se connecte à cette instance aujourd'hui ») dit à chaque étape comment on entre.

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
