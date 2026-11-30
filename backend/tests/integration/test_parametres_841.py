"""#841 — Paramètres de requête banals mais invalides (vides, non numériques,
négatifs, énormes, « --5 ») : 200 ou 400, jamais 500."""
import pytest
from rest_framework.test import APIClient

from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db

VALEURS = ['', 'abc', '-1', '--5', '0', '999999999999999999999999', '1e3']

ADRESSES = [
    ('/api/campanule/autocomplete/', 'limit', {'q': 'oiseau'}),
    ('/api/inpg/autocomplete/', 'limit', {'q': 'grotte'}),
    ('/api/taxref/search/lb_nom/loup/', 'limit', {}),
    ('/api/users/sites/search_all/', 'page_size', {'q': 'ca'}),
    ('/api/users/sites/available_for_assignment/', 'page_size', {}),
    ('/api/exploration/contenus/', 'zones', {}),
    ('/api/exploration/plans/', 'zones', {}),
    ('/api/exploration/contenus/', 'instances', {}),
]


@pytest.fixture
def client():
    c = APIClient()
    c.force_authenticate(SuperAdminFactory())
    return c


@pytest.mark.parametrize('adresse,nom,autres', ADRESSES)
@pytest.mark.parametrize('valeur', VALEURS)
def test_jamais_d_erreur_500(client, adresse, nom, autres, valeur):
    reponse = client.get(adresse, {**autres, nom: valeur})
    assert reponse.status_code < 500, (adresse, nom, valeur, reponse.content[:200])


@pytest.mark.parametrize('valeur', VALEURS)
def test_periode_du_suivi_jamais_d_erreur_500(client, valeur):
    plan = PlanGestionFactory()
    for nom in ('annee', 'annee_min', 'annee_max'):
        reponse = client.get(f'/api/plans/realisations/by-plan/{plan.pk}/', {nom: valeur})
        assert reponse.status_code < 500, (nom, valeur, reponse.content[:200])


def test_entier_borne():
    from django.http import QueryDict
    from apps.core.parametres import entier_borne
    p = QueryDict('a=abc&b=-4&c=10000000000000000000&d=7&e=--5&f=')
    assert entier_borne(p, 'a', 20, 1, 100) == 20
    assert entier_borne(p, 'b', 20, 1, 100) == 1
    assert entier_borne(p, 'c', 20, 1, 100) == 100
    assert entier_borne(p, 'd', 20, 1, 100) == 7
    assert entier_borne(p, 'e', 20, 1, 100) == 20
    assert entier_borne(p, 'f', 20, 1, 100) == 20
    assert entier_borne(p, 'absent', None) is None
