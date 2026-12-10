"""
Supprime l'ancien module intégré fictif « zonages » (remplacé par des modules
Docker externes installables à la demande).
"""

from django.db import migrations


def remove_legacy_zonages(apps, schema_editor):
    Module = apps.get_model('core', 'Module')
    Module.objects.filter(code='zonages', module_type='builtin').delete()


def restore_legacy_zonages(apps, schema_editor):
    Module = apps.get_model('core', 'Module')
    Module.objects.get_or_create(
        code='zonages',
        defaults={
            'name': 'Zonages reglementaires',
            'description': 'Acces aux zonages reglementaires et leur gestion',
            'icon': 'fi-rr-map',
            'color': 'terra-cotta',
            'route': '/zonages',
            'requires_access': True,
            'is_active': True,
            'display_order': 3,
            'module_type': 'builtin',
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0023_module_docker_fields'),
    ]

    operations = [
        migrations.RunPython(remove_legacy_zonages, restore_legacy_zonages),
    ]
