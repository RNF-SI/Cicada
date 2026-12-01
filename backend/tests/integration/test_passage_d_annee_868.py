"""#868 § 5 — Règle qui dépend de l'année courante, testée à horloge figée :
la fenêtre de prolongation d'un plan s'ouvre au passage de l'année."""
import datetime
from unittest import mock

import pytest
from rest_framework.test import APIClient

from apps.plans.models import PlanGestion
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db


def _a_la_date(jour):
    class DateFigee(datetime.date):
        @classmethod
        def today(cls):
            return jour
    return mock.patch('datetime.date', DateFigee)  # la vue l'importe à chaque appel


@pytest.mark.parametrize('jour,ouverte', [
    (datetime.date(2028, 12, 31), False),   # veille de la fenêtre (2029 – 2032)
    (datetime.date(2029, 1, 1), True),      # passage d'année : la fenêtre s'ouvre
    (datetime.date(2032, 12, 31), True),
    (datetime.date(2033, 1, 1), False),     # passage d'année : elle se ferme
])
def test_fenetre_de_prolongation_au_passage_d_annee(jour, ouverte):
    plan = PlanGestionFactory(statut='valide', annee_debut=2020, annee_fin=2030, annees_extension=0)
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    with _a_la_date(jour):
        reponse = client.post(f'/api/plans/plans/{plan.pk}/extend-duration/', {'years': 1}, format='json')
    if ouverte:
        assert reponse.status_code in (200, 201), reponse.content[:300]
    else:
        assert reponse.status_code == 400 and "ne peut être prolongé" in str(reponse.json())
        assert PlanGestion.objects.get(pk=plan.pk).annees_extension == 0
