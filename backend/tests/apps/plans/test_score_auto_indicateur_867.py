"""#867 § 2 — Score automatique d'un indicateur (pré-remplit la saisie
annuelle) : pondération, repli sur la dernière mesure, arrondi, bornage.

Grille « chiffrée » : la valeur saisie 1…5 donne le score 1…5."""
import datetime

import pytest
from rest_framework.test import APIClient

import apps.plans.serializers_enjeux  # noqa: F401  (ordre d'import : cf. test_indicateur_scoring)
from apps.plans.views_indicateurs import _compute_indicator_auto_score
from tests.factories.enjeux import IndicateurFactory, MesureFactory, MetriqueFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db

ANNEE = 2026


def _metrique(indicateur, ponderation=None):
    return MetriqueFactory(id_indicateur=indicateur, type_metrique=None, ponderation=ponderation,
                           **{f'score_{i}_val': i for i in range(1, 6)})


def _mesure(metrique, score, annee=ANNEE, mois=6):
    return MesureFactory(id_metrique=metrique, valeur=str(score), date_mesure=datetime.date(annee, mois, 1))


def test_ponderation_1_et_3_scores_2_et_5():
    ind = IndicateurFactory()
    _mesure(_metrique(ind, ponderation=1), 2)
    _mesure(_metrique(ind, ponderation=3), 5)
    resultat = _compute_indicator_auto_score(ind, ANNEE)
    assert resultat['has_data'] is True
    assert resultat['score'] == 4                       # (2×1 + 5×3) / 4 = 4,25
    assert sorted(m['ponderation'] for m in resultat['per_metrique']) == [1.0, 3.0]


@pytest.mark.parametrize('scores,attendu', [
    ((2, 3), 3),    # 2,5 → 3, comme l'écran (Math.round), pas 2 (arrondi au pair)
    ((3, 4), 4),    # 3,5 → 4
    ((4, 5), 5),    # 4,5 → 5
    ((1, 2), 2),    # 1,5 → 2
])
def test_moyenne_en_x_virgule_5_arrondie_comme_l_ecran(scores, attendu):
    ind = IndicateurFactory()
    for s in scores:
        _mesure(_metrique(ind), s)
    assert _compute_indicator_auto_score(ind, ANNEE)['score'] == attendu


def test_sans_mesure_de_l_annee_repli_sur_la_plus_recente():
    ind = IndicateurFactory()
    met = _metrique(ind)
    _mesure(met, 1, annee=ANNEE - 3)
    _mesure(met, 4, annee=ANNEE - 1, mois=2)
    _mesure(met, 2, annee=ANNEE - 1, mois=1)
    resultat = _compute_indicator_auto_score(ind, ANNEE)
    assert resultat['score'] == 4 and resultat['per_metrique'][0]['valeur'] == '4'


def test_mesure_de_l_annee_prioritaire_sur_une_plus_recente():
    ind = IndicateurFactory()
    met = _metrique(ind)
    _mesure(met, 2, annee=ANNEE)
    _mesure(met, 5, annee=ANNEE + 1)
    assert _compute_indicator_auto_score(ind, ANNEE)['score'] == 2


def test_aucune_mesure_ni_metrique_notee():
    ind = IndicateurFactory()
    _metrique(ind)
    assert _compute_indicator_auto_score(ind, ANNEE) == {
        'score': None, 'has_data': False, 'per_metrique': [
            {'id_metrique': ind.metriques.get().pk, 'score': None, 'valeur': None, 'ponderation': 1.0}]}


def test_metrique_indeterminee_exclue_de_la_moyenne():
    ind = IndicateurFactory()
    _mesure(_metrique(ind, ponderation=5), 9)          # hors grille : indéterminée
    _mesure(_metrique(ind), 2)
    assert _compute_indicator_auto_score(ind, ANNEE)['score'] == 2


@pytest.mark.parametrize('moyenne,attendu', [(0.2, 1), (0.5, 1), (2.49, 2), (2.5, 3), (5.4, 5), (7.0, 5)])
def test_arrondi_borne_de_1_a_5(moyenne, attendu):
    from apps.plans.views_indicateurs import arrondi_score
    assert arrondi_score(moyenne) == attendu


def test_par_l_api():
    ind = IndicateurFactory()
    _mesure(_metrique(ind), 2)
    _mesure(_metrique(ind), 3)
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    reponse = client.get('/api/plans/indicateur-mesures/auto-score/', {'id_indicateur': ind.pk, 'annee': ANNEE})
    assert reponse.status_code == 200, reponse.content[:200]
    assert reponse.json()['score'] == 3 and reponse.json()['annee'] == ANNEE
    assert client.get('/api/plans/indicateur-mesures/auto-score/',
                      {'id_indicateur': ind.pk, 'annee': 'x'}).status_code == 400
