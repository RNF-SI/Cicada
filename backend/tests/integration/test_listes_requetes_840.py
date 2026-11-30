"""#840 — Le nombre de requêtes SQL des listes plans / sites / utilisateurs
ne dépend plus du nombre de lignes."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from tests.factories.plans import CorSitePgFactory, PlanGestionFactory
from tests.factories.users import (
    CorOgSiteFactory, CorRoleSiteFactory, OrganismeFactory, RoleFactory, SiteFactory, SuperAdminFactory,
)

pytestmark = pytest.mark.django_db

LISTES = {
    'plans': '/api/plans/plans/',
    'sites': '/api/users/sites/',
    'utilisateurs': '/api/users/users/',
}


def _jeu(n, organisme):
    from tests.factories.core import NomenclatureFactory
    type_site = NomenclatureFactory()
    precedent = None
    for i in range(n):
        site = SiteFactory(id_type_site=type_site)
        CorOgSiteFactory(id_site=site, uuid_og=organisme)
        plan = PlanGestionFactory()
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        membre = RoleFactory(id_organisme=organisme)
        CorRoleSiteFactory(id_role=membre, id_site=site)
        plan.referents.add(membre)
        if precedent is not None:          # chaîne de rangs : next_rang_plan renseigné
            type(plan).objects.filter(pk=precedent.pk).update(next_rang_plan=plan)
        precedent = plan


def _requetes(client, adresse):
    with CaptureQueriesContext(connection) as requetes:
        reponse = client.get(adresse, {'page_size': 100})
    assert reponse.status_code == 200, reponse.content[:200]
    return len(requetes)


@pytest.mark.parametrize('liste', sorted(LISTES))
def test_requetes_independantes_du_nombre_de_lignes(liste):
    organisme = OrganismeFactory()
    client = APIClient()
    client.force_authenticate(SuperAdminFactory(id_organisme=organisme))
    _jeu(3, organisme)
    peu = _requetes(client, LISTES[liste])
    _jeu(12, organisme)
    beaucoup = _requetes(client, LISTES[liste])
    assert beaucoup <= peu + 2, f'{liste} : {peu} requêtes pour 3 lignes, {beaucoup} pour 15'
