"""#842 — Import en masse de sites : valeurs numériques, plafond de lignes,
tâche rejouée, job bloqué, file Celery indisponible."""
import json
from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.models import BulkImportJob, Site
from apps.users.services_bulk_import import BulkSiteImportService
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db


def _site(i, **mapped):
    return {'row_index': i, 'original_properties': {}, 'geometry': None,
            'mapped_data': {'nom_site': f'Site importé 842 n° {i}', **mapped}}


def test_valeurs_numeriques_du_geojson_sans_erreur_500():
    sites = [_site(0, nom_site=12345, id_inpn=678, id_local=9)]
    resultat = BulkSiteImportService.validate_batch(sites, SuperAdminFactory())
    assert len(resultat) == 1


def test_import_de_valeurs_numeriques():
    user = SuperAdminFactory()
    BulkSiteImportService.import_sites([_site(0, nom_site=4242, id_inpn=98765)], user, [0])
    assert Site.objects.filter(nom_site='4242', id_inpn='98765').exists()


def test_fichier_au_dela_du_plafond_de_lignes():
    n = BulkSiteImportService.LIGNES_MAX + 1
    geojson = json.dumps({'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'properties': {'nom': f'S{i}'}, 'geometry': None} for i in range(n)]})
    with pytest.raises(ValueError, match='au plus'):
        BulkSiteImportService.parse_geojson(geojson)
    csv = 'nom\n' + '\n'.join(f'S{i}' for i in range(n))
    with pytest.raises(ValueError, match='au plus'):
        BulkSiteImportService.parse_csv(csv)


def test_la_tache_executee_deux_fois_ne_cree_pas_de_doublon():
    from apps.users.tasks import bulk_import_sites_task
    user = SuperAdminFactory()
    job = BulkImportJob.objects.create(user=user, status='pending', total_sites=1,
                                       import_data={'sites': [_site(0)], 'selected_indices': [0]})
    bulk_import_sites_task(job.id)
    bulk_import_sites_task(job.id)
    assert Site.objects.filter(nom_site='Site importé 842 n° 0').count() == 1
    job.refresh_from_db()
    assert job.status == 'completed' and job.processed_sites == 1


def test_un_echec_global_ne_rejoue_pas_l_import():
    from apps.users.tasks import bulk_import_sites_task
    job = BulkImportJob.objects.create(user=SuperAdminFactory(), status='pending', total_sites=1,
                                       import_data={'sites': [_site(0)], 'selected_indices': [0]})
    with mock.patch.object(BulkSiteImportService, 'import_sites', side_effect=RuntimeError('panne')):
        bulk_import_sites_task(job.id)        # ne relance pas (pas de retry)
    job.refresh_from_db()
    assert job.status == 'failed' and 'panne' in job.result_data['error']


def test_un_job_bloque_passe_en_echec():
    from apps.users.tasks import balayer_imports_bloques
    user = SuperAdminFactory()
    vieux = timezone.now() - timedelta(hours=3)
    en_cours = BulkImportJob.objects.create(user=user, status='processing', total_sites=10, processed_sites=4)
    en_attente = BulkImportJob.objects.create(user=user, status='pending', total_sites=10)
    recent = BulkImportJob.objects.create(user=user, status='processing', total_sites=10)
    BulkImportJob.objects.filter(pk__in=[en_cours.pk, en_attente.pk]).update(created_at=vieux)

    assert balayer_imports_bloques() == 2

    for job, statut in ((en_cours, 'failed'), (en_attente, 'failed'), (recent, 'processing')):
        job.refresh_from_db()
        assert job.status == statut
    assert '4' in en_cours.result_data['error']


def test_file_celery_indisponible_le_job_passe_en_echec():
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    sites = [_site(i) for i in range(51)]
    with mock.patch('apps.users.tasks.bulk_import_sites_task.delay', side_effect=ConnectionError('redis')):
        reponse = client.post('/api/users/sites/bulk_import_execute/',
                              {'sites': sites, 'selected_indices': list(range(51))}, format='json')
    assert reponse.status_code == 503, reponse.content[:300]
    assert BulkImportJob.objects.get().status == 'failed'


def test_le_balayage_est_planifie(settings):
    assert 'users.balayer_imports_bloques' in {e['task'] for e in settings.CELERY_BEAT_SCHEDULE.values()}
