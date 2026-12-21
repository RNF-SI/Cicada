from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0027_module_access_mode"),
    ]

    operations = [
        migrations.AddField(
            model_name="siteconfiguration",
            name="extra_module_registries",
            field=models.JSONField(
                blank=True,
                default=list,
                verbose_name="Organisations / registres Docker supplémentaires autorisés",
            ),
        ),
    ]
