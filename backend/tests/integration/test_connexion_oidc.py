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
- l'organisme d'un compte sans organisme, repris une fois de ce que transmet
  le fournisseur quand il est réglé pour cela ;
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
from apps.authentication.providers import oidc, oidc_organismes, oidc_sites
from apps.notifications.models import Notification
from apps.users.models import BibOrganismes, CorRoleSite, Role
from tests.factories import CorRoleSiteFactory, OrganismeFactory, SiteFactory, SuperAdminFactory, UserFactory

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

    def test_un_jeton_expire_n_empeche_pas_de_lire_le_mode(self, fournisseur):
        # Jeton périmé resté dans le navigateur : sans cela, 401, et la page de
        # connexion retombait sur le formulaire local, sans le bouton du fournisseur.
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Bearer jeton.expire.invalide')
        reponse = client.get('/api/auth/mode/')
        assert reponse.status_code == 200
        assert reponse.json()['fournisseurs'] == [{'code': 'rnf', 'libelle': 'Compte RNF'}]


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
# Organisme transmis par le fournisseur
# --------------------------------------------------------------------------- #

UUID_LTC = '0b1f6f0e-5a55-4c6e-9d5e-3f1f2a7c9b10'
#: Ce qu'un mappeur Keycloak multivalué donne des attributs du groupe de l'organisme.
ORGANISME = {'uuid_organisme': [UUID_LTC], 'nom_organisme': ['Lannion-Trégor Communauté'], 'id_organisme': ['42']}
TRANSMIS = {'uuid': UUID_LTC, 'nom': 'Lannion-Trégor Communauté', 'id': '42'}


def notifications_organisme():
    return Notification.objects.filter(reference__startswith='organisme-fournisseur')


class TestOrganismeDuFournisseur:
    @pytest.fixture(autouse=True)
    def reglage(self, fournisseur):
        fournisseur.nouveaux_comptes = FournisseurIdentite.NOUVEAUX_CREER
        fournisseur.reprendre_organisme = True
        fournisseur.save()
        self.super_admin = SuperAdminFactory()

    def connexion(self, idp, fournisseur, organisme=None):
        client, retour = parcours(idp, fournisseur, {}, acces=ORGANISME if organisme is None else organisme)
        assert ticket(client, retour).status_code == 200
        return Role.objects.get(email='camille@rnf.example')

    def test_sans_le_reglage_rien_ne_change(self, idp, fournisseur):
        OrganismeFactory(uuid_organisme=UUID_LTC)
        fournisseur.reprendre_organisme = False
        fournisseur.save()
        assert self.connexion(idp, fournisseur).id_organisme_id is None

    def test_compte_cree_dans_l_organisme_de_meme_uuid(self, idp, fournisseur):
        """L'uuid fait foi : le nom de l'organisme dans CICADA n'importe pas."""
        organisme = OrganismeFactory(uuid_organisme=UUID_LTC, nom_organisme='LTC')
        compte = self.connexion(idp, fournisseur)
        assert str(compte.id_organisme_id) == UUID_LTC and compte.role_level == 'utilisateur'
        assert CompteFournisseur.objects.get().organisme_pose_le is not None
        organisme.refresh_from_db()
        assert organisme.nom_organisme == 'LTC'          # CICADA garde son nom
        assert organisme.additional_data[oidc_organismes.CLE_LIENS] == {'rnf': TRANSMIS}
        assert not notifications_organisme().exists()

    @pytest.mark.parametrize('forme', ['id_token', 'valeurs_simples'])
    def test_revendications_dans_l_id_token_ou_en_valeurs_simples(self, idp, fournisseur, forme):
        OrganismeFactory(uuid_organisme=UUID_LTC)
        if forme == 'id_token':
            client, retour = parcours(idp, fournisseur, ORGANISME)
        else:
            client, retour = parcours(idp, fournisseur, {}, acces={
                'uuid_organisme': UUID_LTC.upper(), 'nom_organisme': 'Lannion-Trégor Communauté', 'id_organisme': 42})
        assert ticket(client, retour).status_code == 200
        assert str(Role.objects.get(email='camille@rnf.example').id_organisme_id) == UUID_LTC

    def test_compte_deja_venu_sans_organisme_rattache_a_la_connexion_suivante(self, idp, fournisseur):
        OrganismeFactory(uuid_organisme=UUID_LTC)
        compte = UserFactory(email='camille@rnf.example')
        CompteFournisseur.objects.create(compte=compte, fournisseur=fournisseur, sujet='kc-1')
        assert str(self.connexion(idp, fournisseur).id_organisme_id) == UUID_LTC

    def test_l_organisme_pose_dans_cicada_n_est_jamais_remplace(self, idp, fournisseur):
        OrganismeFactory(uuid_organisme=UUID_LTC)
        autre = OrganismeFactory(nom_organisme='CEN Lorraine')
        UserFactory(email='camille@rnf.example', id_organisme=autre)
        assert self.connexion(idp, fournisseur).id_organisme_id == autre.uuid_organisme

    def test_retire_dans_cicada_il_ne_revient_pas(self, idp, fournisseur):
        """Un administrateur retire la personne de l'organisme : le fournisseur ne la remet pas."""
        OrganismeFactory(uuid_organisme=UUID_LTC)
        compte = self.connexion(idp, fournisseur)
        compte.id_organisme = None
        compte.save()
        assert self.connexion(idp, fournisseur).id_organisme_id is None

    def test_meme_nom_sous_un_autre_uuid_le_lien_est_retenu(self, idp, fournisseur):
        """Organisme saisi à la main dans CICADA : reconnu à son nom, puis à l'uuid du fournisseur."""
        organisme = OrganismeFactory(nom_organisme='lannion tregor communaute')
        assert self.connexion(idp, fournisseur).id_organisme_id == organisme.uuid_organisme
        organisme.refresh_from_db()
        assert str(organisme.uuid_organisme) != UUID_LTC
        assert organisme.additional_data[oidc_organismes.CLE_LIENS] == {'rnf': TRANSMIS}
        # Renommé dans CICADA, il reste l'organisme de ce groupe.
        organisme.nom_organisme = 'LTC'
        organisme.save()
        Role.objects.filter(email='camille@rnf.example').delete()
        assert self.connexion(idp, fournisseur).id_organisme_id == organisme.uuid_organisme
        assert BibOrganismes.objects.count() == 1

    def test_organisme_inconnu_le_compte_reste_sans_organisme(self, idp, fournisseur):
        compte = self.connexion(idp, fournisseur)
        assert compte.id_organisme_id is None
        assert not BibOrganismes.objects.exists()
        notification = notifications_organisme().get()
        assert notification.recipient == self.super_admin and notification.related_user == compte
        assert 'Lannion-Trégor Communauté' in notification.title
        # Prévenu une fois, pas à chaque connexion.
        self.connexion(idp, fournisseur)
        assert notifications_organisme().count() == 1
        # L'organisme créé sous ce nom, la connexion suivante y rattache le compte.
        organisme = OrganismeFactory(nom_organisme='Lannion Tregor Communaute')
        assert self.connexion(idp, fournisseur).id_organisme_id == organisme.uuid_organisme

    def test_organisme_inconnu_cree_si_le_fournisseur_l_autorise(self, idp, fournisseur):
        """Créé avec l'uuid et le nom du fournisseur, son identifiant gardé pour mémoire."""
        fournisseur.creer_organismes = True
        fournisseur.save()
        compte = self.connexion(idp, fournisseur)
        organisme = BibOrganismes.objects.get()
        assert compte.id_organisme_id == organisme.uuid_organisme
        assert (str(organisme.uuid_organisme), organisme.nom_organisme) == (UUID_LTC, 'Lannion-Trégor Communauté')
        assert organisme.additional_data == {'source': 'oidc', oidc_organismes.CLE_LIENS: {'rnf': TRANSMIS}}
        notification = notifications_organisme().get()
        assert notification.related_organisme == organisme and notification.action_url == '/administration/organismes'
        # Une seconde personne du même organisme le rejoint.
        client, retour = parcours(idp, fournisseur, {'sub': 'kc-2', 'email': 'dominique@rnf.example'}, acces=ORGANISME)
        assert ticket(client, retour).status_code == 200
        assert BibOrganismes.objects.count() == 1 and notifications_organisme().count() == 1
        assert Role.objects.get(email='dominique@rnf.example').id_organisme_id == organisme.uuid_organisme

    def test_le_nom_seul_suffit(self, idp, fournisseur):
        """Fournisseur qui ne transmet que le nom : rapproché par le nom, créé sous un uuid CICADA."""
        fournisseur.creer_organismes = True
        fournisseur.save()
        compte = self.connexion(idp, fournisseur, {'nom_organisme': 'CEN Lorraine'})
        organisme = BibOrganismes.objects.get()
        assert compte.id_organisme_id == organisme.uuid_organisme and organisme.nom_organisme == 'CEN Lorraine'
        Role.objects.filter(email='camille@rnf.example').delete()
        assert self.connexion(idp, fournisseur, {'nom_organisme': 'cen-lorraine'}).id_organisme_id \
            == organisme.uuid_organisme
        assert BibOrganismes.objects.count() == 1

    def test_uuid_inconnu_sans_nom_rien_n_est_cree(self, idp, fournisseur):
        fournisseur.creer_organismes = True
        fournisseur.save()
        assert self.connexion(idp, fournisseur, {'uuid_organisme': UUID_LTC}).id_organisme_id is None
        assert not BibOrganismes.objects.exists() and notifications_organisme().count() == 1

    def test_plusieurs_organismes_transmis_aucun_n_est_choisi(self, idp, fournisseur):
        OrganismeFactory(uuid_organisme=UUID_LTC)
        compte = self.connexion(idp, fournisseur, {
            'uuid_organisme': [UUID_LTC, '7d0c2a44-6b7e-4f7b-8a39-0e2b6f3f5a01'],
            'nom_organisme': ['Lannion-Trégor Communauté', 'CEN Lorraine']})
        assert compte.id_organisme_id is None
        assert 'CEN Lorraine' in notifications_organisme().get().message

    def test_plusieurs_organismes_de_meme_nom_aucun_n_est_choisi(self, idp, fournisseur):
        OrganismeFactory(nom_organisme='Lannion-Trégor Communauté')
        OrganismeFactory(nom_organisme='LANNION TREGOR COMMUNAUTE')
        assert self.connexion(idp, fournisseur).id_organisme_id is None
        assert notifications_organisme().count() == 1

    @pytest.mark.parametrize('organisme', [
        {'groups': ['/organisme/lannion-tregor-communaute']},      # pas de mappeur d'attributs
        {'uuid_organisme': [], 'nom_organisme': ''},
        {'uuid_organisme': None, 'nom_organisme': ['  ']},
    ])
    def test_rien_de_transmis(self, idp, fournisseur, organisme):
        OrganismeFactory(uuid_organisme=UUID_LTC, nom_organisme='Lannion-Trégor Communauté')
        assert self.connexion(idp, fournisseur, organisme).id_organisme_id is None
        assert not notifications_organisme().exists()

    def test_un_refus_ne_cree_rien(self, idp, fournisseur):
        """Compte désactivé : ni organisme créé, ni compte rattaché."""
        fournisseur.creer_organismes = True
        fournisseur.save()
        compte = UserFactory(email='camille@rnf.example', active=False)
        _client, retour = parcours(idp, fournisseur, {}, acces=ORGANISME)
        assert erreur(retour) == 'compte_desactive'
        compte.refresh_from_db()
        assert compte.id_organisme_id is None and not BibOrganismes.objects.exists()


# --------------------------------------------------------------------------- #
# Sites transmis par le fournisseur
# --------------------------------------------------------------------------- #

#: Ce qu'un mappeur Keycloak « Group Membership » (chemin complet) donne.
GROUPES = {'groups': ['/applications/cicada', '/organismes/ltc', '/reserves/RNN41', '/reserves/rnn76/referent']}


def notifications_site():
    return Notification.objects.filter(reference__startswith='site-fournisseur')


def rattachements(compte):
    """{identifiant local du site: référent validé ?}"""
    return {r.id_site.id_local: r.referent and r.referent_valid
            for r in CorRoleSite.objects.filter(id_role=compte).select_related('id_site')}


class TestSitesDuFournisseur:
    @pytest.fixture(autouse=True)
    def reglage(self, fournisseur):
        fournisseur.nouveaux_comptes = FournisseurIdentite.NOUVEAUX_CREER
        fournisseur.reprendre_sites = True
        fournisseur.save()
        self.super_admin = SuperAdminFactory()
        self.sillon = SiteFactory(id_local='RNN41', nom_site='Sillon de Talbert')
        self.iroise = SiteFactory(id_local='RNN76', nom_site='Iroise')

    def connexion(self, idp, fournisseur, groupes=None, claims=None):
        client, retour = parcours(idp, fournisseur, claims or {}, acces=GROUPES if groupes is None else groupes)
        assert ticket(client, retour).status_code == 200
        return Role.objects.get(email='camille@rnf.example')

    def test_sans_le_reglage_rien_ne_change(self, idp, fournisseur):
        fournisseur.reprendre_sites = False
        fournisseur.save()
        assert rattachements(self.connexion(idp, fournisseur)) == {}
        assert CompteFournisseur.objects.get().sites_poses_le is None

    def test_compte_cree_rattache_a_ses_sites(self, idp, fournisseur):
        """Membre d'une réserve, référent de l'autre ; le code se compare sans casse."""
        compte = self.connexion(idp, fournisseur)
        assert rattachements(compte) == {'RNN41': False, 'RNN76': True}
        assert compte.role_level == 'utilisateur'
        assert CompteFournisseur.objects.get().sites_poses_le is not None
        assert compte.can_manage_site(self.iroise) and not compte.can_manage_site(self.sillon)
        assert not notifications_site().exists()

    def test_compte_existant_rattache_a_sa_connexion_suivante(self, idp, fournisseur):
        """Un compte déjà venu avant le réglage reçoit ses sites à sa connexion suivante."""
        fournisseur.reprendre_sites = False
        fournisseur.save()
        self.connexion(idp, fournisseur)
        fournisseur.reprendre_sites = True
        fournisseur.save()
        assert rattachements(self.connexion(idp, fournisseur)) == {'RNN41': False, 'RNN76': True}

    def test_revendication_dans_l_id_token(self, idp, fournisseur):
        compte = self.connexion(idp, fournisseur, groupes={}, claims={'groups': '/reserves/RNN41'})
        assert rattachements(compte) == {'RNN41': False}

    def test_une_seule_fois(self, idp, fournisseur):
        """Retiré dans CICADA, le rattachement ne revient pas ; un site ajouté ensuite
        chez le fournisseur n'est plus repris."""
        compte = self.connexion(idp, fournisseur, {'groups': ['/reserves/RNN41']})
        CorRoleSite.objects.filter(id_role=compte).delete()
        assert rattachements(self.connexion(idp, fournisseur)) == {}

    def test_referent_retrograde_dans_cicada_le_reste(self, idp, fournisseur):
        compte = self.connexion(idp, fournisseur)
        CorRoleSite.objects.filter(id_role=compte, id_site=self.iroise).update(referent=False, referent_valid=False)
        assert rattachements(self.connexion(idp, fournisseur)) == {'RNN41': False, 'RNN76': False}

    def test_membre_et_referent_du_meme_site(self, idp, fournisseur):
        compte = self.connexion(idp, fournisseur, {'groups': ['/reserves/RNN41/referent', '/reserves/RNN41']})
        assert rattachements(compte) == {'RNN41': True}

    def test_deja_membre_dans_cicada_devient_referent(self, idp, fournisseur):
        compte = UserFactory(email='camille@rnf.example')
        CorRoleSiteFactory(id_role=compte, id_site=self.iroise)
        assert rattachements(self.connexion(idp, fournisseur)) == {'RNN41': False, 'RNN76': True}

    def test_deja_referent_dans_cicada_n_est_pas_retrograde(self, idp, fournisseur):
        compte = UserFactory(email='camille@rnf.example')
        CorRoleSiteFactory(id_role=compte, id_site=self.sillon, referent=True, referent_valid=True)
        assert rattachements(self.connexion(idp, fournisseur)) == {'RNN41': True, 'RNN76': True}

    def test_site_inconnu_les_autres_sont_rattaches(self, idp, fournisseur):
        compte = self.connexion(idp, fournisseur, {'groups': ['/reserves/RNN41', '/reserves/RNR999']})
        assert rattachements(compte) == {'RNN41': False}
        notification = notifications_site().get()
        assert notification.recipient == self.super_admin and 'RNR999' in notification.title
        # Une seconde personne de la même réserve inconnue : pas de second message.
        client, retour = parcours(idp, fournisseur, {'sub': 'kc-2', 'email': 'dominique@rnf.example'},
                                  acces={'groups': ['/reserves/RNR999']})
        assert ticket(client, retour).status_code == 200
        assert notifications_site().count() == 1

    def test_aucun_site_connu_la_connexion_suivante_reessaie(self, idp, fournisseur):
        compte = self.connexion(idp, fournisseur, {'groups': ['/reserves/RNR999']})
        assert rattachements(compte) == {} and CompteFournisseur.objects.get().sites_poses_le is None
        SiteFactory(id_local='rnr999')
        assert rattachements(self.connexion(idp, fournisseur, {'groups': ['/reserves/RNR999']})) == {'rnr999': False}

    def test_site_inactif_ou_code_porte_par_deux_sites(self, idp, fournisseur):
        SiteFactory(id_local='RNR12', active=False)
        SiteFactory(id_local='RNR13')
        SiteFactory(id_local='rnr13')
        compte = self.connexion(idp, fournisseur, {'groups': ['/reserves/RNR12', '/reserves/RNR13']})
        assert rattachements(compte) == {}
        assert sorted(n.title for n in notifications_site()) == ['Site inconnu : RNR12', 'Site à départager : RNR13']

    @pytest.mark.parametrize('groupes', [
        {},                                                     # pas de mappeur de groupes
        {'groups': ['/applications/cicada', '/reserves', '/reserves/', '/reserves/RNN41/conservateur']},
        {'groups': None},
        {'groups': [{'path': '/reserves/RNN41'}]},
    ])
    def test_rien_de_transmis(self, idp, fournisseur, groupes):
        assert rattachements(self.connexion(idp, fournisseur, groupes)) == {}
        assert not notifications_site().exists()

    def test_redacteur_externe_jamais_rattache(self, idp, fournisseur):
        UserFactory(email='camille@rnf.example', role_level='redacteur')
        assert rattachements(self.connexion(idp, fournisseur)) == {}
        assert CompteFournisseur.objects.get().sites_poses_le is None

    def test_un_refus_ne_rattache_rien(self, idp, fournisseur):
        compte = UserFactory(email='camille@rnf.example', active=False)
        _client, retour = parcours(idp, fournisseur, {}, acces=GROUPES)
        assert erreur(retour) == 'compte_desactive'
        assert rattachements(compte) == {}

    def test_autre_fournisseur_autres_conventions(self, idp, fournisseur):
        """Rôles du client « site:<code INPN> », référents « site:<code>:referent »."""
        fournisseur.revendication_sites = 'resource_access.cicada.roles'
        fournisseur.modele_site = 'site:{code}'
        fournisseur.modele_site_referent = 'site:{code}:referent'
        fournisseur.champ_site = FournisseurIdentite.CHAMP_SITE_INPN
        fournisseur.save()
        SiteFactory(id_local='A', id_inpn='FR3600041')
        SiteFactory(id_local='B', id_inpn='FR3600076')
        compte = self.connexion(idp, fournisseur, {'resource_access': {'cicada': {
            'roles': ['cicada', 'site:FR3600041', 'site:fr3600076:referent']}}})
        assert rattachements(compte) == {'A': False, 'B': True}

    def test_sans_modele_de_referent_personne_n_est_nomme_referent(self, idp, fournisseur):
        fournisseur.modele_site_referent = ''
        fournisseur.save()
        assert rattachements(self.connexion(idp, fournisseur)) == {'RNN41': False}


class TestLectureDesSites:
    """`oidc_sites.sites_de()` et `fusionner()`, sans base."""

    pytestmark = []

    def fournisseur(self, **reglages):
        return FournisseurIdentite(code='x', reprendre_sites=True, **reglages)

    def test_valeur_simple_ou_liste(self):
        f = self.fournisseur(revendication_sites='sites', modele_site='{code}', modele_site_referent='')
        assert oidc_sites.sites_de({'sites': 'rnn41'}, f) == {'RNN41': 'membre'}
        assert oidc_sites.sites_de({'sites': [' RNN41 ', 'RNN76', '']}, f) == {'RNN41': 'membre', 'RNN76': 'membre'}

    def test_le_niveau_le_plus_eleve_l_emporte(self):
        assert oidc_sites.fusionner({'A': 'referent', 'B': 'membre'}, {'A': 'membre', 'B': 'referent'}, None) \
            == {'A': 'referent', 'B': 'referent'}

    def test_un_code_ne_traverse_pas_les_niveaux_du_chemin(self):
        f = self.fournisseur()
        assert oidc_sites.sites_de({'groups': ['/reserves/RNN41/equipe/stagiaires', '/x/reserves/RNN41']}, f) == {}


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

    def test_reprise_de_l_organisme_reglable(self, admin, fournisseur):
        assert (fournisseur.reprendre_organisme, fournisseur.creer_organismes) == (False, False)
        r = admin.patch(f'{URL}{fournisseur.pk}/', {'reprendre_organisme': True, 'creer_organismes': True},
                        format='json')
        assert r.status_code == 200, r.content
        assert (r.json()['reprendre_organisme'], r.json()['creer_organismes']) == (True, True)

    def test_reprise_des_sites_reglable(self, admin, fournisseur):
        """Par défaut : décochée, conventions des groupes Keycloak de RNF."""
        r = admin.get(f'{URL}{fournisseur.pk}/').json()
        assert (r['reprendre_sites'], r['revendication_sites'], r['modele_site'], r['modele_site_referent'],
                r['champ_site']) == (False, 'groups', '/reserves/{code}', '/reserves/{code}/referent', 'id_local')
        r = admin.patch(f'{URL}{fournisseur.pk}/', {
            'reprendre_sites': True, 'revendication_sites': ' sites ', 'modele_site': 'site:{code}',
            'modele_site_referent': '', 'champ_site': 'id_inpn'}, format='json')
        assert r.status_code == 200, r.content
        fournisseur.refresh_from_db()
        assert (fournisseur.reprendre_sites, fournisseur.revendication_sites, fournisseur.modele_site,
                fournisseur.modele_site_referent, fournisseur.champ_site) == (True, 'sites', 'site:{code}', '', 'id_inpn')

    @pytest.mark.parametrize('saisie, champ', [
        ({'modele_site': '/reserves/'}, 'modele_site'),
        ({'modele_site': '/{code}/{code}'}, 'modele_site'),
        ({'modele_site': ''}, 'modele_site'),
        ({'revendication_sites': ' '}, 'revendication_sites'),
        ({'modele_site_referent': '/referents'}, 'modele_site_referent'),
        ({'modele_site_referent': '/reserves/{code}'}, 'modele_site_referent'),
        ({'champ_site': 'nom_site'}, 'champ_site'),
    ])
    def test_reprise_des_sites_reglage_refuse(self, admin, fournisseur, saisie, champ):
        r = admin.patch(f'{URL}{fournisseur.pk}/', {'reprendre_sites': True, **saisie}, format='json')
        assert r.status_code == 400 and set(r.json()) - {'correlation_id'} == {champ}, r.content

    def test_un_modele_incomplet_ne_gene_pas_tant_que_la_reprise_est_decochee(self, admin, fournisseur):
        r = admin.patch(f'{URL}{fournisseur.pk}/', {'modele_site': ''}, format='json')
        assert r.status_code == 200, r.content
        r = admin.patch(f'{URL}{fournisseur.pk}/', {'reprendre_sites': True}, format='json')
        assert r.status_code == 400 and 'modele_site' in r.json()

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
