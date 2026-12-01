"""
#838 — Règles tenues par la base : un financeur par (plan, nom, catégorie),
un seul rédacteur principal par plan.

Avant les contraintes, l'existant est dédoublonné SANS PERTE, une fois par
instance (mise à jour par le bouton) :
- financeurs homonymes d'un même plan (même catégorie, casse comprise) : les
  doublons sont renommés « … (2) », « … (3) » ; leurs montants restent où ils
  sont (une fusion additionnerait des montants saisis séparément) ;
- plusieurs rédacteurs principaux : le premier inscrit le reste, les autres
  redeviennent rédacteurs.
Le nombre de lignes touchées est journalisé. Retour : contraintes retirées,
renommages conservés.
"""
import logging

from django.db.models import Count
from django.db.models.functions import Lower

logger = logging.getLogger('apps.plans')


def dedoublonner(apps, schema_editor):
    Financeur = apps.get_model('plans', 'Financeur')
    CorRedacteurPlan = apps.get_model('plans', 'CorRedacteurPlan')
    renommes = 0
    groupes = (Financeur.objects.annotate(_n=Lower('nom'), _c=Lower('categorie_libre'))
               .values('id_pg_id', '_n', 'id_categorie_id', '_c').annotate(k=Count('pk')).filter(k__gt=1))
    for g in groupes:
        lignes = list(Financeur.objects.annotate(_n=Lower('nom'), _c=Lower('categorie_libre')).filter(
            id_pg_id=g['id_pg_id'], _n=g['_n'], id_categorie_id=g['id_categorie_id'], _c=g['_c'])
            .order_by('pk'))
        for rang, financeur in enumerate(lignes[1:], start=2):
            financeur.nom = f'{financeur.nom} ({rang})'[:255]
            financeur.save(update_fields=['nom'])
            renommes += 1
    retires = 0
    for g in (CorRedacteurPlan.objects.filter(principal=True).values('plan_de_gestion_id')
              .annotate(k=Count('pk')).filter(k__gt=1)):
        lignes = list(CorRedacteurPlan.objects.filter(plan_de_gestion_id=g['plan_de_gestion_id'], principal=True)
                      .order_by('date_association', 'pk').values_list('pk', flat=True))
        retires += CorRedacteurPlan.objects.filter(pk__in=lignes[1:]).update(principal=False)
    if renommes or retires:
        logger.info("#838 — %s financeur(s) homonyme(s) renommé(s), %s rédacteur(s) principal(aux) "
                    "en trop redevenu(s) rédacteur(s)", renommes, retires)

import django.db.models.functions.text
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0022_retire_enable_docgestion_fcen"),
        ("plans", "0161_mesure_unique_metrique_date"),
        ("users", "0014_derniere_activite"),
    ]

    operations = [
        migrations.RunPython(dedoublonner, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="corredacteurplan",
            constraint=models.UniqueConstraint(
                condition=models.Q(("principal", True)),
                fields=("plan_de_gestion",),
                name="redacteur_principal_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="financeur",
            constraint=models.UniqueConstraint(
                models.F("id_pg"),
                django.db.models.functions.text.Lower("nom"),
                models.F("id_categorie"),
                django.db.models.functions.text.Lower("categorie_libre"),
                name="financeur_unique_plan_nom_categorie",
                nulls_distinct=False,
            ),
        ),
    ]
