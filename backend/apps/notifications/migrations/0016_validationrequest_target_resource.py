"""
Ajoute `target_resource` sur `ValidationRequest` pour permettre aux modules
externes Docker de demander l'accès à une ressource précise (ex: texte:1) tout
en passant par le circuit standard de validation CICADA (Mes demandes / Admin).
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0015_referentiel_reprise_annulation"),
    ]

    operations = [
        migrations.AlterField(
            model_name="validationrequest",
            name="target_module",
            field=models.CharField(
                blank=True,
                help_text="Code du module demandé (ex: zonages_reglementaires)",
                max_length=50,
                null=True,
                verbose_name="Module cible",
            ),
        ),
        migrations.AddField(
            model_name="validationrequest",
            name="target_resource",
            field=models.CharField(
                blank=True,
                help_text="Identifiant optionnel d'une ressource interne d'un module externe (ex: texte:1)",
                max_length=120,
                null=True,
                verbose_name="Ressource cible du module",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="validationrequest",
            name="demande_en_attente_unique",
        ),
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
                    "target_resource",
                    "requested_organisme",
                ),
                name="demande_en_attente_unique",
                nulls_distinct=False,
            ),
        ),
    ]
