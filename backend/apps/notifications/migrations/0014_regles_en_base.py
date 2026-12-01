"""
#838 — Une seule demande en attente par (demandeur, type, cible).

Avant la contrainte, les doublons en attente existants sont dédoublonnés une
fois par instance : la plus ancienne reste en attente, les autres passent
« annulées » (rien n'est supprimé). Nombre journalisé.
"""
import logging

from django.db.models import Count

logger = logging.getLogger('apps.notifications')

CLES = ['requester_id', 'request_type', 'target_site_id', 'target_plan_id', 'target_user_id',
        'target_module', 'requested_organisme_id']


def dedoublonner(apps, schema_editor):
    ValidationRequest = apps.get_model('notifications', 'ValidationRequest')
    annulees = 0
    attente = ValidationRequest.objects.filter(status='pending', requester__isnull=False)
    for g in attente.values(*CLES).annotate(k=Count('pk')).filter(k__gt=1):
        filtre = {cle: g[cle] for cle in CLES}
        lignes = list(attente.filter(**{(f'{c}__isnull' if v is None else c): (True if v is None else v)
                                        for c, v in filtre.items()})
                      .order_by('created_at', 'pk').values_list('pk', flat=True))
        annulees += ValidationRequest.objects.filter(pk__in=lignes[1:]).update(status='cancelled')
    if annulees:
        logger.info("#838 — %s demande(s) en attente en double annulée(s)", annulees)


from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0013_referentiel_actions_types"),
        ("plans", "0161_mesure_unique_metrique_date"),
        ("users", "0014_derniere_activite"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(dedoublonner, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="validationrequest",
            constraint=models.UniqueConstraint(
                condition=models.Q(("requester__isnull", False), ("status", "pending")),
                fields=(
                    "requester",
                    "request_type",
                    "target_site",
                    "target_plan",
                    "target_user",
                    "target_module",
                    "requested_organisme",
                ),
                name="demande_en_attente_unique",
                nulls_distinct=False,
            ),
        ),
    ]
