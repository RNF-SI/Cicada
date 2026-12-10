"""
Client Docker pour les modules externes CICADA.

Deux modes de pilotage :
1. **Mode Agent cloisonné (recommandé en production, Option B)** : dès que
   `CICADA_MODULE_AGENT_URL` est renseigné (ex. `http://module-agent:9090`),
   `cicada_web` n'a plus besoin de `/var/run/docker.sock` et parle uniquement
   à `cicada-module-agent` avec le jeton `CICADA_MODULE_AGENT_TOKEN`.
2. **Mode socket Unix directe (repli local de développement)** : si
   `CICADA_MODULE_AGENT_URL` est vide, parle à `/var/run/docker.sock`.

Contrat d'une image de module CICADA (labels OCI) :
- `org.cicada.module.code`            (obligatoire pour la détection auto)
- `org.cicada.module.name`            (libellé affiché sur la tuile)
- `org.cicada.module.description`     (description courte)
- `org.cicada.module.version`         (ex: 0.2.0)
- `org.cicada.module.icon`            (classe Uicons 2.6.0, ex: fi-rr-layers)
- `org.cicada.module.color`           (primary, salmon, terra-cotta, yellow)
- `org.cicada.module.port`            (port HTTP interne, défaut 8080)
- `org.cicada.module.requires_access` (true/false, défaut false)
- `org.cicada.module.database`        (`postgres` pour provisionner `mod_<code>`)
- `org.cicada.module.memory`          (ex: `512M`, `1G`, défaut `512M`, bornée)
- `org.cicada.module.cpus`            (ex: `1.0`, défaut `1.0`, bornés)
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import socket
import struct
import threading
import time
from urllib.parse import quote, urlparse

from django.conf import settings
from django.db import connection
from django.utils.translation import gettext as _

logger = logging.getLogger('apps')

LABEL_PREFIX = 'org.cicada.module.'
CONTAINER_PREFIX = 'cicada_mod_'
VOLUME_PREFIX = 'cicada_mod_data_'
MODULE_DATA_TARGET = '/module/data'
DEFAULT_SOCKET_PATH = '/var/run/docker.sock'
DEFAULT_TIMEOUT = 10
ADDRESS_CACHE_TTL_S = 30.0
DEFAULT_MEMORY_MB = 512
MIN_MEMORY_MB = 128
DEFAULT_MAX_MEMORY_MB = 2048
DEFAULT_CPUS = 1.0
MIN_CPUS = 0.25
DEFAULT_MAX_CPUS = 2.0
DEFAULT_ALLOWED_REGISTRIES = ('ghcr.io/rnf-si/',)
LOG_CONFIG_CONTENEUR = {
    'Type': 'json-file',
    'Config': {
        'max-size': '10m',
        'max-file': '5',
    },
}

# Cache en mémoire (par processus) de résolution IP/URL des conteneurs de modules
# pour éviter un appel agent/Docker à chaque asset statique ou requête proxy.
_ADDRESS_CACHE: dict[tuple[str, int], tuple[str, float]] = {}
_ADDRESS_CACHE_LOCK = threading.Lock()


def invalider_cache_conteneur(container_name: str | None = None) -> None:
    """Invalide le cache d'adresse interne d'un conteneur (ou de tous si None)."""
    with _ADDRESS_CACHE_LOCK:
        if container_name is None:
            _ADDRESS_CACHE.clear()
            return
        cles = [k for k in _ADDRESS_CACHE if k[0] == container_name]
        for k in cles:
            _ADDRESS_CACHE.pop(k, None)
COULEURS_TUILES_VALIDES = {'primary', 'salmon', 'terra-cotta', 'yellow'}
RE_CODE_MODULE = re.compile(r'^[a-z][a-z0-9_-]{1,49}$')
RE_IMAGE_REF = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9._/:@-]{0,250}$')
RE_ICONE = re.compile(r'^fi-rr-[a-z0-9-]+$')
RE_PG_IDENT = re.compile(r'^[a-z][a-z0-9_]{1,45}$')
RE_MEMORY_LABEL = re.compile(r'^(\d+(?:\.\d+)?)\s*([mMgG])?[bBoO]?$')

# Schémas CICADA consultables en LECTURE SEULE (SELECT uniquement) par les modules.
# Jamais `utilisateurs` complet (t_roles, jetons, secrets), ni `ccd_notifications`, ni écriture.
SCHEMAS_LECTURE_SEULE_MODULES = (
    'referentiels',
    'ref_nomenclatures',
    'ref_geo',
    'general',
    'taxonomie',
    'ref_habitats',
    'ref_inpg',
    'ref_campanule',
)


class DockerModuleError(Exception):
    """Erreur métier ou technique lors du pilotage d'un module Docker."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class _UnixHTTPConnection(http.client.HTTPConnection):
    """Connexion HTTP/1.1 sur une socket Unix (Docker Engine API)."""

    def __init__(self, socket_path: str, timeout: int = DEFAULT_TIMEOUT):
        super().__init__('localhost', timeout=timeout)
        self._socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


def _agent_url() -> str:
    return os.environ.get('CICADA_MODULE_AGENT_URL', '').strip().rstrip('/')


def _agent_token() -> str:
    return os.environ.get('CICADA_MODULE_AGENT_TOKEN', '').strip()


def _utilise_agent() -> bool:
    return bool(_agent_url())


def _agent_request(
    method: str,
    path: str,
    body: dict | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[int, object]:
    """Appelle l'agent Docker cloisonné (`cicada-module-agent`) sur le réseau interne."""
    base = _agent_url()
    parsed = urlparse(base)
    host = parsed.hostname or 'module-agent'
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    conn_cls = http.client.HTTPSConnection if parsed.scheme == 'https' else http.client.HTTPConnection
    conn = conn_cls(host, port, timeout=timeout)
    try:
        headers = {
            'Accept': 'application/json',
            'X-Cicada-Agent-Token': _agent_token(),
        }
        payload = None
        if body is not None:
            payload = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        full_path = (parsed.path.rstrip('/') + '/' + path.lstrip('/'))
        conn.request(method, full_path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        if not raw:
            return resp.status, {}
        try:
            return resp.status, json.loads(raw.decode('utf-8', errors='replace'))
        except json.JSONDecodeError:
            return resp.status, {'raw': raw.decode('utf-8', errors='replace')}
    except (OSError, http.client.HTTPException) as exc:
        logger.warning("Agent module Docker injoignable (%s %s) : %s", method, path, exc)
        raise DockerModuleError(
            _("Impossible de communiquer avec l'agent Docker des modules."),
            status_code=503,
        ) from exc
    finally:
        conn.close()


def _socket_path() -> str:
    return os.environ.get('CICADA_DOCKER_SOCKET', DEFAULT_SOCKET_PATH)


def _docker_request(
    method: str,
    path: str,
    body: dict | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[int, bytes]:
    """Exécute un appel HTTP vers le démon Docker via la socket Unix (repli dev)."""
    sock_path = _socket_path()
    if not os.path.exists(sock_path):
        raise DockerModuleError(
            _("Le démon Docker n'est pas accessible depuis l'application (socket absent)."),
            status_code=503,
        )
    conn = _UnixHTTPConnection(sock_path, timeout=timeout)
    try:
        headers = {'Host': 'docker'}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, data
    except PermissionError as exc:
        logger.warning("Accès refusé à la socket Docker %s : %s", sock_path, exc)
        raise DockerModuleError(
            _("Accès refusé au démon Docker (permissions insuffisantes sur la socket)."),
            status_code=503,
        ) from exc
    except (OSError, http.client.HTTPException) as exc:
        logger.warning("Erreur de communication avec Docker (%s %s) : %s", method, path, exc)
        raise DockerModuleError(
            _("Impossible de communiquer avec le démon Docker."),
            status_code=503,
        ) from exc
    finally:
        conn.close()


def _docker_json(
    method: str,
    path: str,
    body: dict | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[int, object]:
    status_code, raw = _docker_request(method, path, body=body, timeout=timeout)
    if not raw:
        return status_code, {}
    try:
        return status_code, json.loads(raw.decode('utf-8', errors='replace'))
    except json.JSONDecodeError:
        return status_code, {'raw': raw.decode('utf-8', errors='replace')}


def _extraire_message_erreur(payload: object, defaut: str) -> str:
    if isinstance(payload, dict):
        if payload.get('detail'):
            return str(payload['detail'])
        if payload.get('message'):
            return str(payload['message'])
    return defaut


def registres_autorises() -> tuple[str, ...]:
    """Liste blanche de préfixes de registres Docker autorisés (ex. `ghcr.io/rnf-si/`)."""
    brut = os.environ.get('CICADA_ALLOWED_MODULE_REGISTRIES', '').strip()
    if brut:
        return tuple(p.strip().rstrip('/') + '/' for p in brut.split(',') if p.strip())
    return DEFAULT_ALLOWED_REGISTRIES


def verifier_registre_autorise(image_ref: str, *, require_allowlist: bool = False) -> str:
    """
    Valide la syntaxe d'une référence d'image Docker et vérifie la liste blanche :
    - pour tout téléchargement (`require_allowlist=True`), la liste blanche est obligatoire ;
    - en production (`not settings.DEBUG`), seules les images de la liste blanche sont admises.
    """
    ref = (image_ref or '').strip()
    if not ref or not RE_IMAGE_REF.match(ref) or '..' in ref:
        raise DockerModuleError(
            _("Référence d'image Docker invalide (ex. ghcr.io/rnf-si/cicada-module-zonages:0.2.0)."),
            status_code=400,
        )
    allow_local = getattr(settings, 'DEBUG', False) and not require_allowlist
    prefixes = registres_autorises()
    if not allow_local:
        if not prefixes or not any(ref.startswith(p) for p in prefixes):
            raise DockerModuleError(
                _("Image « %(ref)s » refusée : seuls les registres autorisés (%(regs)s) sont acceptés.")
                % {'ref': ref, 'regs': ', '.join(prefixes)},
                status_code=403,
            )
    return ref


def docker_disponible() -> dict:
    """Vérifie si le pilotage Docker (agent cloisonné ou socket) est opérationnel."""
    if _utilise_agent():
        try:
            st, data = _agent_request('GET', '/v1/status', timeout=3)
            if st == 200 and isinstance(data, dict):
                return {
                    'available': bool(data.get('available')),
                    'docker_version': str(data.get('docker_version', '')),
                    'api_version': str(data.get('api_version', '')),
                    'mode': 'agent',
                    'message': str(data.get('message') or _("Agent Docker cloisonné opérationnel.")),
                }
            return {
                'available': False,
                'docker_version': '',
                'api_version': '',
                'mode': 'agent',
                'message': _extraire_message_erreur(data, _("L'agent Docker n'a pas répondu correctement.")),
            }
        except DockerModuleError as exc:
            return {
                'available': False,
                'docker_version': '',
                'api_version': '',
                'mode': 'agent',
                'message': exc.message,
            }

    try:
        status_code, raw = _docker_request('GET', '/_ping', timeout=2)
        if status_code == 200 and raw.strip() == b'OK':
            _ver_status, version_info = _docker_json('GET', '/version', timeout=2)
            return {
                'available': True,
                'docker_version': version_info.get('Version', '') if isinstance(version_info, dict) else '',
                'api_version': version_info.get('ApiVersion', '') if isinstance(version_info, dict) else '',
                'mode': 'socket',
                'message': _("Démon Docker opérationnel (mode socket locale dev)."),
            }
        return {
            'available': False,
            'docker_version': '',
            'api_version': '',
            'mode': 'socket',
            'message': _("Le démon Docker n'a pas répondu correctement."),
        }
    except DockerModuleError as exc:
        return {
            'available': False,
            'docker_version': '',
            'api_version': '',
            'mode': 'socket',
            'message': exc.message,
        }


def _normaliser_code(valeur: str) -> str:
    code = re.sub(r'[^a-z0-9_-]+', '_', valeur.lower().strip()).strip('_-')
    return code[:50]


def _plafond_memoire_mb() -> int:
    brut = os.environ.get('CICADA_MODULE_MAX_MEMORY_MB', '').strip()
    if brut.isdigit() and int(brut) >= MIN_MEMORY_MB:
        return int(brut)
    return DEFAULT_MAX_MEMORY_MB


def _plafond_cpus() -> float:
    brut = os.environ.get('CICADA_MODULE_MAX_CPUS', '').strip()
    try:
        val = float(brut)
        if val >= MIN_CPUS:
            return val
    except ValueError:
        pass
    return DEFAULT_MAX_CPUS


def _parser_memoire_mb(valeur: str) -> int:
    """Parse `512M`, `1G`, `1024` en Mo, borné entre MIN_MEMORY_MB et le plafond serveur."""
    plafond = _plafond_memoire_mb()
    raw = (valeur or '').strip()
    if not raw:
        return min(DEFAULT_MEMORY_MB, plafond)
    match = RE_MEMORY_LABEL.match(raw)
    if not match:
        return min(DEFAULT_MEMORY_MB, plafond)
    nombre = float(match.group(1))
    unite = (match.group(2) or 'm').lower()
    mb = int(round(nombre * 1024)) if unite == 'g' else int(round(nombre))
    return max(MIN_MEMORY_MB, min(mb, plafond))


def _parser_cpus(valeur: str) -> float:
    """Parse un nombre de vCPU (ex. `1.0`, `0.5`), borné entre MIN_CPUS et le plafond serveur."""
    plafond = _plafond_cpus()
    raw = (valeur or '').strip()
    if not raw:
        return min(DEFAULT_CPUS, plafond)
    try:
        val = float(raw)
    except ValueError:
        return min(DEFAULT_CPUS, plafond)
    return round(max(MIN_CPUS, min(val, plafond)), 2)


def _extraire_metadonnees_labels(image_ref: str, labels: dict | None, exposed_ports: dict | None = None) -> dict:
    """Déduit les métadonnées d'un module depuis les labels OCI d'une image."""
    labels = labels or {}

    def _lbl(cle: str, defaut: str = '') -> str:
        val = labels.get(f'{LABEL_PREFIX}{cle}')
        return str(val).strip() if val is not None else defaut

    code_brut = _lbl('code')
    if not code_brut:
        base_nom = image_ref.split('/')[-1].split(':')[0]
        code_brut = _normaliser_code(base_nom)
    else:
        code_brut = _normaliser_code(code_brut)

    nom = _lbl('name') or code_brut.replace('_', ' ').replace('-', ' ').title()
    description = _lbl('description')
    version = _lbl('version') or '0.1.0'

    icone = _lbl('icon', 'fi-rr-box')
    if not RE_ICONE.match(icone):
        icone = 'fi-rr-box'

    couleur = _lbl('color', 'primary')
    if couleur not in COULEURS_TUILES_VALIDES:
        couleur = 'primary'

    port = 8080
    port_lbl = _lbl('port')
    if port_lbl.isdigit() and 1 <= int(port_lbl) <= 65535:
        port = int(port_lbl)
    elif exposed_ports:
        for cle_port in exposed_ports:
            num = str(cle_port).split('/')[0]
            if num.isdigit() and 1 <= int(num) <= 65535:
                port = int(num)
                break

    requires_access = _lbl('requires_access', 'false').lower() in ('1', 'true', 'yes', 'oui')
    database = _lbl('database', '').lower()
    if database not in ('', 'postgres'):
        database = ''
    storage = _lbl('storage', '').lower()
    if storage not in ('', 'volume'):
        storage = ''
    memory_mb = _parser_memoire_mb(_lbl('memory'))
    cpus = _parser_cpus(_lbl('cpus'))

    return {
        'image_ref': image_ref,
        'has_cicada_labels': bool(labels.get(f'{LABEL_PREFIX}code')),
        'code': code_brut,
        'name': nom[:100],
        'description': description,
        'version': version[:50],
        'icon': icone,
        'color': couleur,
        'port': port,
        'requires_access': requires_access,
        'database': database,
        'storage': storage,
        'memory_mb': memory_mb,
        'cpus': cpus,
    }


def lister_images_locales() -> list[dict]:
    """Liste les images Docker déclarées comme modules CICADA (label OCI)."""
    if _utilise_agent():
        st, data = _agent_request('GET', '/v1/images', timeout=5)
        if st != 200 or not isinstance(data, dict):
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Impossible de lister les images Docker.")),
                status_code=502,
            )
        resultats = []
        for item in data.get('items') or []:
            meta = _extraire_metadonnees_labels(item['image_ref'], item.get('labels'))
            meta['size_mb'] = item.get('size_mb', 0)
            resultats.append(meta)
        resultats.sort(key=lambda item: item['name'].lower())
        return resultats

    status_code, data = _docker_json('GET', '/images/json', timeout=5)
    if status_code != 200 or not isinstance(data, list):
        raise DockerModuleError(
            _extraire_message_erreur(data, _("Impossible de lister les images locales Docker.")),
            status_code=502,
        )

    resultats = []
    for image in data:
        labels = image.get('Labels') or {}
        if not labels.get(f'{LABEL_PREFIX}code'):
            continue
        tags = [t for t in (image.get('RepoTags') or []) if t and t != '<none>:<none>']
        if not tags:
            continue
        ref = tags[0]
        meta = _extraire_metadonnees_labels(ref, labels)
        meta['size_mb'] = round((image.get('Size') or 0) / (1024 * 1024), 1)
        resultats.append(meta)

    resultats.sort(key=lambda item: item['name'].lower())
    return resultats


def inspecter_image_locale(image_ref: str) -> dict:
    """Inspecte une image Docker présente localement (soumise à liste blanche en prod)."""
    ref = verifier_registre_autorise(image_ref, require_allowlist=False)

    if _utilise_agent():
        st, data = _agent_request('POST', '/v1/images/inspect', body={'image_ref': ref}, timeout=5)
        if st != 200 or not isinstance(data, dict):
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Impossible d'inspecter l'image Docker.")),
                status_code=st if st in (400, 403, 404) else 502,
            )
        meta = _extraire_metadonnees_labels(ref, data.get('labels'), data.get('exposed_ports'))
        meta['image_id'] = data.get('image_id', '')
        meta['size_mb'] = data.get('size_mb', 0)
        return meta

    encoded = quote(ref, safe='')
    status_code, data = _docker_json('GET', f'/images/{encoded}/json', timeout=5)
    if status_code == 404:
        raise DockerModuleError(
            _("Image Docker « %(ref)s » introuvable localement. Construisez-la ou téléchargez-la d'abord.")
            % {'ref': ref},
            status_code=404,
        )
    if status_code != 200 or not isinstance(data, dict):
        raise DockerModuleError(
            _extraire_message_erreur(data, _("Impossible d'inspecter l'image Docker.")),
            status_code=502,
        )

    config = data.get('Config') or {}
    meta = _extraire_metadonnees_labels(ref, config.get('Labels'), config.get('ExposedPorts'))
    meta['image_id'] = (data.get('Id') or '')[:19]
    meta['size_mb'] = round((data.get('Size') or 0) / (1024 * 1024), 1)
    return meta


def _separer_repo_tag(ref: str) -> tuple[str, str]:
    if '@' in ref:
        return ref, ''
    last_slash = ref.rfind('/')
    last_colon = ref.rfind(':')
    if last_colon > last_slash:
        return ref[:last_colon], ref[last_colon + 1:]
    return ref, 'latest'


def telecharger_image(image_ref: str) -> dict:
    """
    Télécharge une image depuis un registre autorisé (liste blanche obligatoire, ex. GHCR)
    puis renvoie ses métadonnées OCI.
    """
    ref = verifier_registre_autorise(image_ref, require_allowlist=True)

    if _utilise_agent():
        st, data = _agent_request('POST', '/v1/images/pull', body={'image_ref': ref}, timeout=180)
        if st != 200 or not isinstance(data, dict):
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Impossible de télécharger l'image Docker.")),
                status_code=st if st in (400, 403, 404) else 502,
            )
        meta = _extraire_metadonnees_labels(ref, data.get('labels'), data.get('exposed_ports'))
        meta['image_id'] = data.get('image_id', '')
        meta['size_mb'] = data.get('size_mb', 0)
        return meta

    repo, tag = _separer_repo_tag(ref)
    query = f'fromImage={quote(repo, safe="")}'
    if tag:
        query += f'&tag={quote(tag, safe="")}'
    st, raw = _docker_request('POST', f'/images/create?{query}', timeout=180)
    if st != 200:
        raise DockerModuleError(
            _("Échec du téléchargement de l'image « %(ref)s ».") % {'ref': ref},
            status_code=502,
        )
    return inspecter_image_locale(ref)


def _detecter_reseau_docker() -> str | None:
    """Détecte le réseau Docker du conteneur courant (`cicada_web`) pour y joindre les modules."""
    explicite = os.environ.get('CICADA_DOCKER_NETWORK', '').strip()
    if explicite:
        return explicite

    hostname = socket.gethostname()
    status_code, data = _docker_json('GET', f'/containers/{quote(hostname, safe="")}/json', timeout=3)
    if status_code == 200 and isinstance(data, dict):
        networks = (data.get('NetworkSettings') or {}).get('Networks') or {}
        for nom in networks:
            if 'agent' not in nom:
                return nom
        if networks:
            return next(iter(networks.keys()))

    status_code, nets = _docker_json('GET', '/networks', timeout=3)
    if status_code == 200 and isinstance(nets, list):
        for net in nets:
            nom = net.get('Name', '')
            if 'cicada' in nom and 'agent' not in nom:
                return nom
    return None


def nom_conteneur_pour(code: str) -> str:
    return f'{CONTAINER_PREFIX}{_normaliser_code(code)}'


def statuts_conteneurs(container_names: list[str]) -> dict[str, str]:
    """
    Lit en un seul appel Docker (agent ou socket) l'état live d'un lot de
    conteneurs `cicada_mod_*`. Un conteneur absent de la liste retournée par
    Docker est marqué `installed`.
    """
    noms = [n for n in container_names if n]
    if not noms:
        return {}

    if _utilise_agent():
        st, data = _agent_request('GET', '/v1/containers/statuses', timeout=3)
        if st == 200 and isinstance(data, dict) and isinstance(data.get('statuses'), dict):
            par_nom = data['statuses']
            return {n: str(par_nom.get(n, 'installed')) for n in noms}
        raise DockerModuleError(
            _extraire_message_erreur(data, _("Impossible de lire les statuts des conteneurs.")),
            status_code=502,
        )

    filtres = quote(json.dumps({'name': [CONTAINER_PREFIX]}), safe='')
    status_code, data = _docker_json('GET', f'/containers/json?all=1&filters={filtres}', timeout=3)
    if status_code != 200 or not isinstance(data, list):
        raise DockerModuleError(
            _extraire_message_erreur(data, _("Impossible de lire les statuts des conteneurs.")),
            status_code=502,
        )
    par_nom: dict[str, str] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        state = str(item.get('State', '')).lower()
        if state == 'running':
            statut = 'running'
        elif state in ('exited', 'created', 'paused'):
            statut = 'stopped'
        else:
            statut = 'error'
        for raw_name in item.get('Names') or []:
            par_nom[str(raw_name).lstrip('/')] = statut
    return {n: par_nom.get(n, 'installed') for n in noms}


def statut_conteneur(container_name: str) -> str:
    """Retourne l'état live d'un conteneur Docker : running, stopped, installed ou error."""
    if not container_name:
        return 'installed'
    if _utilise_agent():
        st, data = _agent_request('GET', f'/v1/containers/{quote(container_name, safe="")}/status', timeout=3)
        if st == 200 and isinstance(data, dict):
            return str(data.get('status', 'error'))
        return 'error'

    encoded = quote(container_name, safe='')
    status_code, data = _docker_json('GET', f'/containers/{encoded}/json', timeout=3)
    if status_code == 404:
        return 'installed'
    if status_code != 200 or not isinstance(data, dict):
        return 'error'
    state = data.get('State') or {}
    if state.get('Running'):
        return 'running'
    if state.get('Status') in ('exited', 'created', 'paused'):
        return 'stopped'
    return 'error'


def _resoudre_adresse_conteneur_live(container_name: str, port: int) -> str:
    """Interroge l'agent ou Docker pour résoudre l'adresse interne d'un conteneur."""
    if _utilise_agent():
        st, data = _agent_request(
            'GET',
            f'/v1/containers/{quote(container_name, safe="")}/address?port={int(port)}',
            timeout=3,
        )
        if st != 200 or not isinstance(data, dict) or not data.get('url'):
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Le conteneur du module est introuvable ou arrêté.")),
                status_code=st if st in (400, 403, 503) else 503,
            )
        return str(data['url'])

    encoded = quote(container_name, safe='')
    status_code, data = _docker_json('GET', f'/containers/{encoded}/json', timeout=3)
    if status_code != 200 or not isinstance(data, dict):
        raise DockerModuleError(
            _("Le conteneur du module est introuvable ou arrêté."),
            status_code=503,
        )
    state = data.get('State') or {}
    if not state.get('Running'):
        raise DockerModuleError(
            _("Le conteneur du module est actuellement arrêté."),
            status_code=503,
        )

    networks = (data.get('NetworkSettings') or {}).get('Networks') or {}
    reseau_cible = _detecter_reseau_docker()
    if reseau_cible and reseau_cible in networks:
        ip = networks[reseau_cible].get('IPAddress')
        if ip:
            return f'http://{ip}:{port}'

    for net_info in networks.values():
        ip = net_info.get('IPAddress')
        if ip:
            return f'http://{ip}:{port}'

    return f'http://{container_name}:{port}'


def adresse_conteneur(container_name: str, port: int, *, bypass_cache: bool = False) -> str:
    """
    Résout l'adresse interne joignable par `cicada_web` pour le proxy inverse,
    avec cache TTL en mémoire (30 s) invalidé au stop/start/update ou sur erreur réseau.
    """
    cle = (container_name, int(port))
    maintenant = time.monotonic()
    if not bypass_cache:
        with _ADDRESS_CACHE_LOCK:
            entree = _ADDRESS_CACHE.get(cle)
            if entree and entree[1] > maintenant:
                return entree[0]

    url = _resoudre_adresse_conteneur_live(container_name, int(port))
    with _ADDRESS_CACHE_LOCK:
        _ADDRESS_CACHE[cle] = (url, time.monotonic() + ADDRESS_CACHE_TTL_S)
    return url


def _identifiant_pg_module(code: str) -> str:
    safe = re.sub(r'[^a-z0-9_]+', '_', _normaliser_code(code)).strip('_')[:38]
    if not safe or not safe[0].isalpha():
        safe = f'm_{safe}'
    if not RE_PG_IDENT.match(safe):
        raise DockerModuleError(_("Code de module incompatible avec un schéma PostgreSQL."), status_code=400)
    return safe


def _mot_de_passe_pg_module(safe_code: str) -> str:
    """Dérive un mot de passe hexadécimal stable (160 bits) propre à l'instance et au module."""
    secret = str(getattr(settings, 'SECRET_KEY', 'cicada')).encode('utf-8')
    return hmac.new(secret, f'cicada-module-pg-role-v1:{safe_code}'.encode('utf-8'), hashlib.sha256).hexdigest()[:40]


def provisionner_schema_module_pg(code: str) -> dict[str, str]:
    """
    Provisionne dans la base PostgreSQL/PostGIS de CICADA :
    - un rôle dédié `cicada_mod_<code>` (sans privilège superuser/createdb/createrole) ;
    - un schéma propre `mod_<code>` détenu par ce rôle (lecture + écriture complètes) ;
    - un accès strictement LECTURE SEULE (`SELECT`) sur les schémas de référence du noyau
      CICADA et `utilisateurs.bib_organismes` — sans aucun accès à `utilisateurs.t_roles`.
    """
    safe = _identifiant_pg_module(code)
    role_name = f'cicada_mod_{safe}'
    schema_name = f'mod_{safe}'
    password = _mot_de_passe_pg_module(safe)

    db_cfg = settings.DATABASES.get('default') or {}
    db_name = str(db_cfg.get('NAME') or os.environ.get('POSTGRES_DB', 'cicada'))
    db_host = str(os.environ.get('CICADA_MODULE_DB_HOST') or db_cfg.get('HOST') or 'db')
    db_port = str(db_cfg.get('PORT') or '5432')

    q_role = connection.ops.quote_name(role_name)
    q_schema = connection.ops.quote_name(schema_name)
    q_db = connection.ops.quote_name(db_name)

    try:
        with connection.cursor() as cur:
            cur.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', [role_name])
            if cur.fetchone():
                cur.execute(
                    f"ALTER ROLE {q_role} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    f"NOINHERIT NOREPLICATION PASSWORD '{password}'"
                )
            else:
                cur.execute(
                    f"CREATE ROLE {q_role} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    f"NOINHERIT NOREPLICATION PASSWORD '{password}'"
                )

            cur.execute(f'CREATE SCHEMA IF NOT EXISTS {q_schema} AUTHORIZATION {q_role}')
            cur.execute(f'ALTER SCHEMA {q_schema} OWNER TO {q_role}')
            cur.execute(f'GRANT ALL PRIVILEGES ON SCHEMA {q_schema} TO {q_role}')
            cur.execute(f'GRANT CONNECT ON DATABASE {q_db} TO {q_role}')

            cur.execute(f'REVOKE CREATE ON SCHEMA public FROM {q_role}')
            cur.execute(f'GRANT USAGE ON SCHEMA public TO {q_role}')
            cur.execute(f'GRANT SELECT ON TABLE public.spatial_ref_sys TO {q_role}')

            cur.execute(
                'SELECT schema_name FROM information_schema.schemata WHERE schema_name = ANY(%s)',
                [list(SCHEMAS_LECTURE_SEULE_MODULES)],
            )
            existing_schemas = [row[0] for row in cur.fetchall()]
            for sch in existing_schemas:
                q_sch = connection.ops.quote_name(sch)
                cur.execute(f'REVOKE CREATE ON SCHEMA {q_sch} FROM {q_role}')
                cur.execute(
                    f'REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER '
                    f'ON ALL TABLES IN SCHEMA {q_sch} FROM {q_role}'
                )
                cur.execute(f'GRANT USAGE ON SCHEMA {q_sch} TO {q_role}')
                cur.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA {q_sch} TO {q_role}')
                cur.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA {q_sch} GRANT SELECT ON TABLES TO {q_role}')

            cur.execute(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = 'utilisateurs' AND table_name = 'bib_organismes'"
            )
            if cur.fetchone():
                cur.execute(f'REVOKE ALL ON SCHEMA utilisateurs FROM {q_role}')
                cur.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA utilisateurs FROM {q_role}')
                cur.execute(f'GRANT USAGE ON SCHEMA utilisateurs TO {q_role}')
                cur.execute(f'GRANT SELECT ON TABLE utilisateurs.bib_organismes TO {q_role}')

            cur.execute(f'ALTER ROLE {q_role} SET search_path TO {q_schema}, public')
    except Exception as exc:
        logger.warning("Provisionnement PostgreSQL impossible pour le module %s : %s", code, exc)
        raise DockerModuleError(
            _("Impossible de provisionner le schéma PostgreSQL dédié du module (%(err)s).") % {'err': exc},
            status_code=500,
        ) from exc

    return {
        'MODULE_DB_HOST': db_host,
        'MODULE_DB_PORT': db_port,
        'MODULE_DB_NAME': db_name,
        'MODULE_DB_USER': role_name,
        'MODULE_DB_PASSWORD': password,
        'MODULE_DB_SCHEMA': schema_name,
        'DATABASE_URL': f'postgresql://{role_name}:{password}@{db_host}:{db_port}/{db_name}',
    }


def demarrer_conteneur(
    code: str,
    image_ref: str,
    port: int = 8080,
) -> tuple[str, str]:
    """Crée (si besoin) et démarre le conteneur du module sur le réseau interne CICADA."""
    container_name = nom_conteneur_pour(code)
    meta = inspecter_image_locale(image_ref)

    db_env: dict[str, str] = {}
    if meta.get('database') == 'postgres':
        db_env = provisionner_schema_module_pg(code)

    core_api_url = os.environ.get('CICADA_INTERNAL_API_URL', 'http://web:8000/api/modules/bridge/').rstrip('/') + '/'
    env_list = [
        f'CICADA_MODULE_CODE={code}',
        f'CICADA_BASE_PATH=/api/modules/proxy/{code}/',
        f'CICADA_CORE_API_URL={core_api_url}',
        f'PORT={port}',
    ]
    for cle, val in db_env.items():
        env_list.append(f'{cle}={val}')

    if _utilise_agent():
        st, data = _agent_request(
            'POST',
            '/v1/containers/start',
            body={
                'code': code,
                'image_ref': image_ref,
                'env': env_list,
                'memory_mb': meta.get('memory_mb', DEFAULT_MEMORY_MB),
                'cpus': meta.get('cpus', DEFAULT_CPUS),
            },
            timeout=25,
        )
        if st != 200 or not isinstance(data, dict):
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Impossible de démarrer le conteneur du module.")),
                status_code=st if st in (400, 403, 404) else 502,
            )
        invalider_cache_conteneur(container_name)
        return str(data.get('container_name', container_name)), str(data.get('status', 'running'))

    encoded = quote(container_name, safe='')
    status_code, existing = _docker_json('GET', f'/containers/{encoded}/json', timeout=5)
    if status_code == 200 and isinstance(existing, dict):
        if (existing.get('State') or {}).get('Running'):
            return container_name, 'running'
        start_status, start_data = _docker_json('POST', f'/containers/{encoded}/start', timeout=10)
        if start_status not in (204, 304):
            raise DockerModuleError(
                _extraire_message_erreur(start_data, _("Impossible de démarrer le conteneur du module.")),
                status_code=502,
            )
        invalider_cache_conteneur(container_name)
        return container_name, 'running'

    reseau = _detecter_reseau_docker()
    memory_bytes = int(meta.get('memory_mb', DEFAULT_MEMORY_MB)) * 1024 * 1024
    nano_cpus = int(round(float(meta.get('cpus', DEFAULT_CPUS)) * 1_000_000_000))

    payload: dict = {
        'Image': image_ref,
        'Env': env_list,
        'Labels': {
            'org.cicada.managed': 'true',
            'org.cicada.module.code': code,
        },
        'HostConfig': {
            'Memory': memory_bytes,
            'NanoCpus': nano_cpus,
            'PidsLimit': 256,
            'Privileged': False,
            'CapDrop': ['ALL'],
            'SecurityOpt': ['no-new-privileges:true'],
            'RestartPolicy': {'Name': 'unless-stopped'},
            'LogConfig': LOG_CONFIG_CONTENEUR,
        },
    }
    if meta.get('storage') == 'volume':
        payload['HostConfig']['Mounts'] = [{
            'Type': 'volume',
            'Source': f'{VOLUME_PREFIX}{code}',
            'Target': MODULE_DATA_TARGET,
            'ReadOnly': False,
        }]
    if reseau:
        payload['HostConfig']['NetworkMode'] = reseau

    create_status, create_data = _docker_json(
        'POST',
        f'/containers/create?name={encoded}',
        body=payload,
        timeout=15,
    )
    if create_status != 201:
        raise DockerModuleError(
            _extraire_message_erreur(create_data, _("Impossible de créer le conteneur du module.")),
            status_code=502,
        )

    start_status, start_data = _docker_json('POST', f'/containers/{encoded}/start', timeout=10)
    if start_status not in (204, 304):
        raise DockerModuleError(
            _extraire_message_erreur(start_data, _("Le conteneur a été créé mais n'a pas pu démarrer.")),
            status_code=502,
        )

    invalider_cache_conteneur(container_name)
    return container_name, 'running'


def mettre_a_jour_conteneur(
    code: str,
    image_ref: str,
    port: int = 8080,
    pull: bool = False,
) -> tuple[str, str, dict]:
    """
    Met à jour un module sans perte de données PostgreSQL :
    télécharge (si `pull=True`) et inspecte l'image cible, recrée le conteneur
    et conserve intégralement le schéma `mod_<code>`.
    """
    meta = telecharger_image(image_ref) if pull else inspecter_image_locale(image_ref)
    target_port = int(meta.get('port') or port or 8080)
    container_name = nom_conteneur_pour(code)
    supprimer_conteneur(container_name)
    container_name, etat = demarrer_conteneur(code=code, image_ref=image_ref, port=target_port)
    return container_name, etat, meta


def arreter_conteneur(container_name: str) -> str:
    """Arrête proprement le conteneur d'un module (délai de grâce 5 s)."""
    if not container_name:
        return 'stopped'
    invalider_cache_conteneur(container_name)
    if _utilise_agent():
        st, data = _agent_request('POST', f'/v1/containers/{quote(container_name, safe="")}/stop', timeout=12)
        if st == 200 and isinstance(data, dict):
            return str(data.get('status', 'stopped'))
        raise DockerModuleError(
            _extraire_message_erreur(data, _("Impossible d'arrêter le conteneur du module.")),
            status_code=st if st in (400, 403) else 502,
        )

    encoded = quote(container_name, safe='')
    status_code, data = _docker_json('POST', f'/containers/{encoded}/stop?t=5', timeout=10)
    if status_code in (204, 304, 404):
        return 'stopped'
    raise DockerModuleError(
        _extraire_message_erreur(data, _("Impossible d'arrêter le conteneur du module.")),
        status_code=502,
    )


def supprimer_conteneur(container_name: str) -> None:
    """Arrête et supprime le conteneur associé à un module (sans toucher au schéma PG)."""
    if not container_name:
        return
    invalider_cache_conteneur(container_name)
    if _utilise_agent():
        st, data = _agent_request('DELETE', f'/v1/containers/{quote(container_name, safe="")}', timeout=12)
        if st not in (204, 404):
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Impossible de supprimer le conteneur du module.")),
                status_code=st if st in (400, 403) else 502,
            )
        return

    encoded = quote(container_name, safe='')
    status_code, data = _docker_json('DELETE', f'/containers/{encoded}?force=true&v=true', timeout=10)
    if status_code not in (204, 404):
        raise DockerModuleError(
            _extraire_message_erreur(data, _("Impossible de supprimer le conteneur du module.")),
            status_code=502,
        )


def _decoder_flux_logs_docker(raw: bytes) -> str:
    """Décode le format multiplexé Docker (en-tête 8 octets) ou brut (TTY)."""
    if not raw:
        return ''
    if len(raw) >= 8 and raw[0] in (0, 1, 2) and raw[1:4] == b'\x00\x00\x00':
        morceaux = []
        pos = 0
        total = len(raw)
        while pos + 8 <= total:
            taille = struct.unpack('>I', raw[pos + 4:pos + 8])[0]
            pos += 8
            morceaux.append(raw[pos:pos + taille].decode('utf-8', errors='replace'))
            pos += taille
        return ''.join(morceaux)
    return raw.decode('utf-8', errors='replace')


def lire_journaux_conteneur(container_name: str, lignes: int = 80) -> str:
    """Lit les dernières lignes de journaux d'un conteneur de module."""
    if not container_name:
        return ''
    lignes_bornees = max(1, min(int(lignes), 500))
    if _utilise_agent():
        st, data = _agent_request(
            'GET',
            f'/v1/containers/{quote(container_name, safe="")}/logs?lines={lignes_bornees}',
            timeout=5,
        )
        if st == 200 and isinstance(data, dict):
            return str(data.get('logs', ''))
        raise DockerModuleError(
            _extraire_message_erreur(data, _("Impossible de lire les journaux du conteneur.")),
            status_code=st if st in (400, 403) else 502,
        )

    encoded = quote(container_name, safe='')
    status_code, raw = _docker_request(
        'GET',
        f'/containers/{encoded}/logs?stdout=1&stderr=1&timestamps=1&tail={lignes_bornees}',
        timeout=5,
    )
    if status_code == 404:
        return ''
    if status_code != 200:
        raise DockerModuleError(
            _("Impossible de lire les journaux du conteneur."),
            status_code=502,
        )
    return _decoder_flux_logs_docker(raw)
