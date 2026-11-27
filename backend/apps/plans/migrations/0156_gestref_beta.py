from django.db import migrations

ANCIEN, NOUVEAU = 'GESTREF_V1', 'GESTREF_BETA'
LIBELLE_BETA = 'Gestref bêta (octobre 2026)'
LIBELLE_AVANT = 'Gestref V1'


def renommer_la_beta(apps, schema_editor):
    """
    La version livrée en octobre 2026 sous le nom « Gestref V1 » était la bêta.

    La vraie V1 (23/11/2026) reprend ce code. Sur une instance qui a appliqué
    la bêta, sa version garde donc ses lignes mais change de code : sans cela
    le passage vers la V1 serait refusé (« déjà la version en service »), et
    surtout ses types seraient pris pour ceux de la V1 — alors que plusieurs
    codes y ont changé de sens (renumérotation).

    À ce moment de l'histoire, une version `GESTREF_V1` en base est forcément
    la bêta : la V1 n'existait dans aucune livraison antérieure. Une instance
    restée en Eden 62 n'a rien à renommer.
    """
    Version = apps.get_model('plans', 'VersionReferentielActions')
    Nomenclature = apps.get_model('core', 'Nomenclature')
    if Version.objects.filter(code=NOUVEAU).exists():
        return
    if Version.objects.filter(code=ANCIEN).update(code=NOUVEAU, libelle=LIBELLE_BETA):
        # `source` dit quelle version a créé la ligne de nomenclature.
        Nomenclature.objects.filter(source=ANCIEN).update(source=NOUVEAU)


def rendre_son_nom(apps, schema_editor):
    """Retour : possible tant que la V1 n'a pas été appliquée par-dessus."""
    Version = apps.get_model('plans', 'VersionReferentielActions')
    Nomenclature = apps.get_model('core', 'Nomenclature')
    if Version.objects.filter(code=ANCIEN).exists():
        return
    if Version.objects.filter(code=NOUVEAU).update(code=ANCIEN, libelle=LIBELLE_AVANT):
        Nomenclature.objects.filter(source=NOUVEAU).update(source=ANCIEN)


class Migration(migrations.Migration):
    """Gestref V1 : la version d'octobre 2026 devient « Gestref bêta »."""

    dependencies = [
        ('plans', '0155_retire_id_docgestion_fcen'),
        ('core', '0022_retire_enable_docgestion_fcen'),
    ]

    operations = [
        migrations.RunPython(renommer_la_beta, rendre_son_nom),
    ]
