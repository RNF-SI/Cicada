"""
Connexion par un fournisseur d'identité OpenID Connect (Keycloak, Entra ID…) — #690.

Flux « authorization code » avec PKCE (S256), état (`state`) et `nonce` :

1. ``debut()`` — construit l'adresse d'autorisation du fournisseur. L'état, le
   nonce et le vérificateur PKCE voyagent dans un **cookie signé** posé sur le
   navigateur qui démarre la connexion : rien à partager entre processus, et
   un retour reçu par un autre navigateur est refusé (connexion forcée).
2. ``retour()`` — échange le code contre les jetons, **valide l'id_token**
   (signature par les clés publiées du fournisseur, émetteur, audience,
   expiration, nonce), lit l'identité, vérifie le rôle exigé, puis rattache la
   personne à son compte CICADA (``compte_pour()``).
3. La vue ouvre une session CICADA ordinaire (mêmes jetons JWT que les autres
   modes) et la remet au frontend par un **ticket à usage unique**, lié lui
   aussi au navigateur par un cookie : aucun jeton CICADA ne passe dans une
   adresse.

Application installée (extension QGIS…) : elle ne peut pas lire le cookie du
navigateur qui a fait la connexion. Elle démarre donc la connexion dans le
navigateur du poste avec ``application=<port>&defi=<S256(vérificateur)>`` ; le
retour du fournisseur arrive toujours sur CICADA (aucune adresse nouvelle à
déclarer chez lui), puis CICADA remet le ticket à l'application sur
``http://127.0.0.1:<port>/`` (RFC 8252). Le ticket n'est alors plus lié à un
cookie mais au vérificateur, que seule l'application détient : intercepté sur
la boucle locale, il ne sert à rien.

Écarts voulus avec pypnusershub (GeoNature) : identifiant ``sub`` retenu et
prioritaire sur l'email, email non vérifié jamais utilisé pour rapprocher un
compte existant, compte désactivé ou anonymisé refusé, erreurs du fournisseur
rendues lisibles sur la page de connexion.

Bibliothèques : ``requests`` et ``PyJWT`` (déjà présentes), pas d'authlib.
"""
import base64
import hashlib
import logging
import secrets
import time
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlencode

import jwt
import requests
from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)

DELAI_HTTP = 10
DUREE_ETAT = 600            # secondes pour revenir du fournisseur
DUREE_TICKET = 60           # secondes pour échanger le ticket
DUREE_METADONNEES = 3600
SEL_ETAT = 'cicada.oidc.etat'
SEL_TICKET = 'cicada.oidc.ticket'
ADRESSE_APPLICATION = 'http://127.0.0.1:{port}/'
COOKIE_ETAT = 'cicada_oidc'
COOKIE_TICKET = 'cicada_oidc_ticket'
CHEMIN_COOKIES = '/api/auth/'
#: Raison d'un refus, rendue par le fournisseur à la page de connexion (#952).
PREFIXE_ETAT_REFUS = 'sso_erreur.'
ALGORITHMES = ('RS256', 'RS384', 'RS512', 'PS256', 'PS384', 'PS512', 'ES256', 'ES384', 'ES512')


class ErreurOidc(Exception):
    """Refus ou panne, avec un code stable que la page de connexion traduit."""

    def __init__(self, code, message, journal=''):
        super().__init__(message)
        self.code = code
        self.message = message
        self.journal = journal or code


# --------------------------------------------------------------------------- #
# Secret du client (chiffré en base)
# --------------------------------------------------------------------------- #

def _fernet():
    from cryptography.fernet import Fernet

    cle = base64.urlsafe_b64encode(
        hashlib.sha256((settings.SECRET_KEY + ':cicada-oidc-client').encode('utf-8')).digest())
    return Fernet(cle)


def chiffrer(texte):
    return _fernet().encrypt(texte.encode('utf-8')).decode('ascii') if texte else ''


def dechiffrer(texte):
    if not texte:
        return ''
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(texte.encode('ascii')).decode('utf-8')
    except (InvalidToken, ValueError):
        logger.error("OIDC : secret du client indéchiffrable (SECRET_KEY modifiée ?) — à ressaisir")
        return ''


# --------------------------------------------------------------------------- #
# Découverte
# --------------------------------------------------------------------------- #

def adresse_decouverte(issuer):
    return issuer.rstrip('/') + '/.well-known/openid-configuration'


def metadonnees(fournisseur, frais=False):
    """Document de découverte du fournisseur, gardé une heure."""
    cle = f'oidc:meta:{hashlib.sha256(fournisseur.issuer.encode()).hexdigest()[:24]}'
    if not frais:
        garde = cache.get(cle)
        if garde:
            return garde
    try:
        reponse = requests.get(adresse_decouverte(fournisseur.issuer), timeout=DELAI_HTTP,
                               allow_redirects=False)
    except requests.RequestException as exc:
        raise ErreurOidc('fournisseur_injoignable', "Le fournisseur d'identité est injoignable.",
                         f'decouverte-{type(exc).__name__}')
    if reponse.status_code != 200:
        raise ErreurOidc('fournisseur_injoignable', "Le fournisseur d'identité ne répond pas correctement.",
                         f'decouverte-{reponse.status_code}')
    try:
        meta = reponse.json()
    except ValueError:
        raise ErreurOidc('fournisseur_injoignable', "Réponse illisible du fournisseur d'identité.", 'decouverte-json')
    if (meta.get('issuer') or '').rstrip('/') != fournisseur.issuer.rstrip('/'):
        # Une adresse mal recopiée (http au lieu de https, realm…) ferait
        # refuser chaque id_token : autant le dire ici.
        raise ErreurOidc('configuration_invalide',
                         f"Le fournisseur se déclare « {meta.get('issuer')} », pas « {fournisseur.issuer} ».",
                         'decouverte-issuer')
    for cle_requise in ('authorization_endpoint', 'token_endpoint', 'jwks_uri'):
        if not meta.get(cle_requise):
            raise ErreurOidc('configuration_invalide', f"Découverte incomplète : « {cle_requise} » absent.",
                             f'decouverte-{cle_requise}')
    cache.set(cle, meta, DUREE_METADONNEES)
    return meta


# --------------------------------------------------------------------------- #
# Adresses de retour
# --------------------------------------------------------------------------- #

def racine_publique(request):
    """Adresse publique de l'instance : celle déclarée, sinon celle de la requête."""
    from apps.search import identite

    url = identite.url_publique()
    return url.rstrip('/') if url else request.build_absolute_uri('/').rstrip('/')


def adresse_retour(fournisseur, racine):
    """À déclarer chez le fournisseur (« Valid redirect URIs » dans Keycloak)."""
    return f'{racine}/api/auth/oidc/{fournisseur.code}/retour/'


def adresse_apres_deconnexion(racine):
    """À déclarer chez le fournisseur (« Valid post logout redirect URIs »)."""
    return f'{racine}/auth/login'


def suite_sure(suite):
    """Page où revenir après la connexion : un chemin de l'application, rien d'autre."""
    if not isinstance(suite, str) or not suite.startswith('/') or suite.startswith('//') \
            or '\\' in suite or suite.startswith('/api/') or len(suite) > 500:
        return '/'
    return suite


# --------------------------------------------------------------------------- #
# 1. Début : vers le fournisseur
# --------------------------------------------------------------------------- #

def _defi_pkce(verificateur):
    return base64.urlsafe_b64encode(hashlib.sha256(verificateur.encode('ascii')).digest()).rstrip(b'=').decode()


def application_sure(port, defi):
    """`{'p': port, 'd': defi}` d'une application installée, ou ErreurOidc."""
    try:
        port = int(port)
    except (TypeError, ValueError):
        port = 0
    if not 1024 <= port <= 65535 or not isinstance(defi, str) or len(defi) != 43 \
            or not all(c.isalnum() or c in '-_' for c in defi):
        raise ErreurOidc('application_invalide', "La demande de connexion de l'application est invalide.",
                         'application-invalide')
    return {'p': port, 'd': defi}


def adresse_application(application, **params):
    """Retour vers l'application installée, sur la boucle locale."""
    return ADRESSE_APPLICATION.format(port=application['p']) + '?' + urlencode(params)


def debut(fournisseur, racine, suite, application=None):
    """(adresse d'autorisation, valeur signée du cookie d'état).

    `application` : retour vers une application installée (`application_sure()`)."""
    meta = metadonnees(fournisseur)
    etat, nonce, verificateur = (secrets.token_urlsafe(32) for _ in range(3))
    params = {
        'response_type': 'code',
        'client_id': fournisseur.client_id,
        'redirect_uri': adresse_retour(fournisseur, racine),
        'scope': fournisseur.scopes or 'openid email profile',
        'state': etat,
        'nonce': nonce,
        'code_challenge': _defi_pkce(verificateur),
        'code_challenge_method': 'S256',
    }
    cookie = signing.dumps({'f': fournisseur.code, 's': etat, 'n': nonce, 'v': verificateur,
                            'r': racine, 'suite': suite_sure(suite), 'app': application}, salt=SEL_ETAT)
    separateur = '&' if '?' in meta['authorization_endpoint'] else '?'
    return meta['authorization_endpoint'] + separateur + urlencode(params), cookie


# --------------------------------------------------------------------------- #
# 2. Retour : jetons, identité
# --------------------------------------------------------------------------- #

@dataclass
class Identite:
    sujet: str
    email: str
    email_verifie: bool | None
    prenom: str = ''
    nom: str = ''
    identifiant: str = ''
    roles: set = field(default_factory=set)
    #: Ce que le fournisseur dit de l'organisme de la personne
    #: (`oidc_organismes.organisme_de()`) : {'uuid': […], 'nom': […], 'id': […]}.
    organisme: dict = field(default_factory=dict)
    #: Ce que le fournisseur dit des sites de la personne
    #: (`oidc_sites.sites_de()`) : {CODE: 'membre' | 'referent'}.
    sites: dict = field(default_factory=dict)
    id_token: str = ''
    #: Jeton de rafraîchissement du fournisseur : gardé chiffré côté serveur
    #: (`SessionFournisseur`), jamais dans l'adresse ni le navigateur.
    refresh_token: str = ''


def lire_etat(fournisseur, cookie, etat_recu):
    try:
        donnees = signing.loads(cookie or '', salt=SEL_ETAT, max_age=DUREE_ETAT)
    except signing.BadSignature:
        raise ErreurOidc('session_expiree', "La connexion a pris trop de temps ou a été ouverte dans un autre "
                         "navigateur. Recommencez.", 'etat-absent')
    if donnees.get('f') != fournisseur.code or not secrets.compare_digest(donnees.get('s', ''), etat_recu or ''):
        raise ErreurOidc('session_expiree', "La connexion a été interrompue. Recommencez.", 'etat-different')
    return donnees


def _valider_jeton(jeton, meta, fournisseur, audience=True, nonce=None):
    """Claims d'un jeton signé par le fournisseur, ou ErreurOidc."""
    try:
        cle = jwt.PyJWKClient(meta['jwks_uri'], cache_keys=True, timeout=DELAI_HTTP).get_signing_key_from_jwt(jeton)
        algos = [a for a in (meta.get('id_token_signing_alg_values_supported') or ALGORITHMES) if a in ALGORITHMES]
        claims = jwt.decode(
            jeton, cle.key, algorithms=algos or list(ALGORITHMES),
            audience=fournisseur.client_id if audience else None,
            issuer=meta['issuer'], leeway=60,
            options={'verify_aud': audience, 'require': ['exp', 'iat', 'iss', 'sub'] if audience else ['exp']},
        )
    except (jwt.PyJWKClientError, jwt.InvalidTokenError) as exc:
        raise ErreurOidc('jeton_invalide', "La réponse du fournisseur d'identité n'a pas pu être vérifiée.",
                         f'jeton-{type(exc).__name__}')
    if nonce is not None and not secrets.compare_digest(str(claims.get('nonce', '')), nonce):
        raise ErreurOidc('jeton_invalide', "La réponse du fournisseur d'identité n'a pas pu être vérifiée.",
                         'jeton-nonce')
    return claims


def roles_de(claims, client_id):
    """Rôles et groupes portés par un jeton (formes Keycloak et génériques)."""
    roles = set()
    for valeur in (claims.get('roles'), (claims.get('realm_access') or {}).get('roles'),
                   ((claims.get('resource_access') or {}).get(client_id) or {}).get('roles')):
        if isinstance(valeur, list):
            roles.update(str(v) for v in valeur)
    for groupe in claims.get('groups') or []:
        groupe = str(groupe)
        roles.add(groupe)
        roles.add(groupe.rstrip('/').rsplit('/', 1)[-1])     # « /RNF/cicada » → aussi « cicada »
    return roles


def echanger(fournisseur, donnees_etat, code):
    """Identité de la personne, à partir du code reçu au retour."""
    meta = metadonnees(fournisseur)
    try:
        reponse = requests.post(
            meta['token_endpoint'],
            data={'grant_type': 'authorization_code', 'code': code,
                  'redirect_uri': adresse_retour(fournisseur, donnees_etat['r']),
                  'code_verifier': donnees_etat['v'], 'client_id': fournisseur.client_id},
            auth=(fournisseur.client_id, dechiffrer(fournisseur.client_secret_chiffre)),
            timeout=DELAI_HTTP, allow_redirects=False,
        )
    except requests.RequestException as exc:
        raise ErreurOidc('fournisseur_injoignable', "Le fournisseur d'identité est injoignable.",
                         f'echange-{type(exc).__name__}')
    if reponse.status_code != 200:
        # Code expiré ou déjà servi, secret refusé, adresse de retour non déclarée…
        logger.warning("OIDC %s : échange du code refusé (%s)", fournisseur.code, reponse.status_code)
        raise ErreurOidc('echange_refuse', "Le fournisseur d'identité a refusé la connexion. Recommencez ; "
                         "si cela persiste, prévenez l'administrateur.", f'echange-{reponse.status_code}')
    try:
        jetons = reponse.json()
    except ValueError:
        raise ErreurOidc('echange_refuse', "Réponse illisible du fournisseur d'identité.", 'echange-json')
    if not jetons.get('id_token'):
        raise ErreurOidc('echange_refuse', "Le fournisseur n'a pas renvoyé d'identité (portée « openid » absente ?).",
                         'echange-sans-id-token')
    return _identite_de_jetons(fournisseur, meta, jetons, nonce=donnees_etat['n'])


def _identite_de_jetons(fournisseur, meta, jetons, nonce=None):
    """Identité portée par une réponse du point « token » : à la connexion
    (``nonce`` contrôlé, id_token obligatoire) ou au rafraîchissement (id_token
    facultatif : certains fournisseurs ne le renvoient pas, l'identifiant et les
    rôles se lisent alors dans le jeton d'accès signé)."""
    claims = {}
    if jetons.get('id_token'):
        claims = _valider_jeton(jetons['id_token'], meta, fournisseur, nonce=nonce)
    from . import oidc_organismes, oidc_sites

    roles = roles_de(claims, fournisseur.client_id)
    organisme = oidc_organismes.organisme_de(claims)
    sites = oidc_sites.sites_de(claims, fournisseur)
    # Keycloak range ses rôles dans le jeton d'accès, pas dans l'id_token. On
    # ne le lit que s'il est un JWT signé par ce même fournisseur.
    acces = jetons.get('access_token') or ''
    if acces.count('.') == 2:
        try:
            claims_acces = _valider_jeton(acces, meta, fournisseur, audience=False)
            roles |= roles_de(claims_acces, fournisseur.client_id)
            organisme = {**oidc_organismes.organisme_de(claims_acces), **organisme}
            sites = oidc_sites.fusionner(sites, oidc_sites.sites_de(claims_acces, fournisseur))
            if not claims.get('sub') and claims_acces.get('sub'):
                claims = {**claims, 'sub': claims_acces['sub']}
        except ErreurOidc:
            pass
    # Email ou noms absents de l'id_token : le point « userinfo ».
    if (not claims.get('email') or not claims.get('given_name')) and meta.get('userinfo_endpoint') and acces:
        try:
            info = requests.get(meta['userinfo_endpoint'], headers={'Authorization': f'Bearer {acces}'},
                                timeout=DELAI_HTTP, allow_redirects=False)
            if info.status_code == 200 and (not claims.get('sub')
                                            or str(info.json().get('sub')) == str(claims['sub'])):
                claims = {**info.json(), **claims}
                roles |= roles_de(info.json(), fournisseur.client_id)
                organisme = {**oidc_organismes.organisme_de(info.json()), **organisme}
                sites = oidc_sites.fusionner(sites, oidc_sites.sites_de(info.json(), fournisseur))
        except (requests.RequestException, ValueError):
            pass
    if not claims.get('sub'):
        raise ErreurOidc('jeton_invalide', "La réponse du fournisseur d'identité n'a pas pu être vérifiée.",
                         'jeton-sans-sujet')

    verifie = claims.get('email_verified')
    if isinstance(verifie, str):
        verifie = verifie.lower() == 'true'
    return Identite(
        sujet=str(claims['sub']),
        email=(claims.get('email') or '').strip(),
        email_verifie=verifie if isinstance(verifie, bool) else None,
        prenom=(claims.get('given_name') or '').strip(),
        nom=(claims.get('family_name') or '').strip(),
        identifiant=(claims.get('preferred_username') or '').strip(),
        roles=roles,
        organisme=organisme,
        sites=sites,
        id_token=jetons.get('id_token') or '',
        refresh_token=jetons.get('refresh_token') or '',
    )


# --------------------------------------------------------------------------- #
# Rapprochement avec un compte CICADA
# --------------------------------------------------------------------------- #

def compte_pour(fournisseur, identite):
    """
    Le compte CICADA de la personne, ou ErreurOidc.

    1. **Rôle exigé** (s'il est réglé) : revérifié à chaque connexion — le
       retirer chez le fournisseur coupe l'accès, comme UsersHub (#764).
    2. Compte déjà **lié** à cet identifiant ``sub`` chez ce fournisseur.
    3. Sinon, compte CICADA de **même email**, seulement si le fournisseur ne
       dit pas cet email non vérifié : sans cela, se déclarer l'email d'un
       administrateur suffirait à prendre son compte.
    4. Sinon, compte **créé** si le fournisseur l'autorise (simple utilisateur),
       refus sinon.

    Les droits (rôle CICADA, plans) ne sont jamais touchés, à deux exceptions
    près, chacune réglée sur le fournisseur :

    - un compte **sans organisme** reçoit, une seule fois, celui que transmet
      le fournisseur (``oidc_organismes``) ;
    - le compte est **rattaché aux sites** que transmet le fournisseur, une
      seule fois ; rien n'est jamais retiré (``oidc_sites``).
    """
    from apps.users.models import Role

    from ..models import CompteFournisseur, FournisseurIdentite
    from . import oidc_organismes, oidc_sites

    constat = None
    constats_sites = []

    if fournisseur.role_requis and fournisseur.role_requis not in identite.roles:
        raise ErreurOidc('acces_refuse', f"Votre compte {fournisseur.libelle} ne donne pas accès à CICADA. "
                         "Demandez cet accès à votre administrateur.", 'role-absent')

    with transaction.atomic():
        lien = (CompteFournisseur.objects.select_for_update().select_related('compte')
                .filter(fournisseur=fournisseur, sujet=identite.sujet).first())
        if lien is not None:
            compte = lien.compte
        else:
            if not identite.email:
                raise ErreurOidc('email_absent', f"Votre compte {fournisseur.libelle} n'a pas d'adresse email : "
                                 "CICADA ne peut pas vous reconnaître.", 'email-absent')
            email = Role.objects.normalize_email(identite.email)
            compte = (Role.objects.select_for_update()
                      .filter(email__iexact=email, is_anonymized=False).first())
            if compte is not None:
                if identite.email_verifie is False:
                    raise ErreurOidc('email_non_verifie',
                                     f"Votre adresse email n'est pas vérifiée chez {fournisseur.libelle}. "
                                     "Vérifiez-la, puis reconnectez-vous.", 'email-non-verifie')
                if CompteFournisseur.objects.filter(fournisseur=fournisseur, compte=compte).exists():
                    # Ce compte CICADA est déjà lié à une AUTRE identité chez ce fournisseur.
                    raise ErreurOidc('compte_deja_lie', "Un autre compte de ce fournisseur est déjà relié à votre "
                                     "compte CICADA. Contactez un administrateur.", 'compte-deja-lie')
                if compte.rang() >= 1:
                    logger.warning("OIDC %s : compte élevé %s rattaché par son email", fournisseur.code, compte.pk)
            elif fournisseur.nouveaux_comptes != FournisseurIdentite.NOUVEAUX_CREER:
                raise ErreurOidc('compte_inconnu', f"Aucun compte CICADA ne correspond à votre compte "
                                 f"{fournisseur.libelle}. Demandez-en un à votre administrateur.", 'compte-inconnu')
            else:
                if fournisseur.reprendre_organisme:
                    constat = oidc_organismes.organisme_pour(fournisseur, identite)
                compte = Role(
                    email=email, nom_role=identite.nom[:50] or None, prenom_role=identite.prenom[:50] or None,
                    identifiant=identite.identifiant[:100] or None, role_level='utilisateur',
                    active=True, pending_validation=False,
                    id_organisme=constat.organisme if constat else None,
                )
                # Connexion par le fournisseur seulement, jusqu'à ce que la
                # personne choisisse un mot de passe CICADA.
                compte.set_unusable_password()
                compte.save()
                logger.info("OIDC %s : compte %s créé", fournisseur.code, compte.pk)
            lien = CompteFournisseur.objects.create(
                compte=compte, fournisseur=fournisseur, sujet=identite.sujet,
                organisme_pose_le=timezone.now() if constat and constat.organisme else None,
            )

        if compte.is_anonymized or not compte.active or not compte.is_active:
            raise ErreurOidc('compte_desactive', "Ce compte CICADA est désactivé.", 'compte-desactive')
        if compte.pending_validation:
            raise ErreurOidc('compte_en_attente', "Votre compte CICADA est en attente de validation par un "
                             "administrateur.", 'compte-en-attente')

        # Le fournisseur fait foi sur le nom ; l'email suit s'il est libre.
        modifie = []
        if identite.nom and compte.nom_role != identite.nom[:50]:
            compte.nom_role = identite.nom[:50]; modifie.append('nom_role')
        if identite.prenom and compte.prenom_role != identite.prenom[:50]:
            compte.prenom_role = identite.prenom[:50]; modifie.append('prenom_role')
        if identite.email and identite.email_verifie is not False and compte.email.lower() != identite.email.lower() \
                and not Role.objects.filter(email__iexact=identite.email).exclude(pk=compte.pk).exists():
            compte.email = Role.objects.normalize_email(identite.email); modifie.append('email')
        # Organisme transmis par le fournisseur : compte sans organisme
        # seulement, et une seule fois — retiré ensuite dans CICADA, il ne
        # revient pas.
        champs_lien = ['derniere_connexion']
        if (constat is None and fournisseur.reprendre_organisme and compte.id_organisme_id is None
                and lien.organisme_pose_le is None):
            constat = oidc_organismes.organisme_pour(fournisseur, identite)
            if constat.organisme is not None:
                compte.id_organisme = constat.organisme; modifie.append('id_organisme')
                lien.organisme_pose_le = timezone.now(); champs_lien.append('organisme_pose_le')
                logger.info("OIDC %s : compte %s rattaché à l'organisme %s transmis par le fournisseur",
                            fournisseur.code, compte.pk, constat.organisme.pk)
        if modifie:
            compte.save(update_fields=modifie)
        # Sites transmis par le fournisseur : une seule fois par compte.
        constats_sites, sites_repris = oidc_sites.rattacher(fournisseur, identite, compte, lien)
        if sites_repris:
            lien.sites_poses_le = timezone.now(); champs_lien.append('sites_poses_le')
        lien.derniere_connexion = timezone.now()
        lien.save(update_fields=champs_lien)
    oidc_organismes.signaler(compte, fournisseur, constat)
    oidc_sites.signaler(compte, fournisseur, constats_sites)
    return compte


# --------------------------------------------------------------------------- #
# 3. Ticket : la session CICADA remise au frontend
# --------------------------------------------------------------------------- #

def emettre_ticket(compte, fournisseur, id_token, session_id='', defi=None):
    """(ticket à mettre dans l'adresse, valeur du cookie qui le lie au navigateur).

    Avec `defi` (application installée), le ticket est lié au vérificateur PKCE
    de l'application et non à un cookie : la valeur de cookie rendue ne sert pas."""
    lien_navigateur = secrets.token_urlsafe(24)
    ticket = signing.dumps({
        'c': compte.pk, 'f': fournisseur.code, 'i': id_token if fournisseur.deconnexion_fournisseur else '',
        'h': hashlib.sha256(lien_navigateur.encode()).hexdigest(), 'j': secrets.token_hex(8),
        's': str(session_id or ''), **({'d': defi} if defi else {}),
    }, salt=SEL_TICKET, compress=True)
    return ticket, lien_navigateur


def lire_ticket(ticket, lien_navigateur, verificateur=None):
    """(compte, fournisseur, id_token, session) du ticket, une seule fois, ou ErreurOidc.

    Un ticket d'application installée se présente avec son `verificateur`, pas
    avec le cookie du navigateur."""
    from apps.users.models import Role

    from ..models import FournisseurIdentite

    try:
        donnees = signing.loads(ticket or '', salt=SEL_TICKET, max_age=DUREE_TICKET)
    except signing.BadSignature:
        raise ErreurOidc('session_expiree', "La connexion a expiré. Recommencez.", 'ticket-invalide')
    if donnees.get('d'):
        if not isinstance(verificateur, str) or not secrets.compare_digest(
                donnees['d'], _defi_pkce(verificateur) if verificateur.isascii() else ''):
            raise ErreurOidc('session_expiree', "La connexion a été ouverte par une autre application. "
                             "Recommencez.", 'ticket-autre-application')
    elif not lien_navigateur or not secrets.compare_digest(
            donnees.get('h', ''), hashlib.sha256(lien_navigateur.encode()).hexdigest()):
        raise ErreurOidc('session_expiree', "La connexion a été ouverte dans un autre navigateur. Recommencez.",
                         'ticket-autre-navigateur')
    # Usage unique (au mieux : le cache est partagé en production).
    if not cache.add(f"oidc:ticket:{donnees['j']}", 1, DUREE_TICKET * 2):
        raise ErreurOidc('session_expiree', "Cette connexion a déjà été utilisée. Recommencez.", 'ticket-rejoue')
    compte = Role.objects.filter(pk=donnees['c']).first()
    fournisseur = FournisseurIdentite.objects.filter(code=donnees['f'], actif=True).first()
    if compte is None or fournisseur is None or not compte.active or compte.is_anonymized:
        raise ErreurOidc('session_expiree', "La connexion n'est plus possible. Recommencez.", 'ticket-perime')
    return compte, fournisseur, donnees.get('i', ''), donnees.get('s', '')


def deconnexion(fournisseur, id_token, racine, etat=None):
    """
    Adresse de fin de session chez le fournisseur, ou '' (rien à faire).

    `etat` : valeur que le fournisseur rend telle quelle à la page de
    connexion (paramètre `state` de la déconnexion OpenID Connect).
    """
    if not fournisseur.deconnexion_fournisseur:
        return ''
    try:
        fin = metadonnees(fournisseur).get('end_session_endpoint')
    except ErreurOidc:
        return ''
    if not fin:
        return ''
    params = {'client_id': fournisseur.client_id, 'post_logout_redirect_uri': adresse_apres_deconnexion(racine)}
    if id_token:
        params['id_token_hint'] = id_token
    if etat:
        params['state'] = etat
    return fin + ('&' if '?' in fin else '?') + urlencode(params)


def sortie_apres_refus(fournisseur, identite, racine, code):
    """
    Refus prononcé par CICADA **après** l'identification (#952) : adresse qui
    ferme la session de la personne chez le fournisseur, ou '' (rien à fermer).

    Sans cela, le fournisseur réutilise sa session à l'essai suivant et rend
    la même identité, donc le même refus, sans laisser choisir un autre
    compte. La raison du refus voyage dans l'état de la déconnexion : la page
    de connexion l'affiche comme un `sso_erreur`. Il faut le jeton de la
    personne : sans lui, le fournisseur demanderait une confirmation.
    """
    if not identite.id_token:
        return ''
    return deconnexion(fournisseur, identite.id_token, racine, etat=PREFIXE_ETAT_REFUS + code)


# --------------------------------------------------------------------------- #
# Vérification depuis les paramètres
# --------------------------------------------------------------------------- #

def tester(fournisseur):
    """Le fournisseur répond-il, avec la bonne adresse ? (n'authentifie personne)."""
    debut_mesure = time.monotonic()
    meta = metadonnees(fournisseur, frais=True)
    return {
        'ok': True,
        'duree_ms': int((time.monotonic() - debut_mesure) * 1000),
        'deconnexion_possible': bool(meta.get('end_session_endpoint')),
        'pkce': 'S256' in (meta.get('code_challenge_methods_supported') or ['S256']),
    }


# --------------------------------------------------------------------------- #
# 4. Session revérifiée chez le fournisseur
# --------------------------------------------------------------------------- #

#: Claim du jeton CICADA qui désigne la `SessionFournisseur`.
CLAIM_SESSION = 'session_fournisseur'
#: Pas de nouvel appel au fournisseur avant ce délai (plusieurs onglets).
INTERVALLE_REVERIFICATION = timedelta(minutes=5)
#: Fournisseur injoignable : la session continue jusqu'à ce délai après la
#: dernière vérification réussie, puis s'arrête.
TOLERANCE_INJOIGNABLE = timedelta(hours=1)
#: Fournisseur qui ne délivre pas de jeton de rafraîchissement : rien à
#: revérifier, la session est bornée.
DUREE_SANS_RAFRAICHISSEMENT = timedelta(hours=8)


def ouvrir_session(compte, fournisseur, identite):
    """Session gardée côté serveur, avec le jeton de rafraîchissement chiffré."""
    from ..models import SessionFournisseur
    from ..sessions import duree_max

    # Les sessions trop vieilles pour encore servir sont effacées au passage.
    SessionFournisseur.objects.filter(compte=compte, ouverte_le__lt=timezone.now() - duree_max()).delete()
    return SessionFournisseur.objects.create(
        compte=compte, fournisseur=fournisseur, sujet=identite.sujet,
        jeton_rafraichissement_chiffre=chiffrer(identite.refresh_token) if identite.refresh_token else '',
    )


def fermer_session(session_id):
    from ..models import SessionFournisseur
    if session_id:
        SessionFournisseur.objects.filter(pk=session_id).delete()


def reverifier(session_id):
    """Motif de refus du rafraîchissement d'une session ouverte par un
    fournisseur, ou ``None`` si elle vaut encore.

    Le fournisseur est réinterrogé avec son jeton de rafraîchissement : session
    close chez lui, rôle exigé retiré, autre identité, lien de compte effacé ou
    fournisseur désactivé ferment la session.
    """
    from ..models import CompteFournisseur, SessionFournisseur

    fin = _("Votre session a pris fin : reconnectez-vous.")
    try:
        session = (SessionFournisseur.objects.select_related('fournisseur')
                   .filter(pk=session_id).first())
    except (ValueError, ValidationError):
        return fin
    if session is None or not session.fournisseur.actif:
        return fin
    fournisseur = session.fournisseur
    maintenant = timezone.now()

    if not session.jeton_rafraichissement_chiffre:
        if maintenant - session.ouverte_le > DUREE_SANS_RAFRAICHISSEMENT:
            return fin
        return None
    if maintenant - session.verifiee_le < INTERVALLE_REVERIFICATION:
        return None

    def injoignable(cause):
        if maintenant - session.verifiee_le > TOLERANCE_INJOIGNABLE:
            logger.warning("OIDC %s : session %s close, fournisseur injoignable (%s)",
                           fournisseur.code, session.pk, cause)
            return _("Le fournisseur d'identité est injoignable : reconnectez-vous plus tard.")
        logger.warning("OIDC %s : session %s non revérifiée, fournisseur injoignable (%s)",
                       fournisseur.code, session.pk, cause)
        return None

    try:
        meta = metadonnees(fournisseur)
        reponse = requests.post(
            meta['token_endpoint'],
            data={'grant_type': 'refresh_token', 'client_id': fournisseur.client_id,
                  'refresh_token': dechiffrer(session.jeton_rafraichissement_chiffre)},
            auth=(fournisseur.client_id, dechiffrer(fournisseur.client_secret_chiffre)),
            timeout=DELAI_HTTP, allow_redirects=False,
        )
    except ErreurOidc as exc:
        return injoignable(exc.journal)
    except requests.RequestException as exc:
        return injoignable(type(exc).__name__)
    if reponse.status_code >= 500 or 300 <= reponse.status_code < 400:
        return injoignable(f'http-{reponse.status_code}')
    if reponse.status_code != 200:
        # invalid_grant : session close chez le fournisseur, compte désactivé…
        logger.info("OIDC %s : session %s refusée par le fournisseur (%s)",
                    fournisseur.code, session.pk, reponse.status_code)
        session.delete()
        return fin
    try:
        identite = _identite_de_jetons(fournisseur, meta, reponse.json())
    except (ValueError, ErreurOidc):
        session.delete()
        return fin
    if (identite.sujet != session.sujet
            or (fournisseur.role_requis and fournisseur.role_requis not in identite.roles)
            or not CompteFournisseur.objects.filter(fournisseur=fournisseur, compte_id=session.compte_id,
                                                    sujet=session.sujet).exists()):
        logger.info("OIDC %s : session %s close (rôle, identité ou lien de compte)", fournisseur.code, session.pk)
        session.delete()
        return fin

    session.verifiee_le = maintenant
    champs = ['verifiee_le']
    if identite.refresh_token:
        session.jeton_rafraichissement_chiffre = chiffrer(identite.refresh_token)
        champs.append('jeton_rafraichissement_chiffre')
    session.save(update_fields=champs)
    return None
