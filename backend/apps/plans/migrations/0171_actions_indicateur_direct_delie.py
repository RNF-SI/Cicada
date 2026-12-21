"""
#964 — Actions restées sous un indicateur dont elles n'ont plus de métrique.

Une action liée à des métriques est aussi rattachée à l'indicateur de sa
première métrique. Retirer le lien vers cette métrique laissait ce rattachement,
et l'arborescence continuait d'afficher l'action sous cet indicateur. Le retrait
recale désormais le rattachement (`apps/plans/indicateur_direct.py`) ; cette
migration reprend une seule fois les actions déjà dans cet état : elles passent
sous l'indicateur de leur première métrique d'état ou de pression.

L'index de recherche range une action sous son indicateur direct : il est
marqué périmé si une action change (`rebuild_search_index --if-stale`, lancé au
démarrage après `migrate`).
"""
import logging

from django.db import migrations

logger = logging.getLogger('apps.plans')


def reprendre(apps, schema_editor):
    from apps.plans.indicateur_direct import reparer

    modifiees = reparer(
        apps.get_model('plans', 'Operation'),
        apps.get_model('plans', 'CorOperationMetrique'),
        apps.get_model('plans', 'Metrique'),
    )
    if not modifiees:
        return
    logger.info("#964 — %s action(s) retirée(s) d'un indicateur dont elles n'avaient "
                "plus de métrique", len(modifiees))
    apps.get_model('search', 'ContenuIndexe').objects.update(index_version=0)


class Migration(migrations.Migration):

    dependencies = [
        ('plans', '0170_annonce_version_referentiel'),
        ('search', '0013_adhesion_envoi_incertain'),
    ]

    operations = [
        migrations.RunPython(reprendre, migrations.RunPython.noop),
    ]
