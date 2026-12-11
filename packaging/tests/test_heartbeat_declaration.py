"""Le heartbeat renvoie au suivi la structure et le contact donnés à
l'installation quand il ne les a pas reçus ce jour-là (suivi injoignable) :
sans cela, l'instance qu'il enregistre lui-même reste anonyme."""
import json
import logging
from unittest import mock

import pytest
import requests

from test_maintenance import charger_heartbeat

DECLARATION = {'rgpd_consent': True, 'structure_name': 'CEN Essai', 'admin_name': 'Ada Martin',
               'admin_email': 'ada@example.org'}


@pytest.fixture
def hb(tmp_path):
    module = charger_heartbeat(tmp_path)
    module.DECLARATION_FILE = str(tmp_path / 'declaration_en_attente.json')
    return module


def _en_attente(tmp_path, contenu=None):
    fichier = tmp_path / 'declaration_en_attente.json'
    fichier.write_text(contenu if contenu is not None else json.dumps(DECLARATION))
    return fichier


def test_rien_en_attente_aucun_appel(hb):
    with mock.patch.object(hb.requests, 'patch') as patch:
        hb.envoyer_declaration_en_attente('https://suivi', 'jeton')
    patch.assert_not_called()


def test_declaration_transmise_puis_oubliee(hb, tmp_path):
    fichier = _en_attente(tmp_path)
    with mock.patch.object(hb.requests, 'patch', return_value=mock.Mock(status_code=200)) as patch:
        hb.envoyer_declaration_en_attente('https://suivi', 'jeton')
    assert patch.call_args.args == ('https://suivi/instances/me/',)
    assert patch.call_args.kwargs['json'] == DECLARATION
    assert patch.call_args.kwargs['headers'] == {'X-Instance-Token': 'jeton'}
    assert not fichier.exists()


@pytest.mark.parametrize('echec', [503, 429, requests.exceptions.ConnectionError('x')])
def test_suivi_en_panne_la_declaration_attend_le_passage_suivant(hb, tmp_path, echec):
    fichier = _en_attente(tmp_path)
    simulacre = (mock.Mock(side_effect=echec) if isinstance(echec, Exception)
                 else mock.Mock(return_value=mock.Mock(status_code=echec)))
    with mock.patch.object(hb.requests, 'patch', simulacre):
        hb.envoyer_declaration_en_attente('https://suivi', 'jeton')
    assert fichier.exists()


@pytest.mark.parametrize('contenu', [None, 'pas du json', '[]'])
def test_declaration_refusee_ou_illisible_abandonnee(hb, tmp_path, contenu):
    """La renvoyer chaque nuit n'y changerait rien : elle se refait à l'écran."""
    fichier = _en_attente(tmp_path, contenu)
    with mock.patch.object(hb.requests, 'patch', return_value=mock.Mock(status_code=400)):
        hb.envoyer_declaration_en_attente('https://suivi', 'jeton')
    assert not fichier.exists()


def test_le_contenu_ne_va_jamais_au_journal(hb, tmp_path, caplog):
    _en_attente(tmp_path)
    caplog.set_level(logging.INFO)
    with mock.patch.object(hb.requests, 'patch', return_value=mock.Mock(status_code=200)):
        hb.envoyer_declaration_en_attente('https://suivi', 'jeton')
    assert 'Déclaration de la structure transmise' in caplog.text
    assert 'ada@example.org' not in caplog.text and 'CEN Essai' not in caplog.text


def test_un_heartbeat_reussi_renvoie_la_declaration_et_n_echoue_pas_si_elle_casse(hb, tmp_path):
    hb.TOKEN_FILE = str(tmp_path / 'jeton')
    (tmp_path / 'jeton').write_text('jeton\n')
    hb.UPDATE_FILE = str(tmp_path / 'update_available.json')
    reponse = mock.Mock(status_code=200, json=lambda: {'update_available': False})
    with mock.patch.object(hb, 'post_heartbeat', return_value=reponse), \
         mock.patch.object(hb, 'ecrire_echange'), \
         mock.patch.object(hb, 'envoyer_declaration_en_attente', side_effect=PermissionError('x')) as envoi:
        assert hb.send_heartbeat() is True
    envoi.assert_called_once()
