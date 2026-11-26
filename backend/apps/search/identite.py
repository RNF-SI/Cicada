"""
Identité de l'instance : son identifiant, son nom et son adresse publique.

Trois valeurs disent aux autres structures d'où vient un plan — l'identifiant
(« cen-occitanie ») entre dans chaque ligne d'index et dans la référence
publique des plans, le nom s'affiche, l'adresse renvoie vers l'instance.

Elles ne vivaient que dans `/var/lib/cicada/.env`, écrites par l'installeur
si la case « exploration fédérée » était cochée. Une instance installée sans
cette case (ou avant qu'elle existe) gardait l'identité de repli `local` et ne
pouvait rejoindre le hub qu'en éditant ce fichier sur le serveur. Elles se
saisissent désormais dans *Administration › Paramètres* et sont gardées en
base (`RaccordementHub`).

## Précédence

Champ par champ, **l'environnement garde la main** s'il est renseigné — comme
pour l'adresse du hub et ses jetons : une instance déjà configurée par son
`.env` ne change de rien. Sinon la valeur saisie ; sinon `local`.

## Toute lecture passe par ici

Ne plus lire `settings.CICADA_INSTANCE_ID`, `CICADA_INSTANCE_LABEL` ni
`CICADA_PUBLIC_URL` ailleurs que dans ce module : une lecture directe
ignorerait l'identité saisie à l'écran, et une partie de l'application
continuerait de se dire `local`.

## Mémoire courte

L'identité est lue pour chaque plan d'une liste (provenance, référence
publique). Une requête par ligne coûterait cher ; la valeur de la base est
donc gardée quelques secondes par processus. Ce qui **écrit** sous cette
identité (index, publication) la relit à chaque fois (`frais=True`).
"""

import re
import time
from collections import namedtuple

from django.conf import settings

#: Même règle que l'installeur et le hub (`VALIDATEUR_IDENTIFIANT`).
IDENTIFIANT_VALIDE = re.compile(r'^[a-z0-9][a-z0-9-]{0,49}$')

#: Identité de repli d'une instance non configurée : elle ne désigne personne.
IDENTIFIANT_DEFAUT = 'local'

ORIGINE_ENVIRONNEMENT = 'environnement'
ORIGINE_BASE = 'base'

#: Champ de l'identité → variable d'environnement qui le fixe.
REGLAGES = {
    'instance_id': 'CICADA_INSTANCE_ID',
    'instance_libelle': 'CICADA_INSTANCE_LABEL',
    'url_publique': 'CICADA_PUBLIC_URL',
}

#: `origines` : pour chaque champ, `environnement`, `base` ou ``None`` (absent).
Identite = namedtuple('Identite', 'instance_id libelle url_publique origines')

#: Durée de garde de la valeur lue en base, en secondes.
DUREE_MEMOIRE = 10

_memoire = {'lue_a': None, 'valeur': None}


def oublier():
    """Oublie la valeur gardée : la prochaine lecture interroge la base."""
    _memoire['lue_a'] = None
    _memoire['valeur'] = None


def _en_base(frais):
    maintenant = time.monotonic()
    lue_a = _memoire['lue_a']
    if not frais and lue_a is not None and maintenant - lue_a < DUREE_MEMOIRE:
        return _memoire['valeur']
    from .models import RaccordementHub

    valeur = (
        RaccordementHub.objects.filter(pk=1)
        .values_list('instance_id', 'instance_libelle', 'url_publique')
        .first()
    ) or ('', '', '')
    _memoire['valeur'] = valeur
    _memoire['lue_a'] = maintenant
    return valeur


def _environnement():
    identifiant = (settings.CICADA_INSTANCE_ID or '').strip()
    return (
        '' if identifiant == IDENTIFIANT_DEFAUT else identifiant,
        (settings.CICADA_INSTANCE_LABEL or '').strip(),
        (settings.CICADA_PUBLIC_URL or '').strip(),
    )


def actuelle(frais=False):
    """
    L'identité effective de l'instance.

    `frais=True` relit la base sans passer par la mémoire : à utiliser par tout
    ce qui écrit sous cette identité (index, publication vers le hub).
    """
    environnement = _environnement()
    # Tout vient du `.env` : aucune requête (cas des instances déjà configurées).
    base = ('', '', '') if all(environnement) else _en_base(frais)

    valeurs, origines = [], {}
    for champ, env, saisie in zip(REGLAGES, environnement, base):
        saisie = (saisie or '').strip()
        valeurs.append(env or saisie)
        origines[champ] = (
            ORIGINE_ENVIRONNEMENT if env else ORIGINE_BASE if saisie else None
        )
    identifiant, libelle, url = valeurs
    return Identite(identifiant or IDENTIFIANT_DEFAUT, libelle, url, origines)


def instance_id(frais=False):
    """Identifiant de l'instance — jamais vide, `local` à défaut."""
    return actuelle(frais).instance_id


def libelle():
    """Nom de la structure, ou chaîne vide."""
    return actuelle().libelle


def url_publique():
    """Adresse publique de l'instance, sans barre finale, ou chaîne vide."""
    return actuelle().url_publique.rstrip('/')


def identifiant_valide(valeur):
    return bool(
        isinstance(valeur, str)
        and valeur != IDENTIFIANT_DEFAUT
        and IDENTIFIANT_VALIDE.match(valeur)
    )


def valide(identite=None):
    """
    L'identité permet-elle de rejoindre le hub ?

    `local` ne désigne personne : deux instances qui la partageraient
    écraseraient mutuellement leurs plans sur le hub. Et sans nom, les autres
    structures ne verraient qu'un identifiant technique.
    """
    identite = identite or actuelle(frais=True)
    return identifiant_valide(identite.instance_id) and bool(identite.libelle)
