"""#948 — Tableau d'arborescence : un OO rattaché à plusieurs pressions.

Avant : l'OO (et tout ce qui en dépend : RA, indicateurs, actions) était répété
sous chacune de ses pressions. Attendu : l'OO une seule fois, et ce sont ses
couples facteur / pression qui se répètent à sa gauche (nœud `liens_oo`).
"""
import pytest
from rest_framework.test import APIClient

from tests.factories import PlanGestionFactory, SuperAdminFactory
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, ObjectifOperationnelFactory, PressionFactory,
    ResultatAttenduFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    api = APIClient()
    api.force_authenticate(user=SuperAdminFactory())
    return api


def _tous(noeud, type_):
    trouves = [noeud] if noeud.get('entityType') == type_ else []
    for lien in noeud.get('liens', []):
        for cle in ('facteur', 'pression'):
            trouves += _tous(lien[cle], type_)
    for enfant in noeud.get('children', []):
        trouves += _tous(enfant, type_)
    return trouves


@pytest.fixture
def enjeu_partage():
    """Comme dans l'issue : F.1 et F.5 rattachés tous deux à trois pressions
    (une par facteur) ; une quatrième pression garde son OO à elle."""
    plan = PlanGestionFactory()
    enjeu = EnjeuFactory(id_pg=plan)
    facteurs = [FacteurInfluenceFactory(enjeux=[enjeu], libelle=f'Facteur {i}') for i in (1, 2, 3)]
    pressions = [PressionFactory(id_facteur_influence=f, libelle=f'Pression {i}')
                 for i, f in enumerate(facteurs, 1)]
    f1 = ObjectifOperationnelFactory(libelle='F.1', pressions=pressions)
    f5 = ObjectifOperationnelFactory(libelle='F.5', pressions=pressions[:2])
    ResultatAttenduFactory(id_oo=f1, libelle='RA de F.1')
    seule = PressionFactory(id_facteur_influence=facteurs[2], libelle='Pression seule')
    propre = ObjectifOperationnelFactory(libelle='OO propre', pressions=[seule])
    return {'plan': plan, 'enjeu': enjeu, 'facteurs': facteurs, 'pressions': pressions,
            'f1': f1, 'f5': f5, 'seule': seule, 'propre': propre}


def _enjeu(client, d):
    arbre = client.get(f"/api/plans/plans/{d['plan'].id_pg}/mindmap/").data
    return next(n for n in arbre['children'] if n['id'] == d['enjeu'].id_enjeu)


def test_un_oo_partage_n_apparait_qu_une_fois(client, enjeu_partage):
    d = enjeu_partage
    enjeu = _enjeu(client, d)

    oos = [n['id'] for n in _tous(enjeu, 'oo')]
    assert oos.count(d['f1'].id_oo) == 1
    assert oos.count(d['f5'].id_oo) == 1
    assert len([n for n in _tous(enjeu, 'resultat_attendu') if n['name'] == 'RA de F.1']) == 1


def test_ses_couples_facteur_pression_se_repetent_a_sa_gauche(client, enjeu_partage):
    d = enjeu_partage
    enjeu = _enjeu(client, d)

    groupes = {g['children'][0]['id']: g for g in enjeu['children'] if g['entityType'] == 'liens_oo'}
    assert set(groupes) == {d['f1'].id_oo, d['f5'].id_oo}
    couples_f1 = [(l['facteur']['id'], l['pression']['id']) for l in groupes[d['f1'].id_oo]['liens']]
    assert couples_f1 == [(f.id_facteur_influence, p.id_pression)
                          for f, p in zip(d['facteurs'], d['pressions'])]
    assert len(groupes[d['f5'].id_oo]['liens']) == 2


def test_une_pression_qui_n_a_que_des_oo_partages_n_est_pas_repetee_vide(client, enjeu_partage):
    d = enjeu_partage
    enjeu = _enjeu(client, d)

    hors_groupes = [n for n in enjeu['children'] if n['entityType'] == 'facteur']
    pressions_hors_groupes = [p['id'] for f in hors_groupes for p in f['children']]
    assert pressions_hors_groupes == [d['seule'].id_pression]
    assert [o['id'] for o in hors_groupes[0]['children'][0]['children']] == [d['propre'].id_oo]


def test_un_enjeu_sans_oo_partage_est_inchange(client):
    plan = PlanGestionFactory()
    enjeu = EnjeuFactory(id_pg=plan)
    facteur = FacteurInfluenceFactory(enjeux=[enjeu])
    p1, p2 = PressionFactory(id_facteur_influence=facteur), PressionFactory(id_facteur_influence=facteur)
    ObjectifOperationnelFactory(pressions=[p1])
    ObjectifOperationnelFactory(pressions=[p2])
    arbre = client.get(f'/api/plans/plans/{plan.id_pg}/mindmap/').data
    noeud = next(n for n in arbre['children'] if n['id'] == enjeu.id_enjeu)

    assert [n['entityType'] for n in noeud['children']] == ['etat_enjeu', 'facteur']
    assert [len(p['children']) for p in noeud['children'][1]['children']] == [1, 1]
