"""
URLs pour l'API des utilisateurs, organismes et sites.
"""
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import permissions_info_view
from .viewsets import RoleViewSet
from .viewsets_org_sites import OrganismeViewSet, SiteViewSet

app_name = 'users'

# Router principal
router = DefaultRouter()
router.register(r'users', RoleViewSet, basename='users')
router.register(r'organismes', OrganismeViewSet, basename='organismes')
router.register(r'sites', SiteViewSet, basename='sites')

urlpatterns = [
    # API REST principale
    path('', include(router.urls)),
    
    # Routes manuelles pour relations organismes-sites
    path('organismes/<int:organisme_pk>/sites/',
         SiteViewSet.as_view({'get': 'list'}),
         name='organisme_sites_list'),
    # Route pour désassigner un site d'un organisme
    path('organismes/<int:organisme_pk>/sites/<int:site_pk>/',
         OrganismeViewSet.as_view({'delete': 'unassign_site'}),
         name='organisme_unassign_site'),
    # Route alternative avec /unassign/ pour plus de clarté (DELETE ou POST)
    path('organismes/<int:organisme_pk>/sites/<int:site_pk>/unassign/',
         OrganismeViewSet.as_view({'delete': 'unassign_site', 'post': 'unassign_site'}),
         name='organisme_unassign_site_explicit'),
    path('sites/<slug:slug>/users/<int:user_pk>/',
         SiteViewSet.as_view({'delete': 'unassign_user'}),
         name='site_unassign_user'),
    
    # Vue d'information sur les permissions
    path('permissions/', permissions_info_view, name='permissions_info'),
]