"""Contrôle de santé complet pour une supervision externe (#906).

`/api/health/` reste un simple « le processus répond » : c'est lui que lit le
contrôle de santé Docker du conteneur `web`, et le faire échouer sur une
coupure de Redis rendrait `web` « malade » (retour arrière d'une mise à jour).
`/api/health/ready/` interroge, lui, la base et Redis, avec des délais courts.
"""
from unittest import mock

import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_ouvert_sans_connexion_et_tout_va_bien():
    # Redis simulé : la CI n'en lance pas pour les tests serveur.
    with mock.patch('redis.Redis.ping', return_value=True):
        reponse = APIClient().get('/api/health/ready/')
    assert reponse.status_code == 200, reponse.content
    assert reponse.json() == {'status': 'ok', 'base': 'ok', 'redis': 'ok'}


def test_redis_injoignable_repond_503_sans_detail(settings):
    # Port fermé : refus immédiat, le contrôle ne doit pas attendre.
    settings.CELERY_BROKER_URL = 'redis://127.0.0.1:1/0'
    reponse = APIClient().get('/api/health/ready/')
    assert reponse.status_code == 503
    corps = reponse.json()
    assert corps == {'status': 'degrade', 'base': 'ok', 'redis': 'erreur'}


def test_le_controle_simple_ne_change_pas():
    """Celui du conteneur `web` : il ne dépend ni de la base ni de Redis."""
    reponse = APIClient().get('/api/health/')
    assert reponse.status_code == 200
    assert reponse.json()['status'] == 'healthy'
