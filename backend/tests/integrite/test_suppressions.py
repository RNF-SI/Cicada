"""Filet « perte de données » — famille C : les gestes destructeurs bornés."""
import pytest
from rest_framework.test import APIClient

from apps.plans.models import PlanGestion
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import (
    AdminOrganismeFactory, CorOgSiteFactory, CorRoleSiteFactory, OrganismeFactory, RoleFactory,
    SiteFactory, SuperAdminFactory,
)
from tests.integrite.socle import construire_plan_complet, ecarts, inventaire

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_une_version_validee_ne_se_supprime_pas(db):
    referent = RoleFactory()
    plan = PlanGestionFactory(statut='valide', referents=[referent])
    avant = inventaire()
    reponse = _client(referent).post(f'/api/plans/plans/{plan.pk}/delete-version/', {}, format='json')
    assert reponse.status_code in (403, 409), reponse.content[:300]
    assert PlanGestion.objects.filter(pk=plan.pk).exists()
    assert not ecarts(avant, inventaire())


def test_un_brouillon_se_supprime_toujours(db):
    referent = RoleFactory()
    plan = PlanGestionFactory(statut='draft', referents=[referent])
    PlanGestionFactory(statut='valide')  # la chaîne n'est pas en jeu
    reponse = _client(referent).post(f'/api/plans/plans/{plan.pk}/delete-version/', {}, format='json')
    assert reponse.status_code == 200, reponse.content[:300]


def test_un_financeur_qui_porte_du_suivi_ne_se_supprime_pas():
    pc = construire_plan_complet()
    avant = inventaire()
    reponse = _client(pc.admin).delete(f'/api/plans/financeurs/{pc.financeur.pk}/')
    assert reponse.status_code == 409, reponse.content[:300]
    assert not ecarts(avant, inventaire())


def test_un_poste_qui_porte_du_temps_realise_ne_se_supprime_pas():
    pc = construire_plan_complet()
    avant = inventaire()
    reponse = _client(pc.admin).delete(f'/api/plans/postes/{pc.poste.pk}/')
    assert reponse.status_code == 409, reponse.content[:300]
    assert not ecarts(avant, inventaire())


def test_un_organisme_qui_porte_du_budget_ne_se_supprime_pas():
    pc = construire_plan_complet()
    admin = SuperAdminFactory()
    avant = inventaire()
    reponse = _client(admin).delete(f'/api/users/organismes/{pc.org_a.pk}/')
    assert reponse.status_code == 409, reponse.content[:300]
    assert not ecarts(avant, inventaire())


def test_un_site_lie_a_un_plan_valide_ne_se_supprime_pas(db):
    site = SiteFactory()
    referent_site = RoleFactory()
    CorRoleSiteFactory(id_role=referent_site, id_site=site, referent=True, referent_valid=True)
    PlanGestionFactory(statut='valide', sites=[site])
    reponse = _client(referent_site).delete(f'/api/users/sites/{site.slug}/')
    assert reponse.status_code == 409, reponse.content[:300]


def test_un_site_partage_avec_un_autre_organisme_ne_se_supprime_pas(db):
    site = SiteFactory()
    admin_a = AdminOrganismeFactory()
    CorOgSiteFactory(id_site=site, uuid_og=admin_a.id_organisme)
    CorOgSiteFactory(id_site=site, uuid_og=OrganismeFactory())
    reponse = _client(admin_a).delete(f'/api/users/sites/{site.slug}/')
    assert reponse.status_code == 409, reponse.content[:300]


# ---------------------------------------------------------------------------
# #836 — Une fonction propre au plan, portée par un poste, ne bloque plus la
# suppression du plan ; une erreur d'intégrité ne répond plus 500.
# ---------------------------------------------------------------------------

def _plan_avec_fonction_propre(statut='draft'):
    from decimal import Decimal

    from apps.plans.models_operations import Fonction, Poste, PosteFonction

    referent = RoleFactory()
    plan = PlanGestionFactory(statut=statut, referents=[referent])
    fonction = Fonction.objects.create(id_pg=plan, libelle='Berger du plan')
    poste = Poste.objects.create(
        id_pg=plan, id_organisme=OrganismeFactory(), nom_local='Berger', nombre=1,
        cout_jour=Decimal('200.00'))
    PosteFonction.objects.create(id_poste=poste, id_fonction=fonction)
    return referent, plan, fonction, poste


def test_un_plan_dont_un_poste_porte_une_fonction_propre_se_supprime():
    from apps.plans.models_operations import Fonction, Poste

    referent, plan, fonction, poste = _plan_avec_fonction_propre()
    reponse = _client(SuperAdminFactory()).delete(f'/api/plans/plans/{plan.pk}/')
    assert reponse.status_code == 204, (reponse.status_code, reponse.content[:300])
    assert not PlanGestion.objects.filter(pk=plan.pk).exists()
    assert not Fonction.objects.filter(pk=fonction.pk).exists()
    assert not Poste.objects.filter(pk=poste.pk).exists()


def test_une_version_dont_un_poste_porte_une_fonction_propre_se_supprime():
    referent, plan, _fonction, _poste = _plan_avec_fonction_propre()
    reponse = _client(referent).post(f'/api/plans/plans/{plan.pk}/delete-version/', {}, format='json')
    assert reponse.status_code == 200, (reponse.status_code, reponse.content[:300])
    assert not PlanGestion.objects.filter(pk=plan.pk).exists()


def test_une_fonction_portee_par_un_poste_ne_se_supprime_pas():
    """Refus lisible (409), pas une erreur 500 : la fonction et le poste restent."""
    referent, _plan, fonction, _poste = _plan_avec_fonction_propre()
    avant = inventaire()
    reponse = _client(referent).delete(f'/api/plans/fonctions/{fonction.pk}/')
    assert reponse.status_code == 409, (reponse.status_code, reponse.content[:300])
    corps = reponse.json()
    assert corps['code'] == 'element_utilise'
    assert '1 poste' in corps['detail']
    assert not ecarts(avant, inventaire())


def test_une_erreur_d_integrite_non_prevue_repond_409():
    """Le gestionnaire d'exceptions traduit une contrainte violée : plus de 500,
    un message et le `correlation_id` pour retrouver l'erreur dans les journaux."""
    from django.db import IntegrityError

    from apps.core.exception_handler import exception_handler

    reponse = exception_handler(
        IntegrityError('duplicate key value violates unique constraint "t_plan_gestion_nom_key"'), {})
    assert reponse.status_code == 409
    assert reponse.data['code'] == 'conflit_de_donnees'
    assert 'correlation_id' in reponse.data
    # Le texte de la base (noms de tables, valeurs) ne sort pas.
    assert 't_plan_gestion' not in str(reponse.data)
