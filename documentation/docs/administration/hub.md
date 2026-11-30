# Exploiter le hub d'exploration fédérée

Le hub rassemble l'index des instances CICADA qui ont rejoint l'exploration nationale, et sert la recherche transverse. C'est une **API seule, sans interface**, installée sur son propre serveur : il peut tomber sans entraîner les instances, et inversement. Il n'y a qu'un hub, exploité par RNF.

Cette page s'adresse à l'**opérateur du hub**. Pour raccorder une instance au hub, voir [Rejoindre l'exploration nationale](rejoindre-exploration-nationale.md).

**En bref**

- Le hub tourne en deux conteneurs (API + PostgreSQL), derrière Apache en HTTPS ; il se pilote avec la fonction `cicada_hub` ([§ Piloter le hub](#piloter-le-hub)).
- Sa base porte le **registre des instances** : elle se sauvegarde chaque jour ([§ Sauvegarder le hub](#sauvegarder-le-hub)). L'index, lui, se reconstruit seul.
- Une instance entre par **adhésion** (demande depuis son instance, code envoyé par RNF depuis l'API de suivi), ou par `enroler_instance` ([§ Enrôler une instance](#enrôler-une-instance)).
- Monter de version : changer le tag, `pull`, `up -d` ([§ Monter de version](#monter-de-version)).
- Place du hub parmi les autres serveurs (dépôt APT, API de suivi, bases) : [Infrastructure](infrastructure.md).

## Ce que le serveur du hub doit avoir

| | |
|---|---|
| Docker + Docker Compose v2 (2.24 ou plus pour une base externe) | le hub et sa base tournent en conteneurs |
| Apache avec `mod_proxy`, `mod_proxy_http`, `mod_headers`, `mod_ssl` | seul point d'entrée public |
| Un certificat TLS pour le nom public | les dépôts transportent des jetons |
| ~5 Go de disque | image (1,7 Go) + index |

Il n'a **pas** besoin de PostgreSQL installé sur l'hôte, ni de Redis, ni de Celery, ni d'une instance CICADA à côté : l'image `ghcr.io/rnf-si/cicada-hub` embarque le code et les référentiels nationaux.

## Installation

### 1. Récupérer les fichiers de déploiement

L'image est tirée depuis GHCR, mais le compose a besoin de deux fichiers du dépôt : `docker-compose.hub.prod.yml` et `hub/docker/postgres/init.sql` (création des schémas à la première initialisation de la base). Prenez le tag de la version à déployer :

```bash
sudo git clone --depth 1 --branch v0.1.X https://github.com/RNF-SI/Cicada.git /opt/cicada-hub
```

### 2. Configurer

```bash
cd /opt/cicada-hub
sudo cp .env.hub.prod.example .env.hub.prod
sudo chmod 600 .env.hub.prod
sudo nano .env.hub.prod
sudo mkdir -p /var/log/cicada-hub
```

| Variable | Rôle |
|---|---|
| `CICADA_VERSION` | tag de l'image (`0.1.X`, sans le `v`) (défaut : `latest`) |
| `SECRET_KEY` | **requis**. Générer : `python3 -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `ALLOWED_HOSTS` | **requis**. Le nom public du hub, celui du `ServerName` d'Apache. `localhost` et `127.0.0.1` sont toujours admis en plus (contrôle de santé du conteneur) |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | **requis**. Base du hub |
| `POSTGRES_HOST`, `POSTGRES_PORT` | base externe seulement (défaut : `db`, `5432`) |
| `HUB_INSTANCE_ID`, `HUB_INSTANCE_LABEL` | identité du hub, renvoyée par `/api/health/` (défaut : `hub`) |
| `HUB_ADMIN_TOKEN` | jeton partagé avec l'API de suivi, pour l'adhésion ([§ Adhésion](#adhésion-validée-par-rnf-enrôlement-par-lapi-de-suivi)). Vide : l'adhésion est fermée |
| `HUB_FEDERATION_TOKENS`, `HUB_READ_TOKENS` | jetons d'amorce, à laisser vides ([§ Enrôler](#enrôler-une-instance)) |
| `HUB_PORT` | port sur la boucle locale, cible du `ProxyPass` (défaut : `8002`) |
| `DATA_UPLOAD_MAX_MEMORY_SIZE` | taille maximale d'une requête, en octets, à garder égale au `LimitRequestBody` d'Apache (défaut : 100 Mo) |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR` (défaut : `INFO`) |

Le démarrage échoue si `SECRET_KEY`, `ALLOWED_HOSTS` ou `POSTGRES_PASSWORD` manquent : un hub qui démarrerait avec une clé de développement serait pire qu'un hub arrêté. Les jetons des instances ne sont pas dans ce fichier : ils vivent dans le registre, en base.

### Piloter le hub

Toutes les commandes `docker compose` du hub ont besoin du même fichier compose et du même fichier d'environnement. Définissez cette fonction dans votre session (ou dans le `.bashrc` de l'administrateur) :

```bash
cicada_hub() {
  (cd /opt/cicada-hub && sudo docker compose -f docker-compose.hub.prod.yml \
     --env-file .env.hub.prod "$@")
}
```

Avec une base externe, la fonction change : voir [la variante](#variante--base-sur-un-serveur-postgresql-existant).

### 3. Démarrer

```bash
cicada_hub up -d
cicada_hub logs -f hub
```

Au démarrage, le hub applique ses migrations puis importe le découpage administratif, les nomenclatures et les versions des référentiels (types d'action, PressRef, TaxRef, HabRef) avec leurs tables de correspondance. Ce qui est déjà chargé est sauté : redémarrer ne coûte pas de réimport.

Vérification, sur le serveur du hub :

```bash
curl -s http://127.0.0.1:8002/api/health/
# {"statut": "ok", "service": "cicada-hub", "instance": "hub"}
```

`cicada_hub ps` doit montrer `cicada_hub_api` et `cicada_hub_db` en « Up (healthy) ». La base n'expose aucun port : pour une session SQL, `cicada_hub exec db psql -U cicada_hub_user cicada_hub`.

### Variante : base sur un serveur PostgreSQL existant

Par défaut, la base du hub tourne en conteneur à côté de lui. Là où les bases sont regroupées sur un serveur dédié, on la crée avec l'outil des instances, `cicada-prepare-db`, puis on écarte le conteneur de base.

**Sur le serveur de bases, en root.** `cicada-prepare-db` crée le compte, la base et PostGIS, joue `init.sql`, et n'ouvre `pg_hba.conf` qu'à l'adresse du hub. Le serveur de bases n'a souvent pas d'accès Internet : copiez-y les deux fichiers depuis le clone du hub (`/opt/cicada-hub`).

```bash
#   packaging/debian/usr/bin/cicada-prepare-db  → prepare-db
#   hub/docker/postgres/init.sql                → /tmp/hub-init.sql
# (/tmp et non /root : le script le joue en tant que postgres)
PW=$(head -c 24 /dev/urandom | base64 | tr -d '/+=' | cut -c1-24)
bash prepare-db --db-name cicada_hub --db-user cicada_hub_user --password "$PW" \
    --init-sql /tmp/hub-init.sql --client 192.0.2.20      # adresse du hub
echo "$PW"   # → coffre de mots de passe, puis POSTGRES_PASSWORD du hub
```

Passez le mot de passe avec `--password` : si le script échoue après avoir créé le compte, une relance sans lui garderait un mot de passe que personne n'a vu.

**Sur le hub.** `docker-compose.hub.extdb.yml` désactive le service `db` et la dépendance du hub envers lui. Dans `.env.hub.prod`, renseignez `POSTGRES_HOST` (adresse du serveur de bases), `POSTGRES_PORT=5432`, et `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` tels que passés à `prepare-db`. Puis redéfinissez la fonction avec les **deux** fichiers :

```bash
cicada_hub() {
  (cd /opt/cicada-hub && sudo docker compose -f docker-compose.hub.prod.yml \
     -f docker-compose.hub.extdb.yml --env-file .env.hub.prod "$@")
}
cicada_hub config --services   # « hub » seul ; si « db » apparaît, le 2e fichier manque
cicada_hub up -d && cicada_hub logs -f hub   # « Attente de PostgreSQL (…:5432) », migrations, imports
```

!!! warning "Toujours les deux fichiers"
    Une commande sans `docker-compose.hub.extdb.yml` recrée un conteneur de base vide, et le hub repart sans registre ni index. Mettez la fonction dans le `.bashrc` de l'administrateur.

Si une base locale avait déjà été créée et ne contient **rien** à garder (aucune instance enrôlée), supprimez-la avant de basculer : `cicada_hub down -v` avec la fonction à un seul fichier. `down -v` efface le registre sans retour.

### Sauvegarder le hub

L'index se reconstruit : chaque instance republie son état complet chaque nuit. **Le registre, non** : perdre la base, c'est ré-enrôler chaque structure et lui faire refaire son adhésion ; la restaurer ancienne réactive des jetons révoqués depuis. La base du hub entre donc dans une sauvegarde quotidienne, avec une copie hors du serveur.

Base sur un serveur PostgreSQL (cron quotidien sur ce serveur) :

```bash
sudo -u postgres pg_dump -Fc cicada_hub > /var/backups/cicada_hub_$(date +%F).dump
```

Base en conteneur (cron quotidien sur le hub) :

```bash
cicada_hub exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' \
  | sudo tee /var/backups/cicada_hub_$(date +%F).dump > /dev/null
```

Après une restauration, relisez le registre (`enroler_instance --lister`) et désactivez toute instance révoquée depuis la date de la sauvegarde.

## Apache

```apache
<VirtualHost *:443>
    ServerName hub.cicada.example.org

    SSLEngine on
    SSLCertificateFile      /etc/letsencrypt/live/hub.cicada.example.org/fullchain.pem
    SSLCertificateKeyFile   /etc/letsencrypt/live/hub.cicada.example.org/privkey.pem

    ProxyPreserveHost On
    RequestHeader set X-Forwarded-Proto "https"

    ProxyPass        / http://127.0.0.1:8002/
    ProxyPassReverse / http://127.0.0.1:8002/

    # Un dépôt envoie des pages de plans avec leur fiche complète :
    # ni la taille ni la durée par défaut ne suffisent.
    LimitRequestBody 104857600
    ProxyTimeout 300

    ErrorLog  ${APACHE_LOG_DIR}/cicada-hub-error.log
    CustomLog ${APACHE_LOG_DIR}/cicada-hub-access.log combined
</VirtualHost>
```

Quatre pièges :

1. **Ne pas réécrire `/api`.** Le hub sert tout sous `/api/` et n'a aucun frontend. Un `ProxyPass /api/ …` mal aligné produit des 404 qui ressemblent à un hub vide.
2. **Ne pas filtrer les en-têtes.** Les instances s'authentifient par `X-Federation-Token` (dépôt) et `X-Hub-Token` (lecture), l'API de suivi par `X-Hub-Admin-Token`. Apache les transmet ; un pare-feu applicatif ou un `RequestHeader unset` trop large les coupe, et l'erreur ressemble à un jeton révoqué.
3. **`ALLOWED_HOSTS` contient le `ServerName`.** Avec `ProxyPreserveHost On`, le hub voit le nom public : s'il n'est pas déclaré, tout répond 400.
4. **Taille du corps.** `LimitRequestBody` et `DATA_UPLOAD_MAX_MEMORY_SIZE` restent égaux. Une instance dont les dépôts échouent par manque de place peut envoyer des pages plus petites (`push_federation --page-size N`).

### Variante : derrière un reverse proxy qui porte le HTTPS

Quand un proxy frontal (Apache + certbot, éventuellement ModSecurity) porte le TLS de tous les services et relaie en HTTP :

- **sur le hub**, un vhost `:80` seulement : le bloc ci-dessus sans les lignes `SSL*`, en `<VirtualHost *:80>` ;
- **sur le proxy**, un vhost `:80` qui redirige vers HTTPS, le certificat (`certbot certonly --apache -d hub.cicada.example.org`), puis un vhost `:443` qui relaie vers `http://192.0.2.20/` avec `ProxyPreserveHost On`, `RequestHeader set X-Forwarded-Proto "https"`, les mêmes `LimitRequestBody` et `ProxyTimeout`, et **`SecRuleEngine Off`** si ModSecurity est actif : le hub est une API à jeton, et le jeu de règles CRS bloquerait le texte libre des plans et plafonnerait les corps vers 13 Mo ;
- **DNS interne** : les instances hébergées sur le même réseau joignent le hub par son nom public. Si le pare-feu ne fait pas de *NAT reflection*, ce nom est injoignable de l'intérieur (`curl` : `Could not connect … after 0 ms`) alors que le hub répond de l'extérieur. Faites résoudre le nom vers l'adresse interne du proxy par le résolveur DNS du réseau (sur pfSense : *Services › DNS Resolver › Host Overrides*), pas par `/etc/hosts` : les conteneurs d'une instance ne lisent pas celui de l'hôte. Vérifiez depuis le conteneur de l'instance qui publiera :

```bash
sudo docker exec cicada_prod_web python -c \
  "import urllib.request as u; print(u.urlopen('https://hub.cicada.example.org/api/health/').read())"
```

## Enrôler une instance

Une instance a **deux** jetons : un de dépôt, un de lecture. Ils sont distincts parce que lire n'est pas écrire, et que révoquer l'un ne doit pas emporter l'autre. Le hub n'en garde que l'**empreinte** : un jeton perdu se renouvelle, il ne se relit pas.

Deux chemins mènent au registre :

| | Adhésion (chemin ordinaire) | `enroler_instance` |
|---|---|---|
| Qui tire les jetons | l'instance elle-même ; seules les empreintes voyagent | le hub, qui les affiche une fois |
| Ce qu'on remet à la structure | rien (un code de confirmation, par e-mail) | les deux jetons, à saisir dans son *Raccordement manuel* |
| Prérequis | `HUB_ADMIN_TOKEN` sur le hub et l'API de suivi | un accès au serveur du hub |

### Adhésion validée par RNF (enrôlement par l'API de suivi)

1. La structure demande l'adhésion depuis son instance (*Administration › Paramètres › Exploration fédérée*). Sa demande arrive dans l'admin de l'**API de suivi** (*Instances › Adhésions au hub*), et un e-mail la signale à RNF.
2. RNF **prend contact** avec la structure, vérifie que la demande vient bien d'elle, puis lance l'action « Envoyer le code de confirmation » (code de 8 caractères, valable 7 jours, invalidé après 5 saisies erronées). Pour refuser : saisir le motif dans la fiche, puis l'action « Refuser ».
3. La structure saisit le code sur son instance. Un code juste vaut acceptation : l'API de suivi enrôle l'instance sur le hub (`POST /api/federation/enrolements/`) avec les seules empreintes de ses jetons.

La procédure côté API de suivi (variables, e-mails, admin) : [tracking-api/INSTALLATION.md](https://github.com/RNF-SI/Cicada/blob/develop/tracking-api/INSTALLATION.md).

L'adhésion suppose un jeton d'administration partagé entre le hub et l'API de suivi. Tirez-le une fois :

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Reportez-le dans `HUB_ADMIN_TOKEN` du `.env.hub.prod` **et** du `.env` de l'API de suivi, puis `cicada_hub up -d` (et redémarrez l'API de suivi). Il permet d'enrôler n'importe quelle instance : ne le transmettez à personne. Vide (défaut), l'enrôlement par l'API de suivi répond 403 et seul `enroler_instance` enrôle.

Un identifiant déjà enrôlé avec d'autres jetons est refusé (409), sans rien modifier : c'est à trancher sur le hub avec `enroler_instance`.

### Une structure qui rejoint l'exploration après coup

Une structure qui avait décliné le partage à l'installation et change d'avis suit le même circuit d'adhésion : rien de particulier à faire sur le hub. Côté instance, tout se fait depuis l'écran : [Rejoindre l'exploration nationale](rejoindre-exploration-nationale.md).

### `enroler_instance` : enrôler à la main

Pour une instance de recette, ou quand l'adhésion n'est pas possible :

```bash
cicada_hub exec hub python manage.py enroler_instance cen-exemple \
     --libelle "CEN Exemple" --url https://cicada.cen-exemple.example.org
```

La commande affiche les deux jetons **une seule fois**. Transmettez-les à l'administrateur de l'instance par un canal sûr : il les saisit dans *Raccordement manuel* ([Rejoindre l'exploration nationale](rejoindre-exploration-nationale.md#raccordement-manuel-avec-des-jetons)). L'identifiant passé à la commande doit être **exactement** celui de l'instance.

```bash
cicada_hub exec hub python manage.py enroler_instance cen-exemple --renouveler depot   # ou lecture, tout ; l'ancien cesse aussitôt
cicada_hub exec hub python manage.py enroler_instance cen-exemple --desactiver         # refuse ses jetons, n'efface rien
cicada_hub exec hub python manage.py enroler_instance cen-exemple --reactiver
cicada_hub exec hub python manage.py enroler_instance cen-exemple --libelle "…" --url "…"   # corrige le nom ou l'adresse
cicada_hub exec hub python manage.py enroler_instance --lister                         # registre, plans publiés
```

**Désactiver ne dépublie pas** : l'index déjà déposé reste servi. Retirer ses données est une décision de la structure, qu'elle prend depuis son instance ([Se retirer](rejoindre-exploration-nationale.md#se-retirer)) ; la confondre avec une suspension d'accès ferait disparaître des plans à la première suspicion.

!!! note "Jetons d'amorce"
    `HUB_FEDERATION_TOKENS` / `HUB_READ_TOKENS` (`rnf:jeton,cen:jeton`) servaient à accueillir les premières instances avant le registre. Ils ne valent que pour une instance **absente du registre** : dès qu'elle y figure, un jeton d'environnement portant son nom est refusé, pour qu'une révocation en base ne soit pas annulée par une variable oubliée. Laissez-les vides. Une instance qui publie encore ainsi apparaît dans `--lister` sous « Publient sans être enrôlées » : enrôlez-la (`enroler_instance <id>`), remettez-lui ses nouveaux jetons, puis retirez son entrée des variables.

## Suivre l'état de la fédération

Sur le serveur du hub, sans jeton :

```bash
cicada_hub exec hub python manage.py enroler_instance --lister
```

Par l'API, avec le jeton de dépôt ou de lecture d'une instance enrôlée :

```bash
curl -s -H "X-Hub-Token: <jeton-lecture>" \
     https://hub.cicada.example.org/api/federation/instances/
```

Elle rend, par instance : enrôlée ou non, active ou suspendue, date de la dernière publication **réussie**, nombre de plans et de documents publiés, et `en_retard` au-delà de 48 h sans publication réussie. Aucun jeton ni empreinte n'y figure.

Journaux : `cicada_hub logs hub`, et `/var/log/cicada-hub/` sur l'hôte. Le hub ne tourne pas en root : au démarrage, son conteneur rend ce dossier à l'utilisateur de l'application (UID 999 dans le conteneur), puis abandonne les privilèges ; le code de l'image lui reste en lecture seule.

## Régulation des dépôts

Chaque instance publie chaque nuit, à une heure qui lui est propre entre 1 h et 5 h. Pour que les pics ne saturent pas le hub, l'ouverture d'un lot répond **429** avec un en-tête `Retry-After` au-delà d'un certain nombre de dépôts simultanés ; l'instance réessaie alors plus tard, seule (jusqu'à 6 fois).

| Réglage du hub | Valeur |
|---|---|
| `HUB_LOTS_CONCURRENTS_MAX` — autres instances en cours de dépôt | 3 |
| `HUB_RETRY_AFTER_SECONDES` — délai suggéré par le 429 | 600 |
| `HUB_LOT_DUREE_MAX_MINUTES` — au-delà, un lot jamais terminé est tenu pour expiré et ne compte plus | 180 |
| `HUB_RETARD_PUBLICATION_HEURES` — au-delà sans publication réussie, l'instance est marquée `en_retard` | 48 |

Ce sont les valeurs de l'image : le compose livré ne transmet pas ces variables au conteneur, elles ne se règlent donc pas dans `.env.hub.prod`.

Un dépôt porte l'**état complet** de l'instance : une nuit sautée ne perd rien. À la fin d'un dépôt complet, le hub retire les plans de cette instance qui n'y figurent plus ; un dépôt interrompu ne retire rien. Une instance n'a qu'un dépôt ouvert à la fois : en ouvrir un nouveau (republication, tâche relancée) clôt le précédent, dont les plans déjà reçus restent ; seul le dernier peut retirer des plans.

## Monter de version

```bash
cd /opt/cicada-hub
sudo git fetch --tags && sudo git checkout v0.1.Y
sudo sed -i 's/^CICADA_VERSION=.*/CICADA_VERSION=0.1.Y/' .env.hub.prod
cicada_hub pull
cicada_hub up -d
```

Le `git checkout` met à jour les fichiers compose ; `CICADA_VERSION` choisit l'image. Les migrations et les nouveaux référentiels s'appliquent au démarrage. Le hub garde toutes les versions des référentiels qu'il a vues, même quand une livraison ne les contient plus : il relie ainsi les codes des instances qui ne sont pas encore passées à la même version.

L'index n'est pas reconstruit par la montée de version : ce qu'une nouvelle version publie de plus arrive avec la publication suivante de chaque instance.

## Recette après déploiement

```bash
# 1. Le hub répond, à travers Apache
curl -s https://hub.cicada.example.org/api/health/

# 2. Une instance enrôlée publie (sur le serveur de l'instance)
sudo docker exec cicada_prod_web python manage.py push_federation

# 3. Le hub a reçu ses plans
cicada_hub exec hub python manage.py enroler_instance --lister

# 4. Le hub sert ce qu'elle a publié (jeton de lecture de cette instance)
curl -s -H "X-Hub-Token: <jeton-lecture>" \
     "https://hub.cicada.example.org/api/exploration/plans/?q=<un-nom-de-plan>"
curl -s -H "X-Hub-Token: <jeton-lecture>" \
     "https://hub.cicada.example.org/api/exploration/plans/<instance>:<slug>/"
```

5. Sur l'instance, *Administration › Paramètres › Exploration fédérée*, « Vérifier maintenant » : hub joignable, instance reconnue et active. La page *Exploration* annonce une portée nationale et renvoie des plans des autres structures. Si le hub est injoignable, l'exploration répond une erreur explicite au lieu de se replier sur les seuls plans locaux.

Cette recette vérifie ce que rien d'autre ne voit : la traversée d'Apache (en-têtes de jetons transmis, `ALLOWED_HOSTS` aligné sur le `ServerName`, taille et durée des dépôts). Une instance de taille réelle est le meilleur test pour `LimitRequestBody`, `ProxyTimeout` et `DATA_UPLOAD_MAX_MEMORY_SIZE` : surveillez sa première publication (historique des publications de l'instance, `cicada_hub logs hub`).

## Pour les développeurs

Architecture et API du hub, pourquoi il sort du même dépôt que CICADA, banc d'essai local : [hub/README.md](https://github.com/RNF-SI/Cicada/blob/develop/hub/README.md). Règles de la fédération, parité des deux `filters.py`, tests de banc : [21. Exploration fédérée](https://github.com/RNF-SI/Cicada/blob/develop/docs/fonctionnalites/21-federation.md). Ce déploiement rejoué en machines virtuelles : [packaging/vm-bench](https://github.com/RNF-SI/Cicada/blob/develop/packaging/vm-bench/README.md) (scénarios `federation` et `a-z`).
