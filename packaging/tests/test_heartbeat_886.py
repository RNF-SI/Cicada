"""#886 — Le heartbeat remonte l'état des tâches de fond et des sauvegardes à
l'API de suivi (alerte visible sans ouvrir la page d'administration)."""
import json
import os
import subprocess
import time
from unittest import mock

from test_maintenance import charger_heartbeat


def _hb(tmp_path):
    hb = charger_heartbeat(tmp_path)
    hb.BATTEMENT_FILE = str(tmp_path / 'battement-taches')
    hb.BACKUPS_FILE = str(tmp_path / 'backups.json')
    return hb


def _docker(lignes):
    return mock.patch('subprocess.run', return_value=subprocess.CompletedProcess(
        [], 0, stdout='\n'.join(lignes), stderr=''))


def test_worker_arrete_depuis_plus_de_15_minutes(tmp_path):
    hb = _hb(tmp_path)
    battement = tmp_path / 'battement-taches'
    battement.write_text('x')
    vieux = time.time() - 40 * 60
    os.utime(battement, (vieux, vieux))
    with _docker(['web|running|Up 3 hours (healthy)', 'celery-worker|exited|Exited (1) 40 minutes ago',
                  'celery-beat|running|Up 3 hours']):
        etat = hb.etat_instance()
    assert etat['services'] == {'web': 'healthy', 'celery-worker': 'exited', 'celery-beat': 'running'}
    assert etat['taches'] == {'battement_minutes': 40, 'alerte': 'worker'}


def test_beat_arrete_worker_sain(tmp_path):
    hb = _hb(tmp_path)
    battement = tmp_path / 'battement-taches'
    battement.write_text('x')
    vieux = time.time() - 20 * 60
    os.utime(battement, (vieux, vieux))
    with _docker(['celery-worker|running|Up 2 hours (healthy)']):
        assert hb.etat_instance()['taches']['alerte'] == 'beat'


def test_sauvegarde_en_echec_ou_trop_ancienne(tmp_path):
    hb = _hb(tmp_path)
    (tmp_path / 'backups.json').write_text(json.dumps(
        {'derniere_tentative': {'ok': False, 'erreur': 'disque plein'}}))
    assert hb.etat_sauvegarde()['alerte'] == 'echec'
    (tmp_path / 'backups.json').write_text(json.dumps(
        {'derniere_tentative': {'ok': True}, 'derniere': {'date': '2026-11-01T00:50:00+01:00'}}))
    assert hb.etat_sauvegarde()['alerte'] == 'ancienne'


def test_l_etat_part_avec_le_heartbeat_et_docker_absent_ne_bloque_rien(tmp_path):
    hb = _hb(tmp_path)
    with mock.patch('subprocess.run', side_effect=FileNotFoundError('docker')), \
         mock.patch.object(hb.requests, 'post') as post:
        hb.post_heartbeat('https://suivi', 'jeton', '1.0.0')
    corps = post.call_args.kwargs['json']
    assert corps['version'] == '1.0.0'
    assert corps['etat']['services'] is None
    assert corps['etat']['taches'] == {'battement_minutes': None, 'alerte': None}
