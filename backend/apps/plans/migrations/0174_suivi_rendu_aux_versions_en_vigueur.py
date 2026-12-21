"""#803 — Un brouillon ne porte jamais le suivi de son rang.

Une version validée puis repassée en brouillon gardait le suivi qu'elle avait
repris à sa validation, et les versions antérieures renvoyaient vers elle : le
suivi n'était plus saisissable nulle part (le brouillon ne se saisit pas, les
versions antérieures non plus). Il revient à la version en vigueur, comme le
fait désormais le retour en brouillon ; il repassera dans la nouvelle version
à sa validation.

Sans retour (``noop``) : le suivi rendu reste sur la version en vigueur, où il
se saisit ; la prochaine validation du brouillon le lui redonne.
"""
from django.db import migrations


def rendre(apps, schema_editor):
    from apps.plans.suivi_version import rendre_le_suivi_des_brouillons
    rendre_le_suivi_des_brouillons(apps)


class Migration(migrations.Migration):

    dependencies = [
        ('plans', '0173_facteur_groupe'),
    ]

    operations = [
        migrations.RunPython(rendre, migrations.RunPython.noop),
    ]
