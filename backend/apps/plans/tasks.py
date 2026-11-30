"""
Tâches Celery du module plans.
"""
from celery import shared_task


@shared_task(name='plans.ramasser_fichiers_orphelins')
def ramasser_fichiers_orphelins() -> dict:
    """#833 — Supprime les fichiers de documents qu'aucune ligne ne désigne
    (délai de grâce d'un jour). Planifiée chaque nuit, avant la sauvegarde."""
    from .fichiers_documents import ramasser_orphelins
    return ramasser_orphelins()
