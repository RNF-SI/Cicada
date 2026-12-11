"""#929 — Une pression porte un code PressRef principal et des codes
complémentaires.

Décisions (issue #929) : un principal et des complémentaires, le principal fait
les regroupements (Q1 a) ; classeur : une colonne pour le principal, une pour
les complémentaires séparés par « ; » (Q2 a) ; l'intitulé reste libre (Q3 a).
"""
import pytest
from rest_framework.test import APIClient

from apps.core.models import Nomenclature, TypeNomenclature
from apps.plans.models_enjeux import Pression
from apps.plans.services import PlanDuplicationService
from apps.plans.services_import import (
    build_arborescence_workbook, execute_import, parse_workbook, validate_import,
)
from tests.factories.enjeux import EnjeuFactory, FacteurInfluenceFactory, PressionFactory
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    return SuperAdminFactory()


@pytest.fixture
def client(admin):
    c = APIClient()
    c.force_authenticate(admin)
    return c


@pytest.fixture
def types():
    t, _ = TypeNomenclature.objects.get_or_create(mnemonique='TYPE_PRESSION',
                                                  defaults={'label': 'Type de pression'})
    return {code: Nomenclature.objects.update_or_create(
        id_type=t, cd_nomenclature=code,
        defaults={'label': f'Pression {code}', 'mnemonique': f'P{code}', 'actif': True})[0]
        for code in ('1.1', '1.2', '2.1')}


def _arbre(statut='draft'):
    plan = PlanGestionFactory(statut=statut)
    facteur = FacteurInfluenceFactory(id_enjeu=EnjeuFactory(id_pg=plan))
    return plan, facteur


def _pression_lue(client, plan, pression):
    donnees = client.get(f'/api/plans/enjeux/by-plan/{plan.pk}/').json()
    for enjeu in donnees['enjeux'] + donnees['fcr']:
        for fi in enjeu.get('facteurs_influence') or []:
            for p in fi['pressions']:
                if p['id_pression'] == pression.pk:
                    return p
    raise AssertionError('pression absente')


class TestSaisie:
    def test_creer_avec_des_codes_complementaires(self, client, types):
        plan, facteur = _arbre()
        reponse = client.post('/api/plans/pressions/', {
            'id_facteur_influence': facteur.pk, 'libelle': 'Drainage',
            'id_type_pression': types['1.1'].pk,
            'types_pression_complementaires': [types['2.1'].pk, types['1.2'].pk],
        }, format='json')
        assert reponse.status_code == 201, reponse.content[:300]
        pression = Pression.objects.get(pk=reponse.json()['id_pression'])
        assert pression.libelle == 'Drainage'   # Q3 a : l'intitulé ne bouge pas

        lue = _pression_lue(client, plan, pression)
        assert lue['pressref_code'] == '1.1'
        assert lue['types_pression_complementaires'] == [types['1.2'].pk, types['2.1'].pk]
        assert [c['code'] for c in lue['pressref_complementaires']] == ['1.2', '2.1']
        assert lue['pressref_complementaires'][0]['label'] == 'Pression 1.2'

    def test_le_principal_n_est_pas_repris_en_complementaire(self, client, types):
        _plan, facteur = _arbre()
        reponse = client.post('/api/plans/pressions/', {
            'id_facteur_influence': facteur.pk, 'libelle': 'Drainage',
            'id_type_pression': types['1.1'].pk,
            'types_pression_complementaires': [types['1.1'].pk, types['1.2'].pk],
        }, format='json')
        assert reponse.status_code == 201, reponse.content[:300]
        pression = Pression.objects.get(pk=reponse.json()['id_pression'])
        assert list(pression.types_pression_complementaires.values_list('cd_nomenclature', flat=True)) == ['1.2']

    def test_une_autre_nomenclature_est_refusee(self, client, types):
        _plan, facteur = _arbre()
        autre = Nomenclature.objects.create(
            id_type=TypeNomenclature.objects.create(mnemonique='AUTRE', label='Autre'),
            cd_nomenclature='X', label='Autre')
        reponse = client.post('/api/plans/pressions/', {
            'id_facteur_influence': facteur.pk, 'libelle': 'Drainage',
            'types_pression_complementaires': [autre.pk],
        }, format='json')
        assert reponse.status_code == 400
        assert 'types_pression_complementaires' in reponse.json()

    def test_modifier_sans_la_liste_la_garde_et_liste_vide_la_vide(self, client, types):
        _plan, facteur = _arbre()
        pression = PressionFactory(id_facteur_influence=facteur, id_type_pression=types['1.1'])
        pression.types_pression_complementaires.add(types['1.2'])

        reponse = client.patch(f'/api/plans/pressions/{pression.pk}/', {'libelle': 'Autre'}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        assert pression.types_pression_complementaires.count() == 1

        reponse = client.patch(f'/api/plans/pressions/{pression.pk}/',
                               {'types_pression_complementaires': []}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        assert pression.types_pression_complementaires.count() == 0


class TestCopies:
    def test_copie_et_nouvelle_version_gardent_les_codes(self, client, admin, types):
        plan, facteur = _arbre()
        autre = FacteurInfluenceFactory(id_enjeu=EnjeuFactory(id_pg=plan))
        pression = PressionFactory(id_facteur_influence=facteur, id_type_pression=types['1.1'])
        pression.types_pression_complementaires.add(types['1.2'], types['2.1'])

        reponse = client.post(f'/api/plans/pressions/{pression.pk}/copy/',
                              {'facteur_id': autre.pk}, format='json')
        assert reponse.status_code == 201, reponse.content[:300]
        copie = Pression.objects.get(pk=reponse.json()['id_pression'])
        assert sorted(copie.types_pression_complementaires.values_list('cd_nomenclature', flat=True)) == [
            '1.2', '2.1']

        plan.statut = 'valide'
        plan.save(update_fields=['statut'])
        v2 = PlanDuplicationService.creer_version(plan, admin, nom='v2')
        for p in Pression.objects.filter(id_facteur_influence__enjeux__id_pg=v2).distinct():
            assert sorted(p.types_pression_complementaires.values_list('cd_nomenclature', flat=True)) == [
                '1.2', '2.1']


class TestClasseur:
    def test_aller_retour(self, admin, types):
        source, facteur = _arbre()
        pression = PressionFactory(id_facteur_influence=facteur, id_type_pression=types['1.1'],
                                   libelle='Drainage')
        pression.types_pression_complementaires.add(types['1.2'], types['2.1'])

        parsed = parse_workbook(build_arborescence_workbook(plan=source))
        assert parsed['pressions'][0]['types_complementaires'] == '1.2 ; 2.1'

        cible = PlanGestionFactory()
        rapport = validate_import(cible, parsed)
        assert rapport.can_import, rapport.errors
        execute_import(cible, parsed, admin)
        copie = Pression.objects.get(id_facteur_influence__enjeux__id_pg=cible)
        assert copie.id_type_pression_id == types['1.1'].pk
        assert sorted(copie.types_pression_complementaires.values_list('cd_nomenclature', flat=True)) == [
            '1.2', '2.1']

    def test_code_inconnu_signale(self, types):
        source, facteur = _arbre()
        PressionFactory(id_facteur_influence=facteur, id_type_pression=types['1.1'])
        parsed = parse_workbook(build_arborescence_workbook(plan=source))
        parsed['pressions'][0]['types_complementaires'] = '1.2 ; 9.9'
        rapport = validate_import(PlanGestionFactory(), parsed)
        assert not rapport.can_import
        assert any('9.9' in e['message'] for e in rapport.errors)
