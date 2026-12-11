"""
Travail lancé après la réponse HTTP, dans un fil d'exécution à part.

L'instance CICADA n'attend la réponse de l'API de suivi que quelques secondes
(`DELAI` de `apps/search/raccordement.py`). Un envoi d'e-mail fait avant de
répondre (serveur SMTP lent : jusqu'à `EMAIL_TIMEOUT` par message) la faisait
abandonner : la demande était enregistrée ici, mais l'instance, sans réponse,
jetait ses jetons et ne pouvait plus la confirmer.

Pas de file de tâches dans ce service : un fil suffit pour quelques e-mails,
et un échec y est journalisé comme il l'était avant.
"""
import logging
import threading

from django.conf import settings
from django.db import connections, transaction

logger = logging.getLogger(__name__)


def apres_reponse(fonction, *args):
    """Lance `fonction(*args)` une fois la transaction validée, sans faire attendre la réponse.

    `ENVOIS_EN_ARRIERE_PLAN = False` (tests) : appel direct, au même moment.
    """
    def executer():
        try:
            fonction(*args)
        except Exception:  # noqa: BLE001 — la réponse est partie : seul le journal peut le dire
            logger.exception("Travail après réponse en échec : %s", getattr(fonction, '__name__', fonction))

    def dans_un_fil():
        try:
            executer()
        finally:
            # Connexions ouvertes par ce fil : personne d'autre ne les fermerait.
            connections.close_all()

    def lancer():
        if getattr(settings, 'ENVOIS_EN_ARRIERE_PLAN', True):
            threading.Thread(target=dans_un_fil, name='apres-reponse', daemon=True).start()
        else:
            executer()

    transaction.on_commit(lancer)
