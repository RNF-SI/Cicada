"""En-têtes des réponses de l'API : rien sur le compte, CORS à corsheaders seul.

- Aucune réponse ne porte le rôle, l'organisme ni les droits de l'utilisateur
  (lisibles sinon par tout proxy et dans les journaux d'accès) : l'interface
  les lit dans le corps de ``/api/auth/me/``.
- Les en-têtes CORS ne viennent que de ``corsheaders``, et seulement pour une
  origine autorisée.
"""
import pytest
from rest_framework.test import APIClient

from tests.factories.users import SuperAdminFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


@pytest.fixture
def reponse():
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    return client.get('/api/auth/me/')


def test_aucun_en_tete_ne_decrit_le_compte(reponse):
    assert reponse.status_code == 200
    for entete in ('X-User-Role', 'X-User-Organisme', 'X-User-Permissions'):
        assert entete not in reponse


def test_pas_d_en_tete_cors_sans_origine_autorisee(reponse):
    for entete in ('Access-Control-Allow-Credentials', 'Access-Control-Allow-Methods',
                   'Access-Control-Allow-Headers'):
        assert entete not in reponse


def test_les_protections_restent(reponse):
    assert reponse['X-Content-Type-Options'] == 'nosniff'
    assert reponse['X-Frame-Options'] == 'DENY'
