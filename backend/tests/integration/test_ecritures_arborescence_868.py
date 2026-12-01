"""#868 § 1 — Écritures de l'arborescence jamais exécutées : cas nominal relu
en base, plan validé refusé, cible d'un autre plan refusée."""
import pytest
from rest_framework.test import APIClient

from apps.plans.models import PlanGestion
from apps.plans.models_enjeux import CorFacteurEnjeu, CorOoPression, Responsabilite
from apps.plans.models_indicateurs import Indicateur, Metrique
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, IndicateurFactory, MetriqueFactory, NiveauExigenceFactory,
    ObjectifLongTermeFactory, ObjectifOperationnelFactory, PressionFactory,
)
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import RoleFactory, SiteFactory, SuperAdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    c = APIClient()
    c.force_authenticate(SuperAdminFactory())
    return c


def _arbre(statut='draft'):
    plan = PlanGestionFactory(statut=statut)
    enjeu = EnjeuFactory(id_pg=plan)
    facteur = FacteurInfluenceFactory(id_enjeu=enjeu)
    return plan, enjeu, facteur, PressionFactory(id_facteur_influence=facteur), PressionFactory(id_facteur_influence=facteur)


class TestRetraitDeProlongation:
    def test_nominal_relu_en_base(self, client):
        plan = PlanGestionFactory(statut='valide', annee_debut=2020, annee_fin=2030, annees_extension=2)
        reponse = client.post(f'/api/plans/plans/{plan.pk}/remove-extension/')
        assert reponse.status_code == 200, reponse.content[:200]
        assert PlanGestion.objects.get(pk=plan.pk).annees_extension == 0

    def test_plan_non_prolonge_refuse(self, client):
        plan = PlanGestionFactory(statut='valide', annees_extension=0)
        assert client.post(f'/api/plans/plans/{plan.pk}/remove-extension/').status_code == 400

    def test_reserve_a_qui_gere_le_plan(self):
        plan = PlanGestionFactory(statut='valide', annee_debut=2020, annee_fin=2030, annees_extension=2)
        autre = APIClient()
        autre.force_authenticate(RoleFactory())
        assert autre.post(f'/api/plans/plans/{plan.pk}/remove-extension/').status_code in (403, 404)
        assert PlanGestion.objects.get(pk=plan.pk).annees_extension == 2


class TestLierUnObjectifAUnePression:
    def test_nominal_relu_en_base(self, client):
        _plan, _e, _f, p1, p2 = _arbre()
        oo = ObjectifOperationnelFactory()
        CorOoPression.objects.create(id_oo=oo, id_pression=p1)
        reponse = client.post(f'/api/plans/objectifs-operationnels/{oo.pk}/link/', {'pression_id': p2.pk}, format='json')
        assert reponse.status_code in (200, 201), reponse.content[:200]
        assert CorOoPression.objects.filter(id_oo=oo, id_pression=p2).exists()

    def test_plan_valide_refuse(self, client):
        _plan, _e, _f, p1, p2 = _arbre(statut='valide')
        oo = ObjectifOperationnelFactory()
        CorOoPression.objects.create(id_oo=oo, id_pression=p1)
        reponse = client.post(f'/api/plans/objectifs-operationnels/{oo.pk}/link/', {'pression_id': p2.pk}, format='json')
        assert reponse.status_code == 403, reponse.content[:200]
        assert not CorOoPression.objects.filter(id_oo=oo, id_pression=p2).exists()

    def test_pression_d_un_autre_plan_refusee(self, client):
        _plan, _e, _f, p1, _p2 = _arbre()
        *_, ailleurs, _ = _arbre()
        oo = ObjectifOperationnelFactory()
        CorOoPression.objects.create(id_oo=oo, id_pression=p1)
        reponse = client.post(f'/api/plans/objectifs-operationnels/{oo.pk}/link/', {'pression_id': ailleurs.pk}, format='json')
        assert reponse.status_code == 400, reponse.content[:200]
        assert not CorOoPression.objects.filter(id_oo=oo, id_pression=ailleurs).exists()


class TestLierUnFacteurAUnEnjeu:
    def test_nominal_relu_en_base(self, client):
        plan, _enjeu, facteur, *_ = _arbre()
        autre_enjeu = EnjeuFactory(id_pg=plan)
        reponse = client.post(f'/api/plans/facteurs-influence/{facteur.pk}/link/',
                              {'enjeu_id': autre_enjeu.pk}, format='json')
        assert reponse.status_code in (200, 201), reponse.content[:200]
        assert CorFacteurEnjeu.objects.filter(id_facteur_influence=facteur, id_enjeu=autre_enjeu).exists()

    def test_enjeu_d_un_autre_plan_refuse(self, client):
        _plan, _enjeu, facteur, *_ = _arbre()
        ailleurs = EnjeuFactory(id_pg=PlanGestionFactory(statut='draft'))
        reponse = client.post(f'/api/plans/facteurs-influence/{facteur.pk}/link/', {'enjeu_id': ailleurs.pk}, format='json')
        assert reponse.status_code == 400, reponse.content[:200]

    def test_plan_valide_refuse(self, client):
        plan, _enjeu, facteur, *_ = _arbre(statut='valide')
        autre_enjeu = EnjeuFactory(id_pg=plan)
        reponse = client.post(f'/api/plans/facteurs-influence/{facteur.pk}/link/', {'enjeu_id': autre_enjeu.pk}, format='json')
        assert reponse.status_code == 403, reponse.content[:200]


class TestDupliquerUnIndicateur:
    def _source(self, statut='draft'):
        plan = PlanGestionFactory(statut=statut)
        olt = ObjectifLongTermeFactory(id_enjeu=EnjeuFactory(id_pg=plan))
        ne1, ne2 = NiveauExigenceFactory(id_olt=olt), NiveauExigenceFactory(id_olt=olt)
        source = IndicateurFactory(id_ne=ne1, id_resultat_attendu=None, nom_indicateur='Hauteur d\'eau')
        MetriqueFactory(id_indicateur=source, nom_metrique='Cote')
        return source, ne2

    def test_nominal_relu_en_base(self, client):
        source, cible = self._source()
        reponse = client.post(f'/api/plans/indicateurs/{source.pk}/duplicate/', {'ne_ids': [cible.pk]}, format='json')
        assert reponse.status_code in (200, 201), reponse.content[:200]
        copie = Indicateur.objects.get(id_ne=cible)
        assert copie.pk != source.pk and 'Hauteur d\'eau' in copie.nom_indicateur
        assert list(Metrique.objects.filter(id_indicateur=copie).values_list('nom_metrique', flat=True)) == ['Cote']

    def test_cible_d_un_plan_valide_refusee(self, client):
        source, _ = self._source()
        _s, cible_validee = self._source(statut='valide')
        reponse = client.post(f'/api/plans/indicateurs/{source.pk}/duplicate/', {'ne_ids': [cible_validee.pk]}, format='json')
        assert reponse.status_code in (400, 403), reponse.content[:200]
        assert not Indicateur.objects.filter(id_ne=cible_validee).exclude(pk=_s.pk).exists()

    def test_sans_cible_refuse(self, client):
        source, _ = self._source()
        assert client.post(f'/api/plans/indicateurs/{source.pk}/duplicate/', {}, format='json').status_code == 400


def _nomenclature(type_mnemonique):
    from apps.core.models import TypeNomenclature
    from tests.factories.core import NomenclatureFactory
    type_, _ = TypeNomenclature.objects.get_or_create(mnemonique=type_mnemonique, defaults={'label': type_mnemonique})
    return NomenclatureFactory(id_type=type_)


class TestResponsabilitesDeSite:
    def _donnees(self, site):
        return {'id_site': site.pk, 'description': 'Tourbière',
                'id_type_responsabilite': _nomenclature('TYPE_RESPONSABILITE').pk,
                'id_niveau_responsabilite': _nomenclature('NIVEAU_RESPONSABILITE').pk,
                'taxons_data': [{'cd_nom': 60577, 'nom_complet': 'Canis lupus'}],
                'habitats_data': [{'cd_hab': '7110', 'lb_hab_fr': 'Tourbières hautes actives'}]}

    def test_creation_et_modification_relues_en_base(self, client):
        site = SiteFactory()
        reponse = client.post('/api/plans/responsabilites/', self._donnees(site), format='json')
        assert reponse.status_code == 201, reponse.content[:300]
        resp = Responsabilite.objects.get(id_site=site)
        assert list(resp.taxons.values_list('cd_nom', flat=True)) == [60577]
        assert list(resp.habitats.values_list('cd_hab', flat=True)) == ['7110']
        reponse = client.patch(f'/api/plans/responsabilites/{resp.pk}/', {
            'description': 'Tourbière haute', 'taxons_data': [], 'habitats_data': [
                {'cd_hab': '7110', 'lb_hab_fr': 'Tourbières hautes actives'}]}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        resp.refresh_from_db()
        assert resp.description == 'Tourbière haute' and not resp.taxons.exists()
        assert resp.habitats.count() == 1

    def test_qui_ne_gere_pas_le_site_est_refuse(self):
        site = SiteFactory()
        autre = APIClient()
        autre.force_authenticate(RoleFactory())
        reponse = autre.post('/api/plans/responsabilites/', self._donnees(site), format='json')
        assert reponse.status_code == 403, reponse.content[:200]
        assert not Responsabilite.objects.filter(id_site=site).exists()

    def test_lecture_par_site_et_statistiques(self, client):
        site = SiteFactory()
        client.post('/api/plans/responsabilites/', self._donnees(site), format='json')
        reponse = client.get(f'/api/plans/responsabilites/by-site/{site.pk}/')
        assert reponse.status_code == 200
        assert reponse.json()['total'] == 1 and len(reponse.json()['responsabilites']) == 1
        assert client.get('/api/plans/responsabilites/stats/').status_code == 200
