# Packaging CICADA

Ce répertoire contient tous les fichiers nécessaires pour créer le package Debian (.deb) de CICADA.

> **Voir aussi** : [Guide d'installation](../documentation/docs/administration/installation.md) (installation et mise à jour en production) | [Guide de test packaging](TESTING.md) (tests détaillés) | [Infrastructure](../documentation/docs/administration/infrastructure.md) (serveurs et liens) | [Banc VM](vm-bench/README.md) (installation rejouée de A à Z)

## Structure

```
packaging/
├── debian/                          # arbre du paquet, copié tel quel par build-deb.sh
│   ├── DEBIAN/                      # control, preinst, postinst (lance cicada-update deploy), prerm, postrm
│   ├── etc/                         # cicada.conf, logrotate, unités systemd (sauvegarde, heartbeat, reprise)
│   └── usr/
│       ├── bin/                     # cicada-update, cicada-backup, cicada-restore, cicada-prepare-db,
│       │                            # cicada-usershub-lecture, cicada-heartbeat, cicada-updater (ancien)
│       └── share/cicada/
│           ├── docker-compose*.yml  # compose livrés (base, frontend-ports, traefik) + compose-files.sh
│           ├── install/             # installateur web (Flask) : la seule copie packagée
│           └── maintenance/         # module de mise à jour sûre (#796)
├── tests/                           # tests du paquet (pytest) : installateur, compose, maintenance
├── apt-repo/                        # dépôt APT : init-repo.sh, publish.sh, install.sh, clé publique
├── vm-bench/                        # banc VM Multipass (installation de A à Z)
├── check-installer.sh               # pyflakes + tests du paquet, lancé par build-deb.sh et la CI
└── build-deb.sh                     # construction du .deb
```

> ⚠️ `packaging/installer/` et `packaging/docker-compose.yml` sont d'anciennes copies, **non packagées** : ne pas les modifier, c'est `debian/usr/share/cicada/` qui part dans le paquet.

## Construction du package

### Prérequis

- `dpkg-deb` installé
- Accès root ou sudo

### Étapes

1. **Définir l'URL de l'API de suivi** (optionnel, valeur par défaut utilisée sinon) :

```bash
export TRACKING_API_URL="https://tracking.cicada.reserves-naturelles.org/api"
```

2. **Construire le package** (la version doit correspondre au tag des images sur ghcr.io) :

```bash
cd packaging
./build-deb.sh
# Ou pour une autre version (ex. release) :
VERSION=0.1.15 ./build-deb.sh
```

Le package sera créé dans `packaging/build/cicada_0.1.15_amd64.deb` (ou la version passée via `VERSION=...`)

### Installation du package

```bash
sudo dpkg -i packaging/build/cicada_*.deb
```

## Comment tester

Voir **[TESTING.md](TESTING.md)** pour le guide complet des tests.

En résumé, il existe 6 scripts de test :

| Script | Durée | Ce qu’il teste |
|--------|-------|----------------|
| `test-install-quick.sh` | ~30s | Fichiers installés (pas de Docker) |
| `test-install.sh` | ~5 min | Fichiers + services systemd + heartbeat |
| `test-install-full.sh` | ~10 min | Installation + systemd + interface web |
| `test-install-web.sh` | ~5 min | Interface web Flask (http://localhost:4567) |
| `test-install-web-full.sh` | ~10 min | Interface web + Docker (pull images GHCR) |
| **`test-upgrade-vm.sh`** | **10-20 min** | **Test d’upgrade v1→v2 en VM Multipass** |

```bash
# Tests rapides (conteneurs Docker)
./build-deb.sh
./test-install-quick.sh

# Test d’upgrade complet (VM Multipass, avant release)
./test-upgrade-vm.sh --from 0.1.13 --to 0.1.15
```

## Fichiers importants

- `debian/DEBIAN/control` : Métadonnées du package
- `debian/DEBIAN/postinst` : Script exécuté après l'installation
- `debian/etc/cicada/cicada.conf` : Configuration système
- `debian/usr/share/cicada/install/` : Interface d'installation web

## Notes

- **Images pré-buildées** : l'installation utilise les images Docker publiées sur GitHub Container Registry (`ghcr.io/rnf-si/cicada-backend`, `ghcr.io/rnf-si/cicada-frontend`). Aucune construction locale ; l'installateur ne fait que télécharger les images et configurer les paramètres (`.env`, ports, base de données, etc.).
- Le package ne contient pas le code backend/frontend, uniquement le `docker-compose.yml` (images uniquement), le dossier `docker/` (scripts d'init PostGIS) et l'interface d'installation.
- L'URL de l'API de suivi est fixée lors de la construction du package.
- Le token d'instance est généré automatiquement lors de l'installation.
- Les services systemd sont activés automatiquement.
