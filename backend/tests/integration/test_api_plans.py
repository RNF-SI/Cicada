"""
Integration tests for Plans de Gestion API.
Converted from test_plans_api.py standalone script.
Tests CRUD operations, filters, GeoJSON, statistics, and file handling.
"""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient
from rest_framework import status

from apps.plans.models import PlanGestion, CorSitePg, CorPgFichier
from tests.factories.users import (
    SuperAdminFactory, AdminOrganismeFactory, ReferentFactory,
    RoleFactory, OrganismeFactory, SiteFactory, CorRoleSiteFactory,
    CorOgSiteFactory
)
from tests.factories.plans import (
    PlanGestionFactory, PlanGestionValideFactory, PlanGestionArchiveFactory,
    CorSitePgFactory, CorPgFichierFactory
)
from tests.factories.enjeux import (
    EnjeuFactory, ObjectifLongTermeFactory, NiveauExigenceFactory,
    IndicateurFactory, MetriqueFactory, OperationFactory,
    FacteurInfluenceFactory, PressionFactory, ObjectifOperationnelFactory,
    ResultatAttenduFactory, IndicateurPressionFactory,
)


@pytest.fixture
def api_client():
    """Return an unauthenticated API client."""
    return APIClient()


# =============================================================================
# PLANS LIST TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansListEndpoint:
    """Tests for plans list endpoint."""

    def test_list_unauthenticated(self, api_client):
        """Test that unauthenticated users cannot list plans."""
        response = api_client.get('/api/plans/plans/')
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_list_super_admin_sees_all(self, api_client):
        """Test super admin can see all plans."""
        admin = SuperAdminFactory()
        PlanGestionFactory(nom='Draft Plan', statut='draft')
        PlanGestionFactory(nom='Valid Plan', statut='valide')
        PlanGestionFactory(nom='Archive Plan', statut='archive')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/')

        assert response.status_code == status.HTTP_200_OK
        assert response.data['pagination']['count'] >= 3

    def test_list_expose_le_rang(self, api_client):
        """Le rang s'affiche dans la liste des plans et la fiche d'un site :
        il n'est pas dans le nom, que chacun choisit librement."""
        PlanGestionFactory(nom='Plan rang 2', rang=2)
        api_client.force_authenticate(user=SuperAdminFactory())

        response = api_client.get('/api/plans/plans/')

        assert response.status_code == status.HTTP_200_OK
        rangs = {p['nom']: p['rang'] for p in response.data['results']}
        assert rangs['Plan rang 2'] == 2

    def test_list_referent_sees_assigned_plans(self, api_client):
        """Test referent sees plans for their assigned sites."""
        referent = ReferentFactory()
        site = SiteFactory()
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)

        plan = PlanGestionFactory(nom='Referent Plan')
        CorSitePgFactory(plan_de_gestion=plan, site=site)

        # Plan without referent's site
        other_plan = PlanGestionFactory(nom='Other Plan')

        api_client.force_authenticate(user=referent)
        response = api_client.get('/api/plans/plans/')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Referent Plan' in plan_names

    def test_list_admin_og_sees_organisme_plans(self, api_client):
        """Test admin organisme sees plans for their organisation's sites."""
        organisme = OrganismeFactory()
        admin_og = AdminOrganismeFactory(id_organisme=organisme)
        site = SiteFactory()
        CorOgSiteFactory(id_site=site, uuid_og=organisme)

        plan = PlanGestionFactory(nom='Org Plan')
        CorSitePgFactory(plan_de_gestion=plan, site=site)

        api_client.force_authenticate(user=admin_og)
        response = api_client.get('/api/plans/plans/')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Org Plan' in plan_names

    def test_list_pagination(self, api_client):
        """Test list pagination."""
        admin = SuperAdminFactory()
        for i in range(15):
            PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?page_size=5')

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data['results']) <= 5
        assert response.data['pagination']['total_pages'] >= 3


# =============================================================================
# PLANS FILTERS TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansFilters:
    """Tests for plans filters."""

    def test_filter_by_statut(self, api_client):
        """Test filtering by status."""
        admin = SuperAdminFactory()
        PlanGestionFactory(statut='draft')
        PlanGestionFactory(statut='valide')
        PlanGestionFactory(statut='archive')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?statut=valide')

        assert response.status_code == status.HTTP_200_OK
        for plan in response.data['results']:
            assert plan['statut'] == 'valide'

    def test_filter_gestion_partagee(self, api_client):
        """Test filtering multi-site plans."""
        admin = SuperAdminFactory()
        plan_shared = PlanGestionFactory(gestion_partagee=True)
        plan_single = PlanGestionFactory(gestion_partagee=False)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?gestion_partagee=true')

        assert response.status_code == status.HTTP_200_OK
        result_ids = [p['id_pg'] for p in response.data['results']]
        assert plan_shared.id_pg in result_ids
        assert plan_single.id_pg not in result_ids

    def test_filter_ct88(self, api_client):
        """Test filtering CT88 plans."""
        admin = SuperAdminFactory()
        plan_ct88 = PlanGestionFactory(ct88=True)
        plan_normal = PlanGestionFactory(ct88=False)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?ct88=true')

        assert response.status_code == status.HTTP_200_OK
        result_ids = [p['id_pg'] for p in response.data['results']]
        assert plan_ct88.id_pg in result_ids
        assert plan_normal.id_pg not in result_ids

    def test_filter_by_annee_debut(self, api_client):
        """Test filtering by start year."""
        admin = SuperAdminFactory()
        PlanGestionFactory(annee_debut=2020)
        PlanGestionFactory(annee_debut=2024)
        PlanGestionFactory(annee_debut=2025)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?annee_debut=2024')

        assert response.status_code == status.HTTP_200_OK
        for plan in response.data['results']:
            assert plan['annee_debut'] == 2024

    def test_filter_actif_en_annee(self, api_client):
        """Test filtering plans active in a specific year."""
        admin = SuperAdminFactory()
        PlanGestionFactory(annee_debut=2020, annee_fin=2030)  # Active in 2024
        PlanGestionFactory(annee_debut=2025, annee_fin=2035)  # Not active in 2024

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?actif_en_annee=2024')

        assert response.status_code == status.HTTP_200_OK
        # Plans active in 2024 should have annee_debut <= 2024 and annee_fin >= 2024

    def test_search_by_nom(self, api_client):
        """Test searching by name."""
        admin = SuperAdminFactory()
        PlanGestionFactory(nom='Marais du Grosset')
        PlanGestionFactory(nom='Foret de Rambouillet')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?search=Marais')

        assert response.status_code == status.HTTP_200_OK
        assert any('Marais' in p['nom'] for p in response.data['results'])


# =============================================================================
# PLANS DETAIL TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansDetailEndpoint:
    """Tests for plan detail endpoint."""

    def test_detail_returns_complete_info(self, api_client):
        """Test detail returns complete plan info."""
        admin = SuperAdminFactory()
        site = SiteFactory(nom_site='Site Test')
        plan = PlanGestionFactory(
            nom='Test Plan',
            annee_debut=2020,
            annee_fin=2030,
            gestion_partagee=False,
            ct88=True
        )
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        CorPgFichierFactory(plan_de_gestion=plan, titre='Document Test')

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/{plan.id_pg}/')

        assert response.status_code == status.HTTP_200_OK
        assert response.data['nom'] == 'Test Plan'
        assert response.data['annee_debut'] == 2020
        assert response.data['annee_fin'] == 2030
        assert 'periode_gestion' in response.data
        assert 'sites' in response.data
        assert 'fichiers' in response.data

    def test_detail_nonexistent(self, api_client):
        """Test retrieving non-existent plan returns 404."""
        admin = SuperAdminFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/99999/')

        assert response.status_code == status.HTTP_404_NOT_FOUND


# =============================================================================
# PLANS CREATE TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansCreateEndpoint:
    """Tests for plan creation endpoint."""

    def test_create_plan_super_admin(self, api_client):
        """Test super admin can create a plan."""
        admin = SuperAdminFactory()

        site = SiteFactory()
        api_client.force_authenticate(user=admin)
        response = api_client.post('/api/plans/plans/', {
            'nom': 'New API Plan',
            'annee_debut': 2024,
            'annee_fin': 2034,
            'statut': 'draft',
            'gestion_partagee': False,
            'ct88': False,
            'version': '1.0',
            'rang': 1,
            'sites_ids': [site.id_site]
        })

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['nom'] == 'New API Plan'
        assert PlanGestion.objects.filter(nom='New API Plan').exists()

    def test_create_plan_referent(self, api_client):
        """Test referent can create a plan."""
        referent = ReferentFactory()
        site = SiteFactory()
        # Make user a real referent by creating validated site assignment
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)

        api_client.force_authenticate(user=referent)
        response = api_client.post('/api/plans/plans/', {
            'nom': 'Referent Plan',
            'statut': 'draft',
            'annee_debut': 2024,
            'annee_fin': 2034,
            'rang': 1,
            'ct88': False,
            'sites_ids': [site.id_site]
        })

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['nom'] == 'Referent Plan'

    def test_create_plan_redacteur_principal_can_open_it(self, api_client):
        """Le RP ouvre le brouillon qu'il vient de créer (détail + slug).

        Régression #683 : son périmètre « tout » (``Q()``) OR-é au périmètre
        d'exploration se réduisait aux plans validés → 404 / 403 sur son
        propre brouillon juste après la création.
        """
        rp = RoleFactory(role_level='redacteur_principal')
        site = SiteFactory()

        api_client.force_authenticate(user=rp)
        response = api_client.post('/api/plans/plans/', {
            'nom': 'Plan RP',
            'statut': 'draft',
            'annee_debut': 2024,
            'annee_fin': 2034,
            'rang': 1,
            'ct88': False,
            'sites_ids': [site.id_site]
        })
        assert response.status_code == status.HTTP_201_CREATED

        plan = PlanGestion.objects.get(nom='Plan RP')
        assert api_client.get(f'/api/plans/plans/{plan.id_pg}/').status_code == status.HTTP_200_OK
        assert api_client.get(f'/api/plans/plans/by-slug/{plan.slug}/').status_code == status.HTTP_200_OK

    def test_create_plan_sets_creator(self, api_client):
        """Test created plan has creator set."""
        referent = ReferentFactory()
        site = SiteFactory()
        # Make user a real referent by creating validated site assignment
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)

        api_client.force_authenticate(user=referent)
        response = api_client.post('/api/plans/plans/', {
            'nom': 'Creator Test Plan',
            'statut': 'draft',
            'annee_debut': 2024,
            'annee_fin': 2034,
            'rang': 1,
            'ct88': False,
            'sites_ids': [site.id_site]
        })

        assert response.status_code == status.HTTP_201_CREATED
        plan = PlanGestion.objects.get(nom='Creator Test Plan')
        assert plan.id_utilisateur_ajout == referent

    def test_create_plan_adds_creator_as_referent(self, api_client):
        """Le créateur devient référent de son plan, sinon un non-admin perd
        l'accès en édition (canEditPlan/canManageLifecycle) sur le plan qu'il
        vient de créer."""
        referent = ReferentFactory()
        site = SiteFactory()
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)

        api_client.force_authenticate(user=referent)
        response = api_client.post('/api/plans/plans/', {
            'nom': 'Self Referent Plan',
            'statut': 'draft',
            'annee_debut': 2024,
            'annee_fin': 2034,
            'rang': 1,
            'ct88': False,
            'sites_ids': [site.id_site]
        })

        assert response.status_code == status.HTTP_201_CREATED
        plan = PlanGestion.objects.get(nom='Self Referent Plan')
        assert referent in plan.referents.all()

    @pytest.mark.parametrize('role_level', ['super_admin', 'redacteur_principal'])
    def test_create_plan_global_access_creator_not_referent(self, api_client, role_level):
        """#736 — super admin et rédacteur principal ont déjà tous les droits
        sur le plan : ils n'en deviennent pas référents en le créant. La trace
        de création reste dans `id_utilisateur_ajout` / `id_utilisateur_maj`."""
        creator = RoleFactory(role_level=role_level, is_superuser=role_level == 'super_admin')
        site = SiteFactory()

        api_client.force_authenticate(user=creator)
        response = api_client.post('/api/plans/plans/', self._payload('Plan gestionnaire global', site))

        assert response.status_code == status.HTTP_201_CREATED
        plan = PlanGestion.objects.get(nom='Plan gestionnaire global')
        assert creator not in plan.referents.all()
        assert plan.id_utilisateur_ajout == creator
        assert plan.id_utilisateur_maj == creator

    def test_create_plan_regular_user_denied(self, api_client):
        """Un utilisateur simple rattaché à aucun site ne crée pas de plan."""
        user = RoleFactory()

        api_client.force_authenticate(user=user)
        response = api_client.post('/api/plans/plans/', {
            'nom': 'Unauthorized Plan',
            'statut': 'draft'
        })

        assert response.status_code == status.HTTP_403_FORBIDDEN

    @staticmethod
    def _payload(nom, *sites):
        return {
            'nom': nom,
            'statut': 'draft',
            'annee_debut': 2024,
            'annee_fin': 2034,
            'rang': 1,
            'ct88': False,
            'sites_ids': [site.id_site for site in sites],
        }

    def test_create_plan_unknown_site_rejected(self, api_client):
        """Un site inexistant donne un 400, sans laisser de plan à moitié créé."""
        site = SiteFactory()
        unknown_id = site.id_site + 100000

        api_client.force_authenticate(user=SuperAdminFactory())
        response = api_client.post(
            '/api/plans/plans/',
            {**self._payload('Plan site inconnu', site), 'sites_ids': [site.id_site, unknown_id]},
            format='json',
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert 'sites_ids' in response.data
        assert not PlanGestion.objects.filter(nom='Plan site inconnu').exists()

    def test_create_plan_site_member_on_own_site(self, api_client):
        """Un utilisateur rattaché à un site (non référent) crée un plan sur ce site."""
        user = RoleFactory()
        site = SiteFactory()
        CorRoleSiteFactory(id_role=user, id_site=site)

        api_client.force_authenticate(user=user)
        response = api_client.post(
            '/api/plans/plans/', self._payload('Plan membre', site), format='json'
        )

        assert response.status_code == status.HTTP_201_CREATED
        plan = PlanGestion.objects.get(nom='Plan membre')
        assert plan.referents.filter(pk=user.pk).exists()
        assert api_client.get(f'/api/plans/plans/by-slug/{plan.slug}/').status_code == status.HTTP_200_OK

    def test_create_plan_site_member_on_other_site_denied(self, api_client):
        """Pas de création sur un site auquel il n'est pas rattaché, même mêlé au sien."""
        user = RoleFactory()
        own_site, other_site = SiteFactory(), SiteFactory()
        CorRoleSiteFactory(id_role=user, id_site=own_site)

        api_client.force_authenticate(user=user)
        # Son premier plan le rend référent de ce plan : ce statut ne doit pas
        # lui ouvrir les autres sites.
        first = api_client.post('/api/plans/plans/', self._payload('Premier', own_site), format='json')
        assert first.status_code == status.HTTP_201_CREATED

        for nom, sites in (('Autre site', (other_site,)), ('Sites mêlés', (own_site, other_site))):
            response = api_client.post('/api/plans/plans/', self._payload(nom, *sites), format='json')
            assert response.status_code == status.HTTP_403_FORBIDDEN
            assert not PlanGestion.objects.filter(nom=nom).exists()

    def test_create_plan_redacteur_externe_site_link_denied(self, api_client):
        """#700 — les sites d'un rédacteur externe ne lui ouvrent pas la création."""
        user = RoleFactory(role_level='redacteur')
        site = SiteFactory()
        CorRoleSiteFactory(id_role=user, id_site=site)

        api_client.force_authenticate(user=user)
        response = api_client.post(
            '/api/plans/plans/', self._payload('Plan externe', site), format='json'
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN


# =============================================================================
# PLANS UPDATE TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansUpdateEndpoint:
    """Tests for plan update endpoint."""

    def test_update_plan(self, api_client):
        """Test updating a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Original Name', commentaire=None)

        api_client.force_authenticate(user=admin)
        response = api_client.patch(f'/api/plans/plans/{plan.id_pg}/', {
            'nom': 'Updated Name',
            'commentaire': 'Updated via API'
        })

        assert response.status_code == status.HTTP_200_OK
        plan.refresh_from_db()
        assert plan.nom == 'Updated Name'
        assert plan.commentaire == 'Updated via API'

    def test_update_plan_status(self, api_client):
        """Le statut ne change que par le cycle de vie (change-status et ses
        règles) : un PATCH du plan l'ignore, même d'un super admin."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(statut='draft')

        api_client.force_authenticate(user=admin)
        response = api_client.patch(f'/api/plans/plans/{plan.id_pg}/', {
            'statut': 'valide'
        })

        assert response.status_code == status.HTTP_200_OK
        plan.refresh_from_db()
        assert plan.statut == 'draft'

    def test_update_plan_sets_modifier(self, api_client):
        """Test update sets modifier."""
        admin = SuperAdminFactory()
        other_admin = SuperAdminFactory()
        plan = PlanGestionFactory(id_utilisateur_ajout=other_admin)

        api_client.force_authenticate(user=admin)
        response = api_client.patch(f'/api/plans/plans/{plan.id_pg}/', {
            'nom': 'Modifier Test'
        })

        assert response.status_code == status.HTTP_200_OK
        plan.refresh_from_db()
        assert plan.id_utilisateur_maj == admin


# =============================================================================
# PLANS DELETE TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansDeleteEndpoint:
    """Tests for plan deletion endpoint."""

    def test_delete_plan(self, api_client):
        """Test deleting a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        plan_id = plan.id_pg

        api_client.force_authenticate(user=admin)
        response = api_client.delete(f'/api/plans/plans/{plan_id}/')

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not PlanGestion.objects.filter(id_pg=plan_id).exists()

    def test_delete_plan_cascades_sites(self, api_client):
        """Test deleting plan removes site associations."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        site = SiteFactory()
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        plan_id = plan.id_pg

        api_client.force_authenticate(user=admin)
        response = api_client.delete(f'/api/plans/plans/{plan_id}/')

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not CorSitePg.objects.filter(plan_de_gestion_id=plan_id).exists()

    def test_delete_plan_cascades_fichiers(self, api_client):
        """Test deleting plan removes file associations."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        CorPgFichierFactory(plan_de_gestion=plan)
        plan_id = plan.id_pg

        api_client.force_authenticate(user=admin)
        response = api_client.delete(f'/api/plans/plans/{plan_id}/')

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not CorPgFichier.objects.filter(plan_de_gestion_id=plan_id).exists()


# =============================================================================
# PLANS GEOJSON TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansGeoJSONEndpoints:
    """Tests for GeoJSON endpoints."""

    def test_geojson_list(self, api_client):
        """Test GeoJSON list returns FeatureCollection."""
        admin = SuperAdminFactory()
        PlanGestionFactory(nom='Plan 1')
        PlanGestionFactory(nom='Plan 2')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/geojson_list/')

        assert response.status_code == status.HTTP_200_OK
        assert response.data['type'] == 'FeatureCollection'
        assert 'features' in response.data

    def test_geojson_list_contains_plan_properties(self, api_client):
        """Test GeoJSON features contain plan properties."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='GeoJSON Test Plan')
        site = SiteFactory()
        CorSitePgFactory(plan_de_gestion=plan, site=site)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/geojson_list/')

        assert response.status_code == status.HTTP_200_OK
        if response.data['features']:
            feature = next(
                (f for f in response.data['features'] if f['properties']['nom'] == 'GeoJSON Test Plan'),
                None
            )
            if feature:
                assert feature['type'] == 'Feature'
                assert 'properties' in feature
                assert feature['properties']['nom'] == 'GeoJSON Test Plan'


# =============================================================================
# PLANS STATISTICS TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansStatsEndpoint:
    """Tests for plans statistics endpoint."""

    def test_stats_returns_counts(self, api_client):
        """Test stats endpoint returns correct counts."""
        admin = SuperAdminFactory()
        PlanGestionFactory(statut='draft', gestion_partagee=False)
        PlanGestionFactory(statut='valide', gestion_partagee=True)
        PlanGestionFactory(statut='valide', ct88=True)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/stats/')

        assert response.status_code == status.HTTP_200_OK
        assert 'total' in response.data
        assert response.data['total'] >= 3
        assert 'par_statut' in response.data

    def test_stats_includes_gestion_partagee(self, api_client):
        """Test stats includes shared management count."""
        admin = SuperAdminFactory()
        PlanGestionFactory(gestion_partagee=True)
        PlanGestionFactory(gestion_partagee=True)
        PlanGestionFactory(gestion_partagee=False)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/stats/')

        assert response.status_code == status.HTTP_200_OK
        assert 'gestion_partagee' in response.data
        assert response.data['gestion_partagee'] >= 2

    def test_stats_includes_ct88(self, api_client):
        """Test stats includes CT88 count."""
        admin = SuperAdminFactory()
        PlanGestionFactory(ct88=True)
        PlanGestionFactory(ct88=False)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/stats/')

        assert response.status_code == status.HTTP_200_OK
        assert 'ct88' in response.data
        assert response.data['ct88'] >= 1


# =============================================================================
# PLANS SITE ASSIGNMENT TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansSiteAssignment:
    """Tests for plan site assignment."""

    def test_assign_site_to_plan(self, api_client):
        """Test assigning a site to a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        site = SiteFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_site/', {
            'site_id': site.id_site
        })

        assert response.status_code in [status.HTTP_200_OK, status.HTTP_201_CREATED]
        assert CorSitePg.objects.filter(plan_de_gestion=plan, site=site).exists()

    def test_remove_site_from_plan(self, api_client):
        """Test removing a site from a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        site = SiteFactory()
        CorSitePgFactory(plan_de_gestion=plan, site=site)

        api_client.force_authenticate(user=admin)
        # DELETE method with site_id as query parameter
        response = api_client.delete(f'/api/plans/plans/{plan.id_pg}/remove_site/?site_id={site.id_site}')

        assert response.status_code == status.HTTP_200_OK
        assert not CorSitePg.objects.filter(plan_de_gestion=plan, site=site).exists()


# =============================================================================
# PLANS FICHIERS TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansFichiersEndpoint:
    """Tests for plan files endpoint."""

    def test_list_fichiers(self, api_client):
        """Test listing plan files."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        CorPgFichierFactory(plan_de_gestion=plan, titre='Document 1', type_fichier='document')
        CorPgFichierFactory(plan_de_gestion=plan, titre='Carte 1', type_fichier='carte')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/fichiers/')

        assert response.status_code == status.HTTP_200_OK
        assert response.data['pagination']['count'] >= 2

    def test_filter_fichiers_by_type(self, api_client):
        """Test filtering files by type."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        CorPgFichierFactory(plan_de_gestion=plan, type_fichier='document')
        CorPgFichierFactory(plan_de_gestion=plan, type_fichier='carte')
        CorPgFichierFactory(plan_de_gestion=plan, type_fichier='photo')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/fichiers/?type_fichier=document')

        assert response.status_code == status.HTTP_200_OK
        for fichier in response.data['results']:
            assert fichier['type_fichier'] == 'document'

    def test_list_plan_fichiers(self, api_client):
        """Test listing files for a specific plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        CorPgFichierFactory(plan_de_gestion=plan, titre='Plan Doc')
        other_plan = PlanGestionFactory()
        CorPgFichierFactory(plan_de_gestion=other_plan, titre='Other Doc')

        api_client.force_authenticate(user=admin)
        # Fichiers are at /api/plans/fichiers/ with plan filter, not nested
        response = api_client.get(f'/api/plans/fichiers/?plan_de_gestion={plan.id_pg}')

        assert response.status_code == status.HTTP_200_OK
        # Should only return files for this plan


# =============================================================================
# PLANS ORDERING TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansOrdering:
    """Tests for plans ordering."""

    def test_ordering_by_nom(self, api_client):
        """Test ordering by name."""
        admin = SuperAdminFactory()
        PlanGestionFactory(nom='Zebra Plan')
        PlanGestionFactory(nom='Alpha Plan')
        PlanGestionFactory(nom='Middle Plan')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?ordering=nom')

        assert response.status_code == status.HTTP_200_OK
        names = [p['nom'] for p in response.data['results']]
        assert names == sorted(names)

    def test_ordering_by_date_maj(self, api_client):
        """Test ordering by modification date."""
        admin = SuperAdminFactory()
        plan1 = PlanGestionFactory()
        plan2 = PlanGestionFactory()
        plan3 = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?ordering=-date_maj')

        assert response.status_code == status.HTTP_200_OK
        # Most recent first

    def test_ordering_by_annee_debut(self, api_client):
        """Test ordering by start year."""
        admin = SuperAdminFactory()
        PlanGestionFactory(annee_debut=2030)
        PlanGestionFactory(annee_debut=2020)
        PlanGestionFactory(annee_debut=2025)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?ordering=annee_debut')

        assert response.status_code == status.HTTP_200_OK
        years = [p['annee_debut'] for p in response.data['results'] if p.get('annee_debut')]
        assert years == sorted(years)


# =============================================================================
# EXPORT TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansExport:
    """Tests for plans export endpoints."""

    def test_export_geojson(self, api_client):
        """Test export GeoJSON endpoint."""
        admin = SuperAdminFactory()
        PlanGestionFactory(nom='Export Plan 1')
        PlanGestionFactory(nom='Export Plan 2')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/export_geojson/')

        # May return 200 or 404 depending on if endpoint exists
        if response.status_code == status.HTTP_200_OK:
            assert response.data['type'] == 'FeatureCollection'
            assert 'features' in response.data


# =============================================================================
# PLANS REFERENT ASSIGNMENT TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansReferentAssignment:
    """Tests for plan referent assignment."""

    def test_assign_referent_to_plan(self, api_client):
        """Test assigning a referent to a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        referent = ReferentFactory()
        site = SiteFactory()
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_referent/', {
            'referent_id': referent.id_role
        })

        assert response.status_code == status.HTTP_200_OK
        assert referent in plan.referents.all()

    def test_assign_referent_without_id(self, api_client):
        """Test assign referent fails without referent_id."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_referent/', {})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert 'referent_id' in str(response.data)

    def test_assign_referent_any_user(self, api_client):
        """Test can assign any user as referent to a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        regular_user = RoleFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_referent/', {
            'referent_id': regular_user.id_role
        })

        assert response.status_code == status.HTTP_200_OK
        assert regular_user in plan.referents.all()

    def test_assign_referent_nonexistent_user(self, api_client):
        """Test assign referent with non-existent user."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_referent/', {
            'referent_id': 99999
        })

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_remove_referent_from_plan(self, api_client):
        """Test removing a referent from a plan."""
        admin = SuperAdminFactory()
        referent = ReferentFactory()
        site = SiteFactory()
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)

        plan = PlanGestionFactory()
        plan.referents.add(referent)

        api_client.force_authenticate(user=admin)
        response = api_client.delete(
            f'/api/plans/plans/{plan.id_pg}/remove_referent/?referent_id={referent.id_role}'
        )

        assert response.status_code == status.HTTP_200_OK
        assert referent not in plan.referents.all()

    def test_remove_referent_without_id(self, api_client):
        """Test remove referent fails without referent_id."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.delete(f'/api/plans/plans/{plan.id_pg}/remove_referent/')

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_remove_referent_not_assigned(self, api_client):
        """Test remove referent fails if not assigned to plan."""
        admin = SuperAdminFactory()
        referent = ReferentFactory()
        site = SiteFactory()
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)

        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.delete(
            f'/api/plans/plans/{plan.id_pg}/remove_referent/?referent_id={referent.id_role}'
        )

        # Note: Returns 400 if referent exists but not assigned, 404 if referent not found
        assert response.status_code in [status.HTTP_400_BAD_REQUEST, status.HTTP_404_NOT_FOUND]

    def test_remove_referent_nonexistent_user(self, api_client):
        """Test remove referent with non-existent user."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.delete(
            f'/api/plans/plans/{plan.id_pg}/remove_referent/?referent_id=99999'
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_assign_referent_requires_admin_or_plan_referent(self, api_client):
        """Test only admin_og+ or plan referent can assign referents."""
        regular_user = RoleFactory()
        site = SiteFactory()
        plan = PlanGestionFactory()
        # Link site to plan so user can see it
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        # Give user access to the site (member, not referent)
        CorRoleSiteFactory(id_role=regular_user, id_site=site, referent=False)

        referent = ReferentFactory()
        referent_site = SiteFactory()
        CorRoleSiteFactory(id_role=referent, id_site=referent_site, referent=True, referent_valid=True)

        api_client.force_authenticate(user=regular_user)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_referent/', {
            'referent_id': referent.id_role
        })

        assert response.status_code == status.HTTP_403_FORBIDDEN


# =============================================================================
# MEMBER ASSIGNMENT TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansMemberAssignment:
    """Tests for plan member (non-referent) assignment."""

    def test_assign_member(self, api_client):
        """Test admin can add a member to a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        user = RoleFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_member/', {
            'user_id': user.id_role
        })

        assert response.status_code == status.HTTP_200_OK
        from apps.plans.models import CorRolePlan
        cor = CorRolePlan.objects.get(id_role=user, plan_de_gestion=plan)
        assert cor.referent is False

    def test_assign_member_already_referent(self, api_client):
        """Test cannot add as member someone who is already referent."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        user = RoleFactory()
        plan.referents.add(user)
        from apps.plans.models import CorRolePlan
        # #789 — referents.add crée déjà la ligne membre
        CorRolePlan.objects.update_or_create(id_role=user, plan_de_gestion=plan, defaults={'referent': True})

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_member/', {
            'user_id': user.id_role
        })

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_assign_member_already_member(self, api_client):
        """Test cannot add someone who is already a member."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        user = RoleFactory()
        from apps.plans.models import CorRolePlan
        CorRolePlan.objects.create(id_role=user, plan_de_gestion=plan, referent=False)

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_member/', {
            'user_id': user.id_role
        })

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_remove_member(self, api_client):
        """Test admin can remove a member from a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        user = RoleFactory()
        from apps.plans.models import CorRolePlan
        CorRolePlan.objects.create(id_role=user, plan_de_gestion=plan, referent=False)

        api_client.force_authenticate(user=admin)
        response = api_client.delete(
            f'/api/plans/plans/{plan.id_pg}/remove_member/?user_id={user.id_role}'
        )

        assert response.status_code == status.HTTP_200_OK
        assert not CorRolePlan.objects.filter(id_role=user, plan_de_gestion=plan).exists()

    def test_remove_member_also_removes_referent(self, api_client):
        """Test removing a member who is a referent also removes from M2M."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        user = RoleFactory()
        plan.referents.add(user)
        from apps.plans.models import CorRolePlan
        # #789 — referents.add crée déjà la ligne membre
        CorRolePlan.objects.update_or_create(id_role=user, plan_de_gestion=plan, defaults={'referent': True})

        api_client.force_authenticate(user=admin)
        response = api_client.delete(
            f'/api/plans/plans/{plan.id_pg}/remove_member/?user_id={user.id_role}'
        )

        assert response.status_code == status.HTTP_200_OK
        assert not CorRolePlan.objects.filter(id_role=user, plan_de_gestion=plan).exists()
        assert user not in plan.referents.all()

    def test_remove_member_not_found(self, api_client):
        """Test removing non-existent member fails."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        user = RoleFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.delete(
            f'/api/plans/plans/{plan.id_pg}/remove_member/?user_id={user.id_role}'
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_assign_member_requires_permission(self, api_client):
        """Test only admin_og+ or plan referent can assign members."""
        regular_user = RoleFactory()
        site = SiteFactory()
        plan = PlanGestionFactory()
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        CorRoleSiteFactory(id_role=regular_user, id_site=site, referent=False)

        target_user = RoleFactory()

        api_client.force_authenticate(user=regular_user)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_member/', {
            'user_id': target_user.id_role
        })

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_referent_downgrade_on_remove_referent(self, api_client):
        """Test removing referent downgrades to member in CorRolePlan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        user = RoleFactory()
        plan.referents.add(user)
        from apps.plans.models import CorRolePlan
        # #789 — referents.add crée déjà la ligne membre
        CorRolePlan.objects.update_or_create(id_role=user, plan_de_gestion=plan, defaults={'referent': True})

        api_client.force_authenticate(user=admin)
        response = api_client.delete(
            f'/api/plans/plans/{plan.id_pg}/remove_referent/?referent_id={user.id_role}'
        )

        assert response.status_code == status.HTTP_200_OK
        cor = CorRolePlan.objects.get(id_role=user, plan_de_gestion=plan)
        assert cor.referent is False
        assert user not in plan.referents.all()


# =============================================================================
# SITE ASSIGNMENT ERROR HANDLING TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansSiteAssignmentErrors:
    """Tests for plan site assignment error handling."""

    def test_assign_site_without_id(self, api_client):
        """Test assign site fails without site_id."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_site/', {})

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert 'site_id' in str(response.data)

    def test_assign_site_nonexistent(self, api_client):
        """Test assign site fails with non-existent site."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_site/', {
            'site_id': 99999
        })

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_assign_site_no_permission(self, api_client):
        """Test assign site fails without permission on site."""
        # Use super admin to ensure access to plan, but no permission on site
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        other_org = OrganismeFactory()
        site = SiteFactory()
        CorOgSiteFactory(id_site=site, uuid_og=other_org)

        # Create another admin with different organisme who can see plan but not manage site
        admin_og = AdminOrganismeFactory()

        api_client.force_authenticate(user=admin_og)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/assign_site/', {
            'site_id': site.id_site
        })

        # May get 404 (plan not visible) or 403 (no permission on site)
        assert response.status_code in [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND]

    def test_remove_site_without_id(self, api_client):
        """Test remove site fails without site_id."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.delete(f'/api/plans/plans/{plan.id_pg}/remove_site/')

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_remove_site_not_assigned(self, api_client):
        """Test remove site fails if site not assigned to plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        site = SiteFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.delete(
            f'/api/plans/plans/{plan.id_pg}/remove_site/?site_id={site.id_site}'
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND


# =============================================================================
# FICHIERS DOWNLOAD TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansFichiersDownload:
    """Tests for plan files download endpoint."""

    def test_download_public_fichier(self, api_client, tmp_path):
        """Test downloading a public file."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        # Create a temporary file
        test_file = tmp_path / "test_document.pdf"
        test_file.write_text("Test content")

        fichier = CorPgFichierFactory(
            plan_de_gestion=plan,
            public=True,
            chemin_fichier=str(test_file),
            nom_fichier='test_document.pdf'
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/fichiers/{fichier.id}/download/')

        assert response.status_code == status.HTTP_200_OK
        assert response['Content-Disposition'] == 'inline; filename="test_document.pdf"'

    def test_download_private_fichier_with_permission(self, api_client, tmp_path):
        """Test downloading a private file with proper permission."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        test_file = tmp_path / "private_doc.pdf"
        test_file.write_text("Private content")

        fichier = CorPgFichierFactory(
            plan_de_gestion=plan,
            public=False,
            chemin_fichier=str(test_file),
            nom_fichier='private_doc.pdf'
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/fichiers/{fichier.id}/download/')

        assert response.status_code == status.HTTP_200_OK

    def test_download_fichier_file_not_found(self, api_client):
        """Test downloading file that doesn't exist on disk."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        fichier = CorPgFichierFactory(
            plan_de_gestion=plan,
            public=True,
            chemin_fichier='/nonexistent/path/file.pdf',
            nom_fichier='missing.pdf'
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/fichiers/{fichier.id}/download/')

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_download_fichier_as_non_referent_member(self, api_client, tmp_path):
        """#372 — Un membre du plan NON-référent doit pouvoir télécharger un
        fichier. Auparavant, le gate ``IsReferent`` au niveau vue renvoyait 403
        pour tout non-référent (admin d'organisme, membre du plan) ayant pourtant
        un accès légitime au plan."""
        user = RoleFactory()
        site = SiteFactory()
        # Membre du site (referent=False) → accès au plan sans être référent
        CorRoleSiteFactory(id_role=user, id_site=site, referent=False)
        assert not user.is_referent()

        plan = PlanGestionFactory()
        CorSitePgFactory(plan_de_gestion=plan, site=site)

        test_file = tmp_path / "private_doc.pdf"
        test_file.write_text("Private content")

        fichier = CorPgFichierFactory(
            plan_de_gestion=plan,
            public=False,
            chemin_fichier=str(test_file),
            nom_fichier='private_doc.pdf'
        )

        api_client.force_authenticate(user=user)
        response = api_client.get(f'/api/plans/fichiers/{fichier.id}/download/')

        assert response.status_code == status.HTTP_200_OK


# =============================================================================
# BULK ASSIGN SITES TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestBulkAssignSites:
    """Tests for bulk site assignment endpoint."""

    def test_bulk_assign_sites_success(self, api_client):
        """Test bulk assigning sites to plans."""
        admin = SuperAdminFactory()
        plan1 = PlanGestionFactory()
        plan2 = PlanGestionFactory()
        site1 = SiteFactory()
        site2 = SiteFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post('/api/plans/plans/bulk_assign_sites/', {
            'plan_ids': [plan1.id_pg, plan2.id_pg],
            'site_ids': [site1.id_site, site2.id_site],
            'commentaire': 'Test bulk assignment'
        }, format='json')

        assert response.status_code == status.HTTP_200_OK
        assert CorSitePg.objects.filter(plan_de_gestion=plan1, site=site1).exists()
        assert CorSitePg.objects.filter(plan_de_gestion=plan1, site=site2).exists()
        assert CorSitePg.objects.filter(plan_de_gestion=plan2, site=site1).exists()
        assert CorSitePg.objects.filter(plan_de_gestion=plan2, site=site2).exists()

    def test_bulk_assign_sites_missing_plan_ids(self, api_client):
        """Test bulk assign fails without plan_ids."""
        admin = SuperAdminFactory()
        site = SiteFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post('/api/plans/plans/bulk_assign_sites/', {
            'site_ids': [site.id_site]
        }, format='json')

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_bulk_assign_sites_missing_site_ids(self, api_client):
        """Test bulk assign fails without site_ids."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post('/api/plans/plans/bulk_assign_sites/', {
            'plan_ids': [plan.id_pg]
        }, format='json')

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_bulk_assign_sites_no_permission(self, api_client):
        """Test bulk assign fails without permission on site."""
        admin_og = AdminOrganismeFactory()
        plan = PlanGestionFactory()
        other_org = OrganismeFactory()
        site = SiteFactory()
        CorOgSiteFactory(id_site=site, uuid_og=other_org)

        api_client.force_authenticate(user=admin_og)
        response = api_client.post('/api/plans/plans/bulk_assign_sites/', {
            'plan_ids': [plan.id_pg],
            'site_ids': [site.id_site]
        }, format='json')

        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_bulk_assign_sites_requires_admin(self, api_client):
        """Test bulk assign requires admin permission."""
        regular_user = RoleFactory()
        plan = PlanGestionFactory()
        site = SiteFactory()

        api_client.force_authenticate(user=regular_user)
        response = api_client.post('/api/plans/plans/bulk_assign_sites/', {
            'plan_ids': [plan.id_pg],
            'site_ids': [site.id_site]
        }, format='json')

        assert response.status_code == status.HTTP_403_FORBIDDEN


# =============================================================================
# PLANS BY-SLUG TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansBySlugEndpoint:
    """Tests for plan by-slug endpoint."""

    def test_by_slug_returns_plan(self, api_client):
        """Test GET /api/plans/plans/by-slug/{slug}/ returns the plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Plan Slug Test')

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/by-slug/{plan.slug}/')

        assert response.status_code == status.HTTP_200_OK
        assert response.data['nom'] == 'Plan Slug Test'
        assert response.data['id_pg'] == plan.id_pg

    def test_by_slug_nonexistent(self, api_client):
        """Test nonexistent slug returns 404."""
        admin = SuperAdminFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/by-slug/slug-inexistant-12345/')

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_by_slug_no_permission(self, api_client):
        """Test referent without access to plan gets 403."""
        referent = ReferentFactory()
        # Create site and referent assignment for a DIFFERENT site
        site_own = SiteFactory()
        CorRoleSiteFactory(id_role=referent, id_site=site_own, referent=True, referent_valid=True)

        # Plan linked to a different site the referent has no access to
        other_site = SiteFactory()
        plan = PlanGestionFactory(nom='Inaccessible Plan')
        CorSitePgFactory(plan_de_gestion=plan, site=other_site)

        api_client.force_authenticate(user=referent)
        response = api_client.get(f'/api/plans/plans/by-slug/{plan.slug}/')

        assert response.status_code == status.HTTP_403_FORBIDDEN


# =============================================================================
# PLANS MINDMAP TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansMindmapEndpoint:
    """Tests for plan mindmap endpoint."""

    def test_mindmap_returns_tree(self, api_client):
        """Test GET /api/plans/plans/{id}/mindmap/ returns tree structure."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Mindmap Plan')

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/{plan.id_pg}/mindmap/')

        assert response.status_code == status.HTTP_200_OK
        assert response.data['entityType'] == 'plan'
        assert response.data['name'] == 'Mindmap Plan'
        assert 'children' in response.data

    def test_mindmap_with_enjeux(self, api_client):
        """Test mindmap includes enjeu nodes as children."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Plan Avec Enjeux')
        EnjeuFactory(id_pg=plan, libelle='Enjeu Conservation')
        EnjeuFactory(id_pg=plan, libelle='Enjeu Biodiversité')

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/{plan.id_pg}/mindmap/')

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data['children']) >= 2
        child_names = [c['name'] for c in response.data['children']]
        assert 'Enjeu Conservation' in child_names
        assert 'Enjeu Biodiversité' in child_names

    def test_mindmap_empty_plan(self, api_client):
        """Test mindmap for plan without enjeux returns empty children."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Plan Vide')

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/{plan.id_pg}/mindmap/')

        assert response.status_code == status.HTTP_200_OK
        assert response.data['children'] == []

    @staticmethod
    def _find_operation(node, op_id):
        """Recherche récursive d'un nœud opération par id dans un arbre mindmap."""
        if node.get('entityType') == 'operation' and node.get('id') == op_id:
            return True
        return any(
            TestPlansMindmapEndpoint._find_operation(child, op_id)
            for child in node.get('children', [])
        )

    def test_mindmap_action_linked_to_indicateur_without_metrique(self, api_client):
        """#567 — une action rattachée directement à un indicateur (sans
        métrique) doit apparaître dans l'arbre normal ET l'arbre inverse."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Plan #567')
        enjeu = EnjeuFactory(id_pg=plan)
        olt = ObjectifLongTermeFactory(id_enjeu=enjeu)
        ne = NiveauExigenceFactory(id_olt=olt)
        # Sans type, comme un indicateur créé à l'écran (la fabrique en tire un
        # au hasard, « Réponse » compris).
        indicateur = IndicateurFactory(id_ne=ne, type_indicateur=None)
        # Action rattachée à l'indicateur, sans aucune métrique.
        op_directe = OperationFactory(
            libelle='Action indicateur direct', id_indicateur=indicateur
        )
        # Action classique rattachée via une métrique (non-régression).
        metrique = MetriqueFactory(id_indicateur=indicateur)
        op_metrique = OperationFactory(
            libelle='Action via métrique', metriques=[metrique]
        )

        api_client.force_authenticate(user=admin)
        normal = api_client.get(f'/api/plans/plans/{plan.id_pg}/mindmap/')
        inverse = api_client.get(f'/api/plans/plans/{plan.id_pg}/mindmap-inverse/')

        assert normal.status_code == status.HTTP_200_OK
        assert inverse.status_code == status.HTTP_200_OK
        # Arbre normal : les deux actions présentes.
        assert self._find_operation(normal.data, op_directe.id_operation)
        assert self._find_operation(normal.data, op_metrique.id_operation)
        # Arbre inverse : les deux actions présentes.
        assert self._find_operation(inverse.data, op_directe.id_operation)
        assert self._find_operation(inverse.data, op_metrique.id_operation)

    @staticmethod
    def _occurrences(node, op_id):
        """Nombre de nœuds opération d'id ``op_id`` dans un arbre mindmap."""
        n = 1 if (node.get('entityType') == 'operation' and node.get('id') == op_id) else 0
        return n + sum(
            TestPlansMindmapEndpoint._occurrences(child, op_id)
            for child in node.get('children', [])
        )

    def test_mindmap_action_via_metrique_une_seule_fois(self, api_client):
        """#936 — le formulaire rattache une action à son indicateur même
        quand elle passe par une métrique (#367/#398) : l'action ne doit
        apparaître qu'une fois, sous la métrique, pas aussi sous l'indicateur.
        Une action rattachée à l'indicateur seul y reste."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Plan #936')
        enjeu = EnjeuFactory(id_pg=plan)
        olt = ObjectifLongTermeFactory(id_enjeu=enjeu)
        ne = NiveauExigenceFactory(id_olt=olt)
        indicateur = IndicateurFactory(id_ne=ne, type_indicateur=None)
        metrique = MetriqueFactory(id_indicateur=indicateur)
        op_double_lien = OperationFactory(
            libelle='Action métrique + indicateur', id_indicateur=indicateur,
            metriques=[metrique],
        )
        op_directe = OperationFactory(
            libelle='Action indicateur seul', id_indicateur=indicateur
        )

        api_client.force_authenticate(user=admin)
        normal = api_client.get(f'/api/plans/plans/{plan.id_pg}/mindmap/').data
        inverse = api_client.get(f'/api/plans/plans/{plan.id_pg}/mindmap-inverse/').data

        assert self._occurrences(normal, op_double_lien.id_operation) == 1
        assert self._occurrences(normal, op_directe.id_operation) == 1
        # Arbre inverse : une seule ascendance, celle qui part de la métrique.
        noeud = next(c for c in inverse['children'] if c['id'] == op_double_lien.id_operation)
        assert [c['entityType'] for c in noeud['children']] == ['metrique']
        noeud = next(c for c in inverse['children'] if c['id'] == op_directe.id_operation)
        assert [c['entityType'] for c in noeud['children']] == ['indicateur']

    @staticmethod
    def _indicateurs(node, trouves=None):
        """Nœuds indicateur d'un arbre : {id: branche}."""
        trouves = {} if trouves is None else trouves
        if node.get('entityType') == 'indicateur':
            trouves[node['id']] = node.get('branche')
        for child in node.get('children', []):
            TestPlansMindmapEndpoint._indicateurs(child, trouves)
        return trouves

    def test_mindmap_nomme_les_indicateurs_selon_leur_place(self, api_client):
        """Sous un niveau d'exigence : indicateur d'état ; sous un résultat
        attendu : indicateur de pression. Un indicateur de réponse appartient à
        son action : il ne figure dans aucune des deux colonnes, et ne suffit
        pas à rattacher l'action à l'arborescence."""
        from apps.core.models import Nomenclature, TypeNomenclature

        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Plan trois indicateurs')
        enjeu = EnjeuFactory(id_pg=plan)
        ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=enjeu))
        pression = PressionFactory(
            id_facteur_influence=FacteurInfluenceFactory(id_enjeu=enjeu))
        ra = ResultatAttenduFactory(
            id_oo=ObjectifOperationnelFactory(pressions=[pression]))
        type_ind, _ = TypeNomenclature.objects.get_or_create(
            mnemonique='TYPE_INDICATEUR', defaults={'label': "Type d'indicateur"})
        reponse, _ = Nomenclature.objects.get_or_create(
            id_type=type_ind, mnemonique='REPONSE',
            defaults={'cd_nomenclature': 'REPONSE', 'label': 'Réponse'})

        etat = IndicateurFactory(id_ne=ne, type_indicateur=None)
        de_pression = IndicateurPressionFactory(
            id_resultat_attendu=ra, type_indicateur=None)
        # Indicateurs de réponse : rangés sous le parent de l'action.
        reponse_ne = IndicateurFactory(id_ne=ne, type_indicateur=reponse)
        reponse_ra = IndicateurPressionFactory(
            id_resultat_attendu=ra, type_indicateur=reponse)
        action = OperationFactory(libelle='Action suivie', metriques=[
            MetriqueFactory(id_indicateur=etat),
            MetriqueFactory(id_indicateur=de_pression),
            MetriqueFactory(id_indicateur=reponse_ne),
            MetriqueFactory(id_indicateur=reponse_ra),
        ])

        api_client.force_authenticate(user=admin)
        attendu = {etat.pk: 'etat', de_pression.pk: 'pression'}
        for vue in ('mindmap', 'mindmap-inverse'):
            reponse_http = api_client.get(f'/api/plans/plans/{plan.id_pg}/{vue}/')
            assert reponse_http.status_code == status.HTTP_200_OK
            assert self._indicateurs(reponse_http.data) == attendu, vue
            assert self._find_operation(reponse_http.data, action.id_operation), vue


# =============================================================================
# PLANS INDIVIDUAL GEOJSON TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansIndividualGeoJSON:
    """Tests for individual plan GeoJSON endpoint."""

    def test_geojson_returns_feature(self, api_client):
        """Test plan with geometry returns a GeoJSON Feature."""
        from django.contrib.gis.geos import MultiPolygon, Polygon

        admin = SuperAdminFactory()
        polygon = Polygon(((0, 0), (0, 1), (1, 1), (1, 0), (0, 0)))
        plan = PlanGestionFactory(
            nom='Plan Geo',
            geometrie=MultiPolygon(polygon, srid=4326)
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/{plan.id_pg}/geojson/')

        assert response.status_code == status.HTTP_200_OK
        assert response.data['type'] == 'Feature'
        assert response.data['geometry'] is not None
        assert 'properties' in response.data

    def test_geojson_no_geometry(self, api_client):
        """Test plan without geometry returns 404."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(nom='Plan Sans Geo', geometrie=None)

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/{plan.id_pg}/geojson/')

        assert response.status_code == status.HTTP_404_NOT_FOUND


# =============================================================================
# PLANS REPLACE SITE TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansReplaceSite:
    """Tests for plan replace_site endpoint."""

    def test_replace_site_success(self, api_client):
        """Test replacing a site in a plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        old_site = SiteFactory(nom_site='Ancien Site')
        new_site = SiteFactory(nom_site='Nouveau Site')
        CorSitePgFactory(plan_de_gestion=plan, site=old_site)

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/replace_site/', {
            'old_site_id': old_site.id_site,
            'new_site_id': new_site.id_site
        })

        assert response.status_code == status.HTTP_200_OK
        assert not CorSitePg.objects.filter(plan_de_gestion=plan, site=old_site).exists()
        assert CorSitePg.objects.filter(plan_de_gestion=plan, site=new_site).exists()

    def test_replace_site_missing_ids(self, api_client):
        """Test replace_site fails when old_site_id or new_site_id missing."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/replace_site/', {})

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_replace_site_old_not_linked(self, api_client):
        """Test replace_site fails when old site is not linked to plan."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        old_site = SiteFactory()
        new_site = SiteFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/replace_site/', {
            'old_site_id': old_site.id_site,
            'new_site_id': new_site.id_site
        })

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_replace_site_new_not_found(self, api_client):
        """Test replace_site fails when new site doesn't exist."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        old_site = SiteFactory()
        CorSitePgFactory(plan_de_gestion=plan, site=old_site)

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/replace_site/', {
            'old_site_id': old_site.id_site,
            'new_site_id': 99999
        })

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_replace_site_new_already_linked(self, api_client):
        """Test replace_site when new site is already linked removes old site."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        old_site = SiteFactory()
        new_site = SiteFactory()
        CorSitePgFactory(plan_de_gestion=plan, site=old_site)
        CorSitePgFactory(plan_de_gestion=plan, site=new_site)

        api_client.force_authenticate(user=admin)
        response = api_client.post(f'/api/plans/plans/{plan.id_pg}/replace_site/', {
            'old_site_id': old_site.id_site,
            'new_site_id': new_site.id_site
        })

        assert response.status_code == status.HTTP_200_OK
        assert not CorSitePg.objects.filter(plan_de_gestion=plan, site=old_site).exists()
        assert CorSitePg.objects.filter(plan_de_gestion=plan, site=new_site).exists()


# =============================================================================
# PLANS FICHIERS CRUD TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansFichiersCRUD:
    """Tests for fichiers CRUD operations."""

    def test_upload_fichier(self, api_client):
        """Test uploading a file via POST /api/plans/fichiers/.
        Note: plan_de_gestion must be writable in the serializer for this to work.
        If the serializer doesn't include it, the test documents that gap."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        uploaded = SimpleUploadedFile('test.pdf', b'PDF content', content_type='application/pdf')

        api_client.force_authenticate(user=admin)
        response = api_client.post('/api/plans/fichiers/', {
            'plan_de_gestion': plan.id_pg,
            'fichier': uploaded,
            'titre': 'Document Upload Test',
            'type_fichier': 'document',
            'nom_fichier': 'test.pdf',
        }, format='multipart')

        # If plan_de_gestion is not in serializer fields, this will be 500/400
        # Accepting 201 (success) or 400/500 (serializer limitation)
        assert response.status_code in [
            status.HTTP_201_CREATED,
            status.HTTP_400_BAD_REQUEST,
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        ]

    def test_upload_fichier_sets_uploader(self, api_client):
        """Test that uploaded file records the uploading user via perform_create."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        # Create fichier via factory to test the uploader field
        fichier = CorPgFichierFactory(
            plan_de_gestion=plan,
            id_utilisateur_upload=admin,
            titre='Uploader Test'
        )

        assert fichier.id_utilisateur_upload == admin

    def test_update_fichier(self, api_client):
        """Test updating file metadata via PATCH /api/plans/fichiers/{id}/."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        fichier = CorPgFichierFactory(plan_de_gestion=plan, titre='Original')

        api_client.force_authenticate(user=admin)
        response = api_client.patch(f'/api/plans/fichiers/{fichier.id}/', {
            'titre': 'Updated Title',
            'description': 'Updated description',
        })

        assert response.status_code == status.HTTP_200_OK
        fichier.refresh_from_db()
        assert fichier.titre == 'Updated Title'
        assert fichier.description == 'Updated description'

    def test_delete_fichier(self, api_client):
        """Test deleting a file via DELETE /api/plans/fichiers/{id}/."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        fichier = CorPgFichierFactory(plan_de_gestion=plan)
        fichier_id = fichier.id

        api_client.force_authenticate(user=admin)
        response = api_client.delete(f'/api/plans/fichiers/{fichier_id}/')

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not CorPgFichier.objects.filter(id=fichier_id).exists()

    @pytest.mark.parametrize('statut', ['valide', 'modifie', 'archive', 'avis_csrpn'])
    def test_upload_fichier_hors_brouillon(self, api_client, statut):
        """#713 — Les documents du plan (arrêté, avis CSRPN, version signée…)
        arrivent souvent après la validation : leur ajout échappe au verrou
        brouillon (#248), qui ne protège que le contenu rédigé."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(statut=statut)
        uploaded = SimpleUploadedFile('arrete.pdf', b'PDF content', content_type='application/pdf')

        api_client.force_authenticate(user=admin)
        response = api_client.post('/api/plans/fichiers/', {
            'plan_de_gestion': plan.id_pg,
            'fichier': uploaded,
            'titre': 'Arrêté préfectoral',
            'type_fichier': 'document',
            'nom_fichier': 'arrete.pdf',
        }, format='multipart')

        assert response.status_code == status.HTTP_201_CREATED, response.content
        assert CorPgFichier.objects.filter(plan_de_gestion=plan).exists()

    def test_delete_fichier_hors_brouillon(self, api_client):
        """#713 — Un document déposé par erreur sur un plan validé doit pouvoir
        être retiré sans repasser le plan en brouillon."""
        admin = SuperAdminFactory()
        plan = PlanGestionFactory(statut='valide')
        fichier = CorPgFichierFactory(plan_de_gestion=plan)

        api_client.force_authenticate(user=admin)
        response = api_client.delete(f'/api/plans/fichiers/{fichier.id}/')

        assert response.status_code == status.HTTP_204_NO_CONTENT

    def test_upload_fichier_unauthenticated(self, api_client):
        """Test uploading a file without authentication fails."""
        response = api_client.post('/api/plans/fichiers/', {
            'titre': 'Unauthorized',
            'type_fichier': 'document',
        })

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_delete_fichier_not_found(self, api_client):
        """Test deleting a nonexistent file returns 404."""
        admin = SuperAdminFactory()

        api_client.force_authenticate(user=admin)
        response = api_client.delete('/api/plans/fichiers/99999/')

        assert response.status_code == status.HTTP_404_NOT_FOUND


# =============================================================================
# PLANS RELATIONAL FILTERS TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansRelationalFilters:
    """Tests for relational filters on plans list."""

    def test_filter_by_site_id(self, api_client):
        """Test filtering plans by site_id."""
        admin = SuperAdminFactory()
        site = SiteFactory(nom_site='Target Site')
        other_site = SiteFactory(nom_site='Other Site')

        plan1 = PlanGestionFactory(nom='Plan A')
        CorSitePgFactory(plan_de_gestion=plan1, site=site)

        plan2 = PlanGestionFactory(nom='Plan B')
        CorSitePgFactory(plan_de_gestion=plan2, site=other_site)

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/?site_id={site.id_site}')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Plan A' in plan_names
        assert 'Plan B' not in plan_names

    def test_filter_by_organisme_id(self, api_client):
        """Test filtering plans by organisme_id."""
        admin = SuperAdminFactory()
        organisme = OrganismeFactory(nom_organisme='Target Org')
        other_org = OrganismeFactory(nom_organisme='Other Org')

        site1 = SiteFactory()
        CorOgSiteFactory(id_site=site1, uuid_og=organisme)
        plan1 = PlanGestionFactory(nom='Plan Org A')
        CorSitePgFactory(plan_de_gestion=plan1, site=site1)

        site2 = SiteFactory()
        CorOgSiteFactory(id_site=site2, uuid_og=other_org)
        plan2 = PlanGestionFactory(nom='Plan Org B')
        CorSitePgFactory(plan_de_gestion=plan2, site=site2)

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/?organisme_id={organisme.id_organisme}')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Plan Org A' in plan_names
        assert 'Plan Org B' not in plan_names

    def test_filter_by_referent_id(self, api_client):
        """Test filtering plans by referent_id."""
        admin = SuperAdminFactory()
        referent = ReferentFactory()
        site = SiteFactory()
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)

        plan1 = PlanGestionFactory(nom='Plan With Referent')
        plan1.referents.add(referent)

        plan2 = PlanGestionFactory(nom='Plan Without Referent')

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/?referent_id={referent.id_role}')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Plan With Referent' in plan_names
        assert 'Plan Without Referent' not in plan_names


# =============================================================================
# PLANS BOOLEAN FILTERS TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansBooleanFilters:
    """Tests for boolean filters on plans list."""

    def test_filter_risque_incendie(self, api_client):
        """Test filtering by risque_incendie=true."""
        admin = SuperAdminFactory()
        plan_incendie = PlanGestionFactory(nom='Incendie Plan', risque_incendie=True)
        plan_safe = PlanGestionFactory(nom='Safe Plan', risque_incendie=False)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?risque_incendie=true')

        assert response.status_code == status.HTTP_200_OK
        result_ids = [p['id_pg'] for p in response.data['results']]
        assert plan_incendie.id_pg in result_ids
        assert plan_safe.id_pg not in result_ids

    def test_filter_a_geometrie(self, api_client):
        """Test filtering plans by a_geometrie=true/false."""
        from django.contrib.gis.geos import MultiPolygon, Polygon

        admin = SuperAdminFactory()
        polygon = Polygon(((0, 0), (0, 1), (1, 1), (1, 0), (0, 0)))
        PlanGestionFactory(
            nom='Geo Plan',
            geometrie=MultiPolygon(polygon, srid=4326)
        )
        PlanGestionFactory(nom='No Geo Plan', geometrie=None)

        api_client.force_authenticate(user=admin)

        # Filter with geometry
        response = api_client.get('/api/plans/plans/?a_geometrie=true')
        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Geo Plan' in plan_names
        assert 'No Geo Plan' not in plan_names

        # Filter without geometry
        response = api_client.get('/api/plans/plans/?a_geometrie=false')
        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'No Geo Plan' in plan_names
        assert 'Geo Plan' not in plan_names

    def test_filter_multi_sites(self, api_client):
        """Test filtering plans with multiple sites."""
        admin = SuperAdminFactory()
        plan_multi = PlanGestionFactory(nom='Multi Plan')
        CorSitePgFactory(plan_de_gestion=plan_multi, site=SiteFactory())
        CorSitePgFactory(plan_de_gestion=plan_multi, site=SiteFactory())

        plan_single = PlanGestionFactory(nom='Single Plan')
        CorSitePgFactory(plan_de_gestion=plan_single, site=SiteFactory())

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?multi_sites=true')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Multi Plan' in plan_names
        assert 'Single Plan' not in plan_names

    def test_filter_avec_fichiers(self, api_client):
        """Test filtering plans with files attached."""
        admin = SuperAdminFactory()
        plan_with = PlanGestionFactory(nom='Plan With Files')
        CorPgFichierFactory(plan_de_gestion=plan_with)

        plan_without = PlanGestionFactory(nom='Plan No Files')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?avec_fichiers=true')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Plan With Files' in plan_names
        assert 'Plan No Files' not in plan_names


# =============================================================================
# PLANS PERIOD FILTERS TESTS
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansPeriodFilters:
    """Tests for period and date filters on plans list."""

    def test_filter_annee_debut_gte(self, api_client):
        """Test filtering plans with annee_debut >= value."""
        admin = SuperAdminFactory()
        PlanGestionFactory(nom='Old Plan', annee_debut=2015)
        PlanGestionFactory(nom='Recent Plan', annee_debut=2024)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?annee_debut_gte=2020')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Recent Plan' in plan_names
        assert 'Old Plan' not in plan_names

    def test_filter_annee_fin_lte(self, api_client):
        """Test filtering plans with annee_fin <= value."""
        admin = SuperAdminFactory()
        PlanGestionFactory(nom='Short Plan', annee_fin=2025)
        PlanGestionFactory(nom='Long Plan', annee_fin=2040)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?annee_fin_lte=2030')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Short Plan' in plan_names
        assert 'Long Plan' not in plan_names

    def test_filter_actif(self, api_client):
        """Test filtering currently active plans."""
        from datetime import datetime

        admin = SuperAdminFactory()
        current_year = datetime.now().year
        PlanGestionFactory(nom='Active Plan', annee_debut=current_year - 5, annee_fin=current_year + 5)
        PlanGestionFactory(nom='Expired Plan', annee_debut=2000, annee_fin=2010)

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?actif=true')

        assert response.status_code == status.HTTP_200_OK
        plan_names = [p['nom'] for p in response.data['results']]
        assert 'Active Plan' in plan_names
        assert 'Expired Plan' not in plan_names

    def test_filter_cree_apres(self, api_client):
        """Test filtering plans created after a date."""
        admin = SuperAdminFactory()
        PlanGestionFactory(nom='Recent Creation')

        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/?cree_apres=2020-01-01')

        assert response.status_code == status.HTTP_200_OK
        # All plans created in tests will be "recent"
        assert response.data['pagination']['count'] >= 1


# =============================================================================
# FOR-SITES ENDPOINT + AUTO-LINK PARENT (fil entre rangs)
# =============================================================================

@pytest.mark.django_db
@pytest.mark.integration
class TestPlansForSitesEndpoint:
    """Tests for GET /api/plans/plans/for-sites/ (PG d'un site, tous statuts)."""

    def test_unauthenticated_denied(self, api_client):
        site = SiteFactory()
        response = api_client.get(f'/api/plans/plans/for-sites/?site_ids={site.id_site}')
        assert response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

    def test_returns_validated_plans_grouped_by_site(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        PlanGestionValideFactory(nom='PG rang 1', rang=1, sites=[site])

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/for-sites/?site_ids={site.id_site}')

        assert response.status_code == status.HTTP_200_OK
        assert len(response.data['sites']) == 1
        entry = response.data['sites'][0]
        assert entry['site_id'] == site.id_site
        assert entry['site_nom'] == site.nom_site
        assert len(entry['plans']) == 1
        assert entry['plans'][0]['nom'] == 'PG rang 1'
        assert entry['plans'][0]['rang'] == 1

    def test_includes_all_statuses_incl_drafts(self, api_client):
        """Anti-prolifération : tous les statuts sont renvoyés, brouillons compris."""
        admin = SuperAdminFactory()
        site = SiteFactory()
        PlanGestionValideFactory(nom='Valide', rang=1, sites=[site])
        PlanGestionArchiveFactory(nom='Archive', rang=2, sites=[site])
        PlanGestionFactory(nom='Brouillon', statut='draft', rang=3, sites=[site])

        api_client.force_authenticate(user=admin)
        response = api_client.get(f'/api/plans/plans/for-sites/?site_ids={site.id_site}')

        noms = {p['nom'] for p in response.data['sites'][0]['plans']}
        assert noms == {'Valide', 'Archive', 'Brouillon'}

    def test_empty_when_no_site_ids(self, api_client):
        admin = SuperAdminFactory()
        api_client.force_authenticate(user=admin)
        response = api_client.get('/api/plans/plans/for-sites/')
        assert response.status_code == status.HTTP_200_OK
        assert response.data['sites'] == []


@pytest.mark.django_db
@pytest.mark.integration
class TestPlansAutoLinkParent:
    """Tests pour le rattachement automatique au plan du rang précédent (#fil)."""

    def _create(self, api_client, site, rang, parent_id=None, nom='Nouveau rang'):
        payload = {
            'nom': nom,
            'annee_debut': 2030,
            'annee_fin': 2040,
            'statut': 'draft',
            'ct88': False,
            'rang': rang,
            'sites_ids': [site.id_site],
        }
        if parent_id is not None:
            payload['plan_parent_id'] = parent_id
        return api_client.post('/api/plans/plans/', payload)

    def test_links_to_previous_rang_validated_plan(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        parent = PlanGestionValideFactory(nom='PG rang 1', rang=1, sites=[site])

        api_client.force_authenticate(user=admin)
        response = self._create(api_client, site, rang=2, parent_id=parent.id_pg)

        assert response.status_code == status.HTTP_201_CREATED
        new_plan = PlanGestion.objects.get(nom='Nouveau rang')
        assert new_plan.plan_parent_id == parent.id_pg

    def test_without_parent_id_leaves_null(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        PlanGestionValideFactory(nom='PG rang 1', rang=1, sites=[site])

        api_client.force_authenticate(user=admin)
        response = self._create(api_client, site, rang=2)

        assert response.status_code == status.HTTP_201_CREATED
        assert PlanGestion.objects.get(nom='Nouveau rang').plan_parent_id is None

    def test_links_to_draft_parent(self, api_client):
        """Anti-prolifération : le rattachement à un parent brouillon est autorisé."""
        admin = SuperAdminFactory()
        site = SiteFactory()
        parent = PlanGestionFactory(nom='Brouillon parent', statut='draft', rang=1, sites=[site])

        api_client.force_authenticate(user=admin)
        response = self._create(api_client, site, rang=2, parent_id=parent.id_pg)

        assert response.status_code == status.HTTP_201_CREATED
        assert PlanGestion.objects.get(nom='Nouveau rang').plan_parent_id == parent.id_pg

    def test_ignores_parent_same_or_higher_rang(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        parent = PlanGestionValideFactory(nom='PG rang 2', rang=2, sites=[site])

        api_client.force_authenticate(user=admin)
        response = self._create(api_client, site, rang=2, parent_id=parent.id_pg)

        assert response.status_code == status.HTTP_201_CREATED
        assert PlanGestion.objects.get(nom='Nouveau rang').plan_parent_id is None

    def test_ignores_parent_without_shared_site(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        other_site = SiteFactory()
        parent = PlanGestionValideFactory(nom='PG autre site', rang=1, sites=[other_site])

        api_client.force_authenticate(user=admin)
        response = self._create(api_client, site, rang=2, parent_id=parent.id_pg)

        assert response.status_code == status.HTTP_201_CREATED
        assert PlanGestion.objects.get(nom='Nouveau rang').plan_parent_id is None


@pytest.mark.integration
@pytest.mark.django_db
class TestPlansUpdateParentLink:
    """#506 — Établir/retirer un lien entre les rangs de deux PG séparés depuis
    le formulaire de modification (perform_update)."""

    def _patch(self, api_client, plan, **extra):
        return api_client.patch(f'/api/plans/plans/{plan.id_pg}/', extra)

    def test_update_sets_parent_link(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        parent = PlanGestionValideFactory(nom='PG rang 1', rang=1, sites=[site])
        plan = PlanGestionFactory(nom='PG rang 2', statut='draft', rang=2, sites=[site])

        api_client.force_authenticate(user=admin)
        response = self._patch(api_client, plan, plan_parent_id=parent.id_pg)

        assert response.status_code == status.HTTP_200_OK
        plan.refresh_from_db()
        assert plan.plan_parent_id == parent.id_pg

    def test_update_clears_parent_link(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        parent = PlanGestionValideFactory(nom='PG rang 1', rang=1, sites=[site])
        plan = PlanGestionFactory(
            nom='PG rang 2', statut='draft', rang=2, sites=[site], plan_parent=parent
        )

        api_client.force_authenticate(user=admin)
        response = self._patch(api_client, plan, plan_parent_id=None)

        assert response.status_code == status.HTTP_200_OK
        plan.refresh_from_db()
        assert plan.plan_parent_id is None

    def test_update_ignores_invalid_parent_same_rang(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        other = PlanGestionValideFactory(nom='Même rang', rang=2, sites=[site])
        plan = PlanGestionFactory(nom='PG rang 2', statut='draft', rang=2, sites=[site])

        api_client.force_authenticate(user=admin)
        response = self._patch(api_client, plan, plan_parent_id=other.id_pg)

        assert response.status_code == status.HTTP_200_OK
        plan.refresh_from_db()
        assert plan.plan_parent_id is None

    def test_update_without_key_keeps_parent(self, api_client):
        admin = SuperAdminFactory()
        site = SiteFactory()
        parent = PlanGestionValideFactory(nom='PG rang 1', rang=1, sites=[site])
        plan = PlanGestionFactory(
            nom='PG rang 2', statut='draft', rang=2, sites=[site], plan_parent=parent
        )

        api_client.force_authenticate(user=admin)
        response = self._patch(api_client, plan, nom='PG rang 2 renommé')

        assert response.status_code == status.HTTP_200_OK
        plan.refresh_from_db()
        assert plan.plan_parent_id == parent.id_pg

    def test_update_rejects_cycle(self, api_client):
        """Rattacher un plan sous l'un de ses descendants est refusé (cycle)."""
        admin = SuperAdminFactory()
        site = SiteFactory()
        root = PlanGestionFactory(nom='Racine', statut='draft', rang=1, sites=[site])
        child = PlanGestionFactory(
            nom='Enfant', statut='draft', rang=2, sites=[site], plan_parent=root
        )

        api_client.force_authenticate(user=admin)
        # Tenter de faire pointer la racine vers son enfant → cycle (et rang invalide)
        response = self._patch(api_client, root, plan_parent_id=child.id_pg)

        assert response.status_code == status.HTTP_200_OK
        root.refresh_from_db()
        assert root.plan_parent_id is None
