"""
#970 — Indicateurs de réponse restés sans action.

Un indicateur de réponse appartient à l'action dans laquelle il a été saisi.
Supprimer l'action le laissait en base, rangé sous son niveau d'exigence ou son
résultat attendu, sans plus aucune action : aucun écran ne le montrait, et il
sortait encore dans les exports. La suppression d'une action l'emporte
désormais (`apps/plans/indicateurs_reponse.py`) ; cette migration supprime une
seule fois ceux qui sont déjà dans cet état, **sauf s'ils portent du suivi**
(mesures, score annuel, évaluation globale forcée) : ceux-là restent, pour ne
rien perdre, et les exports les ignorent.

Retour arrière : rien à refaire (`noop`).
"""
import logging

from django.db import migrations

logger = logging.getLogger('apps.plans')


def nettoyer(apps, schema_editor):
    from apps.plans.indicateurs_reponse import sans_action, sans_suivi

    modeles = {
        nom: apps.get_model('plans', nom)
        for nom in ('Indicateur', 'Mesure', 'IndicateurMesure', 'IndicateurRealisationGlobale',
                    'CorOperationMetrique', 'Operation')
    }
    ids = list(sans_suivi(sans_action(modeles=modeles), modeles=modeles)
               .values_list('pk', flat=True))
    if not ids:
        return
    modeles['Indicateur'].objects.filter(pk__in=ids).delete()
    logger.info("#970 — %s indicateur(s) de réponse sans action ni suivi supprimé(s)", len(ids))
    # L'index de recherche est relu au démarrage (`rebuild_search_index --if-stale`).
    apps.get_model('search', 'ContenuIndexe').objects.update(index_version=0)


class Migration(migrations.Migration):

    dependencies = [
        ('plans', '0174_suivi_rendu_aux_versions_en_vigueur'),
        ('search', '0013_adhesion_envoi_incertain'),
    ]

    operations = [
        migrations.RunPython(nettoyer, migrations.RunPython.noop),
    ]
