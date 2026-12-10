"""
Tests des modules externes Docker, de l'agent cloisonné (Option B),
du proxy inverse en streaming et du pont noyau lecture seule.
"""
import time
from unittest.mock import MagicMock, patch

import pytest
import requests
from django.test import override_settings
from rest_framework.test import APIClient

from apps.core.docker_modules import (
    DockerModuleError,
    _extraire_metadonnees_labels,
    _parser_cpus,
    _parser_memoire_mb,
    adresse_conteneur,
    invalider_cache_conteneur,
    verifier_registre_autorise,
)
from apps.core.models import Module, Nomenclature, TypeNomenclature
from apps.core.views_modules_docker import (
    COOKIE_SESSION_MODULE,
    HEADER_BRIDGE_TOKEN,
    HEADER_BRIDGE_VERSION,
    _reecrire_location_proxy,
    signer_jeton_bridge_ro,
    signer_session_module,
)
from apps.notifications.models import ValidationRequest
from tests.factories.users import RoleFactory, SiteFactory, SuperAdminFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def test_extraction_labels_oci_complets():
    meta = _extraire_metadonnees_labels(
        'cicada-module-demo:latest',
        {
            'org.cicada.module.code': 'carnet_terrain',
            'org.cicada.module.name': 'Carnet de terrain',
            'org.cicada.module.description': 'Observations terrain',
            'org.cicada.module.version': '1.2.0',
            'org.cicada.module.icon': 'fi-rr-map',
            'org.cicada.module.color': 'terra-cotta',
            'org.cicada.module.port': '9000',
            'org.cicada.module.requires_access': 'true',
            'org.cicada.module.database': 'postgres',
            'org.cicada.module.storage': 'volume',
            'org.cicada.module.memory': '1G',
            'org.cicada.module.cpus': '1.5',
        },
    )
    assert meta['has_cicada_labels'] is True
    assert meta['code'] == 'carnet_terrain'
    assert meta['name'] == 'Carnet de terrain'
    assert meta['version'] == '1.2.0'
    assert meta['icon'] == 'fi-rr-map'
    assert meta['color'] == 'terra-cotta'
    assert meta['port'] == 9000
    assert meta['requires_access'] is True
    assert meta['database'] == 'postgres'
    assert meta['storage'] == 'volume'
    assert meta['memory_mb'] == 1024
    assert meta['cpus'] == 1.5


def test_extraction_labels_oci_valeurs_repli_et_bornes_ressources():
    meta = _extraire_metadonnees_labels(
        'mon-super-module:1.0',
        {
            'org.cicada.module.icon': 'invalid-icon',
            'org.cicada.module.color': 'pale-green',
            'org.cicada.module.database': 'mysql',
            'org.cicada.module.storage': 'bind',
            'org.cicada.module.memory': '32G',
            'org.cicada.module.cpus': '16',
        },
        exposed_ports={'3000/tcp': {}},
    )
    assert meta['has_cicada_labels'] is False
    assert meta['code'] == 'mon-super-module'
    assert meta['icon'] == 'fi-rr-box'
    assert meta['color'] == 'primary'
    assert meta['port'] == 3000
    assert meta['database'] == ''
    assert meta['storage'] == ''
    assert meta['memory_mb'] == 2048  # plafonné
    assert meta['cpus'] == 2.0  # plafonné
    assert _parser_memoire_mb('32M') == 128
    assert _parser_cpus('0.05') == 0.25


@override_settings(DEBUG=False)
def test_liste_blanche_registres_en_production():
    assert verifier_registre_autorise('ghcr.io/rnf-si/cicada-module-zonages:0.2.0') == (
        'ghcr.io/rnf-si/cicada-module-zonages:0.2.0'
    )
    with pytest.raises(DockerModuleError) as exc_info:
        verifier_registre_autorise('docker.io/evil/image:latest')
    assert exc_info.value.status_code == 403

    with pytest.raises(DockerModuleError) as exc_pull:
        verifier_registre_autorise('local-image:latest', require_allowlist=True)
    assert exc_pull.value.status_code == 403


def test_administration_docker_reservee_au_super_admin():
    user = RoleFactory()
    client = APIClient()
    client.force_authenticate(user)

    assert client.get('/api/modules/docker-status/').status_code == 403
    assert client.get('/api/modules/local-images/').status_code == 403
    assert client.post('/api/modules/inspect-image/', {'image_ref': 'cicada-module-demo:latest'}).status_code == 403
    assert client.post('/api/modules/install-docker/', {}).status_code == 403


def test_installation_refuse_source_url_et_registre_non_autorise():
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    resp_url = client.post('/api/modules/install-docker/', {
        'image_source': 'url',
        'image_ref': 'https://example.com/mod.tar',
        'code': 'test_url',
        'name': 'Test URL',
        'icon': 'fi-rr-box',
        'color': 'primary',
        'container_port': 8080,
    }, format='json')
    assert resp_url.status_code == 400
    assert 'image_source' in resp_url.data

    # GHCR désactivé dans cette version (seule la source locale est active)
    resp_ghcr = client.post('/api/modules/install-docker/', {
        'image_source': 'ghcr',
        'image_ref': 'ghcr.io/rnf-si/cicada-module-zonages:latest',
        'code': 'test_ghcr',
        'name': 'Test GHCR',
        'icon': 'fi-rr-box',
        'color': 'primary',
        'container_port': 8080,
    }, format='json')
    assert resp_ghcr.status_code == 400
    assert 'image_source' in resp_ghcr.data


@patch('apps.core.views.mettre_a_jour_conteneur')
@patch('apps.core.views.supprimer_conteneur')
@patch('apps.core.views.arreter_conteneur', return_value='stopped')
@patch('apps.core.views.demarrer_conteneur', return_value=('cicada_mod_demo_test', 'running'))
@patch('apps.core.views.inspecter_image_locale')
@patch('apps.core.views_modules_docker.statut_conteneur', return_value='running')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://172.30.0.99:8080')
@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
def test_cycle_complet_installation_streaming_update_et_desinstallation(
    mock_http,
    _mock_addr,
    _mock_statut,
    mock_inspect,
    _mock_start,
    _mock_stop,
    mock_remove,
    mock_update,
):
    mock_inspect.return_value = {
        'image_ref': 'cicada-module-demo:latest',
        'has_cicada_labels': True,
        'code': 'demo_test',
        'name': 'Module démo',
        'description': 'Description démo',
        'version': '0.1.0',
        'icon': 'fi-rr-map',
        'color': 'terra-cotta',
        'port': 8080,
        'requires_access': False,
    }
    mock_update.return_value = (
        'cicada_mod_demo_test',
        'running',
        {'version': '0.2.0', 'port': 8080},
    )

    fake_upstream = MagicMock()
    fake_upstream.status_code = 200
    fake_upstream.iter_content.return_value = [b'<h1>Bonjour ', b'Demo</h1>']
    fake_upstream.headers = {
        'Content-Type': 'text/html; charset=utf-8',
        'X-User-Role': 'fuite-interdite',
        'X-Cicada-Bridge-Token': 'fuite-jeton-interdite',
        'X-Module-Custom': 'ok',
    }
    mock_http.return_value = fake_upstream

    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    # 1. Installation + démarrage
    resp = client.post('/api/modules/install-docker/', {
        'image_source': 'local',
        'image_ref': 'cicada-module-demo:latest',
        'code': 'demo_test',
        'name': 'Module démo',
        'description': 'Description démo',
        'icon': 'fi-rr-map',
        'color': 'terra-cotta',
        'container_port': 8080,
        'requires_access': False,
        'auto_start': True,
    }, format='json')
    assert resp.status_code == 201
    mod_id = resp.data['id']
    assert resp.data['route'] == '/modules/demo_test'
    assert resp.data['container_status'] == 'running'

    # 2. Ouverture de session proxy (cookie HttpOnly, jamais de JWT en URL)
    sess = client.post(f'/api/modules/{mod_id}/launch-session/')
    assert sess.status_code == 200
    assert sess.data['proxy_url'] == '/api/modules/proxy/demo_test/'
    assert 'cicada_mod_session' in sess.cookies
    assert sess.cookies['cicada_mod_session']['httponly'] is True

    # 3. Sans cookie, le proxy refuse (401)
    anonyme = APIClient()
    assert anonyme.get('/api/modules/proxy/demo_test/').status_code == 401

    # 4. Avec cookie signé, le proxy streame la réponse et filtre les en-têtes interdits
    proxied = client.get('/api/modules/proxy/demo_test/')
    assert proxied.status_code == 200
    body = b''.join(proxied.streaming_content)
    assert body == b'<h1>Bonjour Demo</h1>'
    assert proxied['X-Frame-Options'] == 'SAMEORIGIN'
    assert 'X-User-Role' not in proxied
    assert 'X-Cicada-Bridge-Token' not in proxied
    assert proxied['X-Module-Custom'] == 'ok'
    assert mock_http.call_args.kwargs['stream'] is True
    fake_upstream.close.assert_called_once()

    # 5. Mise à jour sans désinstallation
    upd = client.post(f'/api/modules/{mod_id}/update-docker/', {
        'image_ref': 'cicada-module-demo:0.2.0',
        'pull': False,
    }, format='json')
    assert upd.status_code == 200
    assert upd.data['module_version'] == '0.2.0'
    assert upd.data['image_ref'] == 'cicada-module-demo:0.2.0'

    # 6. Arrêt et désinstallation
    stop_resp = client.post(f'/api/modules/{mod_id}/stop/')
    assert stop_resp.status_code == 200
    assert stop_resp.data['container_status'] == 'stopped'

    del_resp = client.delete(f'/api/modules/{mod_id}/uninstall/')
    assert del_resp.status_code == 204
    mock_remove.assert_called_once_with('cicada_mod_demo_test')
    assert not Module.objects.filter(pk=mod_id).exists()


def test_pont_lecture_seule_strict_et_authentifie():
    module = Module.objects.create(
        code='demo_bridge',
        name='Module bridge',
        route='/modules/demo_bridge',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_demo_bridge',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    admin = SuperAdminFactory()
    token = signer_jeton_bridge_ro(admin.pk, module.code)
    client = APIClient()

    # Sans jeton : 401
    assert client.get('/api/modules/bridge/me/').status_code == 401

    # Avec jeton valide : GET autorisé sur me, sites, plans, organismes
    hdrs = {f'HTTP_{HEADER_BRIDGE_TOKEN.upper().replace("-", "_")}': token}
    r_me = client.get('/api/modules/bridge/me/', **hdrs)
    assert r_me.status_code == 200
    assert r_me.data['read_only'] is True
    assert r_me.data['user']['id_role'] == admin.pk
    assert client.get('/api/modules/bridge/sites/', **hdrs).status_code == 200
    assert client.get('/api/modules/bridge/plans/', **hdrs).status_code == 200
    assert client.get('/api/modules/bridge/organismes/', **hdrs).status_code == 200

    # Toute méthode d'écriture est interdite (405)
    assert client.post('/api/modules/bridge/sites/', {'nom_site': 'hack'}, format='json', **hdrs).status_code == 405
    assert client.delete('/api/modules/bridge/sites/', **hdrs).status_code == 405


@patch('apps.core.views_modules_docker.statut_conteneur', return_value='running')
def test_module_docker_sur_demande_verifie_acces_serveur(_mock_statut):
    module = Module.objects.create(
        code='demo_prive',
        name='Module privé',
        route='/modules/demo_prive',
        requires_access=True,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_demo_prive',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    client = APIClient()
    client.force_authenticate(user)

    # La tuile du module externe est visible pour tout le monde sur l'accueil
    accueil_codes = [m['code'] for m in client.get('/api/modules/my_accessible/').data]
    assert 'demo_prive' in accueil_codes

    # Le conteneur s'ouvre dans l'iframe : la restriction s'applique par ressource via le pont /bridge/access/
    by_code_resp = client.get('/api/modules/by-code/demo_prive/')
    assert by_code_resp.status_code == 200
    assert by_code_resp.data['has_access'] is True
    assert client.post(f'/api/modules/{module.id}/launch-session/').status_code == 200

    # Avant demande : le pont /bridge/access/ signale requires_access=True et aucune ressource approuvée
    token = signer_jeton_bridge_ro(user.pk, module.code)
    hdrs = {f'HTTP_{HEADER_BRIDGE_TOKEN.upper().replace("-", "_")}': token}
    bridge_resp = client.get('/api/modules/bridge/access/', **hdrs)
    assert bridge_resp.status_code == 200
    assert bridge_resp.data['requires_access'] is True
    assert bridge_resp.data['has_module_wide_access'] is False
    assert bridge_resp.data['items'] == []

    # Le proxy bloque strictement le préfixe interne /_cicada/ (réservé au noyau)
    proxy_internal = client.get('/api/modules/proxy/demo_prive/_cicada/resources/texte:1')
    assert proxy_internal.status_code == 403

    # Pour un module Docker, une demande globale sans resource_id est refusée (400)
    r_no_res = client.post('/api/validations/request_module_access/', {
        'module_code': 'demo_prive',
    }, format='json')
    assert r_no_res.status_code == 400

    # Format de resource_id invalide / tentative de traversée refusée (400)
    r_bad_fmt = client.post('/api/validations/request_module_access/', {
        'module_code': 'demo_prive',
        'resource_id': '../secret',
    }, format='json')
    assert r_bad_fmt.status_code == 400

    # Certification serveur-à-serveur auprès du conteneur du module
    catalogue_module = {
        'texte:1': {'resource_id': 'texte:1', 'label': 'Décret Camargue', 'requestable': True},
        'texte:2': {'resource_id': 'texte:2', 'label': 'Arrêté littoral', 'requestable': True},
    }

    def _faux_get_interne(url, headers=None, timeout=None, allow_redirects=False):
        assert headers and headers.get('X-Cicada-Internal-Call') == '1'
        res_id = url.rsplit('/_cicada/resources/', 1)[-1]
        from urllib.parse import unquote
        res_id = unquote(res_id)
        resp = MagicMock()
        if res_id in catalogue_module:
            resp.status_code = 200
            resp.json.return_value = catalogue_module[res_id]
        else:
            resp.status_code = 404
            resp.json.return_value = {'detail': 'Ressource introuvable.'}
        return resp

    with patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://172.30.0.42:8080'), \
         patch('apps.core.views_modules_docker._PROXY_SESSION.get', side_effect=_faux_get_interne):
        # Une ressource inexistante côté module est rejetée (404)
        r_unknown = client.post('/api/validations/request_module_access/', {
            'module_code': 'demo_prive',
            'resource_id': 'texte:999',
            'resource_label': 'Faux libellé',
        }, format='json')
        assert r_unknown.status_code == 404

        # L'utilisateur demande l'accès à deux ressources distinctes (avec un faux libellé ignoré)
        r1 = client.post('/api/validations/request_module_access/', {
            'module_code': 'demo_prive',
            'resource_id': 'texte:1',
            'resource_label': 'LIBELLE USURPE PAR LE CLIENT',
            'justification': 'Consultation',
        }, format='json')
        assert r1.status_code == 201
        r2 = client.post('/api/validations/request_module_access/', {
            'module_code': 'demo_prive',
            'resource_id': 'texte:2',
            'resource_label': 'AUTRE FAUX LIBELLE',
        }, format='json')
        assert r2.status_code == 201

    # Les demandes apparaissent dans Mes demandes avec le libellé CERTIFIÉ par le module
    my_reqs = client.get('/api/validations/my_requests/').data
    target_names = [x['target_name'] for x in my_reqs]
    assert 'Module privé — Décret Camargue' in target_names
    assert 'Module privé — Arrêté littoral' in target_names
    assert all('USURPE' not in name for name in target_names)

    # Le pont /bridge/access/ remonte les statuts en direct (pending puis approved)
    req1 = ValidationRequest.objects.get(pk=r1.data['id'])
    req1.status = 'approved'
    req1.save(update_fields=['status'])

    bridge_after = client.get('/api/modules/bridge/access/', **hdrs)
    assert bridge_after.status_code == 200
    by_res = {x['resource_id']: x['status'] for x in bridge_after.data['items']}
    assert by_res['texte:1'] == 'approved'
    assert by_res['texte:2'] == 'pending'

    # La révocation granulaire par resource_id retire immédiatement l'accès sur texte:1
    admin = SuperAdminFactory()
    admin_client = APIClient()
    admin_client.force_authenticate(admin)
    rev = admin_client.post('/api/validations/revoke_module_access/', {
        'user_id': user.pk,
        'module_code': 'demo_prive',
        'resource_id': 'texte:1',
    }, format='json')
    assert rev.status_code == 200

    bridge_revoked = client.get('/api/modules/bridge/access/', **hdrs)
    by_res_rev = {x['resource_id']: x['status'] for x in bridge_revoked.data['items']}
    assert by_res_rev['texte:1'] == 'rejected'
    assert by_res_rev['texte:2'] == 'pending'


def test_desinstallation_refusee_pour_module_natif():
    natif = Module.objects.filter(module_type=Module.MODULE_TYPE_BUILTIN).first()
    assert natif is not None
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    resp = client.delete(f'/api/modules/{natif.id}/uninstall/')
    assert resp.status_code == 400


def test_ancien_module_zonages_natif_supprime():
    assert not Module.objects.filter(code='zonages', module_type=Module.MODULE_TYPE_BUILTIN).exists()


def test_bascule_requires_access_apres_activation():
    module = Module.objects.create(
        code='mod_toggle_access',
        name='Module bascule accès',
        route='/modules/mod_toggle_access',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_toggle_access',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    admin = SuperAdminFactory()

    user_client = APIClient()
    user_client.force_authenticate(user)
    assert user_client.patch(
        f'/api/modules/{module.id}/', {'requires_access': True}, format='json'
    ).status_code == 403

    admin_client = APIClient()
    admin_client.force_authenticate(admin)

    # Passage en accès sur demande
    resp_on = admin_client.patch(
        f'/api/modules/{module.id}/', {'requires_access': True}, format='json'
    )
    assert resp_on.status_code == 200
    module.refresh_from_db()
    assert module.requires_access is True
    req_codes = [m['code'] for m in admin_client.get('/api/modules/requiring_access/').data]
    assert 'mod_toggle_access' in req_codes

    # Retour en ouvert à tous
    resp_off = admin_client.patch(
        f'/api/modules/{module.id}/', {'requires_access': False}, format='json'
    )
    assert resp_off.status_code == 200
    module.refresh_from_db()
    assert module.requires_access is False
    req_codes = [m['code'] for m in admin_client.get('/api/modules/requiring_access/').data]
    assert 'mod_toggle_access' not in req_codes


@patch('apps.core.views.telecharger_image')
def test_inspect_image_refuse_pull_ghcr(mock_pull):
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    resp = client.post(
        '/api/modules/inspect-image/',
        {'image_ref': 'ghcr.io/rnf-si/cicada-module-zonages:latest', 'pull': True},
        format='json',
    )
    assert resp.status_code == 400
    mock_pull.assert_not_called()


def test_cache_adresse_conteneur_et_invalidation():
    invalider_cache_conteneur()
    with patch(
        'apps.core.docker_modules._resoudre_adresse_conteneur_live',
        side_effect=['http://172.30.0.10:8080', 'http://172.30.0.20:8080'],
    ) as mock_live:
        assert adresse_conteneur('cicada_mod_cache', 8080) == 'http://172.30.0.10:8080'
        assert adresse_conteneur('cicada_mod_cache', 8080) == 'http://172.30.0.10:8080'
        assert mock_live.call_count == 1

        invalider_cache_conteneur('cicada_mod_cache')
        assert adresse_conteneur('cicada_mod_cache', 8080) == 'http://172.30.0.20:8080'
        assert mock_live.call_count == 2
    invalider_cache_conteneur()


def test_reecriture_location_proxy():
    assert _reecrire_location_proxy('/items/42?a=1', 'zonages') == '/api/modules/proxy/zonages/items/42?a=1'
    assert _reecrire_location_proxy('/api/modules/proxy/zonages/ok', 'zonages') == '/api/modules/proxy/zonages/ok'
    assert _reecrire_location_proxy('https://example.org/ext', 'zonages') == 'https://example.org/ext'
    assert _reecrire_location_proxy('//evil.example/path', 'zonages') == '//evil.example/path'


@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur')
def test_proxy_relaie_cache_location_et_retente_sur_adresse_perimee(mock_addr, mock_http):
    module = Module.objects.create(
        code='demo_opt',
        name='Module opt',
        route='/modules/demo_opt',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_demo_opt',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    client = APIClient()
    client.cookies[COOKIE_SESSION_MODULE] = signer_session_module(user.pk, module.code)

    # 1. Requête initiale avec ETag + If-None-Match + redirection 302 relative
    fake_redirect = MagicMock()
    fake_redirect.status_code = 302
    fake_redirect.iter_content.return_value = []
    fake_redirect.headers = {
        'Content-Type': 'text/html; charset=utf-8',
        'Location': '/accueil',
        'ETag': '"v1"',
    }
    mock_addr.side_effect = ['http://172.30.0.10:8080', 'http://172.30.0.11:8080']
    mock_http.side_effect = [requests.ConnectionError('stale ip'), fake_redirect]

    resp = client.get(
        '/api/modules/proxy/demo_opt/static/app.js',
        HTTP_IF_NONE_MATCH='"v1"',
        HTTP_ACCEPT_LANGUAGE='fr-FR',
        HTTP_RANGE='bytes=0-100',
    )
    assert resp.status_code == 302
    assert resp['Location'] == '/api/modules/proxy/demo_opt/accueil'
    assert mock_http.call_count == 2
    sent_headers = mock_http.call_args.kwargs['headers']
    assert sent_headers['If-None-Match'] == '"v1"'
    assert sent_headers['Accept-Language'] == 'fr-FR'
    assert sent_headers['Range'] == 'bytes=0-100'
    assert mock_http.call_args.kwargs['url'].startswith('http://172.30.0.11:8080/')


@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://172.30.0.99:8080')
def test_proxy_renouvellement_glissant_session(_mock_addr, mock_http):
    module = Module.objects.create(
        code='demo_slide',
        name='Module slide',
        route='/modules/demo_slide',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_demo_slide',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    fake_ok = MagicMock()
    fake_ok.status_code = 200
    fake_ok.iter_content.return_value = [b'ok']
    fake_ok.headers = {'Content-Type': 'text/plain'}
    mock_http.return_value = fake_ok

    client = APIClient()
    client.cookies[COOKIE_SESSION_MODULE] = signer_session_module(user.pk, module.code)

    # Session vieille de 40 min (> 30 min) -> cookie renouvelé sur la réponse
    maintenant = time.time()
    with patch('django.core.signing.time.time', return_value=maintenant + 40 * 60):
        resp = client.get('/api/modules/proxy/demo_slide/')
    assert resp.status_code == 200
    assert COOKIE_SESSION_MODULE in resp.cookies


@patch('apps.core.views_modules_docker.statuts_conteneurs')
def test_all_rafraichit_statuts_en_batch(mock_batch):
    m1 = Module.objects.create(
        code='batch_a',
        name='Batch A',
        route='/modules/batch_a',
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-a:latest',
        container_name='cicada_mod_batch_a',
        container_status=Module.CONTAINER_STATUS_STOPPED,
    )
    m2 = Module.objects.create(
        code='batch_b',
        name='Batch B',
        route='/modules/batch_b',
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-b:latest',
        container_name='cicada_mod_batch_b',
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    mock_batch.return_value = {
        'cicada_mod_batch_a': 'running',
        'cicada_mod_batch_b': 'stopped',
    }
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    resp = client.get('/api/modules/all/')
    assert resp.status_code == 200
    mock_batch.assert_called_once()
    m1.refresh_from_db()
    m2.refresh_from_db()
    assert m1.container_status == 'running'
    assert m2.container_status == 'stopped'


def test_pont_lecture_seule_pagination_filtres_et_nomenclatures():
    module = Module.objects.create(
        code='demo_bridge_v1',
        name='Module bridge v1',
        route='/modules/demo_bridge_v1',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_demo_bridge_v1',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    admin = SuperAdminFactory()
    SiteFactory(nom_site='Réserve Alpha Test', active=True)
    SiteFactory(nom_site='Réserve Beta Test', active=True)
    type_nom = TypeNomenclature.objects.create(mnemonique='TEST_MOD_TYPE', label='Type test module')
    Nomenclature.objects.create(
        id_type=type_nom,
        cd_nomenclature='MOD_01',
        mnemonique='M1',
        label='Libellé 1',
        actif=True,
    )
    Nomenclature.objects.create(
        id_type=type_nom,
        cd_nomenclature='MOD_02',
        mnemonique='M2',
        label='Libellé 2',
        actif=True,
    )

    token = signer_jeton_bridge_ro(admin.pk, module.code)
    hdrs = {f'HTTP_{HEADER_BRIDGE_TOKEN.upper().replace("-", "_")}': token}
    client = APIClient()

    # Sites avec filtre search + pagination + geom=0
    r_sites = client.get('/api/modules/bridge/sites/?search=Alpha&geom=0&limit=1&offset=0', **hdrs)
    assert r_sites.status_code == 200
    assert r_sites[HEADER_BRIDGE_VERSION] == '1'
    assert r_sites.data['count'] == 1
    assert r_sites.data['total'] >= 1
    assert r_sites.data['limit'] == 1
    assert 'geom' not in r_sites.data['items'][0]

    # Nomenclatures avec filtre type + prefix + pagination
    r_nom = client.get('/api/modules/bridge/nomenclatures/?type=TEST_MOD_TYPE&prefix=MOD_&limit=1', **hdrs)
    assert r_nom.status_code == 200
    assert r_nom[HEADER_BRIDGE_VERSION] == '1'
    assert r_nom.data['total'] == 2
    assert r_nom.data['count'] == 1
    assert r_nom.data['items'][0]['type_mnemonique'] == 'TEST_MOD_TYPE'
