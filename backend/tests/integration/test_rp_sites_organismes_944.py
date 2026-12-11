"""#944 — Le rédacteur principal gère tous les sites et organismes (fiche 23).

`is_admin_organisme()` est vrai pour lui : `can_manage_site()` et
`can_manage_organisme()` le bornaient à son organisme. L'écran affichait les
boutons (`hasGlobalAccess()`), le serveur répondait 403.
"""
import pytest
from rest_framework.test import APIClient

from apps.users.models import BibOrganismes, CorRoleSite
from tests.factories.users import (
    AdminOrganismeFactory, CorOgSiteFactory, OrganismeFactory, RoleFactory, SiteFactory,
)

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


@pytest.fixture
def monde():
    rnf, cen = OrganismeFactory(nom_organisme='RNF'), OrganismeFactory(nom_organisme='CEN')
    rp = RoleFactory(role_level='redacteur_principal', id_organisme=rnf)
    site_cen = SiteFactory(nom_site='Site du CEN')
    CorOgSiteFactory(id_site=site_cen, uuid_og=cen, principal=True)
    client = APIClient()
    client.force_authenticate(rp)
    return rp, rnf, cen, site_cen, client


def test_le_rp_modifie_un_site_d_un_autre_organisme(monde):
    rp, rnf, cen, site, client = monde

    reponse = client.patch(f'/api/users/sites/{site.slug}/', {'nom_site': 'Renommé'}, format='json')

    assert reponse.status_code == 200, reponse.content
    site.refresh_from_db()
    assert site.nom_site == 'Renommé'


def test_le_rp_ajoute_un_utilisateur_a_un_site_d_un_autre_organisme(monde):
    rp, rnf, cen, site, client = monde
    membre = RoleFactory(id_organisme=cen)

    reponse = client.post(f'/api/users/sites/{site.slug}/assign_user/', {'user_id': membre.pk}, format='json')

    assert reponse.status_code in (200, 201), reponse.content
    assert CorRoleSite.objects.filter(id_role=membre, id_site=site).exists()


def test_le_rp_modifie_un_autre_organisme(monde):
    rp, rnf, cen, site, client = monde

    reponse = client.patch(f'/api/users/organismes/{cen.pk}/', {'nom_organisme': 'CEN renommé'}, format='json')

    assert reponse.status_code == 200, reponse.content
    cen.refresh_from_db()
    assert cen.nom_organisme == 'CEN renommé'


def test_un_organisme_cree_par_le_rp_n_est_pas_rattache_au_sien(monde):
    rp, rnf, cen, site, client = monde

    reponse = client.post('/api/users/organismes/', {'nom_organisme': 'Nouveau CEN'}, format='json')

    assert reponse.status_code == 201, reponse.content
    assert BibOrganismes.objects.get(nom_organisme='Nouveau CEN').id_parent is None


def test_le_rp_ne_supprime_toujours_aucun_site(monde):
    rp, rnf, cen, site, client = monde

    assert client.delete(f'/api/users/sites/{site.slug}/').status_code == 403


def test_l_admin_d_un_autre_organisme_reste_borne_au_sien(monde):
    rp, rnf, cen, site, client = monde
    client.force_authenticate(AdminOrganismeFactory(id_organisme=rnf))

    # 404 : le site ou l'organisme sort de son périmètre de lecture ; 403 : refus d'écriture.
    assert client.patch(f'/api/users/sites/{site.slug}/', {'nom_site': 'x'}, format='json').status_code in (403, 404)
    assert client.patch(f'/api/users/organismes/{cen.pk}/', {'nom_organisme': 'x'}, format='json').status_code in (403, 404)
