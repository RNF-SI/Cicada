"""#921 — tables de correspondance gardées par version ; entrée « reportée »
quand une version suivante arrive avant le choix d'un référent.

Les versions déjà appliquées (Gestref V1 en production) reçoivent les tables
de leur dossier, tant qu'il est livré : la version suivante en aura besoin
pour enchaîner. Retour : rien à défaire (le champ disparaît avec la colonne).
"""
from django.db import migrations, models


def relever(apps, schema_editor):
    from apps.plans.referentiels.enchainement import relever_tables_livrees
    relever_tables_livrees(apps.get_model('plans', 'VersionReferentielActions'))


class Migration(migrations.Migration):

    dependencies = [
        ('plans', '0164_referentiel_reprise_annulation'),
    ]

    operations = [
        migrations.AddField(
            model_name='versionreferentielactions',
            name='tables',
            field=models.JSONField(blank=True, default=dict, verbose_name='Tables de correspondance'),
        ),
        migrations.AlterField(
            model_name='passagereferentielobjet',
            name='statut',
            field=models.CharField(choices=[('applique', 'Changé automatiquement'), ('a_actualiser', 'À actualiser'), ('actualise', 'Actualisé'), ('retire', 'Élément retiré'), ('reporte', 'Reporté au passage suivant')], max_length=20, verbose_name='Statut'),
        ),
        migrations.RunPython(relever, migrations.RunPython.noop),
    ]
