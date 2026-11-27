"""Import en masse de sites : un admin d'organisme ne rattache que le sien.

Règle : sans accès global (super admin, rédacteur principal), l'importateur ne
déclare gestionnaire d'un site que **son propre organisme**, comme pour la
création d'un site à l'unité. Un autre organisme cité dans le fichier est
signalé et n'est pas rattaché : le lien passe par une demande que valide cet
organisme. La création elle-même est validée par l'organisme de l'importateur,
qui n'a pas à engager une autre structure.
"""
import pytest
from rest_framework.test import APIClient

from apps.users.models import CorOgSite, Site
from tests.factories.users import AdminOrganismeFactory, OrganismeFactory, RoleFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]

URL = '/api/users/sites/bulk_import_execute/'


def _importer(user, *lignes):
    client = APIClient()
    client.force_authenticate(user)
    sites = [{'row_index': i, 'mapped_data': m} for i, m in enumerate(lignes)]
    return client.post(URL, {'sites': sites, 'selected_indices': list(range(len(lignes)))},
                       format='json')


@pytest.fixture
def organismes():
    return OrganismeFactory(nom_organisme='CEN Importateur'), OrganismeFactory(nom_organisme='CEN Voisin')


class TestAdminDOrganisme:

    def test_un_autre_organisme_n_est_pas_rattache(self, organismes):
        org_a, org_b = organismes
        reponse = _importer(AdminOrganismeFactory(id_organisme=org_a),
                            {'nom_site': 'Site déclaré voisin', 'organisme': 'CEN Voisin'})
        assert reponse.status_code == 201
        site = Site.objects.get(nom_site='Site déclaré voisin')
        assert not CorOgSite.objects.filter(id_site=site, uuid_og=org_b).exists()
        # Le site retombe sur l'organisme de l'importateur, comme sans colonne.
        assert CorOgSite.objects.filter(id_site=site, uuid_og=org_a, principal=True).exists()

    def test_seul_son_organisme_est_garde_dans_une_liste(self, organismes):
        org_a, org_b = organismes
        _importer(AdminOrganismeFactory(id_organisme=org_a),
                  {'nom_site': 'Site cogéré', 'organisme': 'CEN Voisin ; CEN Importateur'})
        site = Site.objects.get(nom_site='Site cogéré')
        liens = list(CorOgSite.objects.filter(id_site=site).values_list('uuid_og', 'principal'))
        assert liens == [(org_a.uuid_organisme, True)]

    def test_un_utilisateur_simple_non_plus(self, organismes):
        org_a, org_b = organismes
        reponse = _importer(RoleFactory(id_organisme=org_a),
                            {'nom_site': 'Site d’un utilisateur', 'organisme': 'CEN Voisin'})
        if reponse.status_code == 201:
            site = Site.objects.get(nom_site='Site d’un utilisateur')
            assert not CorOgSite.objects.filter(id_site=site, uuid_og=org_b).exists()
        else:
            assert reponse.status_code == 403

    def test_son_propre_organisme_est_retenu_sans_avertissement(self, organismes):
        from apps.users.services_bulk_import import RelationResolver
        org_a, _org_b = organismes
        admin = AdminOrganismeFactory(id_organisme=org_a)
        lignes = [{'mapped_data': {'nom_site': 'X', 'organisme': 'CEN Importateur'}}]
        retenus, avertissements = RelationResolver(lignes, admin).resolve_organismes(
            lignes[0]['mapped_data'])
        assert [o.pk for o in retenus] == [org_a.pk]
        assert avertissements == []

    def test_la_verification_le_signale(self, organismes):
        from apps.users.services_bulk_import import RelationResolver
        org_a, _org_b = organismes
        admin = AdminOrganismeFactory(id_organisme=org_a)
        lignes = [{'mapped_data': {'nom_site': 'X', 'organisme': 'CEN Voisin'}}]
        organismes_retenus, avertissements = RelationResolver(lignes, admin).resolve_organismes(
            lignes[0]['mapped_data'])
        assert organismes_retenus == []
        assert any('CEN Voisin' in a for a in avertissements)


class TestAccesGlobal:

    def test_le_redacteur_principal_rattache_l_organisme_cite(self, organismes):
        _org_a, org_b = organismes
        _importer(RoleFactory(role_level='redacteur_principal', id_organisme=OrganismeFactory()),
                  {'nom_site': 'Site du réseau', 'organisme': 'CEN Voisin'})
        site = Site.objects.get(nom_site='Site du réseau')
        assert CorOgSite.objects.filter(id_site=site, uuid_og=org_b, principal=True).exists()
