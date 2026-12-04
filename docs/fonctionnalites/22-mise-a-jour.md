# 22. Mise à jour sûre d'une instance

## En bref

- Une instance se met à jour **uniquement par le bouton « Mettre à jour »** (ou `apt install`). Aucune commande manuelle ni SQL après le déploiement : toute reprise de données passe par une migration ou par un rechargement au démarrage.
- Le bouton, `apt install` et `dpkg -i` suivent **un seul déroulé** (#796) : contrôle de l'espace, images, arrêt, sauvegarde vérifiée, démarrage vérifié.
- Un service qui ne tient pas fait **revenir automatiquement** à la version et à la base de départ.
- Une mise à jour interrompue reprend au démarrage du serveur.
- Retour à une version plus ancienne : avec la base de sa sauvegarde (#800).

> Exploitation : [administration › Installation, §§ 6 et 7](../../documentation/docs/administration/installation.md) (déroulé vu de l'exploitant, commandes, que faire après un échec, sauvegardes), [releases](../../documentation/docs/administration/releases.md), [infrastructure](../../documentation/docs/administration/infrastructure.md).

## Règles

### Le déroulé (#796)

```mermaid
flowchart TD
    A[Espace disque suffisant ?] -->|non| X[Annulée — rien n'a changé]
    A --> B[Télécharger les images]
    B -->|échec| X
    B --> C[Arrêt]
    C --> D[Sauvegarde vérifiée de la base]
    D -->|échec| Y[Annulée — application relancée telle quelle]
    D --> E[Nouvelle version]
    E --> F[Démarrage de web puis des services]
    F -->|un service ne tient pas| R[Retour automatique : base restaurée, version précédente]
    F --> OK[Réussie]
```

`cicada-update deploy`, lancé par le `postinst`, déroule ces étapes (`packaging/debian/usr/share/cicada/maintenance/cicada_maintenance.py`, `Instance.deployer()`).

### Démarrage vérifié

- On ne vérifie que les services **qui tournaient avant** (`services_stables()`). Un service déjà en échec (cas constaté : worker Celery en boucle) est signalé en `avertissement` et ne fait pas défaire la mise à jour.
- `web` : un seul redémarrage = échec. Le compteur se lit depuis le lancement, car Docker garde celui d'un conteneur relancé.
- Les autres services doivent tenir un moment sans redémarrer, dans un délai borné : celery-beat redémarre parfois au lancement.
- Sinon, **retour automatique** : base restaurée, version et fichiers compose de départ. Le `preinst` copie ces derniers dans `/var/lib/cicada/maintenance/compose/<version>/`.

### Reprise et résultat

- L'étape en cours est notée dans `maintenance/tentative.json` : une mise à jour interrompue (serveur redémarré) est reprise au démarrage (`cicada-reprise.service`).
- Le résultat est écrit pour la page *Administration › Mise à jour* : `update_result.json` (`statut` `reussie`, `annulee`, `echec_retour_fait`, `echec_sans_retour`, `retour_demande` ; `cause` ; `commande`).
- Un `rollback` demandé s'écrit `retour_demande` : un succès, pas un échec pour la page, et la commande sort en 0.
- Le heartbeat annonce la version **en service** (`CICADA_VERSION` du `.env`), pas celle du paquet : après un échec, le paquet est plus récent que la version en service, et c'est voulu.
- **Transition** : la première mise à jour vers une version qui apporte ce déroulé est pilotée par l'ancien `cicada-updater`, qui relancerait `up -d` après apt. Dans ce seul cas (`CICADA_UPDATER_V2` absent), le `postinst` sort en erreur après un échec.

### Sauvegarde et restauration

- La base est sauvegardée et restaurée par **`cicada-db`** (`backend/docker/cicada_db.py`, `/usr/local/bin/cicada-db` de l'image, **sans Django**), dans un conteneur ponctuel de `web` : c'est la base que l'application utilise vraiment, Docker ou PostgreSQL existant.
- Restauration **tout ou rien** : une transaction, compte de l'application sans super-utilisateur, nombre de lignes de chaque table contrôlé avant le COMMIT.
- Chaque sauvegarde garde les fichiers compose de sa version (`compose/`, `source_compose()`). Le `.env` actuel est conservé.
- **Fichiers déposés incrémentaux (#922)** : dossier `fichiers/` en clair et manifeste `fichiers.json` (format `dossier`, taille + `mtime_ns` + empreinte de chaque fichier, `outil_minimum` 2). L'**hôte** pré-lie l'arborescence de la dernière sauvegarde complète au même format (`reference_fichiers()`, `preparer_reference_fichiers()`, `lier_arborescence()`) et dépose son manifeste (`fichiers.precedent.json`) ; le conteneur ne voit toujours que le nouveau dossier — un lien physique ne se crée pas d'un point de montage à l'autre. `cicada-db` recopie ce dont la taille ou la date a changé, **toujours dans un fichier neuf renommé** (jamais d'écriture dans un fichier partagé), retire ce qui a disparu, et restaure par **copie**. Liens impossibles → copie complète, notée `repli`. Ancien format (`fichiers.tar.gz`) lu par `verifier_fichiers()` / `restaurer_fichiers()`, jamais pris comme référence ; une sauvegarde interrompue non plus.
- Place affichée (`--liste`, `backups.json` : `place_totale`, `derniere.place`) : `places_occupees()`, chaque inode compté une fois, dans la plus ancienne sauvegarde qui le contient. Contrôle d'espace sur base + `octets_nouveaux` de la précédente.
- **Surveillance (#845)** : chaque tentative, réussie ou non, est notée dans `backups.json` (`derniere_tentative`). `alerte_sauvegarde()` (`apps/system/api_views.py`) en tire `backup_alert` — `echec`, ou `ancienne` au-delà de `SAUVEGARDE_ALERTE_HEURES` — exposé par `GET /api/system/version/` (avec `last_backup`) et affiché par la page. L'espace est contrôlé avant d'écrire (`controler_espace_sauvegarde()`) ; un dossier sans manifeste laissé par une sauvegarde interrompue est purgé (`purger_sauvegardes_interrompues()`).

### Revenir à une version plus ancienne (#800)

`cicada-restore NOM --avec-sa-version` (`Instance.revenir_a()`) reprend la version d'une sauvegarde **avec sa base** : une ancienne version ne lit pas une base migrée depuis, et défaire les migrations perdrait des données. Même filet que la mise à jour (images avant l'arrêt, sauvegarde de l'état actuel, retour automatique) ; défaisable par `rollback`.

### Annoncer la mise à jour aux utilisateurs (#938)

- **Annonce** : réglage d'instance (`SiteConfiguration.maintenance_*` : début, durée de 1 à 240 min, message, version en service à l'annonce, notifiée). Règles dans `apps/system/annonce.py` (`publier()`, `retirer()`, `lancer()`, `annonce()`), journalisées (`entity_type='instance'`, visibilité `system`).
- **Notification** : facultative, à chaque compte actif non anonymisé (`system_alert`, `reference='annonce_mise_a_jour'`), e-mail en option. Retirer une annonce notifiée et pas commencée prévient de l'annulation, sans e-mail.
- **Lecture** : `GET /api/system/annonce/` — public, **sans authentification ni limite de débit** (chaque onglet l'interroge ; un jeton périmé ou la limite anonyme partagée par adresse ne doivent pas le faire échouer). Gestion : `GET/PUT/DELETE /api/system/annonce/gestion/` (super admin), qui donne aussi `utilisateurs_actifs` (`derniere_activite` du dernier quart d'heure, hors soi).
- **Fin d'une annonce**, sans geste : durée écoulée, autre version que celle en service à l'annonce, ou résultat de mise à jour écrit par l'hôte après le début (`update_result.json`, mise à jour défaite comprise).
- **Lancer la mise à jour** (`trigger-update/`) appelle `lancer()` : sans annonce, une annonce commencée est posée (15 min, sans notification) ; annoncée pour plus tard, elle est avancée à maintenant.
- **Écran** : `AnnonceMiseAJourService` interroge l'annonce (2 min au repos, 30 s à moins d'un quart d'heure, 15 s pendant), garde l'annonce quand le serveur ne répond plus, et compare la version à celle vue au chargement de l'onglet (`faite`). Le bandeau `app-annonce-mise-a-jour` est monté dans `app.component.html` (toutes les pages, connexion comprise), sans dépendance Material (bundle initial). Pendant la mise à jour, `erreurReseauInterceptor` remplace « connexion perdue » par `errors.reseau.miseAJour`. Jamais de rechargement d'office.

### Supervision des tâches de fond (#844)

- `system.battement`, planifié par beat toutes les 5 minutes, est exécuté par le worker, qui note son passage dans `LOG_DIR/battement-taches`. La page interroge aussi le worker (`ping`).
- `taches_alerte` (`apps/system/supervision.py`, exposé par `GET /api/system/version/`) : `worker` s'il ne répond pas, `beat` si le dernier battement est trop vieux. Tant que Redis répond, `.delay()` réussit : sans ce contrôle, un worker arrêté ne se voyait pas.
- Chaque service du compose du paquet a un `healthcheck` (vérifié par `packaging/tests/test_compose_paquet.py`).

### Sans l'application

| Commande | Rôle |
|----------|------|
| `cicada-update status / install / retry / rollback / resume` | État, installation, nouvel essai, retour arrière, reprise |
| `cicada-backup` (`--liste`, `--verifier`) | Sauvegarde (quotidienne par `cicada-backup.timer`), liste, vérification |
| `cicada-restore NOM [--avec-sa-version]` | Restauration ; avec `--avec-sa-version`, retour à une version plus ancienne avec sa base (#800) |

Mode d'emploi détaillé : [Installation, §§ 6 et 7](../../documentation/docs/administration/installation.md).

### Côté développeur

- Une donnée à réparer **une fois** → **migration de données** (`RunPython`, réversible ou `noop` au retour).
- Un contenu **livré avec le code** (référentiel, fiche) → rechargement **idempotent au démarrage** (`docker/entrypoint.sh`).
- Une commande `manage.py` peut exister pour **simuler**, jamais comme seul moyen d'appliquer.
- Toute modification d'un lien entre instance, serveur de bases, serveur de suivi, hub ou GHCR se rejoue d'abord sur le banc `packaging/vm-bench/` ([infrastructure](../../documentation/docs/administration/infrastructure.md)).

## Où dans le code

| Fichier | Rôle |
|---|---|
| `packaging/debian/usr/share/cicada/maintenance/cicada_maintenance.py` | Déroulé (`Instance.deployer()`), démarrage vérifié, retour, reprise, sauvegardes, `revenir_a()` |
| `packaging/debian/usr/bin/cicada-update`, `cicada-backup`, `cicada-restore` | Commandes serveur |
| `packaging/debian/DEBIAN/preinst`, `postinst` | Copie des fichiers compose de départ ; lancement de `cicada-update deploy` |
| `packaging/debian/etc/systemd/system/cicada-reprise.service`, `cicada-backup.timer` | Reprise au démarrage, sauvegarde quotidienne |
| `backend/docker/cicada_db.py` | Sauvegarde et restauration de la base, sans Django |
| `backend/apps/system/api_views.py` | `GET /api/system/version/`, `alerte_sauvegarde()` |
| `backend/apps/system/supervision.py` | Battement et `taches_alerte` |
| `frontend/src/app/features/admin/admin-update/` | Page *Administration › Mise à jour* |
| `backend/apps/system/annonce.py` | Annonce de la mise à jour (#938) |
| `frontend/src/app/core/services/annonce-mise-a-jour.service.ts`, `shared/components/annonce-mise-a-jour/` | Suivi de l'annonce et bandeau (#938) |

## Tests

- `packaging/tests/test_maintenance.py` (serveur simulé, un test par cas d'échec), `packaging/tests/test_compose_paquet.py`
- `backend/tests/apps/system/test_annonce_938.py` (annonce, droits, notification, fin d'une annonce, lancement)
- `backend/tests/apps/system/test_cicada_db.py` (vrai PostgreSQL, client 17 requis), `test_supervision_taches.py`, `test_api.py`
- Bancs `upgrade-rollback` et `upgrade-rollback-external` (`packaging/vm-bench/`), hors CI

## Page d'aide liée

- Notice administrateur d'une instance, [Mettre à jour l'application et suivre les sauvegardes](../../documentation/docs/admin-instance/mise-a-jour.md)
- Administration technique, [Installation, §§ 6 et 7](../../documentation/docs/administration/installation.md)

---

← [Exploration fédérée](21-federation.md) | [Index](../FONCTIONNALITES.md) | [Rôles et droits](23-droits.md) →
