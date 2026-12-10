"""
URLs pour les modeles du core.
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (
    ModuleViewSet,
    ErrorLogViewSet,
    ActivityLogViewSet,
    NomenclatureViewSet,
    SiteConfigurationView,
    SiteConfigurationImageView,
    AdminOrphansView,
    AdminOrphansCountsView,
    AdminLogsView,
)

from .views_champs import ChampAdditionnelViewSet
from .views_modules_docker import ModuleCoreBridgeView, ModuleProxyView

router = DefaultRouter()
router.register(r'modules', ModuleViewSet, basename='module')
router.register(r'activity', ActivityLogViewSet, basename='activity')
router.register(r'nomenclatures', NomenclatureViewSet, basename='nomenclature')
# #126 — champs additionnels définis par l'instance
router.register(r'champs-additionnels', ChampAdditionnelViewSet, basename='champ-additionnel')

# Router pour les endpoints admin (sous /api/admin/)
admin_router = DefaultRouter()
admin_router.register(r'error-logs', ErrorLogViewSet, basename='error-log')

urlpatterns = [
    # Proxy inverse et pont lecture seule des modules Docker (avant le router `modules`)
    path('modules/bridge/<str:resource>/', ModuleCoreBridgeView.as_view(), name='module-core-bridge'),
    path('modules/proxy/<str:code>/', ModuleProxyView.as_view(), name='module-proxy-root'),
    path('modules/proxy/<str:code>/<path:subpath>', ModuleProxyView.as_view(), name='module-proxy-subpath'),
    path('', include(router.urls)),
    path('admin/', include(admin_router.urls)),
    # Sites et plans orphelins (admin_og+) - remplace l'audit hebdomadaire par email
    path('admin/orphans/', AdminOrphansView.as_view(), name='admin-orphans'),
    path('admin/orphans/counts/', AdminOrphansCountsView.as_view(), name='admin-orphans-counts'),
    # Consultation des logs applicatifs (#456, super_admin)
    path('admin/logs/', AdminLogsView.as_view(), name='admin-logs'),
    # Site configuration (public GET, super_admin PATCH)
    path('settings/', SiteConfigurationView.as_view(), name='site-configuration'),
    # #660 — Images de personnalisation servies sous /api/ (pas de /media/ en prod)
    path('settings/homepage-image/',
         SiteConfigurationImageView.as_view(field_name='homepage_image'),
         name='site-configuration-homepage-image'),
    path('settings/structure-logo/',
         SiteConfigurationImageView.as_view(field_name='structure_logo'),
         name='site-configuration-structure-logo'),
]
