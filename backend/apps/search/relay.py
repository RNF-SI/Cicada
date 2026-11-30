"""
Relais de l'exploration vers le hub (#636).

Quand la source de l'exploration vaut ``hub`` (réglée dans Administration >
Paramètres, sinon ``CICADA_EXPLORATION_SOURCE`` — cf. #695), les vues d'exploration ne
lisent plus l'index local : elles transmettent la requête au hub et renvoient sa
réponse telle quelle.

## Pourquoi le backend relaie plutôt que le navigateur n'appelle le hub

Trois raisons, dans cet ordre :

1. **le jeton reste côté serveur** — un appel direct depuis le navigateur
   l'exposerait à quiconque ouvre les outils de développement ;
2. **pas de CORS ni de second domaine à déclarer** dans le déploiement ;
3. **la bascule est invisible pour le frontend** — même URL, même forme de
   réponse. C'est ce qui permet de revenir en arrière par un simple réglage.

## Pourquoi il n'y a pas de repli sur l'index local

Un repli silencieux servirait des résultats *partiels* — ceux de cette instance
seulement — sous une interface qui promet une recherche transverse. L'utilisateur
n'aurait aucun moyen de savoir que les plans des autres organismes manquent, et
conclurait qu'ils n'existent pas. Une erreur franche est moins nuisible qu'une
réponse incomplète qui se fait passer pour complète.
"""

import logging
import time

import requests
from rest_framework import status
from rest_framework.response import Response

from . import identite
from .raccordement import exploration_source, hub_url, jeton_lecture, raccordement

logger = logging.getLogger(__name__)

#: L'exploration est une interface interactive : on préfère échouer vite plutôt
#: que laisser tourner une roue pendant une minute. #849 — (connexion, lecture) :
#: un hub lent (pas en panne) immobilisait un processus web 30 s par recherche.
DELAI = (3, 10)

#: #849 — Coupe-circuit : après un échec, le hub n'est plus appelé pendant
#: COUPURE secondes (par processus) ; les recherches répondent 502 aussitôt au
#: lieu d'attendre chacune le délai.
COUPURE = 30
_coupe_jusqua = 0.0


def reinitialiser_coupe_circuit():
    global _coupe_jusqua
    _coupe_jusqua = 0.0


def _hub_indisponible():
    return Response(
        {
            'detail': (
                "L'exploration centralisée est momentanément indisponible. "
                "Les résultats ne peuvent pas être affichés."
            )
        },
        status=status.HTTP_502_BAD_GATEWAY,
    )


def relais_actif():
    """
    Vrai si l'exploration doit être servie par le hub.

    Le **consentement au partage** en fait partie (#636) : une instance qui ne
    publie pas n'explore que ses propres plans. Ce n'est pas une punition, c'est
    la cohérence de l'exploration nationale — elle n'existe que par ce que
    chacun y verse. La règle est aussi appliquée par le hub, qui refuse de
    servir une instance qui n'a rien déposé ; ici elle évite surtout un aller-
    retour réseau voué au 403.

    Il faut aussi un **jeton de lecture effectif** (#696) — de l'environnement
    ou d'une adhésion acceptée. Sans lui, le hub refuserait chaque recherche :
    une instance installée avec le relais coché mais dont l'adhésion est encore
    en attente doit explorer en local, pas afficher des erreurs.

    Deux requêtes de plus par recherche, sur des tables à une ligne :
    négligeable devant l'appel HTTP qu'elles conditionnent.
    """
    from .push import partage_active

    ligne = raccordement()
    if exploration_source(ligne) != 'hub':
        return False
    return bool(hub_url(ligne) and jeton_lecture(ligne) and partage_active())


def relayer(chemin, params=None):
    """
    Transmet une requête de lecture au hub et renvoie sa réponse.

    Les paramètres sont transmis **tels quels** : les facettes, le tri et la
    pagination portent les mêmes noms des deux côtés, précisément pour que ce
    relais n'ait rien à traduire. Toute traduction ici serait un endroit de plus
    où les deux implémentations peuvent diverger.
    """
    global _coupe_jusqua
    if time.monotonic() < _coupe_jusqua:
        return _hub_indisponible()
    ligne = raccordement()
    url = f"{hub_url(ligne)}{chemin}"
    try:
        reponse = requests.get(
            url,
            params=dict(params.lists()) if hasattr(params, 'lists') else params,
            headers={'X-Hub-Token': jeton_lecture(ligne) or ''},
            allow_redirects=False, timeout=DELAI,
        )
    except requests.RequestException as erreur:
        logger.error("Hub d'exploration injoignable (%s) : %s", url, erreur)
        _coupe_jusqua = time.monotonic() + COUPURE
        return _hub_indisponible()

    if reponse.status_code >= 500:
        logger.error(
            "Hub d'exploration en erreur (%s) : %s", url, reponse.status_code
        )
        return Response(
            {'detail': "L'exploration centralisée a renvoyé une erreur."},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    try:
        corps = reponse.json()
    except ValueError:
        return Response(
            {'detail': "Réponse illisible de l'exploration centralisée."},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    return Response(marquer_acces_direct(corps), status=reponse.status_code)


def marquer_acces_direct(corps):
    """
    Dit, sur chaque tuile relayée, si ses écrans réels s'ouvrent **ici** (#683).

    C'est la seule retouche faite à une réponse du hub, et le hub ne peut pas
    la faire lui-même : il ne sait pas *qui* le lit. Un résultat produit par
    cette instance a son plan dans cette base — la page du plan, l'arborescence
    et la fiche action s'ouvrent. Un résultat d'une autre instance n'a ici que
    sa fiche publique, l'instantané déposé.
    """
    resultats = corps.get('results') if isinstance(corps, dict) else None
    if not isinstance(resultats, list):
        return corps
    for tuile in resultats:
        if isinstance(tuile, dict) and 'acces_direct' in tuile:
            tuile['acces_direct'] = (
                tuile.get('instance_id') == identite.instance_id()
            )
    return corps


def reference_plan(identifiant):
    """
    Complète un identifiant de plan en référence « instance:slug ».

    Le frontend navigue encore par slug seul, hérité de l'époque où tous les
    plans étaient locaux. Un slug nu est donc interprété comme désignant un plan
    **de cette instance** — ce qui est vrai de tous les liens existants. Les
    tuiles servies par le hub portent déjà une `reference` complète, que le
    frontend transmettra telle quelle quand il l'utilisera.

    Cette tolérance disparaîtra avec l'index local.
    """
    if ':' in identifiant:
        return identifiant
    return f"{identite.instance_id()}:{identifiant}"
