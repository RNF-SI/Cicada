"""Gérer un plan (cycle de vie, exports, suppression) = droit sur CE plan.

Règle : ce sont les mêmes personnes qu'en écriture (``user_can_write_plan``) —
référents du plan, admin d'un organisme gestionnaire d'un de ses sites,
rédacteur principal, super admin. Être administrateur de **son** organisme ne
suffit pas : un admin d'un autre organisme, simplement lié au plan (membre, ou
rattaché à l'un de ses sites), le lit sans pouvoir en changer le statut,
l'exporter ni le supprimer. Le périmètre de lecture le tient déjà à l'écart
(404) ; la règle de gestion ne doit pas dépendre de ce seul filtre (403).
Un plan validé s'ouvre aussi en lecture d'exploration (#683) à tout connecté :
ce lecteur ne gère rien, et le détail du plan le dit.

Chaque refus laisse le plan intact.
"""
import pytest
from rest_framework.test import APIClient

from apps.plans.models import CorRolePlan, PlanGestion
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import (
    AdminOrganismeFactory, CorOgSiteFactory, CorRoleSiteFactory, OrganismeFactory, RoleFactory,
    SiteFactory,
)

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


@pytest.fixture
def monde():
    org_a, org_b = OrganismeFactory(), OrganismeFactory()
    site_a = SiteFactory()
    CorOgSiteFactory(id_site=site_a, uuid_og=org_a, principal=True)
    referent = RoleFactory(id_organisme=org_a)
    plan = PlanGestionFactory(statut='draft', sites=[site_a], referents=[referent])
    return {'org_a': org_a, 'org_b': org_b, 'site_a': site_a, 'plan': plan, 'referent': referent}


def _admin_d_un_autre_organisme_lie(monde, lien):
    """Admin de l'organisme B, qui lit le plan de A par un lien ordinaire."""
    admin = AdminOrganismeFactory(id_organisme=monde['org_b'])
    if lien == 'membre_du_plan':
        CorRolePlan.objects.create(id_role=admin, plan_de_gestion=monde['plan'], referent=False)
    elif lien == 'rattache_au_site':
        CorRoleSiteFactory(id_role=admin, id_site=monde['site_a'])
    else:  # pragma: no cover
        raise ValueError(lien)
    return admin


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


LIENS = ('membre_du_plan', 'rattache_au_site')
REFUS = (403, 404)


@pytest.mark.parametrize('lien', LIENS)
class TestAdminDUnAutreOrganismeLieAuPlan:

    def test_il_ne_change_pas_le_statut(self, monde, lien):
        client = _client(_admin_d_un_autre_organisme_lie(monde, lien))
        reponse = client.post(
            f"/api/plans/plans/{monde['plan'].pk}/change-status/", {'new_status': 'valide'}, format='json')
        assert reponse.status_code in REFUS
        monde['plan'].refresh_from_db()
        assert monde['plan'].statut == 'draft'

    def test_il_n_exporte_pas(self, monde, lien):
        client = _client(_admin_d_un_autre_organisme_lie(monde, lien))
        reponse = client.get(f"/api/plans/plans/{monde['plan'].pk}/export-plan-docx/")
        assert reponse.status_code in REFUS

    def test_il_ne_supprime_pas_le_plan(self, monde, lien):
        client = _client(_admin_d_un_autre_organisme_lie(monde, lien))
        reponse = client.delete(f"/api/plans/plans/{monde['plan'].pk}/")
        assert reponse.status_code in REFUS
        assert PlanGestion.objects.filter(pk=monde['plan'].pk).exists()

    def test_il_ne_supprime_pas_la_version(self, monde, lien):
        client = _client(_admin_d_un_autre_organisme_lie(monde, lien))
        reponse = client.post(f"/api/plans/plans/{monde['plan'].pk}/delete-version/", {}, format='json')
        assert reponse.status_code in REFUS
        assert PlanGestion.objects.filter(pk=monde['plan'].pk).exists()


class TestLecteurDExploration:
    """Plan validé de A, lu depuis l'exploration par l'admin de B."""

    def _monde_valide(self, monde):
        monde['plan'].statut = 'valide'
        monde['plan'].save(update_fields=['statut'])
        return _client(AdminOrganismeFactory(id_organisme=monde['org_b']))

    def test_le_detail_dit_qu_il_ne_gere_rien(self, monde):
        reponse = self._monde_valide(monde).get(f"/api/plans/plans/{monde['plan'].pk}/")
        assert reponse.status_code == 200
        assert reponse.data['peut_exporter'] is False
        assert reponse.data['peut_gerer'] is False

    def test_il_ne_change_pas_le_statut(self, monde):
        reponse = self._monde_valide(monde).post(
            f"/api/plans/plans/{monde['plan'].pk}/change-status/", {'new_status': 'archive'}, format='json')
        assert reponse.status_code in REFUS
        monde['plan'].refresh_from_db()
        assert monde['plan'].statut == 'valide'

    def test_il_n_exporte_pas(self, monde):
        reponse = self._monde_valide(monde).get(f"/api/plans/plans/{monde['plan'].pk}/export-plan-docx/")
        assert reponse.status_code in REFUS


class TestQuiGereLePlan:
    """Ceux qui gèrent le plan gardent la main."""

    @pytest.mark.parametrize('profil', ('admin_og_gestionnaire', 'referent_du_plan', 'redacteur_principal'))
    def test_peut_exporter(self, monde, profil):
        user = {
            'admin_og_gestionnaire': lambda: AdminOrganismeFactory(id_organisme=monde['org_a']),
            'referent_du_plan': lambda: monde['referent'],
            'redacteur_principal': lambda: RoleFactory(role_level='redacteur_principal'),
        }[profil]()
        reponse = _client(user).get(f"/api/plans/plans/{monde['plan'].pk}/")
        assert reponse.status_code == 200
        assert reponse.data['peut_exporter'] is True
        assert reponse.data['peut_gerer'] is True

    def test_l_admin_gestionnaire_supprime_le_brouillon(self, monde):
        admin = AdminOrganismeFactory(id_organisme=monde['org_a'])
        reponse = _client(admin).delete(f"/api/plans/plans/{monde['plan'].pk}/")
        assert reponse.status_code in (200, 204)
        assert not PlanGestion.objects.filter(pk=monde['plan'].pk).exists()
