"""
#974 — montrer aux utilisateurs ce qu'apporte la dernière version : résumés
livrés avec le code (`backend/nouveautes/X.Y.Z.md`), page « Nouveautés »,
bandeau « Quoi de neuf » une fois par compte et par version, résumé de la
version disponible reçu de l'API de suivi.
"""
import json
import re

import pytest

from apps.system import api_views, nouveautes
from apps.users.models import Role
from tests.factories.users import RoleFactory, SuperAdminFactory

URL = '/api/system/nouveautes/'
URL_VUES = '/api/system/nouveautes/vues/'


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    """Résumés de 1.0.5, 1.0.7 et 1.1.0 ; version en service 1.0.7."""
    d = tmp_path / 'nouveautes'
    d.mkdir()
    (d / '1.0.5.md').write_text('- Ancienne nouveauté\n')
    (d / '1.0.7.md').write_text('- Le Bilan se filtre par enjeu\n- Les exports sont plus rapides\n')
    (d / '1.1.0.md').write_text('- Pas encore installée\n')
    (d / 'README.md').write_text('# Comment rédiger\n')
    monkeypatch.setattr(nouveautes, 'DOSSIER', d)
    monkeypatch.setattr(nouveautes, '__version__', '1.0.7')
    return d


class TestResumes:
    def test_resume_d_une_version(self, dossier):
        assert nouveautes.resume('1.0.7') == '- Le Bilan se filtre par enjeu\n- Les exports sont plus rapides'
        assert nouveautes.resume('1.0.6') is None
        assert nouveautes.resume('../secret') is None

    def test_versions_installees_seulement_la_plus_recente_en_tete(self, dossier):
        liste = nouveautes.versions()
        assert [v['version'] for v in liste] == ['1.0.7', '1.0.5']
        assert liste[0]['lien'] == 'https://github.com/RNF-SI/Cicada/releases/tag/v1.0.7'

    def test_version_en_service_sans_resume_en_tete_quand_meme(self, dossier, monkeypatch):
        monkeypatch.setattr(nouveautes, '__version__', '1.0.8')
        liste = nouveautes.versions()
        assert liste[0] == {'version': '1.0.8', 'resume': None,
                            'lien': 'https://github.com/RNF-SI/Cicada/releases/tag/v1.0.8'}
        assert [v['version'] for v in liste] == ['1.0.8', '1.0.7', '1.0.5']

    def test_nombre_borne(self, dossier, monkeypatch):
        for n in range(20):
            (dossier / f'0.1.{n}.md').write_text('- x\n')
        assert len(nouveautes.versions()) == nouveautes.NOMBRE == 10

    def test_resume_recu_du_suivi_nettoye(self):
        assert nouveautes.resume_recu('  - a\n') == '- a'
        assert nouveautes.resume_recu(None) is None
        assert nouveautes.resume_recu(42) is None
        assert nouveautes.resume_recu('   ') is None
        assert len(nouveautes.resume_recu('x' * 5000)) == nouveautes.LONGUEUR_MAX


class TestResumesLivres:
    """Les résumés du dépôt : nommés par version, courts (ils pré-remplissent le
    message d'une annonce, 1000 caractères au plus, avec une ligne d'en-tête)."""

    def test_forme(self):
        fichiers = [f for f in nouveautes.DOSSIER_LIVRE.glob('*.md') if f.name != 'README.md']
        assert fichiers, 'aucun résumé livré'
        for f in fichiers:
            assert re.fullmatch(r'\d+\.\d+\.\d+\.md', f.name), f.name
            texte = f.read_text().strip()
            assert texte, f.name
            assert len(texte) <= nouveautes.LONGUEUR_MAX, f'{f.name} : {len(texte)} caractères'
            assert not re.search(r'#\d{2,}', texte), f'{f.name} : pas de numéro d\'issue'


@pytest.mark.django_db
class TestEndpoints:
    def test_connexion_requise(self, api_client, dossier):
        assert api_client.get(URL).status_code == 401
        assert api_client.post(URL_VUES).status_code == 401

    def test_liste_et_a_voir_une_fois_par_version(self, api_client, dossier):
        compte = RoleFactory()
        api_client.force_authenticate(user=compte)
        corps = api_client.get(URL).json()
        assert corps['version_en_service'] == '1.0.7'
        assert corps['a_voir'] is True
        assert [v['version'] for v in corps['versions']] == ['1.0.7', '1.0.5']

        assert api_client.post(URL_VUES).status_code == 204
        assert Role.objects.get(pk=compte.pk).nouveautes_vues == '1.0.7'
        assert api_client.get(URL).json()['a_voir'] is False

    def test_nouvelle_version_a_voir_de_nouveau(self, api_client, dossier, monkeypatch):
        compte = RoleFactory(nouveautes_vues='1.0.7')
        api_client.force_authenticate(user=compte)
        assert api_client.get(URL).json()['a_voir'] is False
        monkeypatch.setattr(nouveautes, '__version__', '1.0.8')
        assert api_client.get(URL).json()['a_voir'] is True


@pytest.mark.django_db
class TestVersionDisponible:
    """Le résumé de la version disponible vient de l'API de suivi, par le
    heartbeat qui l'écrit dans update_available.json."""

    @pytest.fixture
    def annonce(self, tmp_path, monkeypatch):
        fichier = tmp_path / 'update_available.json'
        monkeypatch.setattr(api_views, 'UPDATE_AVAILABLE_FILE', fichier)
        monkeypatch.setattr(api_views, '__version__', '1.0.5')

        def ecrire(**valeurs):
            fichier.write_text(json.dumps({'update_available': True, 'current_version': '1.0.5', **valeurs}))
        return ecrire

    def test_resume_de_la_version_disponible(self, api_client, annonce):
        annonce(latest_version='1.1.0', latest_summary='- Nouveau tableau de bord\n')
        api_client.force_authenticate(user=SuperAdminFactory())
        corps = api_client.get('/api/system/version/').json()
        assert corps['latest_summary'] == '- Nouveau tableau de bord'
        assert corps['latest_release_url'] == 'https://github.com/RNF-SI/Cicada/releases/tag/v1.1.0'

    def test_rien_quand_a_jour_ou_suivi_ancien(self, api_client, annonce):
        api_client.force_authenticate(user=SuperAdminFactory())
        annonce(latest_version='1.0.5', latest_summary='- déjà installée')
        corps = api_client.get('/api/system/version/').json()
        assert corps['latest_summary'] is None and corps['latest_release_url'] is None
        annonce(latest_version='1.1.0')  # API de suivi d'avant #974
        corps = api_client.get('/api/system/version/').json()
        assert corps['latest_summary'] is None
        assert corps['latest_release_url'] == 'https://github.com/RNF-SI/Cicada/releases/tag/v1.1.0'
