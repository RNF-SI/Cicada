"""
Organisme d'un compte d'après ce que transmet le fournisseur d'identité.

Le fournisseur peut dire à quel organisme appartient la personne, par trois
revendications du jeton, aux noms de GeoNature / UsersHub :

- ``uuid_organisme`` : identifiant stable de l'organisme ;
- ``nom_organisme`` : son nom ;
- ``id_organisme`` : son identifiant chez le fournisseur (gardé pour mémoire).

Avec Keycloak, ce sont les attributs du groupe de l'organisme, hérités par ses
membres : un mappeur « User Attribute » par attribut suffit (voir
``documentation/docs/administration/fournisseurs-identite.md``).

Règles (réglage ``FournisseurIdentite.reprendre_organisme``) :

- seul un compte **sans organisme** en reçoit un, et **une seule fois** par
  lien (``CompteFournisseur.organisme_pose_le``) : un organisme posé ou retiré
  dans CICADA n'est jamais repris au fournisseur ;
- l'organisme CICADA est celui de même ``uuid_organisme``, sinon celui déjà
  relié à cet organisme du fournisseur
  (``additional_data['organismes_fournisseur']``), sinon celui de **même nom**,
  sans casse, accents ni ponctuation. Ce que le fournisseur en dit (uuid, nom,
  identifiant) est alors retenu sur l'organisme : il peut être renommé dans
  CICADA sans perdre le lien ;
- plusieurs organismes transmis, ou plusieurs organismes de ce nom : aucun
  n'est choisi, les super administrateurs sont prévenus ;
- organisme inconnu de CICADA : créé si le fournisseur l'autorise
  (``creer_organismes``), avec l'uuid et le nom transmis ; sinon le compte
  reste sans organisme.
"""
import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass

logger = logging.getLogger(__name__)

#: Revendications lues, et la clé sous laquelle chacune est retenue.
REVENDICATIONS = {'uuid_organisme': 'uuid', 'nom_organisme': 'nom', 'id_organisme': 'id'}
#: Clé de ``BibOrganismes.additional_data`` :
#: {code du fournisseur: {'uuid': …, 'nom': …, 'id': …}}.
CLE_LIENS = 'organismes_fournisseur'

AUCUN = 'aucun_organisme'
PLUSIEURS = 'plusieurs_organismes'
INCONNU = 'organisme_inconnu'
HOMONYMES = 'organismes_homonymes'
RELIE = 'relie'
CREE = 'organisme_cree'

#: Constats qui demandent le regard d'un super administrateur.
A_SIGNALER = (PLUSIEURS, INCONNU, HOMONYMES, CREE)


@dataclass
class Constat:
    code: str
    organisme: object = None
    #: Le ou les organismes transmis, tels qu'à montrer (nom, à défaut uuid).
    noms: tuple = ()


def organisme_de(claims):
    """Ce qu'un jeton dit de l'organisme : {'uuid': […], 'nom': […], 'id': […]}.

    Une revendication peut être une valeur ou une liste (mappeur multivalué,
    personne membre de plusieurs organismes) : toujours rendue en liste, sans
    vide ni doublon.
    """
    lu = {}
    for revendication, cle in REVENDICATIONS.items():
        valeur = claims.get(revendication)
        valeurs = valeur if isinstance(valeur, list) else [valeur]
        textes = [str(v).strip() for v in valeurs if v is not None and not isinstance(v, (dict, list))]
        textes = list(dict.fromkeys(t for t in textes if t))
        if textes:
            lu[cle] = textes
    return lu


def cle_nom(nom):
    """Clé de comparaison d'un nom : sans casse, accents ni ponctuation."""
    texte = (nom or '').replace('œ', 'oe').replace('Œ', 'oe').replace('æ', 'ae').replace('Æ', 'ae')
    texte = unicodedata.normalize('NFKD', texte).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^a-z0-9]', '', texte.lower())


def _uuid(texte):
    try:
        return uuid.UUID(str(texte))
    except (ValueError, AttributeError, TypeError):
        return None


def _retenir(organisme, fournisseur, transmis):
    """Garde sur l'organisme ce que le fournisseur en dit (une fois par fournisseur)."""
    donnees = dict(organisme.additional_data or {})
    liens = dict(donnees.get(CLE_LIENS) or {})
    if liens.get(fournisseur.code):
        return
    liens[fournisseur.code] = transmis
    donnees[CLE_LIENS] = liens
    organisme.additional_data = donnees
    organisme.save(update_fields=['additional_data'])


def organisme_pour(fournisseur, identite):
    """
    L'organisme CICADA que désigne l'organisme transmis par le fournisseur.

    À appeler dans une transaction. Ne décide pas si le compte doit le
    recevoir : voir ``oidc.compte_pour()``.
    """
    from apps.users.models import BibOrganismes

    from ..models import FournisseurIdentite

    lu = identite.organisme or {}
    uuids, noms = lu.get('uuid', []), lu.get('nom', [])
    if not uuids and not noms:
        logger.info("OIDC %s : le jeton ne dit rien de l'organisme (revendications %s)",
                    fournisseur.code, ', '.join(REVENDICATIONS))
        return Constat(AUCUN)
    if len(uuids) > 1 or (not uuids and len(noms) > 1):
        return Constat(PLUSIEURS, noms=tuple(noms or uuids))

    uuid_transmis = _uuid(uuids[0]) if uuids else None
    nom = noms[0] if len(noms) == 1 else ''
    transmis = {cle: valeurs[0] for cle, valeurs in lu.items() if len(valeurs) == 1}
    if uuid_transmis is not None:
        transmis['uuid'] = str(uuid_transmis)
    montre = (nom or (uuids[0] if uuids else ''),)

    if fournisseur.creer_organismes:
        # Deux premières connexions du même organisme n'en créent qu'un.
        FournisseurIdentite.objects.select_for_update().filter(pk=fournisseur.pk).first()

    champs = ('id_organisme', 'uuid_organisme', 'nom_organisme', 'additional_data')
    # 1. Même uuid : c'est le même organisme, quel que soit son nom.
    if uuid_transmis is not None:
        organisme = BibOrganismes.objects.only(*champs).filter(uuid_organisme=uuid_transmis).first()
        if organisme is not None:
            _retenir(organisme, fournisseur, transmis)
            return Constat(RELIE, organisme, montre)

    # 2. Déjà relié à cet organisme du fournisseur (uuid, à défaut nom).
    repere = {'uuid': str(uuid_transmis)} if uuid_transmis is not None else {'nom': nom}
    relies = list(BibOrganismes.objects.only(*champs).filter(
        additional_data__contains={CLE_LIENS: {fournisseur.code: repere}})[:2])
    if len(relies) == 1:
        return Constat(RELIE, relies[0], montre)

    # 3. Même nom.
    cle = cle_nom(nom)
    candidats = BibOrganismes.objects.only(*champs).exclude(nom_organisme__isnull=True)
    memes_noms = [o for o in candidats if cle and cle_nom(o.nom_organisme) == cle]
    if len(relies) > 1 or len(memes_noms) > 1:
        return Constat(HOMONYMES, noms=montre)
    if memes_noms:
        _retenir(memes_noms[0], fournisseur, transmis)
        return Constat(RELIE, memes_noms[0], montre)

    # 4. Inconnu de CICADA.
    if not fournisseur.creer_organismes or not nom:
        return Constat(INCONNU, noms=montre)
    organisme = BibOrganismes.objects.create(
        nom_organisme=nom[:255],
        additional_data={'source': 'oidc', CLE_LIENS: {fournisseur.code: transmis}},
        **({'uuid_organisme': uuid_transmis} if uuid_transmis is not None else {}),
    )
    logger.info("OIDC %s : organisme %s créé (« %s »)", fournisseur.code, organisme.pk, nom)
    return Constat(CREE, organisme, montre)


def signaler(compte, fournisseur, constat):
    """Prévient les super administrateurs. Ne lève jamais : une notification
    ratée n'empêche pas de se connecter."""
    if constat is None or constat.code not in A_SIGNALER:
        return
    try:
        from apps.notifications.services import NotificationService
        NotificationService.notify_organisme_fournisseur(
            compte, fournisseur.libelle, constat.code, constat.noms, constat.organisme)
    except Exception:  # noqa: BLE001
        logger.exception("OIDC %s : notification d'organisme impossible (compte %s)", fournisseur.code, compte.pk)
