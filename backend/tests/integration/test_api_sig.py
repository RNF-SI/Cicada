"""
API des couches SIG (extension QGIS) — `apps.plans.sig`.

Ce qui compte : les droits sont exactement ceux de l'application. Un site, un
plan ou une emprise réalisée que l'utilisateur ne voit pas à l'écran ne sort
pas non plus vers QGIS.
"""
import pytest
from django.contrib.gis.geos import LineString, MultiPolygon, Point, Polygon
from rest_framework.test import APIClient

from apps.plans.models import CorRolePlan
from tests.factories import CorRoleSiteFactory, SiteFactory, SuperAdminFactory, UserFactory
from tests.factories.enjeux import (
    EnjeuFactory, IndicateurFactory, MetriqueFactory, NiveauExigenceFactory, NomenclatureTypeIndicateurFactory,
    ObjectifLongTermeFactory,
    OperationAnneeFactory, OperationFactory, RealisationOperationAnneeFactory,
)
from tests.factories.plans import PlanGestionFactory, PlanGestionValideFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def carre(x, y, d=0.01):
    return MultiPolygon(Polygon(((x, y), (x + d, y), (x + d, y + d), (x, y + d), (x, y)), srid=4326), srid=4326)


def client_de(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def plan_complet():
    """Plan avec site, enjeu cartographié, action (ligne) programmée et réalisée."""
    site = SiteFactory()
    plan = PlanGestionValideFactory(sites=[site])
    enjeu = EnjeuFactory(id_pg=plan, geom=carre(2, 46))
    ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=enjeu))
    # Type fixé : la fabrique fait tourner ETAT / PRESSION / REPONSE selon l'ordre
    # des tests, et une action ne se rattache à ses enjeux que par un indicateur d'état.
    etat = NomenclatureTypeIndicateurFactory(cd_nomenclature='ETAT', mnemonique='ETAT', label='État')
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=ne, type_indicateur=etat))
    action = OperationFactory(metriques=[metrique], geom=LineString((2, 46), (2.01, 46.01), srid=4326))
    annee = OperationAnneeFactory(id_operation=action, annee=2025, geom=Point(2, 46, srid=4326))
    RealisationOperationAnneeFactory(id_operation_annee=annee, geom_realisee=carre(2, 46, 0.005))
    return {'site': site, 'plan': plan, 'enjeu': enjeu, 'action': action}


def couches(reponse):
    return {c['id']: c['entites']['features'] for c in reponse.json()['couches']}


class TestAccueil:
    def test_contrat(self):
        corps = client_de(UserFactory()).get('/api/sig/').json()
        assert corps['version'] == 1
        assert [c['id'] for c in corps['couches']][:2] == ['sites', 'perimetre']

    def test_connexion_exigee(self):
        for chemin in ('/api/sig/', '/api/sig/sites/', '/api/sig/plans/', '/api/sig/plans/1/'):
            assert APIClient().get(chemin).status_code == 401


class TestSites:
    def test_seuls_les_sites_visibles(self):
        user = UserFactory()
        mien = SiteFactory()
        SiteFactory()  # hors périmètre
        CorRoleSiteFactory(id_role=user, id_site=mien)
        corps = client_de(user).get('/api/sig/sites/').json()
        assert corps['type'] == 'FeatureCollection'
        assert [f['properties']['id_site'] for f in corps['features']] == [mien.id_site]
        assert corps['features'][0]['geometry']['type'] == 'MultiPolygon'

    def test_super_admin_voit_tout(self):
        SiteFactory(), SiteFactory()
        assert len(client_de(SuperAdminFactory()).get('/api/sig/sites/').json()['features']) >= 2


class TestPlans:
    def test_liste_bornee_et_filtrable_par_site(self, plan_complet):
        user = UserFactory()
        CorRoleSiteFactory(id_role=user, id_site=plan_complet['site'])
        PlanGestionFactory(sites=[SiteFactory()])  # hors périmètre
        client = client_de(user)
        assert [p['id_pg'] for p in client.get('/api/sig/plans/').json()] == [plan_complet['plan'].id_pg]
        par_site = client.get('/api/sig/plans/', {'site': plan_complet['site'].id_site}).json()
        assert par_site[0]['sites'] == [{'id_site': plan_complet['site'].id_site,
                                         'nom': plan_complet['site'].nom_site}]
        assert client.get('/api/sig/plans/', {'site': 'x'}).status_code == 400

    def test_plan_valide_d_une_autre_structure_introuvable(self, plan_complet):
        """Pas de lecture d'exploration (#683) : 404, comme un plan inexistant."""
        reponse = client_de(UserFactory()).get(f"/api/sig/plans/{plan_complet['plan'].id_pg}/")
        assert reponse.status_code == 404

    def test_couches_d_un_plan(self, plan_complet):
        user = UserFactory()
        CorRoleSiteFactory(id_role=user, id_site=plan_complet['site'])
        reponse = client_de(user).get(f"/api/sig/plans/{plan_complet['plan'].id_pg}/")
        assert reponse.status_code == 200
        c = couches(reponse)
        assert [f['properties']['id_site'] for f in c['sites']] == [plan_complet['site'].id_site]
        # Calculé depuis les sites du plan quand il n'est pas saisi.
        assert [f['properties']['id_pg'] for f in c['perimetre']] == [plan_complet['plan'].id_pg]
        assert c['enjeux'][0]['properties']['code'] == 'Enjeu 1'
        action = c['actions'][0]
        assert action['geometry']['type'] == 'LineString'
        assert action['properties']['id_operation'] == plan_complet['action'].id_operation
        assert action['properties']['enjeux'] == 'Enjeu 1'
        assert c['actions_annees'][0]['properties']['annee'] == 2025
        assert c['actions_annees'][0]['geometry']['type'] == 'Point'
        # Rattaché à un site du plan : lecture des suivis (#740).
        assert c['realisations'][0]['properties']['annee'] == 2025

    def test_membre_du_plan_sans_site_ne_lit_pas_les_suivis_d_un_redacteur_externe(self, plan_complet):
        redacteur = UserFactory(role_level='redacteur')
        plan_complet['plan'].referents.add(redacteur)
        c = couches(client_de(redacteur).get(f"/api/sig/plans/{plan_complet['plan'].id_pg}/"))
        assert 'actions' in c and 'realisations' not in c  # #700

    def test_membre_du_plan_lit_les_suivis(self, plan_complet):
        membre = UserFactory()
        CorRolePlan.objects.create(id_role=membre, plan_de_gestion=plan_complet['plan'])
        assert 'realisations' in couches(client_de(membre).get(f"/api/sig/plans/{plan_complet['plan'].id_pg}/"))
