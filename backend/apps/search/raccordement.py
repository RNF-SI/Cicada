"""
Configuration effective du raccordement au hub d'exploration (#696, #698).

Une instance se raccorde au hub de deux façons :

- **par l'environnement** (`CICADA_HUB_URL`, `CICADA_HUB_PUSH_TOKEN`,
  `CICADA_HUB_READ_TOKEN`) — le raccordement historique, que garde une instance
  à qui RNF a remis ses jetons (banc d'essai, instances pionnières) ;
- **par adhésion** — l'instance demande à rejoindre l'exploration nationale
  depuis `Administration > Paramètres`, RNF accepte depuis l'admin de l'API de
  suivi, et le hub enrôle les empreintes que l'instance a fournies ;
- **par saisie** (#695) — un super admin pose l'URL et les jetons délivrés par
  `enroler_instance` dans `Administration > Paramètres`. C'est aussi là qu'il
  renouvelle un jeton : lu en base à chaque appel, il est pris en compte sans
  redémarrage, worker et beat Celery compris.

Pour l'URL et les jetons, **l'environnement garde la main** s'il est renseigné
(installations existantes) ; la base sert de repli. Le relais de l'exploration
fait exception : réglé dans l'interface, il prime (cf. `exploration_source()`).

Tout le code qui parle au hub passe par ce module (`hub_url()`,
`jeton_depot()`, `jeton_lecture()`) au lieu de lire les réglages : une lecture
directe de `settings.CICADA_HUB_PUSH_TOKEN` ignorerait silencieusement une
adhésion acceptée, et l'instance continuerait de se croire non raccordée.

## Le jeton du hub ne voyage jamais

L'instance tire elle-même ses deux jetons, les garde chiffrés en base, et
n'envoie que leurs **empreintes SHA-256** — la seule chose que le hub stocke de
toute façon.

## Confirmation par code envoyé par e-mail

RNF prend contact avec l'administrateur déclaré dans la demande, puis lui
envoie **par e-mail** un code de confirmation tiré au hasard par le suivi.
L'administrateur le saisit dans `Administration > Paramètres` : l'instance le
relaie au suivi, qui le vérifie et enrôle alors l'instance sur le hub. Le code
ne transite que dans cette requête — il n'est **jamais** stocké ni journalisé
ici : une base ou un journal copiés ne doivent pas permettre de le rejouer.

Aucun jeton ni aucune empreinte ne sort de ce module dans une réponse d'API ou
une ligne de journal.
"""

import base64
import hashlib
import json
import logging
import re
import secrets
from datetime import timedelta

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import identite
from .models import ContenuIndexe, PublicationHub, RaccordementHub

logger = logging.getLogger(__name__)

#: Délai des appels de diagnostic et d'adhésion : ils sont déclenchés depuis
#: une page d'administration, un utilisateur attend la réponse.
DELAI = 5

#: Même règle que l'installeur et le hub (`VALIDATEUR_IDENTIFIANT`).
IDENTIFIANT_VALIDE = identite.IDENTIFIANT_VALIDE

#: Nombre de publications rendues dans l'état (le modèle en garde davantage).
PUBLICATIONS_AFFICHEES = 10

SOURCE_ENVIRONNEMENT = 'environnement'
SOURCE_ADHESION = 'adhesion'
SOURCE_SAISIE = 'saisie'

#: Origine d'une valeur de configuration, affichée à côté de chaque champ.
ORIGINE_ENVIRONNEMENT = 'environnement'
ORIGINE_BASE = 'base'

#: Le hub unique de l'exploration nationale, hébergé par RNF — même valeur
#: que l'installeur (`DEFAULT_HUB_URL`). Sert à pré-remplir la saisie.
HUB_URL_RNF = 'https://hub.cicada.reserves-naturelles.org'

EXPLORATION_SOURCES = ('local', 'hub')


class ErreurRaccordement(Exception):
    """Échec d'une opération de raccordement, porteur d'une clé d'erreur."""

    def __init__(self, cle, message, statut_http=400, extra=None):
        super().__init__(message)
        self.cle = cle
        self.message = message
        self.statut_http = statut_http
        #: Champs complémentaires rendus tels quels (ex. `essais_restants`).
        self.extra = extra or {}

    def corps(self):
        return {'erreur': self.cle, 'detail': self.message, **self.extra}


# --------------------------------------------------------------------------- #
# Formules partagées avec l'API de suivi — à garder À L'IDENTIQUE
# --------------------------------------------------------------------------- #

def empreinte(jeton):
    """Empreinte SHA-256 d'un jeton — même formule que le hub."""
    return hashlib.sha256(jeton.encode('utf-8')).hexdigest()


def nouveau_jeton():
    """Un jeton de 384 bits — comme `Instance.nouveau_jeton()` côté hub."""
    return secrets.token_urlsafe(48)


# --------------------------------------------------------------------------- #
# Chiffrement des jetons obtenus par adhésion
# --------------------------------------------------------------------------- #

def _fernet():
    """
    Clé dérivée de la `SECRET_KEY`.

    Pas de clé dédiée à gérer : une copie de la base ne suffit pas à publier
    au nom de la structure, il faut aussi la configuration du serveur. Le
    suffixe sépare cet usage de tout autre dérivé de la même clé.
    """
    from cryptography.fernet import Fernet

    cle = base64.urlsafe_b64encode(
        hashlib.sha256((settings.SECRET_KEY + ':cicada-hub-jetons').encode('utf-8')).digest()
    )
    return Fernet(cle)


def chiffrer(jeton):
    return _fernet().encrypt(jeton.encode('utf-8')).decode('ascii')


def dechiffrer(texte):
    """
    Le jeton en clair, ou ``None`` s'il est absent ou indéchiffrable.

    Indéchiffrable = la `SECRET_KEY` a changé depuis l'adhésion. Ce n'est pas
    une panne à faire remonter dans une vue d'exploration : le jeton est
    considéré absent, et le diagnostic de la page de raccordement le dit.
    """
    if not texte:
        return None
    from cryptography.fernet import InvalidToken

    try:
        return _fernet().decrypt(texte.encode('ascii')).decode('utf-8')
    except (InvalidToken, ValueError):
        logger.warning(
            "Jeton du hub indéchiffrable (SECRET_KEY modifiée depuis l'adhésion ?) "
            "— considéré absent."
        )
        return None


# --------------------------------------------------------------------------- #
# Configuration effective
# --------------------------------------------------------------------------- #

def raccordement():
    return RaccordementHub.charger()


def jetons_environnement():
    """Des jetons sont-ils fournis par l'environnement ?"""
    return bool(settings.CICADA_HUB_PUSH_TOKEN or settings.CICADA_HUB_READ_TOKEN)


def hub_url(ligne=None):
    """URL du hub : l'environnement d'abord, sinon celle reçue à l'adhésion."""
    if settings.CICADA_HUB_URL:
        return settings.CICADA_HUB_URL.rstrip('/')
    ligne = ligne or raccordement()
    return (ligne.hub_url or '').rstrip('/')


def _jeton_base(champ, ligne=None):
    """
    Jeton gardé en base — saisi à la main, ou tiré à l'adhésion **acceptée**.

    Avant l'acceptation, le hub ne connaît pas encore l'empreinte : s'en servir
    produirait des 403 que rien n'expliquerait à l'écran. Un jeton saisi, lui,
    a été délivré par le hub (`enroler_instance`) : il est effectif d'emblée.
    """
    ligne = ligne or raccordement()
    if not ligne.jetons_saisis and ligne.adhesion_statut != RaccordementHub.STATUT_ACCEPTEE:
        return None
    return dechiffrer(getattr(ligne, champ))


def jeton_depot(ligne=None):
    return settings.CICADA_HUB_PUSH_TOKEN or _jeton_base('jeton_depot_chiffre', ligne)


def jeton_lecture(ligne=None):
    return settings.CICADA_HUB_READ_TOKEN or _jeton_base('jeton_lecture_chiffre', ligne)


def source_jetons(ligne=None):
    """D'où viennent les jetons effectifs : `environnement`, `saisie`, `adhesion` ou ``None``."""
    if jetons_environnement():
        return SOURCE_ENVIRONNEMENT
    ligne = ligne or raccordement()
    if ligne.jetons_saisis:
        return SOURCE_SAISIE
    if ligne.adhesion_statut == RaccordementHub.STATUT_ACCEPTEE:
        return SOURCE_ADHESION
    return None


def exploration_source(ligne=None):
    """
    `local` ou `hub` : le réglage de l'interface, sinon `CICADA_EXPLORATION_SOURCE`.

    Le réglage en base prime ici, à l'inverse de l'URL et des jetons :
    l'installeur écrit toujours la variable (`local` ou `hub`), l'interface
    n'aurait sinon jamais d'effet. Ce n'est pas un secret, et revenir au
    réglage du serveur reste possible (valeur vide).
    """
    ligne = ligne or raccordement()
    return ligne.exploration_source or settings.CICADA_EXPLORATION_SOURCE


def origines(ligne=None):
    """D'où vient chaque valeur affichée : `environnement`, `base` ou ``None`` (absente)."""
    ligne = ligne or raccordement()

    def origine(environnement, base):
        if environnement:
            return ORIGINE_ENVIRONNEMENT
        return ORIGINE_BASE if base else None

    return {
        'hub_url': origine(settings.CICADA_HUB_URL, ligne.hub_url),
        'jeton_depot': origine(
            settings.CICADA_HUB_PUSH_TOKEN, _jeton_base('jeton_depot_chiffre', ligne),
        ),
        'jeton_lecture': origine(
            settings.CICADA_HUB_READ_TOKEN, _jeton_base('jeton_lecture_chiffre', ligne),
        ),
        'exploration_source': (
            ORIGINE_BASE if ligne.exploration_source else ORIGINE_ENVIRONNEMENT
        ),
    }


def identite_valide():
    """
    L'identité de l'instance permet-elle d'adhérer ?

    `local` est la valeur de repli d'une instance non configurée : elle ne
    désigne personne, et deux instances qui la partageraient écraseraient
    mutuellement leurs plans sur le hub. L'identité vient du `.env` ou de la
    saisie dans les paramètres (`definir_identite()`).
    """
    return identite.valide()


# --------------------------------------------------------------------------- #
# Dialogue avec l'API de suivi
# --------------------------------------------------------------------------- #

def _suivi():
    """URL et jeton du suivi ; erreur explicite sans jeton."""
    from apps.system.tracking import instance_token, tracking_api_url

    jeton = instance_token()
    if not jeton:
        raise ErreurRaccordement(
            'jeton_suivi_absent',
            "Jeton de suivi de l'instance introuvable (/etc/cicada/instance_token).",
        )
    return tracking_api_url(), jeton


#: Statuts pendant lesquels la décision appartient au suivi : l'instance doit
#: aller relire où en est sa demande.
STATUTS_A_ACTUALISER = (RaccordementHub.STATUT_EN_ATTENTE, RaccordementHub.STATUT_CODE_ENVOYE)
#: … et ceux que la relecture traite : une demande dont la réponse n'est pas
#: arrivée (#923) se vérifie de la même façon, sans attendre la nuit.
STATUTS_A_RELIRE = (*STATUTS_A_ACTUALISER, RaccordementHub.STATUT_ENVOI_INCERTAIN)

#: #923 — écart toléré entre l'horloge de l'instance et celle du suivi quand
#: celui-ci ne renvoie pas encore les empreintes (API de suivi plus ancienne) :
#: la demande lue est la nôtre si elle n'est pas antérieure à notre envoi.
TOLERANCE_HORLOGE = timedelta(minutes=10)


def _requete_partie(erreur):
    """La requête a-t-elle pu atteindre le suivi ? Non seulement si la
    connexion n'a jamais été établie (délai de connexion, connexion refusée,
    nom introuvable) : la demande n'a pas pu être enregistrée."""
    if isinstance(erreur, requests.ConnectTimeout):
        return False
    if isinstance(erreur, requests.ConnectionError):
        from urllib3.exceptions import NameResolutionError, NewConnectionError

        cause = erreur.args[0] if erreur.args else None
        raison = getattr(cause, 'reason', cause)
        return not isinstance(raison, (NewConnectionError, NameResolutionError))
    return True


def _effacer_demande(ligne):
    """#923 — la demande incertaine n'est pas arrivée (ou a été remplacée) :
    ses jetons ne valent rien, l'instance peut en refaire une."""
    ligne.jeton_depot_chiffre = ''
    ligne.jeton_lecture_chiffre = ''
    ligne.adhesion_statut = RaccordementHub.STATUT_AUCUNE
    ligne.adhesion_code_expire_le = None
    ligne.adhesion_actualisee_le = timezone.now()
    ligne.save()
    logger.info("Adhésion au hub : la demande sans réponse n'est pas arrivée au suivi, jetons effacés.")
    return 'demande_non_recue'


def _demande_reconnue(ligne, corps):
    """#923 — la demande lue au suivi est-elle celle dont l'instance garde les
    jetons ? Par les empreintes ; à défaut (suivi plus ancien), par la date."""
    depot, lecture = corps.get('empreinte_depot'), corps.get('empreinte_lecture')
    if depot or lecture:
        return (depot == empreinte(dechiffrer(ligne.jeton_depot_chiffre) or '')
                and lecture == empreinte(dechiffrer(ligne.jeton_lecture_chiffre) or ''))
    demandee = _date_suivi(corps.get('demandee_le'))
    return bool(demandee and ligne.adhesion_demandee_le
                and demandee >= ligne.adhesion_demandee_le - TOLERANCE_HORLOGE)


def _date_suivi(valeur):
    """Date ISO 8601 reçue du suivi, ou ``None`` si absente ou illisible."""
    if not isinstance(valeur, str):
        return None
    try:
        return parse_datetime(valeur)
    except ValueError:
        return None


def actualiser_adhesion(ligne=None):
    """
    Relit auprès du suivi l'état d'une adhésion en attente ou dont le code de
    confirmation a été envoyé.

    Renvoie une clé d'erreur, ou ``None`` si l'actualisation a réussi (ou n'avait
    pas lieu d'être). Ne lève jamais : une page d'administration doit pouvoir
    s'afficher même si le suivi est injoignable.

    Une demande sans réponse (`envoi_incertain`, #923) est vérifiée ici :
    trouvée au suivi avec les empreintes des jetons gardés → elle avait abouti,
    l'état lu est repris ; absente (404) ou portant d'autres empreintes → elle
    n'est pas arrivée, les jetons sont effacés (`demande_non_recue`).
    """
    ligne = ligne or raccordement()
    if ligne.adhesion_statut not in STATUTS_A_RELIRE:
        return None
    incertaine = ligne.adhesion_statut == RaccordementHub.STATUT_ENVOI_INCERTAIN
    try:
        url, jeton = _suivi()
    except ErreurRaccordement as erreur:
        return erreur.cle
    try:
        reponse = requests.get(
            f"{url}/instances/adhesion-hub/",
            headers={'X-Instance-Token': jeton}, allow_redirects=False, timeout=DELAI,
        )
    except requests.RequestException as erreur:
        logger.warning("API de suivi injoignable pour l'adhésion au hub : %s", type(erreur).__name__)
        return 'suivi_indisponible'
    if reponse.status_code == 404:
        return _effacer_demande(ligne) if incertaine else 'erreur_inconnue'
    if reponse.status_code != 200:
        logger.warning("API de suivi : actualisation de l'adhésion → %s", reponse.status_code)
        return 'suivi_indisponible'
    try:
        corps = reponse.json()
    except ValueError:
        return 'suivi_indisponible'

    statut = corps.get('statut')
    if statut not in (
        RaccordementHub.STATUT_EN_ATTENTE, RaccordementHub.STATUT_CODE_ENVOYE,
        RaccordementHub.STATUT_ACCEPTEE, RaccordementHub.STATUT_REFUSEE,
    ):
        return 'suivi_indisponible'
    if incertaine and not _demande_reconnue(ligne, corps):
        return _effacer_demande(ligne)
    ancien = ligne.adhesion_statut
    ligne.adhesion_statut = statut
    ligne.adhesion_motif = corps.get('motif_refus') or ''
    ligne.adhesion_code_expire_le = (
        _date_suivi(corps.get('code_expire_le'))
        if statut == RaccordementHub.STATUT_CODE_ENVOYE else None
    )
    if statut == RaccordementHub.STATUT_ACCEPTEE and corps.get('hub_url'):
        ligne.hub_url = url_hub_recue(corps['hub_url']) or ligne.hub_url
    ligne.adhesion_actualisee_le = timezone.now()
    vient_d_etre_acceptee = (
        statut == RaccordementHub.STATUT_ACCEPTEE and ancien != RaccordementHub.STATUT_ACCEPTEE
    )
    if vient_d_etre_acceptee:
        _preparer_ouverture_du_relais(ligne)
    ligne.save()
    if statut != ancien:
        logger.info("Adhésion au hub : statut « %s » reçu du suivi.", statut)
    if vient_d_etre_acceptee:
        partage_accorde()
    return None


def _preparer_ouverture_du_relais(ligne):
    """
    L'adhésion vient d'être acceptée : l'exploration nationale s'ouvrira à la
    première publication réussie (`publication_reussie()`).

    Une instance installée sans l'exploration fédérée a `local` dans son
    `.env` : sans cela, elle publierait ses plans sans jamais voir ceux des
    autres, à moins de trouver le réglage dans « Raccordement manuel ». Un
    choix déjà fait dans l'interface est respecté.
    """
    ligne.relais_a_ouvrir = (
        not ligne.exploration_source and settings.CICADA_EXPLORATION_SOURCE != 'hub'
    )


def publication_reussie():
    """
    Une publication vient d'être reçue par le hub : ouvrir l'exploration
    nationale si l'adhésion l'attendait. Rend vrai si elle vient de s'ouvrir.
    """
    ligne = raccordement()
    if not ligne.relais_a_ouvrir:
        return False
    ligne.relais_a_ouvrir = False
    if not ligne.exploration_source:
        ligne.exploration_source = 'hub'
    ligne.save()
    logger.info("Première publication reçue par le hub : l'exploration nationale est ouverte.")
    return True


def adhesion_possible(ligne=None):
    ligne = ligne or raccordement()
    from apps.system.tracking import instance_token

    return bool(
        identite_valide()
        and not jetons_environnement()
        and not ligne.jetons_saisis
        and instance_token()
        # #923 — une demande sans réponse peut être refaite : la nouvelle
        # remplace la précédente, au suivi comme ici.
        and ligne.adhesion_statut in (RaccordementHub.STATUT_AUCUNE, RaccordementHub.STATUT_REFUSEE,
                                      RaccordementHub.STATUT_ENVOI_INCERTAIN)
    )


#: Bornes des champs de contact — celles du modèle, et de quoi refuser un
#: message démesuré avant de le faire voyager.
LONGUEURS_CONTACT = {
    'contact_nom': 200, 'contact_email': 254, 'contact_telephone': 50, 'message': 5000,
}


def valider_contact(donnees):
    """
    Contact déclaré dans la demande d'adhésion, nettoyé.

    Nom et e-mail sont requis : c'est à cette personne que RNF téléphone, puis
    envoie le code de confirmation. Lève `contact_invalide` sinon.
    """
    if not isinstance(donnees, dict):
        donnees = {}
    contact = {}
    for champ, longueur in LONGUEURS_CONTACT.items():
        valeur = donnees.get(champ)
        if valeur is None:
            valeur = ''
        if not isinstance(valeur, str) or len(valeur.strip()) > longueur:
            raise ErreurRaccordement('contact_invalide', f"Champ « {champ} » invalide.")
        contact[champ] = valeur.strip()
    if not contact['contact_nom']:
        raise ErreurRaccordement('contact_invalide', "Le nom du contact est requis.")
    try:
        validate_email(contact['contact_email'])
    except ValidationError:
        raise ErreurRaccordement('contact_invalide', "L'adresse e-mail du contact est invalide.")
    return contact


def demander_adhesion(donnees=None):
    """
    Tire deux jetons, envoie leurs empreintes au suivi et enregistre la demande.

    `donnees` porte le contact de l'administrateur (`contact_nom`,
    `contact_email`, `contact_telephone`, `message`), transmis au suivi.

    Les jetons sont enregistrés (chiffrés) **avant** l'appel, en état
    `envoi_incertain` (#923) : le suivi peut enregistrer la demande sans que
    sa réponse arrive à temps, et l'instance doit alors avoir gardé les jetons
    dont il a reçu les empreintes. Ensuite :

    - réponse favorable → `en_attente` ;
    - refus explicite (4xx), ou connexion jamais établie → l'état d'avant
      revient, rien n'est gardé ;
    - pas de réponse (délai, coupure, 5xx) → l'état incertain reste, la
      relecture (`actualiser_adhesion`) le lève.
    """
    ligne = raccordement()
    if jetons_environnement():
        raise ErreurRaccordement(
            'jetons_environnement',
            "Des jetons du hub sont déjà fournis par l'environnement : l'adhésion "
            "ne concerne que les instances sans jetons.", 409,
        )
    if ligne.jetons_saisis:
        raise ErreurRaccordement(
            'jetons_saisis',
            "Des jetons du hub ont été saisis dans les paramètres : effacez-les "
            "avant de demander l'adhésion.", 409,
        )
    if ligne.adhesion_statut == RaccordementHub.STATUT_ACCEPTEE:
        raise ErreurRaccordement('deja_acceptee', "L'adhésion est déjà acceptée.", 409)
    moi = identite.actuelle(frais=True)
    if not identite.valide(moi):
        raise ErreurRaccordement(
            'identite_manquante',
            "Renseignez l'identifiant et le nom de l'instance dans Administration > "
            "Paramètres > Exploration fédérée avant de demander l'adhésion.",
        )
    contact = valider_contact(donnees)
    url, jeton_suivi = _suivi()

    depot, lecture = nouveau_jeton(), nouveau_jeton()
    empreinte_depot, empreinte_lecture = empreinte(depot), empreinte(lecture)

    # #923 — gardés avant l'appel ; l'état d'avant revient sur un refus.
    avant = {champ: getattr(ligne, champ) for champ in CHAMPS_DEMANDE}
    ligne.jeton_depot_chiffre = chiffrer(depot)
    ligne.jeton_lecture_chiffre = chiffrer(lecture)
    ligne.adhesion_statut = RaccordementHub.STATUT_ENVOI_INCERTAIN
    ligne.adhesion_instance_id = moi.instance_id
    ligne.adhesion_demandee_le = timezone.now()
    ligne.adhesion_contact_nom = contact['contact_nom']
    ligne.adhesion_contact_email = contact['contact_email']
    ligne.adhesion_code_expire_le = None
    ligne.save()

    def revenir():
        for champ, valeur in avant.items():
            setattr(ligne, champ, valeur)
        ligne.save()

    try:
        reponse = requests.post(
            f"{url}/instances/adhesion-hub/",
            headers={'X-Instance-Token': jeton_suivi},
            json={
                'instance_id': moi.instance_id,
                'libelle': moi.libelle,
                'url_publique': moi.url_publique,
                'empreinte_depot': empreinte_depot,
                'empreinte_lecture': empreinte_lecture,
                **contact,
            },
            allow_redirects=False, timeout=DELAI,
        )
    except requests.RequestException as erreur:
        logger.warning("API de suivi injoignable pour la demande d'adhésion : %s", type(erreur).__name__)
        if not _requete_partie(erreur):
            revenir()
            raise ErreurRaccordement('suivi_indisponible', "L'API de suivi est injoignable.")
        return _demande_sans_reponse(ligne, moi)

    if reponse.status_code >= 500:
        logger.warning("API de suivi : demande d'adhésion → %s", reponse.status_code)
        return _demande_sans_reponse(ligne, moi)
    if reponse.status_code not in (200, 201):
        revenir()
    if reponse.status_code == 409:
        try:
            cle = reponse.json().get('erreur')
        except (ValueError, AttributeError):
            cle = None
        if cle == 'identifiant_pris':
            raise ErreurRaccordement(
                'identifiant_pris',
                f"L'identifiant « {moi.instance_id} » est déjà celui d'une autre "
                "structure : choisissez-en un autre.", 409,
            )
        raise ErreurRaccordement(
            'erreur_inconnue',
            "L'API de suivi refuse la demande : adhésion déjà acceptée, ou "
            "identifiant déjà pris par une autre structure.", 409,
        )
    if reponse.status_code not in (200, 201):
        logger.warning("API de suivi : demande d'adhésion → %s", reponse.status_code)
        raise ErreurRaccordement('suivi_indisponible', "L'API de suivi a refusé ou échoué la demande.")
    ligne.adhesion_statut = RaccordementHub.STATUT_EN_ATTENTE
    _demande_partie(ligne, moi)
    return ligne


#: Champs que pose une demande d'adhésion, et que rétablit un refus explicite.
CHAMPS_DEMANDE = (
    'jeton_depot_chiffre', 'jeton_lecture_chiffre', 'adhesion_statut', 'adhesion_instance_id',
    'adhesion_demandee_le', 'adhesion_contact_nom', 'adhesion_contact_email',
    'adhesion_code_expire_le',
)


def _demande_sans_reponse(ligne, moi):
    """#923 — la demande a pu arriver : jetons et état incertain gardés."""
    logger.warning("Demande d'adhésion au hub sans réponse : jetons gardés, vérification à la relecture.")
    _demande_partie(ligne, moi)
    return ligne


def _demande_partie(ligne, moi):
    """Ce qui suit une demande reçue (ou peut-être reçue) par le suivi."""
    ligne.adhesion_actualisee_le = timezone.now()
    ligne.adhesion_motif = ''
    ligne.hub_url = ''
    ligne.retrait_en_attente = False
    ligne.relais_a_ouvrir = False
    ligne.save()
    # Demander l'adhésion, c'est consentir au partage : rejoindre l'exploration
    # nationale n'a de sens qu'en y versant ses plans (réciprocité). Le
    # formulaire le dit avant l'envoi ; la case des paramètres en est le reflet,
    # et la décocher reste possible à tout moment. Aucune publication n'est
    # lancée ici : tant que l'adhésion n'est pas acceptée, il n'y a pas de jeton.
    from apps.core.models import SiteConfiguration

    configuration = SiteConfiguration.get_instance()
    if not configuration.federation_partage:
        configuration.federation_partage = True
        configuration.save(update_fields=['federation_partage', 'updated_at'])
    logger.info("Demande d'adhésion au hub envoyée (instance « %s »).", moi.instance_id)


#: Erreurs de confirmation que le suivi renvoie et que l'instance relaie telles
#: quelles (clé et statut HTTP) — le contrat avec l'interface est le même.
ERREURS_CONFIRMATION = {
    'code_invalide': 400, 'code_expire': 400, 'trop_d_essais': 400,
    'pas_de_code': 409, 'hub_injoignable': 502,
}


def confirmer_adhesion(code):
    """
    Relaie au suivi le code de confirmation saisi par l'administrateur.

    Code juste ⇒ le suivi enrôle l'instance sur le hub et répond `acceptee` :
    les jetons tirés à la demande deviennent effectifs. Le code n'est ni
    conservé ni journalisé — seuls le statut HTTP et la clé d'erreur le sont.
    """
    ligne = raccordement()
    if ligne.adhesion_statut == RaccordementHub.STATUT_ACCEPTEE:
        raise ErreurRaccordement('deja_acceptee', "L'adhésion est déjà acceptée.", 409)
    if ligne.adhesion_statut not in STATUTS_A_ACTUALISER:
        raise ErreurRaccordement(
            'pas_de_code', "Aucune demande d'adhésion en cours de confirmation.", 409,
        )
    if not isinstance(code, str) or not code.strip() or len(code) > 50:
        raise ErreurRaccordement('code_invalide', "Saisissez le code reçu par e-mail.")
    url, jeton_suivi = _suivi()

    try:
        reponse = requests.post(
            f"{url}/instances/adhesion-hub/confirmation/",
            headers={'X-Instance-Token': jeton_suivi},
            json={'code': code.strip()},
            allow_redirects=False, timeout=DELAI,
        )
    except requests.RequestException as erreur:
        logger.warning("API de suivi injoignable pour la confirmation d'adhésion : %s", type(erreur).__name__)
        if not _requete_partie(erreur):
            raise ErreurRaccordement('suivi_indisponible', "L'API de suivi est injoignable.")
        return _confirmation_sans_reponse(ligne)
    try:
        corps = reponse.json()
    except ValueError:
        corps = {}
    if not isinstance(corps, dict):
        corps = {}
    # #923 — une erreur serveur peut suivre l'enrôlement. Seul `hub_injoignable`
    # (502 du suivi, code resté valable) est une réponse explicite.
    if reponse.status_code >= 500 and corps.get('erreur') != 'hub_injoignable':
        return _confirmation_sans_reponse(ligne)

    if reponse.status_code == 200 and corps.get('statut') == RaccordementHub.STATUT_ACCEPTEE:
        ligne.adhesion_statut = RaccordementHub.STATUT_ACCEPTEE
        ligne.adhesion_motif = ''
        ligne.adhesion_code_expire_le = None
        if corps.get('hub_url'):
            ligne.hub_url = url_hub_recue(corps['hub_url']) or ligne.hub_url
        ligne.adhesion_actualisee_le = timezone.now()
        _preparer_ouverture_du_relais(ligne)
        ligne.save()
        logger.info("Adhésion au hub confirmée par code (instance « %s »).", identite.instance_id())
        # Première publication sans attendre la nuit : le hub n'ouvre la
        # lecture qu'à une instance qui a déposé ses plans.
        partage_accorde()
        return ligne

    if reponse.status_code == 404:
        cle = 'pas_de_code'
    else:
        cle = corps.get('erreur')
    if cle not in ERREURS_CONFIRMATION:
        logger.warning("API de suivi : confirmation d'adhésion → %s", reponse.status_code)
        raise ErreurRaccordement('suivi_indisponible', "L'API de suivi a refusé ou échoué la confirmation.")

    logger.info("Confirmation d'adhésion refusée par le suivi : %s", cle)
    if cle == 'trop_d_essais':
        # Le suivi a invalidé le code et repassé la demande en attente : RNF
        # doit en renvoyer un. Autant l'afficher sans attendre l'actualisation.
        ligne.adhesion_statut = RaccordementHub.STATUT_EN_ATTENTE
        ligne.adhesion_code_expire_le = None
        ligne.adhesion_actualisee_le = timezone.now()
        ligne.save()
    extra = {}
    if cle == 'code_invalide' and isinstance(corps.get('essais_restants'), int):
        extra['essais_restants'] = corps['essais_restants']
    messages = {
        'code_invalide': "Code de confirmation incorrect.",
        'code_expire': "Ce code de confirmation a expiré : demandez-en un nouveau à RNF.",
        'trop_d_essais': "Trop d'essais : ce code est invalidé, RNF doit en envoyer un nouveau.",
        'pas_de_code': "Aucun code de confirmation n'est en cours de validité pour cette instance.",
        'hub_injoignable': "Code accepté, mais l'enrôlement sur le hub a échoué : réessayez plus tard.",
    }
    raise ErreurRaccordement(cle, messages[cle], ERREURS_CONFIRMATION[cle], extra)


def _confirmation_sans_reponse(ligne):
    """#923 — le code a peut-être été accepté (le suivi enrôle l'instance sur
    le hub avant de répondre) : l'état est relu aussitôt, plutôt que d'inviter
    à ressaisir un code — chaque essai compte."""
    actualiser_adhesion(ligne)
    if ligne.adhesion_statut == RaccordementHub.STATUT_ACCEPTEE:
        return ligne
    raise ErreurRaccordement(
        'reponse_non_recue',
        "La réponse du suivi n'est pas arrivée : le code a peut-être été accepté. "
        "La page relit l'état ; ne ressaisissez pas le code tout de suite.", 504,
    )


def contacter_rnf(utilisateur, donnees):
    """
    Envoie à RNF, via le suivi, un message de l'administrateur connecté.

    Le nom et l'adresse de réponse viennent du **compte connecté**, pas du
    corps de la requête : RNF répond à quelqu'un dont l'instance garantit
    l'adresse, et la page ne sert pas de relais d'e-mails au nom de n'importe qui.
    """
    if not isinstance(donnees, dict):
        donnees = {}
    sujet, message = donnees.get('sujet'), donnees.get('message')
    if not (isinstance(sujet, str) and sujet.strip() and len(sujet) <= 200
            and isinstance(message, str) and message.strip() and len(message) <= 5000):
        raise ErreurRaccordement('contact_invalide', "Le sujet et le message sont requis.")
    url, jeton_suivi = _suivi()
    try:
        reponse = requests.post(
            f"{url}/instances/contact/",
            headers={'X-Instance-Token': jeton_suivi},
            json={
                'nom': utilisateur.get_full_name() or utilisateur.email,
                'email': utilisateur.email,
                'sujet': sujet.strip(),
                'message': message.strip(),
            },
            allow_redirects=False, timeout=DELAI,
        )
    except requests.RequestException as erreur:
        logger.warning("API de suivi injoignable pour un message à RNF : %s", type(erreur).__name__)
        raise ErreurRaccordement('suivi_indisponible', "L'API de suivi est injoignable.")
    if reponse.status_code not in (200, 201, 202):
        logger.warning("API de suivi : message à RNF → %s", reponse.status_code)
        raise ErreurRaccordement(
            'suivi_indisponible', "L'API de suivi a refusé ou échoué l'envoi du message.",
            429 if reponse.status_code == 429 else 400,
        )


# --------------------------------------------------------------------------- #
# Saisie manuelle du raccordement (#695)
# --------------------------------------------------------------------------- #

#: Champ de saisie → réglage d'environnement qui, s'il est renseigné, le fige.
CHAMPS_ENVIRONNEMENT = {
    'hub_url': 'CICADA_HUB_URL',
    'jeton_depot': 'CICADA_HUB_PUSH_TOKEN',
    'jeton_lecture': 'CICADA_HUB_READ_TOKEN',
}

#: Longueur maximale d'un jeton saisi (ceux du hub en font 64).
LONGUEUR_JETON_MAX = 500


def _invalide(message):
    return ErreurRaccordement('configuration_invalide', message)


def _valider_url(valeur):
    if not isinstance(valeur, str):
        raise _invalide("URL du hub invalide.")
    valeur = valeur.strip().rstrip('/')
    if not valeur:
        return ''
    if len(valeur) > 500:
        raise _invalide("URL du hub trop longue.")
    try:
        URLValidator(schemes=schemas_hub_permis())(valeur)
    except ValidationError:
        raise _invalide(
            "L'URL du hub doit commencer par https://." if 'http' not in schemas_hub_permis()
            else "L'URL du hub doit commencer par http:// ou https://.")
    return valeur


def schemas_hub_permis():
    """https seulement : les jetons de dépôt et de lecture partent dans les
    en-têtes. http reste possible en développement ou sur un banc
    (``CICADA_HUB_HTTP_AUTORISE``)."""
    if settings.DEBUG or getattr(settings, 'CICADA_HUB_HTTP_AUTORISE', False):
        return ['http', 'https']
    return ['https']


def url_hub_recue(valeur):
    """Adresse du hub transmise par l'API de suivi à l'adhésion : retenue
    seulement si elle est valable (https). Un suivi compromis ne doit pas
    pouvoir envoyer les plans et le jeton de dépôt vers un hôte de son choix
    en clair ; on garde alors l'adresse déjà connue."""
    try:
        return _valider_url(valeur) or None
    except ErreurRaccordement:
        logger.warning("Adhésion au hub : adresse reçue du suivi refusée (%r).", str(valeur)[:200])
        return None


#: #923 — forme d'un code de confirmation (« ABCD-EFGH ») : il se saisit dans
#: « Code de confirmation », jamais à la place d'un jeton.
FORME_CODE_CONFIRMATION = re.compile(r'^[A-Z0-9]{4}[\s-]?[A-Z0-9]{4}$', re.IGNORECASE)


def _valider_jeton(valeur):
    if isinstance(valeur, str) and FORME_CODE_CONFIRMATION.match(valeur.strip()):
        raise ErreurRaccordement(
            'code_au_mauvais_endroit',
            "Ceci ressemble au code de confirmation reçu par e-mail : il se saisit dans "
            "« Code de confirmation », pas à la place d'un jeton.",
        )
    # Un jeton ne contient jamais d'espace : refuser plutôt que tronquer un
    # copier-coller incomplet en silence.
    if (
        not isinstance(valeur, str) or not valeur.strip()
        or len(valeur.strip()) > LONGUEUR_JETON_MAX or any(c.isspace() for c in valeur.strip())
    ):
        raise _invalide("Jeton invalide : collez-le tel que `enroler_instance` l'a affiché.")
    return valeur.strip()


def configurer(donnees):
    """
    Enregistre le raccordement saisi par un super admin.

    Champs, tous facultatifs : `hub_url`, `jeton_depot`, `jeton_lecture`
    (remplacent la valeur en place, **jamais relus**), `effacer_jetons`
    (oublie les jetons gardés en base) et `exploration_source` (`local`,
    `hub`, ou vide pour suivre le serveur).

    Une valeur fournie par l'environnement n'est pas modifiable ici : elle
    prime, la saisie n'aurait aucun effet visible. L'interface le dit et
    explique comment migrer vers la base.

    Les jetons ne sont jamais journalisés : seuls les **noms** des champs
    modifiés le sont.
    """
    if not isinstance(donnees, dict):
        raise _invalide("Corps de requête invalide.")
    ligne = raccordement()

    for champ, reglage in CHAMPS_ENVIRONNEMENT.items():
        if champ in donnees and getattr(settings, reglage):
            raise ErreurRaccordement(
                'valeur_environnement',
                f"« {champ} » est fourni par la configuration du serveur ({reglage}) : "
                "retirez-le de /var/lib/cicada/.env et recréez les conteneurs pour le "
                "régler ici.", 409,
            )

    modifies = []
    if 'hub_url' in donnees:
        ligne.hub_url = _valider_url(donnees['hub_url'])
        modifies.append('hub_url')
    if 'exploration_source' in donnees:
        source = donnees['exploration_source'] or ''
        if source not in ('', *EXPLORATION_SOURCES):
            raise _invalide("Source de l'exploration invalide (local ou hub).")
        ligne.exploration_source = source
        # Un choix fait à la main l'emporte sur l'ouverture automatique.
        ligne.relais_a_ouvrir = False
        modifies.append('exploration_source')

    if donnees.get('effacer_jetons'):
        ligne.jeton_depot_chiffre = ''
        ligne.jeton_lecture_chiffre = ''
        ligne.jetons_saisis = False
        # Sans jetons, une adhésion acceptée ne raccorde plus rien : l'instance
        # redevient libre d'adhérer ou de saisir de nouveaux jetons.
        if ligne.adhesion_statut == RaccordementHub.STATUT_ACCEPTEE:
            ligne.adhesion_statut = RaccordementHub.STATUT_AUCUNE
        ligne.relais_a_ouvrir = False
        modifies.append('effacer_jetons')
    else:
        jetons = {
            champ: _valider_jeton(donnees[champ])
            for champ in ('jeton_depot', 'jeton_lecture') if champ in donnees
        }
        if jetons:
            # Passer en saisie garde l'autre jeton d'une adhésion acceptée :
            # renouveler le seul jeton de dépôt ne doit pas couper la lecture.
            ligne.jetons_saisis = True
            for champ, jeton in jetons.items():
                setattr(ligne, f'{champ}_chiffre', chiffrer(jeton))
            modifies.extend(jetons)

    ligne.save()
    logger.info("Raccordement au hub modifié depuis les paramètres : %s.", ', '.join(modifies) or 'rien')
    return ligne


# --------------------------------------------------------------------------- #
# Identité de l'instance saisie dans l'interface
# --------------------------------------------------------------------------- #

#: Statuts d'adhésion pendant lesquels l'identifiant ne se change plus : il a
#: été transmis au suivi, et c'est sous lui que le hub enrôle l'instance.
STATUTS_IDENTIFIANT_FIGE = (
    RaccordementHub.STATUT_ENVOI_INCERTAIN,
    RaccordementHub.STATUT_EN_ATTENTE,
    RaccordementHub.STATUT_CODE_ENVOYE,
    RaccordementHub.STATUT_ACCEPTEE,
)

LONGUEUR_LIBELLE_MAX = 200


def identifiant_verrouille(ligne=None):
    """L'identifiant a-t-il été engagé dans une adhésion (demandée ou acceptée) ?"""
    ligne = ligne or raccordement()
    return ligne.adhesion_statut in STATUTS_IDENTIFIANT_FIGE


def _identite_invalide(message):
    return ErreurRaccordement('identite_invalide', message)


def _valider_url_publique(valeur):
    if not isinstance(valeur, str):
        raise _identite_invalide("Adresse publique invalide.")
    valeur = valeur.strip().rstrip('/')
    if not valeur:
        return ''
    if len(valeur) > 500:
        raise _identite_invalide("Adresse publique trop longue.")
    try:
        URLValidator(schemes=['http', 'https'])(valeur)
    except ValidationError:
        raise _identite_invalide(
            "L'adresse publique doit commencer par http:// ou https://.")
    return valeur


def definir_identite(donnees):
    """
    Enregistre l'identité de l'instance saisie par un super admin.

    Champs, tous facultatifs : `instance_id` (minuscules, chiffres, tirets ;
    jamais `local`), `instance_libelle` (le nom affiché chez les autres
    structures) et `url_publique`.

    Trois règles :

    - une valeur fixée par le `.env` ne se modifie pas ici (409
      `valeur_environnement`) — elle prime, la saisie n'aurait aucun effet ;
    - l'identifiant ne change plus une fois engagé dans une adhésion (409
      `identite_verrouillee`) : le hub connaît l'instance sous ce nom ;
    - changer d'identifiant **ré-estampille l'index** dans la même
      transaction. Chaque ligne d'index porte l'identifiant ; laissées sous
      l'ancien, elles ne seraient plus retrouvées par aucune publication.
      L'identité n'y figure nulle part ailleurs : une mise à jour de cette
      colonne suffit, sans vider ni reconstruire l'index.

    ⚠ L'identifiant entre dans la référence publique des plans
    (`cicada:<instance>:<uuid>`, API des métadonnées #645) : le changer change
    cette référence pour une application tierce qui l'aurait déjà enregistrée.
    """
    if not isinstance(donnees, dict):
        raise _identite_invalide("Corps de requête invalide.")
    avant = identite.actuelle(frais=True)
    for champ, reglage in identite.REGLAGES.items():
        if champ in donnees and avant.origines[champ] == identite.ORIGINE_ENVIRONNEMENT:
            raise ErreurRaccordement(
                'valeur_environnement',
                f"« {champ} » est fourni par la configuration du serveur ({reglage}) : "
                "retirez-le de /var/lib/cicada/.env et recréez les conteneurs pour le "
                "régler ici.", 409,
            )

    with transaction.atomic():
        ligne = (
            RaccordementHub.objects.select_for_update().filter(pk=1).first()
            or RaccordementHub(pk=1)
        )
        modifies = []
        if 'instance_id' in donnees:
            identifiant = donnees['instance_id']
            identifiant = identifiant.strip() if isinstance(identifiant, str) else identifiant
            if not identite.identifiant_valide(identifiant):
                raise _identite_invalide(
                    "Identifiant invalide : lettres minuscules sans accent, chiffres "
                    "et tirets, 50 caractères au plus, et jamais « local ».")
            if identifiant != ligne.instance_id:
                if identifiant_verrouille(ligne):
                    raise ErreurRaccordement(
                        'identite_verrouillee',
                        "L'identifiant est engagé dans l'adhésion au hub : il ne se "
                        "modifie plus. Écrivez à RNF pour le changer.", 409,
                    )
                ligne.instance_id = identifiant
                modifies.append('instance_id')
        if 'instance_libelle' in donnees:
            libelle = donnees['instance_libelle']
            if (not isinstance(libelle, str) or not libelle.strip()
                    or len(libelle.strip()) > LONGUEUR_LIBELLE_MAX):
                raise _identite_invalide("Le nom de la structure est requis (200 caractères au plus).")
            ligne.instance_libelle = libelle.strip()
            modifies.append('instance_libelle')
        if 'url_publique' in donnees:
            ligne.url_publique = _valider_url_publique(donnees['url_publique'])
            modifies.append('url_publique')
        ligne.save()

        if 'instance_id' in modifies and avant.instance_id != ligne.instance_id:
            # Des lignes déjà sous le nouvel identifiant ne peuvent être que les
            # restes d'une identité antérieure de cette même instance : elles
            # doublonneraient celles qu'on ré-estampille.
            ContenuIndexe.objects.filter(instance_id=ligne.instance_id).delete()
            reestampillees = ContenuIndexe.objects.filter(
                instance_id=avant.instance_id,
            ).update(instance_id=ligne.instance_id)
            logger.info(
                "Identité de l'instance : « %s » → « %s », %s ligne(s) d'index ré-estampillée(s).",
                avant.instance_id, ligne.instance_id, reestampillees,
            )
    identite.oublier()
    logger.info("Identité de l'instance modifiée depuis les paramètres : %s.", ', '.join(modifies) or 'rien')
    return ligne


# --------------------------------------------------------------------------- #
# Vérification en direct du hub
# --------------------------------------------------------------------------- #

def verifier_hub():
    """
    Interroge le hub : joignable ? cette instance y est-elle reconnue, active ?

    Rien n'est écrit. La réponse ne contient ni jeton ni empreinte : le
    registre du hub n'en rend pas, et on ne recopie que des champs nommés.
    """
    resultat = {
        'hub_joignable': False, 'instance_reconnue': None, 'active': None,
        'derniere_publication': None, 'plans': None, 'contenus': None, 'erreur': None,
    }
    ligne = raccordement()
    url = hub_url(ligne)
    if not url:
        resultat['erreur'] = 'hub_injoignable'
        return resultat

    try:
        sante = requests.get(f"{url}/api/health/", allow_redirects=False, timeout=DELAI)
        resultat['hub_joignable'] = sante.status_code == 200
    except requests.RequestException:
        pass
    if not resultat['hub_joignable']:
        resultat['erreur'] = 'hub_injoignable'
        return resultat

    entetes = {}
    depot, lecture = jeton_depot(ligne), jeton_lecture(ligne)
    if depot:
        entetes['X-Federation-Token'] = depot
    if lecture:
        entetes['X-Hub-Token'] = lecture
    if not entetes:
        # Rien à présenter au hub : pas une erreur, l'instance n'est
        # simplement pas (encore) raccordée — `instance_reconnue` reste nul.
        return resultat

    try:
        reponse = requests.get(f"{url}/api/federation/instances/", headers=entetes, allow_redirects=False, timeout=DELAI)
    except requests.RequestException:
        resultat['erreur'] = 'hub_injoignable'
        return resultat
    if reponse.status_code in (401, 403):
        resultat['instance_reconnue'] = False
        resultat['erreur'] = 'jeton_refuse'
        return resultat
    if reponse.status_code != 200:
        resultat['erreur'] = 'erreur_inconnue'
        return resultat
    try:
        instances = reponse.json().get('instances') or []
    except (ValueError, AttributeError):
        resultat['erreur'] = 'erreur_inconnue'
        return resultat

    moi = next(
        (i for i in instances if isinstance(i, dict)
         and i.get('instance_id') == identite.instance_id()),
        None,
    )
    if moi is None:
        # Le jeton est accepté mais l'instance n'apparaît pas sous son
        # identifiant : le jeton appartient à une autre identité.
        resultat['instance_reconnue'] = False
        resultat['erreur'] = 'jeton_refuse'
        return resultat
    resultat.update({
        'instance_reconnue': True,
        'active': moi.get('active'),
        'derniere_publication': moi.get('derniere_publication'),
        'plans': moi.get('plans_publies'),
        'contenus': moi.get('contenus_publies'),
    })
    return resultat


# --------------------------------------------------------------------------- #
# Consentement au partage : retrait et republication
# --------------------------------------------------------------------------- #

#: Le retrait est déclenché depuis la page des paramètres : l'administrateur
#: attend. Il ne fait que deux appels légers (ouvrir un lot, le basculer).
DELAI_RETRAIT = 30


def retirer_du_hub(origine=PublicationHub.ORIGINE_MANUELLE, hub=None, jeton=None):
    """
    Retire du hub **tous** les plans publiés par cette instance.

    Un lot est ouvert puis basculé sans qu'aucun plan n'y soit déposé : le hub
    purge alors tout ce qui n'a pas été revu, c'est-à-dire tout. Aucun endpoint
    de suppression n'est nécessaire — le mécanisme d'état s'en charge, et il est
    déjà éprouvé par chaque publication.

    C'est aussi ce qui retire l'**accès** à l'exploration nationale : le hub ne
    sert que les instances qui y ont des plans publiés (réciprocité,
    `PeutLire`). Une fois la purge faite, c'est donc le hub — pas l'instance,
    que quiconque l'administre pourrait reconfigurer — qui refuse la lecture.

    Renvoie le nombre de plans retirés. Lève `ErreurRaccordement` si le hub est
    absent, injoignable ou refuse : l'appelant décide s'il faut réessayer. Le
    succès est consigné dans l'historique (`RESULTAT_RETRAIT`) et efface le
    drapeau `retrait_en_attente` : un retrait réussi, d'où qu'il vienne,
    satisfait celui qui attendait.
    """
    ligne = raccordement()
    url = (hub or hub_url(ligne)).rstrip('/')
    jeton = jeton or jeton_depot(ligne)
    if not url or not jeton:
        raise ErreurRaccordement(
            'non_raccorde',
            "Hub ou jeton de dépôt manquant : renseignez CICADA_HUB_URL et "
            "CICADA_HUB_PUSH_TOKEN, ou faites accepter l'adhésion de l'instance.",
        )

    from .push import FORMAT_VERSION

    entetes = {'X-Federation-Token': jeton, 'Content-Type': 'application/json'}

    def appel(methode, chemin, corps=None):
        try:
            reponse = requests.request(
                methode, f"{url}{chemin}", headers=entetes,
                data=json.dumps(corps) if corps is not None else None,
                allow_redirects=False, timeout=DELAI_RETRAIT,
            )
        except requests.RequestException as erreur:
            raise ErreurRaccordement(
                'hub_injoignable', f"Hub injoignable ({type(erreur).__name__}).", 502,
            )
        if reponse.status_code >= 400:
            raise ErreurRaccordement(
                'hub_injoignable',
                f"{methode} {chemin} → {reponse.status_code} : {reponse.text[:300]}", 502,
            )
        # #852 — redirection, page de maintenance, JSON inattendu : le hub (ou
        # son proxy) n'est pas en état de répondre. Un retrait qui ne peut pas
        # aboutir est mis en attente, jamais avalé.
        if reponse.status_code >= 300:
            raise ErreurRaccordement(
                'hub_injoignable', f"{methode} {chemin} → redirection {reponse.status_code}", 502)
        if not reponse.content:
            return {}
        try:
            corps = reponse.json()
        except ValueError:
            corps = None
        if not isinstance(corps, dict):
            raise ErreurRaccordement(
                'hub_injoignable', f"{methode} {chemin} → réponse illisible : {reponse.text[:200]}", 502)
        return corps

    lot = appel('POST', '/api/federation/lots/', {'format_version': FORMAT_VERSION}).get('lot_id')
    if not lot:
        raise ErreurRaccordement(
            'hub_injoignable', "Le hub n'a pas ouvert de lot (réponse sans « lot_id »).", 502)
    resultat = appel('POST', f'/api/federation/lots/{lot}/bascule/')
    purges = resultat.get('plans_purges', 0) or 0

    if ligne.retrait_en_attente:
        ligne.retrait_en_attente = False
        ligne.save()
    PublicationHub.enregistrer(origine, PublicationHub.RESULTAT_RETRAIT, depublies=purges)
    logger.info(
        "Plans de l'instance « %s » retirés du hub : %s plan(s) dépublié(s).",
        identite.instance_id(), purges,
    )
    return purges


def retrait_possible(ligne=None):
    """Y a-t-il un hub et un jeton de dépôt — donc quelque chose à retirer ?"""
    ligne = ligne or raccordement()
    return bool(hub_url(ligne) and jeton_depot(ligne))


def partage_retire():
    """
    Le consentement au partage vient d'être retiré : retirer les plans du hub.

    Le consentement retiré est honoré **même si le hub est injoignable** : la
    case reste décochée (cette fonction ne lève jamais, la mise à jour des
    paramètres n'échoue donc pas), et le drapeau `retrait_en_attente` fait
    relancer le retrait chaque heure (`relancer_retrait_hub`). Le premier échec
    est consigné dans l'historique ; les relances suivantes ne le sont qu'en
    cas de succès, pour ne pas noyer le tableau de bord sous une ligne par heure.

    Renvoie ``True`` si le retrait a abouti (ou n'avait pas lieu d'être).
    """
    ligne = raccordement()
    if not retrait_possible(ligne):
        # Jamais raccordée : rien n'a pu être publié, rien à retirer.
        return True
    try:
        retirer_du_hub(PublicationHub.ORIGINE_MANUELLE)
        return True
    except ErreurRaccordement as erreur:
        logger.warning("Retrait du hub impossible, relancé plus tard : %s", erreur.message)
        message = erreur.message
    except Exception as erreur:  # noqa: BLE001 — #852 : « ne lève jamais »
        # Une erreur imprévue ne doit ni faire échouer l'enregistrement des
        # paramètres ni laisser les plans publiés sans que rien ne relance.
        logger.exception("Retrait du hub en échec, relancé plus tard")
        message = f"erreur inattendue ({type(erreur).__name__})"
    ligne = raccordement()
    ligne.retrait_en_attente = True
    ligne.save()
    PublicationHub.enregistrer(
        PublicationHub.ORIGINE_MANUELLE, PublicationHub.RESULTAT_ECHEC,
        message=f"Retrait : {message}",
    )
    return False


def partage_accorde():
    """
    Le consentement au partage vient d'être (re)donné : republier sans attendre.

    Sans cela, une structure qui recoche la case resterait privée de
    l'exploration nationale jusqu'à la nuit suivante — le hub ne la sert qu'une
    fois ses plans republiés. Un retrait encore en attente devient sans objet :
    la publication remplace de toute façon l'état complet sur le hub.

    La publication part **en arrière-plan** et seulement après la validation de
    la transaction : la tâche relit le consentement en base. Si le broker est
    indisponible, la publication de nuit prendra le relais.
    """
    from django.db import transaction

    ligne = raccordement()
    if ligne.retrait_en_attente:
        ligne.retrait_en_attente = False
        ligne.save()
    if not retrait_possible(ligne):
        return

    def lancer():
        from .tasks import publier_apres_consentement

        try:
            publier_apres_consentement.delay()
        except Exception:  # noqa: BLE001 — broker indisponible : la nuit rattrapera
            logger.warning(
                "Publication après consentement non planifiée (broker indisponible) "
                "— la publication de nuit prendra le relais."
            )

    transaction.on_commit(lancer)


def consentement_modifie(avant, apres):
    """Point d'entrée unique d'une modification de `federation_partage`."""
    if avant and not apres:
        partage_retire()
    elif apres and not avant:
        partage_accorde()


# --------------------------------------------------------------------------- #
# État complet (contrat avec le frontend)
# --------------------------------------------------------------------------- #

def _date(valeur):
    if valeur is None:
        return None
    from rest_framework.fields import DateTimeField

    return DateTimeField().to_representation(valeur)


def _diagnostic(ligne, configuration, publications):
    """Premier cas qui s'applique, du plus bloquant au plus anodin."""
    statut = ligne.adhesion_statut
    # Jetons de l'environnement ou saisis : l'adhésion ne décide de rien.
    env = configuration['source_jetons'] in (SOURCE_ENVIRONNEMENT, SOURCE_SAISIE)

    def cas(niveau, cle, **parametres):
        return {'niveau': niveau, 'cle': cle, 'parametres': parametres}

    if not configuration['identite_valide']:
        return cas('erreur', 'identite_manquante')
    if not env and statut == RaccordementHub.STATUT_REFUSEE:
        return cas('erreur', 'adhesion_refusee', motif=ligne.adhesion_motif)
    if not env and statut == RaccordementHub.STATUT_CODE_ENVOYE:
        return cas('info', 'adhesion_code_envoye', expire_le=_date(ligne.adhesion_code_expire_le))
    if not env and statut == RaccordementHub.STATUT_EN_ATTENTE:
        return cas('info', 'adhesion_en_attente')
    if configuration['source_jetons'] is None:
        return cas('info', 'non_raccorde')
    if not configuration['jeton_depot_defini']:
        # Adhésion acceptée mais jeton indéchiffrable : la SECRET_KEY a changé.
        cause = 'dechiffrement' if (
            configuration['source_jetons'] != SOURCE_ENVIRONNEMENT
            and ligne.jeton_depot_chiffre
        ) else 'absent'
        return cas('attention', 'jeton_depot_absent', cause=cause)
    if ligne.retrait_en_attente:
        # Le consentement est retiré mais les plans sont encore sur le hub :
        # l'instance garde, d'ici le prochain essai, l'accès qu'elle a refusé.
        return cas('attention', 'retrait_en_attente')
    if not configuration['partage']:
        return cas('attention', 'partage_inactif')
    significatives = [
        p for p in publications if p.resultat != PublicationHub.RESULTAT_IGNOREE
    ]
    if significatives and significatives[0].resultat == PublicationHub.RESULTAT_ECHEC:
        return cas('erreur', 'derniere_publication_echec', message=significatives[0].message)
    if not significatives or significatives[0].resultat == PublicationHub.RESULTAT_RETRAIT:
        # Partage recoché, republication pas encore faite : rien sur le hub.
        return cas('info', 'aucune_publication')
    # #701 — une instance qui ne publie plus vieillit en silence sur le hub :
    # une nuit sautée ne perd rien, deux méritent qu'on regarde.
    derniere = derniere_publication_reussie(publications)
    if derniere and derniere < timezone.now() - timedelta(hours=RETARD_PUBLICATION_HEURES):
        return cas('attention', 'publication_en_retard', depuis=_date(derniere))
    return cas('ok', 'ok')


#: #701 — Au-delà, le diagnostic signale une publication en retard.
RETARD_PUBLICATION_HEURES = 48


def derniere_publication_reussie(publications):
    """Date de la dernière publication réussie, ou ``None``."""
    for publication in publications:
        if publication.resultat == PublicationHub.RESULTAT_REUSSIE:
            return publication.date
    return None


def etat(actualiser=True):
    """
    État complet du raccordement, tel que le lit la page de paramètres.

    Une adhésion en attente (ou dont le code a été envoyé) est d'abord actualisée auprès du suivi : c'est le
    moment où l'administrateur regarde, inutile de lui faire attendre la tâche
    de la demi-heure.
    """
    from apps.system.tracking import instance_token

    from .push import partage_active
    from .relay import relais_actif

    ligne = raccordement()
    erreur_suivi = actualiser_adhesion(ligne) if actualiser else None
    moi = identite.actuelle(frais=True)

    configuration = {
        'instance_id': moi.instance_id,
        'instance_libelle': moi.libelle,
        'url_publique': moi.url_publique,
        'identite_valide': identite.valide(moi),
        'identifiant_verrouille': identifiant_verrouille(ligne),
        'hub_url': hub_url(ligne),
        'source_jetons': source_jetons(ligne),
        'jeton_depot_defini': bool(jeton_depot(ligne)),
        'jeton_lecture_defini': bool(jeton_lecture(ligne)),
        'hub_url_defaut': HUB_URL_RNF,
        'origines': {**origines(ligne), **moi.origines},
        'exploration_source': exploration_source(ligne),
        'exploration_source_serveur': settings.CICADA_EXPLORATION_SOURCE,
        'relais_actif': relais_actif(),
        'publication_auto': settings.CICADA_HUB_PUSH_AUTO,
        'partage': partage_active(),
        'suivi_disponible': bool(instance_token()),
    }
    publications = list(PublicationHub.objects.all()[:PublicationHub.CONSERVATION])

    return {
        'configuration': configuration,
        'adhesion': {
            'statut': ligne.adhesion_statut,
            'demandee_le': _date(ligne.adhesion_demandee_le),
            'motif': ligne.adhesion_motif,
            'code_expire_le': _date(ligne.adhesion_code_expire_le),
            'contact_email': ligne.adhesion_contact_email,
            'possible': adhesion_possible(ligne),
            'erreur_suivi': erreur_suivi,
        },
        'publications': [
            {
                'date': _date(p.date), 'origine': p.origine, 'resultat': p.resultat,
                'plans': p.plans, 'documents': p.documents, 'depublies': p.depublies,
                'message': p.message,
            }
            for p in publications[:PUBLICATIONS_AFFICHEES]
        ],
        'derniere_publication_reussie': _date(derniere_publication_reussie(publications)),
        'diagnostic': _diagnostic(ligne, configuration, publications),
    }
