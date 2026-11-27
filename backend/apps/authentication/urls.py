"""
URLs pour l'authentification JWT.
"""
from django.urls import path

from .views import (
    CustomTokenObtainPairView,
    ConnexionGeoNatureView,
    ModeConnexionView,
    CustomTokenRefreshView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
    logout_view,
    user_info_view,
    accepter_cgu_view,
    health_check_view,
    start_impersonation_view,
    stop_impersonation_view,
    impersonation_logs_view,
    public_stats_view
)
from .views_connexion import (
    ConnexionGeoNatureActiverView,
    ConnexionGeoNatureDesactiverView,
    ConnexionGeoNatureReglagesView,
    ConnexionGeoNatureTestView,
)
from .views_oidc import (
    FormulaireMotDePasseView,
    FournisseurIdentiteViewSet,
    OidcConnexionView,
    OidcRetourView,
    OidcTicketView,
)
from rest_framework.routers import SimpleRouter
from apps.notifications.views import (
    public_registration_view,
    check_registration_status_view
)

app_name = 'authentication'

routeur = SimpleRouter()
routeur.register('fournisseurs-identite', FournisseurIdentiteViewSet, basename='fournisseur-identite')

urlpatterns = [
    # Authentification JWT
    path('login/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('login-geonature/', ConnexionGeoNatureView.as_view(), name='login_geonature'),
    path('mode/', ModeConnexionView.as_view(), name='mode_connexion'),
    # #769 — connexion GeoNature réglée depuis les paramètres (super admin)
    path('connexion-geonature/', ConnexionGeoNatureReglagesView.as_view(), name='connexion_geonature'),
    path('connexion-geonature/tester/', ConnexionGeoNatureTestView.as_view(), name='connexion_geonature_tester'),
    path('connexion-geonature/activer/', ConnexionGeoNatureActiverView.as_view(), name='connexion_geonature_activer'),
    path('connexion-geonature/desactiver/', ConnexionGeoNatureDesactiverView.as_view(),
         name='connexion_geonature_desactiver'),
    # #690 — fournisseurs d'identité OpenID Connect (Keycloak…)
    path('oidc/ticket/', OidcTicketView.as_view(), name='oidc_ticket'),
    path('oidc/<slug:code>/connexion/', OidcConnexionView.as_view(), name='oidc_connexion'),
    path('oidc/<slug:code>/retour/', OidcRetourView.as_view(), name='oidc_retour'),
    path('formulaire-mot-de-passe/', FormulaireMotDePasseView.as_view(), name='formulaire_mot_de_passe'),
    path('refresh/', CustomTokenRefreshView.as_view(), name='token_refresh'),
    path('logout/', logout_view, name='logout'),

    # Mot de passe oublié (#329)
    path('password-reset/', PasswordResetRequestView.as_view(), name='password_reset'),
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='password_reset_confirm'),

    # Inscription publique
    path('register/', public_registration_view, name='register'),
    path('registration-status/', check_registration_status_view, name='registration_status'),

    # Informations utilisateur
    path('me/', user_info_view, name='user_info'),
    # #746 — Acceptation des conditions générales d'utilisation
    path('cgu/accepter/', accepter_cgu_view, name='accepter_cgu'),

    # Impersonation (super_admin uniquement)
    path('impersonate/<int:user_id>/', start_impersonation_view, name='start_impersonation'),
    path('stop-impersonation/', stop_impersonation_view, name='stop_impersonation'),
    path('impersonation-logs/', impersonation_logs_view, name='impersonation_logs'),

    # Health check
    path('health/', health_check_view, name='health_check'),

    # Public stats (accessible without authentication)
    path('stats/', public_stats_view, name='public_stats'),
]

urlpatterns += routeur.urls
