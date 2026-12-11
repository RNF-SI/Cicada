"""
Sites d'un compte d'après ce que transmet le fournisseur d'identité.

Le fournisseur peut dire à quels sites la personne est rattachée, par une
revendication du jeton qui liste des valeurs (le plus souvent ses groupes).
Rien n'est propre à un fournisseur : quatre réglages de ``FournisseurIdentite``
disent où lire et comment reconnaître un site.

- ``revendication_sites`` : la revendication à lire (``groups`` par défaut ;
  un chemin pointé est admis, ``resource_access.cicada.roles``) ;
- ``modele_site`` : la forme d'une valeur qui rattache à un site, où
  ``{code}`` tient la place du code du site (``/reserves/{code}``) ;
- ``modele_site_referent`` : la forme d'une valeur qui en fait le référent
  (``/reserves/{code}/referent``) ; vide, le fournisseur ne nomme aucun
  référent ;
- ``champ_site`` : le champ du site auquel comparer ce code, sans casse
  (identifiant local ou identifiant INPN).

Règles (réglage ``FournisseurIdentite.reprendre_sites``) :

- la reprise se fait **une seule fois** par lien
  (``CompteFournisseur.sites_poses_le``), à la première connexion où le
  fournisseur transmet au moins un site que CICADA connaît. Ensuite le
  fournisseur n'est plus écouté : un site ajouté chez lui plus tard se rattache
  dans CICADA, un rattachement retiré dans CICADA ne revient pas ;
- le fournisseur **ajoute**, il ne retire ni ne rétrograde jamais ;
- une personne du groupe des référents devient **référente validée** du site,
  même si elle en était déjà simple membre ;
- seuls les sites **actifs** sont rattachés. Code inconnu de CICADA, ou porté
  par plusieurs sites : ce site n'est pas rattaché, les super administrateurs
  sont prévenus une fois par code. Tant qu'aucun site n'a pu être rattaché, la
  connexion suivante réessaie ;
- un **rédacteur externe** n'est jamais rattaché à un site par le fournisseur.
"""
import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

MEMBRE = 'membre'
REFERENT = 'referent'
_RANG = {MEMBRE: 0, REFERENT: 1}

#: Place du code du site dans un modèle.
JOKER = '{code}'
#: Au-delà, les valeurs sont ignorées : un jeton ne rattache pas à des
#: centaines de sites.
MAX_SITES = 200

INCONNU = 'site_inconnu'
HOMONYMES = 'sites_homonymes'


@dataclass
class Constat:
    code: str
    #: Le code transmis, tel qu'à montrer.
    site: str


def modele_valide(modele):
    """Un modèle contient ``{code}`` une fois et une seule."""
    return bool(modele) and modele.count(JOKER) == 1


def _expression(modele):
    if not modele_valide(modele):
        return None
    avant, apres = modele.split(JOKER)
    return re.compile(re.escape(avant) + r'(?P<code>[^/]+)' + re.escape(apres))


def _valeurs(claims, chemin):
    """Valeurs d'une revendication, toujours en liste de textes."""
    valeur = claims.get(chemin)
    if valeur is None and '.' in chemin:
        valeur = claims
        for cle in chemin.split('.'):
            valeur = valeur.get(cle) if isinstance(valeur, dict) else None
    valeurs = valeur if isinstance(valeur, list) else [valeur]
    return [str(v).strip() for v in valeurs if v is not None and not isinstance(v, (dict, list))]


def sites_de(claims, fournisseur):
    """Ce qu'un jeton dit des sites de la personne : {CODE: 'membre' | 'referent'}.

    Le code est rendu en majuscules (la comparaison se fait sans casse). Vide
    si le fournisseur n'est pas réglé pour cela.
    """
    if not fournisseur.reprendre_sites or not fournisseur.revendication_sites:
        return {}
    membre = _expression(fournisseur.modele_site)
    referent = _expression(fournisseur.modele_site_referent)
    lus = {}
    for valeur in _valeurs(claims, fournisseur.revendication_sites.strip()):
        for niveau, expression in ((REFERENT, referent), (MEMBRE, membre)):
            trouve = expression.fullmatch(valeur) if expression else None
            if trouve and trouve.group('code').strip():
                lus = fusionner(lus, {trouve.group('code').strip().upper(): niveau})
                break
    return lus


def fusionner(*lus):
    """Réunit plusieurs lectures (id_token, jeton d'accès, userinfo) : le
    niveau le plus élevé l'emporte."""
    reunis = {}
    for lu in lus:
        for code, niveau in (lu or {}).items():
            if _RANG[niveau] > _RANG.get(reunis.get(code), -1):
                reunis[code] = niveau
    return reunis


def rattacher(fournisseur, identite, compte, lien):
    """
    Rattache le compte aux sites transmis, si ce n'est pas déjà fait.

    À appeler dans une transaction, une fois le compte reconnu et admis. Rend
    (constats, repris) ; ``repris`` vrai, l'appelant date le lien
    (``sites_poses_le``) et le fournisseur ne sera plus écouté pour ce compte.
    """
    from django.db.models.functions import Upper

    from apps.users.models import CorRoleSite, Site

    transmis = identite.sites or {}
    if not fournisseur.reprendre_sites or lien.sites_poses_le is not None or not transmis:
        return [], False
    if compte.is_redacteur():
        logger.info("OIDC %s : compte %s rédacteur externe, aucun site repris du fournisseur",
                    fournisseur.code, compte.pk)
        return [], False

    a_voir = dict(sorted(transmis.items()))
    if len(a_voir) > MAX_SITES:
        logger.warning("OIDC %s : %s sites transmis pour le compte %s, seuls les %s premiers sont lus",
                       fournisseur.code, len(a_voir), compte.pk, MAX_SITES)
        a_voir = dict(list(a_voir.items())[:MAX_SITES])

    trouves = {}
    sites = (Site.objects.filter(active=True).annotate(code_transmis=Upper(fournisseur.champ_site))
             .filter(code_transmis__in=list(a_voir)))
    for site in sites:
        trouves.setdefault(site.code_transmis, []).append(site)

    constats, repris = [], False
    for code, niveau in a_voir.items():
        candidats = trouves.get(code, [])
        if len(candidats) != 1:
            constats.append(Constat(HOMONYMES if candidats else INCONNU, code))
            continue
        referent = niveau == REFERENT
        rattachement, cree = CorRoleSite.objects.get_or_create(
            id_site=candidats[0], id_role=compte,
            defaults={'referent': referent, 'referent_valid': referent},
        )
        if not cree and referent and not (rattachement.referent and rattachement.referent_valid):
            rattachement.referent = rattachement.referent_valid = True
            rattachement.save(update_fields=['referent', 'referent_valid'])
        repris = True
        logger.info("OIDC %s : compte %s rattaché au site %s (%s) transmis par le fournisseur",
                    fournisseur.code, compte.pk, candidats[0].pk, niveau)
    return constats, repris


def signaler(compte, fournisseur, constats):
    """Prévient les super administrateurs. Ne lève jamais : une notification
    ratée n'empêche pas de se connecter."""
    for constat in constats or ():
        try:
            from apps.notifications.services import NotificationService
            NotificationService.notify_site_fournisseur(compte, fournisseur, constat.code, constat.site)
        except Exception:  # noqa: BLE001
            logger.exception("OIDC %s : notification de site impossible (compte %s)", fournisseur.code, compte.pk)
