"""
#938 — Annoncer une mise à jour à tous les utilisateurs.

Le super admin pose une date, une durée et un message (``SiteConfiguration``,
champs ``maintenance_*``). Chaque écran ouvert interroge
``GET /api/system/annonce/`` et affiche un bandeau : mise à jour prévue, en
cours, puis faite (version changée).

Une annonce s'efface d'elle-même :
- quand la durée prévue est écoulée ;
- quand une autre version que celle en service à l'annonce a démarré : la
  mise à jour est faite, inutile d'attendre la fin de la durée prévue.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import formats, timezone

from config.version import __version__

#: Une annonce posée dans le passé au-delà de cette marge est refusée (erreur
#: de saisie) ; en deçà, elle vaut « maintenant ».
MARGE_PASSE = timedelta(minutes=5)


def _config():
    from apps.core.models import SiteConfiguration
    return SiteConfiguration.get_instance()


def fin_de(config):
    return config.maintenance_debut + timedelta(minutes=config.maintenance_duree_minutes)


def est_active(config, maintenant=None, fin_constatee=None) -> bool:
    """Vrai tant que l'annonce vaut : posée, pas échue, même version.

    ``fin_constatee`` : date du dernier résultat de mise à jour écrit par
    l'hôte. Postérieur au début annoncé, la mise à jour est finie — réussie ou
    défaite (retour à la version d'avant, même version qui tourne).
    """
    if config.maintenance_debut is None:
        return False
    maintenant = maintenant or timezone.now()
    if maintenant >= fin_de(config):
        return False
    if fin_constatee is not None and fin_constatee >= config.maintenance_debut:
        return False
    return not (config.maintenance_version and config.maintenance_version != __version__)


def annonce(config=None, maintenant=None, fin_constatee=None) -> dict | None:
    """L'annonce en vigueur, telle que l'écran l'affiche, ou ``None``."""
    config = config or _config()
    maintenant = maintenant or timezone.now()
    if not est_active(config, maintenant, fin_constatee):
        return None
    return {
        'debut': config.maintenance_debut,
        'fin': fin_de(config),
        'duree_minutes': config.maintenance_duree_minutes,
        'message': config.maintenance_message,
        'commencee': maintenant >= config.maintenance_debut,
    }


def _quand(debut) -> str:
    local = timezone.localtime(debut)
    return f"{formats.date_format(local, 'l j F Y')} à {local:%H} h {local:%M}"


def _destinataires():
    from apps.users.models import Role
    return Role.objects.filter(active=True, is_anonymized=False)


def _notifier(titre, message, *, email):
    from apps.notifications.services import NotificationService
    n = 0
    for role in _destinataires().iterator():
        NotificationService.create_notification(
            recipient=role, notification_type='system_alert', title=titre,
            message=message, priority='medium', send_email=email,
            reference='annonce_mise_a_jour',
        )
        n += 1
    return n


def _journaliser(acteur, action, description, metadata):
    from apps.core.services import ActivityService
    ActivityService.log_activity(
        entity_type='instance', entity_id=1, entity_name="Annonce de mise à jour",
        action=action, actor=acteur, description=description, metadata=metadata,
        visibility='system',
    )


@transaction.atomic
def publier(acteur, *, debut, duree_minutes, message='', notifier=False, email=False) -> dict:
    """Pose (ou remplace) l'annonce ; la notifie à chaque compte actif si demandé.

    Retourne ``{'annonce': …, 'notifies': n}``.
    """
    from apps.core.models import SiteConfiguration

    config = SiteConfiguration.objects.select_for_update().get(pk=_config().pk)
    config.maintenance_debut = debut
    config.maintenance_duree_minutes = duree_minutes
    config.maintenance_message = (message or '').strip()
    config.maintenance_version = __version__
    n = 0
    if notifier:
        texte = (
            f"CICADA sera mis à jour le {_quand(debut)}, pour environ {duree_minutes} minutes. "
            "Pendant ce temps, l'application sera indisponible : enregistrez vos saisies avant."
        )
        if config.maintenance_message:
            texte += f"\n\n{config.maintenance_message}"
        n = _notifier(f"Mise à jour de CICADA le {_quand(debut)}", texte, email=email)
        config.maintenance_notifiee = True
    config.updated_by = acteur
    config.save()
    _journaliser(acteur, 'update', f"Mise à jour annoncée pour le {_quand(debut)}", {
        'debut': debut.isoformat(), 'duree_minutes': duree_minutes,
        'notifies': n, 'email': bool(notifier and email),
    })
    return {'annonce': annonce(config), 'notifies': n}


@transaction.atomic
def retirer(acteur) -> int:
    """Retire l'annonce ; prévient de l'annulation qui l'avait reçue (sans e-mail)."""
    from apps.core.models import SiteConfiguration

    config = SiteConfiguration.objects.select_for_update().get(pk=_config().pk)
    if config.maintenance_debut is None:
        return 0
    n = 0
    if config.maintenance_notifiee and est_active(config) and not annonce(config)['commencee']:
        n = _notifier(
            "Mise à jour de CICADA annulée",
            f"La mise à jour annoncée pour le {_quand(config.maintenance_debut)} n'aura pas lieu "
            "à cette date.",
            email=False,
        )
    debut = config.maintenance_debut
    config.maintenance_debut = None
    config.maintenance_message = ''
    config.maintenance_version = ''
    config.maintenance_notifiee = False
    config.updated_by = acteur
    config.save()
    _journaliser(acteur, 'delete', f"Annonce de mise à jour du {_quand(debut)} retirée",
                 {'notifies': n})
    return n


@transaction.atomic
def lancer(acteur) -> None:
    """La mise à jour est lancée : l'annonce passe « en cours » dès maintenant.

    Sans annonce, on en pose une (durée par défaut, sans notification) : les
    écrans ouverts le disent, au lieu de voir leurs enregistrements échouer
    sans explication. Annoncée pour plus tard, elle est avancée à maintenant.
    """
    from apps.core.models import SiteConfiguration

    config = SiteConfiguration.objects.select_for_update().get(pk=_config().pk)
    maintenant = timezone.now()
    if est_active(config, maintenant) and config.maintenance_debut <= maintenant:
        return
    if not est_active(config, maintenant):
        config.maintenance_duree_minutes = DUREE_PAR_DEFAUT
        config.maintenance_message = ''
        config.maintenance_notifiee = False
    config.maintenance_debut = maintenant
    config.maintenance_version = __version__
    config.updated_by = acteur
    config.save()


#: Durée affichée quand la mise à jour est lancée sans annonce préalable.
DUREE_PAR_DEFAUT = 15


def utilisateurs_actifs(exclure=None, minutes=15) -> int:
    """Personnes passées sur CICADA ces dernières minutes (``derniere_activite``,
    notée au plus une fois par quart d'heure, d'où la fenêtre de 15 minutes)."""
    from apps.users.models import Role
    qs = Role.objects.filter(
        active=True, derniere_activite__gte=timezone.now() - timedelta(minutes=minutes))
    if exclure is not None:
        qs = qs.exclude(pk=exclure.pk)
    return qs.count()
