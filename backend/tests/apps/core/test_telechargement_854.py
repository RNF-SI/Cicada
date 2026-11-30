"""#854 — Archives de référentiels : cache tronqué retéléchargé, serveur muet
abandonné après le délai, extraction à moitié faite refaite."""
import io
import os
import zipfile
from unittest import mock

import pytest
import requests

from apps.core import telechargement


def _zip(contenu=b'cd_nom;lb_nom\n1;Loup\n'):
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as archive:
        archive.writestr('TAXREFv18.txt', contenu)
    return tampon.getvalue()


def _reponse(octets):
    r = mock.MagicMock()
    r.__enter__.return_value = r
    r.iter_content.return_value = [octets]
    r.raise_for_status.return_value = None
    return r


def test_archive_tronquee_en_cache_retelechargee(tmp_path):
    chemin = tmp_path / 'TAXREF_v18.zip'
    chemin.write_bytes(_zip()[:40])              # téléchargement interrompu
    with mock.patch('requests.get', return_value=_reponse(_zip())) as appel:
        telechargement.telecharger_archive('https://exemple/taxref.zip', str(chemin))
    appel.assert_called_once()
    assert telechargement.archive_valide(chemin)


def test_cache_lisible_reutilise_sans_reseau(tmp_path):
    chemin = tmp_path / 'TAXREF_v18.zip'
    chemin.write_bytes(_zip())
    with mock.patch('requests.get') as appel:
        telechargement.telecharger_archive('https://exemple/taxref.zip', str(chemin))
    appel.assert_not_called()


def test_serveur_muet_abandon_sans_archive_sous_le_nom_final(tmp_path):
    chemin = tmp_path / 'TAXREF_v18.zip'
    with mock.patch('requests.get', side_effect=requests.Timeout('muet')) as appel:
        with pytest.raises(requests.Timeout):
            telechargement.telecharger_archive('https://exemple/taxref.zip', str(chemin))
    assert appel.call_args.kwargs['timeout'] == telechargement.DELAI
    assert not chemin.exists() and not (tmp_path / 'TAXREF_v18.zip.partiel').exists()


def test_extraction_a_moitie_faite_refaite(tmp_path):
    archive = tmp_path / 'a.zip'
    archive.write_bytes(_zip())
    dossier = tmp_path / 'TAXREF_v18'
    dossier.mkdir()
    (dossier / 'debris.txt').write_text('extraction interrompue')
    telechargement.extraire_archive(str(archive), str(dossier))
    assert (dossier / 'TAXREFv18.txt').exists()
    assert not (dossier / 'debris.txt').exists()


def test_les_commandes_passent_par_l_utilitaire():
    racine = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'apps')
    for chemin in ('taxonomy/management/commands/import_taxref.py',
                   'habitats/management/commands/import_habref.py'):
        source = open(os.path.join(racine, chemin), encoding='utf-8').read()
        assert 'urlretrieve' not in source, chemin
        assert 'telecharger_archive' in source and 'extraire_archive' in source, chemin


@pytest.mark.django_db
def test_un_referentiel_absent_est_signale_dans_l_administration():
    from apps.plans.views_referentiels_admin import etat
    from apps.taxonomy.models import Taxref
    taxref = next(r for r in etat() if r['code'] == 'TAXREF')
    assert taxref['charge'] is Taxref.objects.exists()
