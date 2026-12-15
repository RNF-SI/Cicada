"""#953 — Groupe d'un facteur d'influence.

Un facteur lié à plusieurs enjeux peut désormais y avoir des pressions
différentes : il est alors porté par plusieurs lignes du même ``groupe``.

À l'ajout de la colonne, Django pose la MÊME valeur par défaut sur toutes les
lignes existantes : la reprise donne à chaque facteur son propre groupe, sans
quoi tous les facteurs de l'instance passeraient pour un seul.
"""
import uuid

from django.db import migrations, models


def un_groupe_par_facteur(apps, schema_editor):
    FacteurInfluence = apps.get_model('plans', 'FacteurInfluence')
    lot = []
    for facteur in FacteurInfluence.objects.only('pk').iterator(chunk_size=2000):
        facteur.groupe = uuid.uuid4()
        lot.append(facteur)
        if len(lot) >= 2000:
            FacteurInfluence.objects.bulk_update(lot, ['groupe'])
            lot = []
    if lot:
        FacteurInfluence.objects.bulk_update(lot, ['groupe'])


class Migration(migrations.Migration):

    dependencies = [
        ("plans", "0172_ne_partage_olt"),
    ]

    operations = [
        migrations.AddField(
            model_name="facteurinfluence",
            name="groupe",
            field=models.UUIDField(
                db_index=True,
                default=uuid.uuid4,
                editable=False,
                help_text="Lignes d'un même facteur d'influence dont les pressions diffèrent selon l'enjeu (#953)",
                verbose_name="Groupe",
            ),
        ),
        # Au retour, la colonne est retirée : rien à défaire.
        migrations.RunPython(un_groupe_par_facteur, migrations.RunPython.noop),
    ]
