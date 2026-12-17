"""
Proxy inverse authentifié et contrôle d'accès pour les modules Docker.

Règles de sécurité :
- Aucun jeton JWT dans les URL : `POST /api/modules/{id}/launch-session/` pose un
  cookie `HttpOnly` signé (`cicada_mod_session`), borné au chemin
  `/api/modules/proxy/<code>/`, valable 1 h.
- Chaque requête proxy vérifie la signature du cookie, que le compte est toujours
  actif et que l'utilisateur a toujours accès au module (`requires_access`).
- Le proxy filtre les en-têtes hop-by-hop et ne renvoie jamais au navigateur
  d'en-têtes décrivant le compte (`test_entetes_api.py`).
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import tempfile
from time import monotonic as _monotonic, sleep as _sleep
from urllib.parse import quote, unquote, urlparse

import requests
from requests.adapters import HTTPAdapter
from django.conf import settings
from django.core.cache import cache
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.http import StreamingHttpResponse
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.notifications.models import ValidationRequest
from apps.plans.access import scope_by_plan
from apps.plans.models import PlanGestion
from apps.users.models import BibOrganismes, Role, Site

from .docker_modules import (
    DockerModuleError,
    adresse_conteneur,
    invalider_cache_conteneur,
    module_storage_quota_mb,
    signer_secret_interne_module,
    statut_conteneur,
    statuts_conteneurs,
)
from .models import Module, Nomenclature, SiteConfiguration

logger = logging.getLogger('apps')

COOKIE_SESSION_MODULE = 'cicada_mod_session'
DUREE_SESSION_MODULE_S = 3600
SEUIL_RENOUVELLEMENT_SESSION_S = DUREE_SESSION_MODULE_S // 2
SIGNER_SALT = 'cicada-module-proxy-v1'
BRIDGE_SIGNER_SALT = 'cicada-module-bridge-ro-v1'
BOOTSTRAP_SIGNER_SALT = 'cicada-module-bootstrap-v1'
BRIDGE_API_VERSION = '1'
DUREE_JETON_BRIDGE_S = 300
DUREE_TICKET_BOOTSTRAP_S = 30
DUREE_MICRO_CACHE_BRIDGE_ACCESS_S = 5
HEADER_BRIDGE_TOKEN = 'X-Cicada-Bridge-Token'
HEADER_BRIDGE_VERSION = 'X-Cicada-Bridge-Version'
HEADER_INTERNAL_SECRET = 'X-Cicada-Internal-Secret'
HEADER_HOST_ORIGIN = 'X-Cicada-Host-Origin'
HEADER_MAX_UPLOAD_MB = 'X-Cicada-Max-Upload-MB'
PROXY_STREAM_CHUNK_SIZE = 65536
PROXY_UPLOAD_SPOOL_THRESHOLD = 2 * 1024 * 1024
DEFAULT_MAX_PROXY_CONCURRENT_PER_MODULE = 8
DEFAULT_PROXY_SLOT_WAIT_S = 1.5
DEFAULT_MAX_PROXY_STREAM_S = 60
CACHE_PREFIX_PROXY_SLOT = 'cicada_mod_proxy_slot'
CACHE_PREFIX_QUOTA_EXCEEDED = 'cicada_mod_quota_exceeded'
BRIDGE_MAX_LIMIT = 500
REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})
INTERNAL_MODULE_PREFIX = '_cicada'
BOOTSTRAP_SUBPATH = '_cicada_bootstrap'
RE_MODULE_RESOURCE_ID = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,119}$')
RE_MODULE_REFERENTIEL_CODE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$')
MAX_PENDING_MODULE_RESOURCE_REQUESTS = 20


class ModuleOriginConfigError(Exception):
    """Configuration invalide ou manquante de l'origine dédiée des modules Docker."""

    def __init__(self, message: str, status_code: int = status.HTTP_503_SERVICE_UNAVAILABLE):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def normaliser_origine(url_brute: str | None) -> str:
    """Normalise une URL en origine Web canonique `scheme://host[:port]` (RFC 6454)."""
    raw = str(url_brute or '').strip()
    if not raw:
        return ''
    parsed = urlparse(raw)
    scheme = (parsed.scheme or '').lower()
    host = (parsed.hostname or '').lower()
    if scheme not in ('http', 'https') or not host:
        return ''
    try:
        port = parsed.port
    except ValueError:
        return ''
    if ':' in host and not host.startswith('['):
        host = f'[{host}]'
    default_port = 443 if scheme == 'https' else 80
    if port and port != default_port:
        return f'{scheme}://{host}:{port}'
    return f'{scheme}://{host}'


def origine_requete_courante(request) -> str:
    """Retourne l'origine canonique de la requête entrante (en respectant X-Forwarded-Proto)."""
    scheme = 'https' if request.is_secure() else 'http'
    try:
        host = request.get_host()
    except Exception:
        return ''
    return normaliser_origine(f'{scheme}://{host}')


def formater_slug_dns_module(code: str) -> str:
    """Convertit un code de module (`zonages_reglementaires`) en label DNS RFC 1123 (`zonages-reglementaires`)."""
    slug = re.sub(r'[^a-z0-9-]+', '-', (code or '').strip().lower()).strip('-')
    return slug or 'module'


def origine_modules_configuree(module_code: str = '') -> str:
    """
    Retourne l'origine dédiée `CICADA_MODULES_ORIGIN` configurée (ou `''` si absente).
    Supporte aussi bien un sous-domaine unique (`https://modules.<domaine>`) qu'un
    gabarit wildcard par module (`https://{code}.modules.<domaine>`).
    """
    brut = str(getattr(settings, 'CICADA_MODULES_ORIGIN', '') or os.environ.get('CICADA_MODULES_ORIGIN', '')).strip()
    if not brut:
        return ''
    rendu = brut.replace('{code}', formater_slug_dns_module(module_code or 'module'))
    return normaliser_origine(rendu)


def modules_meme_origine_autorises() -> bool:
    """
    Indique si le mode opt-in même-origine (`CICADA_ALLOW_SAME_ORIGIN_MODULES=true`)
    est activé pour les déploiements sans sous-domaine DNS ni second port HTTPS.
    """
    val = getattr(settings, 'CICADA_ALLOW_SAME_ORIGIN_MODULES', None)
    if val is not None:
        return bool(val)
    return os.environ.get('CICADA_ALLOW_SAME_ORIGIN_MODULES', '').strip().lower() in (
        '1', 'true', 'yes', 'on',
    )


def est_mode_meme_origine_modules(module_code: str = '') -> bool:
    """
    Retourne True lorsque les modules sont servis sur la même origine que CICADA :
    - `CICADA_ALLOW_SAME_ORIGIN_MODULES=true` sans `CICADA_MODULES_ORIGIN`, ou
    - `CICADA_ALLOW_SAME_ORIGIN_MODULES=true` avec `CICADA_MODULES_ORIGIN` égal à `SITE_URL`.
    """
    if not modules_meme_origine_autorises():
        return False
    mod_origin = origine_modules_configuree(module_code)
    if not mod_origin:
        return True
    site_origin = normaliser_origine(getattr(settings, 'SITE_URL', ''))
    return bool(site_origin and mod_origin == site_origin)


def origines_hote_cicada_autorisees(
    request=None,
    module_code: str = '',
    session_host_origin: str = '',
) -> list[str]:
    """
    Liste blanche des origines principales CICADA autorisées à encadrer l'iframe
    d'un module (`frame-ancestors`) et à appeler `_cicada_bootstrap` en CORS.
    """
    origines: list[str] = []
    for candidat in (
        getattr(settings, 'SITE_URL', ''),
        *(getattr(settings, 'CORS_ALLOWED_ORIGINS', None) or []),
    ):
        norm = normaliser_origine(candidat)
        if norm and norm not in origines:
            origines.append(norm)

    if getattr(settings, 'DEBUG', False) and request is not None:
        req_curr = origine_requete_courante(request)
        candidats_dev = [normaliser_origine(session_host_origin)]
        candidats_dev.extend(
            normaliser_origine(request.headers.get(header_name))
            for header_name in ('Origin', 'Referer')
        )
        for req_origin in candidats_dev:
            if req_origin:
                hote_req = urlparse(req_origin).hostname or ''
                if (
                    hote_req in ('localhost', '127.0.0.1')
                    and req_origin != req_curr
                    and req_origin not in origines
                ):
                    origines.append(req_origin)
        # En mode dev sans SITE_URL ni origine de session / Origin / Referer (ex. GET iframe
        # direct ou fetch API depuis http://localhost:8000 face au front :4200) :
        if not origines and req_curr:
            parsed_curr = urlparse(req_curr)
            hote_curr = parsed_curr.hostname or ''
            dev_front_port = int(os.environ.get('CICADA_DEV_FRONTEND_PORT', '4200') or '4200')
            if hote_curr in ('localhost', '127.0.0.1') and parsed_curr.port != dev_front_port:
                dev_front = normaliser_origine(f'{parsed_curr.scheme}://{hote_curr}:{dev_front_port}')
                if dev_front and dev_front not in origines:
                    origines.append(dev_front)

    mod_origin = origine_modules_configuree(module_code)
    if mod_origin and not est_mode_meme_origine_modules(module_code):
        origines = [o for o in origines if o != mod_origin]
    return origines


def resoudre_origine_hote_certifiee(
    request=None,
    module_code: str = '',
    session_host_origin: str = '',
) -> str:
    """
    Retourne l'origine parente CICADA certifiée côté serveur (transmise au conteneur
    via `X-Cicada-Host-Origin` pour cibler `postMessage` sans jamais se fier à un paramètre URL).
    """
    autorisees = origines_hote_cicada_autorisees(
        request,
        module_code=module_code,
        session_host_origin=session_host_origin,
    )
    if request is not None and autorisees:
        for header_name in ('Origin', 'Referer'):
            cand = normaliser_origine(request.headers.get(header_name))
            if cand and cand in autorisees:
                return cand
    norm_session = normaliser_origine(session_host_origin)
    if norm_session and norm_session in autorisees:
        return norm_session
    if autorisees:
        return autorisees[0]
    if request is not None:
        return origine_requete_courante(request)
    return ''


def resoudre_origine_modules(request, module_code: str = '') -> str:
    """
    Résout et valide l'origine dédiée sur laquelle charger l'iframe du module :
    - En production (`DEBUG=False`), `CICADA_MODULES_ORIGIN` est obligatoire et doit être
      strictement distincte de l'origine principale de CICADA (`SITE_URL` / `Origin`).
      Supporte optionnellement `{code}` (ex. `https://{code}.modules.cicada.exemple.fr`).
    - En développement (`DEBUG=True`), bascule automatiquement sur l'origine backend
      distincte (ex. `http://localhost:8000` face à `http://localhost:4200`).
    """
    brut_cfg = str(
        getattr(settings, 'CICADA_MODULES_ORIGIN', '') or os.environ.get('CICADA_MODULES_ORIGIN', '')
    ).strip()
    cfg = origine_modules_configuree(module_code)
    if brut_cfg and not cfg:
        raise ModuleOriginConfigError(
            _("La variable CICADA_MODULES_ORIGIN (« %(val)s ») n'est pas une URL valide.")
            % {'val': brut_cfg},
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    site_origin = normaliser_origine(getattr(settings, 'SITE_URL', ''))
    caller_origin = normaliser_origine(request.headers.get('Origin')) if request is not None else ''
    req_curr = origine_requete_courante(request) if request is not None else ''
    meme_origine_ok = modules_meme_origine_autorises()

    if cfg:
        est_meme_origine = (
            (site_origin and cfg == site_origin)
            or (caller_origin and cfg == caller_origin)
            or (req_curr and not caller_origin and not site_origin and cfg == req_curr)
        )
        if est_meme_origine:
            if meme_origine_ok:
                return ''
            raise ModuleOriginConfigError(
                _(
                    "L'origine dédiée des modules (CICADA_MODULES_ORIGIN) doit être distincte "
                    "de l'origine principale de CICADA afin d'isoler la session utilisateur."
                ),
                status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return cfg

    if meme_origine_ok:
        return ''

    if not getattr(settings, 'DEBUG', False):
        raise ModuleOriginConfigError(
            _(
                "L'origine dédiée des modules externes (CICADA_MODULES_ORIGIN, "
                "ex. https://modules.<domaine>) n'est pas configurée sur cette instance."
            ),
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    # Mode développement / tests unitaires (DEBUG=True)
    if request is not None:
        hote_courant = request.get_host().split(':', 1)[0].lower()
        if hote_courant == 'testserver' and not caller_origin:
            return ''

    base_dev = caller_origin or site_origin or req_curr
    parsed = urlparse(base_dev or 'http://localhost:4200')
    scheme = parsed.scheme or 'http'
    host = parsed.hostname or 'localhost'
    caller_port = parsed.port or (443 if scheme == 'https' else 80)
    dev_port = int(os.environ.get('CICADA_DEV_BACKEND_PORT', '8000') or '8000')

    if caller_port != dev_port:
        return normaliser_origine(f'{scheme}://{host}:{dev_port}')
    alt_host = '127.0.0.1' if host == 'localhost' else 'localhost'
    return normaliser_origine(f'{scheme}://{alt_host}:{dev_port}')


def emettre_ticket_bootstrap_module(user_id: int, module_code: str, host_origin: str = '') -> str:
    """
    Émet un ticket signé à usage unique (valable 30 s) permettant de poser le cookie
    `HttpOnly` directement sur l'origine dédiée des modules sans jamais passer de JWT en URL.
    """
    jti = secrets.token_urlsafe(24)
    cache.set(
        f'cicada_mod_boot:{jti}',
        {
            'uid': int(user_id),
            'mod': str(module_code),
            'origin': normaliser_origine(host_origin),
        },
        timeout=DUREE_TICKET_BOOTSTRAP_S,
    )
    signer = TimestampSigner(salt=BOOTSTRAP_SIGNER_SALT)
    return signer.sign(f'{int(user_id)}:{module_code}:{jti}')


def consommer_ticket_bootstrap_module(ticket: str, module_code: str, origin: str = '') -> Role | None:
    """Vérifie et brûle atomiquement un ticket de bootstrap à usage unique."""
    if not ticket:
        return None
    signer = TimestampSigner(salt=BOOTSTRAP_SIGNER_SALT)
    try:
        brut = signer.unsign(ticket, max_age=DUREE_TICKET_BOOTSTRAP_S)
    except (BadSignature, SignatureExpired):
        return None
    parts = brut.split(':', 2)
    if len(parts) != 3 or parts[1] != module_code or not parts[0].isdigit() or not parts[2]:
        return None
    uid = int(parts[0])
    jti = parts[2]
    cache_key = f'cicada_mod_boot:{jti}'
    used_key = f'cicada_mod_boot_used:{jti}'
    if not cache.add(used_key, 1, timeout=DUREE_TICKET_BOOTSTRAP_S):
        return None
    entree = cache.get(cache_key)
    cache.delete(cache_key)
    if not isinstance(entree, dict):
        return None
    if entree.get('uid') != uid or entree.get('mod') != module_code:
        return None
    expected_origin = entree.get('origin') or ''
    norm_origin = normaliser_origine(origin)
    if expected_origin and norm_origin and expected_origin != norm_origin:
        return None
    return Role.objects.filter(pk=uid, active=True).first()


def construire_csp_module(
    request,
    module_code: str = '',
    session_host_origin: str = '',
) -> str:
    """
    Construit la politique Content-Security-Policy appliquée à toutes les réponses
    du proxy de module (autorise WebAssembly et les fonds cartographiques OSM/IGN/CARTO,
    interdit l'exfiltration vers des tiers et restreint l'encadrement à CICADA).
    """
    if est_mode_meme_origine_modules(module_code):
        ancetres_str = "'self'"
    else:
        ancetres = origines_hote_cicada_autorisees(
            request,
            module_code=module_code,
            session_host_origin=session_host_origin,
        )
        ancetres_str = ' '.join(ancetres) if ancetres else "'self'"
    return (
        "default-src 'self'; "
        "script-src 'self' 'wasm-unsafe-eval'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn-uicons.flaticon.com; "
        "font-src 'self' data: https://fonts.gstatic.com https://cdn-uicons.flaticon.com; "
        "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org https://data.geopf.fr https://*.basemaps.cartocdn.com; "
        "connect-src 'self' https://tile.openstreetmap.org https://*.tile.openstreetmap.org https://data.geopf.fr https://*.basemaps.cartocdn.com; "
        "worker-src 'self' blob:; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "form-action 'self'; "
        f"frame-ancestors {ancetres_str}"
    )


def _cles_cache_bridge_access(user_id: int, module_code: str) -> tuple[str, str]:
    return (
        f'cicada_bridge_acc:{module_code}:0:{int(user_id)}',
        f'cicada_bridge_acc:{module_code}:1:{int(user_id)}',
    )


def invalider_cache_bridge_access(user_id: int | None, module_code: str | None) -> None:
    """Invalide instantanément le micro-cache `/bridge/access/` lors d'une demande/validation/révocation."""
    if not user_id or not module_code:
        return
    cache.delete_many(list(_cles_cache_bridge_access(int(user_id), str(module_code))))


@receiver(post_save, sender=ValidationRequest)
@receiver(post_delete, sender=ValidationRequest)
def _purger_micro_cache_bridge_sur_validation(sender, instance: ValidationRequest, **kwargs) -> None:
    if getattr(instance, 'request_type', '') == 'module_access':
        invalider_cache_bridge_access(
            getattr(instance, 'requester_id', None),
            getattr(instance, 'target_module', None),
        )


class ModuleResourceVerificationError(Exception):
    """Erreur lors de la certification serveur-à-serveur d'une ressource de module."""

    def __init__(self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def valider_format_resource_id(resource_id: str) -> str:
    """Valide strictement le format d'un identifiant de ressource externe (anti-traversée)."""
    val = (resource_id or '').strip()
    if not val or '..' in val or not RE_MODULE_RESOURCE_ID.match(val):
        raise ModuleResourceVerificationError(
            _("Identifiant de ressource invalide (caractères autorisés : lettres, chiffres, _, ., :, -)."),
            status.HTTP_400_BAD_REQUEST,
        )
    return val


def verifier_ressource_module(module: Module, resource_id: str, user: Role) -> dict:
    """
    Certifie serveur-à-serveur qu'une ressource existe dans le conteneur du module
    et récupère son libellé officiel via `GET /_cicada/resources/<resource_id>`.

    Empêche l'usurpation de `resource_id` / `resource_label` depuis le navigateur
    (fail-closed : toute indisponibilité ou réponse invalide bloque la demande).
    """
    clean_id = valider_format_resource_id(resource_id)
    if not module.container_name or module.container_status != Module.CONTAINER_STATUS_RUNNING:
        raise ModuleResourceVerificationError(
            _("Le module est arrêté : impossible de vérifier la ressource demandée."),
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    try:
        base_url = adresse_conteneur(module.container_name, module.container_port)
    except DockerModuleError as exc:
        raise ModuleResourceVerificationError(exc.message, exc.status_code) from exc

    chemin = f"/_cicada/resources/{quote(clean_id, safe='')}"
    entetes = {
        'X-Cicada-Module-Code': module.code,
        'X-Cicada-User-Id': str(user.pk),
        'X-Cicada-Internal-Call': '1',
        HEADER_INTERNAL_SECRET: signer_secret_interne_module(module.code),
        'Accept': 'application/json',
    }

    def _appeler(url_base: str) -> requests.Response:
        return _PROXY_SESSION.get(
            f"{url_base.rstrip('/')}{chemin}",
            headers=entetes,
            timeout=(2, 5),
            allow_redirects=False,
        )

    try:
        resp = _appeler(base_url)
    except requests.ConnectionError as exc:
        invalider_cache_conteneur(module.container_name)
        try:
            nouvelle_base = adresse_conteneur(
                module.container_name,
                module.container_port,
                bypass_cache=True,
            )
        except DockerModuleError:
            nouvelle_base = base_url
        if nouvelle_base != base_url:
            try:
                resp = _appeler(nouvelle_base)
            except requests.RequestException as exc2:
                logger.warning('Vérification ressource module %s (%s) en échec: %s', module.code, clean_id, exc2)
                raise ModuleResourceVerificationError(
                    _("Impossible de joindre le module pour vérifier cette ressource."),
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc2
        else:
            logger.warning('Vérification ressource module %s (%s) en échec: %s', module.code, clean_id, exc)
            raise ModuleResourceVerificationError(
                _("Impossible de joindre le module pour vérifier cette ressource."),
                status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
    except requests.RequestException as exc:
        logger.warning('Vérification ressource module %s (%s) en échec: %s', module.code, clean_id, exc)
        raise ModuleResourceVerificationError(
            _("Impossible de joindre le module pour vérifier cette ressource."),
            status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    if resp.status_code == 404:
        raise ModuleResourceVerificationError(
            _("Ressource introuvable dans ce module."),
            status.HTTP_404_NOT_FOUND,
        )
    if resp.status_code in (400, 403):
        detail = ''
        try:
            payload_err = resp.json()
            if isinstance(payload_err, dict):
                detail = str(payload_err.get('detail') or payload_err.get('error') or '').strip()
        except ValueError:
            detail = ''
        raise ModuleResourceVerificationError(
            detail or _("Cette ressource ne peut pas faire l'objet d'une demande d'accès."),
            status.HTTP_400_BAD_REQUEST,
        )
    if resp.status_code != 200:
        raise ModuleResourceVerificationError(
            _("Le module n'a pas pu vérifier la ressource demandée."),
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    try:
        data = resp.json()
    except ValueError as exc:
        raise ModuleResourceVerificationError(
            _("Réponse de vérification de ressource invalide."),
            status.HTTP_502_BAD_GATEWAY,
        ) from exc

    if not isinstance(data, dict):
        raise ModuleResourceVerificationError(
            _("Réponse de vérification de ressource invalide."),
            status.HTTP_502_BAD_GATEWAY,
        )

    if data.get('requestable', True) is False:
        raise ModuleResourceVerificationError(
            _("Cette ressource ne peut pas faire l'objet d'une demande d'accès."),
            status.HTTP_400_BAD_REQUEST,
        )

    label = str(data.get('label') or '').strip()[:255] or clean_id
    return {
        'resource_id': clean_id,
        'label': label,
        'requestable': True,
    }


class ModuleReferentielError(Exception):
    """Erreur lors de la récupération ou du téléchargement d'un référentiel de module Docker."""

    def __init__(self, message: str, status_code: int = status.HTTP_503_SERVICE_UNAVAILABLE):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def valider_code_referentiel_module(ref_code: str) -> str:
    val = (ref_code or '').strip()
    if not val or '..' in val or not RE_MODULE_REFERENTIEL_CODE.match(val):
        raise ModuleReferentielError(
            _("Code de référentiel invalide."),
            status.HTTP_400_BAD_REQUEST,
        )
    return val


def _nettoyer_url_http(raw: str | None) -> str | None:
    val = str(raw or '').strip()[:500]
    if not val:
        return None
    parsed = urlparse(val)
    if (parsed.scheme or '').lower() not in ('http', 'https') or not parsed.netloc:
        return None
    return val


def _nom_fichier_csv_sur(brut: str | None, defaut: str) -> str:
    nom = ''
    if brut:
        match = re.search(r'filename="?([^";\r\n]+)"?', brut)
        if match:
            nom = match.group(1).strip()
    nom = re.sub(r'[^a-zA-Z0-9._-]+', '_', nom).strip('._')
    if not nom:
        nom = re.sub(r'[^a-zA-Z0-9._-]+', '_', defaut).strip('._') or 'referentiel.csv'
    if not nom.lower().endswith('.csv'):
        nom = f'{nom}.csv'
    return nom[:120]


def _appeler_module_interne(
    module: Module,
    chemin: str,
    user: Role,
    *,
    accept: str = 'application/json',
    stream: bool = False,
    timeout: tuple[float, float] = (1.5, 4),
) -> requests.Response:
    """
    Appelle un endpoint interne `/_cicada/...` d'un conteneur de module Docker
    avec en-têtes d'authentification interne et relance unique si l'IP du conteneur a changé.
    """
    if not module.container_name or module.container_status != Module.CONTAINER_STATUS_RUNNING:
        raise ModuleReferentielError(
            _("Le module est arrêté."),
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    try:
        base_url = adresse_conteneur(module.container_name, module.container_port)
    except DockerModuleError as exc:
        raise ModuleReferentielError(exc.message, exc.status_code) from exc

    entetes = {
        'X-Cicada-Module-Code': module.code,
        'X-Cicada-User-Id': str(user.pk),
        'X-Cicada-Internal-Call': '1',
        HEADER_INTERNAL_SECRET: signer_secret_interne_module(module.code),
        'Accept': accept,
    }

    def _appeler(url_base: str) -> requests.Response:
        return _PROXY_SESSION.get(
            f"{url_base.rstrip('/')}{chemin}",
            headers=entetes,
            timeout=timeout,
            allow_redirects=False,
            stream=stream,
        )

    try:
        return _appeler(base_url)
    except requests.ConnectionError as exc:
        invalider_cache_conteneur(module.container_name)
        try:
            nouvelle_base = adresse_conteneur(
                module.container_name,
                module.container_port,
                bypass_cache=True,
            )
        except DockerModuleError:
            nouvelle_base = base_url
        if nouvelle_base != base_url:
            try:
                return _appeler(nouvelle_base)
            except requests.RequestException as exc2:
                raise ModuleReferentielError(
                    _("Impossible de joindre le module."),
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc2
        raise ModuleReferentielError(
            _("Impossible de joindre le module."),
            status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc
    except requests.RequestException as exc:
        raise ModuleReferentielError(
            _("Impossible de joindre le module."),
            status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc


def lister_referentiels_module(module: Module, user: Role) -> list[dict]:
    """
    Interroge `GET /_cicada/referentiels/` sur un module Docker démarré.
    Retourne une liste vide si le module n'expose pas de référentiels (404/405)
    ou est temporairement injoignable, afin de ne jamais bloquer `/referentiels`.
    """
    try:
        resp = _appeler_module_interne(module, '/_cicada/referentiels/', user)
    except ModuleReferentielError as exc:
        logger.debug('Référentiels du module %s indisponibles: %s', module.code, exc.message)
        return []

    if resp.status_code in (404, 405):
        return []
    if resp.status_code != 200:
        logger.warning(
            'Référentiels du module %s : statut HTTP inattendu %s',
            module.code,
            resp.status_code,
        )
        return []

    try:
        payload = resp.json()
    except ValueError:
        logger.warning('Référentiels du module %s : réponse JSON invalide.', module.code)
        return []

    brut = payload.get('referentiels') if isinstance(payload, dict) else payload
    if not isinstance(brut, list):
        return []

    sortie: list[dict] = []
    vus: set[str] = set()
    for item in brut:
        if not isinstance(item, dict):
            continue
        code = str(item.get('code') or '').strip()
        if not code or '..' in code or not RE_MODULE_REFERENTIEL_CODE.match(code) or code in vus:
            continue
        libelle = str(item.get('libelle') or '').strip()[:200]
        if not libelle:
            continue
        version_raw = item.get('version') if isinstance(item.get('version'), dict) else {}
        version_code = str(version_raw.get('code') or code).strip()[:80] or code
        version_libelle = str(version_raw.get('libelle') or version_code).strip()[:120] or version_code
        try:
            nombre = max(0, int(item.get('nombre') or 0))
        except (TypeError, ValueError):
            nombre = 0
        vus.add(code)
        sortie.append({
            'code': code,
            'libelle': libelle,
            'version': {'code': version_code, 'libelle': version_libelle},
            'nombre': nombre,
            'source_url': _nettoyer_url_http(item.get('source_url')),
            'module': {'code': module.code, 'name': module.name},
        })
    return sortie


def lister_referentiels_modules_installes(user: Role) -> list[dict]:
    """
    Agrège les référentiels déclarés par tous les modules Docker installés, actifs
    et démarrés auxquels l'utilisateur connecté a accès.
    """
    modules = Module.objects.filter(
        module_type=Module.MODULE_TYPE_DOCKER,
        is_active=True,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    ).order_by('display_order', 'name')
    referentiels: list[dict] = []
    for mod in modules:
        if not utilisateur_a_acces_module(user, mod):
            continue
        referentiels.extend(lister_referentiels_module(mod, user))
    return referentiels


def ouvrir_flux_referentiel_module_csv(
    module: Module,
    ref_code: str,
    user: Role,
) -> tuple[requests.Response, str]:
    """
    Ouvre le flux CSV (`GET /_cicada/referentiels/<code>/csv/`) d'un référentiel
    exposé par un module Docker démarré.
    """
    clean_code = valider_code_referentiel_module(ref_code)
    chemin = f"/_cicada/referentiels/{quote(clean_code, safe='')}/csv/"
    resp = _appeler_module_interne(
        module,
        chemin,
        user,
        accept='text/csv, */*',
        stream=True,
        timeout=(2, 30),
    )
    if resp.status_code == 404:
        resp.close()
        raise ModuleReferentielError(_("Référentiel inconnu."), status.HTTP_404_NOT_FOUND)
    if resp.status_code != 200:
        resp.close()
        raise ModuleReferentielError(
            _("Le module n'a pas pu fournir ce référentiel."),
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    filename = _nom_fichier_csv_sur(
        resp.headers.get('Content-Disposition'),
        f'{module.code}_{clean_code.lower()}.csv',
    )
    return resp, filename

BRIDGE_NOMENCLATURE_TYPE_ALIASES = {
    'TYPE_SITE': 'Espace naturel',
    'TYPE_EVALUATION': 'Evaluation PG',
    'TYPE_REDACTEUR': 'Rédacteur type',
    'TYPE_DOCUMENT_PLAN': 'Type document plan',
}


def _creer_session_proxy() -> requests.Session:
    session = requests.Session()
    adapter = HTTPAdapter(pool_connections=16, pool_maxsize=32)
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    return session


_PROXY_SESSION = _creer_session_proxy()


def _taille_max_upload_proxy_mo() -> int:
    """
    Taille maximale (en Mo) d'un corps de requête relayé vers un module Docker.

    Suit le paramètre d'instance `SiteConfiguration.taille_max_document_mo`
    (Administration > Paramètres, 20 Mo par défaut, entre 1 et 1024 Mo) afin que
    les modules partagent la même limite que l'instance CICADA. Une surcharge
    explicite via `CICADA_MODULE_MAX_UPLOAD_MB` reste prise en compte si définie.
    """
    brut = os.environ.get('CICADA_MODULE_MAX_UPLOAD_MB', '').strip()
    if brut.isdigit() and int(brut) >= 1:
        return min(int(brut), SiteConfiguration.TAILLE_MAX_DOCUMENT_PLAFOND_MO)
    return SiteConfiguration.get_instance().taille_max_document_mo


def _taille_max_upload_proxy() -> int:
    return _taille_max_upload_proxy_mo() * 1024 * 1024


def _lire_corps_requete_borne(request, limite: int):
    """
    Lit le corps de la requête entrante en flux borné à `limite` octets sans
    passer par `request.body` (ce qui évite à la fois la limite Django par défaut
    `DATA_UPLOAD_MAX_MEMORY_SIZE` de 2,5 Mo et le chargement intégral en RAM des
    fichiers volumineux jusqu'à 1 Go).

    Retourne `None` si la taille dépasse `limite`, `bytes` jusqu'à 2 Mo, ou un
    `SpooledTemporaryFile` positionné au début au-delà.
    """
    raw_request = getattr(request, '_request', request)
    if hasattr(raw_request, '_body'):
        brut = raw_request._body
        return None if len(brut) > limite else brut

    spooled = tempfile.SpooledTemporaryFile(max_size=PROXY_UPLOAD_SPOOL_THRESHOLD)
    total = 0
    try:
        while True:
            morceau = raw_request.read(PROXY_STREAM_CHUNK_SIZE)
            if not morceau:
                break
            total += len(morceau)
            if total > limite:
                spooled.close()
                return None
            spooled.write(morceau)
    except Exception:
        spooled.close()
        raise

    spooled.seek(0)
    if not spooled._rolled:
        contenu = spooled.read()
        spooled.close()
        return contenu
    return spooled


def _max_concurrence_proxy_module() -> int:
    brut = os.environ.get('CICADA_MODULE_MAX_CONCURRENT_REQUESTS', '').strip()
    if brut.isdigit() and int(brut) >= 1:
        return min(int(brut), 64)
    return DEFAULT_MAX_PROXY_CONCURRENT_PER_MODULE


def _duree_max_flux_proxy_s() -> int:
    brut = os.environ.get('CICADA_MODULE_PROXY_MAX_STREAM_S', '').strip()
    if brut.isdigit() and int(brut) >= 5:
        return min(int(brut), 300)
    return DEFAULT_MAX_PROXY_STREAM_S


def module_quota_stockage_depasse(module_code: str) -> bool:
    """Indique si le quota de stockage dur du module est activé et dépassé en cache."""
    if module_storage_quota_mb() <= 0:
        return False
    return bool(cache.get(f'{CACHE_PREFIX_QUOTA_EXCEEDED}:{module_code}', False))


def _delai_attente_slot_proxy_s() -> float:
    brut = os.environ.get('CICADA_MODULE_PROXY_SLOT_WAIT_S', '').strip()
    if brut:
        try:
            return max(0.0, min(float(brut), 10.0))
        except ValueError:
            pass
    return DEFAULT_PROXY_SLOT_WAIT_S


def _acquerir_slot_proxy(module_code: str) -> tuple[str, str] | None:
    """
    Réserve atomiquement un créneau de concurrence pour ce module afin qu'un
    conteneur lent ne puisse jamais saturer tous les workers Gunicorn de CICADA.

    En cas de rafale légitime (chargement SPA de 6+ requêtes parallèles),
    patiente brièvement (`CICADA_MODULE_PROXY_SLOT_WAIT_S`, défaut 1,5 s)
    qu'un créneau se libère avant de renvoyer 503.
    """
    max_slots = _max_concurrence_proxy_module()
    ttl = _duree_max_flux_proxy_s() + 15
    token = secrets.token_urlsafe(12)
    wait_s = _delai_attente_slot_proxy_s()
    deadline = _monotonic() + wait_s if wait_s > 0 else 0.0

    while True:
        for idx in range(max_slots):
            key = f'{CACHE_PREFIX_PROXY_SLOT}:{module_code}:{idx}'
            if cache.add(key, token, timeout=ttl):
                return key, token
        if wait_s <= 0 or _monotonic() >= deadline:
            return None
        _sleep(0.05)


def _liberer_slot_proxy(slot: tuple[str, str] | None) -> None:
    if not slot:
        return
    key, token = slot
    if cache.get(key) == token:
        cache.delete(key)


class _FluxProxyUpstream:
    """Itérateur de streaming proxy qui garantit la fermeture upstream et la libération du slot."""

    def __init__(
        self,
        upstream: requests.Response,
        *,
        deadline: float | None = None,
        on_close=None,
        module_code: str = '',
    ):
        self._upstream = upstream
        self._deadline = deadline
        self._on_close = on_close
        self._module_code = module_code
        self._closed = False
        self._iter = iter(upstream.iter_content(chunk_size=PROXY_STREAM_CHUNK_SIZE))

    def __iter__(self):
        return self

    def __next__(self):
        if self._closed:
            raise StopIteration
        try:
            while True:
                if self._deadline is not None and _monotonic() > self._deadline:
                    logger.warning(
                        "Flux proxy interrompu pour le module %s : durée maximale dépassée.",
                        self._module_code or '?',
                    )
                    self.close()
                    raise StopIteration
                morceau = next(self._iter)
                if morceau:
                    return morceau
        except StopIteration:
            self.close()
            raise
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._upstream.close()
        finally:
            if self._on_close is not None:
                self._on_close()


def _generateur_flux_upstream(
    upstream: requests.Response,
    *,
    deadline: float | None = None,
    on_close=None,
    module_code: str = '',
):
    return _FluxProxyUpstream(
        upstream,
        deadline=deadline,
        on_close=on_close,
        module_code=module_code,
    )

HOP_BY_HOP_HEADERS = frozenset({
    'connection',
    'keep-alive',
    'proxy-authenticate',
    'proxy-authorization',
    'te',
    'trailers',
    'transfer-encoding',
    'upgrade',
    'content-encoding',
    'content-length',
})

FORBIDDEN_RESPONSE_HEADERS = frozenset({
    'set-cookie',
    'x-frame-options',
    'x-user-role',
    'x-user-organisme',
    'x-user-permissions',
    'x-cicada-bridge-token',
    'x-cicada-internal-secret',
    'content-security-policy',
    'content-security-policy-report-only',
    'access-control-allow-origin',
    'access-control-allow-credentials',
    'access-control-allow-methods',
    'access-control-allow-headers',
})


def utilisateur_a_acces_module(user, module: Module) -> bool:
    """
    Vérifie côté serveur qu'un utilisateur peut ouvrir un module actif.

    - Si `requires_access=False` ou super_admin : accès autorisé.
    - Pour un module externe Docker en mode `access_mode='resource'`, le conteneur
      s'ouvre dans l'iframe : la restriction s'applique par ressource via
      `/api/modules/bridge/access/` et `/_cicada/resources/<id>`.
    - Pour un module externe Docker en mode `access_mode='module'` (défaut sécurisé)
      ou un module intégré, le proxy CICADA bloque l'ouverture tant qu'aucune demande
      d'accès globale (`target_resource IS NULL`) n'a été approuvée.
    """
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'active', False):
        return False
    if not module.is_active:
        return False
    if not module.requires_access:
        return True
    if user.is_super_admin():
        return True
    if (
        module.module_type == Module.MODULE_TYPE_DOCKER
        and getattr(module, 'access_mode', Module.ACCESS_MODE_MODULE) == Module.ACCESS_MODE_RESOURCE
    ):
        return True
    return ValidationRequest.objects.filter(
        requester=user,
        request_type='module_access',
        target_module=module.code,
        target_resource__isnull=True,
        status='approved',
    ).exists()


def signer_session_module(user_id: int, module_code: str, host_origin: str = '') -> str:
    signer = TimestampSigner(salt=SIGNER_SALT)
    norm_origin = normaliser_origine(host_origin)
    if norm_origin:
        return signer.sign(f'{user_id}:{module_code}|{norm_origin}')
    return signer.sign(f'{user_id}:{module_code}')


def _decoder_session_module(valeur: str, module_code: str) -> tuple[Role | None, bool, str]:
    """
    Vérifie le cookie de session signé, indique s'il convient de le renouveler
    (renouvellement glissant dès la moitié de sa durée de vie écoulée) et retourne
    l'origine parente CICADA certifiée lors de l'amorçage (`_cicada_bootstrap`).
    """
    if not valeur:
        return None, False, ''
    signer = TimestampSigner(salt=SIGNER_SALT)
    try:
        brut = signer.unsign(valeur, max_age=DUREE_SESSION_MODULE_S)
    except (BadSignature, SignatureExpired):
        return None, False, ''
    charge, _sep, brut_origin = brut.partition('|')
    parts = charge.split(':', 1)
    if len(parts) != 2 or parts[1] != module_code or not parts[0].isdigit():
        return None, False, ''
    user = Role.objects.filter(pk=int(parts[0]), active=True).first()
    if not user:
        return None, False, ''
    try:
        signer.unsign(valeur, max_age=SEUIL_RENOUVELLEMENT_SESSION_S)
        doit_renouveler = False
    except SignatureExpired:
        doit_renouveler = True
    return user, doit_renouveler, normaliser_origine(brut_origin)


def verifier_session_module_detail(valeur: str, module_code: str) -> tuple[Role | None, bool]:
    """
    Vérifie le cookie de session signé et indique s'il convient de le renouveler
    (renouvellement glissant dès la moitié de sa durée de vie écoulée).
    """
    user, doit_renouveler, _host_origin = _decoder_session_module(valeur, module_code)
    return user, doit_renouveler


def verifier_session_module(valeur: str, module_code: str) -> Role | None:
    user, _renouveler = verifier_session_module_detail(valeur, module_code)
    return user


def signer_jeton_bridge_ro(user_id: int, module_code: str) -> str:
    """Émet un jeton éphémère strictement en lecture seule pour le pont noyau CICADA."""
    signer = TimestampSigner(salt=BRIDGE_SIGNER_SALT)
    return signer.sign(f'{user_id}:{module_code}:ro')


def verifier_jeton_bridge_ro(token: str) -> tuple[Role, Module] | tuple[None, None]:
    """Vérifie le jeton lecture seule transmis par un conteneur de module."""
    if not token:
        return None, None
    signer = TimestampSigner(salt=BRIDGE_SIGNER_SALT)
    try:
        brut = signer.unsign(token, max_age=DUREE_JETON_BRIDGE_S)
    except (BadSignature, SignatureExpired):
        return None, None
    parts = brut.split(':')
    if len(parts) != 3 or parts[2] != 'ro' or not parts[0].isdigit():
        return None, None
    user = Role.objects.select_related('id_organisme').filter(pk=int(parts[0]), active=True).first()
    if not user:
        return None, None
    module = Module.objects.filter(
        code=parts[1],
        module_type=Module.MODULE_TYPE_DOCKER,
        is_active=True,
    ).first()
    if not module or not utilisateur_a_acces_module(user, module):
        return None, None
    return user, module


def rafraichir_statut_docker(module: Module, sauvegarder: bool = True) -> str:
    """Lit l'état réel du conteneur Docker sans bloquer si le démon est indisponible."""
    if module.module_type != Module.MODULE_TYPE_DOCKER:
        return module.container_status
    try:
        nouveau = statut_conteneur(module.container_name)
    except DockerModuleError:
        return module.container_status
    if nouveau != module.container_status:
        module.container_status = nouveau
        if sauvegarder:
            module.save(update_fields=['container_status', 'updated_at'])
    return module.container_status


def rafraichir_statuts_docker(modules: list[Module], sauvegarder: bool = True) -> None:
    """
    Rafraîchit en un seul appel Docker (batch) le statut de tous les modules
    Docker passés en paramètre. Sans effet si le démon/agent est indisponible.
    """
    docker_mods = [m for m in modules if m.module_type == Module.MODULE_TYPE_DOCKER and m.container_name]
    if not docker_mods:
        return
    try:
        par_nom = statuts_conteneurs([m.container_name for m in docker_mods])
    except DockerModuleError:
        return
    for mod in docker_mods:
        nouveau = par_nom.get(mod.container_name)
        if nouveau and nouveau != mod.container_status:
            mod.container_status = nouveau
            if sauvegarder:
                mod.save(update_fields=['container_status', 'updated_at'])


def poser_cookie_session_module(response, user, module: Module, host_origin: str = '') -> None:
    """Pose le cookie HttpOnly de session proxy, borné au chemin de ce module."""
    valeur = signer_session_module(user.pk, module.code, host_origin=host_origin)
    response.set_cookie(
        key=COOKIE_SESSION_MODULE,
        value=valeur,
        max_age=DUREE_SESSION_MODULE_S,
        path=f'/api/modules/proxy/{module.code}/',
        httponly=True,
        samesite='Lax',
        secure=bool(getattr(settings, 'SESSION_COOKIE_SECURE', False)),
    )


def _reecrire_location_proxy(location: str, code: str) -> str:
    """Réécrit une redirection relative (`/chemin`) sous le préfixe proxy du module."""
    prefixe = f'/api/modules/proxy/{code}'
    if location.startswith('/') and not location.startswith('//') and not location.startswith(f'{prefixe}/') and location != prefixe:
        return f'{prefixe}{location}'
    return location


def _valider_et_normaliser_subpath(subpath: str) -> tuple[str, str] | tuple[None, None]:
    """
    Valide et normalise `subpath` contre toute traversée de chemin (`.`, `..`,
    encodage `%2e`, double encodage, `\\`, octet nul) afin d'empêcher tout
    contournement du blocage de `/_cicada/`.
    Retourne `(subpath_propre, premier_segment_minuscule)` ou `(None, None)`.
    """
    brut = subpath or ''
    if '\x00' in brut or '\\' in brut:
        return None, None
    decode = unquote(brut)
    if '\x00' in decode or '\\' in decode:
        return None, None
    segments = [s for s in decode.split('/') if s != '']
    if any(seg in ('.', '..') for seg in segments):
        return None, None
    decode2 = unquote(decode)
    if '\x00' in decode2 or '\\' in decode2:
        return None, None
    if any(seg in ('.', '..') for seg in decode2.split('/') if seg != ''):
        return None, None
    premier = segments[0].lower() if segments else ''
    return brut.lstrip('/'), premier


def _construire_url_cible(base_url: str, subpath: str, query_string: str) -> str:
    cible = f"{base_url.rstrip('/')}/{subpath.lstrip('/')}"
    if query_string:
        cible = f'{cible}?{query_string}'
    return cible


def _parser_ids_csv(brut: str | None) -> list[int]:
    if not brut:
        return []
    ids: list[int] = []
    for morceau in brut.split(','):
        val = morceau.strip()
        if val.isdigit():
            ids.append(int(val))
    return ids


def _parser_pagination_bridge(request) -> tuple[int | None, int]:
    """Lit `limit` (optionnel, 1..500) et `offset` (>= 0) pour le pont lecture seule."""
    limit_raw = (request.query_params.get('limit') or '').strip()
    offset_raw = (request.query_params.get('offset') or '').strip()
    limit: int | None = None
    if limit_raw.isdigit() and int(limit_raw) >= 1:
        limit = min(int(limit_raw), BRIDGE_MAX_LIMIT)
    offset = int(offset_raw) if offset_raw.isdigit() else 0
    return limit, offset


def _reponse_bridge(payload: dict) -> Response:
    resp = Response(payload)
    resp[HEADER_BRIDGE_VERSION] = BRIDGE_API_VERSION
    return resp


class ModuleProxyView(APIView):
    """
    Proxy inverse authentifié vers un conteneur de module Docker.

    Monte `/api/modules/proxy/<code>/` et `/api/modules/proxy/<code>/<subpath>`.
    L'authentification se fait par le cookie `HttpOnly` signé posé par
    `POST /api/modules/{id}/launch-session/` (jamais de JWT dans l'URL).
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    def _verifier_hote_dedie(self, request, code: str = '') -> Response | None:
        """
        Impose que le proxy de module ne réponde que sur `CICADA_MODULES_ORIGIN`
        (y compris le sous-domaine spécifique `{code}.modules.<domaine>` lorsqu'un
        gabarit wildcard est configuré), sauf lorsque le mode opt-in même-origine
        (`CICADA_ALLOW_SAME_ORIGIN_MODULES=true`) est activé.
        """
        cfg_origin = origine_modules_configuree(code)
        if est_mode_meme_origine_modules(code):
            if cfg_origin:
                courante = origine_requete_courante(request)
                if courante and courante != cfg_origin:
                    return Response(
                        {'detail': _("Les modules externes ne peuvent être servis que sur l'origine configurée.")},
                        status=421,
                    )
            return None
        if not getattr(settings, 'DEBUG', False) and not cfg_origin:
            return Response(
                {'detail': _("L'origine dédiée des modules (CICADA_MODULES_ORIGIN) n'est pas configurée.")},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if cfg_origin:
            courante = origine_requete_courante(request)
            if courante != cfg_origin:
                return Response(
                    {'detail': _("Les modules externes ne peuvent être servis que sur leur origine dédiée.")},
                    status=421,
                )
        return None

    def _appliquer_cors_bootstrap(self, response: Response, origin: str) -> Response:
        response['Access-Control-Allow-Origin'] = origin
        response['Access-Control-Allow-Credentials'] = 'true'
        response['Vary'] = 'Origin'
        return response

    def _gerer_bootstrap_session(self, request, code: str) -> Response:
        """
        Échange un ticket éphémère à usage unique contre le cookie `HttpOnly`
        *host-only* sur l'origine dédiée des modules (`POST .../_cicada_bootstrap/`).
        """
        err_hote = self._verifier_hote_dedie(request, code)
        if err_hote is not None:
            return err_hote

        req_origin = normaliser_origine(request.headers.get('Origin'))
        origines_ok = origines_hote_cicada_autorisees(request, module_code=code)
        if not req_origin or req_origin not in origines_ok:
            return Response(
                {'detail': _("Origine d'amorçage de session module non autorisée.")},
                status=status.HTTP_403_FORBIDDEN,
            )

        if request.method == 'OPTIONS':
            resp = Response(status=status.HTTP_204_NO_CONTENT)
            self._appliquer_cors_bootstrap(resp, req_origin)
            resp['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
            resp['Access-Control-Allow-Headers'] = 'Content-Type'
            resp['Access-Control-Max-Age'] = '600'
            return resp

        if request.method != 'POST':
            resp = Response(
                {'detail': _("Méthode non autorisée sur le point d'amorçage de session.")},
                status=status.HTTP_405_METHOD_NOT_ALLOWED,
            )
            return self._appliquer_cors_bootstrap(resp, req_origin)

        module = Module.objects.filter(
            code=code,
            module_type=Module.MODULE_TYPE_DOCKER,
            is_active=True,
        ).first()
        if not module:
            resp = Response({'detail': _("Module introuvable ou inactif.")}, status=status.HTTP_404_NOT_FOUND)
            return self._appliquer_cors_bootstrap(resp, req_origin)

        ticket = ''
        if isinstance(getattr(request, 'data', None), dict):
            ticket = str(request.data.get('ticket') or '').strip()
        elif request.body:
            try:
                charge = json.loads(request.body.decode('utf-8'))
                if isinstance(charge, dict):
                    ticket = str(charge.get('ticket') or '').strip()
            except (UnicodeDecodeError, ValueError):
                ticket = ''

        user = consommer_ticket_bootstrap_module(ticket, code, origin=req_origin)
        if not user or not utilisateur_a_acces_module(user, module):
            resp = Response(
                {'detail': _("Ticket d'amorçage de session invalide, expiré ou déjà utilisé.")},
                status=status.HTTP_401_UNAUTHORIZED,
            )
            return self._appliquer_cors_bootstrap(resp, req_origin)

        resp = Response(status=status.HTTP_204_NO_CONTENT)
        poser_cookie_session_module(resp, user, module, host_origin=req_origin)
        return self._appliquer_cors_bootstrap(resp, req_origin)

    def _verifier_csrf_proxy(self, request, code: str = '') -> Response | None:
        """
        Protège les requêtes mutatives (`POST`, `PUT`, `PATCH`, `DELETE`) authentifiées
        par le cookie `cicada_mod_session` contre toute attaque CSRF inter-sites ou depuis
        un sous-domaine voisin.
        """
        if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
            return None

        sec_fetch_site = (request.headers.get('Sec-Fetch-Site') or '').strip().lower()
        if sec_fetch_site and sec_fetch_site not in ('same-origin', 'none'):
            return Response(
                {'detail': _("Requête mutative inter-origines refusée par la protection CSRF du proxy.")},
                status=status.HTTP_403_FORBIDDEN,
            )

        attendues: list[str] = []
        cfg_mod = origine_modules_configuree(code)
        if cfg_mod:
            attendues.append(cfg_mod)
        elif est_mode_meme_origine_modules(code):
            for cand in (
                getattr(settings, 'SITE_URL', ''),
                *(getattr(settings, 'CORS_ALLOWED_ORIGINS', None) or []),
            ):
                norm = normaliser_origine(cand)
                if norm and norm not in attendues:
                    attendues.append(norm)
            courante = origine_requete_courante(request)
            if courante and courante not in attendues:
                attendues.append(courante)
        else:
            courante = origine_requete_courante(request)
            if courante:
                attendues.append(courante)

        source = normaliser_origine(request.headers.get('Origin')) or normaliser_origine(
            request.headers.get('Referer')
        )
        if source:
            if source not in attendues:
                return Response(
                    {'detail': _("Origine de requête invalide pour ce module.")},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return None

        hote_courant = request.get_host().split(':', 1)[0].lower()
        if getattr(settings, 'DEBUG', False) and hote_courant == 'testserver':
            return None

        return Response(
            {'detail': _("En-tête Origin ou Referer requis pour les opérations d'écriture du module.")},
            status=status.HTTP_403_FORBIDDEN,
        )

    def _relayer(self, request, code: str, subpath: str = ''):
        subpath_propre, premier_segment = _valider_et_normaliser_subpath(subpath)
        if subpath_propre is None:
            return Response(
                {'detail': _("Chemin de requête invalide pour le proxy de module.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if premier_segment == BOOTSTRAP_SUBPATH:
            return self._gerer_bootstrap_session(request, code)
        if premier_segment == INTERNAL_MODULE_PREFIX:
            return Response(
                {'detail': _("Chemin interne réservé au noyau CICADA.")},
                status=status.HTTP_403_FORBIDDEN,
            )

        err_hote = self._verifier_hote_dedie(request, code)
        if err_hote is not None:
            return err_hote

        err_csrf = self._verifier_csrf_proxy(request, code)
        if err_csrf is not None:
            return err_csrf

        module = Module.objects.filter(
            code=code,
            module_type=Module.MODULE_TYPE_DOCKER,
            is_active=True,
        ).first()
        if not module:
            return Response(
                {'detail': _("Module introuvable ou inactif.")},
                status=status.HTTP_404_NOT_FOUND,
            )

        user, renouveler_session, session_host_origin = _decoder_session_module(
            request.COOKIES.get(COOKIE_SESSION_MODULE, ''),
            code,
        )
        if not user:
            return Response(
                {'detail': _("Session de module expirée ou absente. Rechargez le module depuis CICADA.")},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not utilisateur_a_acces_module(user, module):
            return Response(
                {'detail': _("Vous n'avez pas accès à ce module.")},
                status=status.HTTP_403_FORBIDDEN,
            )

        if request.method in ('POST', 'PUT', 'PATCH') and module_quota_stockage_depasse(code):
            return Response(
                {
                    'detail': _(
                        "Le quota de stockage de ce module est atteint : les écritures sont "
                        "temporairement suspendues. Contactez l'administrateur d'instance."
                    )
                },
                status=status.HTTP_507_INSUFFICIENT_STORAGE,
            )

        # Permet à AuditMiddleware de journaliser l'auteur réel des écritures proxy.
        request.user = user
        if hasattr(request, '_request'):
            request._request.user = user

        try:
            base_url = adresse_conteneur(module.container_name, module.container_port)
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)

        query_string = request.META.get('QUERY_STRING', '')
        cible = _construire_url_cible(base_url, subpath_propre, query_string)

        limite_mo = _taille_max_upload_proxy_mo()
        entetes_sortants = {
            'X-Cicada-Module-Code': module.code,
            'X-Cicada-Base-Path': f'/api/modules/proxy/{module.code}/',
            'X-Cicada-User-Id': str(user.pk),
            'X-Cicada-User-Name': (user.get_full_name() or user.email)[:150],
            'X-Forwarded-Prefix': f'/api/modules/proxy/{module.code}',
            HEADER_BRIDGE_TOKEN: signer_jeton_bridge_ro(user.pk, module.code),
            HEADER_INTERNAL_SECRET: signer_secret_interne_module(module.code),
            HEADER_HOST_ORIGIN: resoudre_origine_hote_certifiee(
                request,
                module_code=module.code,
                session_host_origin=session_host_origin,
            ),
            HEADER_MAX_UPLOAD_MB: str(limite_mo),
        }
        for meta_key, header_name in (
            ('CONTENT_TYPE', 'Content-Type'),
            ('HTTP_ACCEPT', 'Accept'),
            ('HTTP_ACCEPT_LANGUAGE', 'Accept-Language'),
            ('HTTP_IF_NONE_MATCH', 'If-None-Match'),
            ('HTTP_IF_MODIFIED_SINCE', 'If-Modified-Since'),
            ('HTTP_RANGE', 'Range'),
        ):
            val = request.META.get(meta_key)
            if val:
                entetes_sortants[header_name] = val

        corps = None
        if request.method in ('POST', 'PUT', 'PATCH'):
            limite = limite_mo * 1024 * 1024
            try:
                content_length = int(request.META.get('CONTENT_LENGTH') or 0)
            except ValueError:
                content_length = 0
            if content_length > limite:
                return Response(
                    {
                        'detail': _(
                            "Corps de requête trop volumineux pour le proxy de module (maximum %(limite)s Mo)."
                        ) % {'limite': limite_mo}
                    },
                    status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                )
            corps = _lire_corps_requete_borne(request, limite)
            if corps is None:
                return Response(
                    {
                        'detail': _(
                            "Corps de requête trop volumineux pour le proxy de module (maximum %(limite)s Mo)."
                        ) % {'limite': limite_mo}
                    },
                    status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                )

        def _fermer_corps():
            if corps is not None and hasattr(corps, 'close'):
                try:
                    corps.close()
                except Exception:
                    pass

        slot = _acquerir_slot_proxy(code)
        if slot is None:
            _fermer_corps()
            resp_busy = Response(
                {'detail': _("Ce module est temporairement saturé. Réessayez dans quelques instants.")},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
            resp_busy['Retry-After'] = '2'
            return resp_busy

        slot_libere = False

        def _relacher_slot():
            nonlocal slot_libere
            if not slot_libere:
                slot_libere = True
                _liberer_slot_proxy(slot)

        delai_lecture = max(3, int(getattr(settings, 'CICADA_MODULE_PROXY_TIMEOUT_S', 15)))
        deadline_flux = _monotonic() + _duree_max_flux_proxy_s()
        try:
            try:
                upstream = _PROXY_SESSION.request(
                    method=request.method,
                    url=cible,
                    headers=entetes_sortants,
                    data=corps,
                    timeout=(3, delai_lecture),
                    allow_redirects=False,
                    stream=True,
                )
            except requests.ConnectionError as exc:
                # Si l'adresse en cache est périmée (conteneur redémarré sur une nouvelle IP),
                # on invalide le cache et on retente une fois avec l'adresse fraîche.
                invalider_cache_conteneur(module.container_name)
                try:
                    nouvelle_base = adresse_conteneur(
                        module.container_name,
                        module.container_port,
                        bypass_cache=True,
                    )
                except DockerModuleError:
                    nouvelle_base = base_url
                if nouvelle_base != base_url:
                    if corps is not None and hasattr(corps, 'seek'):
                        corps.seek(0)
                    try:
                        upstream = _PROXY_SESSION.request(
                            method=request.method,
                            url=_construire_url_cible(nouvelle_base, subpath_propre, query_string),
                            headers=entetes_sortants,
                            data=corps,
                            timeout=(3, delai_lecture),
                            allow_redirects=False,
                            stream=True,
                        )
                    except requests.RequestException as retry_exc:
                        _relacher_slot()
                        logger.warning("Proxy module %s injoignable après rafraîchissement : %s", code, retry_exc)
                        return Response(
                            {'detail': _("Le service du module ne répond pas encore. Vérifiez qu'il est démarré.")},
                            status=status.HTTP_502_BAD_GATEWAY,
                        )
                else:
                    _relacher_slot()
                    logger.warning("Proxy module %s injoignable (%s) : %s", code, cible, exc)
                    return Response(
                        {'detail': _("Le service du module ne répond pas encore. Vérifiez qu'il est démarré.")},
                        status=status.HTTP_502_BAD_GATEWAY,
                    )
            except requests.RequestException as exc:
                _relacher_slot()
                logger.warning("Proxy module %s injoignable (%s) : %s", code, cible, exc)
                return Response(
                    {'detail': _("Le service du module ne répond pas encore. Vérifiez qu'il est démarré.")},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
        finally:
            _fermer_corps()

        reponse = StreamingHttpResponse(
            streaming_content=_generateur_flux_upstream(
                upstream,
                deadline=deadline_flux,
                on_close=_relacher_slot,
                module_code=code,
            ),
            status=upstream.status_code,
            content_type=upstream.headers.get('Content-Type', 'text/html; charset=utf-8'),
        )
        for cle, valeur in upstream.headers.items():
            cle_min = cle.lower()
            if cle_min in HOP_BY_HOP_HEADERS or cle_min in FORBIDDEN_RESPONSE_HEADERS or cle_min == 'content-type':
                continue
            if cle_min == 'location' and upstream.status_code in REDIRECT_STATUS_CODES:
                valeur = _reecrire_location_proxy(valeur, code)
            reponse[cle] = valeur
        reponse['Content-Security-Policy'] = construire_csp_module(
            request,
            module_code=code,
            session_host_origin=session_host_origin,
        )
        if renouveler_session:
            poser_cookie_session_module(reponse, user, module, host_origin=session_host_origin)
        return reponse

    @extend_schema(
        tags=['modules'],
        summary='Relayer une requête GET vers un module Docker',
        parameters=[
            OpenApiParameter('code', OpenApiTypes.STR, OpenApiParameter.PATH),
            OpenApiParameter('subpath', OpenApiTypes.STR, OpenApiParameter.PATH, required=False),
        ],
        request=None,
        responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description='Réponse du conteneur du module')},
    )
    def get(self, request, code: str, subpath: str = ''):
        return self._relayer(request, code, subpath)

    @extend_schema(
        tags=['modules'],
        summary='Relayer une requête POST vers un module Docker',
        parameters=[
            OpenApiParameter('code', OpenApiTypes.STR, OpenApiParameter.PATH),
            OpenApiParameter('subpath', OpenApiTypes.STR, OpenApiParameter.PATH, required=False),
        ],
        request=OpenApiTypes.BINARY,
        responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description='Réponse du conteneur du module')},
    )
    def post(self, request, code: str, subpath: str = ''):
        return self._relayer(request, code, subpath)

    @extend_schema(
        tags=['modules'],
        summary='Relayer une requête PUT vers un module Docker',
        parameters=[
            OpenApiParameter('code', OpenApiTypes.STR, OpenApiParameter.PATH),
            OpenApiParameter('subpath', OpenApiTypes.STR, OpenApiParameter.PATH, required=False),
        ],
        request=OpenApiTypes.BINARY,
        responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description='Réponse du conteneur du module')},
    )
    def put(self, request, code: str, subpath: str = ''):
        return self._relayer(request, code, subpath)

    @extend_schema(
        tags=['modules'],
        summary='Relayer une requête PATCH vers un module Docker',
        parameters=[
            OpenApiParameter('code', OpenApiTypes.STR, OpenApiParameter.PATH),
            OpenApiParameter('subpath', OpenApiTypes.STR, OpenApiParameter.PATH, required=False),
        ],
        request=OpenApiTypes.BINARY,
        responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description='Réponse du conteneur du module')},
    )
    def patch(self, request, code: str, subpath: str = ''):
        return self._relayer(request, code, subpath)

    @extend_schema(
        tags=['modules'],
        summary='Relayer une requête DELETE vers un module Docker',
        parameters=[
            OpenApiParameter('code', OpenApiTypes.STR, OpenApiParameter.PATH),
            OpenApiParameter('subpath', OpenApiTypes.STR, OpenApiParameter.PATH, required=False),
        ],
        request=None,
        responses={200: OpenApiResponse(response=OpenApiTypes.BINARY, description='Réponse du conteneur du module')},
    )
    def delete(self, request, code: str, subpath: str = ''):
        return self._relayer(request, code, subpath)

    def options(self, request, code: str, subpath: str = ''):
        subpath_propre, premier_segment = _valider_et_normaliser_subpath(subpath)
        if subpath_propre is None:
            return Response(
                {'detail': _("Chemin de requête invalide pour le proxy de module.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if premier_segment == BOOTSTRAP_SUBPATH:
            return self._gerer_bootstrap_session(request, code)
        return self._relayer(request, code, subpath_propre)


class ModuleCoreBridgeView(APIView):
    """
    Pont de lecture seule du noyau CICADA destiné aux modules Docker externes.

    Invariants de sécurité :
    - Strictement en lecture seule (`GET` / `HEAD` uniquement) : un module ne peut
      jamais créer, modifier ou supprimer de données du noyau CICADA.
    - Authentifié par un jeton signé éphémère (`X-Cicada-Bridge-Token`, 5 min),
      généré par `ModuleProxyView` sur le réseau interne Docker.
    - Applique le périmètre de droits réel de l'utilisateur connecté
      (`accessible_site_ids()`, `scope_by_plan()`), sans exposer de secrets ni de
      données sensibles.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ['get', 'head']

    @extend_schema(
        tags=['modules'],
        summary='Lire une ressource noyau CICADA en lecture seule depuis un module Docker',
        parameters=[
            OpenApiParameter('resource', OpenApiTypes.STR, OpenApiParameter.PATH),
        ],
        request=None,
        responses={200: OpenApiResponse(response=OpenApiTypes.OBJECT)},
    )
    def get(self, request, resource: str):
        token = request.headers.get(HEADER_BRIDGE_TOKEN, '')
        user, module = verifier_jeton_bridge_ro(token)
        if not user or not module:
            return Response(
                {'detail': _("Jeton de pont lecture seule invalide ou expiré.")},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if resource == 'me':
            return _reponse_bridge({
                'read_only': True,
                'bridge_version': BRIDGE_API_VERSION,
                'module_code': module.code,
                'max_upload_mb': _taille_max_upload_proxy_mo(),
                'user': {
                    'id_role': user.pk,
                    'full_name': user.get_full_name() or user.email,
                    'role_level': user.role_level,
                    'id_organisme': user.id_organisme_id,
                    'nom_organisme': user.id_organisme.nom_organisme if user.id_organisme_id else '',
                },
            })

        if resource == 'access':
            cache_key = f'cicada_bridge_acc:{module.code}:{int(bool(module.requires_access))}:{user.pk}'
            cached_payload = cache.get(cache_key)
            if isinstance(cached_payload, dict):
                return _reponse_bridge(cached_payload)

            reqs = list(
                ValidationRequest.objects.filter(
                    requester=user,
                    request_type='module_access',
                    target_module=module.code,
                ).order_by('-created_at')
            )
            has_wide = (
                not module.requires_access
                or user.is_super_admin()
                or any(r.target_resource is None and r.status == 'approved' for r in reqs)
            )
            items = [
                {
                    'id': r.id,
                    'resource_id': r.target_resource or '',
                    'resource_label': (r.requested_data or {}).get('resource_label', ''),
                    'status': r.status,
                    'justification': r.justification or '',
                    'comment': r.validation_comment or '',
                    'created_at': r.created_at.isoformat(),
                    'validated_at': r.validated_at.isoformat() if r.validated_at else None,
                }
                for r in reqs
            ]
            payload_access = {
                'read_only': True,
                'bridge_version': BRIDGE_API_VERSION,
                'module_code': module.code,
                'requires_access': bool(module.requires_access),
                'access_mode': getattr(module, 'access_mode', Module.ACCESS_MODE_MODULE),
                'is_super_admin': user.is_super_admin(),
                'has_module_wide_access': has_wide,
                'count': len(items),
                'items': items,
            }
            cache.set(cache_key, payload_access, timeout=DUREE_MICRO_CACHE_BRIDGE_ACCESS_S)
            return _reponse_bridge(payload_access)

        limit, offset = _parser_pagination_bridge(request)

        if resource == 'sites':
            qs = (
                Site.objects.filter(active=True)
                .select_related('id_type_site')
                .prefetch_related('corogsite_set__uuid_og')
                .order_by('nom_site')
            )
            allowed_ids = user.accessible_site_ids()
            if allowed_ids is not None:
                qs = qs.filter(id_site__in=allowed_ids)

            site_ids = _parser_ids_csv(request.query_params.get('id_site'))
            if site_ids:
                qs = qs.filter(id_site__in=site_ids)
            search = (request.query_params.get('search') or '').strip()
            if search:
                qs = qs.filter(
                    Q(nom_site__icontains=search)
                    | Q(id_inpn__icontains=search)
                    | Q(id_local__icontains=search)
                )

            include_geom = request.query_params.get('geom', '1') != '0'
            if not include_geom:
                qs = qs.defer('geom', 'geom_pt')

            total = qs.count() if limit is not None or offset else None
            if limit is not None:
                qs = qs[offset:offset + limit]
            elif offset:
                qs = qs[offset:]

            items = []
            for site in qs:
                orgs = [
                    {
                        'id_organisme': link.uuid_og.id_organisme,
                        'nom_organisme': link.uuid_og.nom_organisme or '',
                        'principal': bool(getattr(link, 'principal', False)),
                    }
                    for link in site.corogsite_set.all()
                    if link.uuid_og_id
                ]
                item = {
                    'id_site': site.id_site,
                    'slug': site.slug,
                    'id_inpn': site.id_inpn or '',
                    'id_local': site.id_local or '',
                    'nom_site': site.nom_site,
                    'type_site': site.id_type_site.label if site.id_type_site_id else '',
                    'surf_off': site.surf_off,
                    'marin': bool(site.marin),
                    'outre_mer': bool(site.outre_mer),
                    'organismes': orgs,
                }
                if include_geom:
                    item['geom'] = json.loads(site.geom.geojson) if site.geom else None
                    item['geom_pt'] = json.loads(site.geom_pt.geojson) if site.geom_pt else None
                items.append(item)
            payload = {'read_only': True, 'count': len(items), 'total': total if total is not None else len(items), 'items': items}
            if limit is not None or offset:
                payload['limit'] = limit
                payload['offset'] = offset
            return _reponse_bridge(payload)

        if resource == 'plans':
            qs = (
                scope_by_plan(PlanGestion.objects.all(), user)
                .prefetch_related('sites')
                .order_by('nom')
            )
            plan_ids = _parser_ids_csv(request.query_params.get('id_pg'))
            if plan_ids:
                qs = qs.filter(id_pg__in=plan_ids)
            site_ids = _parser_ids_csv(request.query_params.get('id_site'))
            if site_ids:
                qs = qs.filter(sites__site_id__in=site_ids).distinct()
            statut_param = (request.query_params.get('statut') or '').strip()
            if statut_param:
                qs = qs.filter(statut=statut_param)
            search = (request.query_params.get('search') or '').strip()
            if search:
                qs = qs.filter(nom__icontains=search)

            total = qs.count() if limit is not None or offset else None
            if limit is not None:
                qs = qs[offset:offset + limit]
            elif offset:
                qs = qs[offset:]

            items = [
                {
                    'id_pg': p.id_pg,
                    'uuid_plan': str(p.uuid_plan),
                    'nom': p.nom,
                    'slug': p.slug,
                    'statut': p.statut,
                    'annee_debut': p.annee_debut,
                    'annee_fin': p.annee_fin,
                    'rang': p.rang,
                    'site_ids': [link.site_id for link in p.sites.all()],
                }
                for p in qs
            ]
            payload = {'read_only': True, 'count': len(items), 'total': total if total is not None else len(items), 'items': items}
            if limit is not None or offset:
                payload['limit'] = limit
                payload['offset'] = offset
            return _reponse_bridge(payload)

        if resource == 'organismes':
            qs = BibOrganismes.objects.select_related('id_type_organisme').order_by('nom_organisme')
            search = (request.query_params.get('search') or '').strip()
            if search:
                qs = qs.filter(
                    Q(nom_organisme__icontains=search) | Q(ville_organisme__icontains=search)
                )

            total = qs.count() if limit is not None or offset else None
            if limit is not None:
                qs = qs[offset:offset + limit]
            elif offset:
                qs = qs[offset:]

            items = [
                {
                    'id_organisme': org.id_organisme,
                    'nom_organisme': org.nom_organisme or '',
                    'ville_organisme': org.ville_organisme or '',
                    'type_organisme': org.id_type_organisme.label if org.id_type_organisme_id else '',
                }
                for org in qs
            ]
            payload = {'read_only': True, 'count': len(items), 'total': total if total is not None else len(items), 'items': items}
            if limit is not None or offset:
                payload['limit'] = limit
                payload['offset'] = offset
            return _reponse_bridge(payload)

        if resource == 'nomenclatures':
            qs = Nomenclature.objects.filter(actif=True).select_related('id_type').order_by('hierarchy', 'label')
            type_param = (request.query_params.get('type') or '').strip()
            if type_param:
                mnemo = BRIDGE_NOMENCLATURE_TYPE_ALIASES.get(type_param, type_param)
                qs = qs.filter(id_type__mnemonique=mnemo)
            prefix = (request.query_params.get('prefix') or '').strip()
            if prefix:
                qs = qs.filter(cd_nomenclature__startswith=prefix)
            search = (request.query_params.get('search') or '').strip()
            if search:
                qs = qs.filter(
                    Q(label__icontains=search)
                    | Q(cd_nomenclature__icontains=search)
                    | Q(mnemonique__icontains=search)
                )

            total = qs.count() if limit is not None or offset else None
            if limit is not None:
                qs = qs[offset:offset + limit]
            elif offset:
                qs = qs[offset:]

            items = [
                {
                    'id_nomenclature': n.id_nomenclature,
                    'cd_nomenclature': n.cd_nomenclature or '',
                    'mnemonique': n.mnemonique or '',
                    'label': n.label or '',
                    'definition': n.definition or '',
                    'hierarchy': n.hierarchy or '',
                    'type_mnemonique': n.id_type.mnemonique if n.id_type_id else '',
                    'type_label': n.id_type.label if n.id_type_id else '',
                }
                for n in qs
            ]
            payload = {'read_only': True, 'count': len(items), 'total': total if total is not None else len(items), 'items': items}
            if limit is not None or offset:
                payload['limit'] = limit
                payload['offset'] = offset
            return _reponse_bridge(payload)

        return Response({'detail': _("Ressource noyau inconnue.")}, status=status.HTTP_404_NOT_FOUND)
