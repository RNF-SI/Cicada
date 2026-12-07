"""
Connexion par un fournisseur d'identité OpenID Connect (Keycloak…) — #690.

Le fournisseur est simulé : sa découverte, son point d'échange des jetons et
ses clés sont remplacés, et ses id_token sont signés par une vraie clé RSA.
Ce qui est vérifié, c'est ce que CICADA décide :

- le parcours complet (bouton → fournisseur → retour → ticket → session CICADA) ;
- la validation de la réponse (état, nonce, signature, audience) ;
- le rôle exigé, revérifié à chaque connexion ;
- le rattachement : identifiant du fournisseur d'abord, email **vérifié** ensuite,
  création seulement si le fournisseur l'autorise ;
- compte désactivé ou anonymisé refusé, ticket à usage unique ;
- le réglage depuis les paramètres, et le formulaire de mot de passe masquable
  sans pouvoir s'enfermer dehors.
"""
import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.authentication import reglages
from apps.authentication.models import CompteFournisseur, FournisseurIdentite
from apps.authentication.providers import oidc
from apps.users.models import Role
from tests.factories import SuperAdminFactory, UserFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]

ISSUER = 'https://keycloak.example.org/realms/rnf'
CLIENT = 'cicada'
CLE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
AUTRE_CLE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
META = {
    'issuer': ISSUER,
    'authorization_endpoint': f'{ISSUER}/protocol/openid-connect/auth',
    'token_endpoint': f'{ISSUER}/protocol/openid-connect/token',
    'jwks_uri': f'{ISSUER}/protocol/openid-connect/certs',
    'userinfo_endpoint': f'{ISSUER}/protocol/openid-connect/userinfo',
    'end_session_endpoint': f'{ISSUER}/protocol/openid-connect/logout',
    'id_token_signing_alg_values_supported': ['RS256'],
    'code_challenge_methods_supported': ['S256'],
}


class Reponse:
    def __init__(self, status_code, corps):
        self.status_code = status_code
        self._corps = corps

    def json(self):
        return self._corps


class FauxIdP:
    """Le fournisseur simulé : ce qu'il renverra au prochain échange de code."""

    def __init__(self):
        self.claims = {}
        self.acces = {}
        self.cle = CLE
        self.echanges = []
        self.status_echange = 200

    def jeton(self, claims, cle=None):
        return jwt.encode(claims, cle or self.cle, algorithm='RS256', headers={'kid': 'k1'})

    def get(self, url, **kwargs):
        if url.endswith('/.well-known/openid-configuration'):
            return Reponse(200, META)
        if url == META['userinfo_endpoint']:
            return Reponse(200, {'sub': self.claims.get('sub')})
        raise AssertionError(url)

    def post(self, url, data=None, auth=None, **kwargs):
        assert url == META['token_endpoint']
        self.echanges.append({'data': data, 'auth': auth})
        if self.status_echange != 200:
            return Reponse(self.status_echange, {'error': 'invalid_grant'})
        maintenant = int(time.time())
        base = {'iss': ISSUER, 'iat': maintenant, 'exp': maintenant + 300}
        id_token = self.jeton({**base, 'aud': CLIENT, 'nonce': self.nonce, **self.claims})
        acces = self.jeton({**base, 'aud': 'account', 'sub': self.claims.get('sub'), **self.acces})
        return Reponse(200, {'id_token': id_token, 'access_token': acces, 'token_type': 'Bearer'})


class FauxJWK:
    def __init__(self, *args, **kwargs):
        pass

    def get_signing_key_from_jwt(self, jeton):
        class Cle:
            key = CLE.public_key()
        return Cle()


@pytest.fixture
def idp(monkeypatch):
    faux = FauxIdP()
    monkeypatch.setattr(oidc.requests, 'get', faux.get)
    monkeypatch.setattr(oidc.requests, 'post', faux.post)
    monkeypatch.setattr(oidc.jwt, 'PyJWKClient', FauxJWK)
    return faux


@pytest.fixture
def fournisseur():
    return FournisseurIdentite.objects.create(
        code='rnf', libelle='Compte RNF', issuer=ISSUER, client_id=CLIENT,
        client_secret_chiffre=oidc.chiffrer('secret-du-client'), actif=True,
    )


def parcours(idp, fournisseur, claims, acces=None, client=None, suite='/plans'):
    """Bouton → fournisseur → retour. Rend (client, réponse du retour)."""
    client = client or APIClient()
    depart = client.get(f'/api/auth/oidc/{fournisseur.code}/connexion/', {'suite': suite})
    assert depart.status_code == 302, depart
    params = parse_qs(urlparse(depart['Location']).query)
    idp.nonce = params['nonce'][0]
    idp.claims = {'sub': 'kc-1', 'email': 'camille@rnf.example', 'email_verified': True,
                  'given_name': 'Camille', 'family_name': 'Martin', 'preferred_username': 'cmartin', **claims}
    idp.acces = acces or {}
    retour = client.get(f'/api/auth/oidc/{fournisseur.code}/retour/',
                        {'code': 'code-123', 'state': params['state'][0]})
    return client, retour


def erreur(reponse):
    """Raison du refus, lue sur la page de connexion ou, après identification, dans l'état de la déconnexion (#952)."""
    assert reponse.status_code == 302
    url = urlparse(reponse['Location'])
    if url.path == '/auth/login':
        return parse_qs(url.query)['sso_erreur'][0]
    assert f'{url.scheme}://{url.netloc}{url.path}' == META['end_session_endpoint'], reponse['Location']
    etat = parse_qs(url.query)['state'][0]
    assert etat.startswith('sso_erreur.'), etat
    return etat.removeprefix('sso_erreur.')


def ticket(client, retour):
    url = urlparse(retour['Location'])
    assert url.path == '/auth/retour', retour['Location']
    return client.post('/api/auth/oidc/ticket/', {'ticket': parse_qs(url.query)['ticket'][0]}, format='json')


# --------------------------------------------------------------------------- #
# La page de connexion
# --------------------------------------------------------------------------- #

class TestPageDeConnexion:
    def test_sans_fournisseur_rien_ne_change(self):
        corps = APIClient().get('/api/auth/mode/').json()
        assert corps == {'mode': 'local', 'mot_de_passe': True, 'fournisseurs': []}

    def test_les_fournisseurs_actifs_sont_proposes(self, fournisseur):
        FournisseurIdentite.objects.create(code='inactif', libelle='Inactif', issuer=ISSUER, client_id='x')
        corps = APIClient().get('/api/auth/mode/').json()
        assert corps['fournisseurs'] == [{'code': 'rnf', 'libelle': 'Compte RNF'}]
        assert 'secret' not in str(corps) and 'client' not in str(corps)


# --------------------------------------------------------------------------- #
# Le parcours
# --------------------------------------------------------------------------- #

class TestParcours:
    def test_depart_vers_le_fournisseur(self, idp, fournisseur):
        reponse = APIClient().get('/api/auth/oidc/rnf/connexion/', {'suite': '/plans/camargue'})
        assert reponse.status_code == 302
        url = urlparse(reponse['Location'])
        assert f'{url.scheme}://{url.netloc}{url.path}' == META['authorization_endpoint']
        params = {k: v[0] for k, v in parse_qs(url.query).items()}
        assert params['response_type'] == 'code' and params['client_id'] == CLIENT
        assert params['code_challenge_method'] == 'S256' and params['code_challenge']
        assert params['state'] and params['nonce'] and params['state'] != params['nonce']
        assert params['redirect_uri'].endswith('/api/auth/oidc/rnf/retour/')
        cookie = reponse.cookies[oidc.COOKIE_ETAT]
        assert cookie['httponly'] and cookie['samesite'] == 'Lax'

    def test_fournisseur_inconnu_ou_inactif(self, idp, fournisseur):
        assert erreur(APIClient().get('/api/auth/oidc/autre/connexion/')) == 'fournisseur_inconnu'
        fournisseur.actif = False
        fournisseur.save()
        assert erreur(APIClient().get('/api/auth/oidc/rnf/connexion/')) == 'fournisseur_inconnu'

    def test_connexion_complete(self, idp, fournisseur):
        compte = UserFactory(email='camille@rnf.example')
        client, retour = parcours(idp, fournisseur, {})
        assert parse_qs(urlparse(retour['Location']).query)['suite'] == ['/plans']
        # Le code a été échangé avec le secret et le vérificateur PKCE.
        echange = idp.echanges[0]
        assert echange['auth'] == (CLIENT, 'secret-du-client')
        assert echange['data']['code'] == 'code-123' and echange['data']['code_verifier']
        session = ticket(client, retour)
        assert session.status_code == 200, session.content
        corps = session.json()
        assert corps['user']['id'] == compte.pk and corps['access'] and corps['refresh']
        assert corps['fournisseur'] == 'rnf'
        fin = urlparse(corps['deconnexion'])
        assert f'{fin.scheme}://{fin.netloc}{fin.path}' == META['end_session_endpoint']
        assert parse_qs(fin.query)['id_token_hint'][0]
        # La session CICADA ouverte marche comme les autres.
        moi = APIClient()
        moi.credentials(HTTP_AUTHORIZATION=f"Bearer {corps['access']}")
        assert moi.get('/api/auth/me/').status_code == 200

    def test_une_page_hors_application_n_est_jamais_suivie(self, idp, fournisseur):
        UserFactory(email='camille@rnf.example')
        for suite in ('//evil.example/x', 'https://evil.example', '/api/auth/logout/', '\\\\evil'):
            _client, retour = parcours(idp, fournisseur, {}, suite=suite)
            assert parse_qs(urlparse(retour['Location']).query)['suite'] == ['/']

    def test_refus_chez_le_fournisseur(self, idp, fournisseur):
        reponse = APIClient().get('/api/auth/oidc/rnf/retour/', {'error': 'access_denied', 'state': 'x'})
        assert erreur(reponse) == 'refus_fournisseur'

    def test_code_refuse_par_le_fournisseur(self, idp, fournisseur):
        UserFactory(email='camille@rnf.example')
        idp.status_echange = 400
        _client, retour = parcours(idp, fournisseur, {})
        assert erreur(retour) == 'echange_refuse'


# --------------------------------------------------------------------------- #
# Ce qui protège le parcours
# --------------------------------------------------------------------------- #

class TestVerifications:
    def test_retour_sans_le_cookie_du_navigateur(self, idp, fournisseur):
        """Retour reçu par un autre navigateur que celui qui a démarré : refusé."""
        UserFactory(email='camille@rnf.example')
        depart = APIClient().get('/api/auth/oidc/rnf/connexion/')
        etat = parse_qs(urlparse(depart['Location']).query)['state'][0]
        retour = APIClient().get('/api/auth/oidc/rnf/retour/', {'code': 'c', 'state': etat})
        assert erreur(retour) == 'session_expiree'
        assert idp.echanges == []

    def test_etat_different(self, idp, fournisseur):
        client = APIClient()
        client.get('/api/auth/oidc/rnf/connexion/')
        assert erreur(client.get('/api/auth/oidc/rnf/retour/', {'code': 'c', 'state': 'autre'})) == 'session_expiree'

    def test_nonce_rejoue(self, idp, fournisseur, monkeypatch):
        UserFactory(email='camille@rnf.example')
        original = FauxIdP.post

        def avec_autre_nonce(self, url, **kwargs):
            self.nonce = 'pas-le-bon'
            return original(self, url, **kwargs)
        monkeypatch.setattr(FauxIdP, 'post', avec_autre_nonce)
        monkeypatch.setattr(oidc.requests, 'post', idp.post)
        _client, retour = parcours(idp, fournisseur, {})
        assert erreur(retour) == 'jeton_invalide'

    def test_jeton_signe_par_une_autre_cle(self, idp, fournisseur):
        UserFactory(email='camille@rnf.example')
        idp.cle = AUTRE_CLE
        _client, retour = parcours(idp, fournisseur, {})
        assert erreur(retour) == 'jeton_invalide'

    def test_jeton_destine_a_un_autre_client(self, idp, fournisseur):
        UserFactory(email='camille@rnf.example')
        _client, retour = parcours(idp, fournisseur, {'aud': 'autre-application'})
        assert erreur(retour) == 'jeton_invalide'

    def test_ticket_a_usage_unique(self, idp, fournisseur):
        UserFactory(email='camille@rnf.example')
        client, retour = parcours(idp, fournisseur, {})
        assert ticket(client, retour).status_code == 200
        rejoue = ticket(client, retour)
        assert rejoue.status_code == 401 and rejoue.json()['code'] == 'session_expiree'

    def test_ticket_vole_inutilisable_ailleurs(self, idp, fournisseur):
        """Le ticket passe dans l'adresse : seul le navigateur qui s'est connecté l'échange."""
        UserFactory(email='camille@rnf.example')
        _client, retour = parcours(idp, fournisseur, {})
        assert ticket(APIClient(), retour).status_code == 401

    def test_ticket_falsifie(self, idp, fournisseur):
        reponse = APIClient().post('/api/auth/oidc/ticket/', {'ticket': 'n-importe-quoi'}, format='json')
        assert reponse.status_code == 401


# --------------------------------------------------------------------------- #
# Qui entre
# --------------------------------------------------------------------------- #

class TestRoleExige:
    @pytest.fixture(autouse=True)
    def role(self, fournisseur):
        fournisseur.role_requis = 'cicada'
        fournisseur.save()
        UserFactory(email='camille@rnf.example')

    def test_sans_le_role(self, idp, fournisseur):
        _client, retour = parcours(idp, fournisseur, {}, acces={'realm_access': {'roles': ['autre']}})
        assert erreur(retour) == 'acces_refuse'

    @pytest.mark.parametrize('acces', [
        {'realm_access': {'roles': ['cicada']}},
        {'resource_access': {CLIENT: {'roles': ['cicada']}}},
        {'groups': ['/RNF/cicada']},
    ])
    def test_role_de_royaume_du_client_ou_groupe(self, idp, fournisseur, acces):
        client, retour = parcours(idp, fournisseur, {}, acces=acces)
        assert ticket(client, retour).status_code == 200

    def test_le_role_retire_coupe_l_acces(self, idp, fournisseur):
        client, retour = parcours(idp, fournisseur, {}, acces={'realm_access': {'roles': ['cicada']}})
        assert ticket(client, retour).status_code == 200
        _client, retour = parcours(idp, fournisseur, {}, acces={'realm_access': {'roles': []}})
        assert erreur(retour) == 'acces_refuse'


class TestRattachement:
    def test_premiere_fois_par_l_email_ensuite_par_l_identifiant(self, idp, fournisseur):
        compte = UserFactory(email='camille@rnf.example')
        client, retour = parcours(idp, fournisseur, {})
        assert ticket(client, retour).json()['user']['id'] == compte.pk
        lien = CompteFournisseur.objects.get()
        assert (lien.compte_id, lien.sujet) == (compte.pk, 'kc-1')
        # L'email a changé chez le fournisseur : l'identifiant fait foi.
        client, retour = parcours(idp, fournisseur, {'email': 'camille.martin@rnf.example'})
        assert ticket(client, retour).json()['user']['id'] == compte.pk
        compte.refresh_from_db()
        assert compte.email == 'camille.martin@rnf.example'
        assert (compte.prenom_role, compte.nom_role) == ('Camille', 'Martin')

    def test_les_droits_ne_bougent_pas(self, idp, fournisseur):
        admin = SuperAdminFactory(email='camille@rnf.example')
        client, retour = parcours(idp, fournisseur, {})
        assert ticket(client, retour).status_code == 200
        admin.refresh_from_db()
        assert admin.role_level == 'super_admin'

    def test_email_non_verifie_ne_prend_pas_un_compte(self, idp, fournisseur):
        """Sinon, se déclarer l'email d'un administrateur suffirait à prendre son compte."""
        SuperAdminFactory(email='camille@rnf.example')
        _client, retour = parcours(idp, fournisseur, {'email_verified': False})
        assert erreur(retour) == 'email_non_verifie'
        assert not CompteFournisseur.objects.exists()

    def test_un_compte_ne_se_lie_qu_a_une_identite(self, idp, fournisseur):
        compte = UserFactory(email='camille@rnf.example')
        CompteFournisseur.objects.create(compte=compte, fournisseur=fournisseur, sujet='kc-autre')
        _client, retour = parcours(idp, fournisseur, {})
        assert erreur(retour) == 'compte_deja_lie'

    def test_inconnu_refuse_par_defaut(self, idp, fournisseur):
        _client, retour = parcours(idp, fournisseur, {})
        assert erreur(retour) == 'compte_inconnu'
        assert not Role.objects.filter(email='camille@rnf.example').exists()

    def test_inconnu_cree_si_le_fournisseur_l_autorise(self, idp, fournisseur):
        fournisseur.nouveaux_comptes = FournisseurIdentite.NOUVEAUX_CREER
        fournisseur.save()
        client, retour = parcours(idp, fournisseur, {})
        assert ticket(client, retour).status_code == 200
        compte = Role.objects.get(email='camille@rnf.example')
        assert compte.role_level == 'utilisateur' and compte.id_organisme_id is None
        assert compte.active and not compte.pending_validation and not compte.has_usable_password()

    def test_sans_email(self, idp, fournisseur):
        _client, retour = parcours(idp, fournisseur, {'email': ''})
        assert erreur(retour) == 'email_absent'

    def test_compte_desactive(self, idp, fournisseur):
        compte = UserFactory(email='camille@rnf.example')
        client, retour = parcours(idp, fournisseur, {})
        ticket(client, retour)
        compte.active = False
        compte.save()
        _client, retour = parcours(idp, fournisseur, {})
        assert erreur(retour) == 'compte_desactive'

    def test_compte_anonymise_n_est_plus_rattachable(self, idp, fournisseur):
        compte = UserFactory(email='camille@rnf.example')
        client, retour = parcours(idp, fournisseur, {})
        ticket(client, retour)
        compte.anonymize()
        assert not CompteFournisseur.objects.exists()
        _client, retour = parcours(idp, fournisseur, {})
        assert erreur(retour) == 'compte_inconnu'


# --------------------------------------------------------------------------- #
# Refus après identification : la session du fournisseur est fermée (#952)
# --------------------------------------------------------------------------- #

def sortie(reponse):
    """Paramètres du passage par la fin de session du fournisseur."""
    assert reponse.status_code == 302
    url = urlparse(reponse['Location'])
    assert f'{url.scheme}://{url.netloc}{url.path}' == META['end_session_endpoint'], reponse['Location']
    return {cle: valeurs[0] for cle, valeurs in parse_qs(url.query).items()}


def _sans_le_role(fournisseur):
    fournisseur.role_requis = 'cicada'
    fournisseur.save()
    UserFactory(email='camille@rnf.example')
    return {}


def _deja_lie(fournisseur):
    compte = UserFactory(email='camille@rnf.example')
    CompteFournisseur.objects.create(compte=compte, fournisseur=fournisseur, sujet='kc-autre')
    return {}


REFUS = {
    'acces_refuse': _sans_le_role,
    'compte_inconnu': lambda f: {},
    'email_absent': lambda f: {'email': ''},
    'email_non_verifie': lambda f: UserFactory(email='camille@rnf.example') and {'email_verified': False},
    'compte_deja_lie': _deja_lie,
    'compte_desactive': lambda f: UserFactory(email='camille@rnf.example', active=False) and {},
    'compte_en_attente': lambda f: UserFactory(email='camille@rnf.example', pending_validation=True) and {},
}


class TestRefusApresIdentification:
    """
    Refusée par CICADA, la personne reste connue du fournisseur : sans fermer
    sa session chez lui, l'essai suivant ramène la même identité, donc le même
    refus, sans qu'elle puisse choisir un autre compte.
    """

    @pytest.mark.parametrize('code', sorted(REFUS))
    def test_le_refus_ferme_la_session_du_fournisseur(self, idp, fournisseur, code):
        claims = REFUS[code](fournisseur)
        _client, retour = parcours(idp, fournisseur, claims)
        params = sortie(retour)
        # La raison revient à la page de connexion par l'état de la déconnexion.
        assert params['state'] == f'sso_erreur.{code}'
        assert params['client_id'] == CLIENT
        assert params['post_logout_redirect_uri'].endswith('/auth/login')
        # Le jeton de la personne refusée : le fournisseur ferme SA session, sans confirmation.
        assert jwt.decode(params['id_token_hint'], options={'verify_signature': False})['sub'] == 'kc-1'
        assert erreur(retour) == code

    def test_un_refus_avant_l_identification_ne_ferme_rien(self, idp, fournisseur):
        client = APIClient()
        client.get(f'/api/auth/oidc/{fournisseur.code}/connexion/')
        retour = client.get(f'/api/auth/oidc/{fournisseur.code}/retour/', {'code': 'c', 'state': 'autre'})
        assert urlparse(retour['Location']).path == '/auth/login'

    def test_reglage_sans_deconnexion_du_fournisseur(self, idp, fournisseur):
        """« Se déconnecter aussi du fournisseur » décoché : sa session n'est jamais fermée par CICADA."""
        fournisseur.deconnexion_fournisseur = False
        fournisseur.save()
        _client, retour = parcours(idp, fournisseur, {})
        assert urlparse(retour['Location']).path == '/auth/login'
        assert erreur(retour) == 'compte_inconnu'

    def test_fournisseur_sans_fin_de_session(self, idp, fournisseur, monkeypatch):
        sans = {cle: valeur for cle, valeur in META.items() if cle != 'end_session_endpoint'}
        monkeypatch.setattr(oidc, 'metadonnees', lambda *a, **k: sans)
        _client, retour = parcours(idp, fournisseur, {})
        assert urlparse(retour['Location']).path == '/auth/login'
        assert erreur(retour) == 'compte_inconnu'

    def test_une_connexion_reussie_ne_passe_pas_par_la_deconnexion(self, idp, fournisseur):
        UserFactory(email='camille@rnf.example')
        _client, retour = parcours(idp, fournisseur, {})
        assert urlparse(retour['Location']).path == '/auth/retour'


# --------------------------------------------------------------------------- #
# Réglage depuis les paramètres
# --------------------------------------------------------------------------- #

URL = '/api/auth/fournisseurs-identite/'


@pytest.fixture
def admin():
    compte = SuperAdminFactory()
    client = APIClient()
    client.force_authenticate(user=compte)
    client.compte = compte
    return client


class TestReglage:
    def test_reserve_au_super_admin(self):
        donnees = {'code': 'rnf', 'libelle': 'RNF', 'issuer': ISSUER, 'client_id': CLIENT, 'client_secret': 's'}
        assert APIClient().post(URL, donnees, format='json').status_code == 401
        client = APIClient()
        client.force_authenticate(user=UserFactory())
        assert client.post(URL, donnees, format='json').status_code == 403

    def test_creation_le_secret_n_est_jamais_relu(self, admin):
        r = admin.post(URL, {'code': 'rnf', 'libelle': 'Compte RNF', 'issuer': ISSUER + '/',
                             'client_id': CLIENT, 'client_secret': 'tres-secret', 'role_requis': 'cicada'},
                       format='json')
        assert r.status_code == 201, r.content
        corps = r.json()
        assert 'tres-secret' not in str(corps) and corps['secret_defini'] is True
        assert corps['issuer'] == ISSUER
        assert corps['adresse_retour'].endswith('/api/auth/oidc/rnf/retour/')
        assert corps['adresse_apres_deconnexion'].endswith('/auth/login')
        f = FournisseurIdentite.objects.get()
        assert f.client_secret_chiffre and 'tres-secret' not in f.client_secret_chiffre
        assert oidc.dechiffrer(f.client_secret_chiffre) == 'tres-secret'
        assert f.actif is False         # rien n'apparaît avant qu'on l'active

    def test_secret_requis_et_portee_openid(self, admin):
        base = {'code': 'rnf', 'libelle': 'RNF', 'issuer': ISSUER, 'client_id': CLIENT}
        assert 'client_secret' in admin.post(URL, base, format='json').json()
        r = admin.post(URL, {**base, 'client_secret': 's', 'scopes': 'email profile'}, format='json')
        assert 'scopes' in r.json()

    def test_modifier_sans_toucher_au_secret(self, admin, fournisseur):
        r = admin.patch(f'{URL}{fournisseur.pk}/', {'libelle': 'Keycloak RNF'}, format='json')
        assert r.status_code == 200
        fournisseur.refresh_from_db()
        assert oidc.dechiffrer(fournisseur.client_secret_chiffre) == 'secret-du-client'

    def test_le_code_se_fige_une_fois_utilise(self, admin, fournisseur):
        CompteFournisseur.objects.create(compte=UserFactory(), fournisseur=fournisseur, sujet='s')
        r = admin.patch(f'{URL}{fournisseur.pk}/', {'code': 'autre'}, format='json')
        assert r.status_code == 400 and 'code' in r.json()

    def test_tester(self, admin, fournisseur, idp):
        r = admin.post(f'{URL}{fournisseur.pk}/tester/')
        assert r.json()['ok'] is True and r.json()['deconnexion_possible'] is True

    def test_tester_une_adresse_mal_recopiee(self, admin, fournisseur, idp):
        fournisseur.issuer = 'https://keycloak.example.org/realms/autre'
        fournisseur.save()
        r = admin.post(f'{URL}{fournisseur.pk}/tester/')
        assert r.json()['ok'] is False and r.json()['code'] == 'configuration_invalide'


class TestFormulaireMotDePasse:
    URL = '/api/auth/formulaire-mot-de-passe/'

    def test_on_ne_peut_pas_s_enfermer_dehors(self, admin, fournisseur):
        # Le super admin n'est relié à aucun fournisseur : il ne pourrait plus entrer.
        r = admin.patch(self.URL, {'affiche': False}, format='json')
        assert r.status_code == 409 and r.json()['code'] == 'enfermement'
        fournisseur.actif = False
        fournisseur.save()
        CompteFournisseur.objects.create(compte=admin.compte, fournisseur=fournisseur, sujet='s')
        assert admin.patch(self.URL, {'affiche': False}, format='json').status_code == 409

    def test_masquer_puis_les_mots_de_passe_sont_refuses(self, admin, fournisseur):
        CompteFournisseur.objects.create(compte=admin.compte, fournisseur=fournisseur, sujet='s')
        assert admin.patch(self.URL, {'affiche': False}, format='json').status_code == 200
        assert APIClient().get('/api/auth/mode/').json()['mot_de_passe'] is False
        r = APIClient().post('/api/auth/login/', {'username': 'x@y.fr', 'password': 'z'}, format='json')
        assert r.status_code == 403
        # Le dernier fournisseur actif ne se désactive ni ne se supprime plus.
        assert admin.patch(f'{URL}{fournisseur.pk}/', {'actif': False}, format='json').status_code == 400
        assert admin.delete(f'{URL}{fournisseur.pk}/').status_code == 409

    def test_secours_en_ligne_de_commande(self, admin, fournisseur):
        CompteFournisseur.objects.create(compte=admin.compte, fournisseur=fournisseur, sujet='s')
        admin.patch(self.URL, {'affiche': False}, format='json')
        call_command('connexion_locale')
        assert reglages.ligne().formulaire_mot_de_passe is True
