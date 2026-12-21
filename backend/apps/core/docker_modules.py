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
import ipaddress
import json
import logging
import os
import re
import socket
import struct
import threading
import time
from urllib.parse import quote, urlparse

import requests
from django.conf import settings
from django.core.cache import cache
from django.db import connection, transaction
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
MAX_EXTRA_REGISTRIES = 20
RE_GITHUB_ORG_SIMPLE = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?$')
RE_PUBLIC_REGISTRY_HOST = re.compile(
    r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,}$'
)
RE_REGISTRY_NAMESPACE = re.compile(r'^[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)*$')
FORBIDDEN_REGISTRY_HOST_SUFFIXES = ('.local', '.internal', '.localhost', '.lan')
FORBIDDEN_REGISTRY_PREFIXES = (
    'docker.io/library/',
    'registry-1.docker.io/library/',
    'index.docker.io/library/',
)
DEFAULT_MODULE_CATALOG_URL = 'https://rnf-si.github.io/cicada-catalogue-modules/catalog.json'
CATALOG_CACHE_KEY_PREFIX = 'cicada_module_catalog_v2'
CATALOG_CACHE_TTL_S = 600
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
# Jamais `general` (plans privés, opérations, budgets), ni `utilisateurs` complet
# (t_roles, jetons, secrets), ni `ccd_notifications` / `fichiers` / `ccd_search`.
SCHEMAS_LECTURE_SEULE_MODULES = (
    'ref_nomenclatures',
    'ref_geo',
    'taxonomie',
    'ref_habitats',
    'ref_inpg',
    'ref_campanule',
)

# Dans `referentiels`, seules les tables publiques des sites et du lien site-organisme
# sont exposées en lecture seule (jamais `cor_redacteur_site`).
TABLES_REFERENTIELS_LECTURE_SEULE_MODULES = (
    't_espace_protege',
    'cor_ep_og',
)

# Schémas métier/internes explicitement révoqués (y compris pour les rôles déjà créés).
SCHEMAS_INTERDITS_MODULES = (
    'general',
    'fichiers',
    'ccd_commons',
    'ccd_notifications',
    'ccd_search',
)

MODULE_PG_CONNECTION_LIMIT = 10
MODULE_PG_STATEMENT_TIMEOUT = '20s'
MODULE_PG_LOCK_TIMEOUT = '5s'
MODULE_PG_IDLE_IN_TX_TIMEOUT = '30s'
MODULE_PG_TEMP_FILE_LIMIT = '64MB'
MODULE_PG_WORK_MEM = '8MB'
RE_PG_SIZE_LIMIT = re.compile(r'^\d+(?:kB|MB|GB)$', re.IGNORECASE)
DEFAULT_MODULE_STORAGE_WARN_MB = 512
DEFAULT_MODULE_MAX_STORAGE_MB = 0


def _pg_size_setting(env_name: str, default: str) -> str:
    raw = os.environ.get(env_name, '').strip()
    if raw and RE_PG_SIZE_LIMIT.match(raw):
        return raw
    return default


def module_storage_warn_mb() -> int:
    brut = os.environ.get('CICADA_MODULE_STORAGE_WARN_MB', '').strip()
    if brut.isdigit() and int(brut) >= 0:
        return int(brut)
    return DEFAULT_MODULE_STORAGE_WARN_MB


def module_storage_quota_mb() -> int:
    brut = os.environ.get('CICADA_MODULE_MAX_STORAGE_MB', '').strip()
    if brut.isdigit() and int(brut) >= 0:
        return int(brut)
    return DEFAULT_MODULE_MAX_STORAGE_MB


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


def registres_verrouilles() -> bool:
    """Indique si la modification UI des organisations autorisées est verrouillée par le serveur."""
    if hasattr(settings, 'CICADA_LOCK_MODULE_REGISTRIES'):
        val = getattr(settings, 'CICADA_LOCK_MODULE_REGISTRIES')
        if isinstance(val, bool):
            return val
        return str(val or '').strip().lower() in ('1', 'true', 'yes', 'oui')
    return os.environ.get('CICADA_LOCK_MODULE_REGISTRIES', '').strip().lower() in (
        '1', 'true', 'yes', 'oui',
    )


def registres_autorises_systeme() -> tuple[str, ...]:
    """Liste blanche système immuable issue de `CICADA_ALLOWED_MODULE_REGISTRIES`."""
    brut = os.environ.get('CICADA_ALLOWED_MODULE_REGISTRIES', '').strip()
    if brut:
        return tuple(p.strip().lower().rstrip('/') + '/' for p in brut.split(',') if p.strip())
    return DEFAULT_ALLOWED_REGISTRIES


def normaliser_et_valider_prefixe_organisation(saisie: str) -> str:
    """
    Normalise et valide strictement un préfixe d'organisation / registre Docker :
    - accepte un simple nom d'organisation GitHub (`reseau-cen` -> `ghcr.io/reseau-cen/`)
      ou une URL `https://github.com/reseau-cen` -> `ghcr.io/reseau-cen/` ;
    - accepte un préfixe complet (`ghcr.io/reseau-cen/`, `registry.mon-parc.fr/cicada/`) ;
    - interdit tout joker (`*`), tout registre racine sans organisation (`ghcr.io/`,
      `docker.io/`), `docker.io/library/` ainsi que `localhost` et toute adresse IP (anti-SSRF).
    """
    brut = (saisie or '').strip().lower()
    if brut.startswith('https://'):
        brut = brut[8:].strip()
    elif brut.startswith('http://'):
        brut = brut[7:].strip()
    brut = brut.strip().strip('/')

    if not brut or len(brut) > 180:
        raise DockerModuleError(
            _("Veuillez saisir un nom d'organisation GitHub (ex. « reseau-cen ») ou un registre valide."),
            status_code=400,
        )
    if any(ch in brut for ch in ('*', '?', '@', ' ', '\t', '\n', '\r')) or '..' in brut or '//' in brut:
        raise DockerModuleError(
            _("Format d'organisation invalide : les jokers (*) et caractères spéciaux sont interdits."),
            status_code=400,
        )

    # Saisie simplifiée : simple nom d'organisation GitHub -> ghcr.io/<org>/
    if '/' not in brut and '.' not in brut and ':' not in brut:
        if not RE_GITHUB_ORG_SIMPLE.match(brut):
            raise DockerModuleError(
                _("Nom d'organisation GitHub invalide (« %(val)s »).") % {'val': brut},
                status_code=400,
            )
        return f'ghcr.io/{brut}/'

    # Saisie d'une URL github.com/<org>[/...] -> conversion automatique en ghcr.io/<org>/
    if brut.startswith('github.com/'):
        reste = brut[len('github.com/'):].split('/', 1)[0].strip()
        if not reste or not RE_GITHUB_ORG_SIMPLE.match(reste):
            raise DockerModuleError(
                _("Précisez le nom de l'organisation GitHub (ex. « ghcr.io/mon-organisation/ »)."),
                status_code=400,
            )
        return f'ghcr.io/{reste}/'

    host_port, sep, ns = brut.partition('/')
    if not sep or len(ns) < 2:
        raise DockerModuleError(
            _(
                "Vous devez préciser une organisation après le domaine du registre "
                "(ex. « ghcr.io/mon-organisation/ ») ; autoriser un registre entier est interdit."
            ),
            status_code=400,
        )

    host, port_sep, port_str = host_port.partition(':')
    if port_sep and (not port_str.isdigit() or not (1 <= int(port_str) <= 65535)):
        raise DockerModuleError(_("Port de registre invalide."), status_code=400)

    if host == 'localhost' or host.endswith(FORBIDDEN_REGISTRY_HOST_SUFFIXES):
        raise DockerModuleError(
            _("Les hôtes locaux ou internes ne sont pas autorisés comme registre de modules."),
            status_code=400,
        )
    try:
        ipaddress.ip_address(host.strip('[]'))
        raise DockerModuleError(
            _("Les adresses IP directes ne sont pas autorisées ; utilisez un nom de domaine public."),
            status_code=400,
        )
    except ValueError:
        pass

    if not RE_PUBLIC_REGISTRY_HOST.match(host):
        raise DockerModuleError(
            _("Nom de domaine de registre invalide (« %(host)s »).") % {'host': host},
            status_code=400,
        )
    if not RE_REGISTRY_NAMESPACE.match(ns):
        raise DockerModuleError(
            _("Chemin d'organisation invalide (« %(ns)s »).") % {'ns': ns},
            status_code=400,
        )

    normalise = f'{host_port}/{ns}/'
    if normalise in FORBIDDEN_REGISTRY_PREFIXES:
        raise DockerModuleError(
            _("L'espace public générique « %(reg)s » ne peut pas être autorisé.") % {'reg': normalise},
            status_code=400,
        )
    return normalise


def extraire_prefixe_organisation_image(image_ref: str) -> str | None:
    """
    Déduit le préfixe `domaine/organisation/` d'une référence d'image complète
    (ex. `ghcr.io/reseau-cen/cicada-module-flore:1.0.0` -> `ghcr.io/reseau-cen/`).
    """
    ref = normaliser_reference_registre(image_ref)
    if not ref or not RE_IMAGE_REF.match(ref) or '..' in ref:
        return None
    repo, _tag = _separer_repo_tag(ref)
    repo = repo.split('@', 1)[0]
    morceaux = repo.split('/')
    if len(morceaux) < 3:
        return None
    candidat = '/'.join(morceaux[:-1])
    try:
        return normaliser_et_valider_prefixe_organisation(candidat)
    except DockerModuleError:
        return None


def registres_autorises_supplementaires() -> tuple[str, ...]:
    """Préfixes d'organisations ajoutés par le super administrateur dans `SiteConfiguration`."""
    if registres_verrouilles():
        return ()
    try:
        from .models import SiteConfiguration
        bruts = SiteConfiguration.get_instance().extra_module_registries or []
    except Exception:
        return ()
    if not isinstance(bruts, list):
        return ()

    systeme = set(registres_autorises_systeme())
    valides: list[str] = []
    for item in bruts[:MAX_EXTRA_REGISTRIES]:
        try:
            norm = normaliser_et_valider_prefixe_organisation(str(item))
        except DockerModuleError:
            continue
        if norm not in systeme and norm not in valides:
            valides.append(norm)
    return tuple(valides)


def registres_autorises() -> tuple[str, ...]:
    """Liste blanche complète (préfixes système `.env` + organisations autorisées dans l'UI)."""
    return registres_autorises_systeme() + registres_autorises_supplementaires()


def etat_registres_autorises() -> dict:
    sys_regs = list(registres_autorises_systeme())
    extra_regs = list(registres_autorises_supplementaires())
    return {
        'locked': registres_verrouilles(),
        'system_registries': sys_regs,
        'extra_registries': extra_regs,
        'effective_registries': sys_regs + extra_regs,
    }


def ajouter_registre_supplementaire(saisie: str, user=None) -> tuple[str, dict]:
    """Ajoute une organisation / un registre autorisé dans `SiteConfiguration`."""
    if registres_verrouilles():
        raise DockerModuleError(
            _("La liste des organisations autorisées est verrouillée par la configuration serveur."),
            status_code=403,
        )
    prefix = normaliser_et_valider_prefixe_organisation(saisie)
    from .models import SiteConfiguration

    cfg = SiteConfiguration.get_instance()
    actuels = list(registres_autorises_supplementaires())
    systeme = set(registres_autorises_systeme())
    if prefix not in systeme and prefix not in actuels:
        if len(actuels) >= MAX_EXTRA_REGISTRIES:
            raise DockerModuleError(
                _("Nombre maximal d'organisations supplémentaires atteint (%(max)s).")
                % {'max': MAX_EXTRA_REGISTRIES},
                status_code=400,
            )
        actuels.append(prefix)
        cfg.extra_module_registries = actuels
        if user is not None and getattr(user, 'is_authenticated', False):
            cfg.updated_by = user
        cfg.save(update_fields=['extra_module_registries', 'updated_by', 'updated_at'])
    return prefix, etat_registres_autorises()


def retirer_registre_supplementaire(saisie: str, user=None) -> tuple[str, dict]:
    """Retire une organisation supplémentaire précédemment ajoutée depuis l'interface."""
    if registres_verrouilles():
        raise DockerModuleError(
            _("La liste des organisations autorisées est verrouillée par la configuration serveur."),
            status_code=403,
        )
    prefix = normaliser_et_valider_prefixe_organisation(saisie)
    actuels = list(registres_autorises_supplementaires())
    if prefix not in actuels:
        if prefix in registres_autorises_systeme():
            raise DockerModuleError(
                _("L'organisation par défaut « %(reg)s » fait partie du socle CICADA et ne peut pas être retirée.")
                % {'reg': prefix},
                status_code=400,
            )
        raise DockerModuleError(
            _("L'organisation « %(reg)s » ne figure pas dans la liste supplémentaire.") % {'reg': prefix},
            status_code=404,
        )
    actuels = [p for p in actuels if p != prefix]
    from .models import SiteConfiguration

    cfg = SiteConfiguration.get_instance()
    cfg.extra_module_registries = actuels
    if user is not None and getattr(user, 'is_authenticated', False):
        cfg.updated_by = user
    cfg.save(update_fields=['extra_module_registries', 'updated_by', 'updated_at'])
    return prefix, etat_registres_autorises()


def normaliser_reference_registre(image_ref: str) -> str:
    """Retire un éventuel préfixe `https://` ou `http://` saisi devant une référence de registre."""
    ref = (image_ref or '').strip()
    if ref.lower().startswith('https://'):
        ref = ref[8:].strip()
    elif ref.lower().startswith('http://'):
        ref = ref[7:].strip()
    return ref.lstrip('/')


def verifier_registre_autorise(image_ref: str, *, require_allowlist: bool = False) -> str:
    """
    Valide la syntaxe d'une référence d'image Docker et vérifie la liste blanche :
    - pour tout téléchargement (`require_allowlist=True`), la liste blanche est obligatoire ;
    - en production (`not settings.DEBUG`), seules les images de la liste blanche sont admises.
    """
    ref = normaliser_reference_registre(image_ref) if require_allowlist else (image_ref or '').strip()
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
                    'allowed_registries': list(data.get('allowed_registries') or registres_autorises()),
                    'message': str(data.get('message') or _("Agent Docker cloisonné opérationnel.")),
                }
            return {
                'available': False,
                'docker_version': '',
                'api_version': '',
                'mode': 'agent',
                'allowed_registries': list(registres_autorises()),
                'message': _extraire_message_erreur(data, _("L'agent Docker n'a pas répondu correctement.")),
            }
        except DockerModuleError as exc:
            return {
                'available': False,
                'docker_version': '',
                'api_version': '',
                'mode': 'agent',
                'allowed_registries': list(registres_autorises()),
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
                'allowed_registries': list(registres_autorises()),
                'message': _("Démon Docker opérationnel (mode socket locale dev)."),
            }
        return {
            'available': False,
            'docker_version': '',
            'api_version': '',
            'mode': 'socket',
            'allowed_registries': list(registres_autorises()),
            'message': _("Le démon Docker n'a pas répondu correctement."),
        }
    except DockerModuleError as exc:
        return {
            'available': False,
            'docker_version': '',
            'api_version': '',
            'mode': 'socket',
            'allowed_registries': list(registres_autorises()),
            'message': exc.message,
        }


def _normaliser_code(valeur: str) -> str:
    code = re.sub(r'[^a-z0-9_-]+', '_', valeur.lower().strip()).strip('_-')
    return code[:50]


def utilisateur_image_est_non_root(user_spec: str | None) -> bool:
    """Vérifie que la directive `USER` OCI d'une image est définie et non-root."""
    raw = str(user_spec or '').strip()
    if not raw:
        return False
    uid_part = raw.split(':', 1)[0].strip().lower()
    return uid_part not in ('', '0', 'root')


def signer_secret_interne_module(code: str) -> str:
    """
    Dérive un secret HMAC 256 bits dédié au canal interne `cicada_web -> cicada_mod_<code>`
    (`CICADA_INTERNAL_SECRET` / en-tête `X-Cicada-Internal-Secret`).
    """
    norm = _normaliser_code(code)
    secret = str(getattr(settings, 'SECRET_KEY', 'cicada')).encode('utf-8')
    return hmac.new(
        secret,
        f'cicada-module-internal-secret-v1:{norm}'.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()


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
    access_mode = _lbl('access_mode', 'module').lower()
    if access_mode not in ('module', 'resource'):
        access_mode = 'module'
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
        'access_mode': access_mode,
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


def supprimer_image_locale(image_ref: str) -> None:
    """
    Supprime une image Docker locale déclarée comme module CICADA (label
    `org.cicada.module.code`) lorsqu'aucun conteneur ne l'utilise.
    """
    ref = (image_ref or '').strip()
    if not ref or not RE_IMAGE_REF.match(ref) or '..' in ref:
        raise DockerModuleError(
            _("Référence d'image Docker invalide."),
            status_code=400,
        )

    if _utilise_agent():
        st, data = _agent_request(
            'POST',
            '/v1/images/delete',
            body={'image_ref': ref},
            timeout=15,
        )
        if st != 200:
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Impossible de supprimer l'image Docker.")),
                status_code=st if st in (400, 403, 404, 409) else 502,
            )
        return

    encoded = quote(ref, safe='')
    st, data = _docker_json('GET', f'/images/{encoded}/json', timeout=5)
    if st == 404:
        raise DockerModuleError(
            _("Image Docker « %(ref)s » introuvable localement.") % {'ref': ref},
            status_code=404,
        )
    if st != 200 or not isinstance(data, dict):
        raise DockerModuleError(
            _extraire_message_erreur(data, _("Impossible d'inspecter l'image Docker.")),
            status_code=502,
        )
    labels = (data.get('Config') or {}).get('Labels') or {}
    if not str(labels.get(f'{LABEL_PREFIX}code') or '').strip():
        raise DockerModuleError(
            _("Suppression refusée : seules les images de modules CICADA peuvent être supprimées."),
            status_code=403,
        )

    dst, ddata = _docker_json('DELETE', f'/images/{encoded}', timeout=15)
    if dst == 409:
        raise DockerModuleError(
            _("Impossible de supprimer l'image « %(ref)s » car elle est utilisée par un conteneur existant.")
            % {'ref': ref},
            status_code=409,
        )
    if dst == 404:
        raise DockerModuleError(
            _("Image Docker « %(ref)s » introuvable localement.") % {'ref': ref},
            status_code=404,
        )
    if dst != 200:
        raise DockerModuleError(
            _extraire_message_erreur(ddata, _("Impossible de supprimer l'image Docker.")),
            status_code=502,
        )


def inspecter_image_locale(image_ref: str) -> dict:
    """Inspecte une image Docker présente localement (soumise à liste blanche en prod)."""
    ref = verifier_registre_autorise(image_ref, require_allowlist=False)

    if _utilise_agent():
        st, data = _agent_request(
            'POST',
            '/v1/images/inspect',
            body={
                'image_ref': ref,
                'extra_registries': list(registres_autorises_supplementaires()),
            },
            timeout=5,
        )
        if st != 200 or not isinstance(data, dict):
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Impossible d'inspecter l'image Docker.")),
                status_code=st if st in (400, 403, 404) else 502,
            )
        meta = _extraire_metadonnees_labels(ref, data.get('labels'), data.get('exposed_ports'))
        meta['image_id'] = data.get('image_id', '')
        meta['size_mb'] = data.get('size_mb', 0)
        if 'user' in data:
            meta['user'] = str(data.get('user') or '').strip()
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
    meta['user'] = str(config.get('User') or '').strip()
    return meta


def _separer_repo_tag(ref: str) -> tuple[str, str]:
    if '@' in ref:
        return ref, ''
    last_slash = ref.rfind('/')
    last_colon = ref.rfind(':')
    if last_colon > last_slash:
        return ref[:last_colon], ref[last_colon + 1:]
    return ref, 'latest'


def _analyser_erreur_pull_docker(st: int, raw: bytes, ref: str) -> tuple[str, int] | None:
    """
    Détecte une erreur dans le flux NDJSON de `POST /images/create`
    (Docker peut renvoyer HTTP 200 avec une ligne finale `{"error": "..."}`).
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
            _("Accès refusé lors du téléchargement de « %(ref)s » (vérifiez que le package GHCR est public).")
            % {'ref': ref},
            403,
        )
    if any(mot in lower for mot in ('manifest unknown', 'not found', 'no such image', 'does not exist')):
        return (
            _("Image ou version introuvable sur le registre pour « %(ref)s ».") % {'ref': ref},
            404,
        )
    return (
        _("Échec du téléchargement de l'image « %(ref)s » : %(err)s") % {'ref': ref, 'err': brut},
        502,
    )


def telecharger_image(image_ref: str) -> dict:
    """
    Télécharge une image depuis un registre autorisé (liste blanche obligatoire, ex. GHCR)
    puis renvoie ses métadonnées OCI.
    """
    ref = verifier_registre_autorise(image_ref, require_allowlist=True)

    if _utilise_agent():
        st, data = _agent_request(
            'POST',
            '/v1/images/pull',
            body={
                'image_ref': ref,
                'extra_registries': list(registres_autorises_supplementaires()),
            },
            timeout=180,
        )
        if st != 200 or not isinstance(data, dict):
            raise DockerModuleError(
                _extraire_message_erreur(data, _("Impossible de télécharger l'image Docker.")),
                status_code=st if st in (400, 403, 404) else 502,
            )
        meta = _extraire_metadonnees_labels(ref, data.get('labels'), data.get('exposed_ports'))
        meta['image_id'] = data.get('image_id', '')
        meta['size_mb'] = data.get('size_mb', 0)
        if 'user' in data:
            meta['user'] = str(data.get('user') or '').strip()
        return meta

    repo, tag = _separer_repo_tag(ref)
    query = f'fromImage={quote(repo, safe="")}'
    if tag:
        query += f'&tag={quote(tag, safe="")}'
    st, raw = _docker_request('POST', f'/images/create?{query}', timeout=180)
    err = _analyser_erreur_pull_docker(st, raw, ref)
    if err is not None:
        msg, err_code = err
        raise DockerModuleError(msg, status_code=err_code)
    return inspecter_image_locale(ref)


def url_catalogue_modules() -> str:
    """
    Retourne l'URL configurée de `catalog.json` (ou `''` si explicitement désactivée
    par une valeur vide, `none`, `false` ou `0`).
    """
    if hasattr(settings, 'CICADA_MODULE_CATALOG_URL'):
        brut = str(getattr(settings, 'CICADA_MODULE_CATALOG_URL') or '').strip()
    elif 'CICADA_MODULE_CATALOG_URL' in os.environ:
        brut = os.environ.get('CICADA_MODULE_CATALOG_URL', '').strip()
    else:
        return DEFAULT_MODULE_CATALOG_URL

    if not brut or brut.lower() in ('none', 'false', '0', 'off', 'disabled'):
        return ''
    return brut


def _cle_tri_semver(version: str) -> tuple[tuple[int, ...], int, str] | None:
    """Convertit une version `0.3.0` / `v0.3.0-rc1` en tuple comparable."""
    ver = (version or '').strip().lstrip('vV')
    if not ver:
        return None
    ver = ver.split('+', 1)[0]
    base, sep, prerel = ver.partition('-')
    morceaux = base.split('.')
    if not morceaux or not all(p.isdigit() for p in morceaux):
        return None
    nums = tuple(int(p) for p in morceaux)
    # Normalise à au moins 3 composantes (0.3 == 0.3.0)
    if len(nums) < 3:
        nums = nums + (0,) * (3 - len(nums))
    # Une version stable (sans `-rc1`) est plus récente que la pré-version du même numéro
    est_stable = 1 if not sep else 0
    return (nums, est_stable, prerel)


def version_est_plus_recente(candidate: str, installee: str) -> bool:
    """Retourne True si `candidate` est strictement plus récente que `installee`."""
    cle_cand = _cle_tri_semver(candidate)
    cle_inst = _cle_tri_semver(installee)
    if cle_cand is None or cle_inst is None:
        return False
    return cle_cand > cle_inst


def _url_https_sure(valeur: object) -> str:
    raw = str(valeur or '').strip()[:500]
    if not raw:
        return ''
    parsed = urlparse(raw)
    if (parsed.scheme or '').lower() == 'https' and parsed.netloc:
        return raw
    return ''


def _normaliser_entree_catalogue(item: object) -> dict | None:
    """
    Valide et nettoie une entrée de `catalog.json`.
    Exige une référence d'image valide avec domaine public + organisation explicite ;
    le statut `registry_trusted` par rapport aux organisations autorisées sur l'instance
    est évalué dynamiquement à la lecture.
    """
    if not isinstance(item, dict):
        return None
    image_ref = normaliser_reference_registre(str(item.get('image_ref') or ''))
    if not image_ref or not RE_IMAGE_REF.match(image_ref) or '..' in image_ref:
        return None
    registry_prefix = extraire_prefixe_organisation_image(image_ref)
    if not registry_prefix:
        return None

    code = _normaliser_code(str(item.get('code') or ''))
    if not RE_CODE_MODULE.match(code):
        return None

    nom = str(item.get('name') or '').strip()[:100] or code.replace('_', ' ').title()
    version = str(item.get('version') or '0.1.0').strip()[:50] or '0.1.0'
    ui_raw = item.get('ui') if isinstance(item.get('ui'), dict) else {}
    icone = str(ui_raw.get('icon') or 'fi-rr-box').strip()
    if not RE_ICONE.match(icone):
        icone = 'fi-rr-box'
    couleur = str(ui_raw.get('color') or 'primary').strip()
    if couleur not in COULEURS_TUILES_VALIDES:
        couleur = 'primary'

    rt_raw = item.get('runtime') if isinstance(item.get('runtime'), dict) else {}
    try:
        port = int(rt_raw.get('port') or 8080)
        if not (1 <= port <= 65535):
            port = 8080
    except (TypeError, ValueError):
        port = 8080

    access_mode = str(rt_raw.get('access_mode') or 'module').strip().lower()
    if access_mode not in ('module', 'resource'):
        access_mode = 'module'
    database = str(rt_raw.get('database') or '').strip().lower()
    if database not in ('', 'postgres'):
        database = ''
    storage = str(rt_raw.get('storage') or '').strip().lower()
    if storage not in ('', 'volume'):
        storage = ''

    highlights = [
        str(h).strip()[:240]
        for h in (item.get('highlights') or [])
        if isinstance(h, str) and h.strip()
    ][:5]

    arch_raw = item.get('archive') if isinstance(item.get('archive'), dict) else {}
    arch_url = _url_https_sure(arch_raw.get('url'))
    archive = None
    if arch_url:
        size_bytes = arch_raw.get('size_bytes')
        archive = {
            'name': str(arch_raw.get('name') or '').strip()[:150],
            'url': arch_url,
            'sha256_url': _url_https_sure(arch_raw.get('sha256_url')),
            'size_bytes': int(size_bytes) if isinstance(size_bytes, int) and size_bytes >= 0 else None,
        }

    releases: list[dict] = []
    versions_vues: set[str] = set()
    for raw_rel in (item.get('releases') or [])[:20]:
        if not isinstance(raw_rel, dict):
            continue
        rel_ver = str(raw_rel.get('version') or '').strip()[:50]
        rel_ref = normaliser_reference_registre(str(raw_rel.get('image_ref') or ''))
        if not rel_ver or not rel_ref or not RE_IMAGE_REF.match(rel_ref) or '..' in rel_ref:
            continue
        if extraire_prefixe_organisation_image(rel_ref) != registry_prefix:
            continue
        if rel_ver in versions_vues:
            continue
        versions_vues.add(rel_ver)
        rel_size = raw_rel.get('archive_size_bytes')
        releases.append({
            'version': rel_ver,
            'tag': str(raw_rel.get('tag') or f'v{rel_ver}').strip()[:60],
            'published_at': str(raw_rel.get('published_at') or '').strip()[:40] or None,
            'image_ref': rel_ref,
            'release_url': _url_https_sure(raw_rel.get('release_url')),
            'archive_url': _url_https_sure(raw_rel.get('archive_url')),
            'archive_name': str(raw_rel.get('archive_name') or '').strip()[:150],
            'archive_sha256_url': _url_https_sure(raw_rel.get('archive_sha256_url')),
            'archive_size_bytes': int(rel_size) if isinstance(rel_size, int) and rel_size >= 0 else None,
        })

    if not releases:
        releases.append({
            'version': version,
            'tag': str(item.get('tag') or f'v{version}').strip()[:60],
            'published_at': str(item.get('published_at') or '').strip()[:40] or None,
            'image_ref': image_ref,
            'release_url': _url_https_sure(item.get('release_url')),
            'archive_url': archive['url'] if archive else '',
            'archive_name': archive['name'] if archive else '',
            'archive_sha256_url': archive['sha256_url'] if archive else '',
            'archive_size_bytes': archive['size_bytes'] if archive else None,
        })

    return {
        'code': code,
        'name': nom,
        'description': str(item.get('description') or '').strip()[:600],
        'version': version,
        'published_at': str(item.get('published_at') or '').strip()[:40] or None,
        'official': bool(item.get('official', False)),
        'category': str(item.get('category') or 'outils').strip()[:50],
        'category_label': str(item.get('category_label') or '').strip()[:80],
        'maintainer': str(item.get('maintainer') or '').strip()[:120],
        'license': str(item.get('license') or '').strip()[:50],
        'min_cicada_version': str(item.get('min_cicada_version') or '').strip()[:30],
        'highlights': highlights,
        'repository_url': _url_https_sure(item.get('repository_url')),
        'release_url': _url_https_sure(item.get('release_url')),
        'image_ref': image_ref,
        'registry_prefix': registry_prefix,
        'archive': archive,
        'releases': releases,
        'icon': icone,
        'color': couleur,
        'port': port,
        'requires_access': bool(rt_raw.get('requires_access', False)),
        'access_mode': access_mode,
        'database': database,
        'storage': storage,
        'memory': str(rt_raw.get('memory') or '512M').strip()[:20],
        'cpus': str(rt_raw.get('cpus') or '1.0').strip()[:20],
    }


def recuperer_catalogue_modules(*, force_refresh: bool = False) -> dict:
    """
    Récupère, met en cache (10 min) et filtre l'index distant `catalog.json`
    selon la liste blanche `CICADA_ALLOWED_MODULE_REGISTRIES`.
    """
    url = url_catalogue_modules()
    if not url:
        return {
            'enabled': False,
            'catalog_url': '',
            'generated_at': None,
            'categories': [],
            'modules': [],
        }

    parsed = urlparse(url)
    sch = (parsed.scheme or '').lower()
    schemes_ok = ('https', 'http') if getattr(settings, 'DEBUG', False) else ('https',)
    if sch not in schemes_ok or not parsed.netloc:
        raise DockerModuleError(
            _("L'URL du catalogue de modules (CICADA_MODULE_CATALOG_URL) doit utiliser HTTPS."),
            status_code=400,
        )

    empreinte_cfg = hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]
    cle_cache = f'{CATALOG_CACHE_KEY_PREFIX}:{empreinte_cfg}'

    if not force_refresh:
        en_cache = cache.get(cle_cache)
        if isinstance(en_cache, dict):
            return en_cache

    try:
        resp = requests.get(
            url,
            headers={
                'Accept': 'application/json',
                'User-Agent': 'CICADA-ModuleCatalog/1.0',
            },
            timeout=(3, 8),
        )
    except requests.RequestException as exc:
        logger.warning('Catalogue de modules injoignable (%s) : %s', url, exc)
        raise DockerModuleError(
            _("Impossible de joindre le catalogue distant des modules."),
            status_code=503,
        ) from exc

    if resp.status_code != 200:
        logger.warning('Catalogue de modules (%s) statut HTTP %s', url, resp.status_code)
        raise DockerModuleError(
            _("Le catalogue distant des modules a répondu avec une erreur (HTTP %(code)s).")
            % {'code': resp.status_code},
            status_code=503,
        )

    try:
        brut = resp.json()
    except ValueError as exc:
        raise DockerModuleError(
            _("Réponse JSON invalide reçue depuis le catalogue des modules."),
            status_code=502,
        ) from exc

    if not isinstance(brut, dict) or not isinstance(brut.get('modules'), list):
        raise DockerModuleError(
            _("Format du catalogue des modules non reconnu."),
            status_code=502,
        )

    categories = [
        {
            'id': str(cat.get('id')).strip()[:50],
            'label': str(cat.get('label')).strip()[:80],
        }
        for cat in (brut.get('categories') or [])
        if isinstance(cat, dict) and cat.get('id') and cat.get('label')
    ]

    modules: list[dict] = []
    codes_vus: set[str] = set()
    for raw_mod in brut['modules']:
        propre = _normaliser_entree_catalogue(raw_mod)
        if propre is None or propre['code'] in codes_vus:
            continue
        codes_vus.add(propre['code'])
        modules.append(propre)

    resultat = {
        'enabled': True,
        'catalog_url': url,
        'generated_at': str(brut.get('generated_at') or '').strip()[:40] or None,
        'categories': categories,
        'modules': modules,
    }
    cache.set(cle_cache, resultat, timeout=CATALOG_CACHE_TTL_S)
    return resultat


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


def _executer_sql_optionnel(sql: str) -> None:
    """
    Exécute du SQL accessoire : un échec (privilège, objet absent) n'annule pas
    le provisionnement.

    Le bloc `atomic` est indispensable. En autocommit (requête HTTP), PostgreSQL
    refuse un SAVEPOINT hors transaction (« SAVEPOINT can only be used in
    transaction blocks »).
    """
    try:
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(sql)
    except Exception as exc:
        logger.debug("Instruction PostgreSQL optionnelle ignorée : %s", exc)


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
    - un rôle dédié `cicada_mod_<code>` (sans privilège superuser/createdb/createrole,
      borné en nombre de connexions et en délais `statement_timeout` / `lock_timeout`) ;
    - un schéma propre `mod_<code>` détenu par ce rôle (lecture + écriture complètes) ;
    - un accès strictement LECTURE SEULE (`SELECT`) sur les référentiels publics du noyau
      CICADA, `referentiels.{t_espace_protege,cor_ep_og}` et `utilisateurs.bib_organismes` ;
    - révocation explicite de `general` (plans, opérations, budgets), de
      `referentiels.cor_redacteur_site` et d'`utilisateurs.t_roles`.
    """
    safe = _identifiant_pg_module(code)
    role_name = f'cicada_mod_{safe}'
    schema_name = f'mod_{safe}'
    password = _mot_de_passe_pg_module(safe)

    db_cfg = settings.DATABASES.get('default') or {}
    db_name = str(db_cfg.get('NAME') or os.environ.get('POSTGRES_DB', 'cicada'))
    db_host = str(os.environ.get('CICADA_MODULE_DB_HOST') or db_cfg.get('HOST') or 'db')
    db_port = str(os.environ.get('CICADA_MODULE_DB_PORT') or db_cfg.get('PORT') or '5432')

    q_role = connection.ops.quote_name(role_name)
    q_schema = connection.ops.quote_name(schema_name)
    q_db = connection.ops.quote_name(db_name)

    try:
        with connection.cursor() as cur:
            cur.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', [role_name])
            if cur.fetchone():
                cur.execute(
                    f"ALTER ROLE {q_role} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    f"NOINHERIT NOREPLICATION CONNECTION LIMIT {int(MODULE_PG_CONNECTION_LIMIT)} "
                    f"PASSWORD '{password}'"
                )
            else:
                cur.execute(
                    f"CREATE ROLE {q_role} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    f"NOINHERIT NOREPLICATION CONNECTION LIMIT {int(MODULE_PG_CONNECTION_LIMIT)} "
                    f"PASSWORD '{password}'"
                )

            # Rattachement éventuel au rôle de groupe `cicada_modules` (utilisé uniquement
            # par pg_hba.conf `+cicada_modules` sur les bases externes ; NOINHERIT empêche
            # tout héritage de privilèges SQL entre modules).
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'cicada_modules'")
            if cur.fetchone():
                _executer_sql_optionnel(f'GRANT cicada_modules TO {q_role}')

            cur.execute(f'CREATE SCHEMA IF NOT EXISTS {q_schema} AUTHORIZATION {q_role}')
            cur.execute(f'ALTER SCHEMA {q_schema} OWNER TO {q_role}')
            cur.execute(f'GRANT ALL PRIVILEGES ON SCHEMA {q_schema} TO {q_role}')
            cur.execute(f'GRANT CONNECT ON DATABASE {q_db} TO {q_role}')

            # Verrouillage du pseudo-rôle PUBLIC sur `public` (PostgreSQL < 15 / bases externes)
            _executer_sql_optionnel('REVOKE CREATE ON SCHEMA public FROM PUBLIC')

            cur.execute(f'REVOKE CREATE ON SCHEMA public FROM {q_role}')
            cur.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {q_role}')
            cur.execute(f'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {q_role}')
            cur.execute(f'GRANT USAGE ON SCHEMA public TO {q_role}')
            cur.execute(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name = 'spatial_ref_sys'"
            )
            if cur.fetchone():
                cur.execute(f'GRANT SELECT ON TABLE public.spatial_ref_sys TO {q_role}')

            # Révocation explicite des schémas métier/internes (dont `general` : plans, budgets…)
            cur.execute(
                'SELECT schema_name FROM information_schema.schemata WHERE schema_name = ANY(%s)',
                [list(SCHEMAS_INTERDITS_MODULES)],
            )
            forbidden_schemas = [row[0] for row in cur.fetchall()]
            for sch in forbidden_schemas:
                q_sch = connection.ops.quote_name(sch)
                cur.execute(f'REVOKE ALL ON SCHEMA {q_sch} FROM {q_role}')
                cur.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA {q_sch} FROM {q_role}')
                cur.execute(f'REVOKE ALL ON ALL SEQUENCES IN SCHEMA {q_sch} FROM {q_role}')
                cur.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA {q_sch} REVOKE ALL ON TABLES FROM {q_role}')

            # Référentiels publics en lecture seule stricte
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

            # Schéma `referentiels` : révoqué globalement (pas d'accès à `cor_redacteur_site`),
            # seules les tables publiques `t_espace_protege` et `cor_ep_og` reçoivent `SELECT`.
            cur.execute(
                "SELECT 1 FROM information_schema.schemata WHERE schema_name = 'referentiels'"
            )
            if cur.fetchone():
                cur.execute(f'REVOKE ALL ON SCHEMA referentiels FROM {q_role}')
                cur.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA referentiels FROM {q_role}')
                cur.execute(f'REVOKE ALL ON ALL SEQUENCES IN SCHEMA referentiels FROM {q_role}')
                cur.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA referentiels REVOKE ALL ON TABLES FROM {q_role}')
                cur.execute(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'referentiels' AND table_name = ANY(%s)",
                    [list(TABLES_REFERENTIELS_LECTURE_SEULE_MODULES)],
                )
                ref_tables = [row[0] for row in cur.fetchall()]
                if ref_tables:
                    cur.execute(f'GRANT USAGE ON SCHEMA referentiels TO {q_role}')
                    for tbl in ref_tables:
                        q_tbl = connection.ops.quote_name(tbl)
                        cur.execute(f'GRANT SELECT ON TABLE referentiels.{q_tbl} TO {q_role}')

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
            cur.execute(f"ALTER ROLE {q_role} SET statement_timeout TO '{MODULE_PG_STATEMENT_TIMEOUT}'")
            cur.execute(f"ALTER ROLE {q_role} SET lock_timeout TO '{MODULE_PG_LOCK_TIMEOUT}'")
            cur.execute(
                f"ALTER ROLE {q_role} SET idle_in_transaction_session_timeout TO '{MODULE_PG_IDLE_IN_TX_TIMEOUT}'"
            )
            pg_temp_limit = _pg_size_setting('CICADA_MODULE_PG_TEMP_FILE_LIMIT', MODULE_PG_TEMP_FILE_LIMIT)
            pg_work_mem = _pg_size_setting('CICADA_MODULE_PG_WORK_MEM', MODULE_PG_WORK_MEM)
            cur.execute(f"ALTER ROLE {q_role} SET temp_file_limit TO '{pg_temp_limit}'")
            cur.execute(f"ALTER ROLE {q_role} SET work_mem TO '{pg_work_mem}'")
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


def desactiver_role_module_pg(code: str) -> None:
    """
    Verrouille le rôle PostgreSQL `cicada_mod_<code>` (`NOLOGIN`, connexions coupées)
    lors de la désinstallation d'un module, tout en conservant le schéma `mod_<code>`.
    """
    try:
        safe = _identifiant_pg_module(code)
    except DockerModuleError:
        return
    role_name = f'cicada_mod_{safe}'
    q_role = connection.ops.quote_name(role_name)
    try:
        with connection.cursor() as cur:
            cur.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', [role_name])
            if not cur.fetchone():
                return
            cur.execute(f'ALTER ROLE {q_role} WITH NOLOGIN CONNECTION LIMIT 0')
            cur.execute(
                'SELECT pg_terminate_backend(pid) FROM pg_stat_activity '
                'WHERE usename = %s AND pid <> pg_backend_pid()',
                [role_name],
            )
    except Exception as exc:
        logger.warning("Impossible de verrouiller le rôle PostgreSQL %s à la désinstallation : %s", role_name, exc)


def supprimer_schema_module_pg(code: str) -> None:
    """
    Supprime définitivement le schéma PostgreSQL `mod_<code>` (`CASCADE`) ainsi que
    le rôle dédié `cicada_mod_<code>` (après coupure des sessions actives et révocation
    de ses privilèges `DROP OWNED BY`).
    """
    safe = _identifiant_pg_module(code)
    role_name = f'cicada_mod_{safe}'
    schema_name = f'mod_{safe}'
    q_role = connection.ops.quote_name(role_name)
    q_schema = connection.ops.quote_name(schema_name)

    try:
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', [role_name])
                role_existe = bool(cur.fetchone())
                if role_existe:
                    cur.execute(f'ALTER ROLE {q_role} WITH NOLOGIN CONNECTION LIMIT 0')
                    cur.execute(
                        'SELECT pg_terminate_backend(pid) FROM pg_stat_activity '
                        'WHERE usename = %s AND pid <> pg_backend_pid()',
                        [role_name],
                    )
                cur.execute(f'DROP SCHEMA IF EXISTS {q_schema} CASCADE')
                if role_existe:
                    cur.execute(f'DROP OWNED BY {q_role}')
                    cur.execute(f'DROP ROLE IF EXISTS {q_role}')
    except Exception as exc:
        logger.warning("Impossible de supprimer le schéma/rôle PostgreSQL %s : %s", schema_name, exc)
        raise DockerModuleError(
            _("Impossible de supprimer la base de données du module « %(code)s » (%(err)s).")
            % {'code': code, 'err': exc},
            status_code=500,
        ) from exc


def demarrer_conteneur(
    code: str,
    image_ref: str,
    port: int = 8080,
) -> tuple[str, str]:
    """Crée (si besoin) et démarre le conteneur du module sur un réseau interne isolé."""
    norm_code = _normaliser_code(code)
    container_name = nom_conteneur_pour(norm_code)
    meta = inspecter_image_locale(image_ref)

    if not meta.get('has_cicada_labels') or meta.get('code') != norm_code:
        raise DockerModuleError(
            _("Image refusée : le label OCI « org.cicada.module.code » doit correspondre à « %(code)s ».")
            % {'code': norm_code},
            status_code=403,
        )
    if 'user' in meta and not utilisateur_image_est_non_root(meta.get('user')):
        raise DockerModuleError(
            _("Image refusée : le conteneur du module doit s'exécuter sous un utilisateur non-root (USER)."),
            status_code=403,
        )

    needs_db = meta.get('database') == 'postgres'
    db_env: dict[str, str] = {}
    if needs_db:
        db_env = provisionner_schema_module_pg(norm_code)

    core_api_url = os.environ.get('CICADA_INTERNAL_API_URL', 'http://web:8000/api/modules/bridge/').rstrip('/') + '/'
    internal_secret = signer_secret_interne_module(norm_code)
    env_list = [
        f'CICADA_MODULE_CODE={norm_code}',
        f'CICADA_BASE_PATH=/api/modules/proxy/{norm_code}/',
        f'CICADA_CORE_API_URL={core_api_url}',
        f'CICADA_INTERNAL_SECRET={internal_secret}',
        f'PORT={port}',
    ]
    for cle, val in db_env.items():
        env_list.append(f'{cle}={val}')

    if _utilise_agent():
        st, data = _agent_request(
            'POST',
            '/v1/containers/start',
            body={
                'code': norm_code,
                'image_ref': image_ref,
                'env': env_list,
                'memory_mb': meta.get('memory_mb', DEFAULT_MEMORY_MB),
                'cpus': meta.get('cpus', DEFAULT_CPUS),
                'needs_db': needs_db,
                'extra_registries': list(registres_autorises_supplementaires()),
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
    tmpfs_mounts = {
        '/tmp': 'rw,noexec,nosuid,nodev,size=64m',
    }
    if meta.get('storage') != 'volume':
        tmpfs_mounts[MODULE_DATA_TARGET] = 'rw,noexec,nosuid,nodev,size=16m'

    payload: dict = {
        'Image': image_ref,
        'Env': env_list,
        'Labels': {
            'org.cicada.managed': 'true',
            'org.cicada.module.code': norm_code,
        },
        'HostConfig': {
            'Memory': memory_bytes,
            'NanoCpus': nano_cpus,
            'PidsLimit': 256,
            'Privileged': False,
            'ReadonlyRootfs': True,
            'Tmpfs': tmpfs_mounts,
            'CapDrop': ['ALL'],
            'SecurityOpt': ['no-new-privileges:true'],
            'RestartPolicy': {'Name': 'unless-stopped'},
            'LogConfig': LOG_CONFIG_CONTENEUR,
        },
    }
    if meta.get('storage') == 'volume':
        payload['HostConfig']['Mounts'] = [{
            'Type': 'volume',
            'Source': f'{VOLUME_PREFIX}{norm_code}',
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


def taille_schema_module_pg(code: str) -> int:
    """Retourne la taille totale (tables + TOAST + index) en octets du schéma `mod_<code>`."""
    try:
        safe = _identifiant_pg_module(code)
    except DockerModuleError:
        return 0
    schema_name = f'mod_{safe}'
    try:
        with connection.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(SUM(pg_total_relation_size(c.oid)), 0) "
                "FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = %s AND c.relkind IN ('r', 'm')",
                [schema_name],
            )
            row = cur.fetchone()
            return int(row[0] or 0) if row else 0
    except Exception as exc:
        logger.debug("Mesure de taille PostgreSQL indisponible pour %s : %s", schema_name, exc)
        return 0


def taille_volume_module(code: str) -> int | None:
    """Retourne la taille en octets du volume Docker `cicada_mod_data_<code>` (ou None si absent/indisponible)."""
    norm = _normaliser_code(code)
    if not norm or not RE_CODE_MODULE.match(norm):
        return None
    volume_name = f'{VOLUME_PREFIX}{norm}'
    try:
        if _utilise_agent():
            st, data = _agent_request('GET', f'/v1/volumes/{quote(volume_name, safe="")}/usage', timeout=10)
            if st == 200 and isinstance(data, dict):
                size = data.get('size_bytes')
                return int(size) if isinstance(size, (int, float)) and size >= 0 else None
            return None
        st, data = _docker_json('GET', '/system/df?type=volume', timeout=10)
        if st == 200 and isinstance(data, dict):
            for vol in data.get('Volumes') or []:
                if isinstance(vol, dict) and vol.get('Name') == volume_name:
                    usage = vol.get('UsageData') or {}
                    size = usage.get('Size')
                    if isinstance(size, (int, float)) and size >= 0:
                        return int(size)
                    return None
    except DockerModuleError:
        return None
    return None


def mesurer_stockage_module(code: str) -> dict:
    """
    Mesure l'empreinte disque d'un module Docker (schéma PostgreSQL `mod_<code>`
    + volume nommé `cicada_mod_data_<code>`) et compare aux seuils configurés.
    """
    norm = _normaliser_code(code)
    db_bytes = taille_schema_module_pg(norm)
    vol_bytes = taille_volume_module(norm)
    total_bytes = db_bytes + (vol_bytes or 0)
    db_mb = round(db_bytes / (1024 * 1024), 2)
    vol_mb = round(vol_bytes / (1024 * 1024), 2) if vol_bytes is not None else None
    total_mb = round(total_bytes / (1024 * 1024), 2)
    warn_mb = module_storage_warn_mb()
    quota_mb = module_storage_quota_mb()
    return {
        'code': norm,
        'db_size_bytes': db_bytes,
        'db_size_mb': db_mb,
        'volume_size_bytes': vol_bytes,
        'volume_size_mb': vol_mb,
        'total_size_bytes': total_bytes,
        'total_size_mb': total_mb,
        'warn_mb': warn_mb,
        'quota_mb': quota_mb,
        'warn_exceeded': bool(warn_mb > 0 and total_mb >= warn_mb),
        'quota_exceeded': bool(quota_mb > 0 and total_mb >= quota_mb),
    }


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
