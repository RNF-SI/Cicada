"""
#974 — Ce qu'apporte chaque version, dit aux utilisateurs.

Un résumé court par version, rédigé à la main à la release, livré avec le code :
``backend/nouveautes/X.Y.Z.md`` (quelques lignes à puces, vouvoiement, libellés
de l'écran, sans numéro d'issue ni vocabulaire technique). Une version sans
résumé n'a rien de visible à annoncer : l'écran dit « Corrections et
améliorations de stabilité ».

Trois lecteurs :
- la page « Nouveautés » et le bandeau « Quoi de neuf » (``versions()``), sans
  réseau : les résumés des versions installées, livrés avec le code ;
- la page *Administration › Mise à jour*, pour la version **pas encore
  installée** : l'API de suivi lit le même fichier dans son clone du dépôt et
  le renvoie au heartbeat, qui l'écrit dans ``update_available.json``
  (``resume_recu()``) ;
- ``scripts/notes-de-version.py``, qui le met en tête des notes de la release.
"""
import re
from pathlib import Path

from django.conf import settings

from config.version import __version__

#: Résumés livrés avec le code (dans l'image : ``/app/nouveautes``).
DOSSIER_LIVRE = Path(settings.BASE_DIR) / 'nouveautes'
DOSSIER = DOSSIER_LIVRE

#: Versions montrées par la page « Nouveautés », la plus récente en tête.
NOMBRE = 10

#: Un résumé pré-remplit le message d'une annonce (1000 caractères au plus,
#: avec une ligne d'en-tête) : il reste court.
LONGUEUR_MAX = 800

LIEN_RELEASE = 'https://github.com/RNF-SI/Cicada/releases/tag/v{version}'

_VERSION = re.compile(r'^\d+\.\d+\.\d+$')


def _cle(version):
    try:
        return tuple(int(p) for p in str(version).split('.'))
    except (TypeError, ValueError):
        return None


def lien(version):
    return LIEN_RELEASE.format(version=version) if version and _VERSION.match(str(version)) else None


def resume(version):
    """Résumé livré pour cette version, ou None s'il n'y en a pas."""
    if not version or not _VERSION.match(str(version)):
        return None
    try:
        texte = (DOSSIER / f'{version}.md').read_text(encoding='utf-8').strip()
    except OSError:
        return None
    return texte[:LONGUEUR_MAX] or None


def versions(en_service=None, nombre=NOMBRE):
    """Les ``nombre`` dernières versions installées, la plus récente en tête.

    La version en service est toujours la première, même sans résumé ; un
    résumé d'une version plus récente (rédigé avant le tag) n'est pas montré.
    """
    en_service = en_service or __version__
    courante = _cle(en_service)
    connues = {f.stem for f in DOSSIER.glob('*.md') if _VERSION.match(f.stem)} if DOSSIER.is_dir() else set()
    if courante:
        connues = {v for v in connues if _cle(v) <= courante}
    connues.add(en_service)
    tri = sorted(connues, key=lambda v: _cle(v) or (), reverse=True)[:nombre]
    return [{'version': v, 'resume': resume(v), 'lien': lien(v)} for v in tri]


def resume_recu(valeur):
    """Résumé de la version disponible, tel que l'API de suivi l'a envoyé : un
    texte, borné. Tout le reste (suivi d'avant #974, valeur inattendue) → None."""
    if not isinstance(valeur, str):
        return None
    return valeur.strip()[:LONGUEUR_MAX] or None


def a_voir(compte):
    """Le compte n'a pas encore vu les nouveautés de la version en service."""
    return getattr(compte, 'nouveautes_vues', None) != __version__


def marquer_vues(compte):
    """Le compte a vu les nouveautés de la version en service (bandeau refermé,
    page ouverte). Sans toucher à ``date_update`` : ce n'est pas une
    modification du compte."""
    type(compte).objects.filter(pk=compte.pk).update(nouveautes_vues=__version__)
    compte.nouveautes_vues = __version__
