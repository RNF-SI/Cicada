"""Tâches de fond de l'application système."""
from celery import shared_task


@shared_task(name='system.battement')
def battement():
    """#844 — preuve de vie du worker et de beat, lue par la page
    d'administration (``supervision.alerte_taches``)."""
    from .supervision import noter_battement
    noter_battement()


@shared_task(name='system.annoncer_mise_a_jour')
def annoncer_mise_a_jour():
    """#957 — prévient les super admins d'une nouvelle version publiée, une
    fois par version (``annonce_version.annoncer``)."""
    from .annonce_version import annoncer
    return annoncer()
