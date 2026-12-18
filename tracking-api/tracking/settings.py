"""
Django settings for tracking API project.
"""
import os
from pathlib import Path
from decouple import config

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('SECRET_KEY', default='django-insecure-change-me-in-production')
DEBUG = config('DEBUG', default=False, cast=bool)
# L'API de suivi porte le registre des instances et les adhésions au hub : une
# clé connue de tous (celle par défaut, publiée dans ce dépôt) permettrait de
# forger une session d'administration. Refus de démarrer en production.
if not DEBUG and SECRET_KEY.startswith('django-insecure'):
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured("SECRET_KEY doit être définie (valeur tirée au sort) hors DEBUG.")
# Cookies de l'admin : jamais en clair, jamais lisibles par un script.
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 8 * 3600
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='localhost').split(',')
# Derrière Apache en HTTPS : confiance à l’origine réelle et reconnaissance du proxy
CSRF_TRUSTED_ORIGINS = [
    'https://tracking.cicada.reserves-naturelles.org',
]
# Indiquer à Django que la requête était en HTTPS (Apache envoie X-Forwarded-Proto)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'instances',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'tracking.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'tracking.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('DB_NAME', default='tracking'),
        'USER': config('DB_USER', default='tracking_user'),
        'PASSWORD': config('DB_PASSWORD', default=''),
        'HOST': config('DB_HOST', default='localhost'),
        'PORT': config('DB_PORT', default='5432'),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'fr-fr'
TIME_ZONE = 'Europe/Paris'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'static')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'instances.authentication.InstanceTokenAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '10/hour',
        'user': '100/hour',
    },
    # Nombre de reverse proxies de confiance devant Django (#697). En production,
    # Apache ajoute l'IP qu'il voit à X-Forwarded-For : seule cette dernière valeur
    # fait foi, le reste est écrit par le client. Non défini, DRF identifierait le
    # client par l'en-tête entier — et la limite de débit se contournerait en le
    # faisant varier. 0 = pas de proxy (développement) : l'en-tête est ignoré.
    'NUM_PROXIES': config('NUM_PROXIES', default=1, cast=int),
}

# Dernière version publiée de CICADA, annoncée aux instances par le heartbeat.
# Vide = aucune mise à jour annoncée (plutôt qu'une valeur fictive, qui faisait
# signaler une « mise à jour disponible » à toutes les instances).
LATEST_VERSION = config('LATEST_VERSION', default='')

# #974 — résumé, pour les utilisateurs, de chaque version : `backend/nouveautes/X.Y.Z.md`
# du clone du dépôt où tourne l'API (mettre-a-jour.sh le pose sur l'étiquette de la
# version). Celui de LATEST_VERSION part avec le heartbeat ; absent = rien.
NOUVEAUTES_DIR = Path(config('NOUVEAUTES_DIR', default=str(BASE_DIR.parent / 'backend' / 'nouveautes')))

# Hub d'exploration fédérée (#696) : l'API de suivi enrôle les instances dont
# l'adhésion est confirmée par code. HUB_ADMIN_TOKEN est le même que celui du
# hub ; vides = la confirmation échoue (hub_injoignable), rien n'est enrôlé.
HUB_URL = config('HUB_URL', default='')
HUB_ADMIN_TOKEN = config('HUB_ADMIN_TOKEN', default='')

# Adhésion au hub : e-mails (#696). RNF reçoit les nouvelles demandes et les
# messages du formulaire de contact ; ADMIN_BASE_URL sert au lien vers la fiche
# de la demande dans l'e-mail.
RNF_CONTACT_EMAIL = config('RNF_CONTACT_EMAIL', default='si@rnfrance.org')
# Défaut : l'API de suivi de production. Vide, le lien de l'e-mail à RNF serait
# un chemin relatif, inutilisable depuis une messagerie.
ADMIN_BASE_URL = config('ADMIN_BASE_URL', default='https://tracking.cicada.reserves-naturelles.org')
EMAIL_BACKEND = config('EMAIL_BACKEND', default='django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = config('EMAIL_HOST', default='localhost')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default='noreply@cicada.reserves-naturelles.org')
# Un serveur SMTP muet ne doit pas figer la page de l'admin, où les envois
# restent synchrones (l'admin doit voir l'échec).
EMAIL_TIMEOUT = config('EMAIL_TIMEOUT', default=10, cast=int)
# Les e-mails d'une demande d'adhésion partent après la réponse à l'instance,
# qui n'attend que quelques secondes (instances/arriere_plan.py).
ENVOIS_EN_ARRIERE_PLAN = config('ENVOIS_EN_ARRIERE_PLAN', default=True, cast=bool)
