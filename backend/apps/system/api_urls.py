"""
URLs API pour le module system (version, mise à jour).
Montées sous /api/system/
"""
from django.urls import path
from . import api_views

urlpatterns = [
    path('version/', api_views.SystemVersionView.as_view(), name='api_system_version'),
    path('app-version/', api_views.SystemAppVersionView.as_view(), name='api_system_app_version'),
    path('check-update/', api_views.SystemCheckUpdateView.as_view(), name='api_system_check_update'),
    # #938 — annonce d'une mise à jour
    path('annonce/', api_views.SystemAnnonceView.as_view(), name='api_system_annonce'),
    path('annonce/gestion/', api_views.SystemAnnonceGestionView.as_view(),
         name='api_system_annonce_gestion'),
    path('trigger-update/', api_views.SystemTriggerUpdateView.as_view(), name='api_system_trigger_update'),
]
