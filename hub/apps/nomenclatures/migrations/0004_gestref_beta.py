from django.db import migrations

ANCIEN, NOUVEAU = 'GESTREF_V1', 'GESTREF_BETA'


def renommer_la_beta(apps, schema_editor):
    """
    La version importée sous le code `GESTREF_V1` était la bêta d'octobre 2026.

    La vraie V1 reprend ce code : sans ce renommage, l'import au démarrage
    mêlerait ses lignes et ses correspondances à celles de la bêta, alors que
    plusieurs codes n'y désignent pas le même type. Le hub garde la bêta sous
    son nouveau code — des instances publient encore avec ses codes.
    """
    Version = apps.get_model('nomenclatures', 'VersionReferentiel')
    if Version.objects.filter(referentiel='TYPE_ACTION', code=NOUVEAU).exists():
        return
    Version.objects.filter(referentiel='TYPE_ACTION', code=ANCIEN).update(
        code=NOUVEAU, libelle='Gestref bêta (octobre 2026)')


def rendre_son_nom(apps, schema_editor):
    Version = apps.get_model('nomenclatures', 'VersionReferentiel')
    if Version.objects.filter(referentiel='TYPE_ACTION', code=ANCIEN).exists():
        return
    Version.objects.filter(referentiel='TYPE_ACTION', code=NOUVEAU).update(
        code=ANCIEN, libelle='Gestref V1')


class Migration(migrations.Migration):

    dependencies = [
        ('nomenclatures', '0003_versionreferentiel_lignereferentiel_and_more'),
    ]

    operations = [
        migrations.RunPython(renommer_la_beta, rendre_son_nom),
    ]
