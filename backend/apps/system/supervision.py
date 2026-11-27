"""#844 — Le worker Celery ou beat arrêté se voit sur la page d'administration.

Tant que Redis répond, ``.delay()`` réussit : un worker arrêté ne se trahissait
que par les e-mails jamais reçus, les imports figés, la publication absente
(#827 : un worker a redémarré en boucle plusieurs versions sans que personne
le voie).

Beat programme toutes les 5 minutes la tâche ``system.battement`` ; le worker
l'exécute en notant l'heure dans le dossier des journaux, partagé par le web,
le worker et beat (``/var/log/cicada``). Le web en déduit :

- le worker ne répond pas au ``ping`` → **worker** arrêté, depuis le dernier
  battement ;
- il répond, mais le dernier battement a plus de 15 minutes → **beat** arrêté
  (plus rien n'est programmé : purges, publication de nuit, relances).

Un ping manqué ne suffit pas tant que le battement est récent : un worker qui
redémarre ne doit pas inquiéter.
"""
from datetime import datetime, timedelta, timezone as tz
from pathlib import Path

from django.conf import settings
from django.utils import timezone

FICHIER_BATTEMENT = 'battement-taches'
SEUIL = timedelta(minutes=15)


def chemin_battement() -> Path:
    return Path(settings.LOG_DIR) / FICHIER_BATTEMENT


def noter_battement():
    chemin = chemin_battement()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(timezone.now().isoformat())


def dernier_battement():
    try:
        return datetime.fromtimestamp(chemin_battement().stat().st_mtime, tz=tz.utc)
    except OSError:
        return None


def worker_repond(timeout=1.0) -> bool:
    """Un worker au moins répond au ping (au plus ``timeout`` secondes)."""
    from config.celery import app
    try:
        return bool(app.control.ping(timeout=timeout))
    except Exception:  # broker injoignable : le worker non plus
        return False


def alerte_taches(maintenant=None, ping=None):
    """``None``, ou ``{code: 'worker' | 'beat', depuis, minutes}``."""
    maintenant = maintenant or timezone.now()
    battement = dernier_battement()
    age = (maintenant - battement) if battement else None
    if age is not None and age < SEUIL:
        return None
    ping = ping or worker_repond
    if not ping():
        code = 'worker'
    elif battement is None:
        return None  # démarrage : beat n'a encore rien programmé
    else:
        code = 'beat'
    return {
        'code': code,
        'depuis': battement.isoformat() if battement else None,
        'minutes': int(age.total_seconds() // 60) if age is not None else None,
    }
