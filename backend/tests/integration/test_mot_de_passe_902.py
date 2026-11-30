"""#902 — mot de passe.

- un mot de passe trop proche du compte (identifiant, nom, prénom, e-mail) est
  refusé à la réinitialisation par lien comme au changement depuis le profil ;
- changer son propre mot de passe depuis le profil garde la session en cours
  (nouveaux jetons) et ferme les autres, comme avant ;
- `auth_provider` dit si le mot de passe CICADA se change ici.
"""
import pytest
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from apps.authentication.serializers import reponse_connexion
from tests.factories.users import RoleFactory

pytestmark = pytest.mark.django_db

ANCIEN = 'Ancien-mot-de-passe-2026'
VALIDE = 'Tournesol-Lagune-48'


@pytest.fixture
def compte():
    user = RoleFactory(identifiant='marguerite.lespinasse', nom_role='Lespinasse',
                       prenom_role='Marguerite', email='marguerite.lespinasse@exemple.fr', active=True)
    user.set_password(ANCIEN)
    user.save()
    return user


def _client(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


class TestRessemblanceAvecLeCompte:

    def test_reinitialisation_refuse_un_mot_de_passe_proche_du_compte(self, compte):
        reponse = _client().post('/api/auth/password-reset/confirm/', {
            'uid': urlsafe_base64_encode(force_bytes(compte.pk)),
            'token': default_token_generator.make_token(compte),
            'new_password': 'Lespinasse2026',
        }, format='json')

        assert reponse.status_code == 400, reponse.data
        compte.refresh_from_db()
        assert compte.check_password(ANCIEN)

    def test_changement_refuse_un_mot_de_passe_proche_du_compte(self, compte):
        reponse = _client(compte).post(f'/api/users/users/{compte.id_role}/change_password/', {
            'old_password': ANCIEN, 'password': 'marguerite.lespinasse1', 'password_confirm': 'marguerite.lespinasse1',
        }, format='json')

        assert reponse.status_code == 400, reponse.data
        assert 'password' in reponse.data

    def test_un_mot_de_passe_sans_rapport_est_accepte(self, compte):
        reponse = _client().post('/api/auth/password-reset/confirm/', {
            'uid': urlsafe_base64_encode(force_bytes(compte.pk)),
            'token': default_token_generator.make_token(compte),
            'new_password': VALIDE,
        }, format='json')

        assert reponse.status_code == 200, reponse.data
        compte.refresh_from_db()
        assert compte.check_password(VALIDE)


class TestChangementDepuisLeProfil:

    def test_la_session_en_cours_continue_les_autres_sont_fermees(self, compte):
        autre_session = reponse_connexion(compte)['refresh']

        reponse = _client(compte).post(f'/api/users/users/{compte.id_role}/change_password/', {
            'old_password': ANCIEN, 'password': VALIDE, 'password_confirm': VALIDE,
        }, format='json')

        assert reponse.status_code == 200, reponse.data
        assert reponse.data.get('access') and reponse.data.get('refresh')
        # Nouveaux jetons : la session en cours reste ouverte.
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {reponse.data['access']}")
        assert client.get('/api/auth/me/').status_code == 200
        # L'autre session ne se rafraîchit plus.
        assert APIClient().post('/api/auth/refresh/', {'refresh': autre_session},
                                format='json').status_code == 401

    def test_ancien_mot_de_passe_exige(self, compte):
        reponse = _client(compte).post(f'/api/users/users/{compte.id_role}/change_password/', {
            'old_password': 'faux', 'password': VALIDE, 'password_confirm': VALIDE,
        }, format='json')
        assert reponse.status_code == 400
        assert 'old_password' in reponse.data


def test_auth_provider_dit_si_le_mot_de_passe_se_change_ici(compte):
    reponse = _client(compte).get('/api/users/users/auth_provider/')
    assert reponse.status_code == 200
    assert reponse.data['mot_de_passe_modifiable'] is True


def test_inscription_refuse_un_mot_de_passe_proche_du_nom():
    from tests.factories.users import OrganismeFactory
    organisme = OrganismeFactory()
    reponse = APIClient().post('/api/auth/register/', {
        'email': 'gaspard.belleville@exemple.fr', 'identifiant': 'gbelleville', 'nom_role': 'Belleville', 'prenom_role': 'Gaspard',
        'password': 'Belleville2026', 'password_confirm': 'Belleville2026',
        'requested_organisme_id': organisme.id_organisme, 'justification': 'Garde du site',
    }, format='json')
    assert reponse.status_code == 400, reponse.data
    assert 'password' in reponse.data
