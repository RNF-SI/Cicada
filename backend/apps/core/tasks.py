"""
Taches Celery pour le module core.
"""
import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(name='core.cleanup_old_error_logs')
def cleanup_old_error_logs(days: int = 90, acknowledged_days: int = 30) -> dict:
    """
    Supprime les anciens logs d'erreur.

    - Logs acquittes de plus de `acknowledged_days` jours (defaut: 30)
    - Logs non acquittes de plus de `days` jours (defaut: 90)

    Args:
        days: Nombre de jours avant suppression des logs non acquittes
        acknowledged_days: Nombre de jours avant suppression des logs acquittes

    Returns:
        dict: Statistiques de suppression
    """
    from apps.core.models import ErrorLog

    now = timezone.now()
    stats = {
        'acknowledged_deleted': 0,
        'unacknowledged_deleted': 0,
        'total_deleted': 0,
    }

    # Supprimer les logs acquittes anciens
    acknowledged_cutoff = now - timedelta(days=acknowledged_days)
    acknowledged_deleted, _ = ErrorLog.objects.filter(
        acknowledged=True,
        created_at__lt=acknowledged_cutoff
    ).delete()
    stats['acknowledged_deleted'] = acknowledged_deleted

    # Supprimer les logs non acquittes tres anciens
    unacknowledged_cutoff = now - timedelta(days=days)
    unacknowledged_deleted, _ = ErrorLog.objects.filter(
        acknowledged=False,
        created_at__lt=unacknowledged_cutoff
    ).delete()
    stats['unacknowledged_deleted'] = unacknowledged_deleted

    stats['total_deleted'] = acknowledged_deleted + unacknowledged_deleted

    if stats['total_deleted'] > 0:
        logger.info(
            f"Cleanup error logs: {stats['acknowledged_deleted']} acknowledged, "
            f"{stats['unacknowledged_deleted']} unacknowledged deleted"
        )

    return stats


@shared_task(name='core.count_error_logs')
def count_error_logs() -> dict:
    """
    Compte les logs d'erreur par niveau et statut.
    Utile pour le monitoring.

    Returns:
        dict: Statistiques des logs
    """
    from django.db.models import Count
    from apps.core.models import ErrorLog

    total = ErrorLog.objects.count()
    unacknowledged = ErrorLog.objects.filter(acknowledged=False).count()

    by_level = dict(
        ErrorLog.objects
        .values('level')
        .annotate(count=Count('id'))
        .values_list('level', 'count')
    )

    return {
        'total': total,
        'unacknowledged': unacknowledged,
        'by_level': by_level,
    }


@shared_task(name='core.surveiller_stockage_modules')
def surveiller_stockage_modules() -> dict:
    """
    Mesure périodiquement l'empreinte disque (schéma PostgreSQL + volume Docker)
    des modules externes actifs, met à jour le drapeau de quota en cache pour le
    proxy et journalise un avertissement en cas de dépassement.
    """
    from django.core.cache import cache
    from apps.core.docker_modules import mesurer_stockage_module
    from apps.core.models import Module

    apps_logger = logging.getLogger('apps')
    resultats = []
    depassements_alerte = 0
    depassements_quota = 0

    modules = Module.objects.filter(
        module_type=Module.MODULE_TYPE_DOCKER,
        is_active=True,
    )
    for module in modules:
        stats = mesurer_stockage_module(module.code)
        cache.set(
            f'cicada_mod_quota_exceeded:{module.code}',
            bool(stats['quota_exceeded']),
            timeout=4500,
        )
        if stats['quota_exceeded']:
            depassements_quota += 1
            apps_logger.warning(
                "Quota de stockage dépassé pour le module Docker « %s » : %.2f Mo >= %d Mo "
                "(PostgreSQL : %.2f Mo, volume : %s Mo) — écritures proxy bloquées.",
                module.code,
                stats['total_size_mb'],
                stats['quota_mb'],
                stats['db_size_mb'],
                stats['volume_size_mb'] if stats['volume_size_mb'] is not None else 'n/a',
            )
        elif stats['warn_exceeded']:
            depassements_alerte += 1
            apps_logger.warning(
                "Seuil d'alerte de stockage atteint pour le module Docker « %s » : %.2f Mo >= %d Mo "
                "(PostgreSQL : %.2f Mo, volume : %s Mo).",
                module.code,
                stats['total_size_mb'],
                stats['warn_mb'],
                stats['db_size_mb'],
                stats['volume_size_mb'] if stats['volume_size_mb'] is not None else 'n/a',
            )
        resultats.append(stats)

    return {
        'modules_checked': len(resultats),
        'warn_exceeded': depassements_alerte,
        'quota_exceeded': depassements_quota,
        'items': resultats,
    }
