# Référence de la configuration

Cette page liste **tout** ce qui se règle dans `/var/lib/cicada/.env` d'une instance installée par le paquet Debian, les fichiers du serveur, et les commandes utiles à l'exploitant. Elle tient une ligne par réglage : l'explication reste dans la page qui traite le sujet, indiquée en face.

**En bref**

- la configuration d'une instance tient dans un fichier, `/var/lib/cicada/.env` (root seul), écrit par le formulaire d'installation ;
- après une modification : `cicada_compose up -d` ([Installation § 8](installation.md#8-modifier-la-configuration)) ;
- un réglage présent à la fois dans le fichier et dans *Administration › Paramètres* : le fichier l'emporte et verrouille le champ à l'écran, sauf le mode de connexion et la source de l'exploration ([ci-dessous](#ce-qui-lemporte-le-fichier-ou-lecran)) ;
- une variable absente des tableaux ci-dessous n'a **aucun effet**, même ajoutée au fichier : le paquet ne la transmet pas à l'application ([Fixé dans le paquet](#fixe-dans-le-paquet)) ;
- aucune commande n'est à lancer après une mise à jour : migrations, référentiels et index de recherche se font au démarrage.

---

## Modifier la configuration {#modifier}

```bash
sudo nano /var/lib/cicada/.env
cicada_compose up -d            # recrée les conteneurs dont la configuration a changé
cicada_compose ps               # tous les services « Up » ou « Up (healthy) »
```

`cicada_compose` est une fonction à définir dans votre session : voir [Installation § 8](installation.md#8-modifier-la-configuration). Elle choisit les bons fichiers Compose d'après `DB_TYPE` et `TRAEFIK_ENABLED`.

Le fichier contient des secrets (`SECRET_KEY`, mots de passe, jetons) : il est copié dans chaque [sauvegarde](installation.md#7-sauvegarder-et-restaurer), à traiter comme lui.

### Ce qui l'emporte : le fichier ou l'écran {#ce-qui-lemporte-le-fichier-ou-lecran}

Plusieurs réglages se saisissent aussi dans *Administration › Paramètres* (super administrateur), sans redémarrage.

| Réglage | Règle |
|---|---|
| Connexion GeoNature / UsersHub : libellé, organismes exclus, code de l'application, base UsersHub | le `.env` l'emporte s'il est renseigné **autrement qu'à sa valeur par défaut** ; le champ est alors verrouillé à l'écran |
| **Mode de connexion** (comptes CICADA ou GeoNature) | **l'écran l'emporte** ; `AUTH_PROVIDER` ne sert que tant que rien n'a été choisi à l'écran |
| Identité de l'instance (identifiant, nom, adresse publique), adresse du hub, jetons du hub | le `.env` l'emporte, champ par champ, s'il est renseigné ; champ verrouillé à l'écran |
| **Source de l'exploration** (`local` ou `hub`) | **l'écran l'emporte** ; `CICADA_EXPLORATION_SOURCE` ne sert que tant que rien n'a été choisi à l'écran |

Pour rendre la main à l'écran : videz la ligne dans le `.env` (gardez `NOM=`), puis `cicada_compose up -d`.

---

## Réglages du fichier `.env` {#reglages}

« Installateur » : la valeur est écrite par le formulaire d'installation. Le défaut est celui qui s'applique quand la ligne est absente ou vide.

### Instance et adresses

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `SECRET_KEY` | clé secrète de l'instance. **Obligatoire.** Ne la changez jamais : toutes les sessions seraient fermées, et les secrets saisis à l'écran (mot de passe UsersHub, jetons du hub, secrets des fournisseurs d'identité) deviendraient illisibles, à ressaisir | installateur | — |
| `ALLOWED_HOSTS` | noms de domaine acceptés, séparés par des virgules. **Obligatoire** | installateur : `<domaine>,localhost,127.0.0.1,web` | [Installation § 9](installation.md#9-dépannage) |
| `CORS_ALLOWED_ORIGINS` | adresses (avec `https://`) autorisées à appeler l'API depuis un navigateur | installateur : adresse publique et accès direct par le port | [Installation § 9](installation.md#9-dépannage) |
| `SITE_URL` | adresse publique de l'instance, portée par les liens des e-mails | `http://localhost:4200` : à renseigner | [Envoi des emails](email.md) |
| `CICADA_VERSION` | version en service. **Écrite par les mises à jour** : ne pas la modifier à la main | installateur | [Installation § 6](installation.md#6-mettre-à-jour) |

### Base de données

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `DB_TYPE` | `docker` : base dans un conteneur du paquet ; `existing` : PostgreSQL existant. Choisit les fichiers Compose ; le changer ne déplace pas les données | `docker` | [Installation § 3.3](installation.md#33-base-de-données-postgresql) |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | base, compte et mot de passe de l'application | installateur | [Installation § 3.3](installation.md#33-base-de-données-postgresql) |
| `POSTGRES_HOST` | serveur de la base. `db` = conteneur du paquet ; `host.docker.internal` = PostgreSQL installé sur ce serveur | `db` | [PostgreSQL sur le serveur CICADA](installation.md#postgresql-sur-le-serveur-cicada) |
| `POSTGRES_PORT` | port PostgreSQL | `5432` | — |
| `POSTGRES_SSLMODE` | chiffrement de la connexion (valeurs de libpq). `require` pour une base sur un autre serveur (installateur) ; vide pour la base Docker | vide | [Installation § 8](installation.md#8-modifier-la-configuration) |
| `POSTGRES_CONNECT_TIMEOUT` | délai de connexion à la base, en secondes : une base injoignable fait échouer la requête vite, au lieu de bloquer le serveur plus de deux minutes | `5` | — |

### Redis

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `REDIS_PASSWORD` | mot de passe du conteneur Redis (cache, file des tâches). **Obligatoire** | installateur | — |

Redis est toujours le conteneur `redis` du paquet : son adresse n'est pas réglable.

### E-mail

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `EMAIL_HOST` | serveur SMTP de la structure ; vide : aucun email n'est envoyé | vide | [Envoi des emails](email.md) |
| `EMAIL_PORT` | port SMTP | `587` | [Envoi des emails](email.md) |
| `EMAIL_USE_TLS` | STARTTLS (`true` / `false`) | `true` | [Envoi des emails](email.md) |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | compte SMTP ; vides si le serveur n'exige pas d'authentification | vides | [Envoi des emails](email.md) |
| `DEFAULT_FROM_EMAIL` | adresse d'expédition | `noreply@cicada.fr` | [Envoi des emails](email.md) |
| `EMAIL_TIMEOUT` | délai maximal d'un appel SMTP, en secondes | `15` | [Envoi des emails](email.md) |

### Connexion

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `AUTH_PROVIDER` | `local` (comptes CICADA) ou `geonature` (comptes UsersHub). Le mode choisi à l'écran l'emporte. Toute autre valeur (`keycloak`…) est signalée au démarrage et vaut `local` | `local` | [Connexion par GeoNature](connexion-geonature.md) |
| `GEONATURE_AUTH_LIBELLE` | nom affiché sur la page de connexion | `GeoNature` | [Connexion par GeoNature](connexion-geonature.md) |
| `GEONATURE_AUTH_ORGANISMES_EXCLUS` | `id_organisme` UsersHub qui ne sont pas de vrais organismes, séparés par des virgules | vide | [Connexion par GeoNature](connexion-geonature.md) |
| `GEONATURE_AUTH_CODE_APPLICATION` | `code_application` de CICADA dans UsersHub | vide | [Vérification par la base UsersHub](connexion-geonature.md#verification-par-la-base-usershub) |
| `USERSHUB_DB_HOST` / `USERSHUB_DB_PORT` / `USERSHUB_DB_NAME` | base UsersHub | vide / `5432` / vide | [Vérification par la base UsersHub](connexion-geonature.md#verification-par-la-base-usershub) |
| `USERSHUB_DB_USER` / `USERSHUB_DB_PASSWORD` | compte de lecture créé par `cicada-usershub-lecture` | vides | [Vérification par la base UsersHub](connexion-geonature.md#verification-par-la-base-usershub) |
| `USERSHUB_DB_SSLMODE` | chiffrement de la connexion : `require` pour une base distante (installateur), `verify-full` pour vérifier aussi le serveur | `prefer` | [Base sur un autre serveur](connexion-geonature.md#base-distante) |
| `USERSHUB_DB_SCHEMA` | schéma des tables UsersHub | `utilisateurs` | [Vérification par la base UsersHub](connexion-geonature.md#verification-par-la-base-usershub) |
| `GEONATURE_AUTH_TIMEOUT` | délai de connexion à la base UsersHub, en secondes | `10` | [Vérification par la base UsersHub](connexion-geonature.md#verification-par-la-base-usershub) |
| `USERSHUB_DB_SSLROOTCERT` | avec `verify-ca` / `verify-full` : certificat de l'autorité, dans `/etc/cicada/usershub/` | vide | [Base sur un autre serveur](connexion-geonature.md#base-distante) |
| `GEONATURE_AUTH_URL` | ancienne vérification par l'API GeoNature, **retirée**. Encore lue pour l'avertissement de démarrage `authentication.W004` : supprimez la ligne | vide | [Connexion par GeoNature](connexion-geonature.md) |

Les fournisseurs d'identité (Keycloak, Entra ID…) ne se règlent qu'à l'écran : [Connexion par Keycloak et autres fournisseurs](fournisseurs-identite.md).

### Sécurité, proxys et publication du site

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `NUM_PROXIES` | nombre de proxys devant l'application, pour lire l'adresse réelle du client (limite des essais de connexion). `2` derrière Apache / Nginx ; `1` avec Traefik seul ; `2` avec Traefik derrière un Apache (installateur) | `2` | [Installation § 8](installation.md#8-modifier-la-configuration) |
| `FRONTEND_PORT` | port de l'hôte où le frontend est publié (sans Traefik) | `80` ; installateur : port choisi | [Installation § 4](installation.md#4-publier-le-site-derrière-apache-ou-nginx) |
| `FRONTEND_BIND` | interface de ce port. `127.0.0.1` quand l'Apache / Nginx d'entrée est sur ce serveur : le port n'est plus joignable depuis le réseau | `0.0.0.0` | [Installation § 4](installation.md#4-publier-le-site-derrière-apache-ou-nginx) |
| `FRONTEND_PROXYS_CONFIANCE` | reverse proxy d'**une autre machine** qui joint ce port directement : adresses ou plages CIDR, séparées par des virgules, dont l'en-tête `X-Forwarded-For` est cru. Le proxy de ce serveur et Traefik le sont sans réglage | vide | [Sécurité § 2](securite-supervision.md#num-proxies) |
| `ENABLE_SSL` | `true` : site publié en HTTPS. Cookies `Secure` et en-tête HSTS côté application (la redirection vers HTTPS reste au proxy d'entrée). Écrit par l'installateur : `true` avec Traefik ou en accès Apache / Nginx `https` | `false` | [Sécurité § 3](securite-supervision.md#3-https-et-en-têtes) |
| `TRAEFIK_ENABLED` | `true` : Traefik publie le site en HTTPS (Let's Encrypt) à la place du port du frontend. Choisit les fichiers Compose | `false` | [Installation § 3.2](installation.md#32-configuration-du-site) |
| `CICADA_DOMAIN` | avec Traefik : nom de domaine du site | installateur | [Installation § 3.2](installation.md#32-configuration-du-site) |
| `ACME_EMAIL` | avec Traefik : adresse de contact Let's Encrypt. **Obligatoire avec Traefik** | installateur | [Installation § 3.2](installation.md#32-configuration-du-site) |
| `TRAEFIK_HTTP_PORT` / `TRAEFIK_HTTPS_PORT` | avec Traefik : ports de l'hôte, à déplacer si un Apache occupe déjà 80 / 443 | `80` / `443` | [Installation § 3.2](installation.md#32-configuration-du-site) |

### Tâches de fond

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `CELERY_CONCURRENCY` | nombre de processus du worker Celery (e-mails, tâches planifiées, publication vers le hub) | `2` | [Installation § 8](installation.md#8-modifier-la-configuration) |

### Application

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `JWT_SESSION_DUREE_MAX_JOURS` | durée maximale d'une session : reconnexion obligatoire au-delà, même si l'utilisateur est actif | `7` | [Sécurité et supervision](securite-supervision.md) |
| `LOG_LEVEL` | niveau des journaux de l'application (`DEBUG`, `INFO`, `WARNING`, `ERROR`) | `INFO` | [Sécurité et supervision](securite-supervision.md) |
| `CICADA_DB_STATEMENT_TIMEOUT_MS` | durée maximale d'une requête SQL du serveur web, en millisecondes | `90000` | — |
| `TAXREF_IMPORT_OPTS` | options de l'import de TaxRef au démarrage. `--lite` : TaxRef allégé, pour une instance de démonstration | vide (TaxRef complet) | [Référentiels](referentiels.md) |
| `EXPORT_MAP_TILE_URL` | serveur de tuiles du fond de carte des exports (fiches action, fiches de suivi), modèle `…/{z}/{x}/{y}.png`. Remplacez-le par le serveur de votre structure pour que la zone cartographiée ne parte pas vers OpenStreetMap. **Laissé vide** (`EXPORT_MAP_TILE_URL=`), le fond de carte est coupé : cartes sur fond uni, aucun appel sortant | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` | — |
| `EXPORT_MAP_ATTRIBUTION` | mention de la source du fond de carte, imprimée sur la carte | `© OpenStreetMap` | — |

### Fédération et hub

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `CICADA_INSTANCE_ID` | identifiant de l'instance dans l'exploration fédérée (`rnf`, `cen-aura`). Ne plus le changer une fois l'instance raccordée au hub | vide (l'instance se dit `local`) ; se saisit aussi à l'écran | [Hub d'exploration fédérée](hub.md) |
| `CICADA_INSTANCE_LABEL` | nom affiché chez les autres structures | vide ; se saisit aussi à l'écran | [Hub d'exploration fédérée](hub.md) |
| `CICADA_PUBLIC_URL` | adresse publique transmise avec chaque plan publié | vide ; installateur : `SITE_URL` si la fédération est cochée | [Hub d'exploration fédérée](hub.md) |
| `CICADA_HUB_URL` | adresse du hub | vide ; se saisit aussi à l'écran | [Hub d'exploration fédérée](hub.md) |
| `CICADA_HUB_PUSH_TOKEN` / `CICADA_HUB_READ_TOKEN` | jetons de dépôt et de lecture délivrés par le hub | vides ; se saisissent aussi à l'écran | [Hub d'exploration fédérée](hub.md) |
| `CICADA_EXPLORATION_SOURCE` | `local` (index de l'instance) ou `hub` (exploration nationale). Le choix fait à l'écran l'emporte | `local` | [Hub d'exploration fédérée](hub.md) |
| `CICADA_HUB_PUSH_AUTO` | publication automatique chaque nuit vers le hub (si la structure a consenti au partage) | `true` | [Hub d'exploration fédérée](hub.md) |
| `CICADA_HUB_HTTP_AUTORISE` | accepter une adresse de hub en `http://` saisie à l'écran ou reçue du serveur de suivi : banc d'essai uniquement (les jetons partiraient en clair). Sinon, `https://` est exigé | `false` | [Hub d'exploration fédérée](hub.md) |

### Suivi, sauvegardes et mises à jour

| Variable | Rôle | Défaut | Voir |
|---|---|---|---|
| `TRACKING_API_URL` | adresse de l'API de suivi (heartbeat, adhésion au hub, informations RGPD) | installateur, depuis `/etc/cicada/cicada.conf` | [Infrastructure](infrastructure.md) |
| `CICADA_SAUVEGARDES_A_GARDER` | nombre de sauvegardes récentes conservées | `7` | [Installation § 7](installation.md#7-sauvegarder-et-restaurer) |
| `CICADA_SAUVEGARDE_DOSSIER` | dossier des sauvegardes | `/var/backups/cicada` | [Installation § 7](installation.md#7-sauvegarder-et-restaurer) |
| `CICADA_MAJ_ESPACE_MIN_GO` | espace libre exigé (Go) avant une mise à jour | `5` | [Installation § 7](installation.md#7-sauvegarder-et-restaurer) |
| `CICADA_MAJ_DELAI_DEMARRAGE` | secondes laissées à l'application pour démarrer après une mise à jour | `1800` | [Installation § 7](installation.md#7-sauvegarder-et-restaurer) |

Ces quatre derniers réglages sont lus par les commandes du serveur (`cicada-update`, `cicada-backup`) : ils valent sans `cicada_compose up -d`.

---

## Fixé dans le paquet {#fixe-dans-le-paquet}

Ces valeurs ne se règlent pas dans le `.env` d'une instance installée par le paquet : ajouter la variable correspondante n'a aucun effet.

| Sujet | Valeur | Variable sans effet |
|---|---|---|
| Mode de l'application | production, jamais en mode débogage | `DEBUG` |
| Impersonation (« se connecter en tant que ») | lecture seule, 1 h au plus | `IMPERSONATION_ECRITURE` |
| Envoi des e-mails | par SMTP dès que `EMAIL_HOST` est renseigné, sinon aucun envoi ([Envoi des emails § 1](email.md#1-configurer-le-serveur-smtp)) | `EMAIL_BACKEND` |
| Journaux | fichiers JSON dans `/var/log/cicada/` ; le niveau se règle par `LOG_LEVEL` | `LOG_SQL`, `LOG_DIR` |

!!! note "Les exports appellent un serveur de tuiles externe"
    Pour dessiner la carte d'une fiche action ou d'une fiche de suivi, le **serveur** CICADA télécharge les tuiles qui couvrent l'emprise auprès de `tile.openstreetmap.org` : ce service reçoit donc la zone cartographiée. Pour l'éviter, renseignez `EXPORT_MAP_TILE_URL` avec le serveur de tuiles de votre structure ([Application](#application)). Sans accès à Internet depuis le serveur, la carte est dessinée sur un fond uni et l'export se fait quand même : après trois tuiles sans réponse, le fond de carte est abandonné pendant cinq minutes, pour que l'export ne paie pas le délai de chaque tuile. Pour le couper durablement, laissez `EXPORT_MAP_TILE_URL` vide.

L'installateur écrit aussi `EMAIL_BACKEND` et `INSTANCE_TOKEN` dans le `.env` : ces lignes sont sans effet (l'identité de l'instance auprès du serveur de suivi est `/etc/cicada/instance_token`). Sur une instance installée avant ce changement, les lignes `REDIS_HOST`, `REDIS_PORT` et `DJANGO_PORT` restent dans le `.env`, sans effet : elles peuvent y rester.

---

## Fichiers du serveur {#fichiers}

| Chemin | Contenu | Droits |
|---|---|---|
| `/var/lib/cicada/.env` | configuration de l'instance, secrets compris | root, `600` (dossier `/var/lib/cicada` : root, `750`) |
| `/etc/cicada/cicada.conf` | adresses de l'API de suivi et du hub de RNF, fixées à la construction du paquet (heartbeat, formulaire d'installation). Vous n'avez pas à y toucher | lisible par tous, sans secret ; conservé aux mises à jour du paquet |
| `/etc/cicada/instance_token` | identité de l'instance auprès du serveur de suivi, créée à l'installation du paquet. **Absente des sauvegardes** : à garder dans votre coffre | root, `600` ; monté en lecture seule dans les conteneurs |
| `/etc/cicada/usershub/` | certificat de l'autorité de la base UsersHub distante (`USERSHUB_DB_SSLROOTCERT`) | monté en lecture seule dans le conteneur web |
| `/usr/share/cicada/` | fichiers Compose du paquet (`docker-compose*.yml`, `compose-files.sh`) et outils de maintenance. **Remplacés à chaque version** : ne pas les modifier | fichiers du paquet |
| `/var/lib/cicada/maintenance/` | état des mises à jour (`tentative.json`), copies des fichiers Compose des dernières versions installées | root, `700` |
| `/var/lib/cicada/updates/` | échange avec l'application : nouvelle version annoncée, demande de mise à jour, compte rendu, état des sauvegardes | utilisateur de l'application (uid 999), `750` |
| `/var/backups/cicada/` | sauvegardes, un dossier chacune (`CICADA_SAUVEGARDE_DOSSIER`) | root, `700` |
| `/var/log/cicada/` | journaux de l'application : `django.log`, `error.log`, `audit.log` (rotation par `/etc/logrotate.d/cicada`), `battement-taches`, programmation de Celery beat | écrits par les conteneurs |
| `/var/log/cicada-maint/` | journaux des outils root : `updater.log`, `heartbeat.log`, journal du conteneur en échec d'une mise à jour (`maj-…-<conteneur>.log`) | root, `750` |
| volumes Docker `cicada_postgres_data`, `cicada_media_files`, `cicada_static_files`, `cicada_redis_data`, `cicada_traefik_letsencrypt` | base (si `DB_TYPE=docker`), documents déposés, fichiers statiques, Redis, certificats Traefik | voir [Installation § 11](installation.md#11-ce-quil-ne-faut-jamais-faire) |

---

## Commandes utiles {#commandes}

### Sur le serveur

| Commande | Rôle | Voir |
|---|---|---|
| `sudo cicada-update` (ou `status`) | état : versions, conteneurs, dernière mise à jour, sauvegardes | [Installation § 6](installation.md#maj-mal-passee) |
| `sudo cicada-update install [VERSION]` | mettre à jour (dernière version du dépôt, ou celle indiquée) | [Installation § 6](installation.md#6-mettre-à-jour) |
| `sudo cicada-update retry` | relancer une mise à jour annulée ou défaite | [Installation § 6](installation.md#maj-mal-passee) |
| `sudo cicada-update rollback [--oui]` | revenir à la version d'avant la dernière mise à jour, ou terminer un retour arrière interrompu | [Installation § 6](installation.md#maj-mal-passee) |
| `sudo cicada-update resume` | reprendre une mise à jour interrompue (fait seul au démarrage) | [Installation § 6](installation.md#maj-mal-passee) |
| `sudo cicada-backup [--sans-fichiers]` | sauvegarder maintenant | [Installation § 7](installation.md#7-sauvegarder-et-restaurer) |
| `sudo cicada-backup --liste` / `--verifier NOM` | lister les sauvegardes / en relire une | [Installation § 7](installation.md#7-sauvegarder-et-restaurer) |
| `sudo cicada-restore NOM [--fichiers] [--avec-sa-version] [--oui]` | restaurer une sauvegarde (sans `--oui` : explique seulement) | [Installation § 7](installation.md#7-sauvegarder-et-restaurer) |
| `sudo /usr/bin/cicada-heartbeat` | envoyer le heartbeat maintenant | [Installation § 9](installation.md#9-dépannage) |
| `sudo cicada-prepare-db --client IP` (ou `--docker-local`) | **sur le serveur de base** : créer le compte, la base, PostGIS et les schémas de CICADA. Options : `--db-name`, `--db-user`, `--password`, `--port`, `--sans-ssl`, `--init-sql` | [Installation § 3.3](installation.md#33-base-de-données-postgresql) |
| `sudo cicada-usershub-lecture --db BASE --client IP` (ou `--docker-local`) | **sur le serveur de la base GeoNature** : créer le compte de lecture UsersHub. Options : `--role`, `--password`, `--code`, `--schema`, `--port`, `--sans-ssl` ; `--sql` affiche seulement le SQL des droits | [Vérification par la base UsersHub](connexion-geonature.md#verification-par-la-base-usershub) |

### Dans l'application

Toutes se lancent par `sudo docker exec cicada_prod_web python manage.py <commande>`.

| Commande | Rôle | Voir |
|---|---|---|
| `connexion_locale` | secours : revenir aux comptes CICADA quand la connexion GeoNature ou un fournisseur d'identité empêche d'entrer, sans redémarrage | [Connexion par GeoNature](connexion-geonature.md) |
| `changepassword EMAIL` | définir le mot de passe CICADA d'un compte (interactif : `docker exec -it`) | — |
| `verifier_usershub [--tous]` | lister les comptes actifs qui seraient refusés en connexion par la base UsersHub, sans rien modifier (code retour 0 : aucun, 1 : au moins un, 2 : base injoignable) | [Instances déjà en service](connexion-geonature.md#instances-en-service) |
| `rebuild_search_index` | reconstruire l'index de l'exploration. `--plan ID` (répétable) : un plan seulement ; `--purge` : vider l'index d'abord. Le démarrage le fait seul quand l'index est périmé | [Hub d'exploration fédérée](hub.md) |
| `push_federation` | publier maintenant vers le hub. `--dry-run` : construire sans envoyer ; `--sans-fiche` : sans les fiches des plans (plus rapide) ; `--page-size N` (défaut : 10) ; `--hub URL`, `--token JETON` | [Hub d'exploration fédérée](hub.md) |
| `retrait_federation --confirmer` | retirer du hub tout ce que l'instance a publié, sans toucher au consentement. Sans `--confirmer`, n'écrit rien ; `--hub`, `--token` | [Hub d'exploration fédérée](hub.md) |
| `passage_types_action VERSION` | passer au référentiel des types d'action `VERSION` (ex. `gestref_v1`) : **simulation** par défaut ; `--appliquer` (et `--sans-email`), `--annuler` | [Référentiels et nomenclatures](referentiels.md) |
| `passage_referentiel REF VERSION` | idem pour `pressref`, `taxref`, `habref` ou `types_action` | [Référentiels et nomenclatures](referentiels.md) |

La page *Administration › Référentiels* (super administrateur) fait la même chose que les deux dernières commandes : simulation, application, annulation.
