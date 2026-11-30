"""
#832 — Nettoyage des objectifs opérationnels orphelins.

Un OO tient à ses pressions par une table de liaison : supprimer une pression,
un facteur, un enjeu ou un plan laissait l'OO (sans pression ni enjeu direct)
et tout son sous-arbre en base, rattachés à aucun plan. Le signal
``delete_orphaned_objectif_operationnel`` l'empêche désormais ; cette migration
supprime les orphelins déjà présents, une seule fois par instance (mise à jour
par le bouton, sans commande).

Avec l'OO partent, par la cascade, ses résultats attendus, leurs indicateurs et
métriques. Les actions qui ne tenaient qu'à ces métriques (plusieurs-à-
plusieurs) seraient restées orphelines à leur tour : elles sont supprimées si
elles ne portent aucune réalisation ; celles qui en portent sont gardées (et
comptées dans le journal), pour ne rien effacer de suivi saisi.

L'index de recherche est marqué périmé si quelque chose est supprimé :
``rebuild_search_index --if-stale``, lancé au démarrage après ``migrate``, le
reconstruit.
"""
import logging

from django.db import migrations

logger = logging.getLogger('apps.plans')


def nettoyer(apps, schema_editor):
    ObjectifOperationnel = apps.get_model('plans', 'ObjectifOperationnel')
    CorOoPression = apps.get_model('plans', 'CorOoPression')
    Metrique = apps.get_model('plans', 'Metrique')
    Operation = apps.get_model('plans', 'Operation')
    RealisationOperationAnnee = apps.get_model('plans', 'RealisationOperationAnnee')

    rattaches = CorOoPression.objects.values('id_oo_id')
    orphelins = ObjectifOperationnel.objects.filter(id_enjeu__isnull=True).exclude(pk__in=rattaches)
    nb_oo = orphelins.count()
    if not nb_oo:
        return

    # Métriques du sous-arbre (indicateurs portés par les RA de ces OO), pour
    # retrouver les actions qui ne tiennent qu'à elles.
    metriques = set(Metrique.objects.filter(
        id_indicateur__id_resultat_attendu__id_oo__in=orphelins).values_list('pk', flat=True))
    candidates = set(Operation.objects.filter(metriques__in=metriques).values_list('pk', flat=True))

    orphelins.delete()

    detachees = Operation.objects.filter(pk__in=candidates, metriques__isnull=True)
    suivies = set(RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation__in=detachees).values_list(
        'id_operation_annee__id_operation', flat=True))
    a_supprimer = detachees.exclude(pk__in=suivies)
    nb_actions = a_supprimer.count()
    a_supprimer.delete()

    logger.info("#832 — %s objectif(s) opérationnel(s) orphelin(s) supprimé(s), "
                "%s action(s) détachée(s) supprimée(s), %s action(s) détachée(s) "
                "gardée(s) (réalisations saisies)", nb_oo, nb_actions, len(suivies))
    ContenuIndexe = apps.get_model('search', 'ContenuIndexe')
    ContenuIndexe.objects.update(index_version=0)


class Migration(migrations.Migration):

    dependencies = [
        ('plans', '0158_poste_fonction_restrict'),
        ('search', '0011_codes_referentiel'),
    ]

    operations = [
        migrations.RunPython(nettoyer, migrations.RunPython.noop),
    ]
