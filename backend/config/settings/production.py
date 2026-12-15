"""
Production settings for CICADA project.
"""

from .base import *
import os

# Vérifier que SECRET_KEY a été définie explicitement (pas la valeur par défaut insécure)
if SECRET_KEY == 'django-insecure-change-me':
    raise ValueError(
        "SECRET_KEY non configurée ! "
        "Définissez la variable d'environnement SECRET_KEY avec une clé secrète unique. "
        "Générez-en une avec : python -c \"import secrets; print(secrets.token_urlsafe(50))\""
    )

# Security settings
DEBUG = False
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', '').split(',') if h.strip()]
if CICADA_MODULES_ORIGIN:
    from urllib.parse import urlparse as _prod_urlparse
    _prod_probe = CICADA_MODULES_ORIGIN.replace('{code}', 'wildcard')
    _prod_mod_host = (_prod_urlparse(_prod_probe).hostname or '').strip()
    if _prod_mod_host and '*' not in ALLOWED_HOSTS:
        if '{code}' in CICADA_MODULES_ORIGIN and _prod_mod_host.startswith('wildcard.'):
            _prod_wildcard = _prod_mod_host[len('wildcard'):]
            if _prod_wildcard and _prod_wildcard not in ALLOWED_HOSTS:
                ALLOWED_HOSTS.append(_prod_wildcard)
        elif _prod_mod_host not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_prod_mod_host)

# Static files - using WhiteNoise or external CDN
STATIC_ROOT = '/app/static/'
MEDIA_ROOT = '/app/media/'

# Security middleware
# Site publié en HTTPS (ENABLE_SSL=true, écrit par l'installateur) : cookies
# sécurisés et HSTS. La redirection vers HTTPS est faite par le proxy d'entrée
# (Apache, Traefik) : la faire ici bouclerait derrière un proxy qui ne transmet
# pas X-Forwarded-Proto, Django voyant alors chaque requête en clair.
_enable_ssl = os.environ.get('ENABLE_SSL', 'false').lower() == 'true'
SECURE_SSL_REDIRECT = False
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
SECURE_HSTS_SECONDS = 31536000 if _enable_ssl else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = _enable_ssl
SECURE_HSTS_PRELOAD = _enable_ssl
SECURE_REDIRECT_EXEMPT = [r'^api/health/$']

# Session security
SESSION_COOKIE_SECURE = _enable_ssl
CSRF_COOKIE_SECURE = _enable_ssl
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

# =============================================================================
# PRODUCTION LOGGING CONFIGURATION
# =============================================================================
# Surcharge la configuration de base pour la production:
# - Logs JSON structures vers fichiers avec rotation
# - Console en JSON pour Docker/orchestrateurs
# - Niveau WARNING minimum
# - Fichiers separes pour erreurs et audit

from copy import deepcopy

# Copier la config de base et la modifier pour la production
LOGGING = deepcopy(LOGGING)

# En production, utiliser JSON sur la console aussi
LOGGING['handlers']['console']['formatter'] = 'json'

# Ajouter les fichiers de logs en production.
# #848 — `db_errors` reste rattaché aux loggers qui le portaient en base : il
# alimente la page « Logs d'erreur » de l'administration, vide sans lui.
LOGGING['loggers']['root']['handlers'] = ['console_json', 'file', 'error_file']
LOGGING['loggers']['root']['level'] = 'WARNING'

LOGGING['loggers']['apps']['handlers'] = ['console_json', 'file', 'error_file', 'db_errors']
LOGGING['loggers']['apps']['level'] = 'INFO'

LOGGING['loggers']['django']['handlers'] = ['console_json', 'file', 'error_file']
LOGGING['loggers']['django']['level'] = 'WARNING'

LOGGING['loggers']['django.request']['handlers'] = ['console_json', 'file', 'error_file', 'db_errors']
LOGGING['loggers']['django.request']['level'] = 'WARNING'

LOGGING['loggers']['django.server']['handlers'] = ['console_json', 'file', 'error_file']

LOGGING['loggers']['celery']['handlers'] = ['console_json', 'file', 'error_file', 'db_errors']
LOGGING['loggers']['celery']['level'] = 'INFO'

LOGGING['loggers']['audit']['handlers'] = ['console_json', 'audit_file']
LOGGING['loggers']['audit']['level'] = 'INFO'

LOGGING['loggers']['http']['handlers'] = ['console_json', 'file']
LOGGING['loggers']['http']['level'] = 'INFO'

# CORS settings for production
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = [origin for origin in os.environ.get('CORS_ALLOWED_ORIGINS', '').split(',') if origin]

# Cache configuration
# DB 2 pour le cache Django (séparé du broker Celery DB 0 et results DB 1).
# L'adresse se déduit de REDIS_URL (qui porte le mot de passe) si REDIS_CACHE_URL
# manque : voir config/redis_urls.py.
from config.redis_urls import url_cache  # noqa: E402

CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': url_cache(os.environ),
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'IGNORE_EXCEPTIONS': True,
        },
        'KEY_PREFIX': 'cicada',
    }
}
# Une erreur de cache avalée par IGNORE_EXCEPTIONS reste au moins journalisée :
# un cache muet désactive en silence les limites de débit et d'essais.
DJANGO_REDIS_LOG_IGNORED_EXCEPTIONS = True

# E-mails : par le serveur SMTP de la structure. Sans serveur déclaré
# (`EMAIL_HOST` vide : installation « sans serveur mail »), rien ne part et la
# tâche n'échoue plus 8 fois sur 4 h dans la file Celery (#889) : une ligne de
# journal dit ce qui n'a pas été envoyé, sans le corps du message. Seul
# `EMAIL_HOST` décide : la ligne EMAIL_BACKEND que l'installateur écrit dans le
# `.env` n'est pas lue, pour qu'un serveur renseigné après coup suffise à faire
# partir les e-mails.
EMAIL_HOST = os.environ.get('EMAIL_HOST', '').strip()
EMAIL_BACKEND = (
    'django.core.mail.backends.smtp.EmailBackend' if EMAIL_HOST
    else 'apps.notifications.backends.SansServeurMail'
)
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', 587))
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'true').lower() == 'true'
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'noreply@outil-plan-gestion.fr')

# URL du frontend (pour les liens dans les emails)
SITE_URL = os.environ.get('SITE_URL', 'http://localhost:4200')