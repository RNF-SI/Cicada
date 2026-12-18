# Sécurité et supervision

Cette page s'adresse à l'exploitant d'une instance installée par le paquet Debian. Elle décrit ce qui protège l'instance (sessions, limites d'appels, HTTPS, secrets) et ce qu'il faut surveiller (santé, sauvegardes, tâches de fond, journaux).

## En bref

- Les sessions sont courtes et révocables : jeton d'accès de 30 min, session de 7 jours au plus, révocation à la déconnexion et au changement de mot de passe.
- Les essais de connexion sont limités par adresse et par compte. La limite ne vaut que si `NUM_PROXIES` correspond au nombre de proxys devant l'application ([§ 2](#2-limites-dappels-et-essais-de-connexion)).
- Le HTTPS et l'en-tête HSTS se posent sur le proxy d'entrée (Apache, Nginx) ou sur Traefik ([§ 3](#3-https-et-en-têtes)).
- Rangez la `SECRET_KEY` et `/etc/cicada/instance_token` dans un coffre. Changer la `SECRET_KEY` oblige à ressaisir des secrets enregistrés en base ([§ 4](#4-secrets)).
- **Aucune alerte n'est envoyée par e-mail.** La page *Administration › Mise à jour* affiche les alertes, et les fichiers d'état du serveur permettent une supervision externe ([§ 5](#5-superviser-une-instance)).
- La liste complète des variables d'environnement est dans la [Référence de la configuration](configuration.md).

Les commandes `cicada_compose …` supposent la fonction définie dans [Installation § 8](installation.md#8-modifier-la-configuration).

---

## 1. Sessions et jetons

L'interface s'authentifie auprès de l'API par des jetons JWT, envoyés dans l'en-tête `Authorization` (pas dans un cookie).

| Élément | Durée ou règle |
|---|---|
| Jeton d'accès | 30 min. L'interface le renouvelle seule : l'utilisateur ne voit rien. |
| Durée absolue d'une session | 7 jours depuis la connexion, même si l'on n'a jamais cessé d'utiliser l'application. L'interface prévient 10 min avant la fin, puis renvoie à la page de connexion. |
| Déconnexion | révoque le jeton de rafraîchissement de la session. |
| Changement de mot de passe | ferme aussitôt les sessions ouvertes ailleurs. |
| Compte désactivé | refusé dès la requête suivante, sans attendre la fin de sa session. |
| Mode GeoNature | un compte retiré ou désactivé dans UsersHub ne peut plus prolonger sa session ([Connexion par GeoNature](connexion-geonature.md)). |
| Lien « mot de passe oublié » | valable 1 h, utilisable une seule fois. 3 e-mails au plus par destinataire et par heure. La réponse est la même que le compte existe ou non. |
| Mots de passe des comptes locaux | 10 caractères au moins, ni trop courant, ni seulement numérique, ni trop proche du nom ou de l'adresse. |

La durée absolue vient du réglage `JWT_SESSION_DUREE_MAX_JOURS` du `.env` (défaut : 7 jours ; [Configuration](configuration.md#application)). Après une modification, recréez les conteneurs (`cicada_compose up -d`).

Une coupure réseau ou une erreur du serveur ne déconnecte jamais l'utilisateur. Seul un refus du serveur (session expirée ou révoquée) le renvoie à la page de connexion, avec le message « session expirée ».

### Impersonation

Un super administrateur peut se connecter « en tant que » un autre utilisateur, pour voir ce qu'il voit. Sur une instance de production :

- la session d'impersonation est en **lecture seule** côté serveur : toute écriture est refusée ;
- elle dure **une heure au plus** et se ferme par « Revenir à mon compte » ou par la déconnexion ;
- elle est refusée si son auteur n'est plus super administrateur actif ;
- un super administrateur ne peut pas en impersonner un autre ;
- chaque session est consignée (auteur, cible, adresse, motif), et toute tentative d'écriture faite pendant la session est journalisée dans `audit.log` avec l'identifiant du super administrateur.

Les connexions par un fournisseur d'identité (Keycloak, Entra ID…) ont leurs propres protections : voir [Connexion par un fournisseur d'identité](fournisseurs-identite.md#sécurité).

---

## 2. Limites d'appels et essais de connexion

### Limites de débit

Les limites sont fixées dans le code, sans réglage :

| Appelant | Limite | Points concernés |
|---|---|---|
| Anonyme | 200 requêtes / heure par adresse | toute l'API |
| Connecté | 5 000 requêtes / heure par compte | toute l'API |
| Connexion | 5 requêtes / minute par adresse | connexion (comptes locaux, GeoNature, fournisseur d'identité), mot de passe oublié, réinitialisation, inscription, état d'une inscription |

Au-delà, l'API répond **429** (« trop de requêtes ») jusqu'à la fin de la fenêtre. `/api/health/` n'est pas limité.

### Essais de mot de passe par compte

En plus de la limite par adresse, les échecs sont comptés par compte, sur 15 minutes :

- après **10 échecs d'une même adresse** sur un compte, cette adresse ne peut plus essayer ce compte ;
- après **30 échecs** sur un compte, toutes adresses confondues, seules les adresses qui ont déjà échoué sur ce compte sont refusées. Le titulaire, depuis une adresse sans échec, entre toujours.

La réponse est **429**, avec le message « Réessayez dans 15 minutes, ou réinitialisez votre mot de passe ». Une connexion réussie ou une réinitialisation du mot de passe remet les compteurs du compte à zéro.

### `NUM_PROXIES` : lire l'adresse réelle du client {#num-proxies}

Derrière des proxys, l'adresse du client se lit dans l'en-tête `X-Forwarded-For`. Chaque proxy y ajoute l'adresse de la machine qui l'a appelé. `NUM_PROXIES` indique combien de proxys se trouvent devant l'application : l'adresse du client est lue à cette position, en partant de la fin de l'en-tête.

| Topologie | `NUM_PROXIES` |
|---|---|
| Apache ou Nginx d'entrée → conteneur frontend (déploiement par défaut) | `2` (défaut) |
| Port du frontend publié directement, sans proxy d'entrée | `1` |
| Traefik seul (il envoie `/api` directement à l'application) | `1` |
| Apache ou Nginx d'entrée → Traefik (ports de Traefik déplacés) | `2` |
| Reverse proxy de la structure → Apache d'entrée → conteneur frontend | `3` |

L'installateur écrit `2` en mode Apache / Nginx, `1` en accès direct au port (« http://domaine:port »), `1` avec Traefik seul et `2` avec Traefik derrière un proxy. Une requête qui joint le port du frontend directement, en contournant l'Apache d'entrée, ne choisit pas l'adresse lue : l'Apache du conteneur frontend efface son `X-Forwarded-For`. Il ne croit cet en-tête que venant du réseau Docker de l'instance (le proxy de ce serveur y arrive, Traefik y est branché) et des adresses de `FRONTEND_PROXYS_CONFIANCE`. Un reverse proxy installé sur **une autre machine** et qui joint le port directement doit donc y être déclaré, par exemple `FRONTEND_PROXYS_CONFIANCE=10.0.30.5` : sinon tous les utilisateurs partagent son adresse. Une fois le virtual host en place, mettez quand même `FRONTEND_BIND=127.0.0.1` ([Installation § 4](installation.md#4-publier-le-site-derrière-apache-ou-nginx)) : le port cesse d'être servi en clair sur le réseau. Vérifiez la valeur si votre topologie diffère : comptez un proxy de plus pour chaque intermédiaire (répartiteur de charge, pare-feu applicatif). Chaque proxy doit **ajouter** l'adresse à l'en-tête : Apache le fait par défaut ; Nginx demande `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`.

Une valeur fausse a un effet visible :

- **trop grande** : l'application lit l'adresse écrite par le client lui-même, qui peut en changer à chaque essai ;
- **trop petite** : l'application lit l'adresse d'un proxy, et tous les utilisateurs partagent les mêmes compteurs (un seul utilisateur bloqué bloque tout le monde).

Pour vérifier, connectez-vous depuis votre poste puis lisez la dernière connexion journalisée. Le champ `ip` doit être l'adresse publique de votre poste :

```bash
sudo grep 'CONNEXION' /var/log/cicada/audit.log | tail -n 1
```

Pour changer la valeur : `NUM_PROXIES=…` dans `/var/lib/cicada/.env`, puis `cicada_compose up -d`.

### Le rôle de Redis

Les compteurs (limites de débit, échecs par compte, e-mails de réinitialisation) sont gardés dans le cache de l'application, c'est-à-dire dans le service `redis`. Sans Redis, ces limites ne peuvent pas s'appliquer : l'application reste accessible et écrit un avertissement dans `django.log`. Surveillez donc l'état du service `redis` ([§ 5](#5-superviser-une-instance)).

---

## 3. HTTPS et en-têtes

### Le HTTPS est porté par le proxy d'entrée

Le conteneur frontend écoute en HTTP. Le chiffrement se fait devant lui :

- **Apache ou Nginx d'entrée** : certificat (certbot), redirection HTTP → HTTPS et en-tête HSTS sont à poser sur le virtual host de CICADA ([Installation § 4](installation.md#4-publier-le-site-derrière-apache-ou-nginx)) :

    ```apache
    Header always set Strict-Transport-Security "max-age=31536000"
    ```

- **Traefik** : il obtient le certificat Let's Encrypt, redirige HTTP vers HTTPS et pose l'en-tête HSTS (un an).

Si l'Apache ou le Nginx d'entrée est sur le même serveur, mettez `FRONTEND_BIND=127.0.0.1` dans `/var/lib/cicada/.env` (défaut : `0.0.0.0`), puis `cicada_compose up -d`. Le port du frontend n'est alors joignable que par le proxy, et plus depuis le réseau en contournant le HTTPS.

L'application sait de son côté qu'elle est servie en HTTPS par le réglage `ENABLE_SSL` ([Configuration](configuration.md#reglages)), que l'installateur écrit à `true` avec Traefik ou en accès Apache / Nginx `https`. Elle marque alors ses cookies `Secure` et pose HSTS sur ses réponses quand le proxy annonce le HTTPS (`X-Forwarded-Proto: https`). Elle ne redirige jamais elle-même vers HTTPS : derrière un proxy qui n'envoie pas cet en-tête, elle verrait chaque requête en clair et la redirection bouclerait. La redirection reste au proxy d'entrée, comme ci-dessus.

### En-têtes posés par le conteneur frontend

L'Apache du conteneur frontend pose ces en-têtes sur toutes les réponses. Ils sont fixés dans l'image, sans réglage.

| En-tête | Valeur |
|---|---|
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` ; `SAMEORIGIN` sous `/aide/`, pour que la référence de l'API s'affiche dans une page de l'aide |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | caméra, micro, géolocalisation, paiement et USB désactivés |
| `Content-Security-Policy-Report-Only` | politique de sécurité du contenu, en observation (voir ci-dessous) |
| `Server` | `Apache`, sans numéro de version |

L'application ajoute aussi `X-Content-Type-Options` et `X-Frame-Options: DENY` sur les réponses de l'API, et un en-tête `X-Correlation-ID` qui permet de retrouver une requête dans les journaux.

### Politique de sécurité du contenu (CSP)

La politique n'autorise que les scripts et les requêtes vers l'instance elle-même, plus les polices, icônes et fonds de carte nécessaires. Elle est **en observation** : le navigateur signale les écarts sans rien bloquer. Elle ne s'applique pas sous `/aide/`.

Le navigateur envoie chaque écart à `/api/csp-report/`. L'application les écrit dans `django.log`, sur une ligne qui commence par `CSP:` (120 rapports par minute au plus, rien en base) :

```bash
sudo grep 'CSP:' /var/log/cicada/django.log | tail
```

Un écart répété signale une ressource à autoriser (par exemple le serveur Matomo de l'instance, s'il est sur un autre domaine) avant que la politique ne bloque.

---

## 4. Secrets

| Secret | Où | Rôle |
|---|---|---|
| `SECRET_KEY` | `/var/lib/cicada/.env` | signe les jetons de session, chiffre des secrets en base (ci-dessous) |
| Mots de passe de la base, de Redis, du serveur de courriel, de UsersHub | `/var/lib/cicada/.env` | accès aux services |
| Jetons du hub (`CICADA_HUB_PUSH_TOKEN`, `CICADA_HUB_READ_TOKEN`) | `/var/lib/cicada/.env`, ou saisis à l'écran | publication vers le hub et lecture de l'exploration nationale |
| `instance_token` | `/etc/cicada/instance_token` | identité de l'instance auprès de l'API de suivi (heartbeat, adhésion au hub) |

`/var/lib/cicada/.env` et `/etc/cicada/instance_token` sont lisibles par root seul, et leurs dossiers modifiables par root seul. Le paquet remet les droits du `.env` et de son dossier à chaque installation ou mise à jour.

Rangez une copie de `/var/lib/cicada/.env` et de `/etc/cicada/instance_token` dans le coffre de mots de passe de votre structure. Le `.env` est aussi dans chaque sauvegarde, mais pas `instance_token` ([Installation § 7](installation.md#7-sauvegarder-et-restaurer)).

### Ce que chiffre la `SECRET_KEY`

Trois secrets saisis dans l'interface sont gardés en base, chiffrés avec une clé dérivée de la `SECRET_KEY` :

- le mot de passe du compte de lecture UsersHub ([Connexion par GeoNature](connexion-geonature.md)) ;
- les secrets des clients des fournisseurs d'identité ([Connexion par un fournisseur d'identité](fournisseurs-identite.md)) ;
- les jetons du hub, qu'ils viennent de l'adhésion ou de la section « Raccordement manuel » ([Hub](hub.md)).

Une copie de la base ne suffit donc pas à les lire : il faut aussi la configuration du serveur.

### Changer la `SECRET_KEY`

Changez-la si elle a pu être lue par un tiers (copie du `.env` égarée, sauvegarde non chiffrée sortie du serveur). Générez une nouvelle valeur, remplacez-la dans `/var/lib/cicada/.env`, puis `cicada_compose up -d`.

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Conséquences :

- toutes les sessions sont fermées : chacun se reconnecte ;
- les liens de réinitialisation de mot de passe en cours ne valent plus ;
- les trois secrets chiffrés ci-dessus deviennent illisibles. **Ressaisissez-les** : mot de passe UsersHub et secrets des fournisseurs dans *Administration › Paramètres › Connexion* ; pour le hub, la page *Administration › Paramètres › Exploration fédérée* signale un jeton illisible : demandez de nouveaux jetons à l'opérateur du hub, puis saisissez-les dans « Raccordement manuel » ([Rejoindre l'exploration nationale](rejoindre-exploration-nationale.md#raccordement-manuel-avec-des-jetons)).

Les variables du `.env` (mots de passe, jetons écrits dans le fichier) ne sont pas touchées.

### Jetons du hub

Ils ne se relisent nulle part : le hub n'en garde que l'empreinte. Pour en obtenir de nouveaux (jeton perdu, `SECRET_KEY` changée, soupçon de fuite), l'opérateur du hub les renouvelle (`enroler_instance <identifiant> --renouveler depot|lecture|tout`, voir [Hub](hub.md#enrôler-une-instance)) : l'ancien jeton cesse aussitôt d'être accepté. Saisissez les nouveaux dans « Raccordement manuel », ou dans `/var/lib/cicada/.env` si l'instance les y tient.

---

## 5. Superviser une instance

### Ce que l'on peut interroger

| Signal | Où | Ce qu'il dit |
|---|---|---|
| `GET /api/health/` | `https://cicada.example.org/api/health/`, sans connexion | `200` et `{"status": "healthy", "service": "cicada"}` : l'application répond. Ne teste ni la base ni Redis : c'est le contrôle de santé Docker du conteneur `web`, qu'une coupure de Redis ne doit pas faire échouer. |
| `GET /api/health/ready/` | `https://cicada.example.org/api/health/ready/`, sans connexion | `200` et `{"status": "ok", "base": "ok", "redis": "ok"}` quand la base et Redis répondent ; `503` et `"degrade"`, avec `"erreur"` en face de ce qui ne répond pas, sinon. C'est celui-ci qu'interroge un outil de supervision. |
| Contrôles de santé Docker | `cicada_compose ps` ou `sudo cicada-update status` | chaque service (base Docker, Redis, application, frontend, worker et beat Celery, Traefik s'il est installé) passe à `unhealthy` quand il ne répond plus |
| Page *Administration › Mise à jour* | interface, super administrateur | dernière mise à jour, dernière sauvegarde, et alertes ci-dessous |
| Heartbeat | serveur de suivi | chaque jour vers 3 h, l'instance annonce sa version au serveur de suivi, qui répond si une mise à jour existe. Elle y joint l'état technique de ses services : santé de chaque conteneur, tâches de fond arrêtées (worker ou beat), sauvegarde en échec ou plus de 48 h sans réussite. L'équipe RNF est prévenue par e-mail quand une instance passe en alerte |

Le contrôle de santé du worker Celery vérifie qu'il répond au ping ; celui de beat, qu'il a programmé une tâche dans les 15 dernières minutes.

### Les alertes de la page *Mise à jour*

La page affiche un encadré rouge quand :

- la **dernière sauvegarde a échoué** (avec sa cause) ;
- **aucune sauvegarde n'a réussi depuis 48 h** ;
- le **worker Celery ne répond plus** : les e-mails ne partent pas, les imports et la publication vers le hub attendent ;
- **beat est arrêté** : plus aucune tâche planifiée ne tourne depuis 15 minutes ([§ 6](#6-tâches-planifiées)).

Le détail côté utilisateur est dans [Mettre à jour l'application](../admin-instance/mise-a-jour.md).

!!! warning "Aucune alerte n'est envoyée par e-mail"
    Ces alertes ne s'affichent que sur la page. Pour être prévenu, branchez votre outil de supervision (Zabbix, Nagios, Uptime Kuma…) sur les fichiers ci-dessous et sur `/api/health/ready/`.

### Les fichiers d'état, pour une supervision externe

Ces fichiers sont ceux que lit la page. Ils se lisent en root.

| Fichier | Contenu |
|---|---|
| `/var/lib/cicada/updates/backups.json` | `derniere_tentative` (`date`, `raison`, `ok`, `erreur`) ; `derniere` (dernière sauvegarde réussie : `nom`, `date`, `version`, `taille`) ; `nombre` de sauvegardes gardées |
| `/var/lib/cicada/updates/update_result.json` | dernière mise à jour : `statut` (`reussie`, `a_jour`, `annulee`, `echec_retour_fait`, `echec_sans_retour`, `retour_demande`), `version`, `timestamp`, `error` (cause), `commande` (à lancer pour reprendre, si besoin) |
| `/var/lib/cicada/updates/update_available.json` | dernière réponse du serveur de suivi : `latest_version`, `latest_summary` (résumé de cette version pour les utilisateurs, #974), `last_check`, `last_check_error` |
| `/var/log/cicada/battement-taches` | réécrit toutes les 5 minutes par une tâche de contrôle. Sa date de modification est le dernier passage de beat **et** du worker. |

Les dates sont au format ISO 8601. Trois contrôles suffisent :

```bash
# Sauvegarde : la dernière tentative a-t-elle réussi ?
sudo python3 -c "import json; t = json.load(open('/var/lib/cicada/updates/backups.json')).get('derniere_tentative') or {}; print(t.get('date'), 'OK' if t.get('ok') else 'ÉCHEC : ' + str(t.get('erreur')))"

# Tâches de fond : un passage dans les 15 dernières minutes ?
sudo find /var/log/cicada/battement-taches -mmin -15 | grep -q . && echo OK || echo "tâches de fond arrêtées"

# Dernière mise à jour
sudo python3 -c "import json; r = json.load(open('/var/lib/cicada/updates/update_result.json')); print(r['statut'], r['version'], r.get('error') or '')"
```

Pour l'âge de la dernière sauvegarde réussie, comparez `derniere.date` à l'heure courante (alerte de la page au-delà de 48 h). Les sauvegardes de nuit sont lancées par `cicada-backup.timer` : `sudo systemctl list-timers 'cicada-*'` montre leur prochain passage, et celui du heartbeat.

---

## 6. Tâches planifiées

Le service `celery-beat` programme ces tâches, que le worker Celery exécute. Les heures sont en heure de Paris.

| Tâche | Fréquence | Rôle |
|---|---|---|
| Battement | toutes les 5 min | note son passage dans `/var/log/cicada/battement-taches` : preuve que beat et le worker tournent ([§ 5](#5-superviser-une-instance)) |
| Ménage des fichiers de documents | chaque jour à 0 h 15, avant la sauvegarde | supprime de `media/plans/` et `media/enjeux/` les fichiers qu'aucun document ne désigne plus et datant de plus d'un jour (dépôt interrompu, fichiers de documents supprimés avant la version qui les efface). Un document supprimé à l'écran efface son fichier aussitôt |
| Imports de sites bloqués | chaque heure, à h 40 | passe en échec un import en masse de sites en attente ou en cours depuis plus de 2 h (serveur redémarré pendant l'import), avec le nombre de sites traités |
| Purge des journaux d'erreurs | chaque jour à 3 h 00 | supprime de la page « Logs d'erreurs » les erreurs acquittées de plus de 30 jours et les autres de plus de 90 jours |
| Purge des jetons expirés | chaque jour à 3 h 40 | retire de la liste de révocation les jetons de session déjà expirés |
| Purge des notifications | chaque jour à 4 h 00 | supprime les notifications lues de plus de 90 jours |
| Expiration des inscriptions | chaque jour à 5 h 00 | passe en « expirée » les demandes d'inscription en attente depuis plus de 30 jours et supprime les comptes en attente correspondants |
| Publication vers le hub | chaque nuit, à une heure propre à l'instance entre 1 h et 5 h | dépose l'index des plans validés sur le hub. Ne fait rien sans hub configuré, sans partage consenti ou si `CICADA_HUB_PUSH_AUTO=false` ([Rejoindre l'exploration nationale](rejoindre-exploration-nationale.md#la-publication)) |
| Suivi de l'adhésion au hub | toutes les 30 min | relit auprès de l'API de suivi une demande d'adhésion en attente. Ne fait rien sans demande en attente. |
| Relance du retrait du hub | chaque heure, à h 15 | retente le retrait des plans du hub quand le partage a été décoché pendant que le hub était injoignable. Ne fait rien sinon. |

Hors de Celery, deux minuteries systemd tournent sur l'hôte :

| Minuterie | Fréquence | Rôle |
|---|---|---|
| `cicada-backup.timer` | chaque nuit vers 0 h 45 | sauvegarde vérifiée ([Installation § 7](installation.md#7-sauvegarder-et-restaurer)) |
| `cicada-heartbeat.timer` | chaque jour vers 3 h, et 5 min après le démarrage | heartbeat vers l'API de suivi |

---

## 7. Journaux

### Journaux de l'application

Les conteneurs de l'application écrivent dans `/var/log/cicada/` sur l'hôte, une ligne JSON par événement :

| Fichier | Contenu | Rotation (`/etc/logrotate.d/cicada`) |
|---|---|---|
| `django.log` | journal général : avertissements, tâches de fond, rapports CSP | chaque jour (ou dès 50 Mo), 14 fichiers gardés |
| `error.log` | erreurs seulement | chaque jour (ou dès 50 Mo), 14 fichiers gardés |
| `audit.log` | actions des utilisateurs et connexions (ci-dessous) | chaque semaine (ou dès 50 Mo), 26 fichiers gardés |

Chaque ligne porte l'identifiant de corrélation de sa requête (`correlation_id`), le même que l'en-tête `X-Correlation-ID` de la réponse : il relie une erreur vue par un utilisateur à ses traces.

`audit.log` trace :

- **chaque écriture de l'API** (`POST`, `PUT`, `PATCH`, `DELETE`) d'un utilisateur connecté : compte, adresse e-mail, méthode, chemin, adresse IP, code de réponse et, en impersonation, l'identifiant du super administrateur ; les écritures anonymes refusées aussi ;
- **chaque connexion**, réussie (compte, mode de connexion, adresse IP) ou refusée (motif, adresse IP, et une empreinte courte de l'identifiant saisi, jamais la saisie elle-même).

Un super administrateur lit ces trois fichiers depuis *Administration › Logs serveur* ([Journaux d'erreurs et du serveur](../admin-instance/journaux.md)).

### Page « Logs d'erreurs »

Les erreurs de l'application et des tâches de fond sont aussi enregistrées en base et listées dans *Administration › Logs d'erreurs*, où un super administrateur les acquitte. Elles sont gardées 90 jours, ou 30 jours une fois acquittées ([§ 6](#6-tâches-planifiées)).

### Journaux Docker

Chaque conteneur garde au plus 5 fichiers de 10 Mo de journaux Docker. Ils contiennent les mêmes événements que les fichiers ci-dessus, plus la sortie de démarrage (migrations) :

```bash
cicada_compose logs --tail 200 web
cicada_compose logs --tail 200 celery-worker
```

### Journaux de maintenance

Les outils du paquet, lancés par root, écrivent dans `/var/log/cicada-maint/` (lisible par root seul) :

| Fichier | Contenu |
|---|---|
| `updater.log` | déroulé des mises à jour, des sauvegardes, des restaurations et des retours arrière |
| `maj-<date>-<conteneur>.log` | journal d'un conteneur qui n'a pas démarré pendant une mise à jour, gardé pour le diagnostic |
| `heartbeat.log` | passages du heartbeat |

`updater.log` et `heartbeat.log` tournent chaque semaine (`/etc/logrotate.d/cicada`, huit semaines gardées). Des `maj-*.log`, seuls les 20 plus récents sont gardés : les plus anciens sont supprimés au fil des échecs. La sauvegarde de nuit apparaît aussi dans le journal systemd : `sudo journalctl -u cicada-backup.service`.

---

## 8. Sauvegardes

Une sauvegarde vérifiée est faite chaque nuit et avant chaque mise à jour, dans `/var/backups/cicada/`. Contenu, réglages, restauration et copie hors du serveur : [Installation § 7](installation.md#7-sauvegarder-et-restaurer).

---

## Voir aussi

- [Installation](installation.md) et [Infrastructure](infrastructure.md) : qui parle à qui, ports et flux sortants
- [Référence de la configuration](configuration.md) : toutes les variables de `/var/lib/cicada/.env`
- [Connexion par GeoNature](connexion-geonature.md), [Connexion par un fournisseur d'identité](fournisseurs-identite.md), [Hub](hub.md)
- Pour les développeurs : [connexion et sessions](https://github.com/RNF-SI/Cicada/blob/develop/docs/fonctionnalites/24-connexion.md), [mise à jour](https://github.com/RNF-SI/Cicada/blob/develop/docs/fonctionnalites/22-mise-a-jour.md)
