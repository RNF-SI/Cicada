"""
État, pression, réponse : une seule règle pour nommer un indicateur.

Un indicateur créé à l'écran n'a pas de type : sa place le qualifie (sous un
niveau d'exigence, indicateur d'état ; sous un résultat attendu, indicateur de
pression). Un indicateur de réponse porte toujours le sien et se range sous le
même parent que son action. Lire le seul type faisait donc d'un indicateur
d'état un indicateur « sans sorte » ; lire la seule place faisait d'un
indicateur de réponse un indicateur d'état.
"""
import pytest
from rest_framework.test import APIClient

from apps.plans.bilan_filtres import type_indicateur
from apps.plans.models_indicateurs import (
    libelle_sorte_indicateur, sorte_indicateur,
)
from apps.search.models import ContenuIndexe
from apps.search.serializers_fiche import IndicateurPublicSerializer
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, IndicateurFactory,
    IndicateurPressionFactory, MetriqueFactory, NiveauExigenceFactory,
    NomenclatureTypeIndicateurFactory, ObjectifLongTermeFactory,
    ObjectifOperationnelFactory, OperationFactory, PressionFactory,
    ResultatAttenduFactory,
)
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def trois_sortes():
    """Un plan dont une action vise un indicateur d'état et un de pression
    (créés à l'écran, donc sans type) et porte un indicateur de réponse."""
    plan = PlanGestionFactory(nom='Plan trois sortes')
    enjeu = EnjeuFactory(id_pg=plan)
    ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=enjeu))
    pression = PressionFactory(
        id_facteur_influence=FacteurInfluenceFactory(id_enjeu=enjeu))
    ra = ResultatAttenduFactory(
        id_oo=ObjectifOperationnelFactory(pressions=[pression]))
    reponse_type = NomenclatureTypeIndicateurFactory(
        mnemonique='REPONSE', cd_nomenclature='REPONSE', label='Réponse')

    etat = IndicateurFactory(
        id_ne=ne, type_indicateur=None, nom_indicateur='Recouvrement des herbiers')
    de_pression = IndicateurPressionFactory(
        id_resultat_attendu=ra, type_indicateur=None,
        nom_indicateur='Fréquentation des berges')
    # Rangé sous le niveau d'exigence de l'action, comme à sa création.
    reponse = IndicateurFactory(
        id_ne=ne, type_indicateur=reponse_type,
        nom_indicateur='Linéaire de berge restauré')
    action = OperationFactory(libelle='Restaurer les berges', metriques=[
        MetriqueFactory(id_indicateur=etat),
        MetriqueFactory(id_indicateur=de_pression),
        MetriqueFactory(id_indicateur=reponse),
    ])
    return {
        'plan': plan, 'etat': etat, 'pression': de_pression,
        'reponse': reponse, 'action': action,
    }


class TestSorteIndicateur:

    def test_sans_type_la_place_qualifie(self, trois_sortes):
        assert sorte_indicateur(trois_sortes['etat']) == 'ETAT'
        assert sorte_indicateur(trois_sortes['pression']) == 'PRESSION'
        assert libelle_sorte_indicateur(trois_sortes['etat']) == 'État'
        assert libelle_sorte_indicateur(trois_sortes['pression']) == 'Pression'

    def test_un_indicateur_de_reponse_nest_pas_un_indicateur_detat(self, trois_sortes):
        """Il est rangé sous un niveau d'exigence : son type prime sur sa place."""
        reponse = trois_sortes['reponse']
        assert reponse.id_ne_id is not None
        assert sorte_indicateur(reponse) == 'REPONSE'
        assert libelle_sorte_indicateur(reponse) == 'Réponse'

    def test_le_bilan_suit_la_meme_regle(self, trois_sortes):
        for cle in ('etat', 'pression', 'reponse'):
            assert type_indicateur(trois_sortes[cle]) == sorte_indicateur(trois_sortes[cle])


class TestSorteALEcran:

    @pytest.fixture
    def client(self):
        client = APIClient()
        client.force_authenticate(user=SuperAdminFactory())
        return client

    def test_la_fiche_daction_recoit_la_sorte_de_chaque_indicateur(self, client, trois_sortes):
        """Sans elle, l'en-tête de la fiche annonçait « Indicateurs de pression »
        pour un indicateur d'état créé à l'écran."""
        reponse = client.get(
            f"/api/plans/operations/{trois_sortes['action'].pk}/")

        assert reponse.status_code == 200
        sortes = {
            m['indicateur_id']: m['indicateur_type'] for m in reponse.data['metriques']
        }
        assert sortes == {
            trois_sortes['etat'].pk: 'ETAT',
            trois_sortes['pression'].pk: 'PRESSION',
            trois_sortes['reponse'].pk: 'REPONSE',
        }

    def test_levaluation_globale_nomme_lindicateur(self, client, trois_sortes):
        reponse = client.get(
            f"/api/plans/indicateurs/{trois_sortes['etat'].pk}/global/")

        assert reponse.status_code == 200
        assert reponse.data['type_indicateur'] == 'ETAT'
        assert reponse.data['type_indicateur_label'] == 'État'


class TestSorteDansLExploration:

    def test_le_filtre_par_sorte_trouve_les_indicateurs_sans_type(self, trois_sortes):
        """« Indicateur d'état » ne trouvait que les indicateurs au type saisi :
        aucun de ceux créés à l'écran."""
        plan = trois_sortes['plan']
        plan.statut = 'valide'
        plan.save()

        index = dict(
            ContenuIndexe.objects
            .filter(id_pg=plan, type_contenu=ContenuIndexe.TYPE_INDICATEUR)
            .values_list('id_objet', 'sous_type')
        )
        assert index == {
            trois_sortes['etat'].pk: 'ETAT',
            trois_sortes['pression'].pk: 'PRESSION',
            trois_sortes['reponse'].pk: 'REPONSE',
        }
        libelles = set(
            ContenuIndexe.objects
            .filter(id_pg=plan, type_contenu=ContenuIndexe.TYPE_INDICATEUR)
            .values_list('sous_type_libelle', flat=True)
        )
        assert libelles == {'État', 'Pression', 'Réponse'}

    def test_la_fiche_publique_nomme_les_trois_sortes(self, trois_sortes):
        """Sous un même niveau d'exigence, l'indicateur d'état et l'indicateur
        de réponse portent chacun leur mention."""
        mention = IndicateurPublicSerializer().get_type_indicateur

        assert mention(trois_sortes['etat']) == 'État'
        assert mention(trois_sortes['pression']) == 'Pression'
        assert mention(trois_sortes['reponse']) == 'Réponse'
