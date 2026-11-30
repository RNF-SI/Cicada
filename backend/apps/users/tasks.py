"""
Tâches Celery pour l'import en masse de sites.
"""
import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)

# #842 — Au-delà, un job « en attente » ou « en cours » est tenu pour bloqué
# (worker arrêté pendant une mise à jour, file indisponible) et passe en échec.
DUREE_MAX_IMPORT = timedelta(hours=2)


@shared_task(bind=True)
def bulk_import_sites_task(self, import_job_id):
    """
    Importe des sites en masse de façon asynchrone.

    #842 — Jamais deux fois le même job : le passage « en attente » → « en
    cours » se fait en une seule écriture conditionnelle ; une exécution
    rejouée (tâche redistribuée par Celery) trouve le job déjà pris et s'arrête.
    Un échec global ne relance pas l'import (il recréerait les sites déjà
    créés, avec de nouvelles demandes de validation) : le job passe en échec
    avec ce qui a été fait. L'avancement est écrit au fil de l'import.
    """
    from .models import BulkImportJob
    from .services_bulk_import import BulkSiteImportService

    pris = BulkImportJob.objects.filter(id=import_job_id, status='pending').update(status='processing')
    if not pris:
        logger.warning("BulkImportJob %s : déjà pris ou inexistant, exécution ignorée", import_job_id)
        return
    job = BulkImportJob.objects.get(id=import_job_id)

    def progression(traites):
        BulkImportJob.objects.filter(pk=job.pk).update(processed_sites=traites)

    try:
        sites = job.import_data.get('sites', [])
        selected_indices = job.import_data.get('selected_indices', [])

        result = BulkSiteImportService.import_sites(
            sites, job.user, selected_indices, progression=progression,
        )

        job.status = 'completed'
        job.processed_sites = result['created'] + result['failed'] + result['validation_pending']
        job.created_sites = result['created']
        job.failed_sites = result['failed']
        job.validation_pending_sites = result['validation_pending']
        job.result_data = result
        job.completed_at = timezone.now()
        job.save()

        logger.info(
            f"BulkImportJob {import_job_id} completed: "
            f"{result['created']} created, {result['failed']} failed, "
            f"{result['validation_pending']} pending"
        )

    except Exception as exc:
        logger.exception("BulkImportJob %s failed", import_job_id)
        job.refresh_from_db(fields=['processed_sites'])
        job.status = 'failed'
        job.result_data = {
            'error': f"Import interrompu : {exc}. {job.processed_sites} site(s) traité(s) "
                     "avant l'interruption ; vérifiez la liste des sites avant de relancer.",
        }
        job.completed_at = timezone.now()
        job.save(update_fields=['status', 'result_data', 'completed_at'])


@shared_task(name='users.balayer_imports_bloques')
def balayer_imports_bloques() -> int:
    """#842 — Un job « en attente » ou « en cours » depuis plus de
    DUREE_MAX_IMPORT est bloqué (worker arrêté, file indisponible) : il passe
    en échec, avec ce qui a été fait. L'écran cesse d'interroger son état.
    Rend le nombre de jobs passés en échec."""
    from .models import BulkImportJob

    limite = timezone.now() - DUREE_MAX_IMPORT
    bloques = BulkImportJob.objects.filter(status__in=('pending', 'processing'), created_at__lt=limite)
    nombre = 0
    for job in bloques:
        job.status = 'failed'
        job.result_data = {
            'error': f"Import interrompu (aucune nouvelle depuis plus de {DUREE_MAX_IMPORT.seconds // 3600} h) : "
                     f"{job.processed_sites} site(s) sur {job.total_sites} traité(s). "
                     "Vérifiez la liste des sites avant de relancer.",
        }
        job.completed_at = timezone.now()
        job.save(update_fields=['status', 'result_data', 'completed_at'])
        nombre += 1
    if nombre:
        logger.warning("#842 — %s import(s) en masse bloqué(s) passé(s) en échec", nombre)
    return nombre
