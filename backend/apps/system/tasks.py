"""Tâches de fond de l'application système."""
from celery import shared_task


@shared_task(name='system.battement')
def battement():
    """#844 — preuve de vie du worker et de beat, lue par la page
    d'administration (``supervision.alerte_taches``)."""
    from .supervision import noter_battement
    noter_battement()
