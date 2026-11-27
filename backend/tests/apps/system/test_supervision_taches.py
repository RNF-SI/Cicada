"""#844 — Worker Celery ou beat arrêté : la page d'administration le dit.

Beat programme toutes les 5 minutes la tâche `system.battement`, que le worker
exécute en notant l'heure dans le dossier des journaux (partagé par le web, le
worker et beat). Le web en déduit l'état : le worker ne répond pas → worker
arrêté ; il répond mais le battement a plus de 15 minutes → beat arrêté.
"""
import os
import time
from datetime import timedelta

import pytest
from django.conf import settings
from django.utils import timezone

from apps.system import supervision
from tests.factories.users import SuperAdminFactory

pytestmark = [pytest.mark.django_db, pytest.mark.unit]


@pytest.fixture
def journaux(tmp_path, settings):
    settings.LOG_DIR = str(tmp_path)
    return tmp_path


def _vieillir(chemin, minutes):
    t = time.time() - minutes * 60
    os.utime(chemin, (t, t))


def test_la_tache_note_son_passage(journaux):
    from apps.system.tasks import battement
    assert supervision.dernier_battement() is None
    battement()
    assert supervision.dernier_battement() is not None
    assert abs((timezone.now() - supervision.dernier_battement()).total_seconds()) < 60


def test_battement_programme_toutes_les_5_minutes():
    entrees = [e for e in settings.CELERY_BEAT_SCHEDULE.values() if e['task'] == 'system.battement']
    assert len(entrees) == 1 and float(entrees[0]['schedule']) <= 300


def test_tout_va_bien(journaux):
    supervision.noter_battement()
    assert supervision.alerte_taches(ping=lambda: True) is None


def test_worker_arrete_depuis_le_dernier_battement(journaux):
    supervision.noter_battement()
    _vieillir(supervision.chemin_battement(), 40)
    alerte = supervision.alerte_taches(ping=lambda: False)
    assert alerte['code'] == 'worker'
    assert alerte['minutes'] >= 40 and alerte['depuis']


def test_beat_arrete_le_worker_repond(journaux):
    supervision.noter_battement()
    _vieillir(supervision.chemin_battement(), 40)
    alerte = supervision.alerte_taches(ping=lambda: True)
    assert alerte['code'] == 'beat' and alerte['minutes'] >= 40


def test_pas_d_alerte_tant_que_le_battement_est_recent(journaux):
    """Un redémarrage du worker (ping manqué) ne déclenche rien avant 15 min."""
    supervision.noter_battement()
    _vieillir(supervision.chemin_battement(), 5)
    assert supervision.alerte_taches(ping=lambda: False) is None


def test_worker_muet_sans_aucun_battement(journaux):
    alerte = supervision.alerte_taches(ping=lambda: False)
    assert alerte['code'] == 'worker' and alerte['depuis'] is None
    # Le worker répond mais aucun battement encore : démarrage, rien à dire.
    assert supervision.alerte_taches(ping=lambda: True) is None


def test_la_page_d_administration_recoit_l_alerte(journaux, api_client, monkeypatch):
    supervision.noter_battement()
    _vieillir(supervision.chemin_battement(), 30)
    monkeypatch.setattr(supervision, 'worker_repond', lambda timeout=1.0: False)
    api_client.force_authenticate(user=SuperAdminFactory())
    data = api_client.get('/api/system/version/').json()
    assert data['taches_alerte']['code'] == 'worker'
