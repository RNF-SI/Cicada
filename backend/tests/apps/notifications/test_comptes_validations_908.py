"""#908 — comptes et validations.

- la réactivation d'un compte prévient la personne (``account_activated``) ;
- le retrait d'un plan prévient la personne retirée (``user_removed_plan``) ;
- plus aucun reste de l'anonymisation automatique : la demande RGPD se traite
  à la main par le super administrateur ;
- la justification est exigée par l'API pour l'accès à un site et le lien
  site–organisme ;
- les validateurs ne sont plus recalculés une fois par demande en attente.
"""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.notifications.models import Notification, ValidationRequest
from apps.notifications.services import ValidationService
from tests.factories.notifications import SiteAccessRequestFactory, ValidationRequestFactory
from tests.factories.plans import CorRolePlanFactory, PlanGestionFactory
from tests.factories.users import (
    AdminOrganismeFactory, CorOgSiteFactory, CorRoleSiteFactory, OrganismeFactory,
    RoleFactory, SiteFactory, SuperAdminFactory,
)

pytestmark = pytest.mark.django_db


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class TestReactivationNotifiee:

    def test_la_personne_reactivee_est_prevenue_une_fois(self):
        admin, user = SuperAdminFactory(), RoleFactory(active=True)
        client = _client(admin)
        assert client.patch(f'/api/users/users/{user.id_role}/', {'active': False},
                            format='json').status_code == 200
        assert not Notification.objects.filter(
            recipient=user, notification_type='account_activated').exists()

        reponse = client.patch(f'/api/users/users/{user.id_role}/', {'active': True}, format='json')
        assert reponse.status_code == 200, reponse.data

        recues = Notification.objects.filter(recipient=user, notification_type='account_activated')
        assert recues.count() == 1
        # Prévenue par e-mail : un compte désactivé ne lit pas ses notifications.
        assert recues.get().priority in ('high', 'critical')

    def test_un_enregistrement_sans_changement_d_etat_ne_previent_pas(self):
        admin, user = SuperAdminFactory(), RoleFactory(active=True)
        reponse = _client(admin).patch(
            f'/api/users/users/{user.id_role}/', {'nom_role': 'Autre nom'}, format='json')
        assert reponse.status_code == 200, reponse.data
        assert not Notification.objects.filter(
            recipient=user, notification_type='account_activated').exists()


class TestRetraitDUnPlanNotifie:

    def test_le_membre_retire_est_prevenu(self):
        admin = SuperAdminFactory()
        plan = PlanGestionFactory()
        membre = RoleFactory(active=True)
        CorRolePlanFactory(plan_de_gestion=plan, id_role=membre)

        reponse = _client(admin).delete(
            f'/api/plans/plans/{plan.id_pg}/remove_member/?user_id={membre.id_role}')
        assert reponse.status_code == 200, reponse.data

        recue = Notification.objects.get(recipient=membre, notification_type='user_removed_plan')
        assert recue.related_plan_id == plan.id_pg
        assert plan.nom in recue.title

    def test_supprimer_le_plan_ne_previent_pas_de_retrait(self):
        plan = PlanGestionFactory()
        membre = RoleFactory(active=True)
        CorRolePlanFactory(plan_de_gestion=plan, id_role=membre)

        plan.delete()

        assert not Notification.objects.filter(
            recipient=membre, notification_type='user_removed_plan').exists()


class TestPlusDAnonymisationAutomatique:

    def test_les_restes_sont_retires(self):
        from apps.notifications import tasks
        from apps.users.models import Role

        assert not hasattr(Role, 'request_deletion')
        assert not hasattr(Role, 'can_be_anonymized')
        assert not hasattr(tasks, 'process_deletion_requests')


class TestJustificationExigee:

    @pytest.mark.parametrize('justification', [None, '', '   '])
    def test_acces_a_un_site_sans_justification_refuse(self, justification):
        site = SiteFactory()
        corps = {} if justification is None else {'justification': justification}
        reponse = _client(RoleFactory(active=True)).post(
            f'/api/users/sites/{site.slug}/request_access/', corps, format='json')
        assert reponse.status_code == 400, reponse.data
        assert 'justification' in reponse.data
        assert not ValidationRequest.objects.filter(target_site=site).exists()

    def test_acces_a_un_site_avec_justification_accepte(self):
        site = SiteFactory()
        reponse = _client(RoleFactory(active=True)).post(
            f'/api/users/sites/{site.slug}/request_access/',
            {'justification': 'Suivi des oiseaux nicheurs'}, format='json')
        assert reponse.status_code == 201, reponse.data

    @pytest.mark.parametrize('justification', [None, '', '   '])
    def test_lien_site_organisme_sans_justification_refuse(self, justification):
        site = SiteFactory()
        corps = {} if justification is None else {'justification': justification}
        demandeur = RoleFactory(active=True, id_organisme=OrganismeFactory())
        reponse = _client(demandeur).post(
            f'/api/users/sites/{site.slug}/request_org_link/', corps, format='json')
        assert reponse.status_code == 400, reponse.data
        assert 'justification' in reponse.data
        assert not ValidationRequest.objects.filter(target_site=site).exists()

    def test_lien_site_organisme_avec_justification_accepte(self):
        site = SiteFactory()
        demandeur = RoleFactory(active=True, id_organisme=OrganismeFactory())
        reponse = _client(demandeur).post(
            f'/api/users/sites/{site.slug}/request_org_link/',
            {'justification': 'Co-gestion du site'}, format='json')
        assert reponse.status_code == 201, reponse.data


def _site_avec_validateurs():
    organisme = OrganismeFactory()
    site = SiteFactory()
    CorOgSiteFactory(id_site=site, uuid_og=organisme)
    admin = AdminOrganismeFactory(id_organisme=organisme)
    referent = RoleFactory(active=True)
    CorRoleSiteFactory(id_site=site, id_role=referent, referent=True, referent_valid=True)
    return site, organisme, admin, referent


class TestValidateursSansRequeteParDemande:

    def _requetes_pour(self, user, nombre):
        site, _, _, _ = _site_avec_validateurs()
        for _ in range(nombre):
            SiteAccessRequestFactory(target_site=site)
        with CaptureQueriesContext(connection) as requetes:
            ids = list(ValidationService.get_pending_requests_for_user(user).values_list('id', flat=True))
        return len(requetes.captured_queries), ids

    def test_le_nombre_de_requetes_ne_croit_pas_avec_les_demandes(self):
        validateur = RoleFactory(active=True)
        avec_2, ids_2 = self._requetes_pour(validateur, 2)
        ValidationRequest.objects.all().delete()
        avec_12, ids_12 = self._requetes_pour(validateur, 12)
        assert ids_2 == [] and ids_12 == []
        assert avec_12 <= avec_2 + 2, (avec_2, avec_12)

    def test_meme_resultat_que_le_calcul_demande_par_demande(self):
        """Le regroupement des calculs ne change pas qui valide quoi, pour tous
        les types de demande (jeu varié : sites, plans, organismes, comptes)."""
        site, organisme, admin, referent = _site_avec_validateurs()
        autre_site, autre_org, autre_admin, _ = _site_avec_validateurs()
        plan = PlanGestionFactory()
        plan.referents.add(referent)
        demandeur = RoleFactory(active=True, id_organisme=organisme)
        cible = RoleFactory(active=True, id_organisme=autre_org)
        SuperAdminFactory()

        for request_type in [t for t, _ in ValidationRequest.REQUEST_TYPES]:
            for s, o in ((site, organisme), (autre_site, autre_org)):
                ValidationRequestFactory(
                    request_type=request_type, requester=demandeur, target_site=s,
                    target_plan=plan, target_user=cible, requested_organisme=o)
            ValidationRequestFactory(request_type=request_type, requester=RoleFactory(active=True))

        demandes = list(ValidationRequest.objects.filter(status='pending'))
        groupes = ValidationService.validateurs_par_demande(demandes)
        for demande in demandes:
            attendu = ValidationService.get_validators_for_request(demande)
            assert groupes[demande.id] == attendu, demande.request_type

        for user in (admin, referent, autre_admin, demandeur, cible):
            attendu = sorted(d.id for d in demandes if ValidationService.can_validate_request(user, d))
            obtenu = sorted(ValidationService.get_pending_requests_for_user(user).values_list('id', flat=True))
            assert obtenu == attendu, user
