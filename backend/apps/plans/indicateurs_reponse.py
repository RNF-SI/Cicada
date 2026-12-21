"""#970 — Un indicateur de réponse part avec sa dernière action.

Un indicateur de réponse se saisit dans une action (``create-indicator``) et lui
appartient : il tient à elle par sa métrique (``CorOperationMetrique``), et
n'est rangé sous le niveau d'exigence ou le résultat attendu de l'action que
pour le contexte. Aucun écran ne montre un indicateur de réponse sans action :
resté en base, il ne sortait plus que dans les exports (#937, #969).

- ``signals.supprimer_indicateurs_reponse_de_l_action`` le supprime quand son
  action est supprimée ;
- ``suivi_porte`` le compte dans ce que la suppression emporte : s'il porte des
  mesures, la suppression de l'action est refusée tant qu'elle n'est pas
  confirmée (#829, #919) ;
- la migration ``plans.0175`` supprime ceux qui étaient déjà sans action et
  sans suivi ; ceux qui portent du suivi restent (et ne sortent pas dans les
  exports).

Les fonctions prennent leurs modèles en paramètre (``modeles``) pour servir
aussi à la migration, avec les modèles historiques.
"""

MNEMONIQUE_REPONSE = 'REPONSE'


def modeles_actuels():
    from .models_indicateurs import (
        Indicateur, IndicateurMesure, IndicateurRealisationGlobale, Mesure,
    )
    from .models_operations import CorOperationMetrique, Operation

    return {
        'Indicateur': Indicateur, 'Mesure': Mesure, 'IndicateurMesure': IndicateurMesure,
        'IndicateurRealisationGlobale': IndicateurRealisationGlobale,
        'CorOperationMetrique': CorOperationMetrique, 'Operation': Operation,
    }


def sans_action(ids=None, exclure_operations=(), modeles=None):
    """Indicateurs de réponse (parmi ``ids``, ou tous) qu'aucune action ne porte
    plus, sans compter les actions ``exclure_operations`` (celles qu'une
    suppression va effacer). Rend un queryset d'``Indicateur``."""
    m = modeles or modeles_actuels()
    Indicateur = m['Indicateur']
    exclure = list(exclure_operations)
    qs = Indicateur.objects.filter(type_indicateur__mnemonique=MNEMONIQUE_REPONSE)
    if ids is not None:
        qs = qs.filter(pk__in=list(ids))
    par_metrique = (m['CorOperationMetrique'].objects
                    .filter(id_metrique__id_indicateur__in=qs)
                    .exclude(id_operation__in=exclure)
                    .values('id_metrique__id_indicateur'))
    directe = (m['Operation'].objects.filter(id_indicateur__in=qs)
               .exclude(pk__in=exclure).values('id_indicateur'))
    return qs.exclude(pk__in=par_metrique).exclude(pk__in=directe)


def de_ces_actions(operation_ids, modeles=None):
    """Indicateurs de réponse que les actions ``operation_ids`` emporteraient :
    liés à elles, et à aucune autre action."""
    m = modeles or modeles_actuels()
    operation_ids = list(operation_ids)
    if not operation_ids:
        return m['Indicateur'].objects.none()
    lies = set(m['CorOperationMetrique'].objects
               .filter(id_operation__in=operation_ids)
               .values_list('id_metrique__id_indicateur', flat=True))
    if not lies:
        return m['Indicateur'].objects.none()
    return sans_action(ids=lies, exclure_operations=operation_ids, modeles=m)


def sans_suivi(qs, modeles=None):
    """Ceux de ``qs`` sur lesquels aucun suivi n'est saisi : ni mesure d'une
    de leurs métriques, ni score annuel, ni évaluation globale."""
    m = modeles or modeles_actuels()
    from django.db.models import Q

    avec_mesure = m['Mesure']._base_manager.filter(id_metrique__id_indicateur__in=qs).values(
        'id_metrique__id_indicateur')
    avec_score = m['IndicateurMesure']._base_manager.filter(
        id_indicateur__in=qs).values('id_indicateur')
    # Comme `suivi_porte._elements` : une ligne qui ne force rien n'est pas une saisie.
    avec_global = (m['IndicateurRealisationGlobale']._base_manager
                   .filter(id_indicateur__in=qs)
                   .filter(Q(score_override__isnull=False)
                           | ~Q(commentaire_override='') & Q(commentaire_override__isnull=False))
                   .values('id_indicateur'))
    return qs.exclude(pk__in=avec_mesure).exclude(pk__in=avec_score).exclude(pk__in=avec_global)
