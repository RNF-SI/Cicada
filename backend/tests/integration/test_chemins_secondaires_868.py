"""#868 § 4 — Chemins secondaires jamais exécutés : consultation des journaux
par l'administration, écrans d'un plan distant lus au hub, enveloppe des
commandes de passage de référentiel (simulation)."""
import io
from unittest import mock

import pytest
import requests
from django.core.management import call_command
from rest_framework.test import APIClient

from tests.factories.users import RoleFactory, SuperAdminFactory
from tests.integration.test_referentiels_generiques import donnees  # noqa: F401

pytestmark = pytest.mark.django_db


class TestJournauxDeLAdministration:
    @pytest.fixture
    def journaux(self, settings, tmp_path):
        settings.LOG_DIR = str(tmp_path)
        (tmp_path / 'error.log').write_text('\n'.join(
            [f'[2026-11-30] INFO ligne {i}' for i in range(5)] + ['[2026-11-30] ERROR panne']))
        (tmp_path / 'secret.txt').write_text('ne doit pas sortir')
        return tmp_path

    def test_liste_puis_dernieres_lignes_filtrees(self, journaux):
        client = APIClient()
        client.force_authenticate(SuperAdminFactory())
        liste = client.get('/api/admin/logs/')
        assert liste.status_code == 200, liste.content[:200]
        assert 'error.log' in str(liste.content) and 'secret.txt' not in str(liste.content)
        reponse = client.get('/api/admin/logs/', {'file': 'error.log', 'lines': 3, 'level': 'ERROR'})
        assert reponse.status_code == 200
        assert 'panne' in str(reponse.content) and 'ligne 0' not in str(reponse.content)

    @pytest.mark.parametrize('nom', ['../settings.py', 'secret.txt', '.env', 'error.log/../../x'])
    def test_aucun_fichier_hors_liste(self, journaux, nom):
        client = APIClient()
        client.force_authenticate(SuperAdminFactory())
        assert client.get('/api/admin/logs/', {'file': nom}).status_code in (400, 404)

    def test_reserve_au_super_admin(self, journaux):
        client = APIClient()
        client.force_authenticate(RoleFactory())
        assert client.get('/api/admin/logs/', {'file': 'error.log'}).status_code == 403


class TestEcransDUnPlanDistant:
    def _lire(self, **reponse):
        from django.core.cache import cache
        from apps.search import distant
        cache.clear()
        with mock.patch.object(distant, 'raccordement'), \
             mock.patch.object(distant, 'hub_url', return_value='https://hub.invalid'), \
             mock.patch.object(distant, 'jeton_lecture', return_value='j'), \
             mock.patch.object(distant.requests, 'get', **reponse) as appel:
            return distant.lire_ecrans('rnf:camargue?x=1'), appel

    def test_lus_au_hub_puis_gardes_en_cache(self):
        ok = mock.Mock(status_code=200, json=lambda: {'detail': {'nom': 'Camargue'}})
        ecrans, appel = self._lire(return_value=ok)
        assert ecrans == {'detail': {'nom': 'Camargue'}}
        # référence encodée : elle ne peut pas modifier la requête envoyée au hub
        assert appel.call_args.args[0] == 'https://hub.invalid/api/exploration/plans/rnf:camargue%3Fx%3D1/ecrans/'
        from apps.search import distant
        with mock.patch.object(distant.requests, 'get') as second:
            assert distant.lire_ecrans('rnf:camargue?x=1') == ecrans
        second.assert_not_called()

    def test_hub_injoignable_ou_reponse_illisible(self):
        assert self._lire(side_effect=requests.ConnectionError('coupure'))[0] is None
        assert self._lire(return_value=mock.Mock(status_code=404))[0] is None
        illisible = mock.Mock(status_code=200, json=mock.Mock(side_effect=ValueError('html')))
        assert self._lire(return_value=illisible)[0] is None


class TestCommandesDePassage:
    def test_passage_referentiel_en_simulation_ne_change_rien(self, donnees):
        from apps.plans.referentiels import moteur
        sortie = io.StringIO()
        call_command('passage_referentiel', 'pressref', 'v2', stdout=sortie)
        assert 'PRESSREF_V2' in sortie.getvalue() or 'PressRef V2' in sortie.getvalue()
        assert moteur.version_en_service(moteur.referentiel('PRESSREF'))[0] != 'PRESSREF_V2'

    def test_passage_types_action_en_simulation(self):
        from apps.plans import referentiel_actions as ra
        versions = ra.versions_disponibles() if hasattr(ra, 'versions_disponibles') else []
        nom = versions[0] if versions else 'gestref_v1'
        avant = ra.version_courante()
        sortie = io.StringIO()
        call_command('passage_types_action', nom, stdout=sortie)
        assert sortie.getvalue().strip()
        assert ra.version_courante() == avant
