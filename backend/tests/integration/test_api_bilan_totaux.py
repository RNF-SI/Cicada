"""#865 — Totaux du Bilan (budget, temps de travail) : mêmes règles que les exports.

Le Bilan avait son propre calcul du budget, qui ne lisait que les enveloppes
`budget_fonctionnement` / `budget_investissement`. Les actions ventilées « par
type de poste » (montants dérivés des composants de coût, #602 / #624) et la
programmation globale (#735) y comptaient pour zéro. Le Bilan lit désormais les
cellules de `build_action_finance`, comme les exports budget / RH.

Rappel : le prévu du Bilan ne compte que les années qui portent un suivi.
"""
from collections import defaultdict
from decimal import Decimal

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.plans.models import PlanGestion
from apps.plans.services_export_finance import GLOBAL_YEAR, build_plan_finance
from tests.integrite.socle import construire_plan_complet

pytestmark = [pytest.mark.django_db, pytest.mark.integration]

BASE = '/api/plans/realisations'


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _bilan(client, plan, **params):
    reponse = client.get(f'{BASE}/bilan/{plan.pk}/', params)
    assert reponse.status_code == 200, reponse.content[:300]
    return reponse.json()


def _series(client, plan, **params):
    reponse = client.get(f'{BASE}/bilan-series/{plan.pk}/', params)
    assert reponse.status_code == 200, reponse.content[:300]
    return reponse.json()


def _totaux(bilan):
    """(prévu, réalisé) du budget puis du temps de travail."""
    return (bilan['budget']['total']['previsionnel'], bilan['budget']['total']['realise'],
            bilan['rh']['previsionnel'], bilan['rh']['realise'])


class TestVentilationParTypeDePoste:
    """Plan complet : deux actions « par organisme, type de budget et type de
    poste », suivies deux ans. Par année : stage 4 000 + 2 000 €, 12 j × 250 €
    de coût salarial calculé ; réalisé 2 × 1 500 € et 11 j × 250 €. L'action
    PC-02 est programmée globalement (ses années ne portent que du temps)."""

    def test_vue_annuelle(self):
        pc = construire_plan_complet(statut='valide')
        bilan = _bilan(_client(pc.referent), pc.plan, annee=pc.annee)
        # PC-01 : 6 000 + 3 000 € ; PC-02 (globale) : 3 000 € de temps cette année-là.
        assert bilan['budget']['total']['previsionnel'] == 12000
        # 3 000 € + 11 j × 250 € par action.
        assert bilan['budget']['total']['realise'] == 11500
        assert (bilan['rh']['previsionnel'], bilan['rh']['realise']) == (24, 22)

    def test_programmation_globale_comptee_sur_la_periode(self):
        """Hors vue annuelle, le prévu « sur la période » d'une action
        programmée globalement s'ajoute (9 000 €, 12 j)."""
        pc = construire_plan_complet(statut='valide')
        bilan = _bilan(_client(pc.referent), pc.plan)
        # Deux années suivies (2 × 12 000 €) + la période de PC-02 (9 000 €).
        assert bilan['budget']['total']['previsionnel'] == 33000
        assert bilan['budget']['total']['realise'] == 23000
        assert (bilan['rh']['previsionnel'], bilan['rh']['realise']) == (60, 44)
        # Tout est en fonctionnement.
        assert bilan['budget']['investissement']['previsionnel'] == 0
        assert bilan['budget']['fonctionnement']['previsionnel'] == 33000

    def test_totaux_de_l_export_budget_suivi(self):
        """Le réalisé du Bilan est celui de l'export « budget suivi »."""
        pc = construire_plan_complet(statut='valide')
        bilan = _bilan(_client(pc.referent), pc.plan)
        pf = build_plan_finance(pc.plan)
        realise = sum((c.rtot for af in pf.actions for c in af.cells.values()), Decimal(0))
        assert Decimal(str(bilan['budget']['total']['realise'])) == realise == Decimal('23000')

    def test_series_et_filtres(self):
        """`bilan-series` : temps par année, filtres organismes et enjeux."""
        pc = construire_plan_complet(statut='valide')
        client = _client(pc.referent)
        attendu = {'previsionnel': [0, 24, 24, 0, 0, 0], 'realise': [0, 22, 22, 0, 0, 0]}
        series = _series(client, pc.plan)
        assert series['years'] == list(range(pc.annee - 2, pc.annee + 4))
        assert series['rh_par_annee'] == attendu
        # Le poste est celui de l'organisme A : tout le temps est le sien.
        assert _series(client, pc.plan, organisme_id=pc.org_a.pk)['rh_par_annee'] == attendu
        vide = {'previsionnel': [0] * 6, 'realise': [0] * 6}
        assert _series(client, pc.plan, organisme_id=pc.org_b.pk)['rh_par_annee'] == vide
        enjeu = pc.metrique.id_indicateur.id_ne.id_olt.id_enjeu
        assert _series(client, pc.plan, enjeu_id=enjeu.pk)['rh_par_annee'] == attendu
        assert _series(client, pc.plan, enjeu_id=enjeu.pk + 9999)['rh_par_annee'] == vide

    def test_part_d_un_organisme(self):
        """Le filtre organismes garde la part de l'organisme, mêmes cellules."""
        pc = construire_plan_complet(statut='valide')
        client = _client(pc.referent)
        a = _bilan(client, pc.plan, annee=pc.annee, organisme_id=pc.org_a.pk)
        b = _bilan(client, pc.plan, annee=pc.annee, organisme_id=pc.org_b.pk)
        tout = _bilan(client, pc.plan, annee=pc.annee)
        for cle in ('previsionnel', 'realise'):
            assert (a['budget']['total'][cle] + b['budget']['total'][cle]
                    == tout['budget']['total'][cle])
        # Organisme A : stage 4 000 € + 12 j × 250 €, pour PC-01 ; le temps de PC-02.
        assert a['budget']['total']['previsionnel'] == 10000


#: Suffixe du nom des six plans du jeu d'essai, un par mode de ventilation.
MODES = (
    'aucune ventilation', 'par organisme', 'par type de budget',
    'par organisme et type de budget', 'par type de budget et type de poste',
    'par organisme, type de budget et type de poste',
)


def test_jeu_d_essai_memes_totaux_dans_les_six_modes():
    """Les plans « Ventilation — … » ont le même contenu, saisi dans les six
    modes de ventilation : le Bilan rend les mêmes totaux pour tous, et son
    réalisé est celui de l'export « budget suivi »."""
    from tests.factories.users import SuperAdminFactory

    call_command('import_nomenclatures', verbosity=0)
    call_command('seed_testdata', only='ventilation_plans', verbosity=0)
    client = _client(SuperAdminFactory())

    for prefixe in ('Ventilation', 'Ventilation validée'):
        vus = defaultdict(list)
        for mode in MODES:
            plan = PlanGestion.objects.get(nom=f'{prefixe} — {mode}')
            bilan = _bilan(client, plan)
            budget_prevu, budget_realise, temps_prevu, temps_realise = _totaux(bilan)
            assert budget_prevu > 0 and budget_realise > 0, (plan.nom, _totaux(bilan))
            pf = build_plan_finance(plan)
            cellules = [c for af in pf.actions for c in af.cells.values()]
            assert Decimal(str(budget_realise)) == sum((c.rtot for c in cellules), Decimal(0)), plan.nom
            series = _series(client, plan)['rh_par_annee']
            # Chaque année est arrondie au dixième de jour.
            assert abs(sum(series['realise']) - temps_realise) < 0.3, plan.nom
            vus[(budget_prevu, budget_realise, temps_prevu, temps_realise,
                 tuple(series['previsionnel']), tuple(series['realise']))].append(mode)
        assert len(vus) == 1, {str(k): v for k, v in vus.items()}

    # Programmation globale : le prévu de la période est celui de l'export.
    for nom in ('Ventilation globale — par organisme, type de budget et type de poste',
                'Ventilation globale validée — par organisme, type de budget et type de poste'):
        plan = PlanGestion.objects.get(nom=nom)
        bilan = _bilan(client, plan)
        pf = build_plan_finance(plan)
        periode = sum((c.tot for af in pf.actions for (_o, annee), c in af.cells.items()
                       if annee is GLOBAL_YEAR), Decimal(0))
        assert periode > 0, nom
        assert Decimal(str(bilan['budget']['total']['previsionnel'])) >= periode, nom
        assert bilan['budget']['total']['realise'] > 0, nom
