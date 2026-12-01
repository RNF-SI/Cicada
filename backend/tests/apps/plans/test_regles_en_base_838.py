"""#838 — Règles tenues par la base ou par un verrou, plus par une lecture
suivie d'une écriture : deux requêtes simultanées ne passent plus toutes les
deux."""
import pytest
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.notifications.models import ValidationRequest
from apps.plans.models import CorRedacteurPlan
from apps.plans.models_operations import Financeur
from tests.factories.notifications import ValidationRequestFactory
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import OrganismeFactory, RoleFactory, SiteFactory

pytestmark = pytest.mark.django_db


def test_un_financeur_par_plan_nom_et_categorie_casse_comprise():
    plan = PlanGestionFactory()
    Financeur.objects.create(id_pg=plan, nom='Agence RMC', categorie_libre='Mécénat')
    with pytest.raises(IntegrityError), transaction.atomic():
        Financeur.objects.create(id_pg=plan, nom='agence rmc', categorie_libre='mécénat')
    Financeur.objects.create(id_pg=PlanGestionFactory(), nom='Agence RMC', categorie_libre='Mécénat')


def test_un_seul_redacteur_principal_par_plan():
    plan = PlanGestionFactory()
    CorRedacteurPlan.objects.create(plan_de_gestion=plan, uuid_og=OrganismeFactory(), principal=True)
    CorRedacteurPlan.objects.create(plan_de_gestion=plan, uuid_og=OrganismeFactory(), principal=False)
    with pytest.raises(IntegrityError), transaction.atomic():
        CorRedacteurPlan.objects.create(plan_de_gestion=plan, uuid_og=OrganismeFactory(), principal=True)


def test_une_seule_demande_en_attente_identique():
    demandeur, site = RoleFactory(), SiteFactory()
    ValidationRequestFactory(requester=demandeur, request_type='site_access', target_site=site, status='pending')
    ValidationRequestFactory(requester=demandeur, request_type='site_access', target_site=site, status='rejected')
    with pytest.raises(IntegrityError), transaction.atomic():
        ValidationRequestFactory(requester=demandeur, request_type='site_access', target_site=site,
                                 status='pending')


def test_l_annulation_verrouille_la_demande():
    """Même verrou qu'`approve` : une demande approuvée entre-temps n'est pas
    marquée « annulée » (accès accordé, mais statut faux)."""
    from unittest import mock
    demandeur = RoleFactory()
    demande = ValidationRequestFactory(requester=demandeur, request_type='site_access',
                                       target_site=SiteFactory(), status='pending')
    client = APIClient()
    client.force_authenticate(demandeur)
    vu = []
    origine = ValidationRequest.objects.select_for_update

    def espion(*args, **kwargs):
        vu.append(True)
        return origine(*args, **kwargs)

    with mock.patch.object(ValidationRequest.objects, 'select_for_update', side_effect=espion):
        reponse = client.post(f'/api/validations/{demande.pk}/cancel/')
    assert reponse.status_code == 200, reponse.content[:200]
    assert vu, "cancel doit relire la demande sous verrou"


def test_le_brouillon_enfant_est_controle_sous_verrou_du_parent():
    """Deux créations de version simultanées : la seconde, servie après la
    première (verrou du parent), voit le brouillon et est refusée."""
    from rest_framework.exceptions import ValidationError
    from apps.plans.services import PlanDuplicationService
    from tests.factories.users import SuperAdminFactory
    parent = PlanGestionFactory(statut='valide')
    PlanGestionFactory(statut='draft', plan_parent=parent)       # posé par la première requête
    with pytest.raises(ValidationError):
        PlanDuplicationService.creer_version(parent, SuperAdminFactory())
    with pytest.raises(ValidationError):
        PlanDuplicationService.duplicate_plan(parent, SuperAdminFactory(), copy_enjeux=False)


def test_migration_dedoublonne_sans_perte():
    """Doublons existants : financeur renommé, principal en trop retiré,
    demande en double annulée — rien n'est supprimé."""
    import importlib
    from django.apps import apps as django_apps
    from django.db import connection
    plan = PlanGestionFactory()
    with connection.cursor() as c:
        c.execute('ALTER TABLE general.t_financeurs DROP CONSTRAINT IF EXISTS financeur_unique_plan_nom_categorie')
        c.execute('DROP INDEX IF EXISTS general.financeur_unique_plan_nom_categorie')
        c.execute('DROP INDEX IF EXISTS general.redacteur_principal_unique')
        c.execute('DROP INDEX IF EXISTS ccd_notifications.demande_en_attente_unique')
    a = Financeur.objects.create(id_pg=plan, nom='Région', categorie_libre='')
    b = Financeur.objects.create(id_pg=plan, nom='région', categorie_libre='')
    p1 = CorRedacteurPlan.objects.create(plan_de_gestion=plan, uuid_og=OrganismeFactory(), principal=True)
    p2 = CorRedacteurPlan.objects.create(plan_de_gestion=plan, uuid_og=OrganismeFactory(), principal=True)
    demandeur, site = RoleFactory(), SiteFactory()
    d1 = ValidationRequestFactory(requester=demandeur, request_type='site_access', target_site=site, status='pending')
    d2 = ValidationRequestFactory(requester=demandeur, request_type='site_access', target_site=site, status='pending')

    importlib.import_module('apps.plans.migrations.0162_regles_en_base').dedoublonner(django_apps, None)
    importlib.import_module('apps.notifications.migrations.0014_regles_en_base').dedoublonner(django_apps, None)

    a.refresh_from_db(); b.refresh_from_db(); p1.refresh_from_db(); p2.refresh_from_db()
    d1.refresh_from_db(); d2.refresh_from_db()
    assert (a.nom, b.nom) == ('Région', 'région (2)')
    assert (p1.principal, p2.principal) == (True, False)
    assert {d1.status, d2.status} == {'pending', 'cancelled'}


def test_deux_inscriptions_en_attente_d_un_meme_organisme_restent_possibles():
    """Une inscription n'a pas de demandeur : hors de la contrainte."""
    organisme = OrganismeFactory()
    ValidationRequestFactory(requester=None, request_type='user_registration',
                             requested_organisme=organisme, status='pending')
    ValidationRequestFactory(requester=None, request_type='user_registration',
                             requested_organisme=organisme, status='pending')
    assert ValidationRequest.objects.filter(request_type='user_registration', status='pending').count() == 2
