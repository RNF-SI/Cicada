"""#960 — Export du tableau d'arborescence : un OO rattaché à plusieurs pressions.

Même règle qu'à l'écran (#948) : l'OO, avec ses RA, indicateurs et actions,
n'est écrit qu'une fois ; ce sont ses couples facteur / pression qui se
répètent à sa gauche, une ligne par couple. Avant, l'export répétait l'OO et
tout son sous-arbre sous chacune de ses pressions.
"""
import io

import pytest
from openpyxl import load_workbook

from apps.plans.services_export_arbo import build_presentation_workbook
from tests.factories import PlanGestionFactory
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, ObjectifOperationnelFactory, PressionFactory,
    ResultatAttenduFactory,
)

pytestmark = pytest.mark.django_db

COL_FACTEUR, COL_PRESSION, COL_OO, COL_RA = 1, 2, 4, 5


@pytest.fixture
def plan_partage():
    """F.1 sous trois couples facteur / pression, F.5 sous deux ; « OO propre »
    sous une quatrième pression, à elle seule."""
    plan = PlanGestionFactory()
    enjeu = EnjeuFactory(id_pg=plan, intitule_court='Tourbières')
    facteurs = [FacteurInfluenceFactory(enjeux=[enjeu], libelle=f'Facteur {i}') for i in (1, 2, 3)]
    pressions = [PressionFactory(id_facteur_influence=f, libelle=f'Pression {i}')
                 for i, f in enumerate(facteurs, 1)]
    f1 = ObjectifOperationnelFactory(libelle='F.1', pressions=pressions)
    ObjectifOperationnelFactory(libelle='F.5', pressions=pressions[:2])
    ResultatAttenduFactory(id_oo=f1, libelle='RA de F.1 (a)')
    ResultatAttenduFactory(id_oo=f1, libelle='RA de F.1 (b)')
    seule = PressionFactory(id_facteur_influence=facteurs[2], libelle='Pression seule')
    ObjectifOperationnelFactory(libelle='OO propre', pressions=[seule])
    return plan


def _feuille(plan):
    wb = load_workbook(io.BytesIO(build_presentation_workbook(plan)))
    return wb.worksheets[0]


def _valeurs(ws, col, lignes=None):
    return [ws.cell(r, col).value for r in (lignes or range(1, ws.max_row + 1))
            if ws.cell(r, col).value]


def _lignes_de(ws, col, valeur):
    """Lignes couvertes par la case (fusionnée ou non) qui porte cette valeur."""
    for r in range(1, ws.max_row + 1):
        if ws.cell(r, col).value == valeur:
            for plage in ws.merged_cells.ranges:
                if plage.min_row == r and plage.min_col == col:
                    return range(plage.min_row, plage.max_row + 1)
            return range(r, r + 1)
    raise AssertionError(f'{valeur!r} absent de la colonne {col}')


def test_un_oo_partage_n_est_ecrit_qu_une_fois_avec_son_sous_arbre(plan_partage):
    ws = _feuille(plan_partage)

    oos = _valeurs(ws, COL_OO)
    assert oos.count('F.1') == 1
    assert oos.count('F.5') == 1
    assert oos.count('OO propre') == 1
    ras = _valeurs(ws, COL_RA)
    assert ras.count('RA de F.1 (a)') == 1
    assert ras.count('RA de F.1 (b)') == 1


def test_ses_couples_facteur_pression_se_repetent_a_sa_gauche(plan_partage):
    ws = _feuille(plan_partage)

    lignes = _lignes_de(ws, COL_OO, 'F.1')
    # Trois couples pour deux RA : le bloc de l'OO s'allonge d'une ligne.
    assert len(lignes) == 3
    assert _valeurs(ws, COL_FACTEUR, lignes) == ['Facteur 1', 'Facteur 2', 'Facteur 3']
    assert _valeurs(ws, COL_PRESSION, lignes) == ['Pression 1', 'Pression 2', 'Pression 3']

    lignes_f5 = _lignes_de(ws, COL_OO, 'F.5')
    assert _valeurs(ws, COL_PRESSION, lignes_f5) == ['Pression 1', 'Pression 2']


def test_une_pression_dont_tous_les_oo_sont_partages_n_est_pas_repetee_vide(plan_partage):
    ws = _feuille(plan_partage)

    # Pression 1 et 2 : dans les blocs de F.1 et F.5 ; Pression 3 : dans celui de F.1.
    pressions = _valeurs(ws, COL_PRESSION)
    assert pressions.count('Pression 1') == 2
    assert pressions.count('Pression 3') == 1
    lignes = _lignes_de(ws, COL_PRESSION, 'Pression seule')
    assert _valeurs(ws, COL_OO, lignes) == ['OO propre']


def test_un_enjeu_sans_oo_partage_est_inchange():
    plan = PlanGestionFactory()
    enjeu = EnjeuFactory(id_pg=plan)
    facteur = FacteurInfluenceFactory(enjeux=[enjeu], libelle='Facteur')
    p1 = PressionFactory(id_facteur_influence=facteur, libelle='P1')
    p2 = PressionFactory(id_facteur_influence=facteur, libelle='P2')
    ObjectifOperationnelFactory(libelle='OO 1', pressions=[p1])
    ObjectifOperationnelFactory(libelle='OO 2', pressions=[p2])
    ws = _feuille(plan)

    assert _valeurs(ws, COL_PRESSION)[-2:] == ['P1', 'P2']
    assert _valeurs(ws, COL_OO)[-2:] == ['OO 1', 'OO 2']
    assert len(_lignes_de(ws, COL_FACTEUR, 'Facteur')) == 2
