"""Filet « perte de données » — #829 : supprimer un élément de l'arborescence
n'emporte jamais du suivi saisi.

Un plan validé peut repasser en brouillon : son arborescence redevient
modifiable, alors qu'elle porte le suivi saisi (réalisations des actions,
mesures des métriques, scores des indicateurs). Supprimer une action ou l'un
de ses parents l'effaçait en cascade, sans un mot. La suppression est
désormais refusée (409), avec la liste de ce qu'il faut effacer d'abord.

Le prévu (programmation, ajustements de la planification annuelle) part avec
l'action, comme avant : seul le suivi réalisé bloque.
"""
from datetime import date

import pytest
from rest_framework.test import APIClient

from apps.plans.models_indicateurs import Mesure
from apps.plans.models_operations import Operation
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, IndicateurFactory, MesureFactory, MetriqueFactory,
    ObjectifOperationnelFactory, OperationFactory, PressionFactory, ResultatAttenduFactory,
)
from tests.integrite.socle import construire_plan_complet, ecarts, inventaire

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _refus(pc, url):
    """La suppression est refusée et ne change rien en base."""
    avant = inventaire()
    reponse = _client(pc.referent).delete(url)
    assert reponse.status_code == 409, (url, reponse.status_code, reponse.content[:400])
    assert not ecarts(avant, inventaire()), url
    corps = reponse.json()
    assert corps['code'] == 'porte_du_suivi'
    assert corps['detail']
    return corps


def _libelles(corps):
    return [e['libelle'] for e in corps['elements']]


def test_supprimer_une_action_suivie_est_refuse():
    pc = construire_plan_complet()
    corps = _refus(pc, f'/api/plans/operations/{pc.action.pk}/')
    (element,) = corps['elements']
    assert element['type'] == 'action'
    assert 'Action PC-01' in element['libelle']
    # Les deux années suivies, et où les effacer.
    annee = pc.annee
    assert f'{annee - 1}' in element['suivi'] and f'{annee}' in element['suivi']
    assert element['ou']


@pytest.mark.parametrize('niveau', ['metrique', 'indicateur', 'ne', 'olt', 'enjeu'])
def test_supprimer_un_parent_d_un_suivi_est_refuse(niveau):
    pc = construire_plan_complet()
    indicateur = pc.metrique.id_indicateur
    ne = indicateur.id_ne
    url = {
        'metrique': f'/api/plans/metriques/{pc.metrique.pk}/',
        'indicateur': f'/api/plans/indicateurs/{indicateur.pk}/',
        'ne': f'/api/plans/niveaux-exigence/{ne.pk}/',
        'olt': f'/api/plans/objectifs-long-terme/{ne.id_olt.pk}/',
        'enjeu': f'/api/plans/enjeux/{ne.id_olt.id_enjeu.pk}/',
    }[niveau]
    corps = _refus(pc, url)
    types = {e['type'] for e in corps['elements']}
    # Les deux mesures de la métrique sont nommées.
    assert 'metrique' in types, corps
    metrique = next(e for e in corps['elements'] if e['type'] == 'metrique')
    assert '2 mesures' in metrique['suivi']


@pytest.mark.parametrize('niveau', ['ra', 'oo'])
def test_branche_pression_refusee(niveau):
    pc = construire_plan_complet()
    enjeu = EnjeuFactory(id_pg=pc.plan)
    oo = ObjectifOperationnelFactory(id_enjeu=enjeu)
    ra = ResultatAttenduFactory(id_oo=oo)
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra))
    MesureFactory(id_metrique=metrique, valeur='3', date_mesure=date(pc.annee, 3, 1))
    url = (f'/api/plans/resultats-attendus/{ra.pk}/' if niveau == 'ra'
           else f'/api/plans/objectifs-operationnels/{oo.pk}/')
    corps = _refus(pc, url)
    assert any(metrique.nom_metrique in libelle for libelle in _libelles(corps))


def test_sans_suivi_la_suppression_passe():
    """Le garde-fou ne bloque que le suivi : une action sans suivi, ou une
    métrique sans mesure, se supprime comme avant."""
    pc = construire_plan_complet()
    action = OperationFactory(metriques=[pc.metrique], code_operation='PC-09')
    reponse = _client(pc.referent).delete(f'/api/plans/operations/{action.pk}/')
    assert reponse.status_code == 204, reponse.content[:300]
    assert not Operation.objects.filter(pk=action.pk).exists()
    metrique = MetriqueFactory(id_indicateur=pc.metrique.id_indicateur)
    reponse = _client(pc.referent).delete(f'/api/plans/metriques/{metrique.pk}/')
    assert reponse.status_code == 204, reponse.content[:300]


def test_une_fois_le_suivi_efface_la_suppression_passe():
    """Le message dit quoi effacer : une fois fait, la suppression passe."""
    pc = construire_plan_complet()
    client = _client(pc.referent)
    for oa in pc.action.operation_annees.all():
        assert client.post('/api/plans/realisations/effacer/',
                           {'id_operation_annee': oa.pk}, format='json').status_code == 204
    reponse = client.delete(f'/api/plans/operations/{pc.action.pk}/')
    assert reponse.status_code == 204, reponse.content[:300]
    # Les mesures de la métrique, elles, sont intactes.
    assert Mesure.objects.filter(id_metrique=pc.metrique).count() == 2


def test_detacher_le_dernier_lien_d_un_oo_suivi_est_refuse():
    """« Détacher » un OO de sa dernière pression le supprime : refusé s'il
    porte du suivi, et le lien reste en place."""
    pc = construire_plan_complet()
    pression = PressionFactory(id_facteur_influence=FacteurInfluenceFactory(
        enjeux=[EnjeuFactory(id_pg=pc.plan)]))
    oo = ObjectifOperationnelFactory(pressions=[pression])
    ra = ResultatAttenduFactory(id_oo=oo)
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra))
    MesureFactory(id_metrique=metrique, valeur='3', date_mesure=date(pc.annee, 3, 1))
    avant = inventaire()
    reponse = _client(pc.referent).post(
        f'/api/plans/objectifs-operationnels/{oo.pk}/unlink/', {'pression_id': pression.pk},
        format='json')
    assert reponse.status_code == 409, reponse.content[:300]
    assert reponse.json()['code'] == 'porte_du_suivi'
    assert not ecarts(avant, inventaire())

