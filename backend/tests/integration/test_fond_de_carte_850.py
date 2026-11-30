"""#850 — Fond de carte des exports : un serveur de tuiles muet ne fait plus
durer l'export ; un échec passager n'est pas retenu pour la vie du processus."""
import time
from unittest import mock

import pytest
import requests

from apps.plans import services_export_fiche_action as fiche


@pytest.fixture(autouse=True)
def etat_neuf(monkeypatch):
    monkeypatch.setattr(fiche, '_TILE_CACHE', {})
    fiche.reinitialiser_fond_de_carte()
    yield
    fiche.reinitialiser_fond_de_carte()


def test_serveur_muet_soixante_cartes_en_moins_de_30_s(settings):
    """60 fiches aux emprises distinctes : après quelques échecs, le fond de
    carte est abandonné ; les emprises restent dessinées sur fond uni."""
    from PIL import Image
    settings.EXPORT_MAP_TILE_URL = 'https://tuiles.invalid/{z}/{x}/{y}.png'

    def muet(*args, **kwargs):
        time.sleep(1)                 # un serveur muet coûte le délai à chaque tuile
        raise requests.Timeout('muet')

    with mock.patch('requests.get', side_effect=muet) as appel:
        debut = time.monotonic()
        for i in range(60):
            fiche._paste_basemap(Image.new('RGB', (512, 256)), i * 300, i * 300, 12)
        duree = time.monotonic() - debut
    assert duree < 30
    assert appel.call_count <= fiche.ECHECS_AVANT_COUPURE


def test_un_echec_passager_n_est_pas_retenu_longtemps(settings):
    settings.EXPORT_MAP_TILE_URL = 'https://tuiles.invalid/{z}/{x}/{y}.png'
    url = 'https://tuiles.invalid/12/1/1.png'
    with mock.patch('requests.get', side_effect=requests.ConnectionError('coupure')):
        assert fiche._fetch_tile(url) is None
    fiche.reinitialiser_fond_de_carte()
    ok = mock.Mock(status_code=200, content=b'png')
    with mock.patch('time.monotonic', return_value=time.monotonic() + fiche.DUREE_ECHEC + 1), \
         mock.patch('requests.get', return_value=ok):
        assert fiche._fetch_tile(url) == b'png'


def test_fond_de_carte_coupe_par_une_valeur_vide(settings):
    from PIL import Image
    settings.EXPORT_MAP_TILE_URL = ''
    with mock.patch('requests.get') as appel:
        assert fiche._paste_basemap(Image.new('RGB', (256, 256)), 0, 0, 3) is False
    appel.assert_not_called()
