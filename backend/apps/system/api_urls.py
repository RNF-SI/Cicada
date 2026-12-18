"""
URLs API pour le module system (version, mise à jour).
Montées sous /api/system/
"""
from django.urls import path
from . import api_views

urlpatterns = [
    path('version/', api_views.SystemVersionView.as_view(), name='api_system_version'),
    path('mise-a-jour-disponible/', api_views.SystemMiseAJourDisponibleView.as_view(),
         name='api_system_mise_a_jour_disponible'),
    path('app-version/', api_views.SystemAppVersionView.as_view(), name='api_system_app_version'),
    # #974 — nouveautés des dernières versions
    path('nouveautes/', api_views.SystemNouveautesView.as_view(), name='api_system_nouveautes'),
    path('nouveautes/vues/', api_views.SystemNouveautesVuesView.as_view(), name='api_system_nouveautes_vues'),
    path('check-update/', api_views.SystemCheckUpdateView.as_view(), name='api_system_check_update'),
    # #938 — annonce d'une mise à jour
    path('annonce/', api_views.SystemAnnonceView.as_view(), name='api_system_annonce'),
    path('annonce/gestion/', api_views.SystemAnnonceGestionView.as_view(),
         name='api_system_annonce_gestion'),
    path('trigger-update/', api_views.SystemTriggerUpdateView.as_view(), name='api_system_trigger_update'),
    # Déclaration de la structure auprès du service de suivi RNF
    path('declaration/', api_views.SystemDeclarationView.as_view(), name='api_system_declaration'),
    path('declaration/rappel/', api_views.SystemDeclarationRappelView.as_view(),
         name='api_system_declaration_rappel'),
]
