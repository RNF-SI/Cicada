"""
Déclaration de la structure auprès du service de suivi RNF.

`/api/system/declaration/` (super admin) : lire ce que le suivi sait de la
structure, lui dire le nom de l'organisme et — avec l'accord de
l'administrateur — qui prévenir. Les appels au suivi sont simulés.
"""
from unittest.mock import MagicMock

import pytest
import requests
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import ActivityLog
from apps.system import declaration
from tests.factories.users import AdminOrganismeFactory, RoleFactory, SuperAdminFactory

URL = '/api/system/declaration/'
URL_RAPPEL = '/api/system/declaration/rappel/'
JETON = '0b6f8a52-1c1d-4f0e-9d3a-5f1f0a6f2b11'
DEMANDE = {'structure': 'CEN Essai', 'contact_nom': 'Ada Martin', 'contact_email': 'ada@cen-essai.org'}


def reponse(statut, corps=None, type_contenu='application/json'):
    r = MagicMock()
    r.status_code = statut
    r.headers = {'Content-Type': type_contenu}
    r.json.return_value = corps if corps is not None else {}
    return r


@pytest.fixture(autouse=True)
def cache_vide():
    """Le rappel garde en cache ce que le suivi a répondu : chaque test repart de zéro."""
    cache.delete(declaration.CLE_RAPPEL)
    yield
    cache.delete(declaration.CLE_RAPPEL)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def super_admin(api_client):
    admin = SuperAdminFactory(prenom_role='Ada', nom_role='Martin', email='ada@cen-essai.org')
    api_client.force_authenticate(user=admin)
    return admin


@pytest.fixture
def suivi(monkeypatch):
    """Service de suivi simulé : `suivi.return_value` ou `suivi.side_effect` par test."""
    monkeypatch.setattr(declaration, 'instance_token', lambda: JETON)
    monkeypatch.setattr(declaration, 'tracking_api_url', lambda: 'https://suivi.test/api')
    appel = MagicMock()
    monkeypatch.setattr(declaration.requests, 'request', appel)
    return appel


@pytest.mark.django_db
@pytest.mark.integration
class TestDroits:
    def test_sans_connexion(self, api_client):
        assert api_client.get(URL).status_code == 401

    @pytest.mark.parametrize('fabrique', [RoleFactory, AdminOrganismeFactory])
    def test_reserve_au_super_admin(self, api_client, suivi, fabrique):
        api_client.force_authenticate(user=fabrique())
        assert api_client.get(URL).status_code == 403
        assert api_client.put(URL, DEMANDE, format='json').status_code == 403
        suivi.assert_not_called()


@pytest.mark.django_db
@pytest.mark.integration
class TestLecture:
    def test_organisme_et_contact_declares(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {
            'rgpd_consent': True, 'structure_name': 'CEN Essai', 'admin_name': 'Ada Martin',
            'admin_email': 'ada@cen-essai.org', 'rgpd_consent_date': '2026-12-09T10:00:00+01:00',
        })
        corps = api_client.get(URL).json()
        assert corps['disponible'] is True and corps['declaree'] is True
        assert corps['structure'] == 'CEN Essai'
        assert corps['contact_autorise'] is True and corps['contact_email'] == 'ada@cen-essai.org'
        methode, url = suivi.call_args.args
        assert (methode, url) == ('GET', 'https://suivi.test/api/instances/me/')
        assert suivi.call_args.kwargs['headers'] == {'X-Instance-Token': JETON}

    def test_organisme_seul_le_contact_n_est_jamais_repris_sans_accord(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {'rgpd_consent': False, 'structure_name': 'CEN Essai',
                                           'admin_name': 'Reliquat', 'admin_email': 'reliquat@x.test'})
        corps = api_client.get(URL).json()
        assert corps['declaree'] is True and corps['structure'] == 'CEN Essai'
        assert corps['contact_autorise'] is False
        assert (corps['contact_nom'], corps['contact_email']) == ('', '')

    def test_instance_sans_nom_propose_le_compte_connecte(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {'rgpd_consent': False, 'structure_name': None})
        corps = api_client.get(URL).json()
        assert corps['declaree'] is False and corps['structure'] == ''
        assert corps['proposition']['contact_email'] == 'ada@cen-essai.org'
        assert corps['proposition']['contact_nom'] == super_admin.get_full_name()

    def test_instance_inconnue_du_suivi_reste_declarable(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(403)
        corps = api_client.get(URL).json()
        assert corps['disponible'] is True and corps['declaree'] is False

    def test_refus_d_un_proxy_rend_le_suivi_indisponible(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(403, type_contenu='text/html')
        corps = api_client.get(URL).json()
        assert corps['disponible'] is False and corps['raison'] == 'suivi_indisponible'

    def test_sans_jeton(self, api_client, super_admin, suivi, monkeypatch):
        monkeypatch.setattr(declaration, 'instance_token', lambda: None)
        corps = api_client.get(URL).json()
        assert corps['disponible'] is False and corps['raison'] == 'jeton_absent'
        suivi.assert_not_called()

    @pytest.mark.parametrize('panne', [requests.ConnectionError('x'), None])
    def test_suivi_injoignable_ou_en_erreur(self, api_client, super_admin, suivi, panne):
        if panne:
            suivi.side_effect = panne
        else:
            suivi.return_value = reponse(500)
        corps = api_client.get(URL).json()
        assert corps['disponible'] is False and corps['raison'] == 'suivi_indisponible'

    def test_le_jeton_ne_sort_jamais(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {'rgpd_consent': True, 'structure_name': 'CEN Essai'})
        assert JETON not in api_client.get(URL).content.decode()


@pytest.mark.django_db
@pytest.mark.integration
class TestDeclarer:
    def test_declare_et_journalise(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {
            'rgpd_consent': True, 'structure_name': 'CEN Essai', 'admin_name': 'Ada Martin',
            'admin_email': 'ada@cen-essai.org', 'rgpd_consent_date': '2026-12-09T10:00:00+01:00'})
        r = api_client.put(URL, {**DEMANDE, 'structure': '  CEN Essai '}, format='json')
        assert r.status_code == 200 and r.json()['declaree'] is True
        methode, url = suivi.call_args.args
        assert (methode, url) == ('PATCH', 'https://suivi.test/api/instances/me/')
        assert suivi.call_args.kwargs['json'] == {
            'rgpd_consent': True, 'structure_name': 'CEN Essai', 'admin_name': 'Ada Martin',
            'admin_email': 'ada@cen-essai.org'}
        trace = ActivityLog.objects.get(entity_type='instance', action='update')
        assert 'CEN Essai' in trace.description and trace.visibility == 'system'
        # Le contact est une donnée personnelle : il ne va pas au journal.
        assert 'ada@cen-essai.org' not in f"{trace.description}{trace.metadata}"

    def test_instance_inconnue_s_enregistre_avec_son_nom(self, api_client, super_admin, suivi):
        suivi.side_effect = [reponse(403), reponse(201, {'status': 'registered'})]
        r = api_client.put(URL, DEMANDE, format='json')
        assert r.status_code == 200 and r.json()['structure'] == 'CEN Essai'
        methode, url = suivi.call_args.args
        assert (methode, url) == ('POST', 'https://suivi.test/api/instances/register/')
        corps = suivi.call_args.kwargs['json']
        assert corps['token'] == JETON and corps['rgpd_consent'] is True
        assert corps['structure_name'] == 'CEN Essai'
        # À l'enregistrement, le jeton voyage dans le corps, pas en en-tête.
        assert suivi.call_args.kwargs['headers'] == {}

    def test_instance_desactivee_au_suivi(self, api_client, super_admin, suivi):
        suivi.side_effect = [reponse(403), reponse(200, {'status': 'already_registered'})]
        r = api_client.put(URL, DEMANDE, format='json')
        assert r.status_code == 409 and r.json()['erreur'] == 'instance_refusee'
        assert not ActivityLog.objects.filter(entity_type='instance').exists()

    def test_refus_d_un_proxy_n_est_pas_une_desactivation(self, api_client, super_admin, suivi):
        # Page 403 d'Apache devant le suivi (méthode PATCH bloquée) : le suivi
        # ne s'est pas prononcé, on ne tente pas d'enregistrement.
        suivi.return_value = reponse(403, type_contenu='text/html; charset=iso-8859-1')
        r = api_client.put(URL, DEMANDE, format='json')
        assert r.status_code == 502 and r.json()['erreur'] == 'suivi_indisponible'
        assert suivi.call_count == 1
        assert not ActivityLog.objects.filter(entity_type='instance').exists()

    def test_organisme_seul_sans_contact(self, api_client, super_admin, suivi):
        """Sans adresse, l'accord n'est pas donné : seul le nom de l'organisme part."""
        suivi.return_value = reponse(200, {'rgpd_consent': False, 'structure_name': 'CEN Essai'})
        r = api_client.put(URL, {'structure': 'CEN Essai'}, format='json')
        assert r.status_code == 200
        assert r.json()['declaree'] is True and r.json()['contact_autorise'] is False
        assert suivi.call_args.kwargs['json'] == {'rgpd_consent': False, 'structure_name': 'CEN Essai'}
        trace = ActivityLog.objects.get(entity_type='instance', action='update')
        assert trace.metadata == {'structure': 'CEN Essai', 'contact_autorise': False}

    def test_retirer_le_contact_garde_l_organisme(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {'rgpd_consent': False, 'structure_name': 'CEN Essai',
                                           'admin_name': None, 'admin_email': None})
        r = api_client.put(URL, {'structure': 'CEN Essai', 'contact_nom': '', 'contact_email': ''},
                           format='json')
        assert r.status_code == 200 and r.json()['structure'] == 'CEN Essai'
        envoye = suivi.call_args.kwargs['json']
        assert envoye['rgpd_consent'] is False and 'admin_email' not in envoye

    def test_suivi_qui_n_enregistre_pas_le_nom(self, api_client, super_admin, suivi):
        """Un suivi d'avant la séparation efface le nom avec le contact : le dire."""
        suivi.return_value = reponse(200, {'rgpd_consent': False, 'structure_name': None})
        r = api_client.put(URL, {'structure': 'CEN Essai'}, format='json')
        assert r.status_code == 502 and r.json()['erreur'] == 'declaration_non_enregistree'
        assert not ActivityLog.objects.filter(entity_type='instance').exists()

    def test_organisme_requis(self, api_client, super_admin, suivi):
        r = api_client.put(URL, {**DEMANDE, 'structure': ' '}, format='json')
        assert r.status_code == 400 and 'structure' in r.json()
        suivi.assert_not_called()

    def test_nom_de_contact_sans_adresse_refuse(self, api_client, super_admin, suivi):
        r = api_client.put(URL, {'structure': 'CEN Essai', 'contact_nom': 'Ada Martin'}, format='json')
        assert r.status_code == 400 and 'contact_email' in r.json()
        suivi.assert_not_called()

    def test_adresse_invalide(self, api_client, super_admin, suivi):
        r = api_client.put(URL, {**DEMANDE, 'contact_email': 'pas-une-adresse'}, format='json')
        assert r.status_code == 400
        suivi.assert_not_called()

    def test_refus_du_suivi(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(400, {'admin_email': ['invalide']})
        r = api_client.put(URL, DEMANDE, format='json')
        assert r.status_code == 400 and r.json()['erreur'] == 'declaration_refusee'

    def test_suivi_injoignable(self, api_client, super_admin, suivi):
        suivi.side_effect = requests.Timeout('x')
        r = api_client.put(URL, DEMANDE, format='json')
        assert r.status_code == 502 and r.json()['erreur'] == 'suivi_indisponible'
        assert not ActivityLog.objects.filter(entity_type='instance').exists()

    def test_trop_de_demandes(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(429)
        assert api_client.put(URL, DEMANDE, format='json').status_code == 429

    def test_sans_jeton(self, api_client, super_admin, suivi, monkeypatch):
        monkeypatch.setattr(declaration, 'instance_token', lambda: None)
        r = api_client.put(URL, DEMANDE, format='json')
        assert r.status_code == 409 and r.json()['erreur'] == 'jeton_absent'


@pytest.mark.django_db
@pytest.mark.integration
def test_pas_d_effacement_depuis_l_application(api_client, super_admin, suivi):
    """Le nom de l'organisme se corrige, il ne se retire pas ; le contact se retire par PUT."""
    assert api_client.delete(URL).status_code == 405
    suivi.assert_not_called()


@pytest.mark.django_db
@pytest.mark.integration
class TestRappel:
    """Bandeau du super administrateur : le suivi connaît l'instance, pas son organisme."""

    def test_reserve_au_super_admin(self, api_client, suivi):
        assert api_client.get(URL_RAPPEL).status_code == 401
        api_client.force_authenticate(user=AdminOrganismeFactory())
        assert api_client.get(URL_RAPPEL).status_code == 403
        suivi.assert_not_called()

    @pytest.mark.parametrize('nom, attendu', [(None, True), ('', True), ('CEN Essai', False)])
    def test_rappel_selon_le_nom_connu_du_suivi(self, api_client, super_admin, suivi, nom, attendu):
        suivi.return_value = reponse(200, {'rgpd_consent': False, 'structure_name': nom})
        assert api_client.get(URL_RAPPEL).json() == {'a_declarer': attendu}

    def test_la_reponse_du_suivi_est_gardee(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {'structure_name': None})
        for _ in range(3):
            assert api_client.get(URL_RAPPEL).json()['a_declarer'] is True
        assert suivi.call_count == 1

    @pytest.mark.parametrize('cas', ['panne', 'erreur', 'inconnue'])
    def test_jamais_de_rappel_quand_on_ne_sait_pas(self, api_client, super_admin, suivi, cas):
        if cas == 'panne':
            suivi.side_effect = requests.ConnectionError('x')
        else:
            suivi.return_value = reponse(500 if cas == 'erreur' else 403)
        assert api_client.get(URL_RAPPEL).json() == {'a_declarer': False}
        # Un suivi muet n'est pas interrogé à chaque page.
        api_client.get(URL_RAPPEL)
        assert suivi.call_count == 1

    def test_sans_jeton_ni_appel_ni_rappel(self, api_client, super_admin, suivi, monkeypatch):
        monkeypatch.setattr(declaration, 'instance_token', lambda: None)
        assert api_client.get(URL_RAPPEL).json() == {'a_declarer': False}
        suivi.assert_not_called()

    def test_declarer_fait_disparaitre_le_rappel(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {'structure_name': None})
        assert api_client.get(URL_RAPPEL).json()['a_declarer'] is True
        suivi.return_value = reponse(200, {'rgpd_consent': False, 'structure_name': 'CEN Essai'})
        assert api_client.put(URL, {'structure': 'CEN Essai'}, format='json').status_code == 200
        appels = suivi.call_count
        assert api_client.get(URL_RAPPEL).json()['a_declarer'] is False
        assert suivi.call_count == appels  # réponse connue : pas de nouvel appel

    def test_ouvrir_la_page_rafraichit_le_rappel(self, api_client, super_admin, suivi):
        suivi.return_value = reponse(200, {'structure_name': None})
        assert api_client.get(URL_RAPPEL).json()['a_declarer'] is True
        # Le heartbeat de la nuit a transmis la déclaration gardée à l'installation.
        suivi.return_value = reponse(200, {'structure_name': 'CEN Essai'})
        api_client.get(URL)
        assert api_client.get(URL_RAPPEL).json()['a_declarer'] is False
