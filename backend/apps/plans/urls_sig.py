"""URLs de l'API des couches SIG (extension QGIS)."""

from django.urls import path

from .views_sig import SigAccueilView, SigPlansView, SigPlanView, SigSitesView

urlpatterns = [
    path('', SigAccueilView.as_view(), name='sig_accueil'),
    path('sites/', SigSitesView.as_view(), name='sig_sites'),
    path('plans/', SigPlansView.as_view(), name='sig_plans'),
    path('plans/<int:id_pg>/', SigPlanView.as_view(), name='sig_plan'),
]
