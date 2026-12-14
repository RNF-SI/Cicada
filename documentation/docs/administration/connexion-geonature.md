# Connexion par un GeoNature / UsersHub

## En bref

- Les personnes se connectent avec leur compte **UsersHub** (celui de leur GeoNature) au lieu d'un compte CICADA. Seuls entrent les comptes qui ont un profil sur **l'application CICADA** dans UsersHub.
- CICADA lit la base UsersHub **en lecture seule**, avec un compte PostgreSQL dédié créé par `cicada-usershub-lecture` sur le serveur de cette base. GeoNature lui-même n'est jamais appelé.
- Le réglage se fait dans *Administration › Paramètres › Connexion* : « Tester », puis « Activer ». Rien à redémarrer.
- En cas de blocage : `sudo docker exec cicada_prod_web python manage.py connexion_locale` rétablit les comptes CICADA.
- Pour une connexion par Keycloak, Entra ID ou un autre fournisseur OpenID Connect : [Connexion par un fournisseur d'identité](fournisseurs-identite.md).

Une instance a **un seul mode de connexion par mot de passe** à la fois :

| Mode | Qui se connecte | Inscription, mot de passe oublié, changement de mot de passe |
|---|---|---|
| Comptes CICADA (`local`, défaut) | comptes CICADA (email + mot de passe) | ouverts |
| GeoNature / UsersHub (`geonature`) | comptes UsersHub **uniquement** | fermés (403), masqués dans l'interface |

En mode `local`, l'instance ne lit jamais UsersHub. Les boutons des fournisseurs d'identité s'ajoutent à l'un comme à l'autre.

## Prérequis

- Une **application CICADA** déclarée dans UsersHub (son **code**, colonne `code_application`, librement choisi), et un profil sur cette application pour les groupes ou les comptes qui doivent entrer.
- Une **adresse email** sur chaque compte UsersHub.
- Un **compte de lecture** sur le serveur de la base UsersHub, créé par `cicada-usershub-lecture` ([ci-dessous](#verification-par-la-base-usershub)).
- Le port PostgreSQL de ce serveur ouvert **depuis le seul serveur CICADA** (pare-feu, groupe de sécurité de l'hébergeur).

## Réglages

Deux façons de les poser :

- **depuis l'interface** — *Administration › Paramètres › Connexion* (super admin) : champs, commande du compte de lecture à copier, bouton « Tester », bouton « Activer ». Les réglages sont gardés dans la base de CICADA (le mot de passe du compte de lecture y est chiffré et n'est jamais réaffiché) et relus à chaque connexion : rien à redémarrer ;
- **par l'installateur ou le `.env`** : section « Mode de connexion » du formulaire d'installation, ou variables de `/var/lib/cicada/.env`, appliquées par `cicada_compose up -d` ([Installation § 8](installation.md#8-modifier-la-configuration)).

**Précédence.**

- **Le mode** : dès qu'il a été choisi à l'écran (« Activer », « Désactiver la connexion GeoNature ») ou par `connexion_locale`, ce choix l'emporte sur `AUTH_PROVIDER`. Tant que personne ne l'a choisi, c'est `AUTH_PROVIDER` qui vaut.
- **Les autres réglages** viennent du `.env` quand ils y sont renseignés (autre chose que la valeur par défaut) : le champ est alors grisé à l'écran, et une saisie est refusée (« valeur fournie par la configuration du serveur »). Pour les régler à l'écran, retirer la ligne du `.env`, puis `cicada_compose up -d`. Une instance installée en mode GeoNature a ces lignes dans son `.env` : ses champs sont grisés tant qu'on ne les retire pas.

Variables du `.env` :

| Variable | Rôle |
|---|---|
| `AUTH_PROVIDER` | `local` (défaut) ou `geonature` |
| `GEONATURE_AUTH_LIBELLE` | nom de l'annuaire, affiché sur la page de connexion (défaut : `GeoNature`, la page demande alors l'« Identifiant GeoNature ») |
| `GEONATURE_AUTH_ORGANISMES_EXCLUS` | `id_organisme` UsersHub qui ne sont pas de vrais organismes (« Autre », comptes de test…), séparés par des virgules |
| `GEONATURE_AUTH_CODE_APPLICATION` | `code_application` de CICADA dans UsersHub (ex. `CICADA`) |
| `USERSHUB_DB_HOST` / `USERSHUB_DB_PORT` / `USERSHUB_DB_NAME` | base UsersHub (port : défaut `5432`) ; base sur ce serveur : `host.docker.internal` |
| `USERSHUB_DB_USER` / `USERSHUB_DB_PASSWORD` | le compte de lecture |
| `USERSHUB_DB_SSLMODE` | chiffrement de la connexion : `prefer` (défaut), `require` (écrit par l'installateur pour une base distante), `verify-ca`, `verify-full` — voir [Base sur un autre serveur](#base-distante) |
| `USERSHUB_DB_SSLROOTCERT` | avec `verify-ca` / `verify-full` : certificat de l'autorité, ex. `/etc/cicada/usershub/ca.crt` |

## Vérification par la base UsersHub {#verification-par-la-base-usershub}

À chaque connexion, CICADA lit dans la base UsersHub (en général celle de GeoNature) le compte, l'empreinte de son mot de passe, le profil sur l'application CICADA (porté par le compte ou par un de ses groupes) et la fiche de son organisme. Il ne modifie rien dans cette base.

### Le compte de lecture

CICADA a besoin d'un compte **PostgreSQL** (pas d'un compte UsersHub : rien n'est à créer dans l'interface de UsersHub). Un compte à part, plutôt que celui de GeoNature qui peut tout modifier : celui-ci ne lit que quelques colonnes et ne peut rien écrire. Il est créé **sur le serveur de la base UsersHub**, en root, par `cicada-usershub-lecture`. L'écran *Paramètres › Connexion* (et le formulaire d'installation) affiche la commande exacte, à copier :

```bash
# Base sur un autre serveur : télécharger le script, puis le lancer
curl -fsSL https://raw.githubusercontent.com/RNF-SI/Cicada/main/packaging/debian/usr/bin/cicada-usershub-lecture -o /tmp/cicada-usershub-lecture
sudo bash /tmp/cicada-usershub-lecture --db geonature2db --client 192.0.2.10/32 --code CICADA

# Base sur le serveur CICADA lui-même (GeoNature installé à côté)
sudo cicada-usershub-lecture --db geonature2db --docker-local --code CICADA
```

`--client` est l'adresse du serveur CICADA vue par le serveur de base. Le script est aussi installé par le paquet (`/usr/bin/cicada-usershub-lecture`, un seul fichier) : on peut le copier tel quel sur le serveur de base. Pendant l'installation, l'installateur web le sert aussi sous `http://<serveur-cicada>:4567/usershub-lecture.sh` ; il cesse d'écouter une fois l'instance installée.

Le script :

- vérifie que la base contient bien les tables et colonnes UsersHub lues par CICADA, et compte les comptes actifs qui ont un profil sur l'application (`--code`, défaut `CICADA`). Il prévient si l'application n'existe pas ou si personne n'y a de profil ;
- crée le compte (`--role`, défaut `cicada_usershub`), avec le droit de lire les seules **colonnes** utiles (compte, empreintes du mot de passe, actif, groupes, droits par application, fiche d'organisme), et vérifie que tout le reste lui est refusé ;
- ajoute à `pg_hba.conf` une ligne pour **cette base, ce compte et ce serveur** (`--client`, répétable, ou les réseaux Docker avec `--docker-local`), puis recharge PostgreSQL **sans le redémarrer**. Il signale une ligne plus haut qui l'emporterait (`reject`, `peer`…) ;
- pour un serveur CICADA **distant** (`--client`), exige `ssl = on` et écrit une ligne `hostssl` : PostgreSQL refuse alors toute connexion en clair de ce compte ([Base sur un autre serveur](#base-distante)). `--sans-ssl` lève cette exigence, pour un réseau privé sûr uniquement ;
- vérifie la connexion, puis affiche les valeurs à saisir à l'écran (ou les lignes du `.env`), dont le mot de passe généré.

Autres options : `--port` (défaut `5432`), `--schema` (défaut `utilisateurs`), `--password` (imposer un mot de passe). Le script peut être relancé : il garde alors le mot de passe, sauf `--password`. `cicada-usershub-lecture --help` liste les options.

**Sans accès root au serveur de base** (base hébergée) : `cicada-usershub-lecture --sql` affiche le SQL des droits, à faire lancer par l'administrateur de la base (`psql -d <base> -v role=cicada_usershub -v mdp='…' -v schema=utilisateurs`). La ligne de `pg_hba.conf` reste alors à ajouter à la main.

### Base sur un autre serveur {#base-distante}

CICADA vérifie lui-même les mots de passe : avec une base distante, les **empreintes** passent sur le réseau. La connexion doit donc être chiffrée, des deux côtés :

- **côté PostgreSQL** : `ssl = on` (Debian l'active d'origine, avec le certificat auto-signé `ssl-cert-snakeoil`) et une ligne `hostssl` — c'est ce que fait `cicada-usershub-lecture --client`. Il refuse de continuer si `ssl` est coupé et donne les lignes à ajouter (`ssl`, `ssl_cert_file`, `ssl_key_file`, rechargement sans redémarrage) ;
- **côté CICADA** : chiffrement `require` — choisi par l'installateur quand la base n'est pas sur ce serveur (champ « Chiffrement de la connexion »), à choisir à l'écran sinon. Une base distante lue en `prefer` déclenche l'avertissement `authentication.W005` au démarrage.

`require` chiffre sans vérifier l'identité du serveur. Pour la vérifier aussi (`verify-full`) : déposer le certificat de l'autorité qui a signé celui de PostgreSQL dans `/etc/cicada/usershub/ca.crt` sur le serveur CICADA (dossier monté en lecture seule dans le conteneur web), puis `USERSHUB_DB_SSLMODE=verify-full` et `USERSHUB_DB_SSLROOTCERT=/etc/cicada/usershub/ca.crt` dans le `.env`, et `cicada_compose up -d`. Le nom dans `USERSHUB_DB_HOST` doit être celui du certificat.

## Tester et activer

Dans *Administration › Paramètres › Connexion* :

1. Saisir la base, le compte de lecture et le code de l'application, puis **« Tester »**. Le test se connecte à la base, lit chaque table, vérifie que l'application existe, et fait le bilan des comptes CICADA actifs : combien pourront se connecter, lesquels seraient refusés, et si **votre** compte pourra entrer.
2. Donner dans UsersHub les profils manquants, puis tester à nouveau.
3. **« Activer »**. L'activation est refusée :
    - si le test échoue, avec sa cause (mot de passe refusé, ligne `pg_hba.conf` manquante, port filtré…) ;
    - si **votre** compte ne pourrait pas se connecter (pas de compte UsersHub à votre adresse email, compte désactivé, pas de profil) : vous seriez enfermé dehors ;
    - tant que vous n'avez pas confirmé, si des comptes actifs ne pourront plus se connecter (leur nombre est affiché).

Une fois la connexion active, toute modification des réglages est testée avant d'être enregistrée. Activation et retour sont inscrits dans l'historique d'activité (onglet « Système »).

Le même bilan s'obtient en ligne de commande, quel que soit le mode en service :

```bash
sudo docker exec cicada_prod_web python manage.py verifier_usershub          # bilan + comptes refusés
sudo docker exec cicada_prod_web python manage.py verifier_usershub --tous   # + comptes autorisés
```

Codes retour : `0` = personne n'est refusé, `1` = des comptes seraient refusés, `2` = base injoignable ou réglages manquants.

## Qui peut se connecter {#qui-peut-se-connecter}

Les comptes qui ont un profil sur **l'application CICADA** dans UsersHub, directement ou par un groupe. Le profil choisi (Lecteur ou autre) n'importe pas : les droits dans CICADA se règlent dans CICADA. Un changement de groupe ou de profil vaut dès la connexion suivante, sans redémarrage. **Retirer un droit** (ou désactiver le compte dans UsersHub) bloque les nouvelles connexions, et ferme une session déjà ouverte au plus tard lors de son prochain renouvellement (moins de 30 minutes). Pour couper l'accès immédiatement, désactiver aussi le compte dans CICADA (*Administration › Utilisateurs*).

### Ce qui vient de UsersHub, et ce qui n'en vient jamais

À la connexion, CICADA retrouve le compte CICADA (par son lien au compte UsersHub, sinon par son **adresse email**) ou le crée, et le rattache à l'organisme de UsersHub, retrouvé par son `uuid_organisme` ou créé : **UsersHub fait foi pour l'organisme**. Rien n'est synchronisé en dehors des connexions : un organisme UsersHub apparaît dans CICADA à la première connexion d'un de ses membres, un changement d'organisme est pris en compte à la connexion suivante.

Les **droits CICADA** ne viennent jamais de UsersHub : rôle (admin d'organisme, rédacteur principal, super admin), référents, sites, plans. Un compte créé à la connexion est un simple « utilisateur », sans mot de passe CICADA : il voit en lecture les plans de son organisme et demande l'accès pour devenir référent. Le mot de passe saisi est vérifié par le serveur CICADA ; il n'est ni stocké ni journalisé.

### Comptes existants

- Un compte CICADA dont l'**email** est celui du compte UsersHub est relié à la première connexion : il garde son rôle et ses plans.
- Avec un email différent, un **second compte**, vide, serait créé. Consigne : créer le compte UsersHub avec l'email déjà utilisé dans CICADA, ou corriger l'adresse du compte CICADA avant sa première connexion.
- **Les personnes sans compte UsersHub ne peuvent plus se connecter** : elles doivent demander un compte UsersHub avec l'email de leur compte CICADA. Le message de refus de la page de connexion le leur dit.
- L'interface d'administration Django (`/admin/`) garde sa propre connexion par mot de passe, réservée au personnel technique.

## Changer de mode après l'installation

Depuis *Administration › Paramètres › Connexion* : « Activer » passe en mode GeoNature, « Désactiver la connexion GeoNature » repasse en mode local. Pour passer à un fournisseur d'identité, voir [Passer de GeoNature / UsersHub à un fournisseur d'identité](fournisseurs-identite.md#depuis-geonature).

- **local → geonature** : les comptes existants sont retrouvés par leur email (voir [Comptes existants](#comptes-existants)).
- **geonature → local** : les comptes créés par GeoNature n'ont pas de mot de passe CICADA ; ils passent par « Mot de passe oublié » (rouvert en mode local). Si votre propre compte n'a pas de mot de passe CICADA, l'écran demande confirmation avant le retour.
- **Changer de base UsersHub** (préproduction → production) : les liens entre comptes désignent les comptes de l'**ancien** UsersHub ; dans le nouveau, un même numéro peut être une autre personne. Défaire les liens avant de basculer (ils se refont par email à la connexion suivante) :

    ```bash
    sudo docker exec cicada_prod_web python manage.py shell -c "from apps.users.models import Role; print(Role.objects.update(usershub_id_role=None))"
    ```

    Mieux : tester une préproduction GeoNature sur une instance CICADA de test, jamais sur la production.

## Cas d'erreur

| Situation | Ce que voit la personne | Que faire |
|---|---|---|
| Identifiant ou mot de passe faux | refus | — |
| Compte UsersHub désactivé | refus (« compte désactivé ») | le réactiver dans UsersHub |
| Compte UsersHub sans profil sur l'application CICADA | refus (« n'a pas accès à CICADA ») | donner le profil dans UsersHub (au compte ou à un de ses groupes) |
| Compte UsersHub sans email | refus | renseigner l'email dans UsersHub |
| Compte CICADA désactivé ou en attente de validation | refus | le réactiver ou le valider dans CICADA |
| Email déjà porté par un compte CICADA relié à un autre compte UsersHub | refus | un administrateur corrige l'email de l'un des deux comptes |
| Base UsersHub injoignable, ou droits du compte de lecture insuffisants | refus : **personne ne peut se connecter** tant que la base est indisponible | « Tester » donne la cause ; le journal de l'application aussi (`Connexion UsersHub : …`, `cicada_compose logs web`) ; secours ci-dessous |
| Mode GeoNature sans base ni code d'application | « connexion non configurée » pour tout le monde ; avertissement `authentication.W004` au démarrage | renseigner la base à l'écran, ou secours ci-dessous |
| Organisme absent de la base UsersHub | connexion acceptée, organisme inchangé | — |
| Organisme exclu (`GEONATURE_AUTH_ORGANISMES_EXCLUS`) | connexion acceptée, sans organisme | — |

## Secours : revenir aux comptes CICADA {#secours}

Si plus personne ne peut entrer (base UsersHub injoignable, profil retiré à tous…), sur le serveur :

```bash
sudo docker exec cicada_prod_web python manage.py connexion_locale
```

La commande remet la connexion par comptes CICADA sans redémarrage, et réaffiche le formulaire de mot de passe s'il avait été masqué ([fournisseurs d'identité](fournisseurs-identite.md#masquer-le-formulaire-de-mot-de-passe)). Les réglages UsersHub sont conservés : la connexion GeoNature se réactive depuis l'écran. Les comptes sans mot de passe CICADA passent par « Mot de passe oublié », ou :

```bash
sudo docker exec -it cicada_prod_web python manage.py changepassword <email>
```

## Versions testées {#versions-testees}

Le schéma `utilisateurs` de UsersHub est créé par les migrations de **pypnusershub** : c'est sa version qui compte, pas celle de GeoNature. Chaque ligne a été vérifiée (10/2026) sur le schéma produit par cette version : `cicada-usershub-lecture`, connexion chiffrée depuis un autre serveur, droit direct et par un groupe, anciennes et nouvelles empreintes de mot de passe (md5, bcrypt), refus (sans droit, désactivé, connexion en clair), `verifier_usershub`.

| GeoNature / UsersHub | pypnusershub | |
|---|---|---|
| GeoNature 2.13.4 | 1.6.11 | ✅ |
| GeoNature 2.14.2 | 2.1.5 | ✅ |
| GeoNature 2.15.4 | 3.0.2 | ✅ |
| UsersHub 2.4.8 | 3.0.3 | ✅ — aussi sur un serveur réel (PostgreSQL 17, base partagée avec GeoNature) |
| GeoNature 2.16.4 | 3.1.0 | ✅ |
| GeoNature 2.17.5 | 3.2.2 | ✅ |
| GeoNature `develop` | 3.3.1 | ✅ |

## Instances déjà en service {#instances-en-service}

Jusqu'à la version 0.1.63, CICADA pouvait aussi vérifier les comptes par l'**API GeoNature** (`GEONATURE_AUTH_SOURCE=api`, `GEONATURE_AUTH_URL`, `GEONATURE_AUTH_ID_APPLICATION`). Cette vérification est **retirée** : l'API GeoNature ne contrôle que le droit sur GeoNature lui-même, jamais sur CICADA. Une instance en mode GeoNature mise à jour **sans** base UsersHub configurée n'a plus aucun moyen de connexion : avertissement `authentication.W004` au démarrage (qui signale le `GEONATURE_AUTH_URL` resté dans le `.env`), page de connexion « non configurée ». Une instance en connexion locale n'est pas concernée.

**Configurer la base avant la mise à jour, ou juste après** :

1. **Dans UsersHub** : l'application CICADA existe (noter son `code_application`) et les groupes qui doivent entrer y ont un profil. Avec l'ancienne vérification, des comptes entraient sans ce profil : ils seront refusés.
2. **Mettre à jour**, puis dans *Administration › Paramètres › Connexion* : copier la commande du compte de lecture et la lancer **sur le serveur de la base UsersHub** ([Le compte de lecture](#le-compte-de-lecture)).
3. **Saisir** la base, le compte de lecture et le code, puis **« Tester »** : le bilan liste les comptes qui seront refusés. Donner les profils manquants dans UsersHub, tester à nouveau.
4. **« Activer »**, puis essayer avec un compte qui a le profil, et avec un compte qui ne l'a pas (« n'a pas accès à CICADA »).
5. Retirer du `.env` les anciennes lignes `GEONATURE_AUTH_URL`, `GEONATURE_AUTH_ID_APPLICATION` et `GEONATURE_AUTH_SOURCE`, puis `cicada_compose up -d`.

Les comptes CICADA ne sont pas touchés : le lien avec le compte UsersHub reste le même.

**Variante par le `.env`** (sans passer par l'écran) : ajouter à `/var/lib/cicada/.env` les lignes affichées par `cicada-usershub-lecture` (`GEONATURE_AUTH_CODE_APPLICATION`, `USERSHUB_DB_*`). Avant de recréer les conteneurs, vérifier qui pourra se connecter avec ce nouveau `.env`, dans un conteneur temporaire ([`cicada_compose`](installation.md#8-modifier-la-configuration)) :

```bash
cicada_compose run --rm --no-deps --entrypoint python web manage.py verifier_usershub
```

puis `cicada_compose up -d`.

## Limites de la connexion par UsersHub

CICADA ne peut pas réutiliser le module d'authentification de GeoNature (pypnusershub, une bibliothèque liée à GeoNature) : il refait la vérification en lisant la base UsersHub, ce qui a un coût :

- **Un accès à la base UsersHub** : compte de lecture, ligne `pg_hba.conf`, port ouvert depuis le serveur CICADA (une fois, à l'installation).
- **Dépendance au schéma `utilisateurs`** : tables et colonnes lues vérifiées de pypnusershub 1.6 à 3.3 ([Versions testées](#versions-testees)). Avant de monter une version de pypnusershub qui modifie ce schéma, relancer « Tester ».
- **Le mot de passe transite par le serveur CICADA**, qui le compare à l'empreinte. Avec un fournisseur OpenID Connect, la personne le saisit sur la page du fournisseur et CICADA ne le voit jamais.
- **Pas de session partagée** : se connecter à GeoNature ne connecte pas à CICADA, et inversement.

Un **fournisseur d'identité OpenID Connect** (Keycloak, Microsoft Entra ID…) lève ces limites : il se règle à côté, dans le même onglet, sans changer de mode ([Connexion par un fournisseur d'identité](fournisseurs-identite.md)).

---

Pour les développeurs : règles, code et tests de la connexion dans la [fiche « Connexion et sessions »](https://github.com/RNF-SI/Cicada/blob/develop/docs/fonctionnalites/24-connexion.md).
