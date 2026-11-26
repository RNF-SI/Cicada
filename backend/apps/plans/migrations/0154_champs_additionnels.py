from django.db import migrations, models

#: Le champ en dur « ID Doc'Gestion FCEN » (#458) devient ce champ additionnel.
CODE = 'id_docgestion_fcen'


def reprendre_id_fcen(apps, schema_editor):
    """
    Reprend l'« ID Doc'Gestion FCEN » comme premier champ additionnel.

    Seulement sur une instance qui s'en servait : interrupteur activé, ou au
    moins un plan renseigné (les valeurs d'une instance qui l'a désactivé depuis
    sont gardées, sous un champ inactif). Ailleurs, rien n'est créé.

    Mêmes réglages qu'avant : texte libre, propre à chaque version d'un plan
    (#458), servi par l'API publique (#645), non modifiable sur un plan validé.
    """
    PlanGestion = apps.get_model('plans', 'PlanGestion')
    ChampAdditionnel = apps.get_model('core', 'ChampAdditionnel')
    SiteConfiguration = apps.get_model('core', 'SiteConfiguration')

    configuration = SiteConfiguration.objects.first()
    active = bool(configuration and configuration.enable_docgestion_fcen)
    renseignes = PlanGestion.objects.exclude(id_docgestion_fcen__isnull=True).exclude(id_docgestion_fcen='')
    if not active and not renseignes.exists():
        return

    ChampAdditionnel.objects.get_or_create(
        emplacement='plan', code=CODE,
        defaults={
            'libelle': "ID_Doc'Gestion FCEN",
            'aide': (
                "Identifiant de ce document dans Doc'Gestion FCEN. Chaque version "
                "(plan révisé, évaluation mi-parcours…) a le sien."
            ),
            'type_champ': 'texte',
            'actif': active,
            'repris_nouvelle_version': False,
            'api_publique': True,
        },
    )
    for plan in renseignes.iterator():
        valeurs = dict(plan.champs_additionnels or {})
        valeurs[CODE] = plan.id_docgestion_fcen.strip()
        # `update` et non `save` : ni signal, ni date de modification — l'API
        # publique sert `date_modification` comme borne de rattrapage, une
        # mise à jour ne doit pas faire relire tous les plans à une GED.
        PlanGestion.objects.filter(pk=plan.pk).update(champs_additionnels=valeurs)


def rendre_id_fcen(apps, schema_editor):
    """Retour : les valeurs regagnent leur colonne, l'interrupteur son état."""
    PlanGestion = apps.get_model('plans', 'PlanGestion')
    ChampAdditionnel = apps.get_model('core', 'ChampAdditionnel')
    SiteConfiguration = apps.get_model('core', 'SiteConfiguration')

    for plan in PlanGestion.objects.filter(champs_additionnels__has_key=CODE).iterator():
        valeur = plan.champs_additionnels.get(CODE)
        PlanGestion.objects.filter(pk=plan.pk).update(
            id_docgestion_fcen=str(valeur)[:100] if valeur not in (None, '') else None)
    champ = ChampAdditionnel.objects.filter(emplacement='plan', code=CODE).first()
    if champ is not None:
        SiteConfiguration.objects.update(enable_docgestion_fcen=champ.actif)


class Migration(migrations.Migration):
    """#126 — Valeurs des champs additionnels sur le plan, reprise de l'ID FCEN."""

    dependencies = [
        ('plans', '0153_suivi_version_rattrapage'),
        ('core', '0021_champs_additionnels'),
    ]

    operations = [
        migrations.AddField(
            model_name='plangestion',
            name='champs_additionnels',
            field=models.JSONField(blank=True, default=dict, verbose_name='Champs additionnels'),
        ),
        migrations.RunPython(reprendre_id_fcen, rendre_id_fcen),
    ]
