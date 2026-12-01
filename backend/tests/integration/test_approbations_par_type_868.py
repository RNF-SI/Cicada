"""#868 § 3 — Approbation des demandes par l'API, pour chaque type que les
tests d'API ne couvraient pas : l'aiguillage de `ValidationRequestViewSet.approve`
est exécuté et l'effet est relu en base."""
import pytest
from rest_framework.test import APIClient

from apps.notifications.models import ValidationRequest
from apps.users.models import CorOgSite, CorRoleSite, Role, Site
from tests.factories.users import OrganismeFactory, RoleFactory, SiteFactory, SuperAdminFactory

pytestmark = pytest.mark.django_db


def _demande(**champs):
    return ValidationRequest.objects.create(status='pending', **champs)


def _cas_site_access():
    demandeur, site = RoleFactory(), SiteFactory()
    return _demande(request_type='site_access', requester=demandeur, target_site=site), \
        lambda: CorRoleSite.objects.filter(id_role=demandeur, id_site=site).exists()


def _cas_site_org_link():
    organisme, site = OrganismeFactory(), SiteFactory()
    return _demande(request_type='site_org_link', requester=RoleFactory(id_organisme=organisme),
                    target_site=site, requested_organisme=organisme), \
        lambda: CorOgSite.objects.filter(id_site=site, uuid_og=organisme).exists()


def _cas_invite_org_to_site():
    organisme, site = OrganismeFactory(), SiteFactory()
    return _demande(request_type='invite_org_to_site', requester=RoleFactory(), target_site=site,
                    requested_organisme=organisme), \
        lambda: CorOgSite.objects.filter(id_site=site, uuid_og=organisme).exists()


def _cas_invite_user_to_site():
    invite, site = RoleFactory(), SiteFactory()
    return _demande(request_type='invite_user_to_site', requester=RoleFactory(), target_site=site,
                    target_user=invite), \
        lambda: CorRoleSite.objects.filter(id_role=invite, id_site=site).exists()


def _cas_site_creation():
    demandeur = RoleFactory()
    site = SiteFactory(active=False)
    return _demande(request_type='site_creation', requester=demandeur, target_site=site,
                    request_as_referent=True), \
        lambda: Site.objects.get(pk=site.pk).active and CorRoleSite.objects.filter(
            id_role=demandeur, id_site=site, referent=True).exists()


def _cas_admin_deactivation():
    cible = RoleFactory(active=True)
    return _demande(request_type='admin_deactivation', requester=RoleFactory(), target_user=cible), \
        lambda: Role.objects.get(pk=cible.pk).active is False


def _cas_admin_promotion():
    cible = RoleFactory(role_level='utilisateur')
    return _demande(request_type='admin_promotion', requester=RoleFactory(), target_user=cible), \
        lambda: Role.objects.get(pk=cible.pk).role_level == 'admin_og'


def _cas_admin_demotion():
    cible = RoleFactory(role_level='admin_og')
    return _demande(request_type='admin_demotion', requester=RoleFactory(), target_user=cible), \
        lambda: Role.objects.get(pk=cible.pk).role_level == 'utilisateur'


CAS = {
    'site_access': _cas_site_access,
    'site_org_link': _cas_site_org_link,
    'invite_org_to_site': _cas_invite_org_to_site,
    'invite_user_to_site': _cas_invite_user_to_site,
    'site_creation': _cas_site_creation,
    'admin_deactivation': _cas_admin_deactivation,
    'admin_promotion': _cas_admin_promotion,
    'admin_demotion': _cas_admin_demotion,
}


@pytest.mark.parametrize('type_demande', sorted(CAS))
def test_approbation_par_l_api_et_effet_relu_en_base(type_demande):
    demande, effet = CAS[type_demande]()
    assert not effet()
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    reponse = client.post(f'/api/validations/{demande.pk}/approve/', {'comment': 'ok'}, format='json')
    assert reponse.status_code == 200, reponse.content[:300]
    demande.refresh_from_db()
    assert demande.status == 'approved'
    assert effet(), f"{type_demande} : effet absent après approbation"
