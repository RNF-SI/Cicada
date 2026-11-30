"""#849 — Relais de l'exploration vers le hub : un hub lent n'immobilise pas
les processus web. Délai court, puis coupe-circuit après un échec."""
from unittest import mock

import pytest
import requests

from apps.search import relay


@pytest.fixture(autouse=True)
def coupe_circuit_neuf():
    relay.reinitialiser_coupe_circuit()
    yield
    relay.reinitialiser_coupe_circuit()


def test_delai_court_de_connexion_et_de_lecture():
    connexion, lecture = relay.DELAI
    assert connexion <= 3 and lecture <= 10


@pytest.mark.django_db
def test_apres_un_echec_le_hub_n_est_plus_appele_pendant_un_moment():
    with mock.patch.object(relay, 'raccordement'), \
         mock.patch.object(relay, 'hub_url', return_value='http://hub.invalid'), \
         mock.patch.object(relay, 'jeton_lecture', return_value='j'), \
         mock.patch.object(relay.requests, 'get', side_effect=requests.Timeout('lent')) as appel:
        assert relay.relayer('/api/exploration/contenus/').status_code == 502
        assert relay.relayer('/api/exploration/contenus/').status_code == 502
        assert appel.call_count == 1
