"""
#886 — Supervision des instances par le heartbeat.

L'instance signale elle-même un worker Celery ou beat arrêté (#844) et une
sauvegarde en échec (#845) — sur sa page d'administration, que personne n'ouvre
forcément. Le heartbeat remonte aussi ces états ici : l'équipe RNF est prévenue
par e-mail quand une instance passe en alerte (une fois par alerte, pas à
chaque heartbeat).
"""
import logging

from django.conf import settings
from django.core.mail import EmailMessage

logger = logging.getLogger(__name__)

#: États de conteneur jugés en panne.
ETATS_EN_PANNE = {'unhealthy', 'exited', 'dead', 'restarting'}

LIBELLES = {
    'taches:worker': "tâches de fond arrêtées (worker Celery)",
    'taches:beat': "tâches planifiées arrêtées (celery-beat)",
    'sauvegarde:echec': "dernière sauvegarde en échec",
    'sauvegarde:ancienne': "plus de 48 h sans sauvegarde réussie",
}


def alertes_de(etat: dict) -> list:
    """Codes d'alerte (« taches:worker », « service:web »…) d'un état reçu."""
    alertes = []
    services = etat.get('services')
    if isinstance(services, dict):
        alertes += sorted(f'service:{nom}' for nom, sante in services.items()
                          if str(sante).lower() in ETATS_EN_PANNE)
    for cle in ('taches', 'sauvegarde'):
        bloc = etat.get(cle)
        if isinstance(bloc, dict) and bloc.get('alerte'):
            alertes.append(f"{cle}:{bloc['alerte']}")
    return sorted(set(alertes))


def libelle(alerte: str) -> str:
    if alerte.startswith('service:'):
        return f"conteneur « {alerte.split(':', 1)[1]} » en panne"
    return LIBELLES.get(alerte, alerte)


def prevenir_equipe(instance, nouvelles):
    """E-mail à l'équipe RNF ; un échec d'envoi ne fait pas échouer le heartbeat."""
    nom = instance.structure_name or f'instance {instance.id_court}'
    corps = [f"L'instance {nom} (version {instance.version}) signale :", '']
    corps += [f"- {libelle(a)}" for a in nouvelles]
    etat = instance.etat or {}
    sauvegarde = etat.get('sauvegarde') or {}
    if sauvegarde.get('erreur'):
        corps += ['', f"Erreur de sauvegarde : {sauvegarde['erreur']}"]
    corps += ['', "État reçu au heartbeat du " + instance.last_heartbeat.strftime('%d/%m/%Y à %H:%M') + '.']
    try:
        EmailMessage(subject=f"[CICADA] {nom} : alerte de supervision",
                     body='\n'.join(corps), from_email=settings.DEFAULT_FROM_EMAIL,
                     to=[settings.RNF_CONTACT_EMAIL]).send(fail_silently=False)
    except Exception:  # noqa: BLE001 — le heartbeat passe quand même
        logger.exception("Alerte de supervision non envoyée (%s)", nom)
