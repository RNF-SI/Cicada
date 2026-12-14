"""
#956 — prévenir le super admin qu'une nouvelle version de référentiel est
livrée : pastille du menu (versions livrées pas encore en service) et
notification dans l'application, une seule fois par version.
"""
import pytest
from django.core.management import call_command

from apps.notifications.models import Notification
from apps.plans import referentiel_actions as ra
from apps.plans.referentiels import livraison, moteur
from tests.factories.users import AdminOrganismeFactory, RoleFactory, SuperAdminFactory
from tests.integration.test_referentiel_types_action import (  # noqa: F401 — fixtures
    plans, referentiel,
)

URL = '/api/plans/referentiels/admin/a-decider/'


@pytest.fixture
def sans_version_generique(tmp_path, monkeypatch):
    """PressRef, TaxRef, HabRef : aucun dossier livré, quel que soit le dépôt."""
    vides = tmp_path / 'versions_vides'
    vides.mkdir()
    monkeypatch.setattr(moteur, 'DOSSIER_VERSIONS', vides)


def _annonces():
    return Notification.objects.filter(notification_type='referentiel_disponible')


@pytest.mark.django_db
class TestVersionsADecider:
    def test_reserve_au_super_admin(self, api_client, referentiel, sans_version_generique):
        api_client.force_authenticate(user=AdminOrganismeFactory())
        assert api_client.get(URL).status_code == 403

    def test_version_livree_pas_en_service(self, api_client, referentiel, sans_version_generique):
        api_client.force_authenticate(user=SuperAdminFactory())
        r = api_client.get(URL)
        assert r.status_code == 200
        assert r.data == {'total': 1, 'versions': [{
            'referentiel': 'TYPE_ACTION', 'referentiel_libelle': "Types d'action (Gestref)",
            'code': 'TEST_V1', 'libelle': 'Test V1'}]}

    def test_plus_rien_une_fois_appliquee(self, api_client, referentiel, plans, sans_version_generique):
        ra.appliquer(ra.charger_version(referentiel['nom']), envoyer_email=False)
        api_client.force_authenticate(user=SuperAdminFactory())
        assert api_client.get(URL).data == {'total': 0, 'versions': []}


@pytest.mark.django_db
class TestAnnonce:
    def test_une_notification_par_super_admin_sans_email(self, referentiel, sans_version_generique):
        a, b = SuperAdminFactory(), SuperAdminFactory()
        inactif = SuperAdminFactory(active=False)
        RoleFactory()  # simple utilisateur : pas prévenu

        call_command('annoncer_referentiels')

        notes = _annonces()
        assert {n.recipient_id for n in notes} == {a.pk, b.pk}
        assert inactif.pk not in {n.recipient_id for n in notes}
        n = notes.first()
        assert n.action_url == '/administration/referentiels'
        assert 'Test V1' in n.title + n.message
        assert not n.email_sent and n.priority not in ('high', 'critical')

    def test_une_seule_fois_par_version(self, referentiel, sans_version_generique):
        admin = SuperAdminFactory()
        livraison.annoncer()
        # Lue puis purgée (90 jours) : un redémarrage ne la renvoie pas.
        _annonces().delete()
        livraison.annoncer()
        livraison.annoncer()
        assert not _annonces().exists()
        # Un super admin nommé après coup ne la reçoit pas non plus : la pastille suffit.
        SuperAdminFactory()
        livraison.annoncer()
        assert not _annonces().exclude(recipient=admin).exists()

    def test_sans_super_admin_reportee(self, referentiel, sans_version_generique):
        """Installation neuve : pas encore de super admin au premier démarrage."""
        livraison.annoncer()
        admin = SuperAdminFactory()
        livraison.annoncer()
        assert list(_annonces().values_list('recipient_id', flat=True)) == [admin.pk]

    def test_rien_si_version_deja_en_service(self, referentiel, plans, sans_version_generique):
        ra.appliquer(ra.charger_version(referentiel['nom']), envoyer_email=False)
        SuperAdminFactory()
        livraison.annoncer()
        assert not _annonces().exists()
