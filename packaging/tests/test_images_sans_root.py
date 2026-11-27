"""Les images de production ne font pas tourner l'application en root.

Le code reste à root, en lecture seule pour l'application : un processus qui
pouvait réécrire ses propres modules faisait de toute écriture de fichier une
exécution de code. L'entrypoint démarre en root le temps de rendre les dossiers
montés depuis l'hôte, puis abandonne les privilèges par gosu."""

from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]

IMAGES = {
    'backend': ('backend/Dockerfile.prod', 'backend/docker/entrypoint.sh'),
    'hub': ('hub/Dockerfile.prod', 'hub/docker/entrypoint.sh'),
}


@pytest.mark.parametrize('image', sorted(IMAGES))
def test_l_image_cree_un_utilisateur_et_l_entrypoint_l_adopte(image):
    dockerfile, entrypoint = (RACINE / f for f in IMAGES[image])
    contenu = dockerfile.read_text()
    assert 'useradd -r -g cicada' in contenu and 'gosu' in contenu, image
    assert 'exec gosu cicada "$0" "$@"' in entrypoint.read_text(), image
