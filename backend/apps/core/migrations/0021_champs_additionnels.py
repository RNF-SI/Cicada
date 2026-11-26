import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    """#126 — Champs additionnels définis par l'instance."""

    dependencies = [
        ('core', '0020_alter_activitylog_entity_type'),
    ]

    operations = [
        migrations.CreateModel(
            name='ChampAdditionnel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(help_text="Clé des valeurs enregistrées et de l'API : ne change plus après la création.", max_length=50, validators=[django.core.validators.RegexValidator('^[a-z][a-z0-9_]{0,49}$', 'Lettres minuscules sans accent, chiffres et tirets bas ; commence par une lettre.')], verbose_name='Nom technique')),
                ('emplacement', models.CharField(choices=[('plan', 'Plan de gestion')], default='plan', max_length=20, verbose_name='Formulaire')),
                ('libelle', models.CharField(max_length=100, verbose_name='Libellé')),
                ('aide', models.CharField(blank=True, default='', max_length=500, verbose_name="Texte d'aide")),
                ('type_champ', models.CharField(choices=[('texte', 'Texte'), ('texte_long', 'Texte long'), ('nombre', 'Nombre'), ('date', 'Date'), ('booleen', 'Oui / non'), ('liste', 'Liste de choix'), ('lien', 'Lien')], default='texte', max_length=20, verbose_name='Type')),
                ('choix', models.JSONField(blank=True, default=list, help_text='Pour une liste : [{"code": "…", "libelle": "…"}]. Le code est enregistré, le libellé affiché.', verbose_name='Choix proposés')),
                ('obligatoire', models.BooleanField(default=False, verbose_name='Obligatoire')),
                ('ordre', models.PositiveIntegerField(default=0, verbose_name="Ordre d'affichage")),
                ('actif', models.BooleanField(default=True, help_text='Désactivé, le champ disparaît des formulaires ; ses valeurs sont conservées.', verbose_name='Actif')),
                ('repris_nouvelle_version', models.BooleanField(default=True, help_text="Décoché, la valeur n'est pas recopiée quand une nouvelle version du plan est créée (identifiant propre à chaque document, par exemple).", verbose_name='Repris dans une nouvelle version')),
                ('api_publique', models.BooleanField(default=False, verbose_name="Servi par l'API publique des plans")),
                ('modifiable_plan_valide', models.BooleanField(default=False, help_text='Coché, le champ se renseigne aussi une fois le plan validé (identifiant attribué après coup par un outil tiers, par exemple).', verbose_name='Modifiable sur un plan validé')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Champ additionnel',
                'verbose_name_plural': 'Champs additionnels',
                'db_table': '"ccd_commons"."t_champs_additionnels"',
                'db_table_comment': "Champs additionnels définis par l'instance (#126)",
                'ordering': ['emplacement', 'ordre', 'id'],
                'constraints': [models.UniqueConstraint(fields=('emplacement', 'code'), name='uq_champ_additionnel_code')],
            },
        ),
    ]
