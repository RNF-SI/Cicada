"""
Connexion OIDC d'une application installée (extension QGIS) — RFC 8252.

L'application démarre la connexion dans le navigateur du poste avec le port
où elle écoute sur 127.0.0.1 et le défi PKCE de son vérificateur ; le retour
du fournisseur arrive sur CICADA comme pour le web, puis le ticket est remis
à l'application sur la boucle locale. Il s'échange avec le vérificateur, et
avec lui seulement : intercepté, il ne sert à rien.
"""
import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlparse

import pytest
from rest_framework.test import APIClient

from apps.authentication.providers import oidc
from tests.factories import UserFactory

from .test_connexion_oidc import fournisseur, idp  # noqa: F401 — fixtures

pytestmark = [pytest.mark.django_db, pytest.mark.integration]

PORT = 53682


def defi_de(verificateur):
    return base64.urlsafe_b64encode(hashlib.sha256(verificateur.encode()).digest()).rstrip(b'=').decode()


def parcours_application(idp, verificateur, claims=None, port=PORT):  # noqa: F811
    """Navigateur : départ → fournisseur → retour. Rend la réponse du retour."""
    navigateur = APIClient()
    depart = navigateur.get('/api/auth/oidc/rnf/connexion/', {'application': port, 'defi': defi_de(verificateur)})
    assert depart.status_code == 302, depart
    params = parse_qs(urlparse(depart['Location']).query)
    # Le fournisseur revient sur CICADA, pas sur l'application.
    assert params['redirect_uri'][0].endswith('/api/auth/oidc/rnf/retour/')
    idp.nonce = params['nonce'][0]
    idp.claims = {'sub': 'kc-1', 'email': 'camille@rnf.example', 'email_verified': True, **(claims or {})}
    idp.acces = {}
    return navigateur.get('/api/auth/oidc/rnf/retour/', {'code': 'code-123', 'state': params['state'][0]})


def remis(retour):
    url = urlparse(retour['Location'])
    assert f'{url.scheme}://{url.netloc}{url.path}' == f'http://127.0.0.1:{PORT}/', retour['Location']
    return {k: v[0] for k, v in parse_qs(url.query).items()}


class TestApplicationInstallee:
    def test_parcours_complet(self, idp, fournisseur):  # noqa: F811
        compte = UserFactory(email='camille@rnf.example')
        verificateur = secrets.token_urlsafe(48)
        ticket = remis(parcours_application(idp, verificateur))['ticket']
        # L'application, sans aucun cookie du navigateur.
        session = APIClient().post('/api/auth/oidc/ticket/', {'ticket': ticket, 'verificateur': verificateur},
                                   format='json')
        assert session.status_code == 200, session.content
        assert session.json()['user']['id'] == compte.pk and session.json()['refresh']

    def test_ticket_sans_le_bon_verificateur(self, idp, fournisseur):  # noqa: F811
        UserFactory(email='camille@rnf.example')
        verificateur = secrets.token_urlsafe(48)
        ticket = remis(parcours_application(idp, verificateur))['ticket']
        for autre in (None, secrets.token_urlsafe(48), 'é' * 10):
            corps = {'ticket': ticket} if autre is None else {'ticket': ticket, 'verificateur': autre}
            reponse = APIClient().post('/api/auth/oidc/ticket/', corps, format='json')
            assert reponse.status_code == 401
        # Toujours utilisable par la bonne application (les échecs ne l'ont pas consommé).
        assert APIClient().post('/api/auth/oidc/ticket/', {'ticket': ticket, 'verificateur': verificateur},
                                format='json').status_code == 200

    def test_ticket_a_usage_unique(self, idp, fournisseur):  # noqa: F811
        UserFactory(email='camille@rnf.example')
        verificateur = secrets.token_urlsafe(48)
        corps = {'ticket': remis(parcours_application(idp, verificateur))['ticket'], 'verificateur': verificateur}
        assert APIClient().post('/api/auth/oidc/ticket/', corps, format='json').status_code == 200
        assert APIClient().post('/api/auth/oidc/ticket/', corps, format='json').status_code == 401

    def test_ticket_du_web_refuse_sans_cookie_meme_avec_verificateur(self, idp, fournisseur):  # noqa: F811
        """Le vérificateur ne remplace pas le cookie d'un ticket émis pour le navigateur."""
        UserFactory(email='camille@rnf.example')
        navigateur = APIClient()
        depart = navigateur.get('/api/auth/oidc/rnf/connexion/')
        params = parse_qs(urlparse(depart['Location']).query)
        idp.nonce, idp.claims, idp.acces = params['nonce'][0], {
            'sub': 'kc-1', 'email': 'camille@rnf.example', 'email_verified': True}, {}
        retour = navigateur.get('/api/auth/oidc/rnf/retour/', {'code': 'c', 'state': params['state'][0]})
        ticket = parse_qs(urlparse(retour['Location']).query)['ticket'][0]
        reponse = APIClient().post('/api/auth/oidc/ticket/', {'ticket': ticket, 'verificateur': 'x' * 43},
                                   format='json')
        assert reponse.status_code == 401

    def test_refus_remis_a_l_application(self, idp, fournisseur):  # noqa: F811
        """Compte inconnu : l'application reçoit la raison, pas la page de connexion web."""
        retour = parcours_application(idp, secrets.token_urlsafe(48))
        assert remis(retour) == {'erreur': 'compte_inconnu'}

    @pytest.mark.parametrize('port, defi', [
        ('80', 'a' * 43),            # port réservé
        ('70000', 'a' * 43),
        ('abc', 'a' * 43),
        (str(PORT), 'court'),
        (str(PORT), 'a' * 42 + '/'),
        (str(PORT), ''),
    ])
    def test_demande_invalide(self, idp, fournisseur, port, defi):  # noqa: F811
        reponse = APIClient().get('/api/auth/oidc/rnf/connexion/', {'application': port, 'defi': defi})
        assert reponse.status_code == 302
        assert parse_qs(urlparse(reponse['Location']).query)['sso_erreur'] == ['application_invalide']

    def test_seule_la_boucle_locale_est_une_destination(self):
        assert oidc.adresse_application({'p': PORT, 'd': 'x'}, ticket='t') == f'http://127.0.0.1:{PORT}/?ticket=t'
