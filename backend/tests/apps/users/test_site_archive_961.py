"""#961 — Archiver un site sans le supprimer.

Un site peut cesser d'exister (classement échu, convention terminée) alors que
ses plans de gestion doivent rester consultables. Décisions (issue #961) :
- sur la fiche du site, une action datée, avec un motif facultatif, annulable ;
- ouverte au super administrateur, à l'administrateur d'un organisme
  gestionnaire et au référent du site (`can_manage_site`) ;
- le site reste visible partout avec sa mention, mais il est masqué par défaut
  de la liste des sites et ne se propose plus pour un nouveau plan ;
- ses plans restent consultables et modifiables comme avant.
"""
from datetime import date, timedelta

import pytest
from rest_framework.test import APIClient

from apps.core.models import ActivityLog
from apps.plans.models import CorSitePg, PlanGestion
from apps.users.models import Site
from tests.factories.plans import CorSitePgFactory, PlanGestionFactory
from tests.factories.users import (
    AdminOrganismeFactory, CorOgSiteFactory, CorRoleSiteFactory, OrganismeFactory,
    RoleFactory, SiteFactory, SuperAdminFactory,
)

pytestmark = pytest.mark.django_db

HIER = (date.today() - timedelta(days=1)).isoformat()


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _archiver(client, site, **corps):
    corps.setdefault('date_fin', HIER)
    return client.post(f'/api/users/sites/{site.slug}/archiver/', corps, format='json')


@pytest.fixture
def site():
    return SiteFactory(nom_site='Réserve du Bois')


@pytest.fixture
def admin():
    return SuperAdminFactory()


class TestArchiver:
    def test_le_site_garde_tout_et_porte_sa_date_de_fin(self, site, admin):
        plan = PlanGestionFactory(statut='valide')
        CorSitePgFactory(plan_de_gestion=plan, site=site)

        reponse = _archiver(_client(admin), site, motif='Classement arrivé à échéance')

        assert reponse.status_code == 200, reponse.content[:300]
        assert reponse.json()['archive'] is True
        assert reponse.json()['date_fin'] == HIER
        assert reponse.json()['motif_fin'] == 'Classement arrivé à échéance'
        site.refresh_from_db()
        assert site.active is True          # « inactif » = en attente de validation, autre chose
        assert site.est_archive
        assert CorSitePg.objects.filter(site=site, plan_de_gestion=plan).exists()

    def test_le_motif_est_facultatif(self, site, admin):
        assert _archiver(_client(admin), site).status_code == 200

    def test_la_date_est_obligatoire_et_pas_dans_le_futur(self, site, admin):
        client = _client(admin)
        assert client.post(f'/api/users/sites/{site.slug}/archiver/', {}, format='json').status_code == 400
        demain = (date.today() + timedelta(days=1)).isoformat()
        assert _archiver(client, site, date_fin=demain).status_code == 400
        site.refresh_from_db()
        assert not site.est_archive

    def test_un_site_en_attente_de_validation_ne_s_archive_pas(self, admin):
        en_attente = SiteFactory(active=False)
        assert _archiver(_client(admin), en_attente).status_code == 400

    def test_le_journal_garde_la_trace(self, site, admin):
        _archiver(_client(admin), site, motif='Convention terminée')
        trace = ActivityLog.objects.filter(entity_type='site', entity_id=site.pk).latest('pk')
        assert trace.action == 'status_change'
        assert trace.actor == admin
        assert 'archivé' in trace.description


class TestQuiPeutArchiver:
    def test_l_admin_d_un_organisme_gestionnaire(self, site):
        organisme = OrganismeFactory()
        CorOgSiteFactory(id_site=site, uuid_og=organisme, principal=True)
        admin_og = AdminOrganismeFactory(id_organisme=organisme)
        assert _archiver(_client(admin_og), site).status_code == 200

    def test_le_referent_valide_du_site(self, site):
        referent = RoleFactory()
        CorRoleSiteFactory(id_role=referent, id_site=site, referent=True, referent_valid=True)
        assert _archiver(_client(referent), site).status_code == 200

    def test_pas_un_simple_membre_ni_l_admin_d_un_autre_organisme(self, site):
        membre = RoleFactory()
        CorRoleSiteFactory(id_role=membre, id_site=site, referent=False)
        assert _archiver(_client(membre), site).status_code == 403
        organisme = OrganismeFactory()
        CorOgSiteFactory(id_site=site, uuid_og=organisme, principal=True)
        autre_admin = AdminOrganismeFactory(id_organisme=OrganismeFactory())
        CorRoleSiteFactory(id_role=autre_admin, id_site=site, referent=False)
        assert _archiver(_client(autre_admin), site).status_code == 403
        site.refresh_from_db()
        assert not site.est_archive


class TestDesarchiver:
    def test_annule_l_archivage(self, site, admin):
        client = _client(admin)
        _archiver(client, site, motif='Erreur')
        reponse = client.post(f'/api/users/sites/{site.slug}/desarchiver/')
        assert reponse.status_code == 200, reponse.content[:300]
        assert reponse.json()['archive'] is False
        site.refresh_from_db()
        assert site.date_fin is None and site.motif_fin == ''

    def test_reserve_a_qui_gere_le_site(self, site, admin):
        _archiver(_client(admin), site)
        membre = RoleFactory()
        CorRoleSiteFactory(id_role=membre, id_site=site, referent=False)
        assert _client(membre).post(f'/api/users/sites/{site.slug}/desarchiver/').status_code == 403

    def test_un_site_qui_n_est_pas_archive_est_refuse(self, site, admin):
        assert _client(admin).post(f'/api/users/sites/{site.slug}/desarchiver/').status_code == 400


class TestListeDesSites:
    def _slugs(self, client, **params):
        reponse = client.get('/api/users/sites/', {'page_size': 200, **params})
        assert reponse.status_code == 200
        return {s['slug'] for s in reponse.json()['results']}

    def test_masque_par_defaut_reaffiche_sur_demande(self, site, admin):
        autre = SiteFactory()
        client = _client(admin)
        _archiver(client, site)
        assert self._slugs(client) == {autre.slug}
        assert self._slugs(client, archives='1') == {autre.slug, site.slug}
        ligne = next(s for s in client.get('/api/users/sites/', {'archives': '1'}).json()['results']
                     if s['slug'] == site.slug)
        assert ligne['archive'] is True and ligne['date_fin'] == HIER

    def test_la_fiche_reste_consultable(self, site, admin):
        client = _client(admin)
        _archiver(client, site, motif='Classement échu')
        fiche = client.get(f'/api/users/sites/{site.slug}/')
        assert fiche.status_code == 200
        assert fiche.json()['archive'] is True
        assert fiche.json()['motif_fin'] == 'Classement échu'

    def test_ne_se_propose_plus_au_rattachement_a_un_organisme(self, site, admin):
        autre = SiteFactory()
        client = _client(admin)
        _archiver(client, site)
        reponse = client.get('/api/users/sites/available_for_assignment/', {'page_size': 200})
        assert reponse.status_code == 200
        proposes = {s['id_site'] for s in reponse.json()['results']}
        assert autre.id_site in proposes and site.id_site not in proposes

    def test_la_modification_de_la_fiche_ne_touche_pas_a_l_archivage(self, site, admin):
        client = _client(admin)
        _archiver(client, site)
        reponse = client.patch(
            f'/api/users/sites/{site.slug}/', {'nom_site': 'Réserve du Bois (ancienne)', 'date_fin': None},
            format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        site.refresh_from_db()
        assert site.est_archive and site.nom_site == 'Réserve du Bois (ancienne)'


class TestPlansDuSite:
    def _plan(self, **champs):
        return {
            'nom': 'Plan du site archivé', 'annee_debut': 2024, 'annee_fin': 2034, 'statut': 'draft',
            'gestion_partagee': False, 'ct88': False, 'version': '1', 'rang': 1, **champs,
        }

    def test_aucun_nouveau_plan_sur_un_site_archive(self, site, admin):
        client = _client(admin)
        _archiver(client, site)
        reponse = client.post('/api/plans/plans/', self._plan(sites_ids=[site.id_site]), format='json')
        assert reponse.status_code == 400, reponse.content[:300]
        assert 'sites_ids' in reponse.json()
        assert not PlanGestion.objects.filter(nom='Plan du site archivé').exists()

    def test_un_plan_existant_reste_modifiable_avec_son_site_archive(self, site, admin):
        """Q4 → a : seul le site change d'état."""
        client = _client(admin)
        plan = PlanGestionFactory(statut='draft')
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        _archiver(client, site)

        reponse = client.patch(
            f'/api/plans/plans/{plan.pk}/', {'nom': 'Plan renommé', 'sites_ids': [site.id_site]},
            format='json')

        assert reponse.status_code == 200, reponse.content[:300]
        assert CorSitePg.objects.filter(site=site, plan_de_gestion=plan).exists()
        detail = client.get(f'/api/plans/plans/{plan.pk}/').json()
        [site_du_plan] = detail['sites']
        assert site_du_plan['archive_depuis'] == HIER

    def test_un_site_archive_ne_se_rattache_plus_a_un_plan(self, site, admin):
        client = _client(admin)
        plan = PlanGestionFactory(statut='draft')
        _archiver(client, site)

        par_la_fiche = client.patch(
            f'/api/plans/plans/{plan.pk}/', {'sites_ids': [site.id_site]}, format='json')
        par_le_bouton = client.post(
            f'/api/plans/plans/{plan.pk}/assign_site/', {'site_id': site.id_site}, format='json')

        assert par_la_fiche.status_code == 400, par_la_fiche.content[:300]
        assert par_le_bouton.status_code == 400, par_le_bouton.content[:300]
        assert not CorSitePg.objects.filter(site=site, plan_de_gestion=plan).exists()

    def test_la_liste_des_plans_dit_le_site_archive(self, site, admin):
        client = _client(admin)
        plan = PlanGestionFactory(statut='archive')
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        _archiver(client, site)
        reponse = client.get('/api/plans/plans/', {'page_size': 200})
        ligne = next(p for p in reponse.json()['results'] if p['id_pg'] == plan.pk)
        assert ligne['sites'][0]['archive_depuis'] == HIER


def test_la_migration_ne_change_aucun_site_existant(site):
    """Aucun site n'est archivé par la mise à jour : la date de fin naît vide."""
    assert Site.objects.get(pk=site.pk).date_fin is None
    assert not Site.objects.get(pk=site.pk).est_archive


class TestExploration:
    """La mention suit le site jusque dans l'exploration et vers le hub."""

    def _plan_charge(self, site):
        from apps.search.serializers import prefetch_sites
        plan = PlanGestionFactory(statut='valide')
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        return PlanGestion.objects.prefetch_related(prefetch_sites()).get(pk=plan.pk)

    def test_la_fiche_publique_et_le_bandeau_portent_la_date(self, site, admin):
        from apps.search.fiche import construire_fiche
        from apps.search.serializers import SiteResumeSerializer, _sites_du_plan
        from apps.search.serializers_fiche import FichePubliqueSerializer

        _archiver(_client(admin), site)
        plan = self._plan_charge(site)

        fiche = FichePubliqueSerializer(construire_fiche(plan)).data
        assert fiche['sites'][0]['archive_depuis'] == HIER
        bandeau = SiteResumeSerializer(_sites_du_plan(plan), many=True).data
        assert bandeau[0]['archive_depuis'] == HIER

    def test_vide_pour_un_site_en_cours(self, site):
        from apps.search.fiche import construire_fiche
        from apps.search.serializers import SiteResumeSerializer, _sites_du_plan
        from apps.search.serializers_fiche import FichePubliqueSerializer

        plan = self._plan_charge(site)

        assert FichePubliqueSerializer(construire_fiche(plan)).data['sites'][0]['archive_depuis'] is None
        assert SiteResumeSerializer(_sites_du_plan(plan), many=True).data[0]['archive_depuis'] is None


class TestDemandeDeLienPlanSite:
    def test_refusee_pour_un_site_archive(self, site, admin):
        client = _client(admin)
        plan = PlanGestionFactory(statut='draft')
        _archiver(client, site)
        from apps.notifications.models import ValidationRequest

        reponse = client.post(
            '/api/validations/request_plan_site_link/',
            {'plan_id': plan.pk, 'site_id': site.id_site}, format='json')

        assert reponse.status_code == 400, reponse.content[:300]
        assert reponse.json().get('code') == 'site_archive'
        assert not ValidationRequest.objects.filter(request_type='plan_site_link', target_site=site).exists()
