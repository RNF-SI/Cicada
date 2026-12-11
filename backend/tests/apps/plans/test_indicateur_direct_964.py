"""#964 — Reprise des actions restées sous un indicateur dont elles n'ont plus
de métrique (`apps/plans/indicateur_direct.reparer`, appelée par la migration
plans.0171 avec ses modèles historiques)."""
import pytest

from apps.plans.indicateur_direct import reparer
from apps.plans.models_indicateurs import Metrique
from apps.plans.models_operations import CorOperationMetrique, Operation
from tests.factories.enjeux import (
    IndicateurFactory, MetriqueFactory, NomenclatureTypeIndicateurFactory, OperationFactory,
)


@pytest.fixture
def indicateurs(db):
    etat = NomenclatureTypeIndicateurFactory(cd_nomenclature='ETAT', mnemonique='ETAT', label='État')
    reponse = NomenclatureTypeIndicateurFactory(
        cd_nomenclature='REPONSE', mnemonique='REPONSE', label='Réponse')
    surface = IndicateurFactory(nom_indicateur='Surface', type_indicateur=etat)
    population = IndicateurFactory(nom_indicateur='Population', type_indicateur=etat)
    sans_metrique = IndicateurFactory(nom_indicateur='Sans métrique', type_indicateur=etat)
    de_reponse = IndicateurFactory(nom_indicateur='Réponse', type_indicateur=reponse)
    return {
        'surface': surface, 'population': population, 'sans_metrique': sans_metrique,
        'm_surface': MetriqueFactory(id_indicateur=surface),
        'm_population': MetriqueFactory(id_indicateur=population),
        'm_reponse': MetriqueFactory(id_indicateur=de_reponse),
    }


def _action(indicateur, *metriques):
    op = OperationFactory(metriques=list(metriques))
    op.id_indicateur = indicateur
    op.save(update_fields=['id_indicateur'])
    return op


def _reparer():
    return reparer(Operation, CorOperationMetrique, Metrique)


def test_action_deliee_passe_sous_l_indicateur_de_sa_metrique(indicateurs):
    i = indicateurs
    deliee = _action(i['population'], i['m_surface'])

    assert _reparer() == [deliee.pk]
    deliee.refresh_from_db()
    assert deliee.id_indicateur_id == i['surface'].pk
    assert _reparer() == []  # rejouée : plus rien à faire


def test_actions_saines_ou_rattachees_a_dessein_inchangees(indicateurs):
    i = indicateurs
    liee = _action(i['population'], i['m_population'], i['m_surface'])
    sans_metrique = _action(i['population'])
    directe = _action(i['sans_metrique'], i['m_surface'])         # indicateur sans métrique (#367)
    reponse_seule = _action(i['population'], i['m_reponse'])      # aucune métrique d'état ailleurs

    assert _reparer() == []
    for op, attendu in ((liee, 'population'), (sans_metrique, 'population'),
                        (directe, 'sans_metrique'), (reponse_seule, 'population')):
        op.refresh_from_db()
        assert op.id_indicateur_id == i[attendu].pk
