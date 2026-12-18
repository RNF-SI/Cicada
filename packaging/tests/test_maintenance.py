"""Mise à jour, sauvegarde et restauration d'une instance (#796).

Le déroulé de `cicada_maintenance` est joué contre un serveur simulé : Docker
(conteneurs, images, registre), la base (son « schéma » suit la version qui l'a
migrée en dernier) et APT. Un cas par ligne du tableau de l'issue :

| Cas                                            | Attendu                                   |
|------------------------------------------------|-------------------------------------------|
| images introuvables, disque plein              | annulée, rien n'a changé, rien d'arrêté    |
| sauvegarde impossible                          | annulée, application relancée telle quelle |
| migration en échec / service qui ne tient pas  | retour automatique, base d'avant           |
| serveur redémarré pendant la mise à jour       | reprise depuis la sauvegarde d'origine     |
| le retour arrière échoue aussi                 | arrêtée, sauvegarde gardée, commande donnée|

Lancement : packaging/check-installer.sh
"""
import copy
import importlib.util
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

RACINE_PAQUET = pathlib.Path(__file__).resolve().parents[1] / 'debian'
sys.path.insert(0, str(RACINE_PAQUET / 'usr/share/cicada/maintenance'))

import cicada_maintenance as cm  # noqa: E402

# Outil de sauvegarde de l'image (cicada-db) : sa partie fichiers déposés est
# jouée pour de vrai par le serveur simulé (#922), sans base de données.
_spec = importlib.util.spec_from_file_location(
    'cicada_db', pathlib.Path(__file__).resolve().parents[2] / 'backend' / 'docker' / 'cicada_db.py')
cicada_db = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cicada_db)

BACKEND = 'ghcr.io/rnf-si/cicada-backend'
FRONTEND = 'ghcr.io/rnf-si/cicada-frontend'
SERVICES = {
    'web': 'cicada_prod_web', 'frontend': 'cicada_prod_frontend', 'celery-worker': 'cicada_prod_celery_worker',
    'celery-beat': 'cicada_prod_celery_beat', 'db': 'cicada_prod_db', 'redis': 'cicada_prod_redis',
}


def images_de(v):
    return [f'{BACKEND}:{v}', f'{FRONTEND}:{v}', 'redis:7-alpine', 'postgis/postgis:17-3.5-alpine']


class Serveur:
    """Serveur simulé : répond aux commandes que lance cicada_maintenance."""

    def __init__(self, racine, depart='1.0.0'):
        self.racine = racine
        self.temps = 0.0
        self.appels = []
        self.registre = set(images_de('1.0.0') + images_de('1.1.0'))
        self.images = set(images_de(depart)) | {f'{BACKEND}:0.9.0', f'{FRONTEND}:0.9.0'}
        self.conteneurs = {}
        # La base : version qui l'a migrée en dernier, et les données saisies
        self.base = {'schema': depart, 'donnees': ['plan A', 'plan B']}
        self.archives = {}
        self.web_casse = set()          # versions dont les migrations échouent
        self.dependants_casses = set()  # versions dont le frontend s'arrête
        self.toujours_casses = set()    # services qui bouclent dans toutes les versions
        self.demarrages_instables = {}  # service → redémarrages au lancement, puis il tient
        self.outil_en_echec = {}        # action cicada-db → message
        self.archives_illisibles = set()  # sauvegardes dont la restauration échoue
        self.sans_outil = set()         # versions dont l'image n'a pas cicada-db (antérieures à #796)
        self.paquet = depart
        # Fichiers déposés (volume /app/media du conteneur web)
        self.media = racine / 'media'
        (self.media / 'plans' / '42').mkdir(parents=True, exist_ok=True)
        (self.media / 'plans' / '42' / 'plan.pdf').write_bytes(b'%PDF ' + b'p' * 200_000)
        (self.media / 'logo.png').write_bytes(b'\x89PNG')
        self.depot_apt = {'1.0.0', '1.1.0'}
        self.postinst = None            # appelé par « apt-get install » (déroulé du paquet)
        for service in ('db', 'redis', 'web', 'frontend', 'celery-worker', 'celery-beat'):
            self.demarrer(service, depart)
        # À l'installation, les tâches de fond démarrent avant la base et
        # redémarrent quelques fois : constaté sur le banc VM (#796).
        self.conteneurs['cicada_prod_celery_worker']['redemarrages'] = 2
        self.conteneurs['cicada_prod_web']['redemarrages'] = 1

    # -- commandes ---------------------------------------------------------
    def __call__(self, cmd, capture_output=True, text=True, env=None, timeout=None):
        self.appels.append(cmd)
        ok = lambda out='': subprocess.CompletedProcess(cmd, 0, out, '')  # noqa: E731
        ko = lambda err, code=1: subprocess.CompletedProcess(cmd, code, '', err)  # noqa: E731
        if cmd[:2] == ['docker', 'compose']:
            return self.compose(cmd, env or {})
        if cmd[:2] == ['docker', 'inspect']:
            if 'com.docker.compose.project' in cmd[3]:
                return ok('cicada\n')
            c = self.conteneurs.get(cmd[-1])
            if not c:
                return ko('No such object')
            if c['statut'] == 'restarting':
                c['redemarrages'] += 1
                if 'a_tenir' in c:
                    c['a_tenir'] -= 1
                    if c['a_tenir'] <= 0:
                        c['statut'] = 'running'
                        del c['a_tenir']
            return ok(f"{c['statut']}|{c['sante']}|{c['redemarrages']}\n")
        if cmd[:3] == ['docker', 'image', 'inspect']:
            return ok() if cmd[3] in self.images else ko('No such image')
        if cmd[:2] == ['docker', 'pull']:
            if cmd[-1] in self.registre:
                self.images.add(cmd[-1])
                return ok()
            return ko(f'manifest for {cmd[-1]} not found')
        if cmd[:3] == ['docker', 'image', 'ls']:
            return ok('\n'.join(sorted(i for i in self.images if i.startswith(cmd[-1] + ':'))))
        if cmd[:3] == ['docker', 'image', 'rm']:
            self.images.discard(cmd[3])
            return ok()
        if cmd[:2] == ['docker', 'info']:
            return ok('/var/lib/docker\n')
        if cmd[:2] == ['docker', 'logs']:
            return ok('=== Application des migrations ===\n'
                      'django.db.utils.ProgrammingError: relation "t_nouvelle" already exists\n')
        if cmd[:2] in (['docker', 'rm'],) or cmd[:3] == ['docker', 'image', 'prune']:
            return ok()
        if cmd[:2] == ['apt-get', 'update']:
            return ok()
        if cmd[:2] == ['apt-get', 'install']:
            version = cmd[-1].split('=', 1)[1]
            if version not in self.depot_apt:
                return ko(f"E: Version '{version}' for 'cicada' was not found", 100)
            self.paquet = version
            (self.racine / 'usr/share/cicada/VERSION').write_text(version + '\n')
            if self.postinst:
                self.postinst()
            return ok()
        if cmd[0] == 'dpkg-query':
            return ok(self.paquet)
        raise AssertionError(f'commande inattendue : {cmd}')

    def compose(self, cmd, env):
        i = cmd.index('--env-file')
        args = cmd[i + 2:]
        fichiers = [cmd[j + 1] for j, a in enumerate(cmd[:i]) if a == '-f']
        version = env.get('CICADA_VERSION') or self.version_env()
        ok = lambda out='': subprocess.CompletedProcess(cmd, 0, out, '')  # noqa: E731
        if args[:2] == ['config', '--images']:
            return ok('\n'.join(images_de(version)) + '\n')
        if args[0] == 'stop':
            for service in args[1:]:
                if SERVICES[service] in self.conteneurs:
                    self.conteneurs[SERVICES[service]].update(statut='exited', sante='')
            return ok()
        if args[:2] == ['up', '-d']:
            services = [a for a in args[2:] if not a.startswith('-')] or \
                ['db', 'redis', 'web', 'frontend', 'celery-worker', 'celery-beat']
            self.derniers_fichiers = fichiers
            for service in services:
                c = self.conteneurs.get(SERVICES[service])
                if c and c['version'] == version and c['statut'] == 'running':
                    continue
                if not self.demarrer(service, version):
                    return subprocess.CompletedProcess(cmd, 1, '', f'pull access denied for {version}')
            return ok()
        if args[0] == 'run':
            dossier = pathlib.Path(args[args.index('-v') + 1].split(':')[0])
            action = args[args.index('web') + 1]
            if f'{BACKEND}:{version}' not in self.images:
                return subprocess.CompletedProcess(cmd, 1, '', 'image absente')
            if version in self.sans_outil:
                return subprocess.CompletedProcess(cmd, 127, '', 'exec: "cicada-db": executable file not found in $PATH')
            if action in self.outil_en_echec:
                return ok(json.dumps({'ok': False, 'erreur': self.outil_en_echec[action]}))
            if action == 'sauvegarder':
                self.archives[str(dossier)] = copy.deepcopy(self.base)
                (dossier / 'base.json').write_text('{}')
                resultat = {'base': {'taille': 4096, 'lignes': len(self.base['donnees'])}}
                if '--fichiers' in args:
                    resultat['fichiers'] = cicada_db.sauvegarder_fichiers(str(dossier), str(self.media))
                return ok('Sauvegarde…\n' + json.dumps({'ok': True, **resultat}))
            if action == 'restaurer' and str(dossier) in self.archives_illisibles:
                return ok(json.dumps({'ok': False, 'erreur': "Restauration annulée, la base n'a pas été modifiée"}))
            if action == 'restaurer':
                if '--fichiers' in args:
                    try:
                        cicada_db.verifier_fichiers(str(dossier))
                    except cicada_db.Erreur as e:
                        return ok(json.dumps({'ok': False, 'erreur': str(e)}))
                self.base = copy.deepcopy(self.archives[str(dossier)])
                if '--fichiers' in args:
                    cicada_db.restaurer_fichiers(str(dossier), str(self.media))
                return ok(json.dumps({'ok': True, 'base': {}}))
            if action == 'verifier' and (dossier / 'fichiers.json').exists():
                try:
                    cicada_db.verifier_fichiers(str(dossier))
                except cicada_db.Erreur as e:
                    return ok(json.dumps({'ok': False, 'erreur': str(e)}))
            return ok(json.dumps({'ok': True}))
        raise AssertionError(f'compose inattendu : {args}')

    def demarrer(self, service, version):
        nom = SERVICES[service]
        if service in ('web', 'frontend', 'celery-worker', 'celery-beat'):
            image = f'{FRONTEND if service == "frontend" else BACKEND}:{version}'
            if image not in self.images:
                return False
        # Docker garde le compteur de redémarrages d'un conteneur relancé sans
        # être recréé (même version) : il ne dit rien du démarrage en cours.
        ancien = self.conteneurs.get(nom)
        historique = ancien['redemarrages'] if ancien and ancien['version'] == version else 0
        etat = {'statut': 'running', 'sante': '', 'redemarrages': historique, 'version': version}
        if service in ('web', 'db', 'redis'):
            etat['sante'] = 'healthy'
        if service == 'web':
            if version in self.web_casse:
                # Migrations à moitié passées, puis redémarrages en boucle
                self.base['schema'] = f'partielle-{version}'
                if 'écrit par la migration' not in self.base['donnees']:
                    self.base['donnees'].append('écrit par la migration')
                etat.update(statut='restarting', sante='starting', redemarrages=historique + 3)
            elif not self.base['schema'].startswith('partielle'):
                # Une version ne défait jamais les migrations d'une autre : seule
                # la restauration de la sauvegarde rend la base d'avant.
                self.base['schema'] = max(self.base['schema'], version, key=cm.cle_version)
        if service == 'frontend' and version in self.dependants_casses:
            etat.update(statut='restarting', redemarrages=historique + 2)
        if service in self.toujours_casses:
            etat.update(statut='restarting', redemarrages=historique + 2)
        if self.demarrages_instables.get(service):
            etat.update(statut='restarting', a_tenir=self.demarrages_instables[service])
        self.conteneurs[nom] = etat
        return True

    # -- état --------------------------------------------------------------
    def version_env(self):
        for ligne in (self.racine / 'var/lib/cicada/.env').read_text().splitlines():
            if ligne.startswith('CICADA_VERSION='):
                return ligne.split('=', 1)[1]
        return ''

    def dormir(self, secondes):
        self.temps += secondes

    def arrets(self):
        return [c for c in self.appels if 'stop' in c and c[:2] == ['docker', 'compose']]

    def application_en_service(self):
        web = self.conteneurs['cicada_prod_web']
        return web['statut'] == 'running' and web['sante'] == 'healthy', web['version']


@pytest.fixture
def instance(tmp_path):
    (tmp_path / 'var/lib/cicada/updates').mkdir(parents=True)
    (tmp_path / 'usr/share/cicada').mkdir(parents=True)
    for nom in ('docker-compose.yml', 'docker-compose.db.yml', 'docker-compose.frontend-ports.yml'):
        (tmp_path / 'usr/share/cicada' / nom).write_text('# paquet\n')
    (tmp_path / 'usr/share/cicada/VERSION').write_text('1.1.0\n')
    env = tmp_path / 'var/lib/cicada/.env'
    env.write_text('SECRET_KEY=secret\nCICADA_VERSION=1.0.0\nDB_TYPE=docker\n')
    env.chmod(0o600)
    # Copie faite par le preinst des fichiers compose de la version remplacée
    copie = tmp_path / 'var/lib/cicada/maintenance/compose/1.0.0'
    copie.mkdir(parents=True)
    for nom in ('docker-compose.yml', 'docker-compose.db.yml', 'docker-compose.frontend-ports.yml'):
        (copie / nom).write_text('# 1.0.0\n')
    serveur = Serveur(tmp_path)
    serveur.paquet = '1.1.0'
    i = cm.Instance(chemins=cm.Chemins(tmp_path), executer=serveur, dormir=serveur.dormir,
                    horloge=lambda: serveur.temps, espace_libre=lambda chemin: 50 * 1024 ** 3,
                    sortie=io.StringIO())
    i.serveur = serveur
    i.racine = tmp_path
    return i


def resultat(i):
    return json.loads((i.racine / 'var/lib/cicada/updates/update_result.json').read_text())


def version_env(i):
    return i.serveur.version_env()


# ---------------------------------------------------------------------------

def test_mise_a_jour_reussie(instance):
    t = instance.deployer()

    assert t['statut'] == cm.REUSSIE
    assert version_env(instance) == '1.1.0'
    assert instance.serveur.application_en_service() == (True, '1.1.0')
    assert instance.serveur.base['schema'] == '1.1.0'
    assert instance.serveur.base['donnees'] == ['plan A', 'plan B']
    sauvegarde = pathlib.Path(t['sauvegarde'])
    manifeste = json.loads((sauvegarde / 'sauvegarde.json').read_text())
    assert manifeste['ok'] and manifeste['version'] == '1.0.0' and manifeste['fichiers']['nombre'] == 2
    assert (sauvegarde / 'env').read_text().startswith('SECRET_KEY=')
    # Fichiers de déploiement de la version sauvegardée (#800)
    assert (sauvegarde / 'compose/docker-compose.yml').read_text() == '# 1.0.0\n'
    assert manifeste['compose'] is True
    assert oct((sauvegarde / 'env').stat().st_mode)[-3:] == '600'
    assert oct((instance.racine / 'var/lib/cicada/.env').stat().st_mode)[-3:] == '600'
    r = resultat(instance)
    assert r['success'] is True and r['statut'] == 'reussie' and r['version'] == '1.1.0'
    # Images : la version précédente est gardée pour un retour rapide, les plus anciennes partent
    assert f'{BACKEND}:1.0.0' in instance.serveur.images
    assert f'{BACKEND}:0.9.0' not in instance.serveur.images
    publie = json.loads((instance.racine / 'var/lib/cicada/updates/backups.json').read_text())
    assert publie['nombre'] == 1 and publie['derniere']['version'] == '1.0.0'


def test_images_introuvables_rien_ne_change(instance):
    instance.serveur.registre.discard(f'{BACKEND}:1.1.0')

    t = instance.deployer()

    assert t['statut'] == cm.ANNULEE
    assert 'rien n\'a changé' in t['cause'] and 'cicada-backend:1.1.0' in t['cause']
    assert instance.serveur.arrets() == []
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.application_en_service() == (True, '1.0.0')
    r = resultat(instance)
    assert r['success'] is False and r['statut'] == 'annulee'


def test_disque_plein_rien_ne_change(instance):
    instance.espace_libre = lambda chemin: 1 * 1024 ** 3

    t = instance.deployer()

    assert t['statut'] == cm.ANNULEE
    assert 'Espace disque insuffisant' in t['cause']
    assert not [c for c in instance.serveur.appels if c[:2] == ['docker', 'pull']]
    assert instance.serveur.arrets() == []
    assert version_env(instance) == '1.0.0'


def test_sauvegarde_impossible_application_relancee_telle_quelle(instance):
    instance.serveur.outil_en_echec['sauvegarder'] = 'pg_dump a échoué : permission refusée'

    t = instance.deployer()

    assert t['statut'] == cm.ANNULEE
    assert 'Sauvegarde impossible' in t['cause'] and 'permission refusée' in t['cause']
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.application_en_service() == (True, '1.0.0')
    assert instance.serveur.base['schema'] == '1.0.0'
    assert instance.sauvegardes() == []  # pas de sauvegarde incomplète laissée


def test_migration_en_echec_retour_automatique(instance):
    instance.serveur.web_casse.add('1.1.0')

    t = instance.deployer()

    assert t['statut'] == cm.RETOUR_FAIT
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.application_en_service() == (True, '1.0.0')
    # Base d'avant la mise à jour, pas celle à moitié migrée
    assert instance.serveur.base == {'schema': '1.0.0', 'donnees': ['plan A', 'plan B']}
    # Relancée avec SES fichiers compose (copie du preinst)
    assert all('maintenance/compose/1.0.0' in f for f in instance.serveur.derniers_fichiers)
    r = resultat(instance)
    assert r['success'] is False and r['retour_arriere'] is True and r['statut'] == 'echec_retour_fait'
    assert 'ProgrammingError' in r['error'] and 'retour à la version 1.0.0 effectué' in r['error']
    journal = pathlib.Path(r['journal'])
    assert journal.exists() and 'already exists' in journal.read_text()


def test_service_dependant_en_echec_retour_automatique(instance):
    instance.serveur.dependants_casses.add('1.1.0')

    t = instance.deployer()

    assert t['statut'] == cm.RETOUR_FAIT
    assert 'frontend' in t['cause']
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.application_en_service() == (True, '1.0.0')
    assert instance.serveur.conteneurs['cicada_prod_frontend']['version'] == '1.0.0'


def test_service_qui_bouclait_deja_ne_bloque_pas_la_mise_a_jour(instance):
    """Une mise à jour ne doit pas casser ce qui marchait ; un service déjà en
    échec avant (constaté : worker Celery) ne la fait pas défaire, il est signalé."""
    serveur = instance.serveur
    serveur.toujours_casses.add('celery-worker')
    serveur.demarrer('celery-worker', '1.0.0')

    t = instance.deployer()

    assert t['statut'] == cm.REUSSIE
    assert version_env(instance) == '1.1.0'
    assert 'celery-worker' in t['avertissement']
    assert 'celery-worker' in resultat(instance)['avertissement']


def test_service_qui_redemarre_au_lancement_puis_tient_n_est_pas_un_echec(instance):
    """Constaté sur le banc VM : celery-beat redémarre deux fois au retour en
    version de départ, puis tient. Seul compte un service qui ne tient pas."""
    serveur = instance.serveur
    serveur.web_casse.add('1.1.0')
    serveur.demarrages_instables = {'celery-beat': 2}

    t = instance.deployer()

    assert t['statut'] == cm.RETOUR_FAIT
    assert instance.serveur.application_en_service() == (True, '1.0.0')


def test_retour_arriere_impossible_puis_reprise(instance):
    instance.serveur.web_casse.add('1.1.0')
    instance.serveur.outil_en_echec['restaurer'] = 'connexion à la base impossible'

    t = instance.deployer()

    assert t['statut'] == cm.SANS_RETOUR
    assert 'sudo cicada-update rollback' in t['cause']
    sauvegarde = pathlib.Path(t['sauvegarde'])
    assert (sauvegarde / 'sauvegarde.json').exists()  # sauvegarde intacte
    assert instance.serveur.conteneurs['cicada_prod_web']['statut'] == 'exited'  # laissée arrêtée
    r = resultat(instance)
    assert r['statut'] == 'echec_sans_retour' and r['commande'] == 'sudo cicada-update rollback'

    # La cause réglée, la commande donnée termine le retour arrière
    del instance.serveur.outil_en_echec['restaurer']
    t = instance.revenir()

    assert t['statut'] == cm.RETOUR_FAIT
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.application_en_service() == (True, '1.0.0')
    assert instance.serveur.base == {'schema': '1.0.0', 'donnees': ['plan A', 'plan B']}


def tentative_interrompue(instance, etape):
    """État laissé par une mise à jour coupée (serveur redémarré) à cette étape."""
    serveur = instance.serveur
    dossier = instance.sauvegarder('avant-maj-1.0.0-vers-1.1.0', version_outil='1.0.0')
    serveur.images |= set(images_de('1.1.0'))
    t = {'id': 'x', 'origine': 'bouton', 'depart': '1.0.0', 'cible': '1.1.0', 'debut': '2026-11-06T10:00:00+01:00',
         'statut': cm.EN_COURS, 'etape': etape}
    if etape in ('bascule', 'demarrage'):
        t['sauvegarde'] = str(dossier)
        instance.ecrire_version('1.1.0')
        serveur.base['schema'] = 'partielle-1.1.0'
        serveur.base['donnees'].append('écrit par la migration')
    for c in ('cicada_prod_web', 'cicada_prod_frontend', 'cicada_prod_celery_worker', 'cicada_prod_celery_beat'):
        serveur.conteneurs[c].update(statut='exited', sante='')
    instance.noter(t)


def test_interruption_apres_la_bascule_reprise_depuis_la_sauvegarde(instance):
    tentative_interrompue(instance, 'demarrage')

    t = instance.reprendre()

    assert t['statut'] == cm.RETOUR_FAIT
    assert 'interrompue' in t['cause']
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.base == {'schema': '1.0.0', 'donnees': ['plan A', 'plan B']}
    assert instance.serveur.application_en_service() == (True, '1.0.0')


def test_interruption_avant_la_bascule_application_relancee(instance):
    tentative_interrompue(instance, 'sauvegarde')

    t = instance.reprendre()

    assert t['statut'] == cm.ANNULEE
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.application_en_service() == (True, '1.0.0')
    assert not [c for c in instance.serveur.appels if 'restaurer' in c]


def test_sans_tentative_interrompue_la_reprise_ne_fait_rien(instance):
    assert instance.reprendre() is None
    assert instance.serveur.arrets() == []


def test_paquet_reconfigure_apres_un_echec_pas_de_nouvelle_coupure(instance):
    """dpkg --configure -a après un échec : pas de nouvelle tentative sans décision."""
    instance.serveur.web_casse.add('1.1.0')
    instance.deployer()
    arrets = len(instance.serveur.arrets())

    t = instance.deployer(origine='paquet')

    assert t['statut'] == cm.RETOUR_FAIT
    assert len(instance.serveur.arrets()) == arrets

    # Une décision explicite (cicada-update retry, bouton) relance
    instance.serveur.web_casse.clear()
    t = instance.deployer(origine='commande', forcer=True)
    assert t['statut'] == cm.REUSSIE
    assert version_env(instance) == '1.1.0'


def test_deja_a_jour(instance):
    instance.ecrire_version('1.1.0')
    t = instance.deployer()
    assert t['statut'] == cm.A_JOUR
    assert instance.serveur.arrets() == []


def test_retour_manuel_apres_une_mise_a_jour_reussie_demande_confirmation(instance):
    instance.deployer()
    instance.serveur.base['donnees'].append('saisi après la mise à jour')

    with pytest.raises(cm.ErreurMaintenance, match='--oui'):
        instance.revenir()
    assert version_env(instance) == '1.1.0'

    t = instance.revenir(confirme=True)
    assert t['statut'] == cm.RETOUR_FAIT
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.base['donnees'] == ['plan A', 'plan B']
    # Retour voulu, pas un échec : la page de mise à jour n'affiche pas « a échoué »
    r = resultat(instance)
    assert r['statut'] == 'retour_demande' and r['success'] is True and r['retour_arriere'] is True


def test_rollback_demande_rend_0(instance):
    instance.deployer()
    assert cm.main_update(['rollback', '--oui'], instance=instance) == 0
    assert version_env(instance) == '1.0.0'


# --- Bouton « Mettre à jour » : paquet APT, puis déroulé par le postinst ------------

def brancher_postinst(instance):
    instance.serveur.paquet = '1.0.0'
    (instance.racine / 'usr/share/cicada/VERSION').write_text('1.0.0\n')
    instance.serveur.postinst = lambda: instance.deployer(origine='paquet')


def test_bouton_installe_le_paquet_dont_le_postinst_met_a_jour(instance):
    brancher_postinst(instance)

    t = instance.installer('1.1.0')

    assert t['statut'] == cm.REUSSIE
    assert instance.serveur.paquet == '1.1.0'
    assert version_env(instance) == '1.1.0'
    install = [c for c in instance.serveur.appels if c[:2] == ['apt-get', 'install']][0]
    assert 'cicada=1.1.0' in install and 'Dpkg::Options::=--force-confold' in install


def test_bouton_version_absente_du_depot_rien_ne_change(instance):
    brancher_postinst(instance)

    t = instance.installer('1.2.0')

    assert t['statut'] == cm.ANNULEE
    assert "rien n'a changé" in t['cause'] and 'was not found' in t['cause']
    assert instance.serveur.arrets() == []
    assert resultat(instance)['statut'] == 'annulee'


def test_bouton_paquet_deja_installe_apres_un_echec(instance):
    """Paquet 1.1.0 installé, application revenue en 1.0.0 : le bouton relance
    la mise à jour sans réinstaller le paquet (apt ne rejouerait pas le postinst)."""
    instance.serveur.web_casse.add('1.1.0')
    instance.deployer()
    instance.serveur.web_casse.clear()

    t = instance.installer('1.1.0')

    assert t['statut'] == cm.REUSSIE
    assert not [c for c in instance.serveur.appels if c[:2] == ['apt-get', 'install']]
    assert version_env(instance) == '1.1.0'


def test_bouton_redemande_la_version_en_service_garde_le_compte_rendu(instance):
    """Staging 13/11 (0.1.69 → 0.1.72) : une 2e demande du bouton, arrivée pendant
    la mise à jour, a relancé l'updater juste après ; son « déjà à jour » a
    remplacé la réussite et l'avertissement du worker sur la page."""
    brancher_postinst(instance)
    instance.serveur.paquet = '1.0.0'
    assert instance.installer('1.1.0')['statut'] == cm.REUSSIE
    avant = resultat(instance)
    assert avant['statut'] == 'reussie'

    t = instance.installer('1.1.0')

    assert t['statut'] == cm.A_JOUR
    assert resultat(instance) == avant


def test_bouton_version_en_service_sans_compte_rendu_ecrit_a_jour(instance):
    instance.ecrire_version('1.1.0')
    instance.serveur.paquet = '1.1.0'

    assert instance.installer('1.1.0')['statut'] == cm.A_JOUR
    assert resultat(instance)['statut'] == 'a_jour'


# --- Sauvegardes et restauration ---------------------------------------------------

def test_conservation_limitee_sauf_la_sauvegarde_de_la_derniere_mise_a_jour(instance):
    env = instance.racine / 'var/lib/cicada/.env'
    env.write_text(env.read_text() + 'CICADA_SAUVEGARDES_A_GARDER=2\n')
    t = instance.deployer()
    noms = []
    for n in range(3):
        noms.append(instance.sauvegarder(f'quotidienne-{n}').name)

    gardees = [m['nom'] for m in instance.sauvegardes()]
    assert gardees[:2] == [noms[2], noms[1]]
    assert pathlib.Path(t['sauvegarde']).name in gardees
    assert noms[0] not in gardees


def test_restauration_manuelle(instance):
    dossier = instance.sauvegarder('manuelle', version_outil='1.0.0')
    instance.serveur.base['donnees'].append('saisie à perdre')

    with pytest.raises(cm.ErreurMaintenance, match='--oui'):
        instance.restaurer(dossier.name)
    assert 'saisie à perdre' in instance.serveur.base['donnees']

    instance.restaurer(dossier.name, confirme=True)
    assert instance.serveur.base['donnees'] == ['plan A', 'plan B']
    assert instance.serveur.application_en_service() == (True, '1.0.0')


def test_restauration_refusee_d_une_sauvegarde_plus_recente(instance):
    instance.deployer()
    dossier = instance.sauvegarder('apres-maj')
    instance.ecrire_version('1.0.0')

    with pytest.raises(cm.ErreurMaintenance, match='plus récente.*--avec-sa-version'):
        instance.restaurer(dossier.name, confirme=True)


# --- Retour à une version plus ancienne depuis une sauvegarde (#800) ---------------

def monter(instance, version):
    """Nouveau paquet comme apt le pose : le preinst copie les fichiers compose
    de la version remplacée, puis le postinst déroule la mise à jour."""
    serveur, racine = instance.serveur, instance.racine
    copie = racine / 'var/lib/cicada/maintenance/compose' / serveur.paquet
    copie.mkdir(parents=True, exist_ok=True)
    for f in (racine / 'usr/share/cicada').glob('docker-compose*.yml'):
        (copie / f.name).write_text(f.read_text())
    for f in (racine / 'usr/share/cicada').glob('docker-compose*.yml'):
        f.write_text(f'# {version}\n')
    (racine / 'usr/share/cicada/VERSION').write_text(version + '\n')
    serveur.paquet = version
    serveur.registre |= set(images_de(version))
    serveur.depot_apt = {version}
    t = instance.deployer(origine='paquet')
    assert t['statut'] == cm.REUSSIE
    return t


@pytest.fixture
def trois_versions(instance):
    """Sauvegarde quotidienne faite en 1.0.0, puis deux mises à jour (1.1.0,
    1.2.0) et des saisies ; la copie du preinst et les images de 1.0.0 ont
    disparu depuis (le paquet n'en garde que 5, le nettoyage les a retirées)."""
    for nom in ('docker-compose.yml', 'docker-compose.db.yml', 'docker-compose.frontend-ports.yml'):
        (instance.racine / 'usr/share/cicada' / nom).write_text('# 1.1.0\n')
    sauvegarde = instance.sauvegarder('quotidienne', version_outil='1.0.0')
    # Comme 0.1.69 sur le banc VM : la version d'arrivée du retour n'a pas l'outil
    instance.serveur.sans_outil.add('1.0.0')
    instance.deployer()
    monter(instance, '1.2.0')
    instance.serveur.base['donnees'].append('saisi en 1.2.0')
    shutil.rmtree(instance.racine / 'var/lib/cicada/maintenance/compose/1.0.0')
    instance.serveur.images -= set(images_de('1.0.0'))
    env = instance.racine / 'var/lib/cicada/.env'
    env.write_text(env.read_text() + 'CICADA_HUB_URL=https://hub.exemple\n')
    assert version_env(instance) == '1.2.0' and instance.serveur.base['schema'] == '1.2.0'
    instance.serveur.appels.clear()
    return sauvegarde.name


def test_retour_a_une_version_plus_ancienne_avec_sa_base(instance, trois_versions):
    with pytest.raises(cm.ErreurMaintenance, match='1.0.0.*--avec-sa-version --oui'):
        instance.revenir_a(trois_versions)
    assert instance.serveur.arrets() == [] and version_env(instance) == '1.2.0'

    t = instance.revenir_a(trois_versions, confirme=True)

    assert t['statut'] == cm.REUSSIE and t['depart'] == '1.2.0' and t['cible'] == '1.0.0'
    assert version_env(instance) == '1.0.0'
    assert instance.serveur.application_en_service() == (True, '1.0.0')
    # La base de la sauvegarde, pas la base de 1.2.0 sous le code de 1.0.0
    assert instance.serveur.base == {'schema': '1.0.0', 'donnees': ['plan A', 'plan B']}
    # Les fichiers compose de 1.0.0, repris de la sauvegarde
    assert all('maintenance/compose/1.0.0' in f for f in instance.serveur.derniers_fichiers)
    assert (instance.racine / 'var/lib/cicada/maintenance/compose/1.0.0/docker-compose.yml').read_text() == '# 1.0.0\n'
    # Configuration actuelle conservée : seule la version change
    assert 'CICADA_HUB_URL=https://hub.exemple' in (instance.racine / 'var/lib/cicada/.env').read_text()
    # État d'avant sauvegardé, résultat publié pour la page de mise à jour
    assert 'avant-retour-1.2.0-vers-1.0.0' in t['sauvegarde']
    assert resultat(instance)['statut'] == 'reussie' and resultat(instance)['cible'] == '1.0.0'
    # Images de la version de départ gardées : défaire le retour sans téléchargement
    assert f'{BACKEND}:1.2.0' in instance.serveur.images


def test_retour_a_une_version_se_defait_par_rollback(instance, trois_versions):
    instance.revenir_a(trois_versions, confirme=True)

    t = instance.revenir(confirme=True)

    assert t['statut'] == cm.RETOUR_FAIT
    assert version_env(instance) == '1.2.0'
    assert instance.serveur.application_en_service() == (True, '1.2.0')
    assert 'saisi en 1.2.0' in instance.serveur.base['donnees']
    r = resultat(instance)
    assert r['statut'] == 'retour_demande' and r['origine'] == 'retour_version'


def test_retour_depuis_une_version_sans_l_outil(instance, trois_versions):
    """Instance revenue en 1.0.0 (image sans cicada-db) : un nouveau retour,
    vers une sauvegarde de 1.1.0, se fait avec l'outil du paquet installé."""
    instance.serveur.images |= set(images_de('1.1.0'))
    instance.ecrire_version('1.1.0')
    en_1_1 = instance.sauvegarder('quotidienne-1.1.0').name
    instance.ecrire_version('1.2.0')
    instance.revenir_a(trois_versions, confirme=True)
    assert version_env(instance) == '1.0.0'

    t = instance.revenir_a(en_1_1, confirme=True)

    assert t['statut'] == cm.REUSSIE, t.get('cause')
    assert version_env(instance) == '1.1.0'


def test_apres_un_retour_la_mise_a_jour_se_relance(instance, trois_versions):
    instance.revenir_a(trois_versions, confirme=True)
    assert cm.main_update(['deploy'], instance=instance) == 0  # paquet reconfiguré : relance permise

    assert version_env(instance) == '1.2.0'
    assert instance.serveur.base == {'schema': '1.2.0', 'donnees': ['plan A', 'plan B']}


def test_retour_a_une_version_images_introuvables_rien_ne_change(instance, trois_versions):
    instance.serveur.registre.discard(f'{BACKEND}:1.0.0')

    t = instance.revenir_a(trois_versions, confirme=True)

    assert t['statut'] == cm.ANNULEE and "rien n'a changé" in t['cause']
    assert instance.serveur.arrets() == []
    assert version_env(instance) == '1.2.0' and 'saisi en 1.2.0' in instance.serveur.base['donnees']


def test_retour_a_une_version_restauration_en_echec(instance, trois_versions):
    dossier = instance.dossier_sauvegardes() / trois_versions
    instance.serveur.archives_illisibles.add(str(dossier))

    t = instance.revenir_a(trois_versions, confirme=True)

    assert t['statut'] == cm.RETOUR_FAIT
    assert 'Restauration de la sauvegarde' in t['cause'] and 'retour à la version 1.2.0 effectué' in t['cause']
    assert version_env(instance) == '1.2.0'
    assert instance.serveur.application_en_service() == (True, '1.2.0')
    assert instance.serveur.base['schema'] == '1.2.0' and 'saisi en 1.2.0' in instance.serveur.base['donnees']


def test_retour_a_une_version_qui_ne_demarre_pas(instance, trois_versions):
    instance.serveur.web_casse.add('1.0.0')

    t = instance.revenir_a(trois_versions, confirme=True)

    assert t['statut'] == cm.RETOUR_FAIT
    assert version_env(instance) == '1.2.0'
    assert instance.serveur.application_en_service() == (True, '1.2.0')
    assert instance.serveur.base == {'schema': '1.2.0', 'donnees': ['plan A', 'plan B', 'saisi en 1.2.0']}


def test_retour_a_une_version_interrompu_puis_repris(instance, trois_versions):
    """Serveur coupé pendant le démarrage de 1.0.0 : la reprise remet 1.2.0 et sa base."""
    instance.demarrer = lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt)
    with pytest.raises(KeyboardInterrupt):
        instance.revenir_a(trois_versions, confirme=True)
    del instance.demarrer
    instance.serveur.web_casse.clear()
    assert instance.tentative()['etape'] == 'demarrage'

    t = instance.reprendre()

    assert t['statut'] == cm.RETOUR_FAIT
    assert version_env(instance) == '1.2.0'
    assert 'saisi en 1.2.0' in instance.serveur.base['donnees']


def test_retour_a_une_version_sans_fichiers_de_deploiement_refuse(instance, trois_versions):
    shutil.rmtree(instance.dossier_sauvegardes() / trois_versions / 'compose')

    with pytest.raises(cm.ErreurMaintenance, match='fichiers de déploiement'):
        instance.revenir_a(trois_versions, confirme=True)
    assert instance.serveur.arrets() == [] and version_env(instance) == '1.2.0'


def test_retour_a_une_version_avec_les_fichiers_deposes(instance, trois_versions):
    instance.revenir_a(trois_versions, fichiers=True, confirme=True)

    restaurations = [c for c in instance.serveur.appels if 'restaurer' in c]
    assert '--fichiers' in restaurations[-1]
    # Défaire le retour remet aussi les fichiers d'avant
    instance.revenir(confirme=True)
    restaurations = [c for c in instance.serveur.appels if 'restaurer' in c]
    assert '--fichiers' in restaurations[-1]


def test_cicada_restore_avec_sa_version(instance, trois_versions):
    assert cm.main_restore([trois_versions, '--avec-sa-version'], instance=instance) == 1
    assert cm.main_restore([trois_versions, '--avec-sa-version', '--oui'], instance=instance) == 0
    assert version_env(instance) == '1.0.0'


def test_etat_lisible_sans_l_application(instance):
    instance.serveur.web_casse.add('1.1.0')
    instance.deployer()
    sortie = io.StringIO()

    cm.afficher_etat(instance.etat(), sortie)

    texte = sortie.getvalue()
    assert 'Version du paquet installé : 1.1.0' in texte
    assert 'Version en service         : 1.0.0' in texte
    assert 'sudo cicada-update retry' in texte
    assert 'retour à la version précédente effectué' in texte
    assert 'avant-maj-1.0.0-vers-1.1.0' in texte
    assert "Que faire : https://github.com/RNF-SI/Cicada/" in texte
    assert "Une mise à jour s'est mal passée" in texte


def test_etat_sans_souci_ne_renvoie_pas_au_guide(instance):
    instance.deployer()
    sortie = io.StringIO()

    cm.afficher_etat(instance.etat(), sortie)

    assert 'réussie' in sortie.getvalue()
    assert 'Que faire' not in sortie.getvalue()


def test_codes_de_sortie_de_cicada_update(instance):
    instance.serveur.web_casse.add('1.1.0')
    assert cm.main_update(['deploy'], instance=instance) == 11
    assert cm.main_update(['rollback'], instance=instance) == 1  # déjà revenue
    instance.serveur.web_casse.clear()
    assert cm.main_update(['retry'], instance=instance) == 0
    assert cm.main_update(['status'], instance=instance) == 0


# --- Paquet ------------------------------------------------------------------------

def charger_heartbeat(tmp_path):
    source = (RACINE_PAQUET / 'usr/bin/cicada-heartbeat').read_text()
    source = source.replace('/var/log/cicada-maint/heartbeat.log', str(tmp_path / 'heartbeat.log'))
    spec = importlib.util.spec_from_loader('cicada_heartbeat', loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(compile(source, 'cicada-heartbeat', 'exec'), module.__dict__)
    return module


def test_heartbeat_annonce_la_version_en_service(tmp_path):
    hb = charger_heartbeat(tmp_path)
    (tmp_path / 'VERSION').write_text('1.1.0\n')
    (tmp_path / '.env').write_text('DB_TYPE=docker\nCICADA_VERSION=1.0.0\n')
    hb.VERSION_FILE, hb.ENV_FILE = str(tmp_path / 'VERSION'), str(tmp_path / '.env')
    assert hb.get_version() == '1.0.0'
    (tmp_path / '.env').unlink()  # avant la première installation : version du paquet
    assert hb.get_version() == '1.1.0'


def test_heartbeat_transmet_le_resume_de_la_version_disponible(tmp_path):
    """#974 — le résumé reçu de l'API de suivi part dans update_available.json."""
    hb = charger_heartbeat(tmp_path)
    etat = hb.etat_mise_a_jour({'update_available': True, 'latest_version': '1.1.0',
                                'latest_summary': '- Nouveau tableau de bord',
                                'last_heartbeat': '2026-12-18T10:00:00Z'}, '1.0.7')
    assert etat == {'update_available': True, 'current_version': '1.0.7', 'latest_version': '1.1.0',
                    'latest_summary': '- Nouveau tableau de bord', 'last_check': '2026-12-18T10:00:00Z'}
    # API de suivi d'avant #974, ou valeur inattendue : pas de résumé
    assert hb.etat_mise_a_jour({'latest_version': '1.1.0'}, '1.0.7')['latest_summary'] is None
    assert hb.etat_mise_a_jour({'latest_summary': ['x']}, '1.0.7')['latest_summary'] is None


def test_le_paquet_deroule_la_mise_a_jour_et_ses_services():
    postinst = (RACINE_PAQUET / 'DEBIAN/postinst').read_text()
    assert '/usr/bin/cicada-update deploy' in postinst
    assert 'docker compose' not in postinst  # plus de pull + up -d sans contrôle
    assert 'cicada-backup.timer' in postinst and 'cicada-reprise.service' in postinst
    assert (RACINE_PAQUET / 'DEBIAN/preinst').exists()
    unites = RACINE_PAQUET / 'etc/systemd/system'
    assert 'cicada-update resume' in (unites / 'cicada-reprise.service').read_text()
    assert 'cicada-backup' in (unites / 'cicada-backup.service').read_text()


# ---------------------------------------------------------------------------
# #845 — Sauvegarde de nuit : échec visible, espace contrôlé, restes purgés
# ---------------------------------------------------------------------------

def _publie(i):
    return json.loads((i.racine / 'var/lib/cicada/updates/backups.json').read_text())


def test_sauvegarde_de_nuit_en_echec_lisible_par_la_page(instance):
    instance.sauvegarder('quotidienne')  # une réussite la veille
    instance.serveur.outil_en_echec['sauvegarder'] = 'base externe injoignable'

    assert cm.main_backup(['--raison', 'quotidienne'], instance=instance) == 1

    publie = _publie(instance)
    tentative = publie['derniere_tentative']
    assert tentative['ok'] is False and tentative['raison'] == 'quotidienne'
    assert 'base externe injoignable' in tentative['erreur'] and tentative['date']
    # La dernière sauvegarde réussie reste connue (la page compare les deux).
    assert publie['derniere'] is not None and publie['nombre'] == 1

    del instance.serveur.outil_en_echec['sauvegarder']
    assert cm.main_backup(['--raison', 'quotidienne'], instance=instance) == 0
    tentative = _publie(instance)['derniere_tentative']
    assert tentative['ok'] is True and tentative['erreur'] is None


def test_sauvegarde_de_nuit_disque_insuffisant_refus_avant_d_ecrire(instance):
    instance.sauvegarder('quotidienne')
    avant = sorted(p.name for p in instance.dossier_sauvegardes().iterdir())
    instance.espace_libre = lambda chemin: 1024 ** 2  # 1 Mio

    assert cm.main_backup(['--raison', 'quotidienne'], instance=instance) == 1

    assert sorted(p.name for p in instance.dossier_sauvegardes().iterdir()) == avant
    tentative = _publie(instance)['derniere_tentative']
    assert tentative['ok'] is False and 'Espace disque insuffisant' in tentative['erreur']


def test_sauvegarde_interrompue_purgee_apres_24_h(instance):
    import os
    import time
    racine = instance.dossier_sauvegardes()
    racine.mkdir(parents=True, exist_ok=True)
    ancienne = racine / '20260101-020000-quotidienne'   # tuée : pas de manifeste
    ancienne.mkdir()
    (ancienne / 'base.dump').write_text('à moitié')
    deux_jours = time.time() - 2 * 86400
    os.utime(ancienne, (deux_jours, deux_jours))
    en_cours = racine / '20260102-020000-quotidienne'    # récente : peut-être en cours
    en_cours.mkdir()

    instance.sauvegarder('quotidienne')

    assert not ancienne.exists()
    assert en_cours.exists()
    assert len(instance.sauvegardes()) == 1


# ---------------------------------------------------------------------------
# #906 — journaux d'échec gardés : les plus récents seulement
# ---------------------------------------------------------------------------

def test_les_journaux_d_echec_ne_s_accumulent_pas(instance):
    """Un journal `maj-*.log` par conteneur en échec : on garde les plus récents
    (de quoi diagnostiquer), pas toute l'histoire de l'instance."""
    journaux = instance.c.journaux
    journaux.mkdir(parents=True, exist_ok=True)
    anciens = []
    for n in range(cm.JOURNAUX_ECHEC_GARDES + 5):
        f = journaux / f'maj-2025{n:04d}-000000-cicada_prod_web.log'
        f.write_text('ancien')
        os.utime(f, (1_700_000_000 + n, 1_700_000_000 + n))
        anciens.append(f)
    autre = journaux / 'updater.log'
    autre.write_text('à garder')

    chemin = instance.conserver_journal(None, 'cicada_prod_web')

    restants = sorted(journaux.glob('maj-*.log'))
    assert len(restants) == cm.JOURNAUX_ECHEC_GARDES
    assert pathlib.Path(chemin) in restants            # le journal du jour est gardé
    assert not anciens[0].exists()                     # le plus ancien est parti
    assert autre.exists()                              # les autres journaux ne sont pas touchés


# ---------------------------------------------------------------------------
# #922 — fichiers déposés : seuls les nouveaux ou modifiés sont recopiés
# ---------------------------------------------------------------------------

def _inode(chemin):
    return os.stat(chemin).st_ino


def _fichiers(dossier):
    return json.loads((pathlib.Path(dossier) / 'fichiers.json').read_text())


def _contenu(racine):
    racine = pathlib.Path(racine)
    return {str(p.relative_to(racine)): p.read_bytes() for p in sorted(racine.rglob('*')) if p.is_file()}


PLAN = 'fichiers/plans/42/plan.pdf'


def test_fichiers_inchanges_partages_avec_la_precedente(instance):
    s1 = instance.sauvegarder('quotidienne')
    (instance.serveur.media / 'annexe.pdf').write_bytes(b'annexe du jour')
    s2 = instance.sauvegarder('quotidienne')

    assert _inode(s1 / PLAN) == _inode(s2 / PLAN)
    mf = _fichiers(s2)
    assert mf['reference'] == s1.name and mf['nouveaux'] == 1 and mf['partages'] == 2
    assert not (s2 / 'fichiers.precedent.json').exists()
    assert (s2 / 'fichiers' / 'annexe.pdf').read_bytes() == b'annexe du jour'
    assert not (s1 / 'fichiers' / 'annexe.pdf').exists()


def test_sans_precedente_copie_complete(instance):
    s1 = instance.sauvegarder('quotidienne')
    assert _fichiers(s1)['reference'] is None and _fichiers(s1)['nouveaux'] == 2


def test_precedente_a_l_ancien_format_copie_complete(instance):
    """Sauvegarde d'avant #922 (fichiers.tar.gz) : jamais une base de liens."""
    s1 = instance.sauvegarder('quotidienne')
    shutil.rmtree(s1 / 'fichiers')
    (s1 / 'fichiers.json').write_text(json.dumps({'outil': 1, 'fichier': 'fichiers.tar.gz', 'taille': 10,
                                                   'sha256': 'x', 'nombre': 2}))
    m = json.loads((s1 / 'sauvegarde.json').read_text())
    m['fichiers'] = {'taille': 10, 'sha256': 'x', 'nombre': 2}
    (s1 / 'sauvegarde.json').write_text(json.dumps(m))

    s2 = instance.sauvegarder('quotidienne')

    assert _fichiers(s2)['reference'] is None and _fichiers(s2)['nouveaux'] == 2


def test_autre_systeme_de_fichiers_copie_complete_signalee(instance, monkeypatch):
    import errno
    s1 = instance.sauvegarder('quotidienne')

    def refuse(*_a, **_k):
        raise OSError(errno.EXDEV, 'Invalid cross-device link')
    monkeypatch.setattr(cm.os, 'link', refuse)
    s2 = instance.sauvegarder('quotidienne')

    mf = _fichiers(s2)
    assert mf['nouveaux'] == 2 and mf['reference'] is None
    assert 'liens physiques impossibles' in mf['repli']
    assert 'copie complète' in instance.sortie.getvalue()
    assert _inode(s1 / PLAN) != _inode(s2 / PLAN)


def test_sauvegarde_interrompue_jamais_prise_comme_reference(instance):
    s1 = instance.sauvegarder('quotidienne')
    tuee = instance.dossier_sauvegardes() / '29990101-000000-tuee'   # plus récente, sans manifeste
    shutil.copytree(s1 / 'fichiers', tuee / 'fichiers')
    (tuee / 'fichiers.json').write_text((s1 / 'fichiers.json').read_text())

    s2 = instance.sauvegarder('quotidienne')

    assert _fichiers(s2)['reference'] == s1.name
    assert _inode(s2 / PLAN) == _inode(s1 / PLAN) != _inode(tuee / PLAN)


def test_modifie_meme_taille_et_supprime_la_precedente_intacte(instance):
    media = instance.serveur.media
    s1 = instance.sauvegarder('quotidienne')
    avant = _contenu(media)
    logo = media / 'logo.png'
    logo.write_bytes(b'\x89PNH')
    os.utime(logo, ns=(logo.stat().st_atime_ns, logo.stat().st_mtime_ns + 10 ** 9))
    (media / 'plans' / '42' / 'plan.pdf').unlink()
    s2 = instance.sauvegarder('quotidienne')

    assert (s1 / 'fichiers' / 'logo.png').read_bytes() == b'\x89PNG'
    assert (s1 / PLAN).exists() and not (s2 / PLAN).exists()
    instance.restaurer(s1.name, fichiers=True, confirme=True)
    assert _contenu(media) == avant


def test_elagage_de_la_reference_puis_restauration_des_suivantes(instance):
    env = instance.racine / 'var/lib/cicada/.env'
    env.write_text(env.read_text() + 'CICADA_SAUVEGARDES_A_GARDER=2\n')
    media = instance.serveur.media
    s1 = instance.sauvegarder('quotidienne')
    (media / 'annexe.pdf').write_bytes(b'annexe')
    instance.sauvegarder('quotidienne')
    (media / 'autre.pdf').write_bytes(b'autre')
    s3 = instance.sauvegarder('quotidienne')
    attendu = _contenu(media)
    assert not s1.exists()                 # la référence d'origine est élaguée

    for p in list(media.rglob('*')):
        if p.is_file():
            p.unlink()
    assert cm.main_backup(['--verifier', s3.name], instance=instance) == 0
    instance.restaurer(s3.name, fichiers=True, confirme=True)
    assert _contenu(media) == attendu


def test_restauration_refusee_si_un_fichier_est_abime(instance):
    s1 = instance.sauvegarder('quotidienne')
    (s1 / 'fichiers' / 'logo.png').write_bytes(b'abim')
    instance.serveur.base['donnees'].append('saisie à garder')

    with pytest.raises(cm.ErreurMaintenance, match='logo.png'):
        instance.restaurer(s1.name, fichiers=True, confirme=True)
    assert 'saisie à garder' in instance.serveur.base['donnees']


def test_place_reellement_occupee(instance):
    """Trois sauvegardes du même gros fichier : il n'occupe le disque qu'une fois."""
    for _ in range(3):
        instance.sauvegarder('quotidienne')
    pdf = len(b'%PDF ') + 200_000

    publie = _publie(instance)
    assert publie['place_totale'] < 2 * pdf
    assert publie['derniere']['taille'] >= pdf          # contenu de la sauvegarde
    assert publie['derniere']['place'] < pdf             # ce qu'elle ajoute au disque

    sortie = io.StringIO()
    cm.afficher_sauvegardes(instance.sauvegardes(), instance.dossier_sauvegardes(), sortie,
                            places=instance.places_occupees())
    texte = sortie.getvalue()
    assert 'sur le disque' in texte and 'Total' in texte


def test_controle_d_espace_sur_la_place_reellement_consommee(instance):
    s1 = instance.sauvegarder('quotidienne')
    m = json.loads((s1 / 'sauvegarde.json').read_text())
    m['fichiers'].update(taille=40 * 1024 ** 3, octets_nouveaux=1024)   # 40 Gio de contenu, 1 Kio nouveau
    (s1 / 'sauvegarde.json').write_text(json.dumps(m))
    instance.espace_libre = lambda chemin: 3 * 1024 ** 3

    instance.controler_espace_sauvegarde()      # 2 × (base + 1 Kio) : passe

    m['fichiers'].pop('format')                 # ancien format : l'archive entière compte
    (s1 / 'sauvegarde.json').write_text(json.dumps(m))
    with pytest.raises(cm.ErreurMaintenance, match='Espace disque insuffisant'):
        instance.controler_espace_sauvegarde()

