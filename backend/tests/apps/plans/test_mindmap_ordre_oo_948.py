"""#948 (retour du 16/12) — Tableau d'arborescence : les OO guident l'ordre.

Avant : les lignes suivaient l'ordre des facteurs d'influence, et les OO
rattachés à plusieurs pressions étaient renvoyés après tous les facteurs. Le
premier facteur saisi, s'il ne portait que des OO partagés, se retrouvait en
bas du tableau.

Attendu : les lignes suivent l'ordre des OO de l'enjeu (celui de l'écran des
enjeux). Le facteur et la pression d'un OO s'écrivent à sa gauche, et se
répètent si un autre facteur s'intercale (FI1 → OO1, FI2 → OO2, FI1 → OO3).
"""
import pytest
from rest_framework.test import APIClient

from apps.plans.models_enjeux import CorOoEnjeu
from tests.factories import PlanGestionFactory, SuperAdminFactory
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, ObjectifOperationnelFactory, PressionFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    api = APIClient()
    api.force_authenticate(user=SuperAdminFactory())
    return api


def _strategie(client, plan, enjeu):
    """Nœuds de l'enjeu, hors branche « état de l'enjeu »."""
    arbre = client.get(f'/api/plans/plans/{plan.id_pg}/mindmap/').data
    noeud = next(n for n in arbre['children'] if n['id'] == enjeu.id_enjeu)
    return [n for n in noeud['children'] if n['entityType'] != 'etat_enjeu']


def _resume(noeuds):
    """[(type, nom, [OO…])] : une entrée par ligne de premier niveau."""
    resume = []
    for n in noeuds:
        if n['entityType'] == 'facteur':
            oos = [o['name'] for p in n['children'] for o in p['children']]
        elif n['entityType'] == 'liens_oo':
            oos = [o['name'] for o in n['children']]
        else:
            oos = [n['name']]
        resume.append((n['entityType'], n['name'], oos))
    return resume


@pytest.fixture
def base():
    plan = PlanGestionFactory()
    enjeu = EnjeuFactory(id_pg=plan)
    fi1 = FacteurInfluenceFactory(enjeux=[enjeu], libelle='FI1')
    fi2 = FacteurInfluenceFactory(enjeux=[enjeu], libelle='FI2')
    p1 = PressionFactory(id_facteur_influence=fi1, libelle='P1')
    p2 = PressionFactory(id_facteur_influence=fi2, libelle='P2')
    return {'plan': plan, 'enjeu': enjeu, 'fi1': fi1, 'fi2': fi2, 'p1': p1, 'p2': p2}


def test_les_oo_guident_l_ordre_et_le_facteur_se_repete(client, base):
    """L'exemple du retour : FI1 → OO1, FI2 → OO2, FI1 → OO3."""
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1']])
    ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p2']])
    ObjectifOperationnelFactory(libelle='OO3', ordre=2, pressions=[base['p1']])

    assert _resume(_strategie(client, base['plan'], base['enjeu'])) == [
        ('facteur', 'FI1', ['OO1']),
        ('facteur', 'FI2', ['OO2']),
        ('facteur', 'FI1', ['OO3']),
    ]


def test_deux_oo_qui_se_suivent_sous_la_meme_pression_partagent_ses_cases(client, base):
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1']])
    ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p1']])
    ObjectifOperationnelFactory(libelle='OO3', ordre=2, pressions=[base['p2']])

    noeuds = _strategie(client, base['plan'], base['enjeu'])
    assert _resume(noeuds) == [('facteur', 'FI1', ['OO1', 'OO2']), ('facteur', 'FI2', ['OO3'])]
    assert [len(f['children']) for f in noeuds] == [1, 1]  # une seule case « P1 »


def test_le_premier_facteur_reste_en_tete_quand_son_oo_est_partage(client, base):
    """Le cas signalé : le premier facteur saisi ne porte qu'un OO partagé."""
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1'], base['p2']])
    ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p2']])

    noeuds = _strategie(client, base['plan'], base['enjeu'])
    assert _resume(noeuds) == [('liens_oo', 'OO1', ['OO1']), ('facteur', 'FI2', ['OO2'])]
    assert [lien['facteur']['name'] for lien in noeuds[0]['liens']] == ['FI1', 'FI2']


def test_l_ordre_propre_a_l_enjeu_prime(client, base):
    """Ordre réglé à l'écran des enjeux (glisser-déposer) : `CorOoEnjeu`."""
    oo1 = ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1']])
    oo2 = ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p2']])
    CorOoEnjeu.objects.create(id_oo=oo1, id_enjeu=base['enjeu'], ordre=5)
    CorOoEnjeu.objects.create(id_oo=oo2, id_enjeu=base['enjeu'], ordre=2)

    assert _resume(_strategie(client, base['plan'], base['enjeu'])) == [
        ('facteur', 'FI2', ['OO2']),
        ('facteur', 'FI1', ['OO1']),
    ]


def test_un_oo_rattache_a_l_enjeu_prend_sa_place_dans_l_ordre(client, base):
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p1']])
    ObjectifOperationnelFactory(libelle='OO direct', ordre=1, id_enjeu=base['enjeu'])
    ObjectifOperationnelFactory(libelle='OO3', ordre=2, pressions=[base['p2']])

    assert _resume(_strategie(client, base['plan'], base['enjeu'])) == [
        ('facteur', 'FI1', ['OO1']),
        ('oo', 'OO direct', ['OO direct']),
        ('facteur', 'FI2', ['OO3']),
    ]


def test_pressions_et_facteurs_sans_oo_en_fin_d_enjeu(client, base):
    vide = PressionFactory(id_facteur_influence=base['fi1'], libelle='P sans OO')
    fi3 = FacteurInfluenceFactory(enjeux=[base['enjeu']], libelle='FI sans pression')
    ObjectifOperationnelFactory(libelle='OO1', ordre=0, pressions=[base['p2']])
    ObjectifOperationnelFactory(libelle='OO2', ordre=1, pressions=[base['p1']])

    noeuds = _strategie(client, base['plan'], base['enjeu'])
    assert [(n['entityType'], n['name']) for n in noeuds] == [
        ('facteur', 'FI2'), ('facteur', 'FI1'), ('facteur', fi3.libelle),
    ]
    # « P sans OO » suit « P1 » sous le même FI1, dernière ligne à objectif.
    assert [p['name'] for p in noeuds[1]['children']] == ['P1', vide.libelle]
    assert noeuds[2]['children'] == []
