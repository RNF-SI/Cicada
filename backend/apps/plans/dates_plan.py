"""#954 — Changer les dates d'un plan qui a déjà des actions.

La programmation des actions est rangée par année (``OperationAnnee``). Changer
les dates du plan ne la touchait pas : l'ancienne première année restait dans
la fiche action, à côté des nouvelles. Au changement de dates, deux choix :

- **décaler** (``decaler``) : toute la programmation avance (ou recule) du
  décalage de la première année ; si la durée change aussi, les années
  ajoutées en fin restent vides ;
- **ne pas décaler** (``conserver``) : chaque année garde sa programmation.

Dans les deux cas, une année de programmation qui tombe hors des nouvelles
dates est effacée (l'écran dit avant ce qui sera perdu). Sans décalage de la
première année, les deux choix reviennent au même : rien n'est demandé.

Le suivi est un fait daté : il ne se déplace pas. Celui des années touchées
est effacé, après confirmation (``?effacer_suivi=1``, comme #919), et le
journal du plan en garde la liste :

- avec décalage, toutes les années bougent : réalisé et planification annuelle
  de toutes les actions, mesures et scores des indicateurs sur les anciennes
  dates du plan ;
- sans décalage : réalisé des années effacées, planification annuelle qui porte
  sur une année hors des nouvelles dates, mesures et scores des années qui
  sortent du plan.

Une mesure prise hors des anciennes dates (état initial avant le plan) n'est
jamais touchée. Les dates ne changent que sur un brouillon (verrou #248).
"""
from collections import defaultdict
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Q
from rest_framework import serializers, status
from rest_framework.exceptions import APIException

DECALER = 'decaler'
CONSERVER = 'conserver'
MODES = (DECALER, CONSERVER)
#: Clé du corps de la modification du plan qui porte le choix.
CHAMP_MODE = 'programmation_dates'
CODE_SUIVI = 'dates_effacent_suivi'


class ChangementDatesRefuse(APIException):
    """409 : le changement effacerait du suivi, sans confirmation. Pas de clé
    ``confirmation`` : la fenêtre des dates confirme elle-même, avant
    l'envoi ; l'intercepteur des suppressions (#919) ne s'en mêle pas."""
    status_code = status.HTTP_409_CONFLICT
    default_code = CODE_SUIVI


def _plage(debut, fin, extension):
    if not debut or not fin:
        return None
    return debut, fin + (extension or 0)


def _dans(annee, plage):
    return plage[0] <= annee <= plage[1]


def _porte_une_valeur(valeur):
    """Une saisie, pas une case laissée vide (0, False, chaîne vide, {} …)."""
    if isinstance(valeur, dict):
        return any(_porte_une_valeur(v) for v in valeur.values())
    if isinstance(valeur, (list, tuple)):
        return any(_porte_une_valeur(v) for v in valeur)
    return valeur not in (None, '', False, 0)


def _champs_saisis(objet, ignores=(), booleens=True):
    from django.db import models

    for champ in objet._meta.concrete_fields:
        if champ.primary_key or champ.is_relation or champ.attname in ignores:
            continue
        if not booleens and isinstance(champ, models.BooleanField):
            continue
        if _porte_une_valeur(getattr(objet, champ.attname)):
            return True
    return False


def programmation_saisie(oa):
    """L'année de programmation porte-t-elle une saisie (périodicité, montant,
    jours, commentaire, emprise…), sur elle ou ses lignes par organisme / poste ?
    Les cases que la fiche action crée vides pour chaque année n'en sont pas."""
    if _champs_saisis(oa, ignores=('annee',)):
        return True
    # Lignes : leurs booléens (financé…) ont une valeur par défaut, ce n'est pas une saisie.
    return any(_champs_saisis(ligne, booleens=False)
               for ligne in list(oa.organismes.all()) + list(oa.rh_lignes.all()))


@dataclass
class Changement:
    """Effet d'un changement de dates sur le contenu d'un plan."""
    plan: object
    ancienne: tuple
    nouvelle: tuple
    mode: str
    #: Années de programmation : {id_operation_annee: nouvelle année ou None (effacée)}.
    annees: dict = field(default_factory=dict)
    #: Années de programmation effacées qui portent une saisie : {action: {années}}.
    programmation_perdue: dict = field(default_factory=lambda: defaultdict(set))
    lignes_suivi: dict = field(default_factory=dict)
    ajustements: list = field(default_factory=list)
    a_de_la_programmation: bool = False
    #: Suivi effacé, relevé au contrôle (``preparer``) pour le journal.
    elements_suivi: list = None

    @property
    def decalage(self):
        return self.nouvelle[0] - self.ancienne[0] if self.mode == DECALER else 0

    def suivi(self):
        """Suivi effacé, au format de ``suivi_porte._elements`` (+ planification)."""
        from .suivi_porte import _annees, _elements, _libelle_action

        elements = _elements(self.lignes_suivi, self.plan)
        par_action = defaultdict(set)
        for aj in self.ajustements:
            par_action[aj.id_operation].add(aj.annee)
        if par_action:
            codes = self._codes()
            for op, annees in sorted(par_action.items(), key=lambda kv: _libelle_action(kv[0], codes)):
                elements.append({'type': 'planification', 'libelle': _libelle_action(op, codes),
                                 'suivi': f"planification annuelle de {_annees(annees)}", 'ou': ''})
        for e in elements:
            e['ou'] = ''  # rien à effacer à la main : la confirmation l'efface
        return elements

    def _codes(self):
        from .serializers_operations import compute_operation_codes_for_plan
        return compute_operation_codes_for_plan(self.plan.pk)

    def programmation(self):
        from .suivi_porte import _annees, _libelle_action
        codes = self._codes() if self.programmation_perdue else {}
        return [{'libelle': _libelle_action(op, codes), 'annees': _annees(annees)}
                for op, annees in sorted(self.programmation_perdue.items(),
                                         key=lambda kv: _libelle_action(kv[0], codes))]

    def resume(self, suivi_visible=True):
        """Ce que l'écran montre avant de confirmer."""
        suivi = self.suivi()
        return {
            'decalage': self.decalage,
            'programmation_perdue': self.programmation(),
            'suivi': suivi if suivi_visible else [],
            'suivi_masque': bool(suivi) and not suivi_visible,
            'porte_du_suivi': bool(suivi),
        }


def analyser(plan, annee_debut, annee_fin, mode):
    """Calcule ce que deviennent programmation et suivi si ``plan`` passe à
    ``annee_debut``–``annee_fin`` avec ``mode``. Ne modifie rien."""
    from .models_indicateurs import IndicateurMesure, Mesure
    from .models_operations import (
        OperationAnnee, RealisationOperationAnnee, RealisationOperationAnneeOrganisme,
    )
    from .models_planification import AjustementAnnuel
    from .suivi_version import modeles, objets_du_plan

    ancienne = _plage(plan.annee_debut, plan.annee_fin, plan.annees_extension)
    nouvelle = _plage(annee_debut, annee_fin, plan.annees_extension)
    ch = Changement(plan, ancienne, nouvelle, mode)
    if not ancienne or not nouvelle or ancienne == nouvelle:
        return ch
    delta = ch.decalage
    o = objets_du_plan(plan.pk, modeles())
    ops = o['operation']

    oas = list(OperationAnnee.objects.filter(id_operation_id__in=ops, annee__isnull=False)
               .select_related('id_operation')
               .prefetch_related('organismes', 'rh_lignes'))
    ch.a_de_la_programmation = any(programmation_saisie(oa) for oa in oas)
    touchees = []  # années dont le réalisé est effacé (déplacées ou effacées)
    for oa in oas:
        cible = oa.annee + delta
        garde = _dans(cible, nouvelle)
        ch.annees[oa.pk] = cible if garde else None
        if not garde and programmation_saisie(oa):
            ch.programmation_perdue[oa.id_operation].add(oa.annee)
        if not garde or delta:
            touchees.append(oa.pk)

    ch.lignes_suivi = {
        RealisationOperationAnnee: list(RealisationOperationAnnee.objects.filter(
            id_operation_annee_id__in=touchees).select_related('id_operation_annee__id_operation')),
        RealisationOperationAnneeOrganisme: list(RealisationOperationAnneeOrganisme.objects.filter(
            id_operation_annee_organisme__id_operation_annee_id__in=touchees)
            .select_related('id_operation_annee_organisme__id_operation_annee__id_operation')),
    }
    ajustements = AjustementAnnuel.objects.filter(id_operation_id__in=ops).select_related('id_operation')
    if not delta:
        hors = (~Q(annee__range=nouvelle)
                | (Q(annee_report__isnull=False) & ~Q(annee_report__range=nouvelle))
                | (Q(report_de__isnull=False) & ~Q(report_de__range=nouvelle)))
        ajustements = ajustements.filter(hors)
    ch.ajustements = list(ajustements)

    # Indicateurs : les années des anciennes dates qui bougent (toutes, avec
    # décalage) ou qui sortent du plan. Jamais une mesure hors des anciennes dates.
    if delta:
        annees_ind = set(range(ancienne[0], ancienne[1] + 1))
    else:
        annees_ind = {a for a in range(ancienne[0], ancienne[1] + 1) if not _dans(a, nouvelle)}
    ch.lignes_suivi[Mesure] = list(Mesure.objects.filter(
        id_metrique_id__in=o['metrique'], date_mesure__year__in=annees_ind)
        .select_related('id_metrique__id_indicateur')) if annees_ind else []
    ch.lignes_suivi[IndicateurMesure] = list(IndicateurMesure.objects.filter(
        id_indicateur_id__in=o['indicateur'], annee__in=annees_ind)
        .select_related('id_indicateur')) if annees_ind else []
    return ch


def choix_requis(plan, annee_debut, annee_fin):
    """Le choix décaler / ne pas décaler a-t-il un effet ? Seulement si la
    première année change et qu'une action porte de la programmation saisie."""
    if not plan.annee_debut or not annee_debut or plan.annee_debut == annee_debut:
        return False
    return analyser(plan, annee_debut, annee_fin, DECALER).a_de_la_programmation


def apercu(plan, annee_debut, annee_fin, user):
    """Réponse de ``apercu-dates`` : l'effet de chaque choix."""
    from .access import has_global_plan_access, user_can_access_suivi

    suivi_visible = has_global_plan_access(user) or user_can_access_suivi(user, plan, lecture=True)
    requis = choix_requis(plan, annee_debut, annee_fin)
    modes = (DECALER, CONSERVER) if requis else (CONSERVER,)
    return {
        'choix_requis': requis,
        'modes': {m: analyser(plan, annee_debut, annee_fin, m).resume(suivi_visible) for m in modes},
    }


def preparer(plan, donnees, request):
    """Avant d'enregistrer une modification du plan : contrôle le choix et la
    confirmation (400 / 403 / 409). Rend le ``Changement`` à appliquer après
    l'enregistrement, ou ``None`` si les dates ne changent pas."""
    debut = donnees.get('annee_debut', plan.annee_debut)
    fin = donnees.get('annee_fin', plan.annee_fin)
    if (debut, fin) == (plan.annee_debut, plan.annee_fin):
        return None
    mode = request.data.get(CHAMP_MODE) or None
    if mode is not None and mode not in MODES:
        raise serializers.ValidationError({CHAMP_MODE: [f"Choix inconnu : {mode}."]})
    if mode is None:
        if choix_requis(plan, debut, fin):
            raise serializers.ValidationError({CHAMP_MODE: [
                "La première année du plan change : choisissez de décaler ou non "
                "la programmation des actions."]})
        mode = CONSERVER
    ch = analyser(plan, debut, fin, mode)
    suivi = ch.suivi()
    if suivi:
        from .access import has_global_plan_access, user_can_access_suivi
        from .suivi_porte import confirmation_donnee

        user = request.user
        if not (has_global_plan_access(user) or user_can_access_suivi(user, plan)):
            raise ChangementDatesRefuse({
                'code': CODE_SUIVI,
                'detail': ("Ces dates effaceraient du suivi saisi sur le plan : seuls ses "
                           "référents et gestionnaires peuvent les changer."),
                'elements': [],
            })
        if not confirmation_donnee(request):
            raise ChangementDatesRefuse({
                'code': CODE_SUIVI,
                'detail': ("Ces dates effaceront définitivement le suivi saisi des éléments "
                           "ci-dessous. Confirmez pour continuer."),
                'elements': suivi,
            })
    ch.elements_suivi = suivi
    return ch


@transaction.atomic
def appliquer(ch, acteur=None):
    """Efface le suivi touché, efface ou déplace les années de programmation."""
    from .models_indicateurs import IndicateurMesure, Mesure
    from .models_operations import Operation, OperationAnnee
    from .models_planification import AjustementAnnuel

    for modele, objets in ch.lignes_suivi.items():
        if objets:
            modele.objects.filter(pk__in=[o.pk for o in objets]).delete()
    if ch.ajustements:
        AjustementAnnuel.objects.filter(pk__in=[a.pk for a in ch.ajustements]).delete()
    effacees = [pk for pk, cible in ch.annees.items() if cible is None]
    OperationAnnee.objects.filter(pk__in=effacees).delete()

    delta = ch.decalage
    if delta:
        deplacees = [(pk, cible) for pk, cible in ch.annees.items() if cible is not None]
        # Dans le sens du décalage : la place visée est déjà libérée (une seule
        # année par action et par an).
        for pk, cible in sorted(deplacees, key=lambda t: t[1], reverse=delta > 0):
            OperationAnnee.objects.filter(pk=pk).update(annee=cible)
        ops = Operation.objects.filter(operation_annees__pk__in=[pk for pk, _ in deplacees]).distinct()
        for op in ops:
            champs = {}
            if op.annee_min is not None:
                champs['annee_min'] = op.annee_min + delta
            if op.annee_max is not None:
                champs['annee_max'] = op.annee_max + delta
            if champs:
                Operation.objects.filter(pk=op.pk).update(**champs)
    _journaliser(ch, acteur)
    return ch


def _journaliser(ch, acteur):
    from apps.core.services import ActivityService

    elements = ch.elements_suivi if ch.elements_suivi is not None else ch.suivi()
    perdue = ch.programmation()
    if not (ch.decalage or perdue or elements):
        return
    a, n = ch.ancienne, ch.nouvelle
    morceaux = [f"Dates du plan : {a[0]}-{a[1]} → {n[0]}-{n[1]}"]
    if ch.decalage:
        morceaux.append(f"programmation décalée de {ch.decalage:+d} an{'s' if abs(ch.decalage) > 1 else ''}")
    else:
        morceaux.append("programmation non décalée")
    if perdue:
        morceaux.append(f"programmation effacée sur {len(perdue)} action{'s' if len(perdue) > 1 else ''}")
    if elements:
        morceaux.append(f"suivi effacé sur {len(elements)} élément{'s' if len(elements) > 1 else ''}")
    ActivityService.log_plan_activity(
        ch.plan, 'update', acteur, ' ; '.join(morceaux) + '.',
        metadata={
            'dates': {'avant': list(a), 'apres': list(n)},
            'mode': ch.mode, 'decalage': ch.decalage,
            'programmation_effacee': perdue,
            'suivi_efface': [{'type': str(e['type']), 'libelle': str(e['libelle']),
                              'suivi': str(e['suivi'])} for e in elements],
        },
    )
