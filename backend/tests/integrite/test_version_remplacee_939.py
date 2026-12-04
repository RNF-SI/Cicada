"""#939 — Une version déjà remplacée au même rang ne sert plus de point de départ.

V1 validée, puis V2 (sa modification) validée : le suivi de V1 est passé sur V2
(#803). Si V1 proposait encore « Nouvelle version », V3 copiait le contenu de V1
(sans les modifications de V2), et à sa validation rien n'était repris de V2 :
la chaîne se dédoublait et la dernière version partait sans suivi.
"""
import pytest
from rest_framework.test import APIClient

from apps.core.models import Nomenclature, TypeNomenclature
from apps.plans.models import PlanGestion
from tests.integrite.socle import construire_plan_complet

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


@pytest.fixture
def types_de_document(db):
    ntype, _ = TypeNomenclature.objects.get_or_create(
        mnemonique='TYPE_DOCUMENT_PLAN', defaults={'label': 'Type de document plan'})
    for mnemonique, code in (('EVAL_MI_PARCOURS', 'EVAL'), ('PLAN_REVISE', 'REVISE')):
        Nomenclature.objects.get_or_create(
            mnemonique=mnemonique,
            defaults={'id_type': ntype, 'label': mnemonique, 'cd_nomenclature': code})


@pytest.fixture
def chaine(types_de_document):
    """V1 validée, remplacée par V2 (même rang) validée."""
    pc = construire_plan_complet(statut='valide')
    PlanGestion.objects.filter(pk=pc.plan.pk).update(annee_fin=pc.annee)
    pc.plan.refresh_from_db()
    client = APIClient()
    client.force_authenticate(pc.admin)
    reponse = client.post(f'/api/plans/plans/{pc.plan.pk}/duplicate/', {}, format='json')
    assert reponse.status_code == 201, reponse.content
    v2 = PlanGestion.objects.get(pk=reponse.json()['id_pg'])
    assert v2.plan_parent_id == pc.plan.pk and v2.rang == pc.plan.rang
    PlanGestion.objects.filter(pk=v2.pk).update(statut='modifie', annee_fin=pc.annee)
    v2.refresh_from_db()
    return pc, v2, client


GESTES = {
    'nouvelle version': ('duplicate', {}),
    'prolongation': ('extend-duration', {'years': 1}),
    'évaluation': ('create-evaluation', {}),
    'rang suivant': ('create-next-rang', {}),
}


@pytest.mark.parametrize('geste', GESTES)
def test_une_version_remplacee_refuse_une_nouvelle_version(chaine, geste):
    pc, v2, client = chaine
    chemin, corps = GESTES[geste]

    reponse = client.post(f'/api/plans/plans/{pc.plan.pk}/{chemin}/', corps, format='json')

    assert reponse.status_code == 400, reponse.content
    assert 'version' in reponse.json()['error']
    assert PlanGestion.objects.filter(plan_parent=pc.plan).count() == 1


def test_la_derniere_version_du_rang_reste_le_point_de_depart(chaine):
    pc, v2, client = chaine

    reponse = client.post(f'/api/plans/plans/{v2.pk}/duplicate/', {}, format='json')

    assert reponse.status_code == 201, reponse.content
    assert PlanGestion.objects.get(pk=reponse.json()['id_pg']).plan_parent_id == v2.pk


def test_l_ecran_ne_propose_plus_de_nouvelle_version_sur_la_version_remplacee(chaine):
    pc, v2, client = chaine

    v1_detail = client.get(f'/api/plans/plans/{pc.plan.pk}/').json()
    v2_detail = client.get(f'/api/plans/plans/{v2.pk}/').json()
    liste = {p['id_pg']: p for p in client.get('/api/plans/plans/', {'page_size': 100}).json()['results']}

    assert v1_detail['can_create_modification'] is False
    assert v1_detail['peut_etre_etendu'] is False
    assert liste[pc.plan.pk]['can_create_modification'] is False
    assert v2_detail['can_create_modification'] is True
    assert liste[v2.pk]['can_create_modification'] is True


def test_un_plan_dont_seul_le_rang_suivant_existe_reste_modifiable(chaine):
    """Le rang suivant est un autre plan : il ne remplace pas la version."""
    pc, v2, client = chaine
    reponse = client.post(f'/api/plans/plans/{v2.pk}/create-next-rang/', {}, format='json')
    assert reponse.status_code == 201, reponse.content
    PlanGestion.objects.filter(pk=reponse.json()['id_pg']).update(statut='valide')

    reponse = client.post(f'/api/plans/plans/{v2.pk}/duplicate/', {}, format='json')

    assert reponse.status_code == 201, reponse.content
