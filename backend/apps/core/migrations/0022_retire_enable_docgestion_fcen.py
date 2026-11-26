from django.db import migrations, models


class Migration(migrations.Migration):
    """
    #126 — L'interrupteur « Champ ID Doc'Gestion FCEN » (#458) n'a plus d'objet :
    ce champ est devenu un champ additionnel, activé ou non comme les autres
    (repris par `plans.0154`, qui lit encore l'interrupteur — d'où la
    dépendance).
    """

    dependencies = [
        ('core', '0021_champs_additionnels'),
        ('plans', '0154_champs_additionnels'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='siteconfiguration',
            name='enable_docgestion_fcen',
        ),
    ]
