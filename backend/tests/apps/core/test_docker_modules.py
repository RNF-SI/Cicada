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
    assert client.get('/api/modules/catalog/').status_code == 403
    assert client.post('/api/modules/inspect-image/', {'image_ref': 'cicada-module-demo:latest'}).status_code == 403
    assert client.post('/api/modules/install-docker/', {}).status_code == 403


def test_installation_refuse_source_url_et_registre_non_autorise():
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    # Registre personnalisé / URL hors liste blanche -> refusé en 403
    resp_url = client.post('/api/modules/install-docker/', {
        'image_source': 'url',
        'image_ref': 'https://example.com/mod:1.0.0',
        'auto_start': False,
    }, format='json')
    assert resp_url.status_code == 403

    # GHCR est autorisé mais strictement soumis à la liste blanche des registres
    resp_hors_allowlist = client.post('/api/modules/install-docker/', {
        'image_source': 'ghcr',
        'image_ref': 'docker.io/evil/cicada-module-zonages:latest',
        'auto_start': False,
    }, format='json')
    assert resp_hors_allowlist.status_code == 403


@patch('apps.core.views.demarrer_conteneur', return_value=('cicada_mod_custom_reg', 'running'))
@patch('apps.core.views.telecharger_image')
def test_installation_registre_personnalise_url_normalise_https(mock_pull, mock_start, monkeypatch):
    """La source `url` autorise un registre personnalisé configuré et retire `https://`."""
    monkeypatch.setenv('CICADA_ALLOWED_MODULE_REGISTRIES', 'ghcr.io/rnf-si/,registry.cen.fr/cicada/')
    mock_pull.return_value = {
        'image_ref': 'registry.cen.fr/cicada/custom-reg:1.2.0',
        'has_cicada_labels': True,
        'code': 'custom_reg',
        'name': 'Module CEN',
        'description': 'Module hébergé sur registre privé CEN',
        'version': '1.2.0',
        'icon': 'fi-rr-map',
        'color': 'salmon',
        'port': 8080,
        'requires_access': False,
        'access_mode': 'module',
    }
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    resp = client.post('/api/modules/install-docker/', {
        'image_source': 'url',
        'image_ref': 'https://registry.cen.fr/cicada/custom-reg:1.2.0',
        'auto_start': True,
    }, format='json')
    assert resp.status_code == 201
    assert resp.data['code'] == 'custom_reg'
    assert resp.data['image_source'] == 'url'
    assert resp.data['image_ref'] == 'registry.cen.fr/cicada/custom-reg:1.2.0'
    mock_start.assert_called_once()


@override_settings(DEBUG=True)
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


@override_settings(DEBUG=True)
@patch('apps.core.views_modules_docker.statut_conteneur', return_value='running')
def test_module_docker_sur_demande_verifie_acces_serveur(_mock_statut):
    module = Module.objects.create(
        code='demo_prive',
        name='Module privé',
        route='/modules/demo_prive',
        requires_access=True,
        access_mode=Module.ACCESS_MODE_RESOURCE,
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
def test_inspect_image_pull_ghcr_appelle_telecharger_image(mock_pull):
    mock_pull.return_value = {
        'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
        'has_cicada_labels': True,
        'code': 'zonages_reglementaires',
        'name': 'Zonages réglementaires',
        'description': 'Module ZPF',
        'version': '0.3.0',
        'icon': 'fi-rr-layers',
        'color': 'primary',
        'port': 8080,
        'requires_access': True,
        'access_mode': 'resource',
        'database': 'postgres',
        'storage': 'volume',
        'memory_mb': 512,
        'cpus': 1.0,
    }
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    resp = client.post(
        '/api/modules/inspect-image/',
        {'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0', 'pull': True},
        format='json',
    )
    assert resp.status_code == 200
    assert resp.data['code'] == 'zonages_reglementaires'
    mock_pull.assert_called_once_with('ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0')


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


@override_settings(DEBUG=True)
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


@override_settings(DEBUG=True)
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


@patch('apps.core.views_modules_docker.statut_conteneur', return_value='running')
def test_isolation_origine_dediee_obligatoire_en_prod_et_bootstrap_anti_rejeu(_mock_statut):
    module = Module.objects.create(
        code='demo_iso',
        name='Module isolé',
        route='/modules/demo_iso',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='ghcr.io/rnf-si/cicada-module-demo:0.2.0',
        container_name='cicada_mod_demo_iso',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    client = APIClient()
    client.force_authenticate(user)

    # 1. En production sans CICADA_MODULES_ORIGIN -> 503 refusé
    with override_settings(DEBUG=False, CICADA_MODULES_ORIGIN='', SITE_URL='https://cicada.example.org'):
        r_missing = client.post(f'/api/modules/{module.id}/launch-session/')
        assert r_missing.status_code == 503
        assert 'CICADA_MODULES_ORIGIN' in r_missing.data['detail']
        assert 'cicada_mod_session' not in r_missing.cookies

    # 2. En production avec CICADA_MODULES_ORIGIN identique à SITE_URL -> 503 refusé
    with override_settings(
        DEBUG=False,
        CICADA_MODULES_ORIGIN='https://cicada.example.org',
        SITE_URL='https://cicada.example.org',
    ):
        r_same = client.post(f'/api/modules/{module.id}/launch-session/')
        assert r_same.status_code == 503

    # 3. En production avec origine dédiée valide -> ticket à usage unique émis (pas de cookie sur hôte principal)
    with override_settings(
        DEBUG=False,
        CICADA_MODULES_ORIGIN='https://modules.cicada.example.org',
        SITE_URL='https://cicada.example.org',
        ALLOWED_HOSTS=['cicada.example.org', 'modules.cicada.example.org', 'testserver'],
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    ):
        r_ok = client.post(
            f'/api/modules/{module.id}/launch-session/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_ok.status_code == 200
        assert r_ok.data['module_origin'] == 'https://modules.cicada.example.org'
        assert r_ok.data['proxy_url'] == 'https://modules.cicada.example.org/api/modules/proxy/demo_iso/'
        ticket = r_ok.data['bootstrap_ticket']
        assert ticket
        assert 'cicada_mod_session' not in r_ok.cookies

        # Accès au proxy depuis le Host principal -> bloqué (421 Misdirected Request)
        anonyme = APIClient()
        r_wrong_host = anonyme.get(
            '/api/modules/proxy/demo_iso/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
        )
        assert r_wrong_host.status_code == 421

        # Bootstrap depuis une origine tierce malveillante -> 403
        r_bad_origin = anonyme.post(
            '/api/modules/proxy/demo_iso/_cicada_bootstrap/',
            {'ticket': ticket},
            format='json',
            HTTP_HOST='modules.cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://evil.example.net',
        )
        assert r_bad_origin.status_code == 403

        # Preflight CORS navigateur (OPTIONS + Access-Control-Request-Method) :
        # ne doit pas être court-circuité par CorsMiddleware sans Allow-Credentials.
        r_preflight = anonyme.options(
            '/api/modules/proxy/demo_iso/_cicada_bootstrap/',
            HTTP_HOST='modules.cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type',
        )
        assert r_preflight.status_code == 204
        assert r_preflight['Access-Control-Allow-Origin'] == 'https://cicada.example.org'
        assert r_preflight['Access-Control-Allow-Credentials'] == 'true'
        assert 'POST' in r_preflight['Access-Control-Allow-Methods']

        # Bootstrap légitime depuis https://cicada.example.org -> 204 + cookie HttpOnly host-only
        r_boot = anonyme.post(
            '/api/modules/proxy/demo_iso/_cicada_bootstrap/',
            {'ticket': ticket},
            format='json',
            HTTP_HOST='modules.cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_boot.status_code == 204
        assert r_boot['Access-Control-Allow-Origin'] == 'https://cicada.example.org'
        assert r_boot['Access-Control-Allow-Credentials'] == 'true'
        assert COOKIE_SESSION_MODULE in r_boot.cookies
        assert r_boot.cookies[COOKIE_SESSION_MODULE]['httponly'] is True

        # Anti-rejeu : le même ticket réutilisé échoue immédiatement (401)
        r_replay = APIClient().post(
            '/api/modules/proxy/demo_iso/_cicada_bootstrap/',
            {'ticket': ticket},
            format='json',
            HTTP_HOST='modules.cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_replay.status_code == 401

    # 4. En production sans sous-domaine DNS : second port HTTPS sur le même domaine (ex. :8443)
    with override_settings(
        DEBUG=False,
        CICADA_MODULES_ORIGIN='https://cicada.example.org:8443',
        SITE_URL='https://cicada.example.org',
        ALLOWED_HOSTS=['cicada.example.org', 'web', 'testserver'],
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    ):
        r_port = client.post(
            f'/api/modules/{module.id}/launch-session/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_port.status_code == 200
        assert r_port.data['module_origin'] == 'https://cicada.example.org:8443'
        assert r_port.data['proxy_url'] == 'https://cicada.example.org:8443/api/modules/proxy/demo_iso/'
        ticket_port = r_port.data['bootstrap_ticket']
        assert ticket_port

        anonyme_port = APIClient()
        # Port 443 refusé (421), port 8443 accepté pour le preflight et le bootstrap
        assert anonyme_port.get(
            '/api/modules/proxy/demo_iso/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
        ).status_code == 421

        r_pre_port = anonyme_port.options(
            '/api/modules/proxy/demo_iso/_cicada_bootstrap/',
            HTTP_HOST='cicada.example.org:8443',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type',
        )
        assert r_pre_port.status_code == 204
        assert r_pre_port['Access-Control-Allow-Origin'] == 'https://cicada.example.org'
        assert r_pre_port['Access-Control-Allow-Credentials'] == 'true'

        r_boot_port = anonyme_port.post(
            '/api/modules/proxy/demo_iso/_cicada_bootstrap/',
            {'ticket': ticket_port},
            format='json',
            HTTP_HOST='cicada.example.org:8443',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_boot_port.status_code == 204
        assert r_boot_port['Access-Control-Allow-Origin'] == 'https://cicada.example.org'
        assert r_boot_port['Access-Control-Allow-Credentials'] == 'true'
        assert COOKIE_SESSION_MODULE in r_boot_port.cookies


@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://10.247.0.3:8080')
@patch('apps.core.views_modules_docker.statut_conteneur', return_value='running')
def test_mode_meme_origine_opt_in_production(_mock_statut, _mock_addr, mock_http):
    """
    Vérifie le mode opt-in `CICADA_ALLOW_SAME_ORIGIN_MODULES=True` en production
    (sans sous-domaine DNS ni second port HTTPS) :
    - cookie posé directement par `launch-session` (sans `_cicada_bootstrap`) ;
    - `X-Frame-Options: SAMEORIGIN`, `CSP frame-ancestors 'self'`, `X-Cicada-Host-Origin` ;
    - protection CSRF toujours active ;
    - si une origine dédiée distincte est fournie, elle reste prioritaire.
    """
    module = Module.objects.create(
        code='demo_same',
        name='Module même origine',
        route='/modules/demo_same',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='ghcr.io/rnf-si/cicada-module-same:0.1.0',
        container_name='cicada_mod_demo_same',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    client = APIClient()
    client.force_authenticate(user=user)

    def _faux_upstream(*args, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.iter_content.return_value = [b'{"ok":true}']
        resp.headers = {'Content-Type': 'application/json'}
        return resp

    mock_http.side_effect = _faux_upstream

    # 1. CICADA_MODULES_ORIGIN vide + CICADA_ALLOW_SAME_ORIGIN_MODULES=True
    with override_settings(
        DEBUG=False,
        CICADA_MODULES_ORIGIN='',
        CICADA_ALLOW_SAME_ORIGIN_MODULES=True,
        SITE_URL='https://cicada.example.org',
        ALLOWED_HOSTS=['cicada.example.org', 'web', 'testserver'],
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    ):
        r_launch = client.post(
            f'/api/modules/{module.id}/launch-session/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_launch.status_code == 200
        assert r_launch.data['module_origin'] == ''
        assert r_launch.data['proxy_url'] == '/api/modules/proxy/demo_same/'
        assert r_launch.data['bootstrap_url'] == ''
        assert r_launch.data['bootstrap_ticket'] == ''
        assert COOKIE_SESSION_MODULE in r_launch.cookies
        assert r_launch.cookies[COOKIE_SESSION_MODULE]['httponly'] is True

        proxy_client = APIClient()
        proxy_client.cookies[COOKIE_SESSION_MODULE] = r_launch.cookies[COOKIE_SESSION_MODULE].value

        r_get = proxy_client.get(
            '/api/modules/proxy/demo_same/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_REFERER='https://cicada.example.org/modules/demo_same',
        )
        assert r_get.status_code == 200
        assert r_get['X-Frame-Options'] == 'SAMEORIGIN'
        assert "frame-ancestors 'self'" in r_get['Content-Security-Policy']
        sent_headers = mock_http.call_args.kwargs['headers']
        assert sent_headers['X-Cicada-Host-Origin'] == 'https://cicada.example.org'

        # CSRF cross-site toujours bloqué en 403
        r_csrf_bad = proxy_client.post(
            '/api/modules/proxy/demo_same/api/items',
            {'x': 1},
            format='json',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://evil.example.net',
            HTTP_SEC_FETCH_SITE='cross-site',
        )
        assert r_csrf_bad.status_code == 403

        # Écriture légitime same-origin autorisée
        r_csrf_ok = proxy_client.post(
            '/api/modules/proxy/demo_same/api/items',
            {'x': 1},
            format='json',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
            HTTP_SEC_FETCH_SITE='same-origin',
        )
        assert r_csrf_ok.status_code == 200

        # Écriture légitime same-origin même si un proxy interne (ng serve changeOrigin)
        # a réécrit Host en `web:8000` : SITE_URL certifie l'origine attendue.
        r_csrf_proxied = proxy_client.put(
            '/api/modules/proxy/demo_same/api/textes/2',
            {'titre': 'Modifié'},
            format='json',
            HTTP_HOST='web:8000',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
            HTTP_SEC_FETCH_SITE='same-origin',
        )
        assert r_csrf_proxied.status_code == 200

    # 2. CICADA_MODULES_ORIGIN égal à SITE_URL + CICADA_ALLOW_SAME_ORIGIN_MODULES=True
    with override_settings(
        DEBUG=False,
        CICADA_MODULES_ORIGIN='https://cicada.example.org',
        CICADA_ALLOW_SAME_ORIGIN_MODULES=True,
        SITE_URL='https://cicada.example.org',
        ALLOWED_HOSTS=['cicada.example.org', 'web', 'testserver'],
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    ):
        r_same_cfg = client.post(
            f'/api/modules/{module.id}/launch-session/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_same_cfg.status_code == 200
        assert r_same_cfg.data['module_origin'] == ''
        assert r_same_cfg.data['proxy_url'] == '/api/modules/proxy/demo_same/'
        assert COOKIE_SESSION_MODULE in r_same_cfg.cookies

        proxy_client2 = APIClient()
        proxy_client2.cookies[COOKIE_SESSION_MODULE] = r_same_cfg.cookies[COOKIE_SESSION_MODULE].value
        r_get2 = proxy_client2.get(
            '/api/modules/proxy/demo_same/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
        )
        assert r_get2.status_code == 200
        assert r_get2['X-Frame-Options'] == 'SAMEORIGIN'
        assert "frame-ancestors 'self'" in r_get2['Content-Security-Policy']

    # 3. En staging avec DEBUG=True + CICADA_ALLOW_SAME_ORIGIN_MODULES=True (ne doit pas fabriquer :8000)
    with override_settings(
        DEBUG=True,
        CICADA_MODULES_ORIGIN='',
        CICADA_ALLOW_SAME_ORIGIN_MODULES=True,
        SITE_URL='https://cicada.example.org',
        ALLOWED_HOSTS=['cicada.example.org', 'web', 'testserver'],
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    ):
        r_debug_same = client.post(
            f'/api/modules/{module.id}/launch-session/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_debug_same.status_code == 200
        assert r_debug_same.data['module_origin'] == ''
        assert r_debug_same.data['proxy_url'] == '/api/modules/proxy/demo_same/'
        assert r_debug_same.data['bootstrap_url'] == ''
        assert COOKIE_SESSION_MODULE in r_debug_same.cookies

    # 4. Une origine dédiée distincte reste prioritaire même si le flag est True
    with override_settings(
        DEBUG=False,
        CICADA_MODULES_ORIGIN='https://modules.cicada.example.org',
        CICADA_ALLOW_SAME_ORIGIN_MODULES=True,
        SITE_URL='https://cicada.example.org',
        ALLOWED_HOSTS=['cicada.example.org', 'modules.cicada.example.org', 'testserver'],
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    ):
        r_ded = client.post(
            f'/api/modules/{module.id}/launch-session/',
            HTTP_HOST='cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://cicada.example.org',
        )
        assert r_ded.status_code == 200
        assert r_ded.data['module_origin'] == 'https://modules.cicada.example.org'
        assert r_ded.data['bootstrap_ticket']
        assert COOKIE_SESSION_MODULE not in r_ded.cookies


@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://10.247.0.2:8080')
def test_proxy_csrf_csp_et_secret_interne(_mock_addr, mock_http):
    from apps.core.docker_modules import signer_secret_interne_module

    module = Module.objects.create(
        code='demo_sec',
        name='Module sec',
        route='/modules/demo_sec',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='ghcr.io/rnf-si/cicada-module-sec:0.1.0',
        container_name='cicada_mod_demo_sec',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.iter_content.return_value = [b'{"ok":true}']
    fake_resp.headers = {
        'Content-Type': 'application/json',
        'X-Cicada-Internal-Secret': 'ne-doit-jamais-sortir',
        'Content-Security-Policy': "default-src * 'unsafe-eval'",
    }
    mock_http.return_value = fake_resp

    with override_settings(
        DEBUG=False,
        CICADA_MODULES_ORIGIN='https://modules.cicada.example.org',
        SITE_URL='https://cicada.example.org',
        ALLOWED_HOSTS=['cicada.example.org', 'modules.cicada.example.org'],
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    ):
        client = APIClient()
        client.cookies[COOKIE_SESSION_MODULE] = signer_session_module(user.pk, module.code)

        # 1. Attaque CSRF cross-site ou depuis un autre sous-domaine (same-site) -> 403
        for bad_site in ('cross-site', 'same-site'):
            r_csrf = client.post(
                '/api/modules/proxy/demo_sec/api/items',
                {'nom': 'x'},
                format='json',
                HTTP_HOST='modules.cicada.example.org',
                HTTP_X_FORWARDED_PROTO='https',
                HTTP_SEC_FETCH_SITE=bad_site,
                HTTP_ORIGIN='https://autre.cicada.example.org',
            )
            assert r_csrf.status_code == 403

        # 2. Écriture sans Origin ni Referer en production -> 403
        r_no_origin = client.post(
            '/api/modules/proxy/demo_sec/api/items',
            {'nom': 'x'},
            format='json',
            HTTP_HOST='modules.cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
        )
        assert r_no_origin.status_code == 403

        # 3. Écriture légitime même-origine depuis l'iframe du module -> 200 + CSP + secret interne injecté
        r_valid = client.post(
            '/api/modules/proxy/demo_sec/api/items',
            {'nom': 'valide'},
            format='json',
            HTTP_HOST='modules.cicada.example.org',
            HTTP_X_FORWARDED_PROTO='https',
            HTTP_ORIGIN='https://modules.cicada.example.org',
            HTTP_SEC_FETCH_SITE='same-origin',
            HTTP_X_CICADA_USER_ID='999999',  # tentative de spoofing client ignorée
        )
        assert r_valid.status_code == 200
        _ = b''.join(r_valid.streaming_content)
        sent_headers = mock_http.call_args.kwargs['headers']
        assert sent_headers['X-Cicada-User-Id'] == str(user.pk)
        assert sent_headers['X-Cicada-Internal-Secret'] == signer_secret_interne_module('demo_sec')
        assert sent_headers['X-Cicada-Host-Origin'] == 'https://cicada.example.org'
        assert 'X-Cicada-Internal-Secret' not in r_valid
        assert 'X-Frame-Options' not in r_valid  # gouverné par CSP frame-ancestors en cross-origin
        csp = r_valid['Content-Security-Policy']
        assert "script-src 'self' 'wasm-unsafe-eval'" in csp
        script_directive = csp.split('script-src', 1)[1].split(';', 1)[0]
        assert "'unsafe-inline'" not in script_directive
        assert "'unsafe-eval'" not in script_directive
        assert 'frame-ancestors https://cicada.example.org' in csp
        assert "default-src *" not in csp


@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://10.247.0.3:8080')
def test_proxy_dev_cross_origin_localhost_framing_et_host_origin(_mock_addr, mock_http):
    """
    En dev local (DEBUG=True, front http://localhost:4200 -> proxy http://localhost:8000),
    une navigation GET d'iframe n'envoie pas d'en-tête Origin : le proxy doit autoriser
    http://localhost:4200 dans CSP frame-ancestors, retirer X-Frame-Options et transmettre
    X-Cicada-Host-Origin=http://localhost:4200 au conteneur.
    """
    module = Module.objects.create(
        code='demo_dev_cors',
        name='Module dev',
        route='/modules/demo_dev_cors',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_demo_dev_cors',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.iter_content.return_value = [b'<html><body>ok</body></html>']
    fake_resp.headers = {'Content-Type': 'text/html; charset=utf-8'}
    mock_http.return_value = fake_resp

    with override_settings(
        DEBUG=True,
        CICADA_MODULES_ORIGIN='',
        SITE_URL='',
        CORS_ALLOWED_ORIGINS=[],
        ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'],
    ):
        client = APIClient()
        client.cookies[COOKIE_SESSION_MODULE] = signer_session_module(user.pk, module.code)

        # 1. GET iframe avec Referer provenant d'Angular :4200
        resp = client.get(
            '/api/modules/proxy/demo_dev_cors/',
            HTTP_HOST='localhost:8000',
            HTTP_REFERER='http://localhost:4200/modules/demo_dev_cors',
        )
        assert resp.status_code == 200
        _ = b''.join(resp.streaming_content)
        assert 'X-Frame-Options' not in resp
        assert 'frame-ancestors http://localhost:4200' in resp['Content-Security-Policy']
        assert mock_http.call_args.kwargs['headers']['X-Cicada-Host-Origin'] == 'http://localhost:4200'

        # 2. Même sans Referer (ex. fetch /api/context depuis l'iframe), repli vers http://localhost:4200
        resp2 = client.get(
            '/api/modules/proxy/demo_dev_cors/api/context',
            HTTP_HOST='localhost:8000',
        )
        assert resp2.status_code == 200
        _ = b''.join(resp2.streaming_content)
        assert 'X-Frame-Options' not in resp2
        assert 'frame-ancestors http://localhost:4200' in resp2['Content-Security-Policy']
        assert mock_http.call_args.kwargs['headers']['X-Cicada-Host-Origin'] == 'http://localhost:4200'


@patch('apps.core.views_modules_docker.statut_conteneur', return_value='running')
@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://10.247.0.3:8080')
def test_proxy_conserve_origine_hote_port_80_dans_cookie_session(
    _mock_addr, mock_http, _mock_statut
):
    """
    Lorsque CICADA tourne sur http://localhost (port 80) avec le proxy module sur
    http://localhost:8000, les appels XHR/fetch internes à l'iframe (/api/context)
    ont un Referer http://localhost:8000/... : le cookie signé doit conserver
    l'origine parente certifiée lors du _cicada_bootstrap (http://localhost)
    et ne pas retomber sur http://localhost:4200 (ce qui casserait postMessage).
    """
    module = Module.objects.create(
        code='demo_dev_port80',
        name='Module port 80',
        route='/modules/demo_dev_port80',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_demo_dev_port80',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.iter_content.return_value = [b'{"host_origin":"http://localhost"}']
    fake_resp.headers = {'Content-Type': 'application/json'}
    mock_http.return_value = fake_resp

    with override_settings(
        DEBUG=True,
        CICADA_MODULES_ORIGIN='',
        SITE_URL='',
        CORS_ALLOWED_ORIGINS=[],
        ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'],
    ):
        client = APIClient()
        client.force_authenticate(user)

        r_launch = client.post(
            f'/api/modules/{module.id}/launch-session/',
            HTTP_HOST='localhost',
            HTTP_ORIGIN='http://localhost',
        )
        assert r_launch.status_code == 200
        assert r_launch.data['module_origin'] == 'http://localhost:8000'
        ticket = r_launch.data['bootstrap_ticket']
        assert ticket

        mod_client = APIClient()
        r_boot = mod_client.post(
            '/api/modules/proxy/demo_dev_port80/_cicada_bootstrap/',
            {'ticket': ticket},
            format='json',
            HTTP_HOST='localhost:8000',
            HTTP_ORIGIN='http://localhost',
        )
        assert r_boot.status_code == 204
        assert COOKIE_SESSION_MODULE in r_boot.cookies

        # Appel same-origin depuis l'iframe (/api/context) : Referer pointe vers :8000
        r_ctx = mod_client.get(
            '/api/modules/proxy/demo_dev_port80/api/context',
            HTTP_HOST='localhost:8000',
            HTTP_REFERER='http://localhost:8000/api/modules/proxy/demo_dev_port80/?_r=1',
        )
        assert r_ctx.status_code == 200
        _ = b''.join(r_ctx.streaming_content)
        assert mock_http.call_args.kwargs['headers']['X-Cicada-Host-Origin'] == 'http://localhost'
        assert 'frame-ancestors http://localhost' in r_ctx['Content-Security-Policy']
        assert 'localhost:4200' not in r_ctx['Content-Security-Policy']


def test_provisionnement_pg_interdit_general_cor_redacteur_et_desactive_au_uninstall():
    from django.db import connection
    from apps.core.docker_modules import desactiver_role_module_pg, provisionner_schema_module_pg

    env_db = provisionner_schema_module_pg('test_sec_pg')
    role = env_db['MODULE_DB_USER']
    assert role == 'cicada_mod_test_sec_pg'

    with connection.cursor() as cur:
        cur.execute(
            'SELECT rolcanlogin, rolconnlimit, rolconfig FROM pg_roles WHERE rolname = %s',
            [role],
        )
        can_login, conn_limit, rol_cfg = cur.fetchone()
        assert can_login is True
        assert conn_limit == 10
        cfg_joined = ' '.join(rol_cfg or [])
        assert 'statement_timeout=20s' in cfg_joined
        assert 'lock_timeout=5s' in cfg_joined

        # Aucun accès à general.t_plan_gestion ni à referentiels.cor_redacteur_site ni à utilisateurs.t_roles
        cur.execute("SELECT has_table_privilege(%s, 'general.t_plan_gestion', 'SELECT')", [role])
        assert cur.fetchone()[0] is False
        cur.execute("SELECT has_table_privilege(%s, 'referentiels.cor_redacteur_site', 'SELECT')", [role])
        assert cur.fetchone()[0] is False
        cur.execute("SELECT has_table_privilege(%s, 'utilisateurs.t_roles', 'SELECT')", [role])
        assert cur.fetchone()[0] is False

        # Accès lecture seule conservé sur referentiels.t_espace_protege et utilisateurs.bib_organismes
        cur.execute("SELECT has_table_privilege(%s, 'referentiels.t_espace_protege', 'SELECT')", [role])
        assert cur.fetchone()[0] is True
        cur.execute("SELECT has_table_privilege(%s, 'referentiels.t_espace_protege', 'INSERT')", [role])
        assert cur.fetchone()[0] is False

    # Désinstallation -> rôle verrouillé NOLOGIN mais schéma mod_test_sec_pg préservé
    desactiver_role_module_pg('test_sec_pg')
    with connection.cursor() as cur:
        cur.execute('SELECT rolcanlogin, rolconnlimit FROM pg_roles WHERE rolname = %s', [role])
        can_login_after, conn_limit_after = cur.fetchone()
        assert can_login_after is False
        assert conn_limit_after == 0
        cur.execute(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name = 'mod_test_sec_pg'"
        )
        assert cur.fetchone() is not None


@pytest.mark.django_db(transaction=True)
def test_provisionnement_pg_en_autocommit_sans_savepoint_brut():
    """
    Une requête HTTP réelle est en autocommit : un SAVEPOINT brut lève
    « SAVEPOINT can only be used in transaction blocks » et bloque l'installation.
    """
    from django.db import connection
    from apps.core.docker_modules import (
        _executer_sql_optionnel,
        desactiver_role_module_pg,
        provisionner_schema_module_pg,
    )

    assert connection.get_autocommit() is True
    with connection.cursor() as cur:
        _executer_sql_optionnel('SELECT 1/0')
        cur.execute('SELECT 1')
        assert cur.fetchone()[0] == 1

    code = 'test_ac_pg'
    role = 'cicada_mod_test_ac_pg'
    schema = 'mod_test_ac_pg'
    try:
        env_db = provisionner_schema_module_pg(code)
        assert env_db['MODULE_DB_USER'] == role
        assert env_db['MODULE_DB_SCHEMA'] == schema
        with connection.cursor() as cur:
            cur.execute(
                'SELECT 1 FROM information_schema.schemata WHERE schema_name = %s',
                [schema],
            )
            assert cur.fetchone() is not None
            cur.execute('SELECT rolcanlogin FROM pg_roles WHERE rolname = %s', [role])
            assert cur.fetchone()[0] is True
    finally:
        desactiver_role_module_pg(code)
        with connection.cursor() as cur:
            cur.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', [role])
            if cur.fetchone():
                q_role = connection.ops.quote_name(role)
                q_schema = connection.ops.quote_name(schema)
                cur.execute(f'DROP SCHEMA IF EXISTS {q_schema} CASCADE')
                cur.execute(f'DROP OWNED BY {q_role}')
                cur.execute(f'DROP ROLE {q_role}')


def test_agent_docker_impose_non_root_code_exact_readonly_rootfs_et_reseau_isole():
    import importlib.util
    from pathlib import Path

    agent_path = Path(__file__).resolve().parents[4] / 'docker' / 'module-agent' / 'cicada_module_agent.py'
    spec = importlib.util.spec_from_file_location('cicada_module_agent_test', agent_path)
    agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agent)
    agent.ALLOW_LOCAL_IMAGES = True

    # 1. Image sans USER non-root (vide, root ou 0) -> 403
    for bad_user in ('', 'root', '0', '0:0', 'root:root'):
        with patch.object(agent, 'docker_json', return_value=(200, {
            'Id': 'sha256:1234567890abcdef',
            'Size': 10 * 1024 * 1024,
            'Config': {
                'User': bad_user,
                'Labels': {'org.cicada.module.code': 'demo_mod'},
            },
        })):
            with pytest.raises(agent.AgentError) as exc_root:
                agent.handle_start_container({'code': 'demo_mod', 'image_ref': 'demo:1.0'})
            assert exc_root.value.status_code == 403
            assert 'non-root' in exc_root.value.message

    # 2. Image dont org.cicada.module.code != code demandé -> 403
    with patch.object(agent, 'docker_json', return_value=(200, {
        'Id': 'sha256:1234567890abcdef',
        'Size': 10 * 1024 * 1024,
        'Config': {
            'User': 'moduleuser',
            'Labels': {'org.cicada.module.code': 'autre_code'},
        },
    })):
        with pytest.raises(agent.AgentError) as exc_code:
            agent.handle_start_container({'code': 'demo_mod', 'image_ref': 'demo:1.0'})
        assert exc_code.value.status_code == 403

    # 3. Image conforme -> crée cicada_mod_net_demo_mod (Internal: True), ReadonlyRootfs: True, Tmpfs /tmp
    appels = []

    def faux_docker_json(method, path, body=None, timeout=10):
        appels.append((method, path, body))
        if method == 'GET' and path.startswith('/images/'):
            return 200, {
                'Id': 'sha256:abcdef1234567890',
                'Size': 20 * 1024 * 1024,
                'Config': {
                    'User': '10001:10001',
                    'Labels': {
                        'org.cicada.module.code': 'demo_mod',
                        'org.cicada.module.database': 'postgres',
                        'org.cicada.module.storage': 'volume',
                    },
                },
            }
        if method == 'GET' and path in ('/containers/cicada_prod_web/json', '/containers/cicada_prod_db/json'):
            return 200, {'Id': path.split('/')[2], 'State': {'Running': True}}
        if method == 'GET' and path == '/networks/cicada_mod_net_demo_mod':
            return 404, {}
        if method == 'GET' and path == '/networks':
            return 200, []
        if method == 'POST' and path == '/networks/create':
            return 201, {'Id': 'net123'}
        if method == 'POST' and path.endswith('/connect'):
            return 200, {}
        if method == 'GET' and path == '/containers/cicada_mod_demo_mod/json':
            return 404, {}
        if method == 'POST' and path.startswith('/containers/create'):
            return 201, {'Id': 'cont123'}
        if method == 'POST' and path.endswith('/start'):
            return 204, {}
        return 404, {}

    with patch.object(agent, 'docker_json', side_effect=faux_docker_json):
        res = agent.handle_start_container({
            'code': 'demo_mod',
            'image_ref': 'ghcr.io/rnf-si/demo:1.0',
            'env': ['CICADA_MODULE_CODE=demo_mod', 'CICADA_INTERNAL_SECRET=sec123', 'EVIL_VAR=nope'],
            'needs_db': True,
        })
    assert res == {'container_name': 'cicada_mod_demo_mod', 'status': 'running'}

    net_create = next(b for m, p, b in appels if m == 'POST' and p == '/networks/create')
    assert net_create['Name'] == 'cicada_mod_net_demo_mod'
    assert net_create['Internal'] is True

    connects = [(p, b) for m, p, b in appels if m == 'POST' and p.endswith('/connect')]
    aliases = {tuple(b['EndpointConfig']['Aliases']) for _, b in connects}
    assert aliases == {('web',), ('db',)}

    cont_create = next(b for m, p, b in appels if m == 'POST' and p.startswith('/containers/create'))
    hc = cont_create['HostConfig']
    assert hc['ReadonlyRootfs'] is True
    assert hc['Privileged'] is False
    assert hc['CapDrop'] == ['ALL']
    assert hc['NetworkMode'] == 'cicada_mod_net_demo_mod'
    assert '/tmp' in hc['Tmpfs'] and 'noexec' in hc['Tmpfs']['/tmp']
    assert 'CICADA_INTERNAL_SECRET=sec123' in cont_create['Env']
    assert all(not e.startswith('EVIL_VAR=') for e in cont_create['Env'])


@override_settings(
    DEBUG=False,
    CICADA_MODULES_ORIGIN='https://{code}.modules.cicada.example.org',
    SITE_URL='https://cicada.example.org',
    ALLOWED_HOSTS=['cicada.example.org', '.modules.cicada.example.org'],
    SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
)
@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://10.247.0.9:8080')
def test_proxy_wildcard_origin_par_module_et_header_host_origin(_mock_addr, mock_http):
    from apps.core.views_modules_docker import (
        HEADER_HOST_ORIGIN,
        emettre_ticket_bootstrap_module,
        origine_modules_configuree,
    )

    module = Module.objects.create(
        code='demo_wild',
        name='Module wildcard',
        route='/modules/demo_wild',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='ghcr.io/rnf-si/cicada-module-demo:1.0',
        container_name='cicada_mod_demo_wild',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    assert origine_modules_configuree('demo_wild') == 'https://demo-wild.modules.cicada.example.org'

    client = APIClient()
    # Un sous-domaine appartenant à un autre module est refusé (421)
    r_wrong = client.get(
        '/api/modules/proxy/demo_wild/',
        HTTP_HOST='autre-mod.modules.cicada.example.org',
        HTTP_X_FORWARDED_PROTO='https',
    )
    assert r_wrong.status_code == 421

    # Bootstrap + requête sur le sous-domaine exact -> X-Cicada-Host-Origin certifié (non spoofable)
    ticket = emettre_ticket_bootstrap_module(user.pk, module.code, host_origin='https://cicada.example.org')
    r_boot = client.post(
        '/api/modules/proxy/demo_wild/_cicada_bootstrap/',
        {'ticket': ticket},
        format='json',
        HTTP_HOST='demo-wild.modules.cicada.example.org',
        HTTP_X_FORWARDED_PROTO='https',
        HTTP_ORIGIN='https://cicada.example.org',
    )
    assert r_boot.status_code == 204

    fake_up = MagicMock()
    fake_up.status_code = 200
    fake_up.iter_content.return_value = [b'<html></html>']
    fake_up.headers = {'Content-Type': 'text/html; charset=utf-8'}
    mock_http.return_value = fake_up

    r_ok = client.get(
        '/api/modules/proxy/demo_wild/',
        HTTP_HOST='demo-wild.modules.cicada.example.org',
        HTTP_X_FORWARDED_PROTO='https',
        HTTP_X_CICADA_HOST_ORIGIN='https://evil.example',
    )
    assert r_ok.status_code == 200
    _ = b''.join(r_ok.streaming_content)
    sent_hdrs = mock_http.call_args.kwargs['headers']
    assert sent_hdrs[HEADER_HOST_ORIGIN] == 'https://cicada.example.org'


def test_bridge_access_micro_cache_et_invalidation_instantanee():
    from django.core.cache import cache
    from apps.core.views_modules_docker import HEADER_BRIDGE_TOKEN, signer_jeton_bridge_ro
    from apps.notifications.models import ValidationRequest

    cache.clear()
    module = Module.objects.create(
        code='demo_mcache',
        name='Module micro-cache',
        route='/modules/demo_mcache',
        requires_access=True,
        access_mode=Module.ACCESS_MODE_RESOURCE,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-demo:latest',
        container_name='cicada_mod_demo_mcache',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    token = signer_jeton_bridge_ro(user.pk, module.code)
    client = APIClient()

    # 1er appel -> 0 demande, mis en micro-cache 5 s
    r1 = client.get('/api/modules/bridge/access/', HTTP_X_CICADA_BRIDGE_TOKEN=token)
    assert r1.status_code == 200
    assert r1.data['count'] == 0
    assert r1.data['has_module_wide_access'] is False

    # Création d'une ValidationRequest approuvée -> signal post_save invalide immédiatement le micro-cache
    ValidationRequest.objects.create(
        requester=user,
        request_type='module_access',
        target_module=module.code,
        target_resource='note:7',
        status='approved',
    )
    r2 = client.get('/api/modules/bridge/access/', HTTP_X_CICADA_BRIDGE_TOKEN=token)
    assert r2.status_code == 200
    assert r2.data['count'] == 1
    assert r2.data['items'][0]['resource_id'] == 'note:7'
    assert r2.data['items'][0]['status'] == 'approved'
    cache.clear()


@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://10.247.0.9:8080')
def test_proxy_bloque_traversee_chemin_et_journalise_audit(_mock_addr, mock_http):
    module = Module.objects.create(
        code='demo_trav',
        name='Module traversée',
        route='/modules/demo_trav',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='ghcr.io/rnf-si/cicada-module-trav:0.1.0',
        container_name='cicada_mod_demo_trav',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.iter_content.return_value = [b'{"ok":true}']
    fake_resp.headers = {'Content-Type': 'application/json'}
    mock_http.return_value = fake_resp

    with override_settings(
        DEBUG=False,
        CICADA_MODULES_ORIGIN='https://modules.cicada.example.org',
        SITE_URL='https://cicada.example.org',
        ALLOWED_HOSTS=['cicada.example.org', 'modules.cicada.example.org'],
        SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
    ):
        client = APIClient()
        client.cookies[COOKIE_SESSION_MODULE] = signer_session_module(user.pk, module.code)

        # 1. Tentatives de contournement de `/_cicada/` par traversée ou encodage -> 400 ou 403, jamais relayées
        for chemin_malveillant in (
            '/api/modules/proxy/demo_trav/_cicada/resources/1',
            '/api/modules/proxy/demo_trav/./_cicada/resources/1',
            '/api/modules/proxy/demo_trav/a/../_cicada/resources/1',
            '/api/modules/proxy/demo_trav/%2e/_cicada/resources/1',
            '/api/modules/proxy/demo_trav/a/%2e%2e/_cicada/resources/1',
            '/api/modules/proxy/demo_trav/a/%252e%252e/_cicada/resources/1',
            '/api/modules/proxy/demo_trav/%5fcicada/resources/1',
            '/api/modules/proxy/demo_trav/a\\b',
        ):
            resp = client.get(
                chemin_malveillant,
                HTTP_HOST='modules.cicada.example.org',
                HTTP_X_FORWARDED_PROTO='https',
            )
            assert resp.status_code in (400, 403), f'{chemin_malveillant} -> {resp.status_code}'
        assert mock_http.call_count == 0

        # 2. Une écriture légitime par le proxy est bien journalisée par AuditMiddleware avec l'utilisateur réel
        with patch('apps.users.middleware.audit_logger.log') as mock_audit:
            r_post = client.post(
                '/api/modules/proxy/demo_trav/api/notes',
                {'titre': 'Audit'},
                format='json',
                HTTP_HOST='modules.cicada.example.org',
                HTTP_X_FORWARDED_PROTO='https',
                HTTP_ORIGIN='https://modules.cicada.example.org',
                HTTP_SEC_FETCH_SITE='same-origin',
            )
            assert r_post.status_code == 200
            _ = b''.join(r_post.streaming_content)
            assert mock_audit.called
            extra = mock_audit.call_args.kwargs['extra']
            assert extra['user_id'] == user.pk
            assert extra['user_email'] == user.email
            assert extra['action'] == 'POST'


@patch('apps.core.views.desactiver_role_module_pg')
@patch('apps.core.views.supprimer_conteneur')
def test_delete_direct_module_docker_nettoie_conteneur_et_role(mock_rm, mock_lock_pg):
    super_admin = SuperAdminFactory()
    module = Module.objects.create(
        code='demo_del',
        name='Module delete direct',
        route='/modules/demo_del',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='ghcr.io/rnf-si/cicada-module-del:0.1.0',
        container_name='cicada_mod_demo_del',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    client = APIClient()
    client.force_authenticate(user=super_admin)

    resp = client.delete(f'/api/modules/{module.id}/')
    assert resp.status_code == 204
    mock_rm.assert_called_once_with('cicada_mod_demo_del')
    mock_lock_pg.assert_called_once_with('demo_del')
    assert not Module.objects.filter(pk=module.id).exists()


@override_settings(DEBUG=True)
@patch('apps.core.views_modules_docker.statut_conteneur', return_value='running')
def test_module_docker_mode_global_bloque_par_proxy(_mock_statut):
    """
    Par défaut (`access_mode='module'`), un module Docker avec `requires_access=True`
    est strictement bloqué par le proxy CICADA tant que l'accès global n'est pas approuvé.
    """
    module = Module.objects.create(
        code='demo_gate',
        name='Module fermé par défaut',
        route='/modules/demo_gate',
        requires_access=True,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-gate:0.1.0',
        container_name='cicada_mod_demo_gate',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    assert module.access_mode == Module.ACCESS_MODE_MODULE

    user = RoleFactory()
    client = APIClient()
    client.force_authenticate(user)

    # 1. Avant validation : masqué sur l'accueil, has_access=False, launch-session=403
    accueil_codes = [m['code'] for m in client.get('/api/modules/my_accessible/').data]
    assert 'demo_gate' not in accueil_codes
    by_code = client.get('/api/modules/by-code/demo_gate/')
    assert by_code.status_code == 200
    assert by_code.data['has_access'] is False
    assert client.post(f'/api/modules/{module.id}/launch-session/').status_code == 403

    # 2. Même avec un cookie forgé/valide pour un autre instant, le proxy renvoie 403
    from apps.core.views_modules_docker import COOKIE_SESSION_MODULE, signer_session_module
    client.cookies[COOKIE_SESSION_MODULE] = signer_session_module(user.pk, module.code)
    assert client.get('/api/modules/proxy/demo_gate/').status_code == 403

    # 3. Une demande d'accès globale (sans resource_id) est acceptée ; un resource_id arbitraire est refusé
    r_bad_res = client.post('/api/validations/request_module_access/', {
        'module_code': 'demo_gate',
        'resource_id': 'fake:1',
    }, format='json')
    assert r_bad_res.status_code == 400

    r_ok = client.post('/api/validations/request_module_access/', {
        'module_code': 'demo_gate',
        'justification': 'Besoin métier',
    }, format='json')
    assert r_ok.status_code == 201

    # 4. Après approbation : visible sur l'accueil, has_access=True et launch-session=200
    req = ValidationRequest.objects.get(pk=r_ok.data['id'])
    req.status = 'approved'
    req.save(update_fields=['status'])

    accueil_apres = [m['code'] for m in client.get('/api/modules/my_accessible/').data]
    assert 'demo_gate' in accueil_apres
    assert client.get('/api/modules/by-code/demo_gate/').data['has_access'] is True
    assert client.post(f'/api/modules/{module.id}/launch-session/').status_code == 200


def test_provisionnement_pg_applique_temp_file_limit_et_work_mem():
    from apps.core.docker_modules import provisionner_schema_module_pg
    from django.db import connection

    code = 'demo_pg_lim'
    role = f'cicada_mod_{code}'
    schema = f'mod_{code}'
    try:
        provisionner_schema_module_pg(code)
        with connection.cursor() as cur:
            cur.execute("SELECT rolconfig FROM pg_roles WHERE rolname = %s", [role])
            row = cur.fetchone()
            assert row is not None
            cfg = set(row[0] or [])
            assert any(item.startswith('temp_file_limit=') for item in cfg)
            assert any(item.startswith('work_mem=') for item in cfg)
            assert any(item.startswith('statement_timeout=') for item in cfg)
    finally:
        with connection.cursor() as cur:
            q_role = connection.ops.quote_name(role)
            q_schema = connection.ops.quote_name(schema)
            cur.execute(f'DROP SCHEMA IF EXISTS {q_schema} CASCADE')
            cur.execute(f'DROP OWNED BY {q_role}')
            cur.execute(f'DROP ROLE IF EXISTS {q_role}')


@override_settings(DEBUG=True)
@patch('apps.core.views_modules_docker._PROXY_SESSION.request')
@patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://10.247.0.3:8080')
def test_proxy_concurrence_max_duree_flux_et_quota_stockage(mock_addr, mock_http, monkeypatch):
    from django.core.cache import cache
    from apps.core.tasks import surveiller_stockage_modules
    from apps.core.views_modules_docker import COOKIE_SESSION_MODULE, signer_session_module

    module = Module.objects.create(
        code='demo_limits',
        name='Module limites',
        route='/modules/demo_limits',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-limits:0.1.0',
        container_name='cicada_mod_demo_limits',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    user = RoleFactory()
    super_admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(user)
    client.cookies[COOKIE_SESSION_MODULE] = signer_session_module(user.pk, module.code)

    # 1. Plafond de concurrence : avec 1 slot max et sans attente, une 2e requête pendant un flux ouvert renvoie 503 + Retry-After
    monkeypatch.setenv('CICADA_MODULE_MAX_CONCURRENT_REQUESTS', '1')
    monkeypatch.setenv('CICADA_MODULE_PROXY_SLOT_WAIT_S', '0')
    cache.clear()

    def _faux_upstream(*args, **kwargs):
        up = MagicMock()
        up.status_code = 200
        up.headers = {'Content-Type': 'text/plain'}
        up.iter_content.return_value = iter([b'chunk1', b'chunk2'])
        return up

    mock_http.side_effect = _faux_upstream

    r1 = client.get('/api/modules/proxy/demo_limits/ping')
    assert r1.status_code == 200
    # Avant consommation de r1, le slot unique est occupé -> 503
    r2 = client.get('/api/modules/proxy/demo_limits/ping')
    assert r2.status_code == 503
    assert r2['Retry-After'] == '2'

    # Consommation complète de r1 : le slot est immédiatement libéré
    assert b''.join(r1.streaming_content) == b'chunk1chunk2'
    r3 = client.get('/api/modules/proxy/demo_limits/ping')
    assert r3.status_code == 200
    assert b''.join(r3.streaming_content) == b'chunk1chunk2'

    # Fermeture anticipée de l'itérateur sans itérer : libère aussi le slot et ferme upstream
    from apps.core.views_modules_docker import _FluxProxyUpstream
    libere = []
    up_early = MagicMock()
    up_early.iter_content.return_value = [b'x']
    flux = _FluxProxyUpstream(up_early, on_close=lambda: libere.append(True))
    flux.close()
    flux.close()  # idempotent
    assert libere == [True]
    up_early.close.assert_called_once()

    # 2. Durée maximale de flux dépassée : interruption propre + libération du slot
    def _flux_lent(*args, **kwargs):
        up = MagicMock()
        up.status_code = 200
        up.headers = {'Content-Type': 'text/plain'}
        up.iter_content.return_value = iter([b'a', b'b', b'c'])
        return up

    mock_http.side_effect = _flux_lent
    temps = iter([100.0, 100.5, 200.0])  # deadline=160 -> 1er morceau OK, 2e coupe
    with patch('apps.core.views_modules_docker._monotonic', side_effect=temps):
        r_slow = client.get('/api/modules/proxy/demo_limits/slow')
        assert r_slow.status_code == 200
        assert b''.join(r_slow.streaming_content) == b'a'
    # Le slot a bien été libéré après coupure
    r_after = client.get('/api/modules/proxy/demo_limits/ping')
    assert r_after.status_code == 200
    _ = b''.join(r_after.streaming_content)

    # 3. Surveillance du stockage (endpoint super_admin + tâche Celery + blocage écritures 507)
    monkeypatch.setenv('CICADA_MODULE_MAX_STORAGE_MB', '100')
    monkeypatch.setenv('CICADA_MODULE_STORAGE_WARN_MB', '50')
    assert client.get(f'/api/modules/{module.id}/storage/').status_code == 403

    admin_client = APIClient()
    admin_client.force_authenticate(super_admin)
    with patch('apps.core.docker_modules.taille_schema_module_pg', return_value=60 * 1024 * 1024), \
         patch('apps.core.docker_modules.taille_volume_module', return_value=50 * 1024 * 1024):
        st_resp = admin_client.get(f'/api/modules/{module.id}/storage/')
        assert st_resp.status_code == 200
        assert st_resp.data['total_size_mb'] == 110.0
        assert st_resp.data['quota_exceeded'] is True

        rapport = surveiller_stockage_modules()
        assert rapport['quota_exceeded'] >= 1

    # En quota dépassé : POST bloqué en 507, mais GET et DELETE restent autorisés
    r_post = client.post(
        '/api/modules/proxy/demo_limits/api/items',
        {'x': 1},
        format='json',
        HTTP_ORIGIN='http://testserver',
    )
    assert r_post.status_code == 507
    r_del = client.delete(
        '/api/modules/proxy/demo_limits/api/items/1',
        HTTP_ORIGIN='http://testserver',
    )
    assert r_del.status_code == 200
    _ = b''.join(r_del.streaming_content)


def test_agent_volume_usage_et_relais_bdd_externe():
    import importlib.util
    from pathlib import Path

    agent_path = Path(__file__).resolve().parents[4] / 'docker' / 'module-agent' / 'cicada_module_agent.py'
    if not agent_path.exists():
        pytest.skip('Exécuté dans le conteneur backend sans montage de docker/module-agent/')
    spec = importlib.util.spec_from_file_location('cicada_module_agent_test_ext', agent_path)
    agent = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(agent)

    # 1. Mesure de volume limitée au préfixe cicada_mod_data_*
    with pytest.raises(agent.AgentError) as exc:
        agent.handle_volume_usage('postgres_data')
    assert exc.value.status_code == 403

    with patch.object(
        agent,
        'docker_json',
        return_value=(200, {'Volumes': [{'Name': 'cicada_mod_data_demo', 'UsageData': {'Size': 123456}}]}),
    ):
        res = agent.handle_volume_usage('cicada_mod_data_demo')
        assert res['exists'] is True
        assert res['size_bytes'] == 123456

    # 2. Avec BDD externe + conteneur `module-db-relay`, le réseau reste strictement `Internal=True`
    appels_create = []
    appels_connect = []

    def _faux_trouver(service, candidats):
        if service == 'web':
            return 'cid_web'
        if service == 'db':
            return None
        if service == 'module-db-relay':
            return 'cid_relay'
        return None

    def _faux_docker_json(method, path, body=None, timeout=10):
        if method == 'GET' and path.startswith('/networks/'):
            return 404, {}
        if method == 'GET' and path == '/networks':
            return 200, []
        if method == 'POST' and path == '/networks/create':
            appels_create.append(body)
            return 201, {'Id': 'net_1'}
        if method == 'POST' and path.endswith('/connect'):
            appels_connect.append(body)
            return 200, {}
        return 200, {}

    with patch.object(agent, 'trouver_conteneur_noyau', side_effect=_faux_trouver), \
         patch.object(agent, 'docker_json', side_effect=_faux_docker_json):
        net_name, is_internal = agent.preparer_reseau_module('ext_demo', needs_db=True)
        assert net_name == 'cicada_mod_net_ext_demo'
        assert is_internal is True
        assert appels_create and appels_create[0]['Internal'] is True
        assert any(c['Container'] == 'cid_relay' and c['EndpointConfig']['Aliases'] == ['db'] for c in appels_connect)


def test_script_verifier_module_controles_statiques():
    import importlib.util
    import sys
    from pathlib import Path

    script_path = Path(__file__).resolve().parents[4] / 'scripts' / 'verifier-module.py'
    if not script_path.exists():
        pytest.skip('Exécuté dans le conteneur backend sans montage de scripts/')
    spec = importlib.util.spec_from_file_location('verifier_module_test', script_path)
    verifier = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = verifier
    spec.loader.exec_module(verifier)

    # Image conforme
    checks_ok, meta_ok = verifier.inspecter_metadonnees_statiques({
        'Config': {
            'User': 'moduleuser',
            'Healthcheck': {'Test': ['CMD', 'true']},
            'Env': ['PORT=8080'],
            'Labels': {
                'org.cicada.module.code': 'mon_mod',
                'org.cicada.module.name': 'Mon module',
                'org.cicada.module.description': 'Desc',
                'org.cicada.module.version': '1.0.0',
                'org.cicada.module.port': '8080',
                'org.cicada.module.access_mode': 'module',
            },
        }
    })
    assert all(c.status == 'OK' for c in checks_ok)
    assert meta_ok['code'] == 'mon_mod'
    assert meta_ok['access_mode'] == 'module'

    # Image root + secret en dur + access_mode invalide
    checks_bad, _ = verifier.inspecter_metadonnees_statiques({
        'Config': {
            'User': '0',
            'Env': ['MY_API_KEY=secret123'],
            'Labels': {
                'org.cicada.module.code': 'bad_mod',
                'org.cicada.module.access_mode': 'invalid',
            },
        }
    })
    by_id = {c.id: c.status for c in checks_bad}
    assert by_id['security.non_root'] == 'FAIL'
    assert by_id['oci.access_mode'] == 'FAIL'
    assert by_id['security.hardcoded_secrets'] == 'WARN'

    # Détection CDN externe bloqué par CSP
    assert verifier.detecter_assets_externes_non_autorises(
        '<script src="https://cdn.evil.example/a.js"></script>'
        '<link href="https://fonts.googleapis.com/css2?family=Nunito" rel="stylesheet">'
    ) == ['https://cdn.evil.example/a.js']


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_proxy_upload_aligne_sur_taille_max_instance(monkeypatch):
    from apps.core.models import SiteConfiguration
    from apps.core.views_modules_docker import (
        COOKIE_SESSION_MODULE,
        HEADER_BRIDGE_TOKEN,
        HEADER_MAX_UPLOAD_MB,
        _taille_max_upload_proxy_mo,
        signer_jeton_bridge_ro,
        signer_session_module,
    )

    monkeypatch.delenv('CICADA_MODULE_MAX_UPLOAD_MB', raising=False)
    config = SiteConfiguration.get_instance()
    config.taille_max_document_mo = 20
    config.save()
    assert _taille_max_upload_proxy_mo() == 20

    user = RoleFactory()
    module = Module.objects.create(
        code='demo_upload',
        name='Module upload',
        route='/modules/demo_upload',
        requires_access=False,
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_LOCAL,
        image_ref='cicada-module-upload:0.1.0',
        container_name='cicada_mod_demo_upload',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )

    client = APIClient()
    client.cookies[COOKIE_SESSION_MODULE] = signer_session_module(user.pk, 'demo_upload')

    entetes_recus = []
    tailles_recues = []

    def _faux_request(method, url, headers=None, data=None, timeout=None, allow_redirects=False, stream=True):
        entetes_recus.append(dict(headers or {}))
        if data is None:
            tailles_recues.append(0)
        elif isinstance(data, (bytes, bytearray)):
            tailles_recues.append(len(data))
        else:
            tailles_recues.append(len(data.read()))
        fake = MagicMock()
        fake.status_code = 200
        fake.headers = {'Content-Type': 'application/json'}
        fake.iter_content.return_value = [b'{"ok":true}']
        fake.close = MagicMock()
        return fake

    mo = 1024 * 1024
    with patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://172.18.0.51:8080'), \
         patch('apps.core.views_modules_docker._PROXY_SESSION.request', side_effect=_faux_request):
        # 1. Limite d'instance abaissée à 1 Mo : 1 Mo + 1 refusé en 413, 1 Mo accepté
        config.taille_max_document_mo = 1
        config.save()

        r_trop_gros = client.post(
            '/api/modules/proxy/demo_upload/api/upload',
            data=b'x' * (mo + 1),
            content_type='application/octet-stream',
            HTTP_ORIGIN='http://testserver',
        )
        assert r_trop_gros.status_code == 413
        assert '1 Mo' in str(r_trop_gros.data['detail'])

        r_ok_1mo = client.post(
            '/api/modules/proxy/demo_upload/api/upload',
            data=b'x' * mo,
            content_type='application/octet-stream',
            HTTP_ORIGIN='http://testserver',
        )
        assert r_ok_1mo.status_code == 200
        _ = b''.join(r_ok_1mo.streaming_content)
        assert entetes_recus[-1][HEADER_MAX_UPLOAD_MB] == '1'
        assert tailles_recues[-1] == mo

        # 2. Limite d'instance relevée à 5 Mo : 3 Mo passe sans heurter
        #    DATA_UPLOAD_MAX_MEMORY_SIZE (2,5 Mo par défaut dans Django)
        config.taille_max_document_mo = 5
        config.save()

        r_ok_3mo = client.post(
            '/api/modules/proxy/demo_upload/api/upload',
            data=b'y' * (3 * mo),
            content_type='application/octet-stream',
            HTTP_ORIGIN='http://testserver',
        )
        assert r_ok_3mo.status_code == 200
        _ = b''.join(r_ok_3mo.streaming_content)
        assert entetes_recus[-1][HEADER_MAX_UPLOAD_MB] == '5'
        assert tailles_recues[-1] == 3 * mo

    # 3. Le pont lecture seule expose la limite active sur /api/modules/bridge/me/
    token = signer_jeton_bridge_ro(user.pk, 'demo_upload')
    r_me = client.get('/api/modules/bridge/me/', **{f'HTTP_{HEADER_BRIDGE_TOKEN.upper().replace("-", "_")}': token})
    assert r_me.status_code == 200
    assert r_me.data['max_upload_mb'] == 5

    # 4. Surcharge explicite par variable d'environnement toujours honorée
    monkeypatch.setenv('CICADA_MODULE_MAX_UPLOAD_MB', '2')
    assert _taille_max_upload_proxy_mo() == 2


@patch('apps.core.views.demarrer_conteneur', return_value=('cicada_mod_zonages_reglementaires', 'running'))
@patch('apps.core.views.telecharger_image')
def test_installation_un_clic_ghcr_depuis_labels_oci_et_doublon(mock_pull, mock_start):
    """Installation 1-clic depuis le catalogue GHCR : métadonnées lues sur les labels OCI."""
    mock_pull.return_value = {
        'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
        'has_cicada_labels': True,
        'code': 'zonages_reglementaires',
        'name': 'Zonages réglementaires',
        'description': 'Standard ZPF',
        'version': '0.3.0',
        'icon': 'fi-rr-layers',
        'color': 'primary',
        'port': 8080,
        'requires_access': True,
        'access_mode': 'resource',
        'database': 'postgres',
        'storage': 'volume',
        'memory_mb': 512,
        'cpus': 1.0,
    }
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    resp = client.post(
        '/api/modules/install-docker/',
        {
            'image_source': 'ghcr',
            'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
            'auto_start': True,
        },
        format='json',
    )
    assert resp.status_code == 201
    assert resp.data['code'] == 'zonages_reglementaires'
    assert resp.data['name'] == 'Zonages réglementaires'
    assert resp.data['icon'] == 'fi-rr-layers'
    assert resp.data['requires_access'] is True
    assert resp.data['access_mode'] == 'resource'
    assert resp.data['module_version'] == '0.3.0'
    assert resp.data['image_source'] == 'ghcr'
    assert resp.data['container_status'] == 'running'
    mock_start.assert_called_once()

    # Une seconde installation du même module est refusée proprement en 400
    resp_dup = client.post(
        '/api/modules/install-docker/',
        {
            'image_source': 'ghcr',
            'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
            'auto_start': True,
        },
        format='json',
    )
    assert resp_dup.status_code == 400
    assert 'code' in resp_dup.data


def test_catalogue_modules_filtrage_cache_maj_et_desactivation(monkeypatch):
    """GET /api/modules/catalog/ filtre sur la liste blanche, met en cache et détecte les MAJ."""
    from django.core.cache import cache
    import requests as req_mod

    cache.clear()
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    # Module déjà installé en v0.2.0 pour vérifier `update_available` face à v0.3.0
    mod_existant = Module.objects.create(
        code='zonages_reglementaires',
        name='Zonages réglementaires',
        icon='fi-rr-layers',
        color='primary',
        route='/modules/zonages_reglementaires',
        requires_access=True,
        access_mode='resource',
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_GHCR,
        image_ref='ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.2.0',
        container_name='cicada_mod_zonages_reglementaires',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
        module_version='0.2.0',
    )

    faux_catalogue = {
        'schema_version': 1,
        'generated_at': '2026-12-21T10:00:00Z',
        'categories': [{'id': 'reglementation', 'label': 'Réglementation'}],
        'modules': [
            {
                'code': 'zonages_reglementaires',
                'name': 'Zonages réglementaires',
                'description': 'Module ZPF',
                'version': '0.3.0',
                'official': True,
                'category': 'reglementation',
                'category_label': 'Réglementation',
                'maintainer': 'RNF-SI',
                'license': 'GPL-3.0',
                'min_cicada_version': '0.1.0',
                'highlights': ['Point 1'],
                'repository_url': 'https://github.com/RNF-SI/cicada-module-zonage-reglementaire',
                'release_url': 'https://github.com/RNF-SI/cicada-module-zonage-reglementaire/releases/tag/v0.3.0',
                'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
                'ui': {'icon': 'fi-rr-layers', 'color': 'primary'},
                'runtime': {
                    'port': 8080,
                    'requires_access': True,
                    'access_mode': 'resource',
                    'database': 'postgres',
                    'storage': 'volume',
                    'memory': '512M',
                    'cpus': '1.0',
                },
            },
            {
                # Organisation externe valide -> affichée avec registry_trusted=False (tant que non verrouillé)
                'code': 'module_externe_partenaire',
                'name': 'Module Partenaire',
                'version': '1.0.0',
                'image_ref': 'ghcr.io/autre-org/module-partenaire:1.0.0',
            },
            {
                # Entrée dangereuse (IP privée / sans organisation publique) -> rejetée silencieusement
                'code': 'module_ip_interne',
                'name': 'Module IP',
                'version': '1.0.0',
                'image_ref': '192.168.1.10/interne/mod:1.0.0',
            },
        ],
    }

    class FakeResp:
        status_code = 200

        def json(self):
            return faux_catalogue

    with patch('apps.core.docker_modules.requests.get', return_value=FakeResp()) as mock_get:
        r1 = client.get('/api/modules/catalog/')
        assert r1.status_code == 200
        assert r1.data['enabled'] is True
        assert len(r1.data['modules']) == 2
        item = r1.data['modules'][0]
        assert item['code'] == 'zonages_reglementaires'
        assert item['registry_trusted'] is True
        assert item['installed'] is True
        assert item['installed_module_id'] == mod_existant.id
        assert item['installed_version'] == '0.2.0'
        assert item['update_available'] is True

        externe = r1.data['modules'][1]
        assert externe['code'] == 'module_externe_partenaire'
        assert externe['registry_prefix'] == 'ghcr.io/autre-org/'
        assert externe['registry_trusted'] is False
        assert mock_get.call_count == 1

        # Second appel servi depuis le cache sans requête HTTP
        r2 = client.get('/api/modules/catalog/')
        assert r2.status_code == 200
        assert mock_get.call_count == 1

        # `?refresh=1` force le rechargement distant
        r3 = client.get('/api/modules/catalog/?refresh=1')
        assert r3.status_code == 200
        assert mock_get.call_count == 2

    # Erreur réseau -> 503 propre (après vidage du cache)
    cache.clear()
    with patch(
        'apps.core.docker_modules.requests.get',
        side_effect=req_mod.ConnectionError('DNS error'),
    ):
        r_err = client.get('/api/modules/catalog/')
        assert r_err.status_code == 503

    # Catalogue explicitement désactivé sur une instance hors-ligne
    monkeypatch.setenv('CICADA_MODULE_CATALOG_URL', 'none')
    r_off = client.get('/api/modules/catalog/')
    assert r_off.status_code == 200
    assert r_off.data['enabled'] is False
    assert r_off.data['modules'] == []


def test_agent_pull_image_detecte_erreurs_ndjson():
    """L'agent Docker remonte 403/404 même si Docker /images/create répond HTTP 200 avec erreur NDJSON."""
    import importlib.util
    from pathlib import Path

    agent_path = Path(__file__).resolve().parents[4] / 'docker' / 'module-agent' / 'cicada_module_agent.py'
    spec = importlib.util.spec_from_file_location('cicada_module_agent_pull_test', agent_path)
    agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agent)
    agent.ALLOWED_REGISTRIES = ('ghcr.io/rnf-si/',)

    flux_prive = (
        b'{"status":"Pulling from rnf-si/mod"}\n'
        b'{"errorDetail":{"message":"unauthorized: authentication required"},"error":"unauthorized: authentication required"}\n'
    )
    with patch.object(agent, 'docker_request', return_value=(200, flux_prive)):
        with pytest.raises(agent.AgentError) as exc_403:
            agent.handle_pull_image('ghcr.io/rnf-si/mod:0.1.0')
        assert exc_403.value.status_code == 403

    flux_absent = b'{"error":"manifest for ghcr.io/rnf-si/mod:9.9.9 not found: manifest unknown"}\n'
    with patch.object(agent, 'docker_request', return_value=(200, flux_absent)):
        with pytest.raises(agent.AgentError) as exc_404:
            agent.handle_pull_image('ghcr.io/rnf-si/mod:9.9.9')
        assert exc_404.value.status_code == 404

    flux_ok = b'{"status":"Pulling from rnf-si/mod"}\n{"status":"Status: Downloaded newer image"}\n'
    with (
        patch.object(agent, 'docker_request', return_value=(200, flux_ok)),
        patch.object(agent, 'handle_inspect_image', return_value={'image_ref': 'ghcr.io/rnf-si/mod:0.3.0', 'labels': {}}),
    ):
        res = agent.handle_pull_image('ghcr.io/rnf-si/mod:0.3.0')
        assert res['image_ref'] == 'ghcr.io/rnf-si/mod:0.3.0'


@patch('apps.core.views.supprimer_conteneur')
@patch('apps.core.views.desactiver_role_module_pg')
@patch('apps.core.views.supprimer_schema_module_pg')
def test_desinstallation_conserve_ou_supprime_base_postgresql_selon_option(
    mock_drop_pg,
    mock_lock_pg,
    mock_rm_container,
):
    """Par défaut la BDD du module est conservée ; `?drop_database=true` supprime schéma et rôle PG."""
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    mod_keep = Module.objects.create(
        code='mod_keep_db',
        name='Module Keep DB',
        icon='fi-rr-box',
        color='primary',
        route='/modules/mod_keep_db',
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_GHCR,
        image_ref='ghcr.io/rnf-si/mod-keep:0.1.0',
        container_name='cicada_mod_mod_keep_db',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    r_keep = client.delete(f'/api/modules/{mod_keep.id}/uninstall/')
    assert r_keep.status_code == 204
    mock_lock_pg.assert_called_once_with('mod_keep_db')
    mock_drop_pg.assert_not_called()

    mod_drop = Module.objects.create(
        code='mod_drop_db',
        name='Module Drop DB',
        icon='fi-rr-box',
        color='primary',
        route='/modules/mod_drop_db',
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_GHCR,
        image_ref='ghcr.io/rnf-si/mod-drop:0.1.0',
        container_name='cicada_mod_mod_drop_db',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
    )
    r_drop = client.delete(f'/api/modules/{mod_drop.id}/uninstall/?drop_database=true')
    assert r_drop.status_code == 204
    mock_drop_pg.assert_called_once_with('mod_drop_db')
    assert mock_rm_container.call_count == 2


def test_gestion_organisations_autorisees_ui_et_garde_fous_agent(monkeypatch):
    """Ajout/retrait d'organisations depuis l'UI + rejet strict des jokers, registres racines et IP."""
    import importlib.util
    from pathlib import Path

    user = RoleFactory()
    user_client = APIClient()
    user_client.force_authenticate(user)
    assert user_client.get('/api/modules/allowed-registries/').status_code == 403

    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    # 1. Ajout par simple nom d'orga GitHub et URL github.com
    r_add1 = client.post('/api/modules/allowed-registries/', {'registry': 'reseau-cen'}, format='json')
    assert r_add1.status_code == 200
    assert 'ghcr.io/reseau-cen/' in r_add1.data['extra_registries']

    r_add2 = client.post('/api/modules/allowed-registries/', {'registry': 'https://github.com/ofb-biodiv'}, format='json')
    assert r_add2.status_code == 200
    assert 'ghcr.io/ofb-biodiv/' in r_add2.data['extra_registries']

    # 2. Rejet des saisies dangereuses (joker, registre racine, library, localhost, IP privées)
    for dangereux in (
        '*',
        'ghcr.io/*',
        'ghcr.io',
        'ghcr.io/',
        'docker.io/',
        'docker.io/library/',
        'localhost/org',
        '127.0.0.1/org',
        '192.168.1.50/org',
        '169.254.169.254/org',
        'host.docker.internal/org',
    ):
        r_bad = client.post('/api/modules/allowed-registries/', {'registry': dangereux}, format='json')
        assert r_bad.status_code == 400, dangereux

    # 3. Impossible de supprimer le socle système ghcr.io/rnf-si/
    r_sys = client.delete('/api/modules/allowed-registries/?registry=ghcr.io/rnf-si/')
    assert r_sys.status_code == 400

    # 4. Suppression d'une organisation ajoutée
    r_del = client.delete('/api/modules/allowed-registries/?registry=reseau-cen')
    assert r_del.status_code == 200
    assert 'ghcr.io/reseau-cen/' not in r_del.data['extra_registries']

    # 5. Verrouillage serveur CICADA_LOCK_MODULE_REGISTRIES=true
    monkeypatch.setenv('CICADA_LOCK_MODULE_REGISTRIES', 'true')
    assert client.post('/api/modules/allowed-registries/', {'registry': 'reseau-cen'}, format='json').status_code == 403
    assert client.get('/api/modules/allowed-registries/').data['extra_registries'] == []

    # 6. Validation indépendante côté cicada-module-agent
    agent_path = Path(__file__).resolve().parents[4] / 'docker' / 'module-agent' / 'cicada_module_agent.py'
    spec = importlib.util.spec_from_file_location('cicada_module_agent_reg_test', agent_path)
    agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agent)
    agent.ALLOWED_REGISTRIES = ('ghcr.io/rnf-si/',)
    agent.LOCK_REGISTRIES = False

    assert agent.valider_image_ref(
        'ghcr.io/reseau-cen/mod:1.0',
        require_allowlist=True,
        extra_registries=['ghcr.io/reseau-cen/'],
    ) == 'ghcr.io/reseau-cen/mod:1.0'

    # Même si cicada_web passait un préfixe interdit, l'agent le rejette
    with pytest.raises(agent.AgentError) as exc_agent:
        agent.valider_image_ref(
            'docker.io/library/ubuntu:latest',
            require_allowlist=True,
            extra_registries=['docker.io/', 'docker.io/library/', '*', '127.0.0.1/x/'],
        )
    assert exc_agent.value.status_code == 403

    agent.LOCK_REGISTRIES = True
    with pytest.raises(agent.AgentError):
        agent.valider_image_ref(
            'ghcr.io/reseau-cen/mod:1.0',
            require_allowlist=True,
            extra_registries=['ghcr.io/reseau-cen/'],
        )


def test_suppression_image_locale_api_et_agent():
    """GET/DELETE /api/modules/local-images/ marque in_use et supprime uniquement les images inutilisées."""
    import importlib.util
    from pathlib import Path

    admin = SuperAdminFactory()
    user = RoleFactory()
    client = APIClient()
    client.force_authenticate(user)
    assert client.delete('/api/modules/local-images/?image_ref=ghcr.io/rnf-si/mod:0.3.0').status_code == 403

    client.force_authenticate(admin)
    mod_actif = Module.objects.create(
        code='zonages_reglementaires',
        name='Zonages réglementaires',
        icon='fi-rr-layers',
        color='primary',
        route='/modules/zonages_reglementaires',
        is_active=True,
        module_type=Module.MODULE_TYPE_DOCKER,
        image_source=Module.IMAGE_SOURCE_GHCR,
        image_ref='ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
        container_name='cicada_mod_zonages_reglementaires',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
        module_version='0.3.2',
    )

    fausses_images = [
        {
            'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
            'has_cicada_labels': True,
            'code': 'zonages_reglementaires',
            'name': 'Zonages réglementaires',
            'description': 'ZPF',
            'version': '0.3.2',
            'icon': 'fi-rr-layers',
            'color': 'primary',
            'port': 8080,
            'requires_access': True,
            'size_mb': 142.5,
        },
        {
            'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
            'has_cicada_labels': True,
            'code': 'zonages_reglementaires',
            'name': 'Zonages réglementaires',
            'description': 'ZPF',
            'version': '0.3.0',
            'icon': 'fi-rr-layers',
            'color': 'primary',
            'port': 8080,
            'requires_access': True,
            'size_mb': 138.0,
        },
    ]

    with patch('apps.core.views.lister_images_locales', return_value=fausses_images):
        r_list = client.get('/api/modules/local-images/')
        assert r_list.status_code == 200
        assert len(r_list.data) == 2
        assert r_list.data[0]['in_use'] is True
        assert r_list.data[0]['installed_module_id'] == mod_actif.id
        assert r_list.data[1]['in_use'] is False
        assert r_list.data[1]['installed_module_id'] is None

    # Paramètre manquant -> 400
    assert client.delete('/api/modules/local-images/').status_code == 400

    # Image actuellement utilisée par le module -> 409 Conflict
    r_in_use = client.delete(
        '/api/modules/local-images/?image_ref=ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2'
    )
    assert r_in_use.status_code == 409

    # Image ancienne non utilisée -> 204 No Content
    with patch('apps.core.views.supprimer_image_locale') as mock_del:
        r_ok = client.delete(
            '/api/modules/local-images/?image_ref=ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0'
        )
        assert r_ok.status_code == 204
        mock_del.assert_called_once_with('ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0')

    # Garde-fous côté docker_modules.supprimer_image_locale (mode socket directe)
    from apps.core.docker_modules import DockerModuleError, supprimer_image_locale

    with (
        patch('apps.core.docker_modules._utilise_agent', return_value=False),
        patch('apps.core.docker_modules._docker_json', return_value=(200, {'Config': {'Labels': {}}})),
    ):
        with pytest.raises(DockerModuleError) as exc_sock_403:
            supprimer_image_locale('postgres:16')
        assert exc_sock_403.value.status_code == 403

    with (
        patch('apps.core.docker_modules._utilise_agent', return_value=False),
        patch(
            'apps.core.docker_modules._docker_json',
            side_effect=[
                (200, {'Config': {'Labels': {'org.cicada.module.code': 'zonages_reglementaires'}}}),
                (409, {'message': 'conflict: image is being used by running container'}),
            ],
        ),
    ):
        with pytest.raises(DockerModuleError) as exc_sock_409:
            supprimer_image_locale('ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0')
        assert exc_sock_409.value.status_code == 409

    # Mode agent : relaye POST /v1/images/delete
    with (
        patch('apps.core.docker_modules._utilise_agent', return_value=True),
        patch('apps.core.docker_modules._agent_request', return_value=(200, {'deleted': 'ghcr.io/rnf-si/mod:0.3.0'})) as mock_agent_req,
    ):
        supprimer_image_locale('ghcr.io/rnf-si/mod:0.3.0')
        mock_agent_req.assert_called_once_with(
            'POST',
            '/v1/images/delete',
            body={'image_ref': 'ghcr.io/rnf-si/mod:0.3.0'},
            timeout=15,
        )

    # Garde-fous côté cicada-module-agent (lorsque le dépôt complet est monté, ex. CI)
    agent_path = Path(__file__).resolve().parents[4] / 'docker' / 'module-agent' / 'cicada_module_agent.py'
    if agent_path.is_file():
        spec = importlib.util.spec_from_file_location('cicada_module_agent_del_test', agent_path)
        agent = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(agent)

        # Image sans label org.cicada.module.code (ex. postgres) -> 403
        with patch.object(agent, 'docker_json', return_value=(200, {'Config': {'Labels': {}}})):
            with pytest.raises(agent.AgentError) as exc_403:
                agent.handle_delete_image('postgres:16')
            assert exc_403.value.status_code == 403

        # Image utilisée par un conteneur -> 409
        with patch.object(
            agent,
            'docker_json',
            side_effect=[
                (200, {'Config': {'Labels': {'org.cicada.module.code': 'zonages_reglementaires'}}}),
                (409, {'message': 'conflict: image is being used by running container'}),
            ],
        ):
            with pytest.raises(agent.AgentError) as exc_409:
                agent.handle_delete_image('ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0')
            assert exc_409.value.status_code == 409

        # Image CICADA libre -> 200
        with patch.object(
            agent,
            'docker_json',
            side_effect=[
                (200, {'Config': {'Labels': {'org.cicada.module.code': 'zonages_reglementaires'}}}),
                (200, [{'Untagged': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0'}]),
            ],
        ):
            res = agent.handle_delete_image('ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0')
            assert res == {'deleted': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0'}


def test_catalogue_modules_expose_et_filtre_releases():
    """GET /api/modules/catalog/ expose les versions publiées en rejetant celles hors organisation du module."""
    from django.core.cache import cache

    cache.clear()
    admin = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(admin)

    faux_catalogue = {
        'schema_version': 1,
        'generated_at': '2026-12-21T10:00:00Z',
        'categories': [{'id': 'reglementation', 'label': 'Réglementation'}],
        'modules': [
            {
                'code': 'zonages_reglementaires',
                'name': 'Zonages réglementaires',
                'version': '0.3.2',
                'official': True,
                'category': 'reglementation',
                'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
                'releases': [
                    {
                        'version': '0.3.2',
                        'tag': 'v0.3.2',
                        'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.2',
                        'release_url': 'https://github.com/RNF-SI/cicada-module-zonage-reglementaire/releases/tag/v0.3.2',
                    },
                    {
                        'version': '0.3.0',
                        'tag': 'v0.3.0',
                        'image_ref': 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0',
                    },
                    {
                        # Tentative d'injection d'une autre organisation -> filtrée
                        'version': '0.3.1',
                        'tag': 'v0.3.1',
                        'image_ref': 'ghcr.io/evil-org/cicada-module-zonage-reglementaire:0.3.1',
                    },
                ],
            },
        ],
    }

    class FakeResp:
        status_code = 200

        def json(self):
            return faux_catalogue

    with patch('apps.core.docker_modules.requests.get', return_value=FakeResp()):
        resp = client.get('/api/modules/catalog/')
        assert resp.status_code == 200
        mod = resp.data['modules'][0]
        assert [r['version'] for r in mod['releases']] == ['0.3.2', '0.3.0']
        assert mod['releases'][1]['image_ref'] == 'ghcr.io/rnf-si/cicada-module-zonage-reglementaire:0.3.0'
