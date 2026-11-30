"""#859 — Enregistrement d'une mesure idempotent (métrique + date).

La saisie du suivi enchaîne année, organismes et mesures ; après un échec
partiel, l'identifiant des mesures déjà créées n'était pas repris et le
second essai les recréait (Mesure sans contrainte d'unicité). Créer une
mesure pour une métrique et une date qui en ont déjà une la met à jour.
"""
import importlib
from datetime import date

import pytest
from django.apps import apps as django_apps
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.plans.models_indicateurs import Mesure
from tests.factories.enjeux import MesureFactory, MetriqueFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db


def _client():
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    return client


def test_rejouer_la_creation_d_une_mesure_la_met_a_jour_sans_doublon():
    metrique = MetriqueFactory()
    client = _client()
    payload = {'id_metrique': metrique.pk, 'valeur': '12', 'date_mesure': '2026-12-31'}

    premiere = client.post('/api/plans/mesures/', payload, format='json')
    assert premiere.status_code == 201, premiere.content[:300]
    seconde = client.post('/api/plans/mesures/', {**payload, 'valeur': '15'}, format='json')

    assert seconde.status_code == 200, seconde.content[:300]
    assert seconde.json()['id_mesure'] == premiere.json()['id_mesure']
    assert list(Mesure.objects.filter(id_metrique=metrique).values_list('valeur', flat=True)) == ['15']


def test_deux_dates_d_une_meme_annee_restent_deux_mesures():
    """Plusieurs campagnes datées dans l'année restent possibles."""
    metrique = MetriqueFactory()
    client = _client()
    for jour in ('2026-06-15', '2026-09-15'):
        assert client.post('/api/plans/mesures/', {
            'id_metrique': metrique.pk, 'valeur': '1', 'date_mesure': jour}, format='json').status_code == 201
    assert Mesure.objects.filter(id_metrique=metrique).count() == 2


def test_la_base_refuse_deux_mesures_a_la_meme_date():
    existante = MesureFactory(date_mesure=date(2026, 12, 31))
    with pytest.raises(IntegrityError), transaction.atomic():
        MesureFactory(id_metrique=existante.id_metrique, date_mesure=date(2026, 12, 31))


def test_la_migration_garde_la_mesure_la_plus_recente_de_chaque_doublon():
    from django.db import connection
    metrique = MetriqueFactory()
    with connection.cursor() as c:
        c.execute('ALTER TABLE general.t_mesures DROP CONSTRAINT IF EXISTS mesure_unique_metrique_date')
    ancienne = MesureFactory(id_metrique=metrique, date_mesure=date(2025, 12, 31), valeur='ancienne')
    recente = MesureFactory(id_metrique=metrique, date_mesure=date(2025, 12, 31), valeur='récente')
    autre_date = MesureFactory(id_metrique=metrique, date_mesure=date(2025, 6, 15))

    importlib.import_module('apps.plans.migrations.0161_mesure_unique_metrique_date').dedoublonner(
        django_apps, None)

    restantes = set(Mesure.objects.filter(id_metrique=metrique).values_list('pk', flat=True))
    assert restantes == {recente.pk, autre_date.pk}
    assert not Mesure.objects.filter(pk=ancienne.pk).exists()
