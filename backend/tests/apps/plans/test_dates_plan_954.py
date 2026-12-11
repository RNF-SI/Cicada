"""#954 — Changer les dates d'un plan qui a déjà des actions.

Le plan complet du filet d'intégrité va de A-2 à A+3 (A = année courante) ;
ses deux actions sont programmées de A-1 à A+1, avec du réalisé en A-1 et A,
une planification annuelle en A+1 (PC-01) et des mesures en A-1 et A.
"""
import pytest
from rest_framework.test import APIClient

from apps.core.models import ActivityLog
from apps.plans.models import PlanGestion
from apps.plans.models_indicateurs import Mesure
from apps.plans.models_operations import (
    Operation, OperationAnnee, OperationAnneeOrganisme, OperationAnneeRH, RealisationOperationAnnee,
)
from apps.plans.models_planification import AjustementAnnuel
from tests.integrite.socle import construire_plan_complet, ecarts, inventaire

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _patch(pc, donnees, confirme=False):
    url = f'/api/plans/plans/{pc.plan.pk}/' + ('?effacer_suivi=1' if confirme else '')
    return _client(pc.referent).patch(url, donnees, format='json')


def _annees(action):
    return sorted(OperationAnnee.objects.filter(id_operation=action).values_list('annee', flat=True))


def _annees_mesures(pc):
    return sorted(m.date_mesure.year for m in Mesure.objects.filter(id_metrique=pc.metrique))


def test_decaler_sans_confirmation_est_refuse_et_ne_change_rien():
    pc = construire_plan_complet()
    a = pc.annee
    avant = inventaire()
    r = _patch(pc, {'annee_debut': a - 1, 'annee_fin': a + 4, 'programmation_dates': 'decaler'})
    assert r.status_code == 409, r.content[:400]
    corps = r.json()
    assert corps['code'] == 'dates_effacent_suivi'
    assert 'confirmation' not in corps  # la fenêtre des dates confirme elle-même (#919 non concerné)
    types = {e['type'] for e in corps['elements']}
    assert {'action', 'metrique', 'planification'} <= types, corps
    assert not ecarts(avant, inventaire())
    pc.plan.refresh_from_db()
    assert (pc.plan.annee_debut, pc.plan.annee_fin) == (a - 2, a + 3)


def test_decaler_confirme_deplace_la_programmation_et_efface_le_suivi():
    pc = construire_plan_complet()
    a = pc.annee
    lignes_org = OperationAnneeOrganisme.objects.filter(id_operation_annee__id_operation=pc.action).count()
    lignes_rh = OperationAnneeRH.objects.filter(id_operation_annee__id_operation=pc.action).count()
    r = _patch(pc, {'annee_debut': a - 1, 'annee_fin': a + 4, 'programmation_dates': 'decaler'},
               confirme=True)
    assert r.status_code == 200, r.content[:400]

    # Toute la programmation avance d'un an, avec ses lignes par organisme et par poste.
    assert _annees(pc.action) == [a, a + 1, a + 2]
    assert OperationAnneeOrganisme.objects.filter(
        id_operation_annee__id_operation=pc.action).count() == lignes_org
    assert OperationAnneeRH.objects.filter(id_operation_annee__id_operation=pc.action).count() == lignes_rh
    budget = OperationAnnee.objects.get(id_operation=pc.action, annee=a).budget
    assert budget is not None and float(budget) == 10000
    # La ligne de programmation globale (#735) ne bouge pas.
    assert OperationAnnee.tous.filter(id_operation=pc.action_globale, annee__isnull=True).exists()
    action = Operation.objects.get(pk=pc.action.pk)
    assert (action.annee_min, action.annee_max) == (a, a + 2)

    # Le suivi des années déplacées est effacé, pas déplacé.
    assert not RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation__in=[pc.action, pc.action_globale]).exists()
    assert not AjustementAnnuel.objects.filter(id_operation=pc.action).exists()
    assert _annees_mesures(pc) == []

    journal = ActivityLog.objects.filter(metadata__mode='decaler').get()
    assert journal.metadata['decalage'] == 1
    assert journal.metadata['suivi_efface']


def test_ne_pas_decaler_efface_seulement_les_annees_sorties():
    pc = construire_plan_complet()
    a = pc.annee
    r = _patch(pc, {'annee_debut': a, 'annee_fin': a + 5, 'programmation_dates': 'conserver'},
               confirme=True)
    assert r.status_code == 200, r.content[:400]
    # A-1 sort du plan : effacée avec son réalisé ; A et A+1 restent en place.
    assert _annees(pc.action) == [a, a + 1]
    assert RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation=pc.action, id_operation_annee__annee=a).exists()
    assert AjustementAnnuel.objects.filter(id_operation=pc.action, annee=a + 1).exists()
    assert _annees_mesures(pc) == [a]
    action = Operation.objects.get(pk=pc.action.pk)
    assert (action.annee_min, action.annee_max) == (a - 1, a + 1)


def test_premiere_annee_changee_sans_choix_est_refusee():
    pc = construire_plan_complet()
    a = pc.annee
    avant = inventaire()
    r = _patch(pc, {'annee_debut': a - 1, 'annee_fin': a + 4}, confirme=True)
    assert r.status_code == 400, r.content[:400]
    assert 'programmation_dates' in r.json()
    assert not ecarts(avant, inventaire())


def test_allonger_la_fin_ne_demande_rien_et_ne_touche_a_rien():
    pc = construire_plan_complet()
    a = pc.annee
    avant = inventaire()
    r = _patch(pc, {'annee_fin': a + 5})
    assert r.status_code == 200, r.content[:400]
    differences = ecarts(avant, inventaire())
    assert all('PlanGestion' in d or 'ActivityLog' in d for d in differences), differences


def test_raccourcir_sans_suivi_efface_la_programmation_sans_confirmation():
    """La programmation n'est pas du suivi : l'écran dit ce qui sera perdu,
    le serveur ne redemande pas."""
    pc = construire_plan_complet()
    a = pc.annee
    AjustementAnnuel.objects.all().delete()  # seul suivi porté par A+1
    r = _patch(pc, {'annee_fin': a})
    assert r.status_code == 200, r.content[:400]
    assert _annees(pc.action) == [a - 1, a]
    assert PlanGestion.objects.get(pk=pc.plan.pk).annee_fin == a


def test_apercu_decrit_les_deux_choix():
    pc = construire_plan_complet()
    a = pc.annee
    r = _client(pc.referent).get(
        f'/api/plans/plans/{pc.plan.pk}/apercu-dates/', {'debut': a, 'fin': a + 5})
    assert r.status_code == 200, r.content[:400]
    corps = r.json()
    assert corps['choix_requis'] is True
    conserver, decaler = corps['modes']['conserver'], corps['modes']['decaler']
    assert conserver['decalage'] == 0 and decaler['decalage'] == 2
    perdue = {p['libelle'].split(' — ')[-1]: p['annees'] for p in conserver['programmation_perdue']}
    assert perdue == {'Action PC-01': str(a - 1), 'Action PC-02': str(a - 1)}
    assert decaler['programmation_perdue'] == []  # A-1..A+1 → A+1..A+3, dans les nouvelles dates
    assert conserver['porte_du_suivi'] and decaler['porte_du_suivi']
    metrique = next(e for e in conserver['suivi'] if e['type'] == 'metrique')
    assert '1 mesure' in metrique['suivi'] and str(a - 1) in metrique['suivi']
    # Rien n'a changé.
    assert _annees(pc.action) == [a - 1, a, a + 1]


def test_apercu_sans_choix_quand_la_premiere_annee_ne_change_pas():
    pc = construire_plan_complet()
    a = pc.annee
    r = _client(pc.referent).get(
        f'/api/plans/plans/{pc.plan.pk}/apercu-dates/', {'debut': a - 2, 'fin': a})
    corps = r.json()
    assert corps['choix_requis'] is False
    assert list(corps['modes']) == ['conserver']
    perdue = corps['modes']['conserver']['programmation_perdue']
    assert {p['annees'] for p in perdue} == {str(a + 1)}
