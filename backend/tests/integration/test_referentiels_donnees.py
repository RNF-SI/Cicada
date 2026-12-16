"""
#778 — page « Référentiels de données » : version en service et téléchargement
CSV de Gestref (types d'action), PressRef, TaxRef et HabRef.
"""
import csv
import io
from unittest.mock import MagicMock, patch

import pytest

from apps.core.models import Module, Nomenclature, TypeNomenclature
from apps.taxonomy.models import Taxref, TMetaTaxref
from tests.factories.users import RoleFactory, SuperAdminFactory


@pytest.fixture
def donnees(db):
    TMetaTaxref.objects.create(referential_name='TAXREF', version='18')
    for mnemo, code, label in (('TYPE_ACTION', 'IP1', 'Restauration'), ('TYPE_PRESSION', '1.1', 'Perte')):
        t, _ = TypeNomenclature.objects.get_or_create(mnemonique=mnemo, defaults={'label': mnemo})
        Nomenclature.objects.update_or_create(id_type=t, cd_nomenclature=code,
                                              defaults={'label': label, 'actif': True})
    Taxref.objects.create(cd_nom=4001, cd_ref=4001, nom_complet='Bufo bufo (Linnaeus, 1758)',
                          lb_nom='Bufo bufo', nom_vern='Crapaud commun')


def _csv(response):
    contenu = b''.join(response.streaming_content).decode('utf-8-sig')
    return list(csv.reader(io.StringIO(contenu), delimiter=';'))


@pytest.mark.django_db
def test_liste_et_telechargements(api_client, donnees):
    api_client.force_authenticate(user=RoleFactory())
    r = api_client.get('/api/plans/referentiels/donnees/')
    assert r.status_code == 200
    par_code = {x['code']: x for x in r.data['referentiels']}
    assert set(par_code) == {'TYPE_ACTION', 'PRESSREF', 'TAXREF', 'HABREF'}
    assert par_code['TAXREF']['version']['libelle'] == 'TaxRef v18'
    assert par_code['TYPE_ACTION']['version']['code'] == 'EDEN62'
    assert par_code['TAXREF']['source_url'].startswith('https://inpn.mnhn.fr')

    lignes = _csv(api_client.get('/api/plans/referentiels/donnees/TYPE_ACTION/csv/'))
    assert lignes[0][:2] == ['code', 'libelle'] and ['IP1', 'Restauration'] == lignes[1][:2]
    lignes = _csv(api_client.get('/api/plans/referentiels/donnees/TAXREF/csv/'))
    assert lignes[1][:3] == ['4001', '4001', 'Bufo bufo (Linnaeus, 1758)']
    r = api_client.get('/api/plans/referentiels/donnees/TAXREF/csv/')
    assert 'taxref_v18' in r['Content-Disposition'].lower()


@pytest.mark.django_db
def test_connexion_requise(api_client, donnees):
    assert api_client.get('/api/plans/referentiels/donnees/').status_code == 401


@pytest.mark.django_db
def test_referentiels_module_docker_installe_et_telechargement(api_client, donnees):
    Module.objects.create(
        code='zonages_reglementaires',
        name='Zonages réglementaires',
        route='/modules/zonages_reglementaires',
        module_type=Module.MODULE_TYPE_DOCKER,
        container_name='cicada_mod_zonages_reglementaires',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
        is_active=True,
        requires_access=True,
        access_mode=Module.ACCESS_MODE_RESOURCE,
    )
    Module.objects.create(
        code='module_arrete',
        name='Module arrêté',
        route='/modules/module_arrete',
        module_type=Module.MODULE_TYPE_DOCKER,
        container_name='cicada_mod_arrete',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_STOPPED,
        is_active=True,
    )
    Module.objects.create(
        code='module_restreint',
        name='Module restreint',
        route='/modules/module_restreint',
        module_type=Module.MODULE_TYPE_DOCKER,
        container_name='cicada_mod_restreint',
        container_port=8080,
        container_status=Module.CONTAINER_STATUS_RUNNING,
        is_active=True,
        requires_access=True,
        access_mode=Module.ACCESS_MODE_MODULE,
    )

    list_resp = MagicMock(status_code=200)
    list_resp.json.return_value = {
        'referentiels': [
            {
                'code': 'ZPF_ACTIVITES',
                'libelle': 'Activités humaines (ZPF)',
                'version': {'code': 'ZPF_ACTIVITES_V1', 'libelle': 'Standard ZPF'},
                'nombre': 420,
                'source_url': None,
            },
            {
                'code': 'INVALIDE/../XSS',
                'libelle': 'Ignoré',
            },
        ]
    }

    csv_payload = '\ufeffcode;libelle\r\nA;Activités agricoles\r\n'.encode('utf-8')
    csv_resp = MagicMock(status_code=200)
    csv_resp.headers = {'Content-Disposition': 'attachment; filename="zpf_activites_v1.csv"'}
    csv_resp.iter_content.return_value = [csv_payload]

    def fake_get(url, **kwargs):
        if url.endswith('/_cicada/referentiels/'):
            return list_resp
        if url.endswith('/_cicada/referentiels/ZPF_ACTIVITES/csv/'):
            return csv_resp
        return MagicMock(status_code=404)

    user = RoleFactory()
    api_client.force_authenticate(user=user)
    with patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://172.20.0.5:8080'), \
            patch('apps.core.views_modules_docker._PROXY_SESSION.get', side_effect=fake_get) as mock_get:
        r = api_client.get('/api/plans/referentiels/donnees/')
        assert r.status_code == 200
        mods = [x for x in r.data['referentiels'] if x.get('module')]
        assert len(mods) == 1
        assert mods[0]['code'] == 'ZPF_ACTIVITES'
        assert mods[0]['module'] == {
            'code': 'zonages_reglementaires',
            'name': 'Zonages réglementaires',
        }
        assert mods[0]['nombre'] == 420
        # Seul le module démarré accessible a été interrogé (pas l'arrêté ni le restreint)
        assert mock_get.call_count == 1
        assert mock_get.call_args.kwargs['headers']['X-Cicada-Internal-Call'] == '1'

        r_csv = api_client.get(
            '/api/plans/referentiels/donnees/modules/zonages_reglementaires/ZPF_ACTIVITES/csv/'
        )
        assert r_csv.status_code == 200
        assert 'zpf_activites_v1.csv' in r_csv['Content-Disposition']
        lignes = _csv(r_csv)
        assert lignes == [['code', 'libelle'], ['A', 'Activités agricoles']]
        csv_resp.close.assert_called_once()

        # Accès refusé sur le module restreint en mode module
        r_forb = api_client.get(
            '/api/plans/referentiels/donnees/modules/module_restreint/ZPF_ACTIVITES/csv/'
        )
        assert r_forb.status_code == 403

        # 404 sur module arrêté ou référentiel inconnu
        assert api_client.get(
            '/api/plans/referentiels/donnees/modules/module_arrete/ZPF_ACTIVITES/csv/'
        ).status_code == 404
        assert api_client.get(
            '/api/plans/referentiels/donnees/modules/zonages_reglementaires/INCONNU/csv/'
        ).status_code == 404

    # Super admin voit aussi les référentiels d'un module restreint
    api_client.force_authenticate(user=SuperAdminFactory())
    with patch('apps.core.views_modules_docker.adresse_conteneur', return_value='http://172.20.0.5:8080'), \
            patch('apps.core.views_modules_docker._PROXY_SESSION.get', side_effect=fake_get):
        r_admin = api_client.get('/api/plans/referentiels/donnees/')
        assert r_admin.status_code == 200
        mod_codes = {x['module']['code'] for x in r_admin.data['referentiels'] if x.get('module')}
        assert mod_codes == {'zonages_reglementaires', 'module_restreint'}
