# Publier une version de CICADA

Cette page s'adresse aux **mainteneurs du projet**, qui publient une nouvelle version : images Docker, paquet `.deb`, dépôt APT, API de suivi. Pour **mettre à jour une instance**, rien de tout cela : le bouton *Administration › Mise à jour* suffit ([Installation § 6](installation.md#6-mettre-à-jour)).

**En bref**

- tout `develop` sur `main`, `version.txt` à jour, puis un tag `vX.Y.Z` posé sur `develop` (§§ 1-2) ;
- le tag construit les images et le `.deb` ; on publie le `.deb` sur le dépôt APT et l'on annonce la version à l'API de suivi (§§ 4-5) ;
- la release GitHub porte les notes de version (§ 5) ;
- les instances se mettent ensuite à jour par leur bouton ; un serveur de recette peut recevoir le `.deb` à la main (§ 7).

> Vue d'ensemble des serveurs et de leurs liens (dépôt APT, API de suivi, hub, serveur de bases) : [Infrastructure](infrastructure.md).

## Vue d’ensemble

- Les **images Docker** (backend, frontend, hub) sont construites et poussées sur GHCR lors d’un **push de tag** `v*` (ex. `v0.1.13`) — voir `.github/workflows/docker-publish.yml`. Le tag est posé **sur `develop`** (cf. §2).
- Le **package .deb** est construit dans le même workflow, **après les tests** (`.github/workflows/build-deb.yml`, appelé par `docker-publish.yml`) : un seul tag déclenche images Docker + .deb avec la même version, et un tag dont les tests échouent ne produit ni l'un ni l'autre.
- Le paquet est ensuite **publié dans le dépôt APT** (cf. §4) : les instances le reçoivent par `apt` ou par le bouton « Mettre à jour ». L'installation directe du .deb (`dpkg -i`, §7) reste possible, notamment pour les instances d'une version antérieure à la 0.1.51, qui n'ont pas encore la clé actuelle du dépôt.

## 1. Préparer la version

- Décider du numéro de version (ex. `0.1.21`).
- **`version.txt`** : à mettre à jour à la main, le versionnage est **manuel**.
- **`packaging/debian/DEBIAN/control`** et **`packaging/debian/etc/cicada/cicada.conf`** : écrasés automatiquement par la CI lors du build .deb. Les mettre à jour est optionnel (utile uniquement pour les builds locaux).

## 2. Bumper la version et créer le tag

Le tag se pose **sur `develop`**, qui est la branche de référence des releases : c’est de là que sont sorties toutes les versions depuis la 0.1.31. **Avant de poser le tag, tout `develop` doit être sur `main`** : `main` porte la dernière version publiée, son arbre doit être celui du tag.

**Avant le tag, rejouer en local ce que le tag va construire.** Les commits poussés directement sur `develop` n'ont vu aucune CI (elle ne tourne que sur les PR et les tags) : une erreur n'apparaît qu'une fois le tag posé, quand l'image ou le paquet ne se construit pas. C'est arrivé à la 0.1.59 (bundle initial au-delà du budget de 1 Mo : l'image frontend n'a pas été publiée).

```bash
docker compose exec frontend npm run build:prod     # budgets compris, comme l'image
docker compose exec frontend npx tsc --noEmit       # inclut les specs E2E, comme le job typecheck
docker compose exec web python manage.py makemigrations --check --dry-run
packaging/check-installer.sh                         # installateur web du .deb
```

```bash
git checkout develop
git pull

# Mettre à jour version.txt
echo "0.1.21" > version.txt
git add version.txt
git commit -m "chore: bump version 0.1.21"

git push origin develop

# Mettre tout develop sur main AVANT le tag. En fast-forward si main n'a
# rien que develop n'a pas ; sinon, fusion --no-ff (jamais de push forcé).
git fetch origin
if git merge-base --is-ancestor origin/main origin/develop; then
    git push origin develop:main
else
    git checkout main && git pull
    git merge --no-ff develop -m "Merge develop into main (v0.1.21)"
    git push origin main && git checkout develop
fi
# main doit avoir exactement l'arbre de develop (aucune sortie attendue)
git diff origin/main develop --stat

# Créer et pousser le tag
git tag v0.1.21
git push origin v0.1.21
```

**Effets :**

- Le workflow **Docker Build & Push** lance d'abord toute la suite de tests (`tests.yml`, appelé par le workflow) puis, **seulement si elle passe**, publie les images `ghcr.io/rnf-si/cicada-backend:0.1.13`, `ghcr.io/rnf-si/cicada-frontend:0.1.13` (et `:latest`). Un tag dont les tests échouent ne publie aucune image : corriger, puis poser un nouveau tag (jamais réécrire un tag publié). Le tag doit être de la forme `vX.Y.Z`, sinon les workflows s'arrêtent.
- Dans le même run, le job **paquet-deb** (workflow `build-deb.yml`), lancé lui aussi après les tests, produit un artefact `cicada_0.1.13_amd64.deb` (téléchargeable depuis l’onglet Actions ou la Release GitHub si vous en créez une).

La version du .deb est dérivée du tag (`v0.1.13` → `0.1.13`), donc elle reste alignée avec les images Docker.

## 3. Construire le .deb en local (alternative)

Si vous préférez ne pas utiliser la CI :

```bash
cd packaging
VERSION=0.1.13 TRACKING_API_URL="https://tracking.cicada.reserves-naturelles.org/api" ./build-deb.sh
```

Le fichier généré est `packaging/build/cicada_0.1.13_amd64.deb`.

`build-deb.sh` lance d'abord `packaging/check-installer.sh` (pyflakes sur le code Python du paquet, puis déroulé de l'installateur web pour chaque configuration du formulaire) et refuse de construire le paquet en cas d'échec. La même vérification tourne en CI (job `installer-check`). Elle existe parce que les versions 0.1.56 à 0.1.58 ont été livrées avec un installateur qui plantait au clic sur « Installer ».

## 4. Publier sur le dépôt APT

Sur le serveur qui héberge le dépôt APT (`apt.cicada.reserves-naturelles.org`), en root.
Le dépôt (reprepro) est dans `/var/www/repos/cicada` ; la clé de signature est dans le trousseau
de root (`/root/.gnupg`) et **sa sauvegarde dans le coffre de mots de passe de l'équipe**, avec sa
phrase secrète. Clé actuelle : créée le 2026-10-05, expire le 2031-10-04 — à prolonger ou remplacer avant.

### 4.1 Publier une version

```bash
sudo -i
cd /root
curl -fLO https://github.com/RNF-SI/Cicada/releases/download/vX.Y.Z/cicada_X.Y.Z_amd64.deb
curl -fsSLO https://raw.githubusercontent.com/RNF-SI/Cicada/vX.Y.Z/packaging/apt-repo/publish.sh
bash publish.sh cicada_X.Y.Z_amd64.deb
```

- `publish.sh` demande la phrase secrète de la clé **en ligne de commande** (`Enter passphrase:`, rien ne
  s'affiche à la saisie) : la publication se fait donc en session interactive. Il se termine par
  « Publié : cicada X.Y.Z » ou par un **ÉCHEC** explicite.
- reprepro ne garde **qu'une version** par paquet : publier X.Y.Z remplace la précédente.

⚠️ **`reprepro list` ne prouve pas la publication.** Il lit la base de reprepro, pas l'index que lisent les
instances. Si la signature échoue (`gpgme gave error Pinentry:62: Timeout` : la fenêtre de saisie ne s'est
pas affichée), le paquet est enregistré mais l'index public reste à l'ancienne version (constaté en 0.1.55).
`publish.sh` le vérifie ; à la main :

```bash
grep -A1 "^Package: cicada" /var/www/repos/cicada/dists/stable/main/binary-amd64/Packages   # Version: X.Y.Z
ls -l /var/www/repos/cicada/dists/stable/InRelease                                          # daté du jour
# Sinon : saisir la phrase en ligne de commande, puis réécrire l'index
export GPG_TTY=$(tty); gpg-connect-agent updatestartuptty /bye
echo test | gpg --pinentry-mode loopback --clearsign > /dev/null
reprepro -b /var/www/repos/cicada export stable
```

Mettre ensuite l'**API de suivi** à la même version : c'est elle qui annonce la mise à jour aux instances
(`LATEST_VERSION`, lu par leur heartbeat). Un seul script, sur le même serveur, toujours en `sudo -i` :

```bash
cd /root
curl -fsSLO https://raw.githubusercontent.com/RNF-SI/Cicada/vX.Y.Z/tracking-api/mettre-a-jour.sh
bash mettre-a-jour.sh vX.Y.Z --verifier   # contrôles seuls, rien ne change
bash mettre-a-jour.sh vX.Y.Z
```

Il retrouve l'API par son service (`cicada-tracking-api`), contrôle tout **avant** de rien modifier, sauvegarde
la base, passe le code sur l'étiquette, installe les dépendances, migre, redémarre, vérifie que l'API répond et
se termine par « Mise à jour terminée ». En cas d'échec avant toute migration, il remet le code et les
dépendances de départ, sans avoir redémarré le service. Le relancer est sans risque.

| Contrôle | Ce qui arrivait sans lui (constaté le 13/11/2026, 0.1.50 → 0.1.72) |
|---|---|
| Le compte de l'API est propriétaire de ses tables | tables créées par `postgres` : migrations refusées (`droit refusé pour la table tracking_instances`). Le script s'arrête et écrit le SQL à lancer sur le serveur de la base (`/root/cicada-tracking-droits.sql`, psql ou DBeaver) |
| `SECRET_KEY` propre au serveur | la nouvelle version refuse de démarrer ; le script en tire une au sort |
| Version publiée sur le dépôt APT | la version était annoncée avant d'être installable et le bouton « Mettre à jour » échouait. Non publiée : code mis à jour, version **non annoncée** (sortie 3) — publier, puis relancer |
| Aucun fichier du dépôt modifié sur le serveur | changement de version impossible |

Particularités du serveur de production, prises en charge par le script : le clone (`/home/tracking/Cicada`) est
posé sur une étiquette (`git pull` y est impossible) et n'a pas le même propriétaire que `tracking-api/`
(`www-data`) ; la base est sur le serveur de bases, d'où une sauvegarde par l'application
(`/var/backups/cicada-tracking/`, les 5 dernières). Rejoué en conteneurs par
`tracking-api/tests/mise-a-jour/lancer.sh`.

Pour faire apparaître le bouton sans attendre la nuit : bouton **« Vérifier les mises à jour »** de la page
Administration > Mise à jour (paquet ≥ 0.1.57). Il dépose `/var/lib/cicada/updates/check_trigger.json`, que
`cicada-heartbeat-check.path` transforme en passage immédiat de `cicada-heartbeat` ; un échec d'interrogation de l'API
de suivi s'affiche sur la page (`last_check_error`). Sur une instance plus ancienne, en ligne de commande :
`sudo systemctl start cicada-heartbeat.service`, puis `sudo cat /var/lib/cicada/updates/update_available.json`.
⚠️ Le bouton ne corrige pas un `LATEST_VERSION` oublié : il ne fait que relire ce que l'API de suivi annonce.

### 4.2 Script d'installation en une commande

`packaging/apt-repo/install.sh` est servi à la racine du dépôt (`…/install.sh`, cf. guide d'installation).
À redéposer quand il change :

```bash
curl -fsSL -o /var/www/repos/cicada/install.sh \
  https://raw.githubusercontent.com/RNF-SI/Cicada/vX.Y.Z/packaging/apt-repo/install.sh
```

### 4.3 Créer un dépôt, changer de clé

- **Nouveau dépôt** (autre serveur, banc de test) : `packaging/apt-repo/init-repo.sh` crée la configuration
  reprepro, la clé et le vhost proposé. **Ne pas le lancer sur un dépôt existant** : il réécrit
  `conf/distributions`, et un `Label` différent fait refuser le dépôt par `apt` sur les instances.
- **Changer de clé** sur le dépôt existant : créer la clé (`gpg --quick-gen-key`), remplacer la ligne
  `SignWith:` de `conf/distributions`, exporter la partie publique dans `cicada-repo-key.gpg`
  (`gpg --armor --export`), republier un paquet, **sauvegarder la clé secrète dans le coffre**.
  Puis mettre à jour `packaging/apt-repo/cicada-archive-keyring.asc` dans le dépôt git : le paquet
  embarque cette clé, les instances la reçoivent à leur mise à jour suivante. Celles qui se mettent à
  jour par `apt` doivent la recevoir **avant** que l'ancienne cesse de signer — publier d'abord une
  version signée par l'ancienne clé et embarquant la nouvelle, ou les mettre à jour par `dpkg -i`.

### 4.4 Vérification côté client

Sur une machine de test :

```bash
sudo apt update
apt-cache policy cicada
# Une nouvelle version 0.1.13 doit apparaître si le dépôt est à jour
sudo apt install cicada
```

## 5. Résumé du flux réel

| Étape | Action |
|-------|--------|
| 1 | Développement sur `develop`, CI verte. |
| 2 | Bumper `version.txt` et rédiger le [résumé pour les utilisateurs](#resume-utilisateurs) `backend/nouveautes/X.Y.Z.md`, commiter, **mettre tout `develop` sur `main`**, puis créer et pousser le tag `vX.Y.Z` → la CI construit les images Docker et le .deb. |
| 3 | Attendre que **Docker Build & Push** soit vert : il rejoue la suite `Tests` sur le tag, puis construit les images et le `.deb` (job `paquet-deb`). |
| 4 | Créer la release GitHub avec le `.deb` en pièce jointe et ses [notes de version](#notes-de-version) (`gh run download <run_id> -n cicada-deb-X.Y.Z`, puis `gh release create … --notes-file`). |
| 5 | Publier le `.deb` dans le dépôt APT (`publish.sh`, qui vérifie l'index publié) puis mettre l'API de suivi à la version (`tracking-api/mettre-a-jour.sh`, qui annonce `LATEST_VERSION` seulement si le paquet est publié — §4). |
| 5 bis | Sur chaque instance : bouton « Mettre à jour », `sudo apt install cicada`, ou `sudo dpkg -i` du .deb — le `postinst` fait le reste (voir §7). |
| 6 | Vérifier les tags d’images et les logs de démarrage (voir §7.4). |

### Résumé pour les utilisateurs {#resume-utilisateurs}

Chaque version porte, **avant le tag**, un résumé court de ce qu'elle change pour ceux qui utilisent CICADA : `backend/nouveautes/X.Y.Z.md` (règles d'écriture dans `backend/nouveautes/README.md`). Quelques lignes à puces, 800 caractères au plus, vouvoiement, libellés de l'écran ; ni numéro d'issue, ni ce qui ne change rien pour l'utilisateur (dépendances, sécurité interne, CI). Une version sans changement visible n'en a pas : les écrans disent « Corrections et améliorations de stabilité. ».

Ce même texte sert partout :

- **avant l'installation**, l'API de suivi le lit dans son clone du dépôt, posé sur l'étiquette par `mettre-a-jour.sh`, et l'envoie avec `LATEST_VERSION` au heartbeat (`latest_summary`, écrit dans `update_available.json`). La page *Administration › Mise à jour* l'affiche sous la version disponible et en pré-remplit le message de l'annonce, que le super admin relit ;
- **après l'installation**, livré dans l'image, il alimente la page « Nouveautés » et le bandeau « Quoi de neuf », vus une fois par compte ;
- en tête des [notes de version](#notes-de-version) (« En bref »).

Le relire avant le tag : l'image et l'API de suivi (posée sur l'étiquette) le prennent tel qu'il est à l'étiquette, une correction ultérieure ne vaut que pour la version suivante.

### Notes de version {#notes-de-version}

Chaque release GitHub dit ce qui change et comment mettre à jour : c'est là qu'un administrateur d'instance regarde avant de cliquer, et où il cherche quoi faire si ça se passe mal (l'aide `/aide/` de son instance est servie par l'application, qui peut alors ne plus répondre).

```bash
# Nouveautés (feat), corrections (fix), le reste replié ; depuis la dernière release publiée
scripts/notes-de-version.py vX.Y.Z > release.md
# Avec un texte rédigé à la main en tête : problème connu, comportement qui change…
scripts/notes-de-version.py vX.Y.Z --a-savoir a-savoir.md > release.md

gh release create vX.Y.Z cicada_X.Y.Z_amd64.deb --title vX.Y.Z --notes-file release.md
```

Le [résumé pour les utilisateurs](#resume-utilisateurs) de la version ouvre les notes (« En bref ») ; s'il manque, le script le signale sans bloquer.

Une version de référentiel (Gestref, PressRef, TaxRef, HabRef) livrée depuis la release précédente a sa propre section, « Nouvelle version de référentiel », qui rappelle qu'elle attend la décision du super admin.

Relire avant de publier : un sujet de commit est écrit pour les développeurs. Une version taguée mais jamais publiée (0.1.70, 0.1.71) n'a pas de release : ses changements sont annoncés avec la suivante.

## 6. Variables utiles pour le build du .deb

- **VERSION** : doit être identique au tag des images Docker (ex. `0.1.13` pour le tag `v0.1.13`).
- **TRACKING_API_URL** : URL de l’API de suivi (injectée dans `cicada.conf`). En CI, la valeur par défaut du script ou du workflow peut être adaptée (ex. `https://tracking.cicada.reserves-naturelles.org/api`).

## 7. Déployer sur un serveur (staging ou production)

Le déploiement se fait par **installation directe du `.deb`**. Le `postinst` du paquet est autonome : il lance `cicada-update deploy` — contrôle de l'espace disque, téléchargement des images, arrêt, sauvegarde vérifiée, passage à la nouvelle version, vérification, et **retour automatique** à la version précédente en cas d'échec (#796, détail : [Installation § 6](installation.md#6-mettre-à-jour)). Il n’y a **rien à lancer à la main** ensuite. Après coup, `sudo cicada-update status` dit ce qui s'est passé.

### 7.1 Prérequis

- Accès SSH au serveur (identifiants dans `DEPLOY_SERVERS.md`, non versionné).
- Le paquet a déjà été installé une fois sur la machine (fichiers en place : compose dans `/usr/share/cicada`, environnement dans `/var/lib/cicada/.env`).
- Le staging embarque sa base PostGIS **en conteneur** ; la production utilise une base **externe**. C’est la seule différence de topologie : les fichiers compose combinés diffèrent, le flux de déploiement est identique.

### 7.2 Récupérer le .deb

```bash
# Sur votre machine : trouver le run « Docker Build & Push » du tag (il porte
# aussi le .deb, construit après les tests)
gh run list --workflow=docker-publish.yml --limit=3

# Télécharger l'artefact (son nom porte la version)
gh run download <run_id> -n cicada-deb-X.Y.Z -D ~/cicada-releases
```

### 7.3 Installer sur le serveur

```bash
scp ~/cicada-releases/cicada_X.Y.Z_amd64.deb <user>@<serveur>:~/
ssh <user>@<serveur>
sudo dpkg -i cicada_X.Y.Z_amd64.deb
```

⚠️ **Prévenir les utilisateurs en production** : l'application est coupée de la sauvegarde jusqu'au redémarrage, quelques minutes selon la taille de la base. En cas d'échec, la version précédente est rétablie (procédure : [Installation, « Une mise à jour s'est mal passée »](installation.md#maj-mal-passee)).

### 7.4 Vérifications post-déploiement

Les commandes `docker` passent par `sudo` et par la fonction `cicada_compose`, à définir à chaque session SSH ([Installation § 8](installation.md#8-modifier-la-configuration)).

```bash
sudo cicada-update status          # version en service, issue de la mise à jour, sauvegarde prise avant
cicada_compose ps                  # les images portent le tag :X.Y.Z, services « Up (healthy) »
cicada_compose logs web --tail=40  # attendre « === Initialisation terminée === »
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8080/   # → 200
```

La version en service s'affiche aussi en pied du menu d'administration et sur la page *Administration › Mise à jour*.

**Rien n'est à lancer à la main après une mise à jour.** Migrations, nomenclatures, référentiels et index de recherche sont traités au démarrage du conteneur `web`. Règle pour les développeurs : une release qui modifie des données existantes (libellés de nomenclatures, permissions, groupes, réparation) le fait par une **migration de données**. Modifier seulement les fichiers de `backend/nomenclatures_data/` ne change rien sur une instance déjà peuplée : `import_nomenclatures` ne les relit pas au démarrage si la base est complète. Une release qui demanderait une commande manuelle est à corriger avant le tag.

### 7.5 En cas de problème

Le dépannage d'une instance (clé APT manquante, espace disque, domaine refusé, base injoignable, référentiels vides, règle `/api` d'Apache) est dans [Installation § 9](installation.md#9-dépannage) ; la publication derrière Apache, dans [Installation § 4](installation.md#4-publier-le-site-derrière-apache-ou-nginx).

## 8. En cas de release manuelle (sans tag)

Si vous publiez une version sans tag (ou sans CI) :

1. Construire les images Docker à la main, les tagger et les pousser vers GHCR avec la version choisie.
2. Construire le .deb avec `VERSION=X.Y.Z ./build-deb.sh`.
3. Suivre les étapes §4 pour la publication APT.

## 9. Ce que fait la CI

| Workflow | Déclencheur | Rôle |
|---|---|---|
| `tests.yml` | pull request vers `main` / `develop` (sauf `.md` et `docs/` seuls), à la demande, et appelé par `docker-publish.yml` | backend (pytest), hub (pytest), API de suivi (`manage.py test instances`), frontend (Jest, contrôle de types E2E compris), E2E Playwright, construction stricte du site d'aide ; au tag et à la demande, fumée des images de production (`packaging/fumee-images.sh` : images construites puis démarrées avec le compose du paquet) |
| `documentation.yml` | pull request qui touche `documentation/`, `docs/` ou un `.md`, à la demande | liens et ancres des `.md` du dépôt, site d'aide construit en mode strict |
| `commitlint.yml` | pull request vers `main` / `develop` | messages de commit au format [Conventional Commits](https://github.com/RNF-SI/Cicada/blob/develop/CONTRIBUTING.md#2-commits) |
| `docker-publish.yml` | tag `v*` | rejoue `tests.yml`, puis construit et pousse les images `cicada-backend`, `cicada-frontend` et `cicada-hub` sur GHCR (tag de version et `latest`), et appelle `build-deb.yml` |
| `build-deb.yml` | appelé par `docker-publish.yml` après les tests ; à la demande sur un tag | construit le `.deb` de la même version (artefact `cicada-deb-X.Y.Z`) |
| `sbom.yml` | tag `v*`, à la demande | inventaire des dépendances (§ 10) |
| `audit-dependances.yml` | pull request, chaque lundi, à la demande | failles connues des bibliothèques et, hors pull request, des images publiées (§ 10.1) |

L'image backend de production est construite depuis `backend/Dockerfile.prod` (gunicorn, utilisateur non root, code copié dans l'image) ; le `Dockerfile` de développement monte le code en volume. Le frontend a un seul `Dockerfile` (build multi-étapes, servi par Apache, avec le site d'aide sous `/aide/`).

## 10. Inventaire des dépendances (SBOM) et failles connues

Chaque tag `v*` génère les SBOM CycloneDX du dépôt et les envoie au [Dependency-Track](https://dependencytrack.reserves-naturelles.org) de RNF, qui suit les vulnérabilités connues. Quatre projets : `cicada-backend`, `cicada-frontend` (dépendances de production seules), `cicada-hub`, `cicada-tracking-api`.

```bash
./scripts/generate-sbom.sh            # génère sbom/*.cdx.json
./scripts/generate-sbom.sh --envoi    # génère puis envoie (clé dans ~/.config/dependency-track/api.key)
```

| Variable | Défaut | Rôle |
|---|---|---|
| `DT_VERSION` | `prod` | version des projets Dependency-Track, **fixe** : une version par release créerait un projet neuf à chaque publication. Le numéro de release est porté par le composant racine du SBOM |
| `APP_VERSION` | dernier tag Git | version applicative inscrite dans les SBOM |

En local, `frontend/node_modules` est souvent le point de montage vide du volume Docker : lancer `npm ci` dans `frontend/` (hors conteneur) avant de générer.

Entre deux releases, Dependabot (`.github/dependabot.yml`) propose les nouvelles versions des dépendances.

### 10.1 Audit hebdomadaire {#audit-hebdomadaire}

`audit-dependances.yml` **échoue dès qu'il trouve une faille** : un passage vert veut dire « rien trouvé », un passage rouge se traite.

| Job | Ce qu'il contrôle | Il échoue sur |
|---|---|---|
| `python` | `backend`, `hub`, `tracking-api` et l'outillage du site d'aide (`pip-audit`, dépendances indirectes comprises) | toute faille connue |
| `npm` | le frontend : ce qui est livré aux navigateurs, puis l'outillage de build et de test | une faille haute ou critique ; les modérées sont listées pour information |
| `images` | paquets système et bibliothèques des images publiées `cicada-backend`, `cicada-frontend`, `cicada-hub` (`latest`), par Trivy | une faille haute ou critique **qui a un correctif** |

Quand un job est rouge :

1. **Bibliothèque Python ou npm** : montez la version (Dependabot a souvent déjà ouvert la pull request), rejouez les tests, publiez.
2. **Image** : le correctif existe chez Alpine ou Debian, mais l'image publiée date d'avant. Les `Dockerfile` de production appliquent les correctifs du système à chaque construction (`apk upgrade`, `apt-get upgrade`) : **publier une version suffit**, sans rien changer au code.
3. **Faille sans effet dans CICADA** (fonction jamais appelée, composant absent de l'image) : inscrivez son identifiant dans `.github/audit/pip-audit-ignore.txt` ou `.github/audit/trivyignore`, **précédé de la raison**. Une exception sans raison fait échouer `packaging/tests/test_audit_dependances.py`. « Pas de correctif disponible » n'est pas une raison.

!!! warning "Une faille exploitable ne se décrit pas dans une issue publique"
    Le journal du workflow est public, comme le code. Si une faille relevée est réellement atteignable sur une instance, suivez [SECURITY.md](https://github.com/RNF-SI/Cicada/blob/develop/SECURITY.md) : correctif d'abord, détail ensuite.

Pour refaire le relevé à la main :

```bash
cd frontend && npm audit                      # tout, outillage compris
pip-audit -r backend/requirements.txt         # idem hub/ et tracking-api/
docker run --rm aquasec/trivy image --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed \
  ghcr.io/rnf-si/cicada-frontend:latest       # idem cicada-backend, cicada-hub
```
