"""
URL configuration for CICADA project.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.search.urls import federation_urlpatterns
from apps.search.views import DocumentPublicView


from apps.core.csp import rapport_csp  # noqa: E402
from django.views.decorators.http import require_GET  # noqa: E402


def health_check(request):
    """« Le processus répond » : lu par le contrôle de santé Docker de `web`.

    Volontairement indépendant de la base et de Redis : une coupure de Redis ne
    doit pas rendre `web` « malade », ce qui déclencherait un retour arrière
    pendant une mise à jour. Le contrôle complet est `health_ready`.
    """
    return JsonResponse({'status': 'healthy', 'service': 'cicada'})


@require_GET
def health_ready(request):
    """#906 — Contrôle complet pour une supervision externe, ouvert sans connexion :
    la base répond-elle, Redis (broker des tâches de fond) répond-il ? 200 si
    tout va bien, 503 sinon. Délais courts ; aucun détail d'erreur dans la réponse
    (l'erreur est journalisée)."""
    import logging

    import redis
    from django.conf import settings
    from django.db import connection

    journal = logging.getLogger('apps')
    etat = {}
    try:
        with connection.cursor() as curseur:
            curseur.execute('SELECT 1')
        etat['base'] = 'ok'
    except Exception:  # noqa: BLE001 — tout échec compte
        journal.warning("Contrôle de santé : la base ne répond pas", exc_info=True)
        etat['base'] = 'erreur'
    try:
        redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_timeout=2,
                             socket_connect_timeout=2).ping()
        etat['redis'] = 'ok'
    except Exception:  # noqa: BLE001
        journal.warning("Contrôle de santé : Redis ne répond pas", exc_info=True)
        etat['redis'] = 'erreur'
    tout_va_bien = all(v == 'ok' for v in etat.values())
    return JsonResponse({'status': 'ok' if tout_va_bien else 'degrade', **etat},
                        status=200 if tout_va_bien else 503)


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/health/', health_check, name='health_check'),
    path('api/health/ready/', health_ready, name='health_ready'),
    path('api/csp-report/', rapport_csp, name='csp_report'),
    # Schéma OpenAPI + Swagger UI, ouverts sans connexion (#750). La documentation statique
    # servie sous /aide/ embarque une copie du schéma (documentation/docs/api/).
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/auth/', include('apps.authentication.urls')),
    path('api/users/', include('apps.users.urls')),
    path('api/plans/', include('apps.plans.urls')),
    path('api/inventaires/', include('apps.plans.urls_suivis')),
    path('api/', include('apps.notifications.urls')),
    path('api/', include('apps.core.urls')),
    path('api/taxref/', include('apps.taxonomy.urls')),
    path('api/habref/', include('apps.habitats.urls')),
    path('api/inpg/', include('apps.geology.urls')),
    path('api/geo/', include('apps.geo.urls')),
    path('api/exploration/', include('apps.search.urls')),
    # #696 / #698 — raccordement de l'instance au hub (super admin).
    path('api/federation/', include(federation_urlpatterns)),
    # #645 — API ouverte des métadonnées des plans (GED tierce type DOCenCEN).
    # #747 — documents des plans explorables, par leur adresse publique.
    path('api/public/documents/<uuid:uuid>/', DocumentPublicView.as_view(),
         name='public-document'),
    path('api/public/', include('apps.plans.urls_public')),
    path('api/sig/', include('apps.plans.urls_sig')),
    path('api/campanule/', include('apps.campanule.urls')),
    path('admin/system/', include('apps.system.urls')),
    path('api/system/', include('apps.system.api_urls')),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)