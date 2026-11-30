"""
#859 — Une seule mesure par métrique et par date.

La saisie du suivi (indicateurs de réponse, mesures datées au 31/12 de
l'année) rejouée après un échec partiel recréait ses mesures : `Mesure`
n'avait aucune contrainte d'unicité. L'API est désormais idempotente sur
(métrique, date) et la base le garantit.

Avant la contrainte, les doublons existants à la même date sont fusionnés, une
seule fois par instance : la mesure **la plus récemment modifiée** est gardée
(celle que la saisie affichait), les autres sont supprimées ; le nombre est
journalisé. Plusieurs mesures à des dates différentes d'une même année ne
sont pas touchées.
"""
import logging

from django.db import migrations, models
from django.db.models import Count

logger = logging.getLogger('apps.plans')


def dedoublonner(apps, schema_editor):
    Mesure = apps.get_model('plans', 'Mesure')
    groupes = (Mesure.objects.exclude(date_mesure=None)
               .values('id_metrique_id', 'date_mesure').annotate(n=Count('pk')).filter(n__gt=1))
    supprimees = 0
    for g in groupes:
        lignes = list(Mesure.objects.filter(id_metrique_id=g['id_metrique_id'], date_mesure=g['date_mesure'])
                      .order_by('-date_maj', '-pk').values_list('pk', flat=True))
        supprimees += Mesure.objects.filter(pk__in=lignes[1:]).delete()[0]
    if supprimees:
        logger.info("#859 — %s mesure(s) en double (même métrique, même date) supprimée(s), "
                    "la plus récemment modifiée gardée", supprimees)


class Migration(migrations.Migration):

    dependencies = [
        ("plans", "0160_referentiels_lignes_orphelines"),
    ]

    operations = [
        migrations.RunPython(dedoublonner, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="mesure",
            constraint=models.UniqueConstraint(
                fields=("id_metrique", "date_mesure"),
                name="mesure_unique_metrique_date",
            ),
        ),
    ]
