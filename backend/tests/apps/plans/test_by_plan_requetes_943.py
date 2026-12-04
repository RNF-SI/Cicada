"""#943 — L'ouverture d'un plan (`operations/by-plan`) ne recalcule pas la
numérotation pour chaque action : le nombre de requêtes ne croît pas avec le
nombre d'actions au point de rendre un gros plan inutilisable."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from tests.factories import PlanGestionFactory, SuperAdminFactory
from tests.factories.enjeux import (
    EnjeuFactory, IndicateurFactory, MetriqueFactory, NiveauExigenceFactory,
    ObjectifLongTermeFactory, OperationFactory,
)

pytestmark = pytest.mark.django_db


def _plan(n_actions):
    plan = PlanGestionFactory()
    ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=EnjeuFactory(id_pg=plan)))
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=ne, id_resultat_attendu=None))
    for i in range(n_actions):
        OperationFactory(libelle=f'Action {i}', metriques=[metrique])
    return plan


def _requetes(plan):
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    with CaptureQueriesContext(connection) as ctx:
        reponse = client.get(f'/api/plans/operations/by-plan/{plan.pk}/')
    assert reponse.status_code == 200, reponse.content[:300]
    return len(ctx.captured_queries), reponse.json()


def test_le_nombre_de_requetes_ne_depend_pas_du_nombre_d_actions_au_carre():
    petit, _ = _requetes(_plan(3))
    gros, corps = _requetes(_plan(13))

    assert corps['total'] == 13
    # Dix actions de plus : quelques requêtes par action au plus (3 mesurées
    # après correction, 14 avant), jamais un recalcul de toute la numérotation
    # pour chacune.
    assert gros - petit <= 10 * 4, (petit, gros)


def test_les_codes_restent_ceux_de_la_numerotation_du_plan():
    from apps.plans.serializers_operations import compute_operation_codes_for_plan

    plan = _plan(4)
    _, corps = _requetes(plan)
    attendus = compute_operation_codes_for_plan(plan.pk)
    recus = {op['id_operation']: op['code_affichage'] for g in corps['groups'] for op in g['operations']}
    assert recus == {pk: attendus.get(pk) for pk in recus}
