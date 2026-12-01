"""#867 § 1 — Report partiel d'une action « par organisme, type de budget et
type de poste » : reste à faire par organisme, jours réalisés déduits par
poste, montants réalisés déduits par financeur, fusion dans l'année cible.
Puis un test par code de refus du report."""
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.plans.models_operations import RealisationOperationAnneeOrganisme
from apps.plans.models_planification import (
    AjustementAnnuel, AjustementAnnuelFinanceur, AjustementAnnuelOrganisme, AjustementAnnuelRH,
)
from apps.plans.planification_annuelle import Planification, ReportImpossible
from tests.integrite.socle import construire_plan_complet

pytestmark = pytest.mark.django_db

BASE = '/api/plans/planification-annuelle'


def _client(pc):
    client = APIClient()
    client.force_authenticate(pc.referent)
    return client


@pytest.fixture
def pc():
    """Plan complet (#867) : en Y, l'action PC-01 prévoit 10 000 €, 4 000 € pour
    l'organisme A, 2 000 € pour B, 12 j du poste, 3 500 € du financeur ; le
    réalisé de Y est 9 000 €, 1 000 € pour A, 2 500 € pour B (au-delà du
    prévu), 11 j, 3 000 € du financeur. Y+1 est ajustée par le socle :
    11 000 €, 4 500 € pour A, 14 j, 2 500 € du financeur."""
    pc = construire_plan_complet(statut='valide')
    annee = pc.annee
    aj = AjustementAnnuel.objects.create(
        id_operation=pc.action, annee=annee, statut='planifiee', budget=Decimal('10000.00'))
    for org, montant in ((pc.org_a, '4000.00'), (pc.org_b, '2000.00')):
        AjustementAnnuelOrganisme.objects.create(
            id_ajustement_annuel=aj, id_organisme=org, cout_stage=Decimal(montant))
    AjustementAnnuelRH.objects.create(id_ajustement_annuel=aj, id_poste=pc.poste, jours=Decimal('12.00'))
    AjustementAnnuelFinanceur.objects.create(
        id_ajustement_annuel=aj, id_financeur=pc.financeur, montant=Decimal('3500.00'))
    for org, fait in ((pc.org_a, '1000.00'), (pc.org_b, '2500.00')):
        RealisationOperationAnneeOrganisme.objects.filter(
            id_operation_annee_organisme__id_operation_annee__id_operation=pc.action,
            id_operation_annee_organisme__id_operation_annee__annee=annee,
            id_operation_annee_organisme__id_organisme=org,
        ).update(cout_stage_realise=Decimal(fait))
    return pc


def _par_organisme(contenu):
    return {o['id_organisme']: Decimal(o['cout_stage']) for o in contenu['organismes']}


def test_reste_a_faire_par_organisme_poste_et_financeur(pc):
    reste = Planification(pc.plan, [pc.action]).reste_a_faire(pc.action.pk, pc.annee)
    assert Decimal(reste['budget']) == Decimal('1000')
    # B a réalisé plus que prévu : son reste est nul, jamais négatif.
    assert _par_organisme(reste) == {pc.org_a.pk: Decimal('3000'), pc.org_b.pk: Decimal('0')}
    assert [(l['id_poste'], Decimal(l['jours'])) for l in reste['rh_lignes']] == [(pc.poste.pk, Decimal('1'))]
    assert reste['financeurs'] == [{'id_financeur': pc.financeur.pk, 'montant': Decimal('500')}]


def test_report_partiel_fusionne_chaque_part_dans_l_annee_cible(pc):
    reponse = _client(pc).post(f'{BASE}/operation/{pc.action.pk}/{pc.annee}/report/',
                               {'annee_report': pc.annee + 1, 'partiel': True}, format='json')
    assert reponse.status_code == 200, reponse.content[:300]

    frais = Planification(pc.plan, [pc.action])
    cible = frais.effectif(pc.action.pk, pc.annee + 1)
    assert (cible['statut'], cible['report_de']) == ('planifiee', pc.annee)
    assert Decimal(cible['budget']) == Decimal('12000')                 # 11 000 + 1 000
    # A fusionné (4 500 + 3 000) ; B, absent de l'année cible, y est ajouté.
    assert _par_organisme(cible) == {pc.org_a.pk: Decimal('7500'), pc.org_b.pk: Decimal('0')}
    assert [(l['id_poste'], Decimal(l['jours'])) for l in cible['rh_lignes']] == [(pc.poste.pk, Decimal('15'))]
    assert [(f['id_financeur'], Decimal(f['montant'])) for f in cible['financeurs']] == \
        [(pc.financeur.pk, Decimal('3000'))]                           # 2 500 + 500

    source = frais.effectif(pc.action.pk, pc.annee)
    assert (source['statut'], source['annee_report']) == ('planifiee', pc.annee + 1)
    assert Decimal(source['budget']) == Decimal('10000')               # l'année d'origine garde son prévu


class TestCodesDeRefus:
    def _refus(self, pc, annee, annee_report):
        with pytest.raises(ReportImpossible) as refus:
            Planification(pc.plan, [pc.action]).apercu_report(pc.action.pk, annee, annee_report, partiel=True)
        return refus.value.code

    def test_annee_hors_plan(self, pc):
        assert self._refus(pc, pc.plan.annee_debut - 1, pc.annee) == 'annee_hors_plan'

    @pytest.mark.parametrize('ecart', [0, -1, None])
    def test_annee_report_invalide(self, pc, ecart):
        cible = None if ecart is None else pc.annee + ecart
        assert self._refus(pc, pc.annee, cible) == 'annee_report_invalide'

    def test_annee_report_hors_plan(self, pc):
        assert self._refus(pc, pc.annee, pc.plan.annee_fin + 1) == 'annee_report_hors_plan'

    def test_annee_cible_reportee(self, pc):
        AjustementAnnuel.objects.filter(id_operation=pc.action, annee=pc.annee + 1).update(
            statut='reportee', annee_report=pc.annee + 2)
        assert self._refus(pc, pc.annee, pc.annee + 1) == 'annee_cible_reportee'

    def test_deja_reportee(self, pc):
        AjustementAnnuel.objects.filter(id_operation=pc.action, annee=pc.annee).update(annee_report=pc.annee + 1)
        assert self._refus(pc, pc.annee, pc.annee + 2) == 'deja_reportee'

    def test_action_non_planifiee(self, pc):
        AjustementAnnuel.objects.filter(id_operation=pc.action, annee=pc.annee).update(statut='non_prevue')
        assert self._refus(pc, pc.annee, pc.annee + 1) == 'action_non_planifiee'

    def test_par_l_api_le_code_est_rendu(self, pc):
        reponse = _client(pc).post(f'{BASE}/operation/{pc.action.pk}/{pc.annee}/report/',
                                   {'annee_report': pc.annee, 'partiel': True}, format='json')
        assert reponse.status_code == 400 and reponse.json()['code'] == 'annee_report_invalide'
