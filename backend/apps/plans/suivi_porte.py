"""#829 — Supprimer un élément de l'arborescence n'emporte jamais de suivi
saisi sans que l'utilisateur l'ait vu et confirmé (#919).

Un plan validé peut repasser en brouillon : son arborescence redevient
modifiable alors qu'elle porte le suivi (réalisations des actions, mesures,
scores des indicateurs) — depuis #803, tout le suivi du rang. Supprimer une
action, une métrique ou l'un de leurs parents l'effaçait en cascade, sans un mot.

La suppression est refusée (409 ``porte_du_suivi``) tant que ce qu'elle
emporterait contient du suivi réalisé, avec la liste de ce suivi. Ce qui sera
supprimé est lu par le ``Collector`` de Django : exactement les lignes de la
cascade, à tout niveau.

#919 — sur un brouillon, ce refus se **confirme** : la réponse porte
``confirmation``, le nom du paramètre d'URL à renvoyer (``?effacer_suivi=1``).
Confirmée, la suppression part avec son suivi — actions suivies qu'elle
laisserait sans rattachement comprises (#885) — et le journal d'activité du
plan garde la liste de ce qui a été effacé. La confirmation ne donne aucun
droit : droit d'écrire le plan et verrou brouillon s'appliquent avant. Le
remplacement de toute l'arborescence par import (#907) ne se confirme pas.

Le prévu (programmation, ajustements de la planification annuelle #794) n'est
pas du suivi : il part avec l'action, comme avant.
"""
from collections import defaultdict

from django.db import router
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
from rest_framework import status
from rest_framework.exceptions import APIException

CODE = 'porte_du_suivi'
#: #919 — paramètre d'URL qui confirme une suppression emportant du suivi.
PARAMETRE_CONFIRMATION = 'effacer_suivi'


def confirmation_donnee(request) -> bool:
    """La requête confirme-t-elle l'effacement du suivi (``?effacer_suivi=1``) ?"""
    valeur = getattr(request, 'query_params', {}).get(PARAMETRE_CONFIRMATION, '')
    return str(valeur).strip().lower() in ('1', 'true', 'oui')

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


def _orphelins_par_signal(lignes):
    """#832 — Ce que les signaux de nettoyage (`signals.py`) supprimeraient en
    plus de la cascade : facteurs d'influence dont toutes les liaisons à un
    enjeu partent, OO dont toutes les pressions partent (sans enjeu direct),
    indicateurs de réponse dont toutes les actions partent (#970). Le
    ``Collector`` ne suit que les clés étrangères : sans ce relevé, la garde
    ne verrait pas le suivi du sous-arbre de ces objets."""
    from .models_enjeux import CorFacteurEnjeu, CorOoPression, FacteurInfluence, ObjectifOperationnel

    nouveaux = []
    liaisons = {l.pk for l in lignes.get(CorFacteurEnjeu, [])}
    if liaisons:
        deja = {f.pk for f in lignes.get(FacteurInfluence, [])}
        ids = set(CorFacteurEnjeu.objects.filter(pk__in=liaisons)
                  .values_list('id_facteur_influence_id', flat=True)) - deja
        restants = set(CorFacteurEnjeu.objects.filter(id_facteur_influence_id__in=ids)
                       .exclude(pk__in=liaisons).values_list('id_facteur_influence_id', flat=True))
        nouveaux.extend(FacteurInfluence.objects.filter(pk__in=ids - restants))
    liaisons = {l.pk for l in lignes.get(CorOoPression, [])}
    if liaisons:
        deja = {o.pk for o in lignes.get(ObjectifOperationnel, [])}
        ids = set(CorOoPression.objects.filter(pk__in=liaisons).values_list('id_oo_id', flat=True)) - deja
        restants = set(CorOoPression.objects.filter(id_oo_id__in=ids)
                       .exclude(pk__in=liaisons).values_list('id_oo_id', flat=True))
        nouveaux.extend(ObjectifOperationnel.objects.filter(pk__in=ids - restants, id_enjeu__isnull=True))
    # #970 — indicateurs de réponse dont toutes les actions partent.
    from .indicateurs_reponse import de_ces_actions
    from .models_indicateurs import Indicateur
    from .models_operations import Operation

    actions = {o.pk for o in lignes.get(Operation, [])}
    if actions:
        deja = {i.pk for i in lignes.get(Indicateur, [])}
        nouveaux.extend(de_ces_actions(actions).exclude(pk__in=deja))
    return nouveaux


def _lignes_emportees(*lots):
    """{modèle: [objets]} que la suppression de ces lots effacerait, signaux de
    nettoyage compris (#832). Un lot est une liste (ou un queryset) d'objets
    d'un même modèle."""
    lots = [lot for lot in (list(lot) for lot in lots) if lot]
    if not lots:
        return {}
    collector = Collector(using=router.db_for_write(type(lots[0][0])))

    def lignes_collectees():
        lignes = defaultdict(list)
        for modele, objets in collector.data.items():
            lignes[modele].extend(objets)
        for queryset in collector.fast_deletes:
            lignes[queryset.model].extend(queryset)
        return lignes

    try:
        for lot in lots:
            collector.collect(lot)
        # Point fixe : un facteur orphelin emporte des pressions, donc des
        # liaisons d'OO, qui peuvent rendre des OO orphelins à leur tour.
        while True:
            lignes = lignes_collectees()
            orphelins = _orphelins_par_signal(lignes)
            if not orphelins:
                return lignes
            for modele in {type(o) for o in orphelins}:
                collector.collect([o for o in orphelins if type(o) is modele])
    except (ProtectedError, RestrictedError):
        return {}  # la suppression sera refusée de toute façon


def actions_detachees(lignes):
    """#885 — Actions que la suppression laisserait sans rattachement au plan.

    Une action tient à l'arborescence par ses métriques (plusieurs-à-plusieurs) :
    supprimer la dernière, ou un de ses parents, ne la supprime pas, elle
    devient orpheline, invisible partout avec son suivi. Sont détachées les
    actions liées à une métrique supprimée, non supprimées elles-mêmes, sans
    autre métrique, et qu'aucun suivi du plan ne rattache.
    """
    from .models_indicateurs import Metrique
    from .models_operations import Operation

    supprimees = {m.pk for m in lignes.get(Metrique, [])}
    if not supprimees:
        return []
    deja = {o.pk for o in lignes.get(Operation, [])}
    detachees = []
    for op in (Operation.objects.filter(metriques__in=supprimees).exclude(pk__in=deja)
               .distinct().select_related('id_suivi').prefetch_related('metriques')):
        if any(m.pk not in supprimees for m in op.metriques.all()):
            continue
        if op.id_suivi_id and op.id_suivi.id_pg_id:
            continue  # encore rattachée au plan par son suivi
        detachees.append(op)
    return detachees


def _avec_actions_detachees(lignes):
    """Ajoute à ``lignes`` ce que contiennent les actions détachées (leur suivi)."""
    detachees = actions_detachees(lignes)
    if detachees:
        for modele, objets in _lignes_emportees(detachees).items():
            lignes[modele].extend(objets)
    return detachees


def _annees(valeurs):
    return ', '.join(str(a) for a in sorted({a for a in valeurs if a is not None}))


def _libelle_action(op, codes):
    code = codes.get(op.pk) or op.code_operation or ''
    return ' — '.join(x for x in (f'Action {code}'.strip() if code else 'Action', op.libelle or '') if x)


def suivi_emporte(instance):
    """Éléments dont le suivi serait effacé avec ``instance`` : liste de
    ``{type, libelle, suivi, ou}`` (vide : rien de suivi n'est emporté)."""
    plan = instance.get_plan_de_gestion() if hasattr(instance, 'get_plan_de_gestion') else None
    lignes = _lignes_emportees([instance])
    _avec_actions_detachees(lignes)  # #885 — leur suivi disparaîtrait aussi
    return _elements(lignes, plan)


def suivi_emporte_par_remplacement(plan, lots):
    """#907 — Suivi que ferait disparaître le remplacement de toute
    l'arborescence de ``plan`` (``lots`` : ce que la purge supprime).

    Deux pertes : ce que la cascade efface (mesures, scores des indicateurs),
    et les actions suivies que la purge **détache** sans les effacer — une
    action ne tient au plan que par ses métriques, elle n'apparaîtrait plus
    nulle part (#885)."""
    lignes = _lignes_emportees(*lots)
    _avec_actions_detachees(lignes)
    return _elements(lignes, plan)


def _elements(lignes, plan):
    from .models_indicateurs import IndicateurMesure, IndicateurRealisationGlobale, Mesure
    from .models_operations import (
        OperationRealisationGlobale, RealisationOperationAnnee,
        RealisationOperationAnneeOrganisme,
    )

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
        if (met.nom_metrique or '').strip() or not indicateur:
            libelle = (f"Métrique « {met.nom_metrique} »"
                       + (f" (indicateur « {indicateur.nom_indicateur} »)" if indicateur else ''))
        else:
            # #970 — la métrique d'un indicateur de réponse n'a souvent pas de nom.
            libelle = f"Indicateur « {indicateur.nom_indicateur} »"
        elements.append({
            'type': 'metrique',
            'libelle': libelle,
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


def suivi_du_plan(plan):
    """#940 — Suivi saisi sur les objets de ``plan`` (actions, métriques,
    indicateurs), au format de :func:`_elements`. Appelé après
    ``rendre_suivi()`` : ce qui reste partirait avec le plan."""
    from .models_indicateurs import IndicateurMesure, IndicateurRealisationGlobale, Mesure
    from .models_operations import (
        OperationRealisationGlobale, RealisationOperationAnnee,
        RealisationOperationAnneeOrganisme,
    )
    from .suivi_version import modeles, objets_du_plan

    o = objets_du_plan(plan.pk, modeles())
    ops, inds = o['operation'], o['indicateur']
    lignes = {
        RealisationOperationAnnee: list(RealisationOperationAnnee._base_manager.filter(
            id_operation_annee__id_operation_id__in=ops)
            .select_related('id_operation_annee__id_operation')),
        RealisationOperationAnneeOrganisme: list(RealisationOperationAnneeOrganisme._base_manager.filter(
            id_operation_annee_organisme__id_operation_annee__id_operation_id__in=ops)
            .select_related('id_operation_annee_organisme__id_operation_annee__id_operation')),
        OperationRealisationGlobale: list(OperationRealisationGlobale._base_manager.filter(
            id_operation_id__in=ops).select_related('id_operation')),
        Mesure: list(Mesure._base_manager.filter(id_metrique_id__in=o['metrique'])
                     .select_related('id_metrique__id_indicateur')),
        IndicateurMesure: list(IndicateurMesure._base_manager.filter(id_indicateur_id__in=inds)
                               .select_related('id_indicateur')),
        IndicateurRealisationGlobale: list(IndicateurRealisationGlobale._base_manager.filter(
            id_indicateur_id__in=inds).select_related('id_indicateur')),
    }
    return _elements(lignes, plan)


def refuser_suppression_plan_si_suivi(plan, confirme=False):
    """#940 — Lève ``SuppressionBloqueeParLeSuivi`` (409) si supprimer ``plan``
    effacerait du suivi qu'aucune autre version ne reprend, sans confirmation
    (``?effacer_suivi=1``). À appeler dans la transaction de la suppression,
    après ``rendre_suivi()`` : le refus annule aussi ce dernier."""
    elements = suivi_du_plan(plan)
    if not elements or confirme:
        return
    for element in elements:
        element['ou'] = ''  # le plan disparaît : il n'y a rien à effacer avant
    raise SuppressionBloqueeParLeSuivi({
        'code': CODE,
        'statut_plan': plan.statut,
        'elements': elements,
        'confirmation': PARAMETRE_CONFIRMATION,
        'detail': (
            f"Le plan « {plan.nom} » porte du suivi saisi qu'aucune autre version ne "
            "reprend. Le supprimer effacera définitivement le suivi des éléments "
            "ci-dessous."),
    })


def libelle_objet(instance):
    for champ in ('nom_metrique', 'nom_indicateur', 'libelle', 'intitule_court'):
        valeur = getattr(instance, champ, None)
        if valeur:
            return str(valeur)
    return str(instance)


def refuser_si_suivi(instance, confirme=False, acteur=None):
    """Lève ``SuppressionBloqueeParLeSuivi`` (409) si supprimer ``instance``
    effacerait du suivi saisi, ou détacherait une action suivie (#885), sans
    que l'utilisateur l'ait confirmé (#919).

    Sinon, rend les actions que la suppression détacherait : à supprimer avec
    ``instance`` (:func:`supprimer_sans_orphelines`). Sans suivi emporté, ce
    sont des actions sans suivi ; après confirmation, les actions suivies en
    font partie — elles ne restent pas, invisibles, avec leur suivi."""
    elements = suivi_emporte(instance)
    if not elements:
        return actions_detachees(_lignes_emportees([instance]))
    plan = instance.get_plan_de_gestion() if hasattr(instance, 'get_plan_de_gestion') else None
    brouillon = plan is not None and plan.statut == 'draft'
    for element in elements:
        if brouillon:
            # #901 — sur un brouillon, le suivi ne s'efface pas depuis l'écran.
            element['ou'] = ''
    if brouillon and confirme:
        _journaliser_suivi_efface(instance, plan, elements, acteur)
        return actions_detachees(_lignes_emportees([instance]))
    corps = {
        'code': CODE,
        # Chaîne, pas booléen : DRF convertit en texte les valeurs du détail.
        'statut_plan': plan.statut if plan is not None else '',
        'elements': elements,
    }
    if brouillon:
        # #919 — un élément ne se supprime que sur un brouillon : la
        # suppression se confirme, au vu du suivi qu'elle efface. L'autre
        # voie reste dite (#901) : une nouvelle version du plan garde le suivi.
        corps['confirmation'] = PARAMETRE_CONFIRMATION
        corps['detail'] = (
            f"« {libelle_objet(instance)} » porte du suivi saisi. Le supprimer effacera "
            "définitivement le suivi des éléments ci-dessous. Pour garder ce suivi, faites "
            "plutôt la suppression dans une nouvelle version du plan : son brouillon ne porte "
            "pas encore le suivi, et le suivi des éléments retirés reste consultable sur la "
            "version actuelle.")
    else:
        corps['detail'] = (
            f"« {libelle_objet(instance)} » ne peut pas être supprimé : du suivi est "
            "saisi sur ce qu'il contient, et il serait effacé avec lui. Effacez "
            "d'abord le suivi des éléments ci-dessous, puis recommencez la suppression.")
    raise SuppressionBloqueeParLeSuivi(corps)


def _journaliser_suivi_efface(instance, plan, elements, acteur):
    """#919 — Trace au journal du plan : l'élément supprimé et le suivi effacé
    avec lui, qu'aucun écran ne montrera plus."""
    from apps.core.services import ActivityService

    nom = libelle_objet(instance)
    ActivityService.log_plan_activity(
        plan, 'delete', acteur,
        f"« {nom} » supprimé avec le suivi saisi sur ce qu'il contenait "
        f"({len(elements)} élément{'s' if len(elements) > 1 else ''} suivi"
        f"{'s' if len(elements) > 1 else ''}).",
        metadata={
            'element_supprime': {'type': type(instance).__name__, 'id': instance.pk, 'libelle': nom},
            'suivi_efface': [
                {'type': str(e['type']), 'libelle': str(e['libelle']), 'suivi': str(e['suivi'])}
                for e in elements],
        },
    )


def refuser_remplacement_si_suivi(plan, lots):
    """#907 — Lève ``SuppressionBloqueeParLeSuivi`` (409) si remplacer toute
    l'arborescence de ``plan`` ferait disparaître du suivi saisi."""
    elements = suivi_emporte_par_remplacement(plan, lots)
    if not elements:
        return
    raise SuppressionBloqueeParLeSuivi({
        'code': CODE,
        'detail': ("L'arborescence de ce plan ne peut pas être remplacée : du suivi est saisi "
                   "sur ce qu'elle contient, et il disparaîtrait avec elle. Ajoutez le contenu "
                   "du fichier à l'existant, ou remplacez l'arborescence dans une nouvelle version "
                   "du plan, dont le brouillon ne porte pas encore le suivi."),
        'elements': elements,
    })


def reattacher_partages(instance):
    """#832 — Avant de supprimer ``instance`` : un enfant **partagé** (#585)
    dont le parent porteur partirait, mais qui reste lié à un autre parent qui
    survit, change de porteur au lieu de partir avec lui.

    - un résultat attendu dont l'OO porteur part, lié (``CorRaOo``) à un OO qui reste ;
    - un niveau d'exigence dont l'OLT porteur part, lié (``CorNeOlt``, #963) à
      un OLT qui reste ;
    - un indicateur dont le NE ou le RA porteur part, lié à un NE ou un RA qui reste ;
    - un OO de FCR (``id_enjeu``) dont l'enjeu part, encore rattaché par des
      pressions qui restent : il perd son enjeu direct, pas son existence.

    Le ``Collector`` de Django arrête la liste de ce qu'il supprime avant tout
    signal : le rattachement doit précéder l'appel à ``delete()``. Rend le nombre
    d'enfants rattachés ailleurs."""
    from .models_enjeux import (
        CorNeOlt, CorOoPression, CorRaOo, Enjeu, NiveauExigence, ObjectifLongTerme,
        ObjectifOperationnel, Pression, ResultatAttendu,
    )
    from .models_indicateurs import CorIndicateurNe, CorIndicateurRa, Indicateur

    total = 0
    for _ in range(10):  # chaque rattachement peut en sauver d'autres
        lignes = _lignes_emportees([instance])
        ids = {modele: {o.pk for o in lignes.get(modele, [])}
               for modele in (Enjeu, Pression, ObjectifOperationnel, ResultatAttendu,
                              ObjectifLongTerme, NiveauExigence, Indicateur)}
        faits = 0
        for ra in ResultatAttendu.objects.filter(pk__in=ids[ResultatAttendu],
                                                 id_oo__in=ids[ObjectifOperationnel]):
            autre = (CorRaOo.objects.filter(id_ra=ra).exclude(id_oo__in=ids[ObjectifOperationnel])
                     .order_by('ordre', 'pk').first())
            if autre:
                ResultatAttendu.objects.filter(pk=ra.pk).update(id_oo=autre.id_oo_id)
                faits += 1
        for ne in NiveauExigence.objects.filter(pk__in=ids[NiveauExigence],
                                                id_olt__in=ids[ObjectifLongTerme]):
            autre = (CorNeOlt.objects.filter(id_ne=ne).exclude(id_olt__in=ids[ObjectifLongTerme])
                     .order_by('ordre', 'pk').first())
            if autre:
                NiveauExigence.objects.filter(pk=ne.pk).update(id_olt=autre.id_olt_id)
                faits += 1
        for ind in Indicateur.objects.filter(pk__in=ids[Indicateur]):
            porteur_part = (ind.id_ne_id in ids[NiveauExigence]
                            or ind.id_resultat_attendu_id in ids[ResultatAttendu])
            if not porteur_part:
                continue
            ne = (CorIndicateurNe.objects.filter(id_indicateur=ind)
                  .exclude(id_ne__in=ids[NiveauExigence]).order_by('ordre', 'pk').first())
            ra = (CorIndicateurRa.objects.filter(id_indicateur=ind)
                  .exclude(id_resultat_attendu__in=ids[ResultatAttendu]).order_by('ordre', 'pk').first())
            if ne:
                Indicateur.objects.filter(pk=ind.pk).update(id_ne=ne.id_ne_id, id_resultat_attendu=None)
                faits += 1
            elif ra:
                Indicateur.objects.filter(pk=ind.pk).update(
                    id_resultat_attendu=ra.id_resultat_attendu_id, id_ne=None)
                faits += 1
        for oo in ObjectifOperationnel.objects.filter(pk__in=ids[ObjectifOperationnel],
                                                      id_enjeu__in=ids[Enjeu]):
            if (CorOoPression.objects.filter(id_oo=oo)
                    .exclude(id_pression__in=ids[Pression]).exists()):
                ObjectifOperationnel.objects.filter(pk=oo.pk).update(id_enjeu=None)
                faits += 1
        if not faits:
            return total
        total += faits
    return total


def supprimer_sans_orphelines(instance, supprimer=None, confirme=False, acteur=None):
    """Supprime ``instance`` après le contrôle de :func:`refuser_si_suivi`, avec
    les actions qu'elle laisserait sans rattachement (#885) : comme le reste de
    son contenu, elles partent avec elle. Les enfants partagés qui restent liés
    ailleurs changent d'abord de porteur (#832) ; un refus annule ce
    rattachement. ``confirme`` : l'effacement du suivi emporté est confirmé (#919)."""
    from django.db import transaction

    with transaction.atomic():
        reattacher_partages(instance)
        detachees = refuser_si_suivi(instance, confirme=confirme, acteur=acteur) or []
        (supprimer or instance.delete)()
        for op in detachees:
            op.delete()


class SuppressionSansPerteDeSuiviMixin:
    """ViewSets de l'arborescence : une suppression qui emporterait du suivi
    saisi, ou détacherait une action suivie, est refusée (409) avec la liste de
    ce suivi (#829, #885), tant qu'elle n'est pas confirmée par
    ``?effacer_suivi=1`` (#919). Les actions qu'elle laisserait orphelines
    partent avec elle."""

    def perform_destroy(self, instance):
        supprimer_sans_orphelines(
            instance,
            lambda: super(SuppressionSansPerteDeSuiviMixin, self).perform_destroy(instance),
            confirme=confirmation_donnee(self.request), acteur=self.request.user)
