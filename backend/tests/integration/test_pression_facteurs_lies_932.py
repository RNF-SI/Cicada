"""#932 — Une pression liée à plusieurs facteurs d'influence.

Décisions (issue #932) : « Lier » et « Copier » comme pour les facteurs (Q1 c) ;
retirer une pression d'un facteur la laisse sous les autres (Q2 a) ; elle
apparaît sous chacun de ses facteurs, mention « élément lié » (Q3 a) ; même plan
seulement (Q4 a).
"""
import io

import pytest
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.plans.models_enjeux import CorPressionFacteur, FacteurInfluence, Pression
from apps.plans.services import PlanDuplicationService
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, ObjectifOperationnelFactory, PressionFactory,
)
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


def _arbre(statut='draft'):
    plan = PlanGestionFactory(statut=statut)
    e1, e2 = EnjeuFactory(id_pg=plan), EnjeuFactory(id_pg=plan)
    f1, f2 = FacteurInfluenceFactory(id_enjeu=e1), FacteurInfluenceFactory(id_enjeu=e2)
    pression = PressionFactory(id_facteur_influence=f1, libelle='Piétinement')
    oo = ObjectifOperationnelFactory(libelle='Canaliser la fréquentation')
    oo.pressions.add(pression)
    return plan, e1, e2, f1, f2, pression


def _pressions_sous(client, plan, facteur):
    reponse = client.get(f'/api/plans/enjeux/by-plan/{plan.pk}/')
    assert reponse.status_code == 200, reponse.content[:300]
    donnees = reponse.json()
    for enjeu in donnees['enjeux'] + donnees['fcr']:
        for fi in enjeu.get('facteurs_influence') or []:
            if fi['id_facteur_influence'] == facteur.pk:
                return fi['pressions']
    raise AssertionError(f'facteur {facteur.pk} absent de l’arborescence')


class TestLier:
    def test_la_pression_apparait_sous_ses_deux_facteurs(self, client):
        plan, _e1, _e2, f1, f2, pression = _arbre()
        reponse = client.post(f'/api/plans/pressions/{pression.pk}/link/',
                              {'facteur_id': f2.pk}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        assert reponse.json()['facteur_ids'] == [f1.pk, f2.pk]

        for facteur in (f1, f2):
            pressions = _pressions_sous(client, plan, facteur)
            assert [p['id_pression'] for p in pressions] == [pression.pk]
            assert pressions[0]['facteur_ids'] == [f1.pk, f2.pk]
            # Ses OO suivent sous les deux facteurs.
            assert [oo['libelle'] for oo in pressions[0]['objectifs_operationnels']] == [
                'Canaliser la fréquentation']
        assert _pressions_sous(client, plan, f2)[0]['lien'] is True
        assert _pressions_sous(client, plan, f1)[0]['lien'] is False

    def test_l_oo_cite_tous_les_facteurs_de_sa_pression(self, client):
        """Retour du 04/12 : le résumé d'un OO ne citait que le facteur
        d'origine d'une pression liée à deux facteurs."""
        plan, _e1, _e2, f1, f2, pression = _arbre()
        client.post(f'/api/plans/pressions/{pression.pk}/link/',
                    {'facteur_id': f2.pk}, format='json')

        for facteur in (f1, f2):
            oo = _pressions_sous(client, plan, facteur)[0]['objectifs_operationnels'][0]
            assert oo['pressions'][0]['facteurs_influence_libelles'] == [
                f1.libelle, f2.libelle]

    def test_facteur_d_un_autre_plan_refuse(self, client):
        *_, pression = _arbre()
        _p, _a, _b, ailleurs, _c, _d = _arbre()
        reponse = client.post(f'/api/plans/pressions/{pression.pk}/link/',
                              {'facteur_id': ailleurs.pk}, format='json')
        assert reponse.status_code == 400, reponse.content[:300]
        assert not CorPressionFacteur.objects.exists()

    def test_plan_valide_refuse(self, client):
        *_, f2, pression = _arbre(statut='valide')
        reponse = client.post(f'/api/plans/pressions/{pression.pk}/link/',
                              {'facteur_id': f2.pk}, format='json')
        assert reponse.status_code == 403, reponse.content[:300]
        assert not CorPressionFacteur.objects.exists()


class TestRetirer:
    def test_retirer_d_un_facteur_lie_la_garde_sous_l_origine(self, client):
        plan, _e1, _e2, f1, f2, pression = _arbre()
        CorPressionFacteur.objects.create(id_pression=pression, id_facteur_influence=f2)
        reponse = client.post(f'/api/plans/pressions/{pression.pk}/unlink/',
                              {'facteur_id': f2.pk}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        assert _pressions_sous(client, plan, f2) == []
        assert [p['id_pression'] for p in _pressions_sous(client, plan, f1)] == [pression.pk]

    def test_retirer_du_facteur_d_origine_la_garde_sous_l_autre(self, client):
        plan, _e1, _e2, f1, f2, pression = _arbre()
        CorPressionFacteur.objects.create(id_pression=pression, id_facteur_influence=f2)
        reponse = client.post(f'/api/plans/pressions/{pression.pk}/unlink/',
                              {'facteur_id': f1.pk}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        pression.refresh_from_db()
        assert pression.id_facteur_influence_id == f2.pk
        assert not CorPressionFacteur.objects.exists()
        assert _pressions_sous(client, plan, f1) == []

    def test_supprimer_le_facteur_d_origine_garde_la_pression_liee(self, client):
        _plan, _e1, _e2, f1, f2, pression = _arbre()
        CorPressionFacteur.objects.create(id_pression=pression, id_facteur_influence=f2)
        seule = PressionFactory(id_facteur_influence=f1)
        reponse = client.delete(f'/api/plans/facteurs-influence/{f1.pk}/')
        assert reponse.status_code == 204, reponse.content[:300]
        assert not FacteurInfluence.objects.filter(pk=f1.pk).exists()
        assert not Pression.objects.filter(pk=seule.pk).exists()
        pression.refresh_from_db()
        assert pression.id_facteur_influence_id == f2.pk

    def test_supprimer_les_deux_facteurs_supprime_la_pression(self):
        *_, f1, f2, pression = _arbre()
        CorPressionFacteur.objects.create(id_pression=pression, id_facteur_influence=f2)
        FacteurInfluence.objects.filter(pk__in=[f1.pk, f2.pk]).delete()
        assert not Pression.objects.filter(pk=pression.pk).exists()


class TestGardeDuSuivi:
    def test_la_simulation_de_la_garde_ne_modifie_rien(self):
        """La garde du suivi collecte sans supprimer : la pression liée ne doit
        pas changer de facteur tant que la suppression n'a pas lieu."""
        from django.db.models.deletion import Collector

        *_, f1, f2, pression = _arbre()
        CorPressionFacteur.objects.create(id_pression=pression, id_facteur_influence=f2)
        Collector(using='default').collect([f1])
        pression.refresh_from_db()
        assert pression.id_facteur_influence_id == f1.pk
        assert CorPressionFacteur.objects.filter(id_pression=pression, id_facteur_influence=f2).exists()


class TestCopier:
    def test_copie_independante_sous_le_facteur_cible(self, client):
        _plan, _e1, _e2, f1, f2, pression = _arbre()
        reponse = client.post(f'/api/plans/pressions/{pression.pk}/copy/',
                              {'facteur_id': f2.pk}, format='json')
        assert reponse.status_code == 201, reponse.content[:300]
        copie = Pression.objects.get(pk=reponse.json()['id_pression'])
        assert copie.pk != pression.pk
        assert copie.id_facteur_influence_id == f2.pk
        assert copie.libelle == 'Piétinement'
        assert [oo.libelle for oo in copie.objectifs_operationnels.all()] == [
            'Canaliser la fréquentation']
        assert not CorPressionFacteur.objects.exists()


class TestVersionEtExport:
    def test_la_nouvelle_version_garde_le_lien(self, admin):
        plan, _e1, _e2, f1, f2, pression = _arbre(statut='valide')
        CorPressionFacteur.objects.create(id_pression=pression, id_facteur_influence=f2)
        v2 = PlanDuplicationService.creer_version(plan, admin, nom='v2')
        copies = Pression.objects.filter(id_facteur_influence__enjeux__id_pg=v2).distinct()
        assert copies.count() == 1
        copie = copies.get()
        liens = list(CorPressionFacteur.objects.filter(id_pression=copie))
        assert len(liens) == 1
        assert liens[0].id_facteur_influence.libelle == f2.libelle
        assert liens[0].id_facteur_influence_id not in (f1.pk, f2.pk)

    def test_l_export_presente_la_pression_sous_ses_deux_facteurs(self):
        from apps.plans.services_export_arbo import build_presentation_workbook

        plan, _e1, _e2, f1, f2, pression = _arbre()
        CorPressionFacteur.objects.create(id_pression=pression, id_facteur_influence=f2)
        wb = load_workbook(io.BytesIO(build_presentation_workbook(plan)))
        valeurs = [str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row
                   if c.value and 'Piétinement' in str(c.value)]
        assert len(valeurs) == 2, valeurs
        assert all('élément lié' in v for v in valeurs), valeurs
