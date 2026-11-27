"""
Identité de série des indicateurs et métriques, identifiant public des suivis.

- ``uuid_serie`` (indicateur, métrique) : commun à un objet et à ses copies
  dans les versions et rangs suivants. Les lignes existantes le reçoivent en
  remontant ``origine`` jusqu'à la racine : toute une chaîne de copies partage
  la série de son premier original. Prépare les indicateurs partagés entre
  plans (#432, #491).
- ``uuid_suivi`` (suivi / inventaire) : référence hors de l'instance, pour la
  recherche des suivis au hub.

En trois temps, comme ``0136_documents_uuid_public`` : ``default=uuid.uuid4``
n'est évalué qu'une fois pour les lignes existantes, qui recevraient toutes le
même UUID.
"""
import uuid
from collections import defaultdict

from django.db import migrations, models


def _racines(paires):
    """{pk: pk de la racine} d'après des paires (pk, origine_id).

    Une origine absente de la table (supprimée) ou un cycle arrêtent la
    remontée : l'objet est alors sa propre racine.
    """
    origine = dict(paires)
    racine = {}
    for depart in origine:
        chemin, courant = [], depart
        while courant not in racine:
            chemin.append(courant)
            suivant = origine.get(courant)
            if suivant is None or suivant not in origine or suivant in chemin:
                racine[courant] = courant
                break
            courant = suivant
        fin = racine[courant]
        for pk in chemin:
            racine[pk] = fin
    return racine


def attribuer_series(apps, schema_editor):
    for nom in ('Indicateur', 'Metrique'):
        Modele = apps.get_model('plans', nom)
        racines = _racines(Modele.objects.values_list('pk', 'origine_id'))
        par_racine = defaultdict(list)
        for pk, racine in racines.items():
            par_racine[racine].append(pk)
        for membres in par_racine.values():
            Modele.objects.filter(pk__in=membres).update(uuid_serie=uuid.uuid4())


def attribuer_uuid_suivi(apps, schema_editor):
    SuiviInventaire = apps.get_model('plans', 'SuiviInventaire')
    for pk in SuiviInventaire.objects.values_list('pk', flat=True):
        SuiviInventaire.objects.filter(pk=pk).update(uuid_suivi=uuid.uuid4())


def rien_a_defaire(apps, schema_editor):
    """Les colonnes disparaissent avec les `RemoveField` inverses."""


def _serie(objet, **options):
    return models.UUIDField(
        default=uuid.uuid4, editable=False,
        help_text=f"Commun à {objet} et à ses copies dans les versions et rangs suivants.",
        verbose_name='Série', **options,
    )


def _uuid_suivi(**options):
    return models.UUIDField(
        default=uuid.uuid4, editable=False, verbose_name='Identifiant public', **options,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('plans', '0156_gestref_beta'),
    ]

    operations = [
        migrations.AddField(
            model_name='indicateur', name='uuid_serie',
            field=_serie('un indicateur', null=True),
        ),
        migrations.AddField(
            model_name='metrique', name='uuid_serie',
            field=_serie('une métrique', null=True),
        ),
        migrations.AddField(
            model_name='suiviinventaire', name='uuid_suivi',
            field=_uuid_suivi(null=True),
        ),
        migrations.RunPython(attribuer_series, rien_a_defaire),
        migrations.RunPython(attribuer_uuid_suivi, rien_a_defaire),
        migrations.AlterField(
            model_name='indicateur', name='uuid_serie',
            field=_serie('un indicateur', db_index=True),
        ),
        migrations.AlterField(
            model_name='metrique', name='uuid_serie',
            field=_serie('une métrique', db_index=True),
        ),
        migrations.AlterField(
            model_name='suiviinventaire', name='uuid_suivi',
            field=_uuid_suivi(unique=True),
        ),
    ]
