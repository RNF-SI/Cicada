"""
#923 — une demande d'adhésion (ou une confirmation) sans réponse ne fait plus
perdre ses jetons à l'instance.

- Les jetons sont gardés **avant** l'appel, en état `envoi_incertain`.
- Refus explicite du suivi : rien n'est gardé, l'état d'avant revient.
- Pas de réponse : l'état incertain est gardé ; la relecture le lève par les
  empreintes que renvoie `GET /instances/adhesion-hub/` (demande trouvée →
  `en_attente` ; 404 ou empreintes différentes → jetons effacés).
- Confirmation sans réponse : l'état est relu aussitôt.
- Un code de confirmation collé dans un champ de jeton est refusé.
"""
from datetime import timedelta
from unittest.mock import patch

import pytest
import requests
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import SiteConfiguration
from apps.search import raccordement as rac
from apps.search.models import RaccordementHub
from apps.search.tasks import actualiser_adhesion_hub
from tests.apps.search.test_raccordement import (
    CODE, CONTACT, URL_CONFIRMATION, URL_RACCORDEMENT, adhesion_code_envoye, reponse, suivi_qui_accepte,
)
from tests.apps.search.test_raccordement import configuration_vierge  # noqa: F401 (fixture automatique)
from tests.factories import SuperAdminFactory

pytestmark = pytest.mark.django_db

URL_ADHESION = URL_RACCORDEMENT + 'adhesion/'
URL_CONFIGURATION = URL_RACCORDEMENT + 'configuration/'
S = RaccordementHub


@pytest.fixture
def admin_client():
    client = APIClient()
    client.force_authenticate(user=SuperAdminFactory())
    return client


@pytest.fixture
def partage(db):
    return SiteConfiguration.objects.create(federation_partage=True)


def _demander(admin_client, **poster):
    with patch('apps.search.raccordement.requests.post', **poster):
        return admin_client.post(URL_ADHESION, CONTACT, format='json')


def _incertaine(demandee_le=None):
    ligne = RaccordementHub.objects.create(
        jeton_depot_chiffre=rac.chiffrer('depot-gardé'),
        jeton_lecture_chiffre=rac.chiffrer('lecture-gardé'),
        adhesion_statut=S.STATUT_ENVOI_INCERTAIN, adhesion_instance_id='cen-aura',
        adhesion_demandee_le=demandee_le or timezone.now(),
        adhesion_contact_email='camille@cen.example',
    )
    return ligne


def _lu(statut='en_attente', depot='depot-gardé', lecture='lecture-gardé', **extra):
    corps = {'statut': statut, 'instance_id': 'cen-aura', 'motif_refus': '', 'hub_url': '',
             'demandee_le': timezone.now().isoformat(), **extra}
    if depot is not None:
        corps['empreinte_depot'] = rac.empreinte(depot)
        corps['empreinte_lecture'] = rac.empreinte(lecture)
    return reponse(200, corps)


class TestDemandeSansReponse:
    def test_delai_depasse_jetons_gardes(self, admin_client):
        rep = _demander(admin_client, side_effect=requests.ReadTimeout('lent'))
        assert rep.status_code == 200, rep.content
        assert rep.json()['adhesion']['statut'] == 'envoi_incertain'
        ligne = RaccordementHub.objects.get()
        assert rac.dechiffrer(ligne.jeton_depot_chiffre)
        assert rac.dechiffrer(ligne.jeton_lecture_chiffre)
        assert ligne.adhesion_demandee_le is not None
        # Des jetons d'une demande non confirmée ne raccordent rien.
        assert rep.json()['configuration']['source_jetons'] is None
        assert rep.json()['configuration']['identifiant_verrouille'] is True

    def test_erreur_du_suivi_traitee_comme_sans_reponse(self, admin_client):
        rep = _demander(admin_client, return_value=reponse(502, {}))
        assert rep.json()['adhesion']['statut'] == 'envoi_incertain'

    def test_connexion_impossible_rien_n_est_garde(self, admin_client):
        rep = _demander(admin_client, side_effect=requests.ConnectTimeout('rien'))
        assert rep.status_code == 400 and rep.json()['erreur'] == 'suivi_indisponible'
        assert not RaccordementHub.objects.filter(adhesion_statut=S.STATUT_ENVOI_INCERTAIN).exists()
        assert not RaccordementHub.objects.exclude(jeton_depot_chiffre='').exists()

    def test_connexion_refusee_rien_n_est_garde(self, admin_client):
        from urllib3.exceptions import MaxRetryError, NewConnectionError

        refus = requests.ConnectionError(
            MaxRetryError(None, '/instances/adhesion-hub/', NewConnectionError(None, 'refusée')))
        rep = _demander(admin_client, side_effect=refus)
        assert rep.json()['erreur'] == 'suivi_indisponible'
        assert not RaccordementHub.objects.exclude(jeton_depot_chiffre='').exists()

    def test_coupure_en_cours_d_echange_jetons_gardes(self, admin_client):
        rep = _demander(admin_client, side_effect=requests.ConnectionError('Connection aborted.'))
        assert rep.json()['adhesion']['statut'] == 'envoi_incertain'

    def test_refus_explicite_rien_n_est_garde(self, admin_client):
        ligne = RaccordementHub.objects.create(adhesion_statut=S.STATUT_REFUSEE,
                                               adhesion_motif='Inconnu')
        rep = _demander(admin_client, return_value=reponse(409, {'erreur': 'identifiant_pris'}))
        assert rep.status_code == 409 and rep.json()['erreur'] == 'identifiant_pris'
        ligne.refresh_from_db()
        assert ligne.adhesion_statut == S.STATUT_REFUSEE and ligne.adhesion_motif == 'Inconnu'
        assert ligne.jeton_depot_chiffre == '' and ligne.jeton_lecture_chiffre == ''

    def test_reponse_favorable_comme_avant(self, admin_client):
        poster, _ = suivi_qui_accepte()
        rep = _demander(admin_client, side_effect=poster)
        assert rep.json()['adhesion']['statut'] == 'en_attente'


class TestRelecture:
    def test_demande_trouvee(self, admin_client):
        _incertaine()
        with patch('apps.search.raccordement.requests.get', return_value=_lu()):
            corps = admin_client.get(URL_RACCORDEMENT).json()
        assert corps['adhesion']['statut'] == 'en_attente'
        assert corps['adhesion']['erreur_suivi'] is None
        ligne = RaccordementHub.objects.get()
        assert rac.dechiffrer(ligne.jeton_depot_chiffre) == 'depot-gardé'

    def test_code_deja_envoye(self, admin_client):
        _incertaine()
        with patch('apps.search.raccordement.requests.get', return_value=_lu('code_envoye')):
            corps = admin_client.get(URL_RACCORDEMENT).json()
        assert corps['adhesion']['statut'] == 'code_envoye'

    def test_demande_jamais_arrivee(self, admin_client):
        _incertaine()
        with patch('apps.search.raccordement.requests.get', return_value=reponse(404, {})):
            corps = admin_client.get(URL_RACCORDEMENT).json()
        assert corps['adhesion']['statut'] == ''
        assert corps['adhesion']['erreur_suivi'] == 'demande_non_recue'
        assert corps['adhesion']['possible'] is True
        ligne = RaccordementHub.objects.get()
        assert ligne.jeton_depot_chiffre == '' and ligne.jeton_lecture_chiffre == ''

    def test_empreintes_differentes(self, admin_client):
        _incertaine()
        with patch('apps.search.raccordement.requests.get',
                   return_value=_lu(depot='autre', lecture='autre-lecture')):
            corps = admin_client.get(URL_RACCORDEMENT).json()
        assert corps['adhesion']['statut'] == ''
        assert corps['adhesion']['erreur_suivi'] == 'demande_non_recue'
        assert RaccordementHub.objects.get().jeton_depot_chiffre == ''

    def test_suivi_sans_empreintes_reconnu_a_la_date(self, admin_client):
        """API de suivi pas encore mise à jour : la demande est la nôtre si
        elle est plus récente que notre envoi."""
        _incertaine()
        with patch('apps.search.raccordement.requests.get', return_value=_lu(depot=None)):
            assert admin_client.get(URL_RACCORDEMENT).json()['adhesion']['statut'] == 'en_attente'

    def test_suivi_sans_empreintes_demande_plus_ancienne(self, admin_client):
        _incertaine()
        ancienne = (timezone.now() - timedelta(days=3)).isoformat()
        with patch('apps.search.raccordement.requests.get',
                   return_value=_lu(depot=None, demandee_le=ancienne)):
            corps = admin_client.get(URL_RACCORDEMENT).json()
        assert corps['adhesion']['statut'] == ''

    def test_suivi_toujours_injoignable_l_etat_reste_incertain(self, admin_client):
        _incertaine()
        with patch('apps.search.raccordement.requests.get', side_effect=requests.ReadTimeout('lent')):
            corps = admin_client.get(URL_RACCORDEMENT).json()
        assert corps['adhesion']['statut'] == 'envoi_incertain'
        assert corps['adhesion']['erreur_suivi'] == 'suivi_indisponible'
        assert RaccordementHub.objects.get().jeton_depot_chiffre != ''

    def test_la_tache_leve_le_doute(self):
        _incertaine()
        with patch('apps.search.raccordement.requests.get', return_value=_lu()):
            assert actualiser_adhesion_hub() == 'en_attente'

    def test_une_nouvelle_demande_reste_possible(self, admin_client):
        _incertaine()
        with patch('apps.search.raccordement.requests.get', side_effect=requests.ReadTimeout('lent')):
            assert admin_client.get(URL_RACCORDEMENT).json()['adhesion']['possible'] is True


class TestConfirmationSansReponse:
    def test_code_accepte_malgre_le_delai(self, admin_client, partage):
        adhesion_code_envoye()
        with patch('apps.search.raccordement.requests.post', side_effect=requests.ReadTimeout('lent')), \
                patch('apps.search.raccordement.requests.get',
                      return_value=_lu('acceptee', depot=None, hub_url='https://hub.rnf')), \
                patch('apps.search.raccordement.partage_accorde'):
            rep = admin_client.post(URL_CONFIRMATION, {'code': CODE}, format='json')
        assert rep.status_code == 200, rep.content
        assert rep.json()['adhesion']['statut'] == 'acceptee'

    def test_sans_nouvelles_la_page_relit_sans_inviter_a_ressaisir(self, admin_client):
        adhesion_code_envoye()
        with patch('apps.search.raccordement.requests.post', side_effect=requests.ReadTimeout('lent')), \
                patch('apps.search.raccordement.requests.get', return_value=_lu('code_envoye', depot=None)):
            rep = admin_client.post(URL_CONFIRMATION, {'code': CODE}, format='json')
        assert rep.status_code == 504
        assert rep.json()['erreur'] == 'reponse_non_recue'


class TestCodeAuMauvaisEndroit:
    @pytest.mark.parametrize('valeur', [CODE, 'k7fm29qa', 'K7FM 29QA'])
    def test_un_code_n_est_pas_un_jeton(self, admin_client, valeur):
        rep = admin_client.patch(URL_CONFIGURATION, {'jeton_depot': valeur}, format='json')
        assert rep.status_code == 400
        assert rep.json()['erreur'] == 'code_au_mauvais_endroit'
        assert not RaccordementHub.objects.filter(jetons_saisis=True).exists()


class TestConfirmationProxy:
    def test_502_d_un_proxy_relit_l_etat(self, admin_client):
        adhesion_code_envoye()
        with patch('apps.search.raccordement.requests.post', return_value=reponse(502, None)), \
                patch('apps.search.raccordement.requests.get', return_value=_lu('code_envoye', depot=None)):
            rep = admin_client.post(URL_CONFIRMATION, {'code': CODE}, format='json')
        assert rep.json()['erreur'] == 'reponse_non_recue'
