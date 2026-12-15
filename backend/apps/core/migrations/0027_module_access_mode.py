"""Ajoute le champ access_mode sur Module (verrouillage proxy par défaut pour les nouveaux modules Docker)."""

from django.db import migrations, models


def _conserver_mode_ressource_modules_docker_existants(apps, schema_editor):
    Module = apps.get_model('core', 'Module')
    Module.objects.filter(module_type='docker').update(access_mode='resource')


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0026_remove_legacy_zonages_module'),
    ]

    operations = [
        migrations.AddField(
            model_name='module',
            name='access_mode',
            field=models.CharField(
                choices=[
                    ('module', 'Accès global au module (bloqué par le proxy)'),
                    ('resource', 'Accès granulaire par ressource (géré dans le module)'),
                ],
                default='module',
                help_text=(
                    "« module » : le proxy CICADA bloque le conteneur tant que l'accès global n'est pas validé ; "
                    "« resource » : le conteneur s'ouvre et filtre par ressource via /api/modules/bridge/access/."
                ),
                max_length=20,
                verbose_name="Mode de contrôle d'accès",
            ),
        ),
        migrations.RunPython(
            _conserver_mode_ressource_modules_docker_existants,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
