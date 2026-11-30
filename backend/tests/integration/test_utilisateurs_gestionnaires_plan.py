"""#900 — « Gérer les utilisateurs du plan » : un référent qui n'est pas
administrateur trouve les comptes des organismes gestionnaires du plan.

`/api/users/` ne renvoie à un simple référent que son propre compte : il ne
pouvait ajouter aucun collègue. La liste dédiée au plan,
`GET /api/plans/plans/{id}/utilisateurs-gestionnaires/`, suit le périmètre du
plan (organismes qui gèrent ses sites), comme `redacteurs-externes` (#737).
"""
import pytest
from rest_framework.test import APIClient

from tests.factories.plans import CorRolePlanFactory, CorSitePgFactory, PlanGestionFactory
from tests.factories.users import CorOgSiteFactory, OrganismeFactory, RoleFactory, SiteFactory

pytestmark = pytest.mark.django_db

URL = '/api/plans/plans/{}/utilisateurs-gestionnaires/'


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def plan_partage():
    """Plan dont les sites sont gérés par deux organismes (gestion partagée)."""
    org_a, org_b = OrganismeFactory(), OrganismeFactory()
    site_a, site_b = SiteFactory(), SiteFactory()
    CorOgSiteFactory(id_site=site_a, uuid_og=org_a, principal=True)
    CorOgSiteFactory(id_site=site_b, uuid_og=org_b)
    plan = PlanGestionFactory()
    CorSitePgFactory(plan_de_gestion=plan, site=site_a)
    CorSitePgFactory(plan_de_gestion=plan, site=site_b)
    referent = RoleFactory(id_organisme=org_a, role_level='utilisateur', active=True)
    CorRolePlanFactory(plan_de_gestion=plan, id_role=referent, referent=True)
    return plan, org_a, org_b, referent


class TestUtilisateursGestionnaires:

    def test_le_referent_trouve_les_collegues_des_organismes_gestionnaires(self, plan_partage):
        plan, org_a, org_b, referent = plan_partage
        collegue = RoleFactory(id_organisme=org_a, active=True)
        partenaire = RoleFactory(id_organisme=org_b, active=True)
        etranger = RoleFactory(id_organisme=OrganismeFactory(), active=True)
        inactif = RoleFactory(id_organisme=org_a, active=False)

        reponse = _client(referent).get(URL.format(plan.id_pg))

        assert reponse.status_code == 200, reponse.data
        ids = {u['id_role'] for u in reponse.data}
        assert {collegue.id_role, partenaire.id_role, referent.id_role} <= ids
        assert etranger.id_role not in ids
        assert inactif.id_role not in ids
        ligne = next(u for u in reponse.data if u['id_role'] == partenaire.id_role)
        assert ligne['nom_organisme'] == org_b.nom_organisme
        assert set(ligne) == {'id_role', 'email', 'nom_role', 'prenom_role', 'nom_organisme', 'role_level'}
        assert ligne['role_level'] == partenaire.role_level

    def test_reserve_a_qui_gere_le_plan(self, plan_partage):
        plan, org_a, _org_b, _referent = plan_partage
        simple_collegue = RoleFactory(id_organisme=org_a, active=True)

        reponse = _client(simple_collegue).get(URL.format(plan.id_pg))

        assert reponse.status_code in (403, 404)

    def test_le_referent_peut_ensuite_ajouter_le_collegue(self, plan_partage):
        plan, org_a, _org_b, referent = plan_partage
        collegue = RoleFactory(id_organisme=org_a, active=True)

        reponse = _client(referent).post(
            f'/api/plans/plans/{plan.id_pg}/assign_referent/', {'referent_id': collegue.id_role}, format='json')

        assert reponse.status_code == 200, reponse.data
        assert plan.referents.filter(pk=collegue.pk).exists()
