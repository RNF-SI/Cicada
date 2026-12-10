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
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter
from django.conf import settings
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db.models import Q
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
    statut_conteneur,
    statuts_conteneurs,
)
from .models import Module, Nomenclature

logger = logging.getLogger('apps')

COOKIE_SESSION_MODULE = 'cicada_mod_session'
DUREE_SESSION_MODULE_S = 3600
SEUIL_RENOUVELLEMENT_SESSION_S = DUREE_SESSION_MODULE_S // 2
SIGNER_SALT = 'cicada-module-proxy-v1'
BRIDGE_SIGNER_SALT = 'cicada-module-bridge-ro-v1'
BRIDGE_API_VERSION = '1'
DUREE_JETON_BRIDGE_S = 300
HEADER_BRIDGE_TOKEN = 'X-Cicada-Bridge-Token'
HEADER_BRIDGE_VERSION = 'X-Cicada-Bridge-Version'
PROXY_STREAM_CHUNK_SIZE = 65536
DEFAULT_MAX_PROXY_UPLOAD_MB = 25
BRIDGE_MAX_LIMIT = 500
REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})
INTERNAL_MODULE_PREFIX = '_cicada'
RE_MODULE_RESOURCE_ID = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,119}$')
MAX_PENDING_MODULE_RESOURCE_REQUESTS = 20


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


def _taille_max_upload_proxy() -> int:
    brut = os.environ.get('CICADA_MODULE_MAX_UPLOAD_MB', '').strip()
    mb = int(brut) if brut.isdigit() and int(brut) >= 1 else DEFAULT_MAX_PROXY_UPLOAD_MB
    return mb * 1024 * 1024


def _generateur_flux_upstream(upstream: requests.Response):
    try:
        for morceau in upstream.iter_content(chunk_size=PROXY_STREAM_CHUNK_SIZE):
            if morceau:
                yield morceau
    finally:
        upstream.close()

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
    'access-control-allow-origin',
    'access-control-allow-credentials',
    'access-control-allow-methods',
    'access-control-allow-headers',
})


def utilisateur_a_acces_module(user, module: Module) -> bool:
    """
    Vérifie côté serveur qu'un utilisateur peut ouvrir un module actif.

    Pour un module externe Docker, la tuile et le conteneur sont accessibles à
    tout utilisateur authentifié actif : lorsque `requires_access=True`, le
    module lit les droits par ressource via `/api/modules/bridge/access/` et
    déclenche les demandes d'accès CICADA directement sur les ressources voulues.
    """
    if not user or not getattr(user, 'is_authenticated', False) or not getattr(user, 'active', False):
        return False
    if not module.is_active:
        return False
    if module.module_type == Module.MODULE_TYPE_DOCKER:
        return True
    if not module.requires_access:
        return True
    if user.is_super_admin():
        return True
    return ValidationRequest.objects.filter(
        requester=user,
        request_type='module_access',
        target_module=module.code,
        status='approved',
    ).exists()


def signer_session_module(user_id: int, module_code: str) -> str:
    signer = TimestampSigner(salt=SIGNER_SALT)
    return signer.sign(f'{user_id}:{module_code}')


def verifier_session_module_detail(valeur: str, module_code: str) -> tuple[Role | None, bool]:
    """
    Vérifie le cookie de session signé et indique s'il convient de le renouveler
    (renouvellement glissant dès la moitié de sa durée de vie écoulée).
    """
    if not valeur:
        return None, False
    signer = TimestampSigner(salt=SIGNER_SALT)
    try:
        brut = signer.unsign(valeur, max_age=DUREE_SESSION_MODULE_S)
    except (BadSignature, SignatureExpired):
        return None, False
    parts = brut.split(':', 1)
    if len(parts) != 2 or parts[1] != module_code or not parts[0].isdigit():
        return None, False
    user = Role.objects.filter(pk=int(parts[0]), active=True).first()
    if not user:
        return None, False
    try:
        signer.unsign(valeur, max_age=SEUIL_RENOUVELLEMENT_SESSION_S)
        doit_renouveler = False
    except SignatureExpired:
        doit_renouveler = True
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


def poser_cookie_session_module(response, user, module: Module) -> None:
    """Pose le cookie HttpOnly de session proxy, borné au chemin de ce module."""
    valeur = signer_session_module(user.pk, module.code)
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

    def _relayer(self, request, code: str, subpath: str = ''):
        premier_segment = subpath.lstrip('/').split('/', 1)[0].lower()
        if premier_segment == INTERNAL_MODULE_PREFIX:
            return Response(
                {'detail': _("Chemin interne réservé au noyau CICADA.")},
                status=status.HTTP_403_FORBIDDEN,
            )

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

        user, renouveler_session = verifier_session_module_detail(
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

        try:
            base_url = adresse_conteneur(module.container_name, module.container_port)
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)

        query_string = request.META.get('QUERY_STRING', '')
        cible = _construire_url_cible(base_url, subpath, query_string)

        entetes_sortants = {
            'X-Cicada-Module-Code': module.code,
            'X-Cicada-Base-Path': f'/api/modules/proxy/{module.code}/',
            'X-Cicada-User-Id': str(user.pk),
            'X-Cicada-User-Name': (user.get_full_name() or user.email)[:150],
            'X-Forwarded-Prefix': f'/api/modules/proxy/{module.code}',
            HEADER_BRIDGE_TOKEN: signer_jeton_bridge_ro(user.pk, module.code),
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
            limite = _taille_max_upload_proxy()
            try:
                content_length = int(request.META.get('CONTENT_LENGTH') or 0)
            except ValueError:
                content_length = 0
            if content_length > limite:
                return Response(
                    {'detail': _("Corps de requête trop volumineux pour le proxy de module.")},
                    status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                )
            corps = request.body
            if len(corps) > limite:
                return Response(
                    {'detail': _("Corps de requête trop volumineux pour le proxy de module.")},
                    status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                )

        try:
            upstream = _PROXY_SESSION.request(
                method=request.method,
                url=cible,
                headers=entetes_sortants,
                data=corps,
                timeout=(3, 30),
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
                try:
                    upstream = _PROXY_SESSION.request(
                        method=request.method,
                        url=_construire_url_cible(nouvelle_base, subpath, query_string),
                        headers=entetes_sortants,
                        data=corps,
                        timeout=(3, 30),
                        allow_redirects=False,
                        stream=True,
                    )
                except requests.RequestException as retry_exc:
                    logger.warning("Proxy module %s injoignable après rafraîchissement : %s", code, retry_exc)
                    return Response(
                        {'detail': _("Le service du module ne répond pas encore. Vérifiez qu'il est démarré.")},
                        status=status.HTTP_502_BAD_GATEWAY,
                    )
            else:
                logger.warning("Proxy module %s injoignable (%s) : %s", code, cible, exc)
                return Response(
                    {'detail': _("Le service du module ne répond pas encore. Vérifiez qu'il est démarré.")},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
        except requests.RequestException as exc:
            logger.warning("Proxy module %s injoignable (%s) : %s", code, cible, exc)
            return Response(
                {'detail': _("Le service du module ne répond pas encore. Vérifiez qu'il est démarré.")},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        reponse = StreamingHttpResponse(
            streaming_content=_generateur_flux_upstream(upstream),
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
        if renouveler_session:
            poser_cookie_session_module(reponse, user, module)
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
                'user': {
                    'id_role': user.pk,
                    'full_name': user.get_full_name() or user.email,
                    'role_level': user.role_level,
                    'id_organisme': user.id_organisme_id,
                    'nom_organisme': user.id_organisme.nom_organisme if user.id_organisme_id else '',
                },
            })

        if resource == 'access':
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
            return _reponse_bridge({
                'read_only': True,
                'bridge_version': BRIDGE_API_VERSION,
                'module_code': module.code,
                'requires_access': bool(module.requires_access),
                'is_super_admin': user.is_super_admin(),
                'has_module_wide_access': has_wide,
                'count': len(items),
                'items': items,
            })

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
