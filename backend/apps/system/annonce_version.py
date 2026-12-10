"""
#957 — Prévenir les super admins qu'une nouvelle version de CICADA est publiée.

`cicada-heartbeat` (hôte, chaque nuit ou sur « Vérifier les mises à jour »)
écrit la dernière version publiée dans `update_available.json`. La tâche
`system.annoncer_mise_a_jour` (beat, chaque heure, dans le worker qui monte ce
fichier en lecture seule) la compare à la version installée et, si elle est
plus récente et jamais annoncée, envoie une notification dans l'application à
chaque super admin actif, sans e-mail.

Une seule annonce par version : la dernière annoncée est notée
(`SiteConfiguration.version_maj_annoncee`), elle ne revient pas après la purge
des notifications lues. Sans super admin, rien n'est noté : l'annonce attend
le passage suivant. Une instance sans paquet Debian (pas de heartbeat) n'a pas
de fichier : rien n'est annoncé.
"""
import logging

from django.db import transaction
from django.db.models import Q

logger = logging.getLogger(__name__)

URL_PAGE = '/administration/mise-a-jour'


def _super_admins():
    from apps.users.models import Role
    return Role.objects.filter(Q(role_level='super_admin') | Q(is_superuser=True), active=True)


def annoncer():
    """Version annoncée, ou None s'il n'y avait rien à annoncer."""
    from apps.core.models import SiteConfiguration
    from apps.notifications.services import NotificationService

    from . import api_views

    etat = api_views.version_disponible()
    latest = etat['latest_version']
    if not etat['update_available'] or not latest:
        return None
    config = SiteConfiguration.get_instance()
    deja = api_views._version_key(config.version_maj_annoncee)
    if deja and deja >= api_views._version_key(latest):
        return None
    admins = list(_super_admins())
    if not admins:
        return None
    with transaction.atomic():
        # update() : ni `updated_at` ni `updated_by` ne bougent, ce n'est pas un réglage.
        SiteConfiguration.objects.filter(pk=config.pk).update(version_maj_annoncee=latest)
        for admin in admins:
            NotificationService.create_notification(
                recipient=admin, notification_type='mise_a_jour_disponible',
                title=f"Nouvelle version de CICADA disponible : {latest}",
                message=(f"La version {latest} de CICADA est publiée (version installée : "
                         f"{etat['current_version']}). Lancez la mise à jour depuis "
                         "Administration › Mise à jour, à un moment creux : l'application est "
                         "indisponible quelques minutes."),
                priority='medium', send_email=False, action_url=URL_PAGE,
                reference=f"mise-a-jour:{latest}"[:100],
            )
    logger.info("#957 — version %s annoncée à %s super admin(s)", latest, len(admins))
    return latest
