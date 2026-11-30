"""
#854 — Téléchargement et extraction des archives de référentiels (TaxRef,
HabRef) au démarrage, sans blocage ni cache corrompu.

- délai de connexion et de lecture : un serveur qui accepte la connexion puis
  se tait ne bloque plus le démarrage (le script d'entrée continue sans le
  référentiel) ;
- écriture dans `<nom>.partiel`, renommé à la fin : un téléchargement
  interrompu ne laisse jamais une archive tronquée sous le nom final ;
- une archive en cache illisible est supprimée et retéléchargée ;
- extraction dans un dossier temporaire, renommé une fois complète.
"""
import os
import shutil
import zipfile

DELAI = (10, 60)  # connexion, puis silence maximal entre deux blocs reçus


def archive_valide(chemin):
    try:
        with zipfile.ZipFile(chemin) as archive:
            return archive.testzip() is None
    except (OSError, zipfile.BadZipFile):
        return False


def telecharger_archive(url, chemin, journal=None, delai=DELAI):
    """Archive ZIP de `url` sous `chemin` (cache réutilisé s'il est lisible)."""
    import requests

    if os.path.exists(chemin):
        if archive_valide(chemin):
            if journal:
                journal(f'  Fichier en cache : {chemin}')
            return chemin
        if journal:
            journal(f'  Archive en cache illisible (téléchargement interrompu ?), supprimée : {chemin}')
        os.remove(chemin)
    if journal:
        journal(f'  Téléchargement de {url} ...')
    partiel = f'{chemin}.partiel'
    try:
        with requests.get(url, stream=True, timeout=delai, allow_redirects=True) as reponse:
            reponse.raise_for_status()
            with open(partiel, 'wb') as fichier:
                for bloc in reponse.iter_content(chunk_size=1024 * 1024):
                    fichier.write(bloc)
        if not archive_valide(partiel):
            raise zipfile.BadZipFile(f'archive téléchargée illisible : {url}')
        os.replace(partiel, chemin)
    finally:
        if os.path.exists(partiel):
            os.remove(partiel)
    return chemin


def extraire_archive(chemin_zip, dossier, journal=None):
    """Extrait `chemin_zip` dans `dossier` ; un dossier n'est réutilisé que
    s'il porte la marque d'une extraction complète."""
    marque = os.path.join(dossier, '.extraction-complete')
    if os.path.exists(marque):
        if journal:
            journal(f'  Répertoire déjà décompressé : {dossier}')
        return dossier
    shutil.rmtree(dossier, ignore_errors=True)
    temporaire = f'{dossier}.partiel'
    shutil.rmtree(temporaire, ignore_errors=True)
    if journal:
        journal(f'  Décompression de {chemin_zip} ...')
    with zipfile.ZipFile(chemin_zip) as archive:
        archive.extractall(temporaire)
    open(os.path.join(temporaire, '.extraction-complete'), 'w').close()
    os.replace(temporaire, dossier)
    return dossier
