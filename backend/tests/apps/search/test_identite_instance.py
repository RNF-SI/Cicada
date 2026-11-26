"""
Identité de l'instance saisie dans l'interface.

Une instance installée sans la case « exploration fédérée » n'a ni identifiant
ni nom dans son `.env` : elle se dit `local` et ne pouvait rejoindre le hub
qu'en éditant ce fichier sur le serveur. L'identité se saisit désormais dans
*Administration › Paramètres* ; ces tests vérifient qu'elle est alors prise en
compte **partout** — index, provenance, référence publique des plans, demande
d'adhésion — et que le `.env` garde la main quand il est renseigné.
"""

import json
from unittest.mock import MagicMock, patch

import pytest
from rest_framework.test import APIClient

from apps.search import identite
from apps.search import raccordement as rac
from apps.search.indexing import index_plan
from apps.search.models import ContenuIndexe, RaccordementHub
from apps.search.serializers import identite_locale
from tests.factories import (
    EnjeuFactory, PlanGestionFactory, SiteFactory, SuperAdminFactory, UserFactory,
)

URL_IDENTITE = '/api/federation/raccordement/identite/'
URL_RACCORDEMENT = '/api/federation/raccordement/'
JETON_SUIVI = '123e4567-e89b-12d3-a456-426614174000'
FCEN = {
    'instance_id': 'fcen',
    'instance_libelle': "Fédération des Conservatoires d'espaces naturels",
    'url_publique': 'https://cicada.fcen.example/',
}
CONTACT = {'contact_nom': 'Camille Martin', 'contact_email': 'camille@cen.example'}


@pytest.fixture(autouse=True)
def instance_sans_identite(db, settings, monkeypatch):
    """L'instance telle que l'installeur la laisse sans la case « fédération »."""
    settings.CICADA_INSTANCE_ID = 'local'
    settings.CICADA_INSTANCE_LABEL = ''
    settings.CICADA_PUBLIC_URL = ''
    settings.CICADA_HUB_URL = ''
    settings.CICADA_HUB_PUSH_TOKEN = ''
    settings.CICADA_HUB_READ_TOKEN = ''
    settings.CICADA_EXPLORATION_SOURCE = 'local'
    monkeypatch.setenv('CICADA_TRACKING_TOKEN', JETON_SUIVI)
    monkeypatch.setenv('TRACKING_API_URL', 'http://suivi/api')


@pytest.fixture
def admin_client():
    client = APIClient()
    client.force_authenticate(user=SuperAdminFactory())
    return client


def reponse(status_code=200, corps=None):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = corps if corps is not None else {}
    r.content = json.dumps(corps or {}).encode()
    return r


def plan_indexe():
    site = SiteFactory()
    plan = PlanGestionFactory(statut='valide', sites=[site])
    EnjeuFactory(id_pg=plan, libelle='Roselière')
    index_plan(plan)
    return plan


class TestLecture:
    def test_sans_rien_l_instance_se_dit_local(self):
        moi = identite.actuelle()
        assert moi.instance_id == 'local'
        assert moi.libelle == '' and moi.url_publique == ''
        assert moi.origines == {'instance_id': None, 'instance_libelle': None, 'url_publique': None}
        assert identite.valide() is False

    def test_la_saisie_est_lue(self):
        RaccordementHub(instance_id='fcen', instance_libelle='FCEN',
                        url_publique='https://cicada.fcen.example').save()
        moi = identite.actuelle(frais=True)
        assert (moi.instance_id, moi.libelle, moi.url_publique) == (
            'fcen', 'FCEN', 'https://cicada.fcen.example')
        assert set(moi.origines.values()) == {'base'}
        assert identite.valide() is True

    def test_l_environnement_prime_champ_par_champ(self, settings):
        RaccordementHub(instance_id='fcen', instance_libelle='FCEN',
                        url_publique='https://base.example').save()
        settings.CICADA_INSTANCE_ID = 'cen-aura'
        moi = identite.actuelle(frais=True)
        assert moi.instance_id == 'cen-aura'
        assert moi.libelle == 'FCEN'
        assert moi.origines == {
            'instance_id': 'environnement', 'instance_libelle': 'base', 'url_publique': 'base',
        }

    def test_environnement_complet_aucune_requete(self, settings, django_assert_num_queries):
        settings.CICADA_INSTANCE_ID = 'cen-aura'
        settings.CICADA_INSTANCE_LABEL = 'CEN'
        settings.CICADA_PUBLIC_URL = 'https://cen.example'
        with django_assert_num_queries(0):
            assert identite.actuelle(frais=True).instance_id == 'cen-aura'

    def test_la_valeur_est_gardee_entre_deux_lectures(self, django_assert_num_queries):
        identite.actuelle()
        with django_assert_num_queries(0):
            for _ in range(20):
                identite.actuelle()
        with django_assert_num_queries(1):
            identite.actuelle(frais=True)


class TestSaisie:
    def test_reservee_au_super_admin(self):
        assert APIClient().patch(URL_IDENTITE, FCEN, format='json').status_code == 401
        client = APIClient()
        client.force_authenticate(user=UserFactory())
        assert client.patch(URL_IDENTITE, FCEN, format='json').status_code == 403
        assert RaccordementHub.objects.count() == 0

    def test_saisie_puis_etat(self, admin_client):
        avant = admin_client.get(URL_RACCORDEMENT).json()
        assert avant['configuration']['identite_valide'] is False
        assert avant['diagnostic']['cle'] == 'identite_manquante'
        assert avant['adhesion']['possible'] is False

        r = admin_client.patch(URL_IDENTITE, FCEN, format='json')
        assert r.status_code == 200, r.content
        configuration = r.json()['configuration']
        assert configuration['instance_id'] == 'fcen'
        assert configuration['instance_libelle'] == FCEN['instance_libelle']
        # La barre finale est retirée : l'adresse sert de préfixe à des chemins.
        assert configuration['url_publique'] == 'https://cicada.fcen.example'
        assert configuration['identite_valide'] is True
        assert configuration['identifiant_verrouille'] is False
        assert configuration['origines']['instance_id'] == 'base'
        assert r.json()['diagnostic']['cle'] != 'identite_manquante'
        assert r.json()['adhesion']['possible'] is True

    @pytest.mark.parametrize('identifiant', ['local', '', 'CEN AURA', 'été', 'a' * 51, '-cen', None, 12])
    def test_identifiant_refuse(self, admin_client, identifiant):
        r = admin_client.patch(URL_IDENTITE, {**FCEN, 'instance_id': identifiant}, format='json')
        assert r.status_code == 400
        assert r.json()['erreur'] == 'identite_invalide'
        assert RaccordementHub.objects.count() == 0

    @pytest.mark.parametrize('champ,valeur', [
        ('instance_libelle', '   '), ('instance_libelle', 'x' * 201), ('instance_libelle', None),
        ('url_publique', 'cicada.fcen.example'), ('url_publique', 'ftp://cicada.fcen.example'),
        ('url_publique', 'javascript:alert(1)'),
    ])
    def test_nom_ou_adresse_refuses(self, admin_client, champ, valeur):
        r = admin_client.patch(URL_IDENTITE, {**FCEN, champ: valeur}, format='json')
        assert r.status_code == 400
        assert r.json()['erreur'] == 'identite_invalide'
        # Rien n'est enregistré à moitié.
        assert RaccordementHub.objects.count() == 0

    def test_adresse_publique_facultative(self, admin_client):
        r = admin_client.patch(URL_IDENTITE, {**FCEN, 'url_publique': ''}, format='json')
        assert r.status_code == 200
        assert r.json()['configuration']['url_publique'] == ''
        assert r.json()['configuration']['identite_valide'] is True

    def test_valeur_de_l_environnement_non_modifiable(self, admin_client, settings):
        settings.CICADA_INSTANCE_ID = 'cen-aura'
        r = admin_client.patch(URL_IDENTITE, FCEN, format='json')
        assert r.status_code == 409
        assert r.json()['erreur'] == 'valeur_environnement'
        # Les autres champs restent saisissables.
        r = admin_client.patch(URL_IDENTITE, {'instance_libelle': 'CEN AURA'}, format='json')
        assert r.status_code == 200
        assert r.json()['configuration']['instance_id'] == 'cen-aura'
        assert r.json()['configuration']['instance_libelle'] == 'CEN AURA'

    def test_ne_touche_pas_au_reste_du_raccordement(self, admin_client):
        ligne = RaccordementHub(hub_url='https://hub.example', exploration_source='hub',
                                jeton_depot_chiffre=rac.chiffrer('depot'), jetons_saisis=True)
        ligne.save()
        assert admin_client.patch(URL_IDENTITE, FCEN, format='json').status_code == 200
        ligne.refresh_from_db()
        assert ligne.hub_url == 'https://hub.example'
        assert ligne.exploration_source == 'hub'
        assert rac.dechiffrer(ligne.jeton_depot_chiffre) == 'depot'
        assert ligne.jetons_saisis is True


class TestIndex:
    def test_l_index_suit_l_identifiant_sans_etre_vide(self, admin_client):
        plan_indexe()
        lignes = ContenuIndexe.objects.count()
        assert lignes > 0
        assert set(ContenuIndexe.objects.values_list('instance_id', flat=True)) == {'local'}

        assert admin_client.patch(URL_IDENTITE, FCEN, format='json').status_code == 200
        assert ContenuIndexe.objects.count() == lignes
        assert set(ContenuIndexe.objects.values_list('instance_id', flat=True)) == {'fcen'}

    def test_les_documents_d_une_autre_instance_ne_bougent_pas(self, admin_client):
        plan = plan_indexe()
        modele = ContenuIndexe.objects.first()
        modele.pk = None
        modele.instance_id = 'rnf'
        modele.save()
        assert admin_client.patch(URL_IDENTITE, FCEN, format='json').status_code == 200
        assert ContenuIndexe.objects.filter(instance_id='rnf').count() == 1
        assert ContenuIndexe.objects.filter(instance_id='fcen', id_pg=plan).exists()
        assert not ContenuIndexe.objects.filter(instance_id='local').exists()

    def test_restes_d_une_identite_anterieure(self, admin_client):
        """Des lignes déjà sous le nouvel identifiant ne font pas échouer la saisie."""
        plan_indexe()
        lignes = ContenuIndexe.objects.count()
        for ligne in list(ContenuIndexe.objects.all()):
            ligne.pk = None
            ligne.instance_id = 'fcen'
            ligne.save()
        assert admin_client.patch(URL_IDENTITE, FCEN, format='json').status_code == 200
        assert ContenuIndexe.objects.count() == lignes
        assert set(ContenuIndexe.objects.values_list('instance_id', flat=True)) == {'fcen'}

    def test_un_plan_indexe_ensuite_porte_la_nouvelle_identite(self, admin_client):
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        plan_indexe()
        assert set(ContenuIndexe.objects.values_list('instance_id', flat=True)) == {'fcen'}

    def test_changer_le_nom_ne_touche_pas_a_l_index(self, admin_client):
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        plan_indexe()
        r = admin_client.patch(URL_IDENTITE, {'instance_libelle': 'FCEN'}, format='json')
        assert r.status_code == 200
        assert set(ContenuIndexe.objects.values_list('instance_id', flat=True)) == {'fcen'}


class TestPartout:
    """L'identité saisie est celle que voit le reste de l'application."""

    def test_provenance_locale(self, admin_client):
        assert identite_locale()['instance_libelle'] == 'local'
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        assert identite_locale() == {
            'instance_id': 'fcen',
            'instance_libelle': FCEN['instance_libelle'],
            'url_instance': 'https://cicada.fcen.example',
        }

    def test_reference_publique_des_plans(self, admin_client):
        plan = PlanGestionFactory(statut='valide')
        assert plan.reference == f'cicada:local:{plan.uuid_plan}'
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        assert plan.reference == f'cicada:fcen:{plan.uuid_plan}'

    def test_structures_de_l_exploration(self, admin_client):
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        plan_indexe()
        instances = admin_client.get('/api/exploration/instances/').json()['instances']
        assert [(i['instance_id'], i['libelle'], i['url_publique']) for i in instances] == [
            ('fcen', FCEN['instance_libelle'], 'https://cicada.fcen.example'),
        ]
        assert instances[0]['contenus'] == ContenuIndexe.objects.count() > 0

    def test_lien_d_une_autre_structure(self, admin_client):
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        plan = plan_indexe()
        assert admin_client.get(f'/api/exploration/plans/fcen:{plan.slug}/').status_code == 200
        r = admin_client.get(f'/api/exploration/plans/local:{plan.slug}/')
        assert r.status_code == 404 and r.json()['erreur'] == 'autre_structure'


class TestAdhesion:
    def test_refusee_sans_identite_le_message_ne_renvoie_plus_au_serveur(self, admin_client):
        r = admin_client.post(URL_RACCORDEMENT + 'adhesion/', CONTACT, format='json')
        assert r.status_code == 400
        assert r.json()['erreur'] == 'identite_manquante'
        assert '.env' not in r.json()['detail']
        assert 'rebuild_search_index' not in r.json()['detail']

    def test_la_demande_part_sous_l_identite_saisie(self, admin_client):
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        recu = {}

        def poster(url, headers=None, json=None, **_options):
            recu.update(url=url, corps=json)
            return reponse(201, {'statut': 'en_attente'})

        with patch('apps.search.raccordement.requests.post', side_effect=poster):
            r = admin_client.post(URL_RACCORDEMENT + 'adhesion/', CONTACT, format='json')
        assert r.status_code == 200, r.content
        assert recu['corps']['instance_id'] == 'fcen'
        assert recu['corps']['libelle'] == FCEN['instance_libelle']
        assert recu['corps']['url_publique'] == 'https://cicada.fcen.example'
        assert RaccordementHub.charger().adhesion_instance_id == 'fcen'
        assert r.json()['configuration']['identifiant_verrouille'] is True

    def test_identifiant_fige_une_fois_la_demande_partie(self, admin_client):
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        with patch('apps.search.raccordement.requests.post',
                   return_value=reponse(201, {'statut': 'en_attente'})):
            admin_client.post(URL_RACCORDEMENT + 'adhesion/', CONTACT, format='json')

        r = admin_client.patch(URL_IDENTITE, {'instance_id': 'fcen-2'}, format='json')
        assert r.status_code == 409
        assert r.json()['erreur'] == 'identite_verrouillee'
        assert identite.instance_id(frais=True) == 'fcen'
        # Le nom et l'adresse se corrigent toujours, et renvoyer le même
        # identifiant (le formulaire renvoie tout) n'est pas un changement.
        r = admin_client.patch(URL_IDENTITE, {**FCEN, 'instance_libelle': 'FCEN'}, format='json')
        assert r.status_code == 200
        assert r.json()['configuration']['instance_libelle'] == 'FCEN'

    def test_identifiant_deja_pris(self, admin_client):
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        refus = reponse(409, {'erreur': 'identifiant_pris', 'detail': 'Déjà utilisé.'})
        with patch('apps.search.raccordement.requests.post', return_value=refus):
            r = admin_client.post(URL_RACCORDEMENT + 'adhesion/', CONTACT, format='json')
        assert r.status_code == 409
        assert r.json()['erreur'] == 'identifiant_pris'
        # Rien n'est engagé : l'identifiant reste modifiable.
        ligne = RaccordementHub.charger()
        assert ligne.adhesion_statut == '' and ligne.jeton_depot_chiffre == ''
        r = admin_client.patch(URL_IDENTITE, {'instance_id': 'fcen-national'}, format='json')
        assert r.status_code == 200

    def test_refus_du_suivi_sans_cle(self, admin_client):
        """Un suivi plus ancien ne nomme pas son refus : message général, comme avant."""
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        with patch('apps.search.raccordement.requests.post',
                   return_value=reponse(409, {'detail': 'Refusé.'})):
            r = admin_client.post(URL_RACCORDEMENT + 'adhesion/', CONTACT, format='json')
        assert r.status_code == 409
        assert r.json()['erreur'] == 'erreur_inconnue'


class TestApresAcceptation:
    """
    Une instance installée sans l'exploration fédérée, puis qui change d'avis :
    son `.env` dit `local`. Une fois l'adhésion acceptée, elle doit publier
    sans attendre la nuit et voir l'exploration nationale — sans réglage de plus.
    """

    def _adhesion_code_envoye(self, admin_client):
        admin_client.patch(URL_IDENTITE, FCEN, format='json')
        with patch('apps.search.raccordement.requests.post',
                   return_value=reponse(201, {'statut': 'en_attente'})):
            admin_client.post(URL_RACCORDEMENT + 'adhesion/', CONTACT, format='json')
        ligne = RaccordementHub.charger()
        ligne.adhesion_statut = RaccordementHub.STATUT_CODE_ENVOYE
        ligne.save()

    def _confirmer(self, admin_client, django_capture_on_commit_callbacks):
        acceptee = reponse(200, {'statut': 'acceptee', 'hub_url': 'https://hub.rnf/'})
        with patch('apps.search.raccordement.requests.post', return_value=acceptee), \
                patch('apps.search.tasks.publier_apres_consentement.delay') as publication, \
                django_capture_on_commit_callbacks(execute=True):
            r = admin_client.post(URL_RACCORDEMENT + 'confirmation/', {'code': 'ABCD1234'}, format='json')
        assert r.status_code == 200, r.content
        return r.json(), publication

    def test_la_demande_d_adhesion_vaut_consentement(self, admin_client):
        from apps.core.models import SiteConfiguration
        self._adhesion_code_envoye(admin_client)
        assert SiteConfiguration.get_instance().federation_partage is True

    def test_acceptation_publie_sans_attendre_la_nuit(self, admin_client, django_capture_on_commit_callbacks):
        self._adhesion_code_envoye(admin_client)
        etat, publication = self._confirmer(admin_client, django_capture_on_commit_callbacks)
        assert etat['adhesion']['statut'] == 'acceptee'
        publication.assert_called_once()

    def test_l_exploration_reste_locale_jusqu_a_la_premiere_publication(
            self, admin_client, django_capture_on_commit_callbacks):
        """Le hub ne sert pas une instance qui n'a rien déposé : pas de relais avant."""
        from apps.search.relay import relais_actif
        self._adhesion_code_envoye(admin_client)
        etat, _ = self._confirmer(admin_client, django_capture_on_commit_callbacks)
        assert etat['configuration']['exploration_source'] == 'local'
        assert relais_actif() is False
        assert RaccordementHub.charger().relais_a_ouvrir is True

    def test_la_premiere_publication_ouvre_l_exploration_nationale(
            self, admin_client, django_capture_on_commit_callbacks):
        from apps.search.relay import relais_actif
        self._adhesion_code_envoye(admin_client)
        self._confirmer(admin_client, django_capture_on_commit_callbacks)
        assert rac.publication_reussie() is True
        ligne = RaccordementHub.charger()
        assert ligne.exploration_source == 'hub' and ligne.relais_a_ouvrir is False
        assert relais_actif() is True
        # Une seule fois : les publications suivantes ne touchent plus au réglage.
        assert rac.publication_reussie() is False

    def test_un_retour_au_local_choisi_a_la_main_est_respecte(
            self, admin_client, django_capture_on_commit_callbacks):
        self._adhesion_code_envoye(admin_client)
        self._confirmer(admin_client, django_capture_on_commit_callbacks)
        rac.publication_reussie()
        admin_client.patch(URL_RACCORDEMENT + 'configuration/', {'exploration_source': 'local'}, format='json')
        assert rac.publication_reussie() is False
        assert RaccordementHub.charger().exploration_source == 'local'

    def test_un_choix_fait_avant_la_premiere_publication_est_respecte(
            self, admin_client, django_capture_on_commit_callbacks):
        self._adhesion_code_envoye(admin_client)
        self._confirmer(admin_client, django_capture_on_commit_callbacks)
        admin_client.patch(URL_RACCORDEMENT + 'configuration/', {'exploration_source': 'local'}, format='json')
        assert rac.publication_reussie() is False
        assert RaccordementHub.charger().exploration_source == 'local'

    def test_acceptation_lue_aupres_du_suivi(self, admin_client, django_capture_on_commit_callbacks):
        """RNF accepte sans code (admin du suivi) : même suite qu'avec le code."""
        self._adhesion_code_envoye(admin_client)
        acceptee = reponse(200, {'statut': 'acceptee', 'hub_url': 'https://hub.rnf/'})
        with patch('apps.search.raccordement.requests.get', return_value=acceptee), \
                patch('apps.search.tasks.publier_apres_consentement.delay') as publication, \
                django_capture_on_commit_callbacks(execute=True):
            etat = admin_client.get(URL_RACCORDEMENT).json()
        assert etat['adhesion']['statut'] == 'acceptee'
        publication.assert_called_once()
        assert RaccordementHub.charger().relais_a_ouvrir is True
        # Relire l'état ne relance pas une publication à chaque affichage.
        with patch('apps.search.raccordement.requests.get', return_value=acceptee), \
                patch('apps.search.tasks.publier_apres_consentement.delay') as publication, \
                django_capture_on_commit_callbacks(execute=True):
            admin_client.get(URL_RACCORDEMENT)
        publication.assert_not_called()
