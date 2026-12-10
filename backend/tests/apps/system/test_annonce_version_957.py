"""
#957 — prévenir le super admin qu'une nouvelle version de CICADA est publiée :
pastille du menu (endpoint léger) et notification dans l'application, une
seule fois par version.
"""
import json

import pytest

from apps.core.models import SiteConfiguration
from apps.notifications.models import Notification
from apps.system import annonce_version, api_views
from apps.system.tasks import annoncer_mise_a_jour
from tests.factories.users import AdminOrganismeFactory, RoleFactory, SuperAdminFactory

URL = '/api/system/mise-a-jour-disponible/'


@pytest.fixture
def annonce(tmp_path, monkeypatch):
    """Écrit update_available.json comme cicada-heartbeat ; version installée 1.0.5."""
    fichier = tmp_path / 'update_available.json'
    monkeypatch.setattr(api_views, 'UPDATE_AVAILABLE_FILE', fichier)
    monkeypatch.setattr(api_views, '__version__', '1.0.5')

    def ecrire(latest):
        fichier.write_text(json.dumps({'update_available': True, 'current_version': '1.0.5',
                                       'latest_version': latest}))
    return ecrire


def _notes():
    return Notification.objects.filter(notification_type='mise_a_jour_disponible')


@pytest.mark.django_db
class TestEndpoint:
    def test_reserve_au_super_admin(self, api_client, annonce):
        api_client.force_authenticate(user=AdminOrganismeFactory())
        assert api_client.get(URL).status_code == 403

    def test_version_plus_recente(self, api_client, annonce):
        annonce('1.1.0')
        api_client.force_authenticate(user=SuperAdminFactory())
        assert api_client.get(URL).json() == {
            'update_available': True, 'current_version': '1.0.5', 'latest_version': '1.1.0'}

    def test_a_jour_ou_sans_heartbeat(self, api_client, annonce):
        api_client.force_authenticate(user=SuperAdminFactory())
        assert api_client.get(URL).json()['update_available'] is False  # pas de fichier
        annonce('1.0.5')
        assert api_client.get(URL).json()['update_available'] is False


@pytest.mark.django_db
class TestAnnonce:
    def test_une_notification_par_super_admin_sans_email(self, annonce):
        a, b = SuperAdminFactory(), SuperAdminFactory()
        SuperAdminFactory(active=False)
        RoleFactory()
        annonce('1.1.0')

        annoncer_mise_a_jour()

        notes = _notes()
        assert {n.recipient_id for n in notes} == {a.pk, b.pk}
        n = notes.first()
        assert n.action_url == '/administration/mise-a-jour'
        assert '1.1.0' in n.title
        assert not n.email_sent and n.priority not in ('high', 'critical')

    def test_une_seule_fois_par_version(self, annonce):
        SuperAdminFactory()
        annonce('1.1.0')
        annonce_version.annoncer()
        _notes().delete()  # lue puis purgée : l'heure suivante ne la renvoie pas
        annonce_version.annoncer()
        assert not _notes().exists()
        # Une version plus récente encore : nouvelle annonce.
        annonce('1.2.0')
        annonce_version.annoncer()
        assert list(_notes().values_list('title', flat=True)) == [
            'Nouvelle version de CICADA disponible : 1.2.0']
        assert SiteConfiguration.get_instance().version_maj_annoncee == '1.2.0'

    def test_rien_si_a_jour_ou_sans_heartbeat(self, annonce):
        SuperAdminFactory()
        annonce_version.annoncer()
        annonce('1.0.5')
        annonce_version.annoncer()
        assert not _notes().exists()

    def test_sans_super_admin_reportee(self, annonce):
        annonce('1.1.0')
        annonce_version.annoncer()
        admin = SuperAdminFactory()
        annonce_version.annoncer()
        assert list(_notes().values_list('recipient_id', flat=True)) == [admin.pk]
