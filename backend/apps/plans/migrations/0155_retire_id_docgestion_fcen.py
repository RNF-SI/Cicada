from django.db import migrations


class Migration(migrations.Migration):
    """
    #126 — La colonne « ID Doc'Gestion FCEN » est retirée : ses valeurs ont été
    reprises dans les champs additionnels (0154). Migration à part : retirer une
    colonne dans la transaction qui vient d'en relire les lignes est refusé par
    PostgreSQL dès qu'une contrainte différée est en attente.
    """

    dependencies = [
        ('plans', '0154_champs_additionnels'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='plangestion',
            name='id_docgestion_fcen',
        ),
    ]
