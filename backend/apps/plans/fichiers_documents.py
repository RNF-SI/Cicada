"""
Fichiers des documents d'un plan (``CorPgFichier``) et d'un enjeu
(``CorEnjeuFichier``) sur le disque (#833).

Le chemin enregistré est relatif à ``MEDIA_ROOT`` (retour de
``default_storage.save``) ; d'anciennes lignes, et le jeu d'essai, portent un
chemin absolu. Tout ce qui lit, copie ou supprime un fichier de document passe
par ce module :

- ``chemin_absolu()`` : résout les deux formes, comme le téléchargement ;
- ``copier()`` : copie un fichier vers le dossier d'un autre plan, par le
  stockage (nom unique : deux homonymes restent distincts) ;
- ``supprimer_apres_commit()`` : appelé par les signaux ``post_delete`` ; le
  fichier part une fois la transaction validée, jamais si elle est annulée, ni
  s'il est encore désigné par une autre ligne ou hors de ``MEDIA_ROOT`` ;
- ``ramasser_orphelins()`` : tâche périodique, supprime les fichiers des
  dossiers de documents qu'aucune ligne ne désigne (dépôt ou copie d'une
  transaction annulée, fichiers antérieurs à #833), après un délai de grâce.
"""
from __future__ import annotations

import logging
import os
import time

from django.conf import settings
from django.db import transaction

logger = logging.getLogger(__name__)

# Dossiers (sous MEDIA_ROOT) où ne vivent que des fichiers de documents.
DOSSIERS_DOCUMENTS = ('plans', 'enjeux')

# Un fichier plus récent peut appartenir à un dépôt en cours, dont la ligne
# n'est pas encore validée.
DELAI_DE_GRACE = 24 * 3600


def _racine():
    return os.path.realpath(settings.MEDIA_ROOT)


def chemin_absolu(chemin: str) -> str:
    """Chemin sur le disque d'un ``chemin_fichier`` (relatif à MEDIA_ROOT ou absolu)."""
    if not chemin:
        return ''
    return chemin if os.path.isabs(chemin) else os.path.join(settings.MEDIA_ROOT, chemin)


def _dans_les_medias(absolu: str) -> bool:
    return os.path.realpath(absolu).startswith(_racine() + os.sep)


def copier(chemin_source: str, dossier: str, nom: str) -> str:
    """Copie le fichier d'un document vers ``dossier`` (relatif à MEDIA_ROOT) ;
    rend le chemin enregistré (relatif), ou ``''`` si la source est absente."""
    from django.core.files import File
    from django.core.files.storage import default_storage
    from django.utils.text import get_valid_filename

    source = chemin_absolu(chemin_source)
    if not source or not os.path.isfile(source):
        logger.warning("#833 — fichier source absent, document copié sans fichier : %s", chemin_source)
        return ''
    # Nom sans composant de chemin : « ../ » dans le nom affiché écrirait
    # hors du dossier. Le stockage rend un nom unique (homonymes distincts).
    nom_disque = get_valid_filename(os.path.basename((nom or '').replace('\\', '/'))) or 'document'
    with open(source, 'rb') as flux:
        return default_storage.save(os.path.join(dossier, nom_disque), File(flux))


def _encore_designe(chemin: str) -> bool:
    from .models import CorPgFichier
    from .models_enjeux import CorEnjeuFichier

    absolu = os.path.realpath(chemin_absolu(chemin))
    relatif = os.path.relpath(absolu, _racine())
    formes = {chemin, absolu, relatif}
    return (CorPgFichier.objects.filter(chemin_fichier__in=formes).exists()
            or CorEnjeuFichier.objects.filter(chemin_fichier__in=formes).exists())


def _supprimer(chemin: str) -> None:
    absolu = chemin_absolu(chemin)
    if not _dans_les_medias(absolu) or _encore_designe(chemin):
        return
    try:
        os.remove(absolu)
    except FileNotFoundError:
        pass
    except OSError:
        logger.exception("#833 — suppression du fichier %s impossible", absolu)


def supprimer_apres_commit(chemin: str) -> None:
    """Supprime le fichier d'un document une fois la transaction validée."""
    if chemin:
        transaction.on_commit(lambda: _supprimer(chemin))


def _chemins_designes() -> set:
    from .models import CorPgFichier
    from .models_enjeux import CorEnjeuFichier

    racine = _racine()
    designes = set()
    for modele in (CorPgFichier, CorEnjeuFichier):
        for chemin in modele.objects.exclude(chemin_fichier='').values_list('chemin_fichier', flat=True).iterator():
            designes.add(os.path.realpath(chemin_absolu(chemin)))
    designes.discard(racine)
    return designes


def ramasser_orphelins(delai: int = DELAI_DE_GRACE, appliquer: bool = True) -> dict:
    """Supprime les fichiers des dossiers de documents qu'aucune ligne ne
    désigne et plus anciens que ``delai`` secondes. Rend le bilan."""
    racine = _racine()
    designes = _chemins_designes()
    limite = time.time() - delai
    bilan = {'examines': 0, 'supprimes': 0, 'octets': 0}
    for dossier in DOSSIERS_DOCUMENTS:
        base = os.path.join(racine, dossier)
        for repertoire, _sous, fichiers in os.walk(base):
            for nom in fichiers:
                absolu = os.path.realpath(os.path.join(repertoire, nom))
                bilan['examines'] += 1
                if absolu in designes or not absolu.startswith(racine + os.sep):
                    continue
                try:
                    etat = os.stat(absolu)
                except FileNotFoundError:
                    continue
                if etat.st_mtime > limite:
                    continue
                if appliquer:
                    try:
                        os.remove(absolu)
                    except OSError:
                        logger.exception("#833 — orphelin %s non supprimé", absolu)
                        continue
                bilan['supprimes'] += 1
                bilan['octets'] += etat.st_size
            if appliquer and repertoire != base and not os.listdir(repertoire):
                try:
                    os.rmdir(repertoire)
                except OSError:
                    pass
    if bilan['supprimes']:
        logger.info("#833 — %s fichier(s) de document orphelin(s) supprimé(s) (%s octets)",
                    bilan['supprimes'], bilan['octets'])
    return bilan
