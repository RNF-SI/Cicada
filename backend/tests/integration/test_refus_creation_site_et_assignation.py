"""
Refus d'une création de site, et assignation d'un compte à un site depuis
Administration › Utilisateurs.

- Refuser une création de site supprime le site, créé inactif en attendant la
  validation (comme l'annulation, #467) : sinon il reste dans Administration ›
  Sites. Il est gardé s'il porte déjà des données (plans liés).
- La fenêtre « Assigner un site » appelle /sites/<slug>/assign_user/ : les
  listes qui l'alimentent (sites de l'organisme, sites liés du compte) doivent
  renvoyer le slug, sans quoi l'appel part sur /sites/undefined/ (404).
"""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from apps.notifications.models import ValidationRequest
from apps.users.models import CorRoleSite, Site
from tests.factories.plans import CorSitePgFactory, PlanGestionFactory
from tests.factories.users import (
    CorOgSiteFactory, CorRoleSiteFactory, OrganismeFactory, RoleFactory, SiteFactory, SuperAdminFactory,
)


@pytest.fixture
def super_admin_client(db):
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(user=admin)
    return client


def _demande_creation(site):
    return ValidationRequest.objects.create(
        request_type='site_creation', status='pending',
        requester=RoleFactory(), target_site=site,
    )


@pytest.mark.django_db
@pytest.mark.integration
class TestRefusCreationSite:

    def test_refus_supprime_le_site_en_attente(self, super_admin_client):
        site = SiteFactory(active=False)
        demande = _demande_creation(site)

        reponse = super_admin_client.post(
            f'/api/validations/{demande.id}/reject/', {'comment': 'Doublon'})

        assert reponse.status_code == status.HTTP_200_OK
        assert not Site.objects.filter(pk=site.pk).exists()

    def test_refus_garde_un_site_qui_porte_un_plan(self, super_admin_client):
        site = SiteFactory(active=False)
        CorSitePgFactory(site=site, plan_de_gestion=PlanGestionFactory())
        demande = _demande_creation(site)

        reponse = super_admin_client.post(
            f'/api/validations/{demande.id}/reject/', {'comment': 'Doublon'})

        assert reponse.status_code == status.HTTP_200_OK
        assert Site.objects.filter(pk=site.pk).exists()
        demande.refresh_from_db()
        assert demande.status == 'rejected'

    def test_refus_ne_touche_pas_un_site_actif(self, super_admin_client):
        site = SiteFactory(active=True)
        demande = _demande_creation(site)

        super_admin_client.post(f'/api/validations/{demande.id}/reject/', {'comment': 'Non'})

        assert Site.objects.filter(pk=site.pk).exists()


@pytest.mark.django_db
@pytest.mark.integration
class TestAssignationDepuisLaFicheUtilisateur:

    def test_sites_de_l_organisme_renvoient_le_slug(self, super_admin_client):
        organisme = OrganismeFactory()
        site = SiteFactory()
        CorOgSiteFactory(id_site=site, uuid_og=organisme)

        reponse = super_admin_client.get(f'/api/users/organismes/{organisme.id_organisme}/sites/')

        assert reponse.status_code == status.HTTP_200_OK
        assert reponse.data[0]['slug'] == site.slug

    def test_sites_lies_du_compte_renvoient_le_slug(self, super_admin_client):
        compte = RoleFactory()
        site = SiteFactory()
        CorRoleSiteFactory(id_role=compte, id_site=site)

        reponse = super_admin_client.get(f'/api/users/users/{compte.id_role}/')

        assert reponse.status_code == status.HTTP_200_OK
        assert reponse.data['sites_lies'][0]['site']['slug'] == site.slug

    def test_assigner_par_le_slug_renvoye(self, super_admin_client):
        organisme = OrganismeFactory()
        compte = RoleFactory(id_organisme=organisme)
        site = SiteFactory()
        CorOgSiteFactory(id_site=site, uuid_og=organisme)
        slug = super_admin_client.get(
            f'/api/users/organismes/{organisme.id_organisme}/sites/').data[0]['slug']

        reponse = super_admin_client.post(
            f'/api/users/sites/{slug}/assign_user/', {'user_id': compte.id_role, 'referent': True}, format='json')

        assert reponse.status_code == status.HTTP_201_CREATED
        assert CorRoleSite.objects.filter(id_site=site, id_role=compte, referent=True).exists()
