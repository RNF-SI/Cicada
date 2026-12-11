"""
Rattachement direct d'une action à un indicateur (`Operation.id_indicateur`).

Une action liée à des métriques est aussi rattachée à l'indicateur de sa
première métrique (#398), et une action sans métrique tient à son indicateur
par ce seul champ (#367). L'arborescence range chaque action sous son
indicateur direct **et** sous l'indicateur de chacune de ses métriques.

#964 — retirer le lien vers la métrique qui avait donné l'indicateur direct
laissait l'action affichée sous cet indicateur. Quand une action quitte la
dernière de ses métriques d'un indicateur qui était son indicateur direct, et
qu'il lui reste des métriques d'état ou de pression ailleurs, l'indicateur
direct passe à celui de la première métrique restante. Une action sans
métrique garde son indicateur.
"""


def _indicateurs_restants(cor_model, operation_id):
    """Indicateurs des métriques d'état ou de pression de l'action, dans l'ordre des liens."""
    return [
        ind for ind in (
            cor_model.objects.filter(id_operation_id=operation_id)
            .exclude(id_metrique__id_indicateur__type_indicateur__mnemonique='REPONSE')
            .order_by('id')
            .values_list('id_metrique__id_indicateur_id', flat=True)
        ) if ind
    ]


def recaler_apres_retrait(operation, indicateurs_quittes):
    """
    À appeler après avoir retiré des liens action ↔ métrique.

    `indicateurs_quittes` : indicateurs des métriques dont le lien vient d'être
    retiré. Renvoie vrai si l'indicateur direct a changé.
    """
    from .models_operations import CorOperationMetrique

    if not operation.id_indicateur_id or operation.id_indicateur_id not in indicateurs_quittes:
        return False
    restants = _indicateurs_restants(CorOperationMetrique, operation.pk)
    if not restants or operation.id_indicateur_id in restants:
        return False
    operation.id_indicateur_id = restants[0]
    operation.save(update_fields=['id_indicateur'])
    return True


def reparer(Operation, CorOperationMetrique, Metrique):
    """
    Migration de données (#964) : actions déjà déliées avant la correction.

    Une action est reprise quand son indicateur direct porte des métriques mais
    qu'elle n'est liée à aucune d'elles, alors qu'elle a des métriques d'état
    ou de pression ailleurs. Renvoie les identifiants des actions modifiées.
    """
    avec_metriques = set(
        Metrique.objects.exclude(id_indicateur__isnull=True)
        .values_list('id_indicateur_id', flat=True))
    liens = {}
    for op_id, ind_id in (
        CorOperationMetrique.objects
        .exclude(id_metrique__id_indicateur__type_indicateur__mnemonique='REPONSE')
        .exclude(id_metrique__id_indicateur__isnull=True)
        .order_by('id')
        .values_list('id_operation_id', 'id_metrique__id_indicateur_id')
    ):
        liens.setdefault(op_id, []).append(ind_id)

    modifiees = []
    for op_id, direct in (
        Operation.objects.filter(pk__in=list(liens), id_indicateur__in=avec_metriques)
        .values_list('pk', 'id_indicateur_id')
    ):
        restants = liens[op_id]
        if direct not in restants:
            Operation.objects.filter(pk=op_id).update(id_indicateur_id=restants[0])
            modifiees.append(op_id)
    return modifiees
