"""
#938 — Annoncer une mise à jour à tous les utilisateurs.

`GET /api/system/annonce/` (public, lu par le bandeau de chaque écran) et
`/api/system/annonce/gestion/` (super admin : annoncer, retirer).
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import SiteConfiguration
from apps.notifications.models import Notification
from apps.system import annonce, api_views
from tests.factories.users import AdminOrganismeFactory, RoleFactory, SuperAdminFactory

PUBLIC = '/api/system/annonce/'
GESTION = '/api/system/annonce/gestion/'


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def super_admin(api_client):
    admin = SuperAdminFactory()
    api_client.force_authenticate(user=admin)
    return admin


@pytest.fixture(autouse=True)
def sans_declencheur(tmp_path, monkeypatch):
    monkeypatch.setattr(api_views, 'UPDATE_TRIGGER_FILE', tmp_path / 'update_trigger.json')
    return tmp_path / 'update_trigger.json'


def _demande(**kw):
    return {'debut': (timezone.now() + timedelta(hours=2)).isoformat(),
            'duree_minutes': 20, 'message': '', **kw}


@pytest.mark.django_db
class TestLecturePublique:
    def test_sans_annonce(self, api_client):
        r = api_client.get(PUBLIC)
        assert r.status_code == 200
        assert r.data['annonce'] is None
        assert r.data['mise_a_jour_lancee'] is False
        assert r.data['version']

    def test_lisible_sans_connexion_meme_avec_un_jeton_invalide(self, api_client, super_admin):
        api_client.put(GESTION, _demande(), format='json')
        anonyme = APIClient()
        anonyme.credentials(HTTP_AUTHORIZATION='Bearer jeton-perime')
        r = anonyme.get(PUBLIC)
        assert r.status_code == 200
        assert r.data['annonce']['duree_minutes'] == 20
        assert r.data['annonce']['commencee'] is False

    def test_mise_a_jour_lancee(self, api_client, sans_declencheur):
        sans_declencheur.write_text('{}')
        assert api_client.get(PUBLIC).data['mise_a_jour_lancee'] is True


@pytest.mark.django_db
class TestDroits:
    @pytest.mark.parametrize('fabrique', [RoleFactory, AdminOrganismeFactory])
    def test_reserve_au_super_admin(self, api_client, fabrique):
        api_client.force_authenticate(user=fabrique())
        assert api_client.put(GESTION, _demande(), format='json').status_code == 403
        assert api_client.delete(GESTION).status_code == 403
        assert api_client.get(GESTION).status_code == 403

    def test_anonyme_refuse(self, api_client):
        assert api_client.put(GESTION, _demande(), format='json').status_code == 401


@pytest.mark.django_db
class TestAnnoncer:
    def test_annonce_visible_puis_retiree(self, api_client, super_admin):
        r = api_client.put(GESTION, _demande(message='Nouvelle version 1.0'), format='json')
        assert r.status_code == 200, r.data
        assert r.data['annonce']['message'] == 'Nouvelle version 1.0'
        assert r.data['notifies'] == 0
        assert api_client.get(PUBLIC).data['annonce'] is not None

        r = api_client.delete(GESTION)
        assert r.status_code == 200
        assert api_client.get(PUBLIC).data['annonce'] is None

    def test_date_passee_refusee(self, api_client, super_admin):
        debut = (timezone.now() - timedelta(hours=1)).isoformat()
        r = api_client.put(GESTION, _demande(debut=debut), format='json')
        assert r.status_code == 400
        assert 'debut' in r.data

    def test_maintenant_accepte_et_deja_commencee(self, api_client, super_admin):
        r = api_client.put(GESTION, _demande(debut=timezone.now().isoformat()), format='json')
        assert r.status_code == 200
        assert r.data['annonce']['commencee'] is True

    @pytest.mark.parametrize('duree', [0, 241])
    def test_duree_bornee(self, api_client, super_admin, duree):
        r = api_client.put(GESTION, _demande(duree_minutes=duree), format='json')
        assert r.status_code == 400

    def test_notifie_chaque_compte_actif(self, api_client, super_admin):
        actif = RoleFactory()
        inactif = RoleFactory(active=False)
        anonymise = RoleFactory(is_anonymized=True)
        r = api_client.put(GESTION, _demande(notifier=True), format='json')
        assert r.status_code == 200
        recus = set(Notification.objects.filter(
            reference='annonce_mise_a_jour').values_list('recipient_id', flat=True))
        assert actif.pk in recus and super_admin.pk in recus
        assert inactif.pk not in recus and anonymise.pk not in recus
        assert r.data['notifies'] == len(recus)
        assert r.data['notifiee'] is True

    def test_sans_notifier_aucune_notification(self, api_client, super_admin):
        RoleFactory()
        api_client.put(GESTION, _demande(email=True), format='json')
        assert not Notification.objects.filter(reference='annonce_mise_a_jour').exists()

    def test_retrait_previent_ceux_qui_avaient_ete_notifies(self, api_client, super_admin):
        RoleFactory()
        api_client.put(GESTION, _demande(notifier=True), format='json')
        avant = Notification.objects.filter(reference='annonce_mise_a_jour').count()
        r = api_client.delete(GESTION)
        assert r.data['notifies'] == avant
        assert Notification.objects.filter(
            reference='annonce_mise_a_jour', title__contains='annulée').count() == avant

    def test_journalise(self, api_client, super_admin):
        from apps.core.models import ActivityLog
        api_client.put(GESTION, _demande(), format='json')
        log = ActivityLog.objects.filter(entity_type='instance', visibility='system').latest('pk')
        assert 'annoncée' in log.description


@pytest.mark.django_db
class TestFinDeLAnnonce:
    def _poser(self, debut, duree=15, version=None):
        config = SiteConfiguration.get_instance()
        config.maintenance_debut = debut
        config.maintenance_duree_minutes = duree
        config.maintenance_version = version or annonce.__version__
        config.save()
        return config

    def test_echue_une_fois_la_duree_passee(self, api_client):
        self._poser(timezone.now() - timedelta(minutes=30), duree=15)
        assert api_client.get(PUBLIC).data['annonce'] is None

    def test_effacee_quand_une_autre_version_a_demarre(self, api_client):
        """La mise à jour est faite : inutile d'attendre la fin de la durée prévue."""
        self._poser(timezone.now() - timedelta(minutes=2), duree=60, version='0.0.1-avant')
        assert api_client.get(PUBLIC).data['annonce'] is None

    def test_en_cours(self, api_client):
        self._poser(timezone.now() - timedelta(minutes=2), duree=60)
        a = api_client.get(PUBLIC).data['annonce']
        assert a['commencee'] is True


@pytest.mark.django_db
class TestUtilisateursActifs:
    def test_compte_les_passages_recents_hors_soi(self, api_client, super_admin):
        RoleFactory(derniere_activite=timezone.now() - timedelta(minutes=3))
        RoleFactory(derniere_activite=timezone.now() - timedelta(hours=2))
        RoleFactory(derniere_activite=timezone.now(), active=False)
        super_admin.derniere_activite = timezone.now()
        super_admin.save(update_fields=['derniere_activite'])
        assert api_client.get(GESTION).data['utilisateurs_actifs'] == 1


@pytest.mark.django_db
class TestFinConstateeEtLancement:
    def test_resultat_de_l_hote_posterieur_au_debut_clot_l_annonce(
            self, api_client, super_admin, tmp_path, monkeypatch):
        """Mise à jour défaite (même version qui tourne) : l'annonce ne reste
        pas « en cours » jusqu'à la fin de la durée prévue."""
        import json
        api_client.put(GESTION, _demande(debut=timezone.now().isoformat(),
                                         duree_minutes=60), format='json')
        resultat = tmp_path / 'update_result.json'
        monkeypatch.setattr(api_views, 'UPDATE_RESULT_FILE', resultat)
        assert api_client.get(PUBLIC).data['annonce'] is not None
        resultat.write_text(json.dumps({
            'statut': 'echec_retour_fait',
            'timestamp': (timezone.now() + timedelta(seconds=1)).isoformat()}))
        assert api_client.get(PUBLIC).data['annonce'] is None

    def test_resultat_ancien_ignore(self, api_client, super_admin, tmp_path, monkeypatch):
        import json
        resultat = tmp_path / 'update_result.json'
        resultat.write_text(json.dumps({
            'statut': 'reussie',
            'timestamp': (timezone.now() - timedelta(days=3)).isoformat()}))
        monkeypatch.setattr(api_views, 'UPDATE_RESULT_FILE', resultat)
        api_client.put(GESTION, _demande(), format='json')
        assert api_client.get(PUBLIC).data['annonce'] is not None

    def test_lancer_sans_annonce_en_pose_une_en_cours(self, api_client, super_admin):
        r = api_client.post('/api/system/trigger-update/', {'version': '99.0.0'}, format='json')
        assert r.status_code == 200, r.data
        a = api_client.get(PUBLIC).data['annonce']
        assert a['commencee'] is True
        assert a['duree_minutes'] == annonce.DUREE_PAR_DEFAUT
        assert not Notification.objects.filter(reference='annonce_mise_a_jour').exists()

    def test_lancer_avance_une_annonce_prevue_plus_tard(self, api_client, super_admin):
        api_client.put(GESTION, _demande(duree_minutes=30, message='Version 1.0'), format='json')
        api_client.post('/api/system/trigger-update/', {'version': '99.0.0'}, format='json')
        a = api_client.get(PUBLIC).data['annonce']
        assert a['commencee'] is True
        assert a['duree_minutes'] == 30 and a['message'] == 'Version 1.0'
