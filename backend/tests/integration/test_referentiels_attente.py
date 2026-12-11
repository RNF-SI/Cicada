"""
#921 (§ 4) — vue de suivi pour le super admin : les éléments qui attendent
encore le choix d'un référent, plan par plan, et la relance des référents.

- `GET  /api/plans/referentiels/admin/<ref>/attente/` : par plan, nombre en
  attente, date du passage, destinataires ; plans sans destinataire signalés ;
- `POST /api/plans/referentiels/admin/<ref>/relancer/` : une notification
  avec e-mail par destinataire, tous plans confondus (`plan` pour un seul).
"""
from unittest import mock

import pytest

from apps.notifications.models import Notification
from apps.plans import referentiel_actions as ref
from apps.plans.referentiels import moteur
from tests.factories.users import RoleFactory, SuperAdminFactory
from tests.integration.test_referentiel_types_action import (  # noqa: F401 (fixtures)
    _appliquer, _plan_avec_actions, plans, referentiel,
)
from tests.integration.test_referentiels_generiques import (  # noqa: F401 (fixtures)
    _appliquer as _appliquer_generique, donnees,
)

pytestmark = pytest.mark.django_db

URL = '/api/plans/referentiels/admin/{}/{}/'


@pytest.fixture
def admin_client(api_client):
    api_client.force_authenticate(user=SuperAdminFactory())
    return api_client


class TestVueDeSuivi:
    def test_par_plan(self, admin_client, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        r = admin_client.get(URL.format('TYPE_ACTION', 'attente'))
        assert r.status_code == 200, r.content
        assert r.data['total'] == 3
        assert r.data['passage']['vers'] == 'Test V1'
        par_plan = {p['id_pg']: p for p in r.data['plans']}
        assert par_plan[plans['p1'].pk]['en_attente'] == 2
        assert par_plan[plans['p2'].pk]['en_attente'] == 1
        assert plans['p3'].pk not in par_plan          # rien en attente
        assert sorted(par_plan[plans['p1'].pk]['destinataires']) == sorted(
            [plans['alice'].get_full_name(), plans['bob'].get_full_name()])
        assert par_plan[plans['p1'].pk]['sans_destinataire'] is False

    def test_plan_sans_destinataire_signale(self, admin_client, referentiel, plans):
        plans['p2'].referents.clear()
        _appliquer(referentiel, envoyer_email=False)
        r = admin_client.get(URL.format('TYPE_ACTION', 'attente'))
        p2 = next(p for p in r.data['plans'] if p['id_pg'] == plans['p2'].pk)
        assert p2['sans_destinataire'] is True and p2['destinataires'] == []

    def test_sans_passage(self, admin_client, referentiel, plans):
        r = admin_client.get(URL.format('TYPE_ACTION', 'attente'))
        assert r.status_code == 200 and r.data == {'passage': None, 'total': 0, 'plans': []}

    def test_choix_fait_quitte_la_vue(self, admin_client, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        op = plans['op_arb2']
        ref.actualiser_type(op, ref.Nomenclature.objects.get(
            id_type__mnemonique=ref.TYPE_ACTION, cd_nomenclature='CS.1.1'), plans['alice'],
            type_attendu_id=op.id_type_action_id)
        r = admin_client.get(URL.format('TYPE_ACTION', 'attente'))
        assert plans['p2'].pk not in {p['id_pg'] for p in r.data['plans']}

    def test_reserve_au_super_admin(self, api_client, referentiel, plans):
        api_client.force_authenticate(user=plans['alice'])
        assert api_client.get(URL.format('TYPE_ACTION', 'attente')).status_code == 403
        assert api_client.post(URL.format('TYPE_ACTION', 'relancer'), {}, format='json').status_code == 403

    def test_autre_referentiel(self, admin_client, donnees):
        _appliquer_generique('TAXREF', 'v19')
        r = admin_client.get(URL.format('TAXREF', 'attente'))
        assert r.status_code == 200 and r.data['total'] == 1
        assert r.data['plans'][0]['id_pg'] == donnees['plan'].pk


class TestRelance:
    def test_une_notification_avec_e_mail_par_destinataire(self, admin_client, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        with mock.patch('apps.notifications.tasks.mettre_en_file_apres_commit') as file:
            r = admin_client.post(URL.format('TYPE_ACTION', 'relancer'), {}, format='json')
        assert r.status_code == 200, r.content
        assert r.data['destinataires'] == 2
        rappels = Notification.objects.filter(title__startswith='Rappel')
        assert set(rappels.values_list('recipient', flat=True)) == {plans['alice'].pk, plans['bob'].pk}
        alice = rappels.get(recipient=plans['alice'])
        assert '3 action(s)' in alice.message and alice.action_url == ref.URL_A_ACTUALISER
        assert file.call_count == 2                          # un e-mail chacun

    def test_un_seul_plan(self, admin_client, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        r = admin_client.post(URL.format('TYPE_ACTION', 'relancer'), {'plan': plans['p2'].pk},
                              format='json')
        assert r.data['destinataires'] == 1
        alice = Notification.objects.get(title__startswith='Rappel')
        assert alice.recipient == plans['alice'] and '1 action(s)' in alice.message

    def test_rien_a_relancer(self, admin_client, referentiel, plans):
        r = admin_client.post(URL.format('TYPE_ACTION', 'relancer'), {}, format='json')
        assert r.status_code == 200 and r.data['destinataires'] == 0

    def test_annuler_le_passage_retire_les_rappels(self, admin_client, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        admin_client.post(URL.format('TYPE_ACTION', 'relancer'), {}, format='json')
        ref.annuler(ref.charger_version(referentiel['nom']))
        assert not Notification.objects.filter(title__startswith='Rappel').exists()

    def test_autre_referentiel(self, admin_client, donnees):
        _appliquer_generique('TAXREF', 'v19')
        r = admin_client.post(URL.format('TAXREF', 'relancer'), {}, format='json')
        assert r.data['destinataires'] == 2
        notif = Notification.objects.filter(title__startswith='Rappel').first()
        assert '1 élément(s)' in notif.message and 'Taxons (TaxRef)' in notif.message


def test_un_admin_d_organisme_n_est_pas_un_super_admin(api_client, referentiel, plans):
    api_client.force_authenticate(user=RoleFactory(role_level='admin_og'))
    assert api_client.get(URL.format('TYPE_ACTION', 'attente')).status_code == 403
