"""#829 — Supprimer un élément de l'arborescence n'emporte jamais de suivi saisi.

Un plan validé peut repasser en brouillon : son arborescence redevient
modifiable alors qu'elle porte le suivi (réalisations des actions, mesures,
scores des indicateurs) — depuis #803, tout le suivi du rang. Supprimer une
action, une métrique ou l'un de leurs parents l'effaçait en cascade.

La suppression est refusée (409 ``porte_du_suivi``) tant que ce qu'elle
emporterait contient du suivi réalisé, avec la liste des éléments à effacer
d'abord et l'écran où le faire. Ce qui sera supprimé est lu par le
``Collector`` de Django : exactement les lignes de la cascade, à tout niveau.

Le prévu (programmation, ajustements de la planification annuelle #794) n'est
pas du suivi : il part avec l'action, comme avant.
"""
from collections import defaultdict

from django.db import router
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
from rest_framework import status
from rest_framework.exceptions import APIException

CODE = 'porte_du_suivi'

OU_ACTION = ("Suivis › Suivi des actions : ouvrir la saisie de chaque année citée, "
             "bouton « Effacer la saisie de <année> »")
OU_ACTION_GLOBAL = ("Suivis › Suivi des actions : page globale de l'action, "
                    "revenir au niveau de réalisation calculé")
OU_INDICATEUR = ("Suivis › Tableau de bord : ouvrir la saisie de l'indicateur, bouton "
                 "« Effacer la saisie de <année> » pour chaque année citée")
OU_INDICATEUR_GLOBAL = ("Suivis › Tableau de bord : page globale de l'indicateur, "
                        "retirer l'évaluation forcée")


class SuppressionBloqueeParLeSuivi(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = CODE


def _lignes_emportees(instance):
    """{modèle: [objets]} que la suppression de ``instance`` effacerait."""
    collector = Collector(using=router.db_for_write(type(instance)))
    try:
        collector.collect([instance])
    except (ProtectedError, RestrictedError):
        return {}  # la suppression sera refusée de toute façon
    lignes = defaultdict(list)
    for modele, objets in collector.data.items():
        lignes[modele].extend(objets)
    for queryset in collector.fast_deletes:
        lignes[queryset.model].extend(queryset)
    return lignes


def _annees(valeurs):
    return ', '.join(str(a) for a in sorted({a for a in valeurs if a is not None}))


def _libelle_action(op, codes):
    code = codes.get(op.pk) or op.code_operation or ''
    return ' — '.join(x for x in (f'Action {code}'.strip() if code else 'Action', op.libelle or '') if x)


def suivi_emporte(instance):
    """Éléments dont le suivi serait effacé avec ``instance`` : liste de
    ``{type, libelle, suivi, ou}`` (vide : rien de suivi n'est emporté)."""
    from .models_indicateurs import IndicateurMesure, IndicateurRealisationGlobale, Mesure
    from .models_operations import (
        OperationRealisationGlobale, RealisationOperationAnnee,
        RealisationOperationAnneeOrganisme,
    )

    lignes = _lignes_emportees(instance)
    actions = defaultdict(lambda: {'annees': set(), 'global': False})
    metriques = defaultdict(list)
    indicateurs = defaultdict(lambda: {'annees': set(), 'global': False})

    for r in lignes.get(RealisationOperationAnnee, []):
        oa = r.id_operation_annee
        actions[oa.id_operation]['annees'].add(oa.annee)
    for r in lignes.get(RealisationOperationAnneeOrganisme, []):
        oa = r.id_operation_annee_organisme.id_operation_annee
        actions[oa.id_operation]['annees'].add(oa.annee)
    for g in lignes.get(OperationRealisationGlobale, []):
        # Une ligne qui ne porte que les réglages du suivi (#741) n'est pas une saisie.
        if g.id_niveau_realisation_id or (g.commentaire_override or '').strip():
            actions[g.id_operation]['global'] = True
    for m in lignes.get(Mesure, []):
        metriques[m.id_metrique].append(m)
    for im in lignes.get(IndicateurMesure, []):
        indicateurs[im.id_indicateur]['annees'].add(im.annee)
    for g in lignes.get(IndicateurRealisationGlobale, []):
        if g.score_override is not None or (g.commentaire_override or '').strip():
            indicateurs[g.id_indicateur]['global'] = True

    elements = []
    if actions:
        from .serializers_operations import compute_operation_codes_for_plan
        plan = instance.get_plan_de_gestion() if hasattr(instance, 'get_plan_de_gestion') else None
        codes = compute_operation_codes_for_plan(plan.pk) if plan else {}
        for op, info in sorted(actions.items(), key=lambda kv: _libelle_action(kv[0], codes)):
            suivi, ou = [], []
            if info['annees']:
                suivi.append(f"suivi saisi en {_annees(info['annees'])}")
                ou.append(OU_ACTION)
            if info['global']:
                suivi.append("niveau de réalisation global forcé")
                ou.append(OU_ACTION_GLOBAL)
            elements.append({'type': 'action', 'libelle': _libelle_action(op, codes),
                             'suivi': ' ; '.join(suivi), 'ou': ' ; '.join(ou)})
    for met, mesures in sorted(metriques.items(), key=lambda kv: kv[0].nom_metrique or ''):
        n = len(mesures)
        annees = _annees(m.date_mesure.year for m in mesures if m.date_mesure)
        indicateur = met.id_indicateur
        elements.append({
            'type': 'metrique',
            'libelle': f"Métrique « {met.nom_metrique} »"
                       + (f" (indicateur « {indicateur.nom_indicateur} »)" if indicateur else ''),
            'suivi': f"{n} mesure{'s' if n > 1 else ''}" + (f" ({annees})" if annees else ''),
            'ou': OU_INDICATEUR,
        })
    for ind, info in sorted(indicateurs.items(), key=lambda kv: kv[0].nom_indicateur or ''):
        suivi, ou = [], []
        if info['annees']:
            suivi.append(f"score saisi pour {_annees(info['annees'])}")
            ou.append(OU_INDICATEUR)
        if info['global']:
            suivi.append("évaluation globale forcée")
            ou.append(OU_INDICATEUR_GLOBAL)
        elements.append({'type': 'indicateur', 'libelle': f"Indicateur « {ind.nom_indicateur} »",
                         'suivi': ' ; '.join(suivi), 'ou': ' ; '.join(ou)})
    return elements


def libelle_objet(instance):
    for champ in ('nom_metrique', 'nom_indicateur', 'libelle', 'intitule_court'):
        valeur = getattr(instance, champ, None)
        if valeur:
            return str(valeur)
    return str(instance)


def refuser_si_suivi(instance):
    """Lève ``SuppressionBloqueeParLeSuivi`` (409) si supprimer ``instance``
    effacerait du suivi saisi."""
    elements = suivi_emporte(instance)
    if not elements:
        return
    raise SuppressionBloqueeParLeSuivi({
        'code': CODE,
        'detail': (f"« {libelle_objet(instance)} » ne peut pas être supprimé : du suivi est "
                   "saisi sur ce qu'il contient, et il serait effacé avec lui. Effacez "
                   "d'abord le suivi des éléments ci-dessous, puis recommencez la suppression."),
        'elements': elements,
    })


class SuppressionSansPerteDeSuiviMixin:
    """ViewSets de l'arborescence : une suppression qui emporterait du suivi
    saisi est refusée (409), avec ce qu'il faut effacer d'abord (#829)."""

    def perform_destroy(self, instance):
        refuser_si_suivi(instance)
        super().perform_destroy(instance)
