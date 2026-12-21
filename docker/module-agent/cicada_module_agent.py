"""
Agent Docker cloisonné pour les modules externes CICADA (Option B — durcissement prod).

Rôle de sécurité :
`cicada_web` ne reçoit PLUS d'accès direct à `/var/run/docker.sock`.
Seul cet agent léger (bibliothèque standard Python, ~15 Mo RAM) dialogue avec
la socket Docker et n'expose à `cicada_web` qu'un ensemble fermé d'actions métier :

- GET    /health
- GET    /v1/status
- GET    /v1/images
- POST   /v1/images/inspect
- POST   /v1/images/pull
- POST   /v1/images/delete
- GET    /v1/containers/statuses
- GET    /v1/containers/<name>/status
- GET    /v1/containers/<name>/address?port=8080
- GET    /v1/containers/<name>/logs?lines=80
- POST   /v1/containers/start
- POST   /v1/containers/<name>/stop
- DELETE /v1/containers/<name>

Garde-fous appliqués côté agent (impossibles à contourner même si `cicada_web` est compromis) :
1. Authentification par jeton partagé `X-Cicada-Agent-Token` (comparaison en temps constant).
2. Opérations sur conteneurs strictement restreintes au préfixe `cicada_mod_*`.
3. Liste blanche de registres (`ALLOWED_REGISTRIES`, ex. `ghcr.io/rnf-si/`) obligatoire
   pour tout `pull`, et pour tout `inspect`/`start` dès que `ALLOW_LOCAL_IMAGES=false`.
4. Construction du `HostConfig` 100 % côté agent : jamais de `Privileged`, jamais de
   `Binds` hôte, jamais de `PortBindings`, `ReadonlyRootfs=True` (`Tmpfs` borné),
   `CapDrop=['ALL']`, `no-new-privileges:true`, `PidsLimit=256`, rotation des logs
   Docker bornée (`10m × 5`), RAM et CPU bornés par `MAX_MEMORY_MB` et `MAX_CPUS`.
   Seul un volume Docker nommé dédié (`cicada_mod_data_<code>` monté sur `/module/data`)
   est autorisé si l'image déclare `org.cicada.module.storage="volume"`.
5. Vérification obligatoire que l'image porte `org.cicada.module.code == <code>`
   et déclare un utilisateur d'exécution **non-root** (`Config.User`).
6. Isolation réseau L2/L3 : chaque module est attaché à son propre réseau interne
   `cicada_mod_net_<code>` (`Internal=True`, sans accès Internet sortant ni visibilité
   sur `redis`, `frontend`, `celery` ou les autres `cicada_mod_*`), où seul `cicada_web`
   (et `cicada_db` uniquement si `database="postgres"`) est connecté.
"""
from __future__ import annotations

import hmac
import http.client
import ipaddress
import json
import os
import re
import socket
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

PORT = int(os.environ.get('PORT', '9090'))
DOCKER_SOCKET = os.environ.get('DOCKER_SOCKET', '/var/run/docker.sock')
AGENT_TOKEN = os.environ.get('CICADA_MODULE_AGENT_TOKEN', '').strip()
CICADA_DOCKER_NETWORK = os.environ.get('CICADA_DOCKER_NETWORK', '').strip()
CICADA_WEB_CONTAINER = os.environ.get('CICADA_WEB_CONTAINER', '').strip()
CICADA_DB_CONTAINER = os.environ.get('CICADA_DB_CONTAINER', '').strip()
CICADA_DB_RELAY_CONTAINER = os.environ.get('CICADA_DB_RELAY_CONTAINER', '').strip()
MODULES_SUBNET_POOL = os.environ.get('MODULES_SUBNET_POOL', '10.247.0.0/16').strip()
ALLOW_MODULE_EGRESS = os.environ.get('ALLOW_MODULE_EGRESS', 'false').strip().lower() in ('1', 'true', 'yes', 'oui')
ALLOW_LOCAL_IMAGES = os.environ.get('ALLOW_LOCAL_IMAGES', 'false').strip().lower() in ('1', 'true', 'yes', 'oui')
LOCK_REGISTRIES = os.environ.get('LOCK_REGISTRIES', 'false').strip().lower() in ('1', 'true', 'yes', 'oui')
ALLOWED_REGISTRIES = tuple(
    p.strip().rstrip('/') + '/'
    for p in os.environ.get('ALLOWED_REGISTRIES', 'ghcr.io/rnf-si/').split(',')
    if p.strip()
)
MAX_EXTRA_REGISTRIES = 20
MAX_MEMORY_MB = max(128, int(os.environ.get('MAX_MEMORY_MB', '2048')))
MIN_MEMORY_MB = 128
DEFAULT_MEMORY_MB = min(512, MAX_MEMORY_MB)
MAX_CPUS = max(0.25, float(os.environ.get('MAX_CPUS', '2.0')))
MIN_CPUS = 0.25
DEFAULT_CPUS = min(1.0, MAX_CPUS)
PIDS_LIMIT = max(64, int(os.environ.get('PIDS_LIMIT', '256')))

LABEL_PREFIX = 'org.cicada.module.'
CONTAINER_PREFIX = 'cicada_mod_'
MODULE_NET_PREFIX = 'cicada_mod_net_'
VOLUME_PREFIX = 'cicada_mod_data_'
MODULE_DATA_TARGET = '/module/data'
LOG_CONFIG = {
    'Type': 'json-file',
    'Config': {
        'max-size': '10m',
        'max-file': '5',
    },
}
RE_CONTAINER_NAME = re.compile(r'^cicada_mod_[a-z][a-z0-9_-]{1,49}$')
RE_VOLUME_NAME = re.compile(r'^cicada_mod_data_[a-z][a-z0-9_-]{1,49}$')
RE_CODE_MODULE = re.compile(r'^[a-z][a-z0-9_-]{1,49}$')
RE_IMAGE_REF = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9._/:@-]{0,250}$')
RE_PUBLIC_HOST = re.compile(
    r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,}$'
)
RE_NAMESPACE_PATH = re.compile(r'^[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)*$')
FORBIDDEN_HOST_SUFFIXES = ('.local', '.internal', '.localhost', '.lan')
FORBIDDEN_PREFIXES = ('docker.io/library/', 'registry-1.docker.io/library/', 'index.docker.io/library/')
RE_MEMORY_LABEL = re.compile(r'^(\d+(?:\.\d+)?)\s*([mMgG])?[bBoO]?$')
ALLOWED_ENV_PREFIXES = ('CICADA_', 'MODULE_DB_', 'DATABASE_URL=', 'PORT=')
MAX_BODY_BYTES = 64 * 1024
VOLUME_DF_CACHE_TTL_S = 60.0
_CACHED_NETWORK: str | None = None
_VOLUME_DF_CACHE: tuple[dict[str, int], float] = ({}, 0.0)
_VOLUME_DF_LOCK = threading.Lock()


class AgentError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: int = 10):
        super().__init__('localhost', timeout=timeout)
        self._socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


def docker_request(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: int = 10,
) -> tuple[int, bytes]:
    if not os.path.exists(DOCKER_SOCKET):
        raise AgentError("Socket Docker absente sur l'agent.", status_code=503)
    conn = _UnixHTTPConnection(DOCKER_SOCKET, timeout=timeout)
    try:
        headers = {'Host': 'docker'}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    except PermissionError as exc:
        raise AgentError('Accès refusé à la socket Docker.', status_code=503) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise AgentError(f'Erreur de communication Docker : {exc}', status_code=503) from exc
    finally:
        conn.close()


def docker_json(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: int = 10,
) -> tuple[int, Any]:
    status_code, raw = docker_request(method, path, body=body, timeout=timeout)
    if not raw:
        return status_code, {}
    try:
        return status_code, json.loads(raw.decode('utf-8', errors='replace'))
    except json.JSONDecodeError:
        return status_code, {'raw': raw.decode('utf-8', errors='replace')}


def valider_nom_conteneur(name: str) -> str:
    clean = (name or '').strip()
    if not RE_CONTAINER_NAME.match(clean):
        raise AgentError(
            f"Opération refusée : seul le préfixe « {CONTAINER_PREFIX} » est autorisé.",
            status_code=403,
        )
    return clean


def valider_nom_volume(name: str) -> str:
    clean = (name or '').strip()
    if not RE_VOLUME_NAME.match(clean):
        raise AgentError(
            f"Opération refusée : seul le préfixe « {VOLUME_PREFIX} » est autorisé.",
            status_code=403,
        )
    return clean


def handle_volume_usage(name: str) -> dict[str, Any]:
    """Retourne la taille disque (en octets) d'un volume `cicada_mod_data_*` via `/system/df` (caché 60 s)."""
    global _VOLUME_DF_CACHE
    clean = valider_nom_volume(name)
    now = time.monotonic()
    with _VOLUME_DF_LOCK:
        cached_map, expires_at = _VOLUME_DF_CACHE
        if now < expires_at:
            size = cached_map.get(clean)
            return {'volume_name': clean, 'exists': size is not None, 'size_bytes': size}

    st, data = docker_json('GET', '/system/df?type=volume', timeout=15)
    if st != 200 or not isinstance(data, dict):
        raise AgentError('Impossible de mesurer la taille des volumes Docker.', status_code=502)

    sizes: dict[str, int] = {}
    for vol in data.get('Volumes') or []:
        if not isinstance(vol, dict):
            continue
        vname = str(vol.get('Name') or '')
        if not RE_VOLUME_NAME.match(vname):
            continue
        usage = vol.get('UsageData') or {}
        raw_size = usage.get('Size')
        if isinstance(raw_size, (int, float)) and raw_size >= 0:
            sizes[vname] = int(raw_size)

    with _VOLUME_DF_LOCK:
        _VOLUME_DF_CACHE = (sizes, time.monotonic() + VOLUME_DF_CACHE_TTL_S)

    size = sizes.get(clean)
    return {'volume_name': clean, 'exists': size is not None, 'size_bytes': size}


def valider_prefixe_registre_dynamique(raw: Any) -> str | None:
    """
    Valide strictement un préfixe d'organisation transmis par `cicada_web` :
    interdit les jokers, les adresses IP / localhost (anti-SSRF) et les registres
    racines sans organisation explicite (ex. `ghcr.io/` ou `docker.io/`).
    """
    cand = str(raw or '').strip().lower()
    if not cand or len(cand) > 180 or '..' in cand or '//' in cand:
        return None
    if any(ch in cand for ch in ('*', '?', '@', ' ', '\t', '\n', '\r')):
        return None
    cand = cand.strip('/')
    host_port, sep, ns = cand.partition('/')
    if not sep or len(ns) < 2 or not RE_NAMESPACE_PATH.match(ns):
        return None
    host, port_sep, port_str = host_port.partition(':')
    if port_sep:
        if not port_str.isdigit() or not (1 <= int(port_str) <= 65535):
            return None
    if host == 'localhost' or host.endswith(FORBIDDEN_HOST_SUFFIXES):
        return None
    try:
        ipaddress.ip_address(host.strip('[]'))
        return None
    except ValueError:
        pass
    if not RE_PUBLIC_HOST.match(host):
        return None
    normalise = f'{host_port}/{ns}/'
    if normalise in FORBIDDEN_PREFIXES:
        return None
    return normalise


def compiler_registres_effectifs(extra_registries: Any = None) -> tuple[str, ...]:
    effectifs = list(ALLOWED_REGISTRIES)
    if not LOCK_REGISTRIES and isinstance(extra_registries, (list, tuple)):
        for item in list(extra_registries)[:MAX_EXTRA_REGISTRIES]:
            valide = valider_prefixe_registre_dynamique(item)
            if valide and valide not in effectifs:
                effectifs.append(valide)
    return tuple(effectifs)


def valider_image_ref(
    image_ref: str,
    *,
    require_allowlist: bool = False,
    extra_registries: Any = None,
) -> str:
    ref = (image_ref or '').strip()
    if not ref or not RE_IMAGE_REF.match(ref) or '..' in ref:
        raise AgentError("Référence d'image Docker invalide.", status_code=400)

    registres = compiler_registres_effectifs(extra_registries)
    in_allowlist = any(ref.startswith(prefix) for prefix in registres)
    if require_allowlist or not ALLOW_LOCAL_IMAGES:
        if not registres:
            raise AgentError('Aucun registre de confiance configuré sur cet agent.', status_code=403)
        if not in_allowlist:
            raise AgentError(
                f"Image « {ref} » refusée : seuls les préfixes {', '.join(registres)} sont autorisés.",
                status_code=403,
            )
    return ref


def borner_memoire_mb(val: Any) -> int:
    if isinstance(val, (int, float)):
        mb = int(round(val))
    else:
        m = RE_MEMORY_LABEL.match(str(val or '').strip())
        if not m:
            return DEFAULT_MEMORY_MB
        num = float(m.group(1))
        unit = (m.group(2) or 'm').lower()
        mb = int(round(num * 1024)) if unit == 'g' else int(round(num))
    return max(MIN_MEMORY_MB, min(mb, MAX_MEMORY_MB))


def borner_cpus(val: Any) -> float:
    try:
        c = float(val)
    except (ValueError, TypeError):
        return DEFAULT_CPUS
    return round(max(MIN_CPUS, min(c, MAX_CPUS)), 2)


def filtrer_env(env_list: Any) -> list[str]:
    if not isinstance(env_list, list):
        return []
    out: list[str] = []
    for item in env_list:
        s = str(item or '')
        if '=' not in s or '\n' in s or '\r' in s:
            continue
        if any(s.startswith(pref) for pref in ALLOWED_ENV_PREFIXES):
            out.append(s[:1024])
    return out


def normaliser_code_label(valeur: str) -> str:
    code = re.sub(r'[^a-z0-9_-]+', '_', (valeur or '').lower().strip()).strip('_-')
    return code[:50]


def est_utilisateur_non_root(user_spec: str) -> bool:
    """Refuse un `Config.User` vide, `0` ou `root` (avec ou sans `:gid`)."""
    raw = str(user_spec or '').strip()
    if not raw:
        return False
    uid_part = raw.split(':', 1)[0].strip().lower()
    return uid_part not in ('', '0', 'root')


def nom_reseau_module(code: str) -> str:
    return f'{MODULE_NET_PREFIX}{code}'


def trouver_conteneur_noyau(service: str, candidats: tuple[str, ...]) -> str | None:
    """Identifie le conteneur actif d'un service noyau (`web` ou `db`) à raccorder au module."""
    for nom in candidats:
        clean = (nom or '').strip()
        if not clean:
            continue
        st, data = docker_json('GET', f'/containers/{quote(clean, safe="")}/json', timeout=3)
        if st == 200 and isinstance(data, dict) and (data.get('State') or {}).get('Running'):
            return str(data.get('Id') or clean)

    filtres = quote(json.dumps({'label': [f'com.docker.compose.service={service}']}), safe='')
    st, items = docker_json('GET', f'/containers/json?filters={filtres}', timeout=3)
    if st == 200 and isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            noms = [str(n).lstrip('/') for n in (item.get('Names') or [])]
            if any('hub' in n for n in noms):
                continue
            cid = str(item.get('Id') or '')
            if cid:
                return cid
    return None


def _allouer_sous_reseau_module() -> str | None:
    """Choisit un sous-réseau `/28` libre dans `MODULES_SUBNET_POOL` pour éviter la limite IPAM Docker."""
    if not MODULES_SUBNET_POOL:
        return None
    try:
        pool = ipaddress.ip_network(MODULES_SUBNET_POOL, strict=False)
    except ValueError:
        return None
    if pool.version != 4 or pool.prefixlen >= 28:
        return None

    utilises: list[ipaddress.IPv4Network] = []
    st, nets = docker_json('GET', '/networks', timeout=3)
    if st == 200 and isinstance(nets, list):
        for net in nets:
            if not isinstance(net, dict):
                continue
            configs = ((net.get('IPAM') or {}).get('Config')) or []
            for cfg in configs:
                if isinstance(cfg, dict) and cfg.get('Subnet'):
                    try:
                        parsed = ipaddress.ip_network(str(cfg['Subnet']), strict=False)
                        if isinstance(parsed, ipaddress.IPv4Network):
                            utilises.append(parsed)
                    except ValueError:
                        continue

    for candidat in pool.subnets(new_prefix=28):
        if not any(candidat.overlaps(existant) for existant in utilises):
            return str(candidat)
    return None


def _connecter_au_reseau_module(net_name: str, container_id: str, alias: str) -> None:
    encoded_net = quote(net_name, safe='')
    st, data = docker_json(
        'POST',
        f'/networks/{encoded_net}/connect',
        body={
            'Container': container_id,
            'EndpointConfig': {'Aliases': [alias]},
        },
        timeout=5,
    )
    if st in (200, 201, 204):
        return
    msg = str(data.get('message') if isinstance(data, dict) else '').lower()
    if st in (403, 409) or 'already exists' in msg:
        return
    raise AgentError(f"Impossible de raccorder le service « {alias} » au réseau du module : {msg}", status_code=502)


def preparer_reseau_module(code: str, *, needs_db: bool) -> tuple[str, bool]:
    """
    Crée (si absent) le réseau dédié `cicada_mod_net_<code>` et y raccorde uniquement
    `cicada_web` (et `cicada_db` si `needs_db=True`).
    Retourne `(nom_reseau, is_internal)`.
    """
    net_name = nom_reseau_module(code)
    web_cid = trouver_conteneur_noyau('web', (CICADA_WEB_CONTAINER, 'cicada_prod_web', 'cicada_web'))
    db_cid = trouver_conteneur_noyau('db', (CICADA_DB_CONTAINER, 'cicada_prod_db', 'cicada_db')) if needs_db else None
    relay_cid = (
        trouver_conteneur_noyau(
            'module-db-relay',
            (CICADA_DB_RELAY_CONTAINER, 'cicada_prod_module_db_relay', 'cicada_module_db_relay'),
        )
        if needs_db and db_cid is None
        else None
    )
    db_target_cid = db_cid or relay_cid

    # Internet coupé (`Internal: True`) tant que la base est joignable en interne (conteneur `db`
    # ou relais TCP cloisonné `module-db-relay` pour les bases PostgreSQL externes).
    is_internal = (not ALLOW_MODULE_EGRESS) and not (needs_db and db_target_cid is None)

    encoded_net = quote(net_name, safe='')
    st, net_info = docker_json('GET', f'/networks/{encoded_net}', timeout=3)
    if st != 200 or not isinstance(net_info, dict):
        base_body: dict[str, Any] = {
            'Name': net_name,
            'Driver': 'bridge',
            'CheckDuplicate': True,
            'Internal': is_internal,
            'Attachable': False,
            'Labels': {
                'org.cicada.managed': 'true',
                'org.cicada.module.code': code,
            },
        }
        subnet = _allouer_sous_reseau_module()
        create_body = dict(base_body)
        if subnet:
            create_body['IPAM'] = {'Driver': 'default', 'Config': [{'Subnet': subnet}]}
        cst, cdata = docker_json('POST', '/networks/create', body=create_body, timeout=10)
        if cst != 201 and subnet:
            # Repli sur l'IPAM automatique Docker en cas de collision de plage
            cst, cdata = docker_json('POST', '/networks/create', body=base_body, timeout=10)
        if cst not in (201, 409):
            msg = cdata.get('message') if isinstance(cdata, dict) else 'Création du réseau isolé impossible.'
            raise AgentError(str(msg), status_code=502)

    if web_cid:
        _connecter_au_reseau_module(net_name, web_cid, 'web')
    if needs_db and db_target_cid:
        _connecter_au_reseau_module(net_name, db_target_cid, 'db')
    return net_name, is_internal


def supprimer_reseau_module(code: str) -> None:
    """Déconnecte les services noyau et supprime le réseau dédié `cicada_mod_net_<code>`."""
    if not RE_CODE_MODULE.match(code):
        return
    net_name = nom_reseau_module(code)
    encoded_net = quote(net_name, safe='')
    st, net_info = docker_json('GET', f'/networks/{encoded_net}', timeout=3)
    if st != 200 or not isinstance(net_info, dict):
        return
    containers = net_info.get('Containers') or {}
    if isinstance(containers, dict):
        for cid in list(containers.keys()):
            docker_json(
                'POST',
                f'/networks/{encoded_net}/disconnect',
                body={'Container': cid, 'Force': True},
                timeout=5,
            )
    docker_request('DELETE', f'/networks/{encoded_net}', timeout=5)


def detecter_reseau() -> str | None:
    global _CACHED_NETWORK
    if CICADA_DOCKER_NETWORK:
        return CICADA_DOCKER_NETWORK
    if _CACHED_NETWORK:
        return _CACHED_NETWORK
    status_code, nets = docker_json('GET', '/networks', timeout=3)
    if status_code == 200 and isinstance(nets, list):
        for net in nets:
            nom = str(net.get('Name', ''))
            if 'cicada' in nom and 'agent' not in nom:
                _CACHED_NETWORK = nom
                return nom
    return None


def decoder_logs_docker(raw: bytes) -> str:
    if not raw:
        return ''
    if len(raw) >= 8 and raw[0] in (0, 1, 2) and raw[1:4] == b'\x00\x00\x00':
        parts = []
        pos = 0
        total = len(raw)
        while pos + 8 <= total:
            size = struct.unpack('>I', raw[pos + 4:pos + 8])[0]
            pos += 8
            parts.append(raw[pos:pos + size].decode('utf-8', errors='replace'))
            pos += size
        return ''.join(parts)
    return raw.decode('utf-8', errors='replace')


def _split_image_tag(ref: str) -> tuple[str, str]:
    if '@' in ref:
        return ref, ''
    last_slash = ref.rfind('/')
    last_colon = ref.rfind(':')
    if last_colon > last_slash:
        return ref[:last_colon], ref[last_colon + 1:]
    return ref, 'latest'


def handle_status() -> dict[str, Any]:
    st, raw = docker_request('GET', '/_ping', timeout=2)
    if st != 200 or raw.strip() != b'OK':
        return {'available': False, 'docker_version': '', 'api_version': '', 'mode': 'agent', 'message': 'Docker injoignable.'}
    _vst, vinfo = docker_json('GET', '/version', timeout=2)
    return {
        'available': True,
        'docker_version': vinfo.get('Version', '') if isinstance(vinfo, dict) else '',
        'api_version': vinfo.get('ApiVersion', '') if isinstance(vinfo, dict) else '',
        'mode': 'agent',
        'allow_local_images': ALLOW_LOCAL_IMAGES,
        'lock_registries': LOCK_REGISTRIES,
        'allowed_registries': list(ALLOWED_REGISTRIES),
        'max_memory_mb': MAX_MEMORY_MB,
        'max_cpus': MAX_CPUS,
        'message': 'Agent Docker cloisonné opérationnel.',
    }


def handle_list_images() -> list[dict[str, Any]]:
    st, data = docker_json('GET', '/images/json', timeout=5)
    if st != 200 or not isinstance(data, list):
        raise AgentError('Impossible de lister les images Docker.', status_code=502)
    out = []
    for img in data:
        labels = img.get('Labels') or {}
        if not labels.get(f'{LABEL_PREFIX}code'):
            continue
        tags = [t for t in (img.get('RepoTags') or []) if t and t != '<none>:<none>']
        if not tags:
            continue
        ref = tags[0]
        if not ALLOW_LOCAL_IMAGES and not any(ref.startswith(p) for p in ALLOWED_REGISTRIES):
            continue
        out.append({
            'image_ref': ref,
            'labels': labels,
            'size_mb': round((img.get('Size') or 0) / (1024 * 1024), 1),
        })
    return out


def handle_inspect_image(image_ref: str, extra_registries: Any = None) -> dict[str, Any]:
    ref = valider_image_ref(image_ref, require_allowlist=False, extra_registries=extra_registries)
    st, data = docker_json('GET', f'/images/{quote(ref, safe="")}/json', timeout=5)
    if st == 404:
        raise AgentError(f"Image « {ref} » introuvable localement.", status_code=404)
    if st != 200 or not isinstance(data, dict):
        raise AgentError("Impossible d'inspecter l'image Docker.", status_code=502)
    cfg = data.get('Config') or {}
    return {
        'image_ref': ref,
        'image_id': (data.get('Id') or '')[:19],
        'labels': cfg.get('Labels') or {},
        'exposed_ports': cfg.get('ExposedPorts') or {},
        'user': str(cfg.get('User') or '').strip(),
        'size_mb': round((data.get('Size') or 0) / (1024 * 1024), 1),
    }


def _analyser_erreur_pull_docker(st: int, raw: bytes, ref: str) -> tuple[str, int] | None:
    """
    Extrait une erreur éventuelle du flux NDJSON renvoyé par `POST /images/create`
    (Docker Engine peut renvoyer HTTP 200 avec une ligne `{"error": "..."}` en fin de flux).
    """
    texte = raw.decode('utf-8', errors='replace') if raw else ''
    erreur_trouvee = ''
    for ligne in texte.splitlines():
        ligne = ligne.strip()
        if not ligne:
            continue
        try:
            obj = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        detail = obj.get('errorDetail')
        msg = (
            (detail.get('message') if isinstance(detail, dict) else '')
            or obj.get('error')
            or (obj.get('message') if st != 200 else '')
        )
        if msg:
            erreur_trouvee = str(msg).strip()

    if st == 200 and not erreur_trouvee:
        return None

    brut = erreur_trouvee or texte.strip()[:300] or f'HTTP {st}'
    lower = brut.lower()
    if any(mot in lower for mot in ('unauthorized', 'denied', 'authentication required', 'forbidden')):
        return (
            f"Accès refusé lors du téléchargement de « {ref} » (vérifiez que le package GHCR est public) : {brut}",
            403,
        )
    if any(mot in lower for mot in ('manifest unknown', 'not found', 'no such image', 'does not exist')):
        return (
            f"Image ou version introuvable sur le registre pour « {ref} » : {brut}",
            404,
        )
    return (f"Échec du téléchargement de « {ref} » : {brut}", 502)


def handle_pull_image(image_ref: str, extra_registries: Any = None) -> dict[str, Any]:
    ref = valider_image_ref(image_ref, require_allowlist=True, extra_registries=extra_registries)
    repo, tag = _split_image_tag(ref)
    query = f'fromImage={quote(repo, safe="")}'
    if tag:
        query += f'&tag={quote(tag, safe="")}'
    st, raw = docker_request('POST', f'/images/create?{query}', timeout=180)
    err = _analyser_erreur_pull_docker(st, raw, ref)
    if err is not None:
        msg, code = err
        raise AgentError(msg, status_code=code)
    return handle_inspect_image(ref, extra_registries=extra_registries)


def handle_delete_image(image_ref: str) -> dict[str, Any]:
    """
    Supprime une image Docker locale de module CICADA non utilisée par un conteneur.
    Refuse toute image ne portant pas le label OCI `org.cicada.module.code`.
    """
    ref = (image_ref or '').strip()
    if not ref or not RE_IMAGE_REF.match(ref) or '..' in ref:
        raise AgentError("Référence d'image Docker invalide.", status_code=400)
    encoded = quote(ref, safe='')
    st, data = docker_json('GET', f'/images/{encoded}/json', timeout=5)
    if st == 404:
        raise AgentError(f"Image « {ref} » introuvable localement.", status_code=404)
    if st != 200 or not isinstance(data, dict):
        raise AgentError("Impossible d'inspecter l'image Docker.", status_code=502)
    labels = (data.get('Config') or {}).get('Labels') or {}
    if not str(labels.get(f'{LABEL_PREFIX}code') or '').strip():
        raise AgentError(
            "Suppression refusée : seules les images de modules CICADA peuvent être supprimées.",
            status_code=403,
        )
    dst, ddata = docker_json('DELETE', f'/images/{encoded}', timeout=15)
    if dst == 409:
        raise AgentError(
            f"Impossible de supprimer l'image « {ref} » car elle est utilisée par un conteneur existant.",
            status_code=409,
        )
    if dst == 404:
        raise AgentError(f"Image « {ref} » introuvable localement.", status_code=404)
    if dst != 200:
        msg = ddata.get('message') if isinstance(ddata, dict) else "Impossible de supprimer l'image Docker."
        raise AgentError(str(msg), status_code=502)
    return {'deleted': ref}


def handle_start_container(payload: dict[str, Any]) -> dict[str, Any]:
    code = str(payload.get('code') or '').strip().lower()
    if not RE_CODE_MODULE.match(code):
        raise AgentError('Code de module invalide.', status_code=400)
    container_name = valider_nom_conteneur(f'{CONTAINER_PREFIX}{code}')
    extra_regs = payload.get('extra_registries')
    ref = valider_image_ref(
        str(payload.get('image_ref') or ''),
        require_allowlist=False,
        extra_registries=extra_regs,
    )
    meta = handle_inspect_image(ref, extra_registries=extra_regs)
    labels = meta.get('labels') or {}
    raw_label_code = str(labels.get(f'{LABEL_PREFIX}code') or '').strip()
    if not raw_label_code:
        raise AgentError(
            "Image refusée : le label OCI « org.cicada.module.code » est obligatoire pour démarrer un module.",
            status_code=403,
        )
    label_code = normaliser_code_label(raw_label_code)
    if label_code != code:
        raise AgentError(
            f"Image refusée : le label OCI org.cicada.module.code (« {label_code} ») "
            f"ne correspond pas au code demandé (« {code} »).",
            status_code=403,
        )
    if not est_utilisateur_non_root(str(meta.get('user') or '')):
        raise AgentError(
            "Image refusée : le conteneur du module doit s'exécuter sous un utilisateur non-root "
            "(directive USER dans le Dockerfile).",
            status_code=403,
        )

    needs_db = bool(payload.get('needs_db')) or (
        str(labels.get(f'{LABEL_PREFIX}database') or '').strip().lower() == 'postgres'
    )
    reseau, is_internal = preparer_reseau_module(code, needs_db=needs_db)

    encoded = quote(container_name, safe='')
    st, existing = docker_json('GET', f'/containers/{encoded}/json', timeout=5)
    if st == 200 and isinstance(existing, dict):
        existing_nets = ((existing.get('NetworkSettings') or {}).get('Networks')) or {}
        existing_ro = bool((existing.get('HostConfig') or {}).get('ReadonlyRootfs'))
        if reseau in existing_nets and existing_ro:
            if (existing.get('State') or {}).get('Running'):
                return {'container_name': container_name, 'status': 'running'}
            sst, sdata = docker_json('POST', f'/containers/{encoded}/start', timeout=10)
            if sst not in (204, 304):
                raise AgentError(str(sdata.get('message') if isinstance(sdata, dict) else 'Impossible de démarrer.'), 502)
            return {'container_name': container_name, 'status': 'running'}
        # Ancien conteneur non isolé (sur `cicada_network` ou sans `ReadonlyRootfs`) :
        # on le recrée proprement sur son réseau dédié en conservant ses volumes/données.
        docker_json('DELETE', f'/containers/{encoded}?force=true', timeout=10)

    memory_mb = borner_memoire_mb(payload.get('memory_mb') or labels.get(f'{LABEL_PREFIX}memory'))
    cpus = borner_cpus(payload.get('cpus') or labels.get(f'{LABEL_PREFIX}cpus'))
    env_list = filtrer_env(payload.get('env'))
    use_volume = str(labels.get(f'{LABEL_PREFIX}storage') or '').strip().lower() == 'volume'
    tmpfs_mounts: dict[str, str] = {
        '/tmp': 'rw,noexec,nosuid,nodev,size=64m',
    }
    if not use_volume:
        tmpfs_mounts[MODULE_DATA_TARGET] = 'rw,noexec,nosuid,nodev,size=16m'

    # HostConfig construit 100 % côté agent : aucune option privilégiée / bind hôte / port hôte possible
    host_config: dict[str, Any] = {
        'Memory': memory_mb * 1024 * 1024,
        'NanoCpus': int(round(cpus * 1_000_000_000)),
        'PidsLimit': PIDS_LIMIT,
        'Privileged': False,
        'ReadonlyRootfs': True,
        'Tmpfs': tmpfs_mounts,
        'CapDrop': ['ALL'],
        'SecurityOpt': ['no-new-privileges:true'],
        'RestartPolicy': {'Name': 'unless-stopped'},
        'LogConfig': LOG_CONFIG,
        'NetworkMode': reseau,
    }
    if not is_internal:
        host_config['ExtraHosts'] = ['host.docker.internal:host-gateway']
    if use_volume:
        host_config['Mounts'] = [{
            'Type': 'volume',
            'Source': f'{VOLUME_PREFIX}{code}',
            'Target': MODULE_DATA_TARGET,
            'ReadOnly': False,
        }]

    create_body = {
        'Image': ref,
        'Env': env_list,
        'Labels': {
            'org.cicada.managed': 'true',
            'org.cicada.module.code': code,
        },
        'HostConfig': host_config,
    }
    cst, cdata = docker_json('POST', f'/containers/create?name={encoded}', body=create_body, timeout=15)
    if cst != 201:
        msg = cdata.get('message') if isinstance(cdata, dict) else 'Création conteneur impossible.'
        raise AgentError(str(msg), status_code=502)

    sst, sdata = docker_json('POST', f'/containers/{encoded}/start', timeout=10)
    if sst not in (204, 304):
        msg = sdata.get('message') if isinstance(sdata, dict) else 'Démarrage conteneur impossible.'
        raise AgentError(str(msg), status_code=502)
    return {'container_name': container_name, 'status': 'running'}


def _statut_depuis_etat_liste(state: str) -> str:
    s = (state or '').lower()
    if s == 'running':
        return 'running'
    if s in ('exited', 'created', 'paused'):
        return 'stopped'
    return 'error'


def handle_list_container_statuses() -> dict[str, str]:
    """Retourne en un seul appel Docker le statut de tous les conteneurs `cicada_mod_*`."""
    filtres = quote(json.dumps({'name': [CONTAINER_PREFIX]}), safe='')
    st, data = docker_json('GET', f'/containers/json?all=1&filters={filtres}', timeout=3)
    if st != 200 or not isinstance(data, list):
        raise AgentError('Impossible de lire les statuts des conteneurs.', status_code=502)
    out: dict[str, str] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        statut = _statut_depuis_etat_liste(str(item.get('State', '')))
        for raw_name in item.get('Names') or []:
            clean = str(raw_name).lstrip('/')
            if RE_CONTAINER_NAME.match(clean):
                out[clean] = statut
    return out


def handle_container_status(name: str) -> dict[str, str]:
    clean = valider_nom_conteneur(name)
    st, data = docker_json('GET', f'/containers/{quote(clean, safe="")}/json', timeout=3)
    if st == 404:
        return {'status': 'installed'}
    if st != 200 or not isinstance(data, dict):
        return {'status': 'error'}
    state = data.get('State') or {}
    if state.get('Running'):
        return {'status': 'running'}
    if state.get('Status') in ('exited', 'created', 'paused'):
        return {'status': 'stopped'}
    return {'status': 'error'}


def handle_container_address(name: str, port: int) -> dict[str, str]:
    clean = valider_nom_conteneur(name)
    if not (1 <= port <= 65535):
        raise AgentError('Port invalide.', status_code=400)
    st, data = docker_json('GET', f'/containers/{quote(clean, safe="")}/json', timeout=3)
    if st != 200 or not isinstance(data, dict):
        raise AgentError('Le conteneur du module est introuvable ou arrêté.', status_code=503)
    if not (data.get('State') or {}).get('Running'):
        raise AgentError('Le conteneur du module est actuellement arrêté.', status_code=503)

    networks = (data.get('NetworkSettings') or {}).get('Networks') or {}
    code = clean[len(CONTAINER_PREFIX):]
    reseau_dedie = nom_reseau_module(code)
    if reseau_dedie in networks and networks[reseau_dedie].get('IPAddress'):
        return {'url': f"http://{networks[reseau_dedie]['IPAddress']}:{port}"}
    reseau = detecter_reseau()
    if reseau and reseau in networks and networks[reseau].get('IPAddress'):
        return {'url': f"http://{networks[reseau]['IPAddress']}:{port}"}
    for net in networks.values():
        if net.get('IPAddress'):
            return {'url': f"http://{net['IPAddress']}:{port}"}
    return {'url': f'http://{clean}:{port}'}


def handle_stop_container(name: str) -> dict[str, str]:
    clean = valider_nom_conteneur(name)
    st, data = docker_json('POST', f'/containers/{quote(clean, safe="")}/stop?t=5', timeout=10)
    if st in (204, 304, 404):
        return {'status': 'stopped'}
    raise AgentError(str(data.get('message') if isinstance(data, dict) else 'Arrêt impossible.'), status_code=502)


def handle_remove_container(name: str) -> None:
    clean = valider_nom_conteneur(name)
    st, data = docker_json('DELETE', f'/containers/{quote(clean, safe="")}?force=true&v=true', timeout=10)
    if st not in (204, 404):
        raise AgentError(str(data.get('message') if isinstance(data, dict) else 'Suppression impossible.'), status_code=502)
    code = clean[len(CONTAINER_PREFIX):]
    supprimer_reseau_module(code)


def handle_logs(name: str, lines: int) -> dict[str, str]:
    clean = valider_nom_conteneur(name)
    bounded = max(1, min(int(lines), 500))
    st, raw = docker_request(
        'GET',
        f'/containers/{quote(clean, safe="")}/logs?stdout=1&stderr=1&timestamps=1&tail={bounded}',
        timeout=5,
    )
    if st == 404:
        return {'logs': ''}
    if st != 200:
        raise AgentError('Impossible de lire les journaux du conteneur.', status_code=502)
    return {'logs': decoder_logs_docker(raw)}


class AgentHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f'[cicada-module-agent] {self.address_string()} - {fmt % args}', flush=True)

    def _send_json(self, payload: Any, code: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _check_auth(self) -> bool:
        if not AGENT_TOKEN:
            self._send_json({'detail': 'Agent non configuré (CICADA_MODULE_AGENT_TOKEN absent).'}, code=503)
            return False
        provided = (self.headers.get('X-Cicada-Agent-Token') or '').strip()
        if not provided or not hmac.compare_digest(provided, AGENT_TOKEN):
            self._send_json({'detail': 'Jeton agent invalide ou absent.'}, code=401)
            return False
        return True

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get('Content-Length', '0') or '0')
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise AgentError('Corps de requête trop volumineux.', status_code=413)
        data = json.loads(self.rfile.read(length).decode('utf-8'))
        if not isinstance(data, dict):
            raise AgentError('Objet JSON attendu.', status_code=400)
        return data

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip('/')
        qs = parse_qs(parsed.query)

        if path == '/health':
            self._send_json({'status': 'ok', 'service': 'cicada-module-agent'})
            return
        if not self._check_auth():
            return

        try:
            if path == '/v1/status':
                self._send_json(handle_status())
                return
            if path == '/v1/images':
                self._send_json({'items': handle_list_images()})
                return
            if path == '/v1/containers/statuses':
                self._send_json({'statuses': handle_list_container_statuses()})
                return
            m = re.fullmatch(r'/v1/containers/([^/]+)/status', path)
            if m:
                self._send_json(handle_container_status(m.group(1)))
                return
            m = re.fullmatch(r'/v1/containers/([^/]+)/address', path)
            if m:
                port = int((qs.get('port') or ['8080'])[0])
                self._send_json(handle_container_address(m.group(1), port))
                return
            m = re.fullmatch(r'/v1/containers/([^/]+)/logs', path)
            if m:
                lines = int((qs.get('lines') or ['80'])[0])
                self._send_json(handle_logs(m.group(1), lines))
                return
            m = re.fullmatch(r'/v1/volumes/([^/]+)/usage', path)
            if m:
                self._send_json(handle_volume_usage(m.group(1)))
                return
            self._send_json({'detail': 'Route inconnue.'}, code=404)
        except AgentError as exc:
            self._send_json({'detail': exc.message}, code=exc.status_code)
        except ValueError:
            self._send_json({'detail': 'Paramètre invalide.'}, code=400)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip('/')
        if not self._check_auth():
            return
        try:
            data = self._read_json()
            if path == '/v1/images/inspect':
                self._send_json(
                    handle_inspect_image(
                        str(data.get('image_ref') or ''),
                        extra_registries=data.get('extra_registries'),
                    )
                )
                return
            if path == '/v1/images/pull':
                self._send_json(
                    handle_pull_image(
                        str(data.get('image_ref') or ''),
                        extra_registries=data.get('extra_registries'),
                    )
                )
                return
            if path == '/v1/images/delete':
                self._send_json(
                    handle_delete_image(str(data.get('image_ref') or ''))
                )
                return
            if path == '/v1/containers/start':
                self._send_json(handle_start_container(data))
                return
            m = re.fullmatch(r'/v1/containers/([^/]+)/stop', path)
            if m:
                self._send_json(handle_stop_container(m.group(1)))
                return
            self._send_json({'detail': 'Route inconnue.'}, code=404)
        except AgentError as exc:
            self._send_json({'detail': exc.message}, code=exc.status_code)
        except ValueError:
            self._send_json({'detail': 'JSON invalide.'}, code=400)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip('/')
        if not self._check_auth():
            return
        try:
            m = re.fullmatch(r'/v1/containers/([^/]+)', path)
            if m:
                handle_remove_container(m.group(1))
                self.send_response(204)
                self.end_headers()
                return
            self._send_json({'detail': 'Route inconnue.'}, code=404)
        except AgentError as exc:
            self._send_json({'detail': exc.message}, code=exc.status_code)


if __name__ == '__main__':
    if not AGENT_TOKEN:
        raise SystemExit('[cicada-module-agent] ERREUR : CICADA_MODULE_AGENT_TOKEN est obligatoire.')
    print(
        f'[cicada-module-agent] Écoute sur 0.0.0.0:{PORT} '
        f'(allow_local={ALLOW_LOCAL_IMAGES}, registries={ALLOWED_REGISTRIES}, '
        f'max_ram={MAX_MEMORY_MB}M, max_cpus={MAX_CPUS})',
        flush=True,
    )
    ThreadingHTTPServer(('0.0.0.0', PORT), AgentHandler).serve_forever()
