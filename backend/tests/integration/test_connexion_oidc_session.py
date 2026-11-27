"""Une session ouverte par un fournisseur d'identité est revérifiée chez lui.

À la connexion, le jeton de rafraîchissement du fournisseur est gardé **côté
serveur, chiffré** (jamais dans l'adresse ni dans le navigateur) ; le jeton
CICADA ne porte que l'identifiant de cette session. À chaque rafraîchissement
CICADA, le serveur redemande un jeton au fournisseur et revérifie :

- que la session vit encore chez lui (refus ``invalid_grant`` → fin) ;
- que la personne a toujours le rôle exigé, sous le même identifiant ;
- que le fournisseur est encore actif.

Fournisseur injoignable : la session continue une heure après la dernière
vérification réussie, puis s'arrête. Sans jeton de rafraîchissement délivré,
la session est bornée à quelques heures. La déconnexion efface la session.
"""
from datetime import timedelta

import pytest
import requests
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authentication.models import SessionFournisseur
from apps.authentication.providers import oidc
from tests.factories import UserFactory
from tests.integration.test_connexion_oidc import (  # noqa: F401 — fixtures
    CLIENT, ISSUER, FauxIdP, FauxJWK, Reponse, fournisseur, parcours, ticket,
)

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


class FauxIdPAvecRafraichissement(FauxIdP):
    """Délivre un jeton de rafraîchissement, et répond à ``grant_type=refresh_token``."""

    def __init__(self):
        super().__init__()
        self.delivre_refresh = True
        self.status_refresh = 200
        self.injoignable = False
        self.roles_au_refresh = None
        self.numero = 0

    def post(self, url, data=None, auth=None, **kwargs):
        if self.injoignable:
            raise requests.ConnectionError('injoignable')
        if (data or {}).get('grant_type') != 'refresh_token':
            reponse = super().post(url, data=data, auth=auth, **kwargs)
            if reponse.status_code == 200 and self.delivre_refresh:
                reponse._corps['refresh_token'] = 'rt-1'
            return reponse
        self.echanges.append({'data': data, 'auth': auth})
        if self.status_refresh != 200:
            return Reponse(self.status_refresh, {'error': 'invalid_grant'})
        self.numero += 1
        import time
        maintenant = int(time.time())
        base = {'iss': ISSUER, 'iat': maintenant, 'exp': maintenant + 300}
        claims = dict(self.claims)
        if self.roles_au_refresh is not None:
            claims['roles'] = self.roles_au_refresh
        claims.pop('nonce', None)
        id_token = self.jeton({**base, 'aud': CLIENT, **claims})
        acces = self.jeton({**base, 'aud': 'account', 'sub': self.claims.get('sub'),
                            **({'roles': self.roles_au_refresh} if self.roles_au_refresh is not None else self.acces)})
        return Reponse(200, {'id_token': id_token, 'access_token': acces,
                             'refresh_token': f'rt-{self.numero + 1}', 'token_type': 'Bearer'})


@pytest.fixture
def idp(monkeypatch):
    faux = FauxIdPAvecRafraichissement()
    monkeypatch.setattr(oidc.requests, 'get', faux.get)
    monkeypatch.setattr(oidc.requests, 'post', faux.post)
    monkeypatch.setattr(oidc.jwt, 'PyJWKClient', FauxJWK)
    return faux


def connecte(idp, fournisseur, **claims):
    UserFactory(email='camille@rnf.example')
    client, retour = parcours(idp, fournisseur, claims)
    assert 'rt-1' not in retour['Location']
    session = ticket(client, retour)
    assert session.status_code == 200, session.content
    return session.json()['refresh']


def rafraichir(refresh, il_y_a=timedelta(minutes=10)):
    """Rafraîchit la session CICADA, la dernière vérification datant de ``il_y_a``."""
    SessionFournisseur.objects.update(verifiee_le=timezone.now() - il_y_a)
    return APIClient().post('/api/auth/refresh/', {'refresh': refresh}, format='json')


class TestLeJetonDuFournisseurResteAuServeur:
    def test_session_gardee_chiffree(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        session = SessionFournisseur.objects.get()
        assert session.fournisseur == fournisseur and session.sujet == 'kc-1'
        assert 'rt-1' not in session.jeton_rafraichissement_chiffre
        assert oidc.dechiffrer(session.jeton_rafraichissement_chiffre) == 'rt-1'
        assert RefreshToken(refresh)['session_fournisseur'] == str(session.pk)


class TestRafraichissement:
    def test_le_fournisseur_est_interroge_et_le_jeton_tourne(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        reponse = rafraichir(refresh)
        assert reponse.status_code == 200, reponse.content
        dernier = idp.echanges[-1]['data']
        assert dernier['grant_type'] == 'refresh_token' and dernier['refresh_token'] == 'rt-1'
        assert oidc.dechiffrer(SessionFournisseur.objects.get().jeton_rafraichissement_chiffre) == 'rt-2'

    def test_pas_d_appel_si_la_verification_est_recente(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        nombre = len(idp.echanges)
        assert rafraichir(refresh, il_y_a=timedelta(seconds=30)).status_code == 200
        assert len(idp.echanges) == nombre

    def test_role_retire_chez_le_fournisseur(self, idp, fournisseur):
        fournisseur.role_requis = 'cicada'
        fournisseur.save()
        refresh = connecte(idp, fournisseur, roles=['cicada'])
        idp.roles_au_refresh = ['autre']
        assert rafraichir(refresh).status_code == 401

    def test_session_terminee_chez_le_fournisseur(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        idp.status_refresh = 400
        assert rafraichir(refresh).status_code == 401

    def test_fournisseur_desactive(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        fournisseur.actif = False
        fournisseur.save()
        assert rafraichir(refresh).status_code == 401

    def test_session_effacee(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        SessionFournisseur.objects.all().delete()
        assert rafraichir(refresh).status_code == 401


class TestFournisseurInjoignable:
    def test_tolere_juste_apres_une_verification(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        idp.injoignable = True
        assert rafraichir(refresh, il_y_a=timedelta(minutes=20)).status_code == 200

    def test_refuse_au_dela_de_la_tolerance(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        idp.injoignable = True
        assert rafraichir(refresh, il_y_a=timedelta(hours=2)).status_code == 401


class TestSansJetonDeRafraichissement:
    def test_session_bornee(self, idp, fournisseur):
        idp.delivre_refresh = False
        refresh = connecte(idp, fournisseur)
        assert rafraichir(refresh).status_code == 200
        SessionFournisseur.objects.update(ouverte_le=timezone.now() - timedelta(hours=9))
        assert rafraichir(refresh).status_code == 401


class TestDeconnexion:
    def test_la_deconnexion_efface_la_session(self, idp, fournisseur):
        refresh = connecte(idp, fournisseur)
        client = APIClient()
        acces = str(RefreshToken(refresh).access_token)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {acces}')
        assert client.post('/api/auth/logout/', {'refresh': refresh}, format='json').status_code == 200
        assert not SessionFournisseur.objects.exists()
