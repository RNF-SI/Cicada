"""
Déclaration de la structure auprès du service de suivi RNF.

Deux informations de nature différente partent vers le suivi :

- le **nom de l'organisme** qui exploite l'instance. Il ne désigne pas une
  personne : le formulaire d'installation le demande à tous, et il se corrige
  ici ;
- la **personne à prévenir** (nom, adresse e-mail), donnée personnelle : elle
  ne part qu'avec l'accord de l'administrateur, et se retire à tout moment.
  RNF s'en sert pour joindre la structure au sujet de son instance (mise à
  jour de sécurité, incident).

Une instance installée avant que le nom soit demandé à tous est inconnue du
suivi : ce module lui permet de se nommer depuis *Administration › Mise à
jour*. Rien n'est conservé ici : l'état se lit au suivi (`GET /instances/me/`),
qui reste la seule source.

Le jeton d'instance ne sort jamais vers le navigateur ni dans un journal.
"""

import logging

import requests
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

from config.version import __version__

from .tracking import instance_token, tracking_api_url

logger = logging.getLogger(__name__)

#: Délai des appels au suivi : un administrateur attend la réponse.
DELAI = 5

#: Longueur maximale d'un champ, la même qu'au suivi (`DeclarationSerializer`).
LONGUEUR_MAX = 200

RAISON_JETON_ABSENT = 'jeton_absent'
RAISON_SUIVI_INDISPONIBLE = 'suivi_indisponible'

#: Rappel au super administrateur (`organisme_a_declarer()`) : la réponse du
#: suivi est gardée, pour ne pas l'interroger à chaque page.
CLE_RAPPEL = 'system:declaration:organisme_a_declarer'
#: Nom connu : il ne disparaît pas tout seul.
DUREE_NOM_CONNU = 24 * 3600
#: Nom manquant : le heartbeat de la nuit a pu transmettre une déclaration en attente.
DUREE_NOM_MANQUANT = 3600
#: Suivi muet, ou instance qu'il ne reconnaît pas : ne pas l'interroger en boucle.
DUREE_SANS_REPONSE = 600


class ErreurDeclaration(Exception):
    """Échec d'une déclaration, porteur d'une clé d'erreur."""

    def __init__(self, cle, message, statut_http=400):
        super().__init__(message)
        self.cle = cle
        self.message = message
        self.statut_http = statut_http

    def corps(self):
        return {'erreur': self.cle, 'detail': str(self.message)}


def _proposition(utilisateur):
    """Valeurs proposées à la saisie : le nom de l'instance, le compte connecté."""
    from apps.search import identite

    return {
        'structure': identite.libelle(),
        'contact_nom': (utilisateur.get_full_name() or '').strip(),
        'contact_email': utilisateur.email or '',
    }


def _etat(utilisateur, *, disponible=True, raison=None, lu=None):
    """État rendu à l'écran, à partir de ce que le suivi a répondu (`lu`)."""
    lu = lu if isinstance(lu, dict) else {}
    structure = lu.get('structure_name') or ''
    contact = bool(lu.get('rgpd_consent'))
    return {
        'disponible': disponible,
        'raison': raison,
        'declaree': bool(structure),
        'structure': structure,
        'contact_autorise': contact,
        'contact_nom': (lu.get('admin_name') or '') if contact else '',
        'contact_email': (lu.get('admin_email') or '') if contact else '',
        'proposition': _proposition(utilisateur),
    }


def _json(reponse):
    try:
        return reponse.json()
    except ValueError:
        return {}


def _instance_refusee(reponse):
    """Vrai si c'est le suivi lui-même qui refuse le jeton (401/403 de DRF, en JSON).

    Un pare-feu ou un proxy placé devant le suivi répond aussi 403, mais par
    une page HTML : la requête n'a pas atteint le suivi, qui ne s'est donc pas
    prononcé sur l'instance. Les confondre faisait dire à l'écran que
    l'instance était désactivée quand un proxy refusait la méthode PATCH.
    """
    if reponse is None or reponse.status_code not in (401, 403):
        return False
    type_contenu = reponse.headers.get('Content-Type') or ''
    return type_contenu.split(';')[0].strip() == 'application/json'


def _appel(methode, chemin, *, jeton=None, corps=None):
    """Appel au suivi ; `None` s'il ne répond pas (le motif est journalisé, sans jeton)."""
    try:
        return requests.request(
            methode, f"{tracking_api_url()}{chemin}",
            headers={'X-Instance-Token': jeton} if jeton else {},
            json=corps, allow_redirects=False, timeout=DELAI,
        )
    except requests.RequestException as erreur:
        logger.warning("Service de suivi injoignable (%s %s) : %s", methode, chemin, type(erreur).__name__)
        return None


def etat(utilisateur):
    """Ce que le suivi sait de la structure, et ce qu'on propose de lui dire."""
    jeton = instance_token()
    if not jeton:
        return _etat(utilisateur, disponible=False, raison=RAISON_JETON_ABSENT)
    reponse = _appel('GET', '/instances/me/', jeton=jeton)
    if reponse is not None and reponse.status_code == 200:
        lu = _json(reponse)
        _noter_rappel(not lu.get('structure_name'))
        return _etat(utilisateur, lu=lu)
    if _instance_refusee(reponse):
        # Instance pas encore connue du suivi (enregistrement de l'installation
        # perdu, premier heartbeat pas encore passé) : la déclaration l'enregistre.
        return _etat(utilisateur)
    if reponse is not None:
        logger.warning("Service de suivi : lecture de la déclaration → %s", reponse.status_code)
    return _etat(utilisateur, disponible=False, raison=RAISON_SUIVI_INDISPONIBLE)


def _noter_rappel(a_declarer):
    cache.set(CLE_RAPPEL, bool(a_declarer), DUREE_NOM_MANQUANT if a_declarer else DUREE_NOM_CONNU)


def organisme_a_declarer():
    """Vrai si le suivi connaît l'instance mais pas l'organisme qui l'exploite.

    C'est le cas d'une instance installée avant que le nom soit demandé à
    tous : un bandeau le rappelle au super administrateur. Jamais de rappel
    quand on ne sait pas — instance sans jeton, suivi muet, instance qu'il ne
    reconnaît pas (pas encore enregistrée, ou désactivée par RNF : la
    déclaration y échouerait) : le rappel ne doit pas tenir à une panne.
    """
    jeton = instance_token()
    if not jeton:
        return False
    a_declarer = cache.get(CLE_RAPPEL)
    if a_declarer is None:
        reponse = _appel('GET', '/instances/me/', jeton=jeton)
        if reponse is not None and reponse.status_code == 200:
            a_declarer = not _json(reponse).get('structure_name')
            _noter_rappel(a_declarer)
        else:
            a_declarer = False
            cache.set(CLE_RAPPEL, False, DUREE_SANS_REPONSE)
    return bool(a_declarer)


def _jeton_requis():
    jeton = instance_token()
    if not jeton:
        raise ErreurDeclaration(
            RAISON_JETON_ABSENT,
            _("Cette instance n'a pas de jeton de suivi RNF (/etc/cicada/instance_token)."),
            409,
        )
    return jeton


def _suivi_indisponible(reponse=None):
    if reponse is not None and reponse.status_code == 429:
        return ErreurDeclaration(
            RAISON_SUIVI_INDISPONIBLE,
            _("Le service de suivi RNF a reçu trop de demandes. Réessayez dans une heure."), 429)
    return ErreurDeclaration(
        RAISON_SUIVI_INDISPONIBLE,
        _("Le service de suivi RNF est injoignable. Réessayez plus tard."), 502)


def _journaliser(acteur, action, description, metadata=None):
    from apps.core.services import ActivityService

    ActivityService.log_activity(
        entity_type='instance', entity_id=1, entity_name="Déclaration au service de suivi RNF",
        action=action, actor=acteur, description=description, metadata=metadata or {},
        visibility='system',
    )


def declarer(utilisateur, *, structure, contact_nom='', contact_email=''):
    """Dit au suivi quel organisme exploite l'instance, et qui prévenir s'il y a lieu.

    Sans adresse de contact, l'accord n'est pas donné : le suivi garde le nom
    de l'organisme et efface le contact qu'il aurait. C'est ainsi qu'un contact
    se retire.

    Une instance que le suivi ne connaît pas encore s'enregistre du même
    geste, comme le fait le heartbeat de la nuit — mais avec son nom.
    """
    jeton = _jeton_requis()
    contact_email = (contact_email or '').strip()
    declaration = {'rgpd_consent': bool(contact_email), 'structure_name': structure.strip()}
    if declaration['rgpd_consent']:
        declaration.update({'admin_name': (contact_nom or '').strip(), 'admin_email': contact_email})
    reponse = _appel('PATCH', '/instances/me/', jeton=jeton, corps=declaration)
    if reponse is None:
        raise _suivi_indisponible()

    if reponse.status_code in (401, 403) and not _instance_refusee(reponse):
        logger.warning("Service de suivi : déclaration refusée avant d'atteindre le suivi (%s, proxy ?)",
                       reponse.status_code)
        raise ErreurDeclaration(
            RAISON_SUIVI_INDISPONIBLE,
            _("La déclaration a été bloquée avant d'atteindre le service de suivi RNF. Contactez RNF."), 502)
    if reponse.status_code in (401, 403):
        # Le jeton voyage ici dans le corps : c'est ainsi que le suivi enregistre.
        reponse = _appel('POST', '/instances/register/',
                         corps={'token': jeton, 'version': __version__, **declaration})
        if reponse is None:
            raise _suivi_indisponible()
        if reponse.status_code == 200:
            # « already_registered » : le suivi connaît ce jeton mais le refuse,
            # donc l'instance y a été désactivée. Rien n'a été écrit.
            raise ErreurDeclaration(
                'instance_refusee',
                _("Le service de suivi RNF ne reconnaît plus cette instance. Contactez RNF."), 409)
        if reponse.status_code != 201:
            logger.warning("Service de suivi : enregistrement avec déclaration → %s", reponse.status_code)
            raise _suivi_indisponible(reponse)
        lu = declaration
    elif reponse.status_code == 200:
        lu = _json(reponse)
        if (lu.get('structure_name') or '') != declaration['structure_name']:
            # Un suivi d'avant la séparation efface le nom avec le contact : ne
            # pas annoncer un enregistrement qui n'a pas eu lieu.
            logger.warning("Service de suivi : le nom de l'organisme n'a pas été enregistré")
            raise ErreurDeclaration(
                'declaration_non_enregistree',
                _("Le service de suivi RNF n'a pas enregistré le nom de l'organisme. Réessayez plus tard."),
                502)
    elif reponse.status_code == 400:
        raise ErreurDeclaration(
            'declaration_refusee',
            _("Le service de suivi RNF a refusé ces informations. Vérifiez l'adresse e-mail."))
    else:
        logger.warning("Service de suivi : déclaration → %s", reponse.status_code)
        raise _suivi_indisponible(reponse)

    # Le nom de l'organisme, jamais celui de la personne ni son adresse.
    _journaliser(
        utilisateur, 'update',
        f"Déclaration au service de suivi RNF : {declaration['structure_name'] or 'organisme non renseigné'}, "
        f"{'avec' if declaration['rgpd_consent'] else 'sans'} personne à prévenir",
        {'structure': declaration['structure_name'], 'contact_autorise': declaration['rgpd_consent']},
    )
    _noter_rappel(not declaration['structure_name'])
    return _etat(utilisateur, lu=lu)
