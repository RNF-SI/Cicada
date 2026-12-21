"""#960 (retour du 16/12) — Export du tableau d'arborescence : les OO guident l'ordre.

Avant : les lignes suivaient l'ordre des facteurs d'influence, et les OO
rattachés à plusieurs pressions étaient écrits après tous les facteurs. Le
premier facteur saisi, s'il ne portait que des OO partagés, se retrouvait en
bas du bloc.

Attendu, comme à l'écran (#948) : les lignes suivent l'ordre des OO de l'enjeu ;
le facteur et la pression d'un OO s'écrivent à sa gauche et se répètent si un
autre facteur s'intercale (FI1 → OO1, FI2 → OO2, FI1 → OO3).
"""
import io

import pytest
from openpyxl import load_workbook

from apps.plans.models_enjeux import CorOoEnjeu
from apps.plans.services_export_arbo import build_presentation_workbook
from tests.factories import PlanGestionFactory
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, ObjectifOperationnelFactory, PressionFactory,
    ResultatAttenduFactory,
)

pytestmark = pytest.mark.django_db

COL_FACTEUR, COL_PRESSION, COL_OO = 1, 2, 4
LIBELLES = {'FI1', 'FI2', 'FI sans pression', 'P1', 'P2', 'P sans OO',
            'OO1', 'OO2', 'OO3', 'OO direct'}


def _lignes(plan):
    """[(facteur, pression, OO)] du bloc « stratégie », cases fusionnées dépliées."""
    ws = load_workbook(io.BytesIO(build_presentation_workbook(plan))).worksheets[0]

    def valeur(r, col):
        for plage in ws.merged_cells.ranges:
            if plage.min_col <= col <= plage.max_col and plage.min_row <= r <= plage.max_row:
                return ws.cell(plage.min_row, plage.min_col).value
        return ws.cell(r, col).value

    lignes = []
    for r in range(1, ws.max_row + 1):
        ligne = tuple(valeur(r, c) or '' for c in (COL_FACTEUR, COL_PRESSION, COL_OO))
        if any(v in LIBELLES for v in ligne):
            lignes.append(ligne)
    return lignes


@pytest.fixture
def base():
    plan = PlanGestionFactory()
    enjeu = EnjeuFactory(id_pg=plan, intitule_court='Massif')
    fi1 = FacteurInfluenceFactory(enjeux=[enjeu], libelle='FI1')
    fi2 = FacteurInfluenceFactory(enjeux=[enjeu], libelle='FI2')
    p1 = PressionFactory(id_facteur_influence=fi1, libelle='P1')
    p2 = PressionFactory(id_facteur_influence=fi2, libelle='P2')
    return {'plan': plan, 'enjeu': enjeu, 'fi1': fi1, 'fi2': fi2, 'p1': p1, 'p2': p2}


def test_les_oo_guident_l_ordre_et_le_facteur_se_repete(base):
    """L'exemple du retour : FI1 → OO1, FI2 → OO2, FI1 → OO3."""
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1']])
    ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p2']])
    ObjectifOperationnelFactory(libelle='OO3', ordre=2, pressions=[base['p1']])

    assert _lignes(base['plan']) == [
        ('FI1', 'P1', 'OO1'), ('FI2', 'P2', 'OO2'), ('FI1', 'P1', 'OO3'),
    ]


def test_le_premier_facteur_reste_en_tete_quand_son_oo_est_partage(base):
    """Le cas signalé : le premier facteur saisi ne porte qu'un OO partagé."""
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1'], base['p2']])
    ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p2']])

    assert _lignes(base['plan']) == [
        ('FI1', 'P1', 'OO1'), ('FI2', 'P2', 'OO1'), ('FI2', 'P2', 'OO2'),
    ]


def test_l_ordre_propre_a_l_enjeu_prime(base):
    oo1 = ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1']])
    oo2 = ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p2']])
    CorOoEnjeu.objects.create(id_oo=oo1, id_enjeu=base['enjeu'], ordre=5)
    CorOoEnjeu.objects.create(id_oo=oo2, id_enjeu=base['enjeu'], ordre=2)

    assert _lignes(base['plan']) == [('FI2', 'P2', 'OO2'), ('FI1', 'P1', 'OO1')]


def test_un_oo_rattache_a_l_enjeu_prend_sa_place_dans_l_ordre(base):
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1']])
    direct = ObjectifOperationnelFactory(libelle='OO direct', ordre=1, id_enjeu=base['enjeu'])
    ResultatAttenduFactory(id_oo=direct, libelle='RA a')
    ResultatAttenduFactory(id_oo=direct, libelle='RA b')
    ObjectifOperationnelFactory(libelle='OO3', ordre=2, pressions=[base['p2']])

    assert _lignes(base['plan']) == [
        ('FI1', 'P1', 'OO1'),
        ('', '', 'OO direct'), ('', '', 'OO direct'),  # une ligne par résultat attendu
        ('FI2', 'P2', 'OO3'),
    ]
    # L'OO n'est écrit qu'une fois : sa case couvre ses deux lignes.
    ws = load_workbook(io.BytesIO(build_presentation_workbook(base['plan']))).worksheets[0]
    cases = [r for r in range(1, ws.max_row + 1) if ws.cell(r, COL_OO).value == 'OO direct']
    assert len(cases) == 1
    assert any(p.min_col == COL_OO and p.min_row == cases[0] and p.max_row == cases[0] + 1
               for p in ws.merged_cells.ranges)


def test_pressions_et_facteurs_sans_oo_en_fin_d_enjeu(base):
    PressionFactory(id_facteur_influence=base['fi1'], libelle='P sans OO')
    FacteurInfluenceFactory(enjeux=[base['enjeu']], libelle='FI sans pression')
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p2']])
    ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p1']])

    assert _lignes(base['plan']) == [
        ('FI2', 'P2', 'OO1'), ('FI1', 'P1', 'OO2'),
        ('FI1', 'P sans OO', ''), ('FI sans pression', '', ''),
    ]
