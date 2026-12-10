"""Le compose livré par le paquet : ce que chaque conteneur reçoit.

Ces défauts ne se voient qu'en production (les tests du backend tournent avec
les réglages de développement) : on les vérifie donc sur le fichier livré.
"""
import importlib.util
from pathlib import Path

import pytest
import yaml

RACINE = Path(__file__).resolve().parents[2]
COMPOSE = RACINE / 'packaging/debian/usr/share/cicada/docker-compose.yml'
SERVICES_DJANGO = ('web', 'celery-worker', 'celery-beat')


def _services():
    return yaml.safe_load(COMPOSE.read_text())['services']


def _environnement(service):
    env = service.get('environment') or []
    if isinstance(env, dict):
        return {k: str(v) for k, v in env.items()}
    return dict(ligne.split('=', 1) for ligne in env if '=' in ligne)


def _url_cache():
    spec = importlib.util.spec_from_file_location(
        'redis_urls', RACINE / 'backend/config/redis_urls.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.url_cache


def test_le_cache_de_chaque_conteneur_porte_le_mot_de_passe_de_redis():
    url_cache = _url_cache()
    services = _services()
    assert 'requirepass' in ' '.join(services['redis']['command']
                                     if isinstance(services['redis']['command'], list)
                                     else [services['redis']['command']])
    for nom in SERVICES_DJANGO:
        assert '${REDIS_PASSWORD}' in url_cache(_environnement(services[nom])), nom


def test_le_planificateur_connait_l_identite_de_l_instance():
    """#847 — le créneau de publication de nuit est calculé par beat, au
    chargement des réglages. Sans l'identifiant, beat voit « local » et toutes
    les instances publient à la même heure."""
    services = _services()
    for nom in SERVICES_DJANGO:
        assert 'CICADA_INSTANCE_ID' in _environnement(services[nom]), nom


# --------------------------------------------------------------------------- #
# #846 — journaux, bornes, arrêt
# --------------------------------------------------------------------------- #

COMPOSES_LIVRES = [
    RACINE / 'packaging/debian/usr/share/cicada/docker-compose.yml',
    RACINE / 'packaging/debian/usr/share/cicada/docker-compose.db.yml',
    RACINE / 'packaging/debian/usr/share/cicada/docker-compose.traefik.yml',
    RACINE / 'docker-compose.hub.prod.yml',
]


def _services_definis(fichier):
    """Services qu'un fichier crée (une image), pas ceux qu'il complète."""
    services = yaml.safe_load(fichier.read_text())['services']
    return {nom: s for nom, s in services.items() if 'image' in s or 'build' in s}


def test_chaque_conteneur_livre_a_des_journaux_bornes():
    """Le pilote json-file par défaut n'a pas de taille maximale : un
    conteneur qui boucle remplit le disque, la base s'arrête."""
    for fichier in COMPOSES_LIVRES:
        for nom, service in _services_definis(fichier).items():
            journaux = service.get('logging') or {}
            options = journaux.get('options') or {}
            assert options.get('max-size') and options.get('max-file'), f'{fichier.name} : {nom}'


def test_le_worker_celery_est_borne():
    commande = ' '.join(_services()['celery-worker']['command'])
    assert '--concurrency=' in commande
    assert '--max-tasks-per-child=' in commande
    assert '--max-memory-per-child=' in commande


def _secondes(duree):
    duree = str(duree)
    return int(duree[:-1]) * (60 if duree.endswith('m') else 1)


def test_une_tache_en_cours_a_le_temps_de_finir_a_l_arret():
    """`docker compose stop` envoie SIGKILL après stop_grace_period (10 s par
    défaut) : une tâche acquittée dès son démarrage n'est pas rejouée."""
    services = _services()
    assert _secondes(services['celery-worker'].get('stop_grace_period', '10s')) >= 60
    assert _secondes(services['web'].get('stop_grace_period', '10s')) >= 30
    db = _services_definis(RACINE / 'packaging/debian/usr/share/cicada/docker-compose.db.yml')['db']
    assert _secondes(db.get('stop_grace_period', '10s')) >= 30


def test_gunicorn_recycle_ses_processus():
    dockerfile = (RACINE / 'backend/Dockerfile.prod').read_text()
    assert '--max-requests' in dockerfile and '--max-requests-jitter' in dockerfile


def test_les_fichiers_de_journaux_tournent_sur_l_hote():
    """Plusieurs processus (gunicorn, Celery) écrivent les mêmes fichiers :
    la rotation se fait sur l'hôte (logrotate), pas dans chaque processus."""
    regle = RACINE / 'packaging/debian/etc/logrotate.d/cicada'
    texte = regle.read_text()
    assert '/var/log/cicada/django.log' in texte and '/var/log/cicada/audit.log' in texte
    assert 'copytruncate' in texte
    assert '/etc/logrotate.d/cicada' in (RACINE / 'packaging/debian/DEBIAN/conffiles').read_text()
    assert 'logrotate' in (RACINE / 'packaging/debian/DEBIAN/control').read_text()


COMPOSES_INSTANCE = [
    RACINE / 'packaging/debian/usr/share/cicada/docker-compose.yml',
    RACINE / 'packaging/debian/usr/share/cicada/docker-compose.db.yml',
]


def test_chaque_service_du_paquet_a_un_healthcheck():
    """#844 — un worker ou un beat arrêté (ou qui redémarre en boucle, #827)
    doit se voir dans `docker ps` et `cicada-update status`, pas seulement
    quand un e-mail manque."""
    for fichier in COMPOSES_INSTANCE:
        for nom, service in _services_definis(fichier).items():
            assert (service.get('healthcheck') or {}).get('test'), f'{fichier.name} : {nom}'


def test_les_controles_du_worker_et_de_beat_testent_le_service():
    services = _services()
    worker = ' '.join(services['celery-worker']['healthcheck']['test'])
    assert 'inspect ping' in worker and '$$HOSTNAME' in worker
    beat = ' '.join(services['celery-beat']['healthcheck']['test'])
    assert 'celerybeat-schedule' in beat


# --- HTTPS et adresse du client -------------------------------------------

TRAEFIK = RACINE / 'packaging/debian/usr/share/cicada/docker-compose.traefik.yml'
HTTPD_FRONTEND = RACINE / 'frontend/docker/apache/httpd.conf'


def test_enable_ssl_atteint_l_application():
    """Le réglage HTTPS (cookies sécurisés, HSTS) doit arriver au conteneur web :
    sans `env_file`, seule une variable listée sous `environment` y parvient."""
    assert 'ENABLE_SSL' in _environnement(_services()['web'])


def test_traefik_pose_hsts_sur_ses_routeurs_https():
    """Traefik termine le TLS : c'est à lui de dire au navigateur de ne jamais
    revenir en clair (rien d'autre ne pose HSTS dans cette topologie)."""
    services = yaml.safe_load(TRAEFIK.read_text())['services']
    labels = [lab for s in services.values() for lab in (s.get('labels') or [])]
    assert any('.headers.stsseconds=' in lab.lower() for lab in labels)
    for routeur in ('cicada-frontend', 'cicada-api'):
        lignes = [lab for lab in labels if lab.startswith(f'traefik.http.routers.{routeur}.middlewares=')]
        assert lignes and 'hsts' in lignes[0], routeur


def test_l_apache_du_frontend_ne_croit_x_forwarded_for_que_du_proxy_d_entree():
    """Un client qui joint le port du frontend directement ne choisit pas
    l'adresse que lit l'application (limite des essais de connexion) :
    l'en-tête n'est gardé que s'il vient du pont Docker (proxy de l'hôte)."""
    conf = HTTPD_FRONTEND.read_text()
    assert 'RequestHeader unset X-Forwarded-For' in conf
    # Règle écrite au démarrage d'après le sous-réseau que Docker a attribué
    assert 'IncludeOptional conf/reseau-docker.conf' in conf
    dockerfile = (RACINE / 'frontend/Dockerfile').read_text()
    assert 'ENTRYPOINT ["/usr/local/bin/reseau-docker.sh"]' in dockerfile


def test_les_proxys_de_confiance_du_frontend_se_reglent():
    """Un reverse proxy d'une autre machine qui joint le port du frontend doit
    pouvoir être déclaré, sinon tous les utilisateurs partagent son adresse."""
    assert 'FRONTEND_PROXYS_CONFIANCE' in _environnement(_services()['frontend'])


# ---------------------------------------------------------------------------
# #906 — supervision : journaux de maintenance, message de l'écran, Traefik
# ---------------------------------------------------------------------------

def test_les_journaux_de_maintenance_tournent_aussi():
    """updater.log et heartbeat.log (root, hors des conteneurs) s'ajoutent à
    chaque mise à jour et à chaque battement : sans règle, ils grossissent sans fin."""
    texte = (RACINE / 'packaging/debian/etc/logrotate.d/cicada').read_text()
    assert '/var/log/cicada-maint/updater.log' in texte
    assert '/var/log/cicada-maint/heartbeat.log' in texte


def test_l_ecran_donne_le_vrai_chemin_du_journal_du_heartbeat():
    import json
    import re
    script = (RACINE / 'packaging/debian/usr/bin/cicada-heartbeat').read_text()
    chemin = re.search(r'^LOG_FILE = "([^"]+)"', script, re.M).group(1)
    fr = json.loads((RACINE / 'frontend/src/assets/i18n/fr.json').read_text())
    messages = [v for v in _chaines(fr) if 'heartbeat.log' in v]
    assert messages, "aucun message de l'écran ne cite le journal du heartbeat"
    assert all(chemin in m for m in messages), (chemin, messages)


def _chaines(noeud):
    if isinstance(noeud, dict):
        for v in noeud.values():
            yield from _chaines(v)
    elif isinstance(noeud, str):
        yield noeud


def test_traefik_a_un_controle_de_sante():
    traefik = _services_definis(RACINE / 'packaging/debian/usr/share/cicada/docker-compose.traefik.yml')['traefik']
    assert '--ping=true' in traefik['command']
    assert 'healthcheck' in ' '.join(traefik['healthcheck']['test'])


# ---------------------------------------------------------------------------
# #903 — réglages du .env qui atteignent vraiment les conteneurs
# ---------------------------------------------------------------------------

COMPOSE_PAQUET = RACINE / 'packaging/debian/usr/share/cicada/docker-compose.yml'

# Réglage → (services qui le lisent, valeur par défaut = celle de base.py).
# Une valeur par défaut est obligatoire : une variable transmise vide ferait
# échouer `int('')` au démarrage de Django.
REGLABLES = {
    'JWT_SESSION_DUREE_MAX_JOURS': (('web',), '7'),
    'LOG_LEVEL': (('web', 'celery-worker', 'celery-beat'), 'INFO'),
    'TAXREF_IMPORT_OPTS': (('web',), ''),
    'EMAIL_TIMEOUT': (('web', 'celery-worker'), '15'),
    'CICADA_DB_STATEMENT_TIMEOUT_MS': (('web',), '90000'),
    'GEONATURE_AUTH_TIMEOUT': (('web',), '10'),
    'USERSHUB_DB_SCHEMA': (('web',), 'utilisateurs'),
    'EXPORT_MAP_TILE_URL': (('web', 'celery-worker'), 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'),
    'EXPORT_MAP_ATTRIBUTION': (('web', 'celery-worker'), '© OpenStreetMap'),
}


# Réglages dont la valeur vide a un sens (#850 : fond de carte coupé) : ils
# prennent leur défaut seulement s'ils sont absents du .env.
VIDE_ADMIS = {'EXPORT_MAP_TILE_URL'}


def _env_du_paquet(service):
    services = yaml.safe_load(COMPOSE_PAQUET.read_text())['services']
    return {ligne.split('=', 1)[0]: ligne.split('=', 1)[1] for ligne in services[service]['environment']}


@pytest.mark.parametrize('variable', sorted(REGLABLES))
def test_un_reglage_du_env_atteint_les_conteneurs_qui_le_lisent(variable):
    services, defaut = REGLABLES[variable]
    for service in services:
        env = _env_du_paquet(service)
        assert variable in env, f"{variable} n'est pas transmis à {service}"
        # #850 — vide = fond de carte coupé : seule l'absence prend le défaut.
        forme = '-' if variable in VIDE_ADMIS else ':-'
        assert env[variable] == f'${{{variable}{forme}{defaut}}}', (service, env[variable])


def test_l_installateur_n_ecrit_plus_de_lignes_mortes():
    """REDIS_HOST, REDIS_PORT et DJANGO_PORT ne sont lus par personne."""
    source = (RACINE / 'packaging/debian/usr/share/cicada/install/install_service.py').read_text()
    for morte in ('REDIS_HOST=', 'REDIS_PORT=', 'DJANGO_PORT='):
        assert morte not in source, morte


def test_le_worker_lit_l_annonce_de_mise_a_jour_sans_pouvoir_l_ecrire():
    """#957 — la tâche qui annonce une nouvelle version aux super admins tourne
    dans le worker : il lit update_available.json (écrit par cicada-heartbeat),
    en lecture seule — seul `web` dépose les déclencheurs."""
    services = _services()
    assert '/var/lib/cicada/updates:/var/lib/cicada:ro' in services['celery-worker']['volumes']
    assert '/var/lib/cicada/updates:/var/lib/cicada' in services['web']['volumes']
