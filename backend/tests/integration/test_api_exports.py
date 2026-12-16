"""
Tests des exports Excel/Word d'un plan de gestion.

Couvre :
- la logique financière partagée (``services_export_finance``) : coût salarial
  recalculé, ventilation fonctionnement/investissement, prestataire fonct+invest,
  bénévoles, réalisé, modes avec/sans ventilation par organisme ;
- la génération des classeurs (fiche action, budget/RH prév. et suivi) et de la
  fiche Word : validité du fichier, onglets attendus, quelques valeurs clés.
"""

import io

import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from rest_framework.test import APIClient

from apps.core.models import Nomenclature, TypeNomenclature
from apps.plans.models_operations import (
    Fonction, Operation, OperationAnnee, OperationAnneeOrganisme,
    OperationAnneeRH, Poste, PosteFonction, RealisationOperationAnnee,
    RealisationOperationAnneeRH,
)
from tests.factories.enjeux import (
    EnjeuFactory, IndicateurFactory, MetriqueFactory, NiveauExigenceFactory,
    ObjectifLongTermeFactory, OperationFactory,
)
from apps.plans.models import CorRolePlan
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import OrganismeFactory, RoleFactory, SuperAdminFactory


def _nomenclature(type_mnemo, mnemo, label):
    t, _ = TypeNomenclature.objects.get_or_create(
        mnemonique=type_mnemo, defaults={'label': type_mnemo})
    n, _ = Nomenclature.objects.get_or_create(
        id_type=t, mnemonique=mnemo,
        defaults={'cd_nomenclature': mnemo[:10], 'label': label})
    return n


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def plan_finance():
    """Plan 2024-2026 avec une action CS ventilée par organisme + RH + coûts.

    Valeurs contrôlées (année 2024) :
      - RH : 10 jours fonctionnement @ 300 €/j → salarial fonct = 3000 €
      - RH : 2 jours bénévolat
      - Organisme : prestataire fonct 500 €, prestataire invest 200 €,
        autre_cout 100 €, autre_cout_invest 50 €
    """
    plan = PlanGestionFactory(annee_debut=2024, annee_fin=2026)
    org = OrganismeFactory(nom_organisme="Org Alpha")

    enjeu = EnjeuFactory(id_pg=plan)
    ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=enjeu))
    ind = IndicateurFactory(id_ne=ne)
    met = MetriqueFactory(id_indicateur=ind)

    cs = _nomenclature('CATEGORIE_ACTION_RESERVE', 'CS', 'Connaissance et suivi')
    op = OperationFactory(
        metriques=[met], id_categorie_action_reserve=cs,
        ventilation_mode='by_org_type', declinaison_par_poste=True,
        code_operation='CS01', annee_min=2024, annee_max=2026,
    )

    fonction, _ = Fonction.objects.get_or_create(
        libelle='Conservateur (export test)', defaults={'type_poste': 'salarie'})
    poste = Poste.objects.create(id_pg=plan, id_organisme=org, nombre=1, cout_jour=300)
    PosteFonction.objects.create(id_poste=poste, id_fonction=fonction, pourcentage=100)

    oa = OperationAnnee.objects.create(id_operation=op, annee=2024, periodicite=True)
    OperationAnneeRH.objects.create(
        id_operation_annee=oa, id_poste=poste, id_organisme=org,
        jours=10, categorie_depense='fonctionnement')
    OperationAnneeRH.objects.create(
        id_operation_annee=oa, id_poste=poste, id_organisme=org,
        jours=2, categorie_depense='benevolat_partenariat')
    OperationAnneeOrganisme.objects.create(
        id_operation_annee=oa, id_organisme=org,
        cout_prestataire=500, cout_prestataire_invest=200,
        autre_cout=100, autre_cout_invest=50)

    # Réalisé (pour les exports « suivi »)
    real = RealisationOperationAnnee.objects.create(
        id_operation_annee=oa, periodicite_realisee=True)
    RealisationOperationAnneeRH.objects.create(
        id_realisation_operation_annee=real, id_poste=poste, id_organisme=org,
        jours=8, categorie_depense='fonctionnement')

    return {'plan': plan, 'org': org, 'op': op, 'poste': poste}


@pytest.fixture
def plan_arbo():
    """Plan avec une arborescence complète (branche NE + branche OO/RA).

    - branche état : OLT → NE → indicateur d'état → métrique multi-blocs (#619)
      → action (sans `code_operation`, pour vérifier le code local du plan) ;
    - branche pression : facteur → pression → OO → RA → indicateur de pression
      → métrique.
    """
    from apps.plans.models_indicateurs import MetriqueScoreBlock
    from tests.factories.enjeux import (
        FacteurInfluenceFactory, IndicateurPressionFactory,
        ObjectifOperationnelFactory, PressionFactory, ResultatAttenduFactory,
    )

    plan = PlanGestionFactory(annee_debut=2024, annee_fin=2026)
    t_etat = _nomenclature('TYPE_INDICATEUR', 'ETAT', 'État')
    t_pression = _nomenclature('TYPE_INDICATEUR', 'PRESSION', 'Pression')
    cs = _nomenclature('CATEGORIE_ACTION_RESERVE', 'CS', 'Connaissance et suivi')

    enjeu = EnjeuFactory(id_pg=plan, etat_enjeu="État actuel de l'enjeu")

    # -- branche « vision à long terme »
    ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=enjeu))
    ind = IndicateurFactory(id_ne=ne, type_indicateur=t_etat)
    met = MetriqueFactory(
        id_indicateur=ind, nom_metrique='Recouvrement', unite='%',
        bloc_intitule='Surface', sens_variation='CROISSANT',
        score_1_inf=0, score_1_sup=10, score_5_inf=90, score_5_sup=100,
    )
    bloc2 = MetriqueScoreBlock.objects.create(
        id_metrique=met, position=1, intitule='Hauteur', unite='cm',
        logical_op='AND', score_1_inf=0, score_1_sup=5,
        score_5_inf=50, score_5_sup=100,
    )
    op = OperationFactory(
        metriques=[met], id_categorie_action_reserve=cs,
        code_operation=None, numero_manuel=None,
    )

    # -- branche « stratégie d'action »
    facteur = FacteurInfluenceFactory(id_enjeu=enjeu, libelle='Fréquentation')
    pression = PressionFactory(id_facteur_influence=facteur, libelle='Piétinement')
    oo = ObjectifOperationnelFactory(pressions=[pression])
    ra = ResultatAttenduFactory(id_oo=oo)
    ind_p = IndicateurPressionFactory(id_resultat_attendu=ra, type_indicateur=t_pression)
    met_p = MetriqueFactory(id_indicateur=ind_p, nom_metrique='Sentiers', unite='m')

    return {
        'plan': plan, 'enjeu': enjeu, 'met': met, 'bloc2': bloc2,
        'op': op, 'met_pression': met_p,
    }


# ---------------------------------------------------------------------------
# Logique financière partagée
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestExportFinance:
    def test_cout_salarial_recalcule(self, plan_finance):
        from apps.plans.services_export_finance import build_plan_finance
        pf = build_plan_finance(plan_finance['plan'])
        assert pf.years == [2024, 2025, 2026]
        assert len(pf.actions) == 1
        af = pf.actions[0]
        assert af.is_cs is True
        assert af.categorie == 'CS'
        assert af.is_org_ventilated is True
        oid = plan_finance['org'].id_organisme
        c = af.cell(oid, 2024)
        # 10 jours × 300 €/j
        assert c.sal_fonct == 3000
        assert c.j_fonct == 10
        assert c.j_benevole == 2

    def test_ventilation_fonct_invest_prestataire(self, plan_finance):
        from apps.plans.services_export_finance import build_plan_finance
        af = build_plan_finance(plan_finance['plan']).actions[0]
        c = af.cell(plan_finance['org'].id_organisme, 2024)
        # prestataire présent dans les DEUX blocs (#607 Q2)
        assert c.prest_fonct == 500
        assert c.prest_invest == 200
        assert c.autre_fonct == 100
        assert c.autre_invest == 50
        # totaux
        assert c.tot_fonct == 3000 + 500 + 100     # salarial + presta + autres
        assert c.tot_invest == 0 + 200 + 50
        assert c.tot == c.tot_fonct + c.tot_invest

    def test_realise(self, plan_finance):
        from apps.plans.services_export_finance import build_plan_finance
        af = build_plan_finance(plan_finance['plan']).actions[0]
        c = af.cell(plan_finance['org'].id_organisme, 2024)
        assert c.rj_fonct == 8
        assert c.rsal_fonct == 8 * 300

    def test_mode_none_non_ventile(self, plan_finance):
        """Une action en mode 'none' n'est pas ventilée par organisme (#607 Q3)."""
        from apps.plans.services_export_finance import build_action_finance, poste_entry_factory
        from collections import defaultdict
        op = plan_finance['op']
        op.ventilation_mode = 'none'
        op.save(update_fields=['ventilation_mode'])
        af = build_action_finance(op, {}, defaultdict(poste_entry_factory))
        assert af.is_org_ventilated is False

    def test_mode_by_type_poste_detail_des_couts_sur_lannee(self, plan_finance):
        """#624 — mode « par type de budget + type de poste » : le détail des
        coûts est porté par l'ANNÉE (pas par l'organisme) et alimente les
        totaux fonctionnement / investissement comme la ventilation maximale.
        """
        from collections import defaultdict
        from decimal import Decimal
        from apps.plans.services_export_finance import (
            build_action_finance, poste_entry_factory,
        )
        op = plan_finance['op']
        op.ventilation_mode = 'by_type_poste'
        op.save(update_fields=['ventilation_mode'])
        # Plus de ventilation par organisme : le détail migre sur l'année.
        OperationAnneeOrganisme.objects.filter(
            id_operation_annee__id_operation=op).delete()
        oa = OperationAnnee.objects.get(id_operation=op, annee=2024)
        oa.cout_stage = 200
        oa.cout_prestataire = 500
        oa.autre_cout = 100
        oa.cout_prestataire_invest = 300
        oa.autre_cout_invest = 50
        oa.save()

        af = build_action_finance(op, {}, defaultdict(poste_entry_factory))
        assert af.is_org_ventilated is False
        # Les coûts saisis sur l'année tombent dans la cellule « non ventilé »…
        c = af.cell(0, 2024)
        assert c.prest_fonct == Decimal('500')
        assert c.prest_invest == Decimal('300')
        # stage + autres coûts, l'enveloppe budget_fonctionnement étant vide.
        assert c.autre_fonct == Decimal('300')
        assert c.autre_invest == Decimal('50')
        # …et le total de l'année cumule le salarial calculé des lignes RH
        # (10 j × 300 €), rattaché au poste.
        total = af.year_total(2024)
        assert total.sal_fonct == Decimal('3000')
        assert total.tot_fonct == Decimal('3800')   # 3000 + 500 + 300
        assert total.tot_invest == Decimal('350')   # 300 + 50

    def test_sans_declinaison_par_type_de_cout_pas_de_salarial_ajoute(self, plan_finance):
        """#600 — case « déclinaison par type de coût » décochée : le budget se
        limite aux enveloppes saisies, le coût salarial ne s'y ajoute plus
        (sinon il serait compté deux fois — l'enveloppe l'inclut déjà)."""
        from collections import defaultdict
        from apps.plans.services_export_finance import (
            build_action_finance, poste_entry_factory,
        )
        op = plan_finance['op']
        op.declinaison_par_type_cout = False
        op.save(update_fields=['declinaison_par_type_cout'])
        OperationAnneeOrganisme.objects.filter(
            id_operation_annee__id_operation=op).update(
            budget_fonctionnement=4000, budget_investissement=1000,
            cout_prestataire=None, cout_prestataire_invest=None,
            autre_cout=None, autre_cout_invest=None)

        af = build_action_finance(op, {}, defaultdict(poste_entry_factory))
        c = af.cell(plan_finance['org'].id_organisme, 2024)
        assert c.sal_fonct == 0
        # Les jours restent comptés (ils alimentent les tableaux RH).
        assert c.j_fonct == 10
        assert c.tot_fonct == 4000
        assert c.tot_invest == 1000

    def test_cout_salarial_saisi_manuellement(self, plan_finance):
        """#600 — saisie manuelle du coût salarial : c'est le montant saisi qui
        entre dans le budget, pas jours × coût jour."""
        from collections import defaultdict
        from decimal import Decimal
        from apps.plans.services_export_finance import (
            build_action_finance, poste_entry_factory,
        )
        op = plan_finance['op']
        op.cout_salarial_auto = False
        op.save(update_fields=['cout_salarial_auto'])
        OperationAnneeOrganisme.objects.filter(
            id_operation_annee__id_operation=op).update(
            cout_salarial=1800, cout_salarial_invest=450)

        af = build_action_finance(op, {}, defaultdict(poste_entry_factory))
        c = af.cell(plan_finance['org'].id_organisme, 2024)
        assert c.sal_fonct == Decimal('1800')       # et non 10 j × 300 €
        assert c.sal_invest == Decimal('450')
        assert c.j_fonct == 10
        assert c.tot_fonct == Decimal('2400')       # 1800 + 500 presta + 100 autres
        assert c.tot_invest == Decimal('700')       # 450 + 200 presta + 50 autres

    def test_cout_salarial_realise_saisi_manuellement(self, plan_finance):
        """#722 — coût salarial saisi : le RÉALISÉ est lui aussi saisi
        (`cout_salarial_realise`), il n'est plus calculé depuis les jours."""
        from collections import defaultdict
        from decimal import Decimal
        from apps.plans.models_operations import RealisationOperationAnneeOrganisme
        from apps.plans.services_export_finance import (
            build_action_finance, poste_entry_factory,
        )
        op = plan_finance['op']
        op.cout_salarial_auto = False
        op.save(update_fields=['cout_salarial_auto'])
        oao = OperationAnneeOrganisme.objects.get(
            id_operation_annee__id_operation=op, id_operation_annee__annee=2024)
        RealisationOperationAnneeOrganisme.objects.create(
            id_operation_annee_organisme=oao,
            cout_salarial_realise=1500, cout_salarial_invest_realise=300)

        af = build_action_finance(op, {}, defaultdict(poste_entry_factory))
        c = af.cell(plan_finance['org'].id_organisme, 2024)
        assert c.rsal_fonct == Decimal('1500')      # et non 8 j × 300 €
        assert c.rsal_invest == Decimal('300')
        assert c.rj_fonct == 8                      # les jours restent comptés

    def test_cout_salarial_realise_saisi_sur_lannee(self, plan_finance):
        """#722 — idem sans ventilation par organisme : saisie sur l'année."""
        from collections import defaultdict
        from decimal import Decimal
        from apps.plans.models_operations import RealisationOperationAnnee
        from apps.plans.services_export_finance import (
            build_action_finance, poste_entry_factory,
        )
        op = plan_finance['op']
        op.ventilation_mode = 'by_type_poste'
        op.cout_salarial_auto = False
        op.save(update_fields=['ventilation_mode', 'cout_salarial_auto'])
        OperationAnneeOrganisme.objects.filter(
            id_operation_annee__id_operation=op).delete()
        RealisationOperationAnnee.objects.filter(
            id_operation_annee__id_operation=op, id_operation_annee__annee=2024,
        ).update(cout_salarial_realise=1200)

        af = build_action_finance(op, {}, defaultdict(poste_entry_factory))
        assert af.year_total(2024).rsal_fonct == Decimal('1200')

    def test_code_action_pg_est_le_code_affichage(self, plan_finance):
        """#618 — la colonne « Code action PG » porte le code calculé (CS1…)."""
        from apps.plans.services_export_finance import build_plan_finance
        af = build_plan_finance(plan_finance['plan']).actions[0]
        assert af.code == 'CS1'

    def test_mode_none_non_ventile(self, plan_finance):
        """Une action en mode 'none' n'est pas ventilée par organisme (#607 Q3)."""
        from apps.plans.services_export_finance import build_action_finance, poste_entry_factory
        from collections import defaultdict
        op = plan_finance['op']
        op.ventilation_mode = 'none'
        op.save(update_fields=['ventilation_mode'])
        af = build_action_finance(op, {}, defaultdict(poste_entry_factory))
        assert af.is_org_ventilated is False

# ---------------------------------------------------------------------------
# Génération des classeurs
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestExportWorkbooks:
    def _load(self, content):
        return load_workbook(io.BytesIO(content))

    def test_fiche_action(self, plan_finance):
        from apps.plans.services_export_fiche_action import build_fiche_action_workbook
        wb = self._load(build_fiche_action_workbook(plan_finance['plan']))
        assert 'CS01' in wb.sheetnames
        ws = wb['CS01']
        labels = [ws.cell(r, 1).value for r in range(1, ws.max_row + 1)]
        # variante CS
        assert any(l == "Indicateur d'état" for l in labels)
        # prévisionnel uniquement (#607 Q4) : pas de ligne « réalisée »
        assert not any('réalisée' in (l or '').lower() for l in labels)
        # prestataire dans les deux blocs (#607 Q2)
        assert any('prestataire — investissement' in (l or '').lower() for l in labels)

    def test_budget_previsionnel(self, plan_finance):
        from apps.plans.services_export_budget_rh import build_budget_previsionnel_workbook
        wb = self._load(build_budget_previsionnel_workbook(plan_finance['plan']))
        assert any('TOTAL par poste de dépense' == s for s in wb.sheetnames)
        # une feuille par organisme gestionnaire
        assert any('Org Alpha' in s for s in wb.sheetnames)

    def test_budget_suivi_a_colonnes_prevu_realise(self, plan_finance):
        from apps.plans.services_export_budget_rh import build_budget_suivi_workbook
        wb = self._load(build_budget_suivi_workbook(plan_finance['plan']))
        ws = next(wb[s] for s in wb.sheetnames if 'Org Alpha' in s)
        row4 = [ws.cell(4, c).value for c in range(1, ws.max_column + 1)]
        # #794 — par année : prévu du plan de gestion, prévu ajusté, réalisé.
        assert 'Prévu PG' in row4 and 'Prévu ajusté' in row4 and 'Réalisé' in row4

    def test_rh_previsionnel(self, plan_finance):
        from apps.plans.services_export_budget_rh import build_rh_previsionnel_workbook
        wb = self._load(build_rh_previsionnel_workbook(plan_finance['plan']))
        assert 'RH par type de poste' in wb.sheetnames
        # 10 jours prévus en 2024 pour l'action, colonne TOTAL = 10
        ws = next(wb[s] for s in wb.sheetnames if 'Org Alpha' in s)
        data_row = [ws.cell(4, c).value for c in range(1, ws.max_column + 1)]
        # #618 — colonne « Code action PG » = code local du plan (et non le
        # champ libre `code_operation`)
        assert 'CS1' in data_row

    def test_budget_suivi_totaux_fonct_invest(self, plan_finance):
        """#618 — sous-totaux Fonctionnement / Investissement sur la feuille TOTAL."""
        from apps.plans.services_export_budget_rh import build_budget_suivi_workbook
        wb = self._load(build_budget_suivi_workbook(plan_finance['plan']))
        ws = wb['Total par type de dépense']
        labels = {ws.cell(r, 1).value: r for r in range(1, ws.max_row + 1)}
        assert 'TOTAL Fonctionnement' in labels
        assert 'TOTAL Investissement' in labels
        # colonnes TOTAL (prévu / réalisé) en fin de feuille
        c_prev, c_real = ws.max_column - 1, ws.max_column
        # fonctionnement 2024 : 3000 (salarial) + 500 (presta) + 100 (autres)
        assert ws.cell(labels['TOTAL Fonctionnement'], c_prev).value == '3 600'
        # réalisé : 8 jours × 300 €/j
        assert ws.cell(labels['TOTAL Fonctionnement'], c_real).value == '2 400'
        # investissement 2024 : 200 (presta) + 50 (autres)
        assert ws.cell(labels['TOTAL Investissement'], c_prev).value == '250'
        assert ws.cell(labels['TOTAL Investissement'], c_real).value == '0'
        # cohérence avec le TOTAL général
        assert ws.cell(labels['TOTAL'], c_prev).value == '3 850'


    def test_budget_suivi_sous_totaux_par_categorie(self, plan_finance):
        """#618 — les en-têtes de catégorie portent leur sous-total (plus de ligne vide)."""
        from apps.plans.services_export_budget_rh import build_budget_suivi_workbook
        wb = self._load(build_budget_suivi_workbook(plan_finance['plan']))
        ws = wb['Total par type de dépense']
        labels = {ws.cell(r, 1).value: r for r in range(1, ws.max_row + 1)}
        c_prev = ws.max_column - 1
        # Fonctionnement — Coût salarial 2024 = 10 j × 300 = 3000
        assert ws.cell(labels['► Fonctionnement — Coût salarial'], c_prev).value == '3 000'
        # Fonctionnement — autres coûts = 500 (presta) + 100 (autres) = 600
        assert ws.cell(labels['► Fonctionnement — autres coûts'], c_prev).value == '600'
        # Investissement — autres coûts = 200 (presta) + 50 (autres) = 250
        assert ws.cell(labels['► Investissement — autres coûts'], c_prev).value == '250'

    def test_rh_suivi(self, plan_finance):
        from apps.plans.services_export_budget_rh import build_rh_suivi_workbook
        wb = self._load(build_rh_suivi_workbook(plan_finance['plan']))
        assert 'Total par poste' in wb.sheetnames

    def test_word_et_arborescence(self, plan_finance):
        from apps.plans.services_export_word import build_plan_docx
        from apps.plans.services_export_arbo import build_presentation_workbook
        docx = build_plan_docx(plan_finance['plan'])
        assert docx[:2] == b'PK'      # conteneur zip Office
        wb = self._load(build_presentation_workbook(plan_finance['plan']))
        assert len(wb.sheetnames) >= 1

    def test_word_prefixe_numero_enjeu_et_olt(self, plan_arbo):
        """#628 — intitulés préfixés « Enjeu N : … » et « OLT N : … »."""
        from docx import Document
        from apps.plans.services_export_word import build_plan_docx
        doc = Document(io.BytesIO(build_plan_docx(plan_arbo['plan'])))
        texts = [p.text for p in doc.paragraphs]
        assert any(t.startswith('Enjeu 1 : ') for t in texts), texts
        assert any(t.startswith('OLT 1 : ') for t in texts), texts


# ---------------------------------------------------------------------------
# Export arborescence « de présentation » (#619 / #620)
# ---------------------------------------------------------------------------

def _find_row(ws, label, col=1):
    """Numéro de la première ligne dont la cellule `col` vaut `label`."""
    for r in range(1, ws.max_row + 1):
        if ws.cell(r, col).value == label:
            return r
    return None


def _row_values(ws, row):
    return [ws.cell(row, c).value for c in range(1, ws.max_column + 1)]


def _fill(ws, row, col):
    return ws.cell(row, col).fill.fgColor.rgb


@pytest.mark.django_db
class TestExportArborescencePresentation:
    """#619 / #620 — mise en forme et contenu du classeur d'arborescence."""

    def _sheet(self, plan):
        from apps.plans.services_export_arbo import build_presentation_workbook
        wb = load_workbook(io.BytesIO(build_presentation_workbook(plan)))
        return wb[wb.sheetnames[0]]

    # ---- #620 : colonnes et couleurs --------------------------------------

    def test_pas_de_colonne_niveau_exigence_en_face_des_facteurs(self, plan_arbo):
        """Le bloc bas commence par « Facteurs d'influence » (#620)."""
        ws = self._sheet(plan_arbo['plan'])
        b_h2 = _find_row(ws, "Facteurs d'influence")
        assert b_h2 is not None, "en-tête « Facteurs d'influence » absent"
        assert ws.cell(b_h2, 1).value == "Facteurs d'influence"
        assert ws.cell(b_h2, 2).value == "Pressions à gérer"
        # « Niveau d'exigence » ne subsiste que dans le bloc haut
        niveaux = [
            (r, c)
            for r in range(1, ws.max_row + 1)
            for c in range(1, 12)
            if (ws.cell(r, c).value or '') == "Niveau d'exigence"
        ]
        assert niveaux == [], f"colonne « Niveau d'exigence » résiduelle : {niveaux}"

    def test_couleurs_du_modele(self, plan_arbo):
        """Bandeaux bleu foncé, données « stratégie » en orange (#620)."""
        from apps.plans.services_export_arbo import (
            _C_ENJEU, _C_ETAT_DATA, _C_INFLU, _C_STRAT_DATA,
        )
        ws = self._sheet(plan_arbo['plan'])
        # bandeau « Influences sur l'enjeu » = même bleu foncé que « Enjeu »
        r_enjeu = _find_row(ws, "Enjeu")
        r_influ = _find_row(ws, "Influences sur l'enjeu")
        assert _fill(ws, r_enjeu, 1) == _C_ENJEU == _C_INFLU
        assert _fill(ws, r_influ, 1) == _C_INFLU
        # données facteur / pression : bleu clair (bloc « influences »), pas orange
        b_data = _find_row(ws, "Facteurs d'influence") + 1
        assert _fill(ws, b_data, 1) == _C_ETAT_DATA
        assert _fill(ws, b_data, 2) == _C_ETAT_DATA   # ancre de la fusion B:C
        # données « stratégie d'action » (objectifs opérationnels et suivantes) :
        # orange du modèle, plus rouge/rose
        assert _fill(ws, b_data, 4) == _C_STRAT_DATA
        assert _C_STRAT_DATA == 'FFFCD5B5', _C_STRAT_DATA

    # ---- #619 : grille de lecture et code action --------------------------

    def test_grille_a_une_colonne_unite(self, plan_arbo):
        """La grille de lecture porte une colonne « Unité » (#619)."""
        from apps.plans.services_export_arbo import GR_MET, GR_UNITE
        ws = self._sheet(plan_arbo['plan'])
        r = _find_row(ws, "Métriques", col=GR_MET)
        assert r is not None, "sous-en-tête « Métriques » de la grille absent"
        assert ws.cell(r, GR_UNITE).value == "Unité"
        # l'unité de la métrique apparaît en face de sa ligne
        unites = [ws.cell(rr, GR_UNITE).value
                  for rr in range(r + 1, r + 4)]
        assert '%' in unites, unites

    def test_grille_multibloc_dans_une_seule_case(self, plan_arbo):
        """Une métrique multi-blocs tient sur UNE ligne, blocs combinés par
        colonne de score dans la même cellule (#619)."""
        from apps.plans.services_export_arbo import GR_MET, GR_UNITE, GR_S1
        ws = self._sheet(plan_arbo['plan'])
        r = _find_row(ws, "Métriques", col=GR_MET)
        row = r + 1
        # une seule ligne de données pour la métrique
        assert ws.cell(row, GR_MET).value == 'Recouvrement'
        assert ws.cell(row, GR_UNITE).value == '%'
        # le bloc complémentaire ne crée plus de ligne « Hauteur » séparée
        assert 'Hauteur' not in (ws.cell(row + 1, GR_MET).value or '')
        # colonne score 1 : les deux blocs dans la MÊME cellule, sur deux lignes
        cell = ws.cell(row, GR_S1).value or ''
        assert 'surface' in cell.lower(), cell
        assert 'hauteur' in cell.lower(), cell
        assert '\n' in cell, cell

    def test_grille_seuils_sans_zeros_superflus(self, plan_arbo):
        """Les seuils reprennent les décimales saisies : « 10 », pas « 10.0000 » (#619)."""
        from apps.plans.services_export_arbo import GR_MET, GR_S1
        ws = self._sheet(plan_arbo['plan'])
        r = _find_row(ws, "Métriques", col=GR_MET)
        cell = ws.cell(r + 1, GR_S1).value or ''
        assert '.0000' not in cell, cell
        assert '10' in cell, cell   # score_1_sup=10 du bloc principal

    def test_grille_note_les_bornes_incluses_et_exclues(self, plan_arbo):
        """Les paliers gardent la notation par crochets de la saisie (#619).

        « 0 – 10 » ne disait pas de quel côté la borne appartenait : l'export
        doit écrire « [0 ; 10] » ou « [0 ; 10[ » comme l'écran de saisie, dans
        le bloc principal COMME dans les blocs complémentaires.
        """
        from apps.plans.models_indicateurs import Metrique
        from apps.plans.services_export_arbo import GR_MET, GR_S1, GR_S5
        met = plan_arbo['met']
        # borne haute du palier 1 exclue : la valeur 10 appartient au palier 2
        Metrique.objects.filter(pk=met.pk).update(score_1_sup_inclusive=False)
        met.score_blocks.update(score_1_sup_inclusive=False)

        ws = self._sheet(plan_arbo['plan'])
        r = _find_row(ws, "Métriques", col=GR_MET)
        s1 = ws.cell(r + 1, GR_S1).value or ''
        assert '[0 ; 10[' in s1, s1          # bloc principal (Surface)
        assert '[0 ; 5[' in s1, s1           # bloc complémentaire (Hauteur)
        assert '–' not in s1, s1             # plus d'ancienne notation « 0 – 10 »

        # Palier 5 : sa borne basse dépend du palier 4, pas de lui-même. Le
        # palier 4 étant inclusif par défaut, 90 lui appartient et le palier 5
        # démarre donc exclu.
        s5 = ws.cell(r + 1, GR_S5).value or ''
        assert ']90 ; 100]' in s5, s5

        # Et si le palier 4 devient exclusif, 90 bascule dans le palier 5.
        Metrique.objects.filter(pk=met.pk).update(score_4_sup_inclusive=False)
        ws = self._sheet(plan_arbo['plan'])
        r = _find_row(ws, "Métriques", col=GR_MET)
        assert '[90 ; 100]' in (ws.cell(r + 1, GR_S5).value or '')

    def test_grille_multibloc_reste_sur_une_ligne(self, plan_arbo):
        """Ajouter des blocs n'ajoute plus de lignes à la grille (#619) : ils sont
        empilés dans la même cellule, pas en lignes séparées."""
        from apps.plans.models_indicateurs import MetriqueScoreBlock
        from apps.plans.services_export_arbo import GR_MET, GR_S1
        met = plan_arbo['met']
        for pos in range(2, 6):   # 4 blocs de plus
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=pos, intitule=f'Bloc {pos}',
                logical_op='OR', score_1_inf=0, score_1_sup=pos)
        ws = self._sheet(plan_arbo['plan'])
        r = _find_row(ws, "Métriques", col=GR_MET)
        # toujours une seule ligne de données pour la métrique
        assert ws.cell(r + 1, GR_MET).value == 'Recouvrement'
        assert (ws.cell(r + 2, GR_MET).value or '') == ''
        # les 5 blocs empilés dans la cellule de score 1 (principal + 4 « Bloc N »)
        cell = ws.cell(r + 1, GR_S1).value or ''
        assert cell.count('\n') >= 4, cell

    def test_code_action_est_le_code_local_du_plan(self, plan_arbo):
        """La colonne « Code » porte le code calculé du plan (CS1…) — #619.

        L'action de la fixture n'a ni `code_operation` ni `numero_manuel` :
        la colonne restait vide.
        """
        ws = self._sheet(plan_arbo['plan'])
        h2 = _find_row(ws, "Code", col=8)
        codes = [ws.cell(r, 8).value for r in range(h2 + 1, h2 + 4)]
        assert 'CS1' in codes, codes

    # ---- doublons et alignement de la grille ------------------------------

    def _lignes_bloc_haut(self, ws):
        """Lignes de données du bloc haut (jusqu'à la ligne vide avant le bloc bas)."""
        debut = _find_row(ws, "Métriques", col=7) + 1
        fin = _find_row(ws, "Influences sur l'enjeu") - 1
        return range(debut, fin)

    def test_action_liee_a_la_metrique_et_a_l_indicateur_sort_une_fois(self, plan_arbo):
        """Le formulaire rattache toute action à son indicateur, même quand elle
        passe par une métrique (#367/#398) : l'export la sortait deux fois, la
        seconde sans métrique, ce qui décalait la grille de lecture."""
        met = plan_arbo['met']
        Operation.objects.filter(pk=plan_arbo['op'].pk).update(
            id_indicateur=met.id_indicateur)

        ws = self._sheet(plan_arbo['plan'])
        lignes = self._lignes_bloc_haut(ws)
        codes = [ws.cell(r, 8).value for r in lignes]
        assert codes.count('CS1') == 1, codes
        assert [ws.cell(r, 7).value for r in lignes] == ['Recouvrement']

    def test_action_rattachee_a_l_indicateur_seul_garde_sa_ligne(self, plan_arbo):
        """Une action rattachée à l'indicateur sans métrique sort toujours,
        sur une ligne sans métrique et sans grille en face."""
        from apps.plans.services_export_arbo import GR_MET
        met = plan_arbo['met']
        OperationFactory(
            id_indicateur=met.id_indicateur, libelle='Action sans métrique',
            id_categorie_action_reserve=plan_arbo['op'].id_categorie_action_reserve,
        )
        ws = self._sheet(plan_arbo['plan'])
        r = _find_row(ws, 'Action sans métrique', col=9)
        assert r is not None
        assert ws.cell(r, 7).value in (None, '')
        assert ws.cell(r, GR_MET).value in (None, '')

    def test_grille_alignee_sur_les_metriques(self, plan_arbo):
        """Chaque ligne de la grille est en face de sa métrique, même quand une
        métrique porte plusieurs actions (une ligne par action à gauche)."""
        from apps.plans.services_export_arbo import GR_MET
        met = plan_arbo['met']
        ind = met.id_indicateur
        cs = plan_arbo['op'].id_categorie_action_reserve
        hauteur = MetriqueFactory(id_indicateur=ind, nom_metrique='Hauteur')
        densite = MetriqueFactory(id_indicateur=ind, nom_metrique='Densité')
        OperationFactory(metriques=[hauteur], id_categorie_action_reserve=cs,
                         id_indicateur=ind)
        OperationFactory(metriques=[hauteur], id_categorie_action_reserve=cs,
                         id_indicateur=ind)
        OperationFactory(metriques=[densite], id_categorie_action_reserve=cs,
                         id_indicateur=ind)

        ws = self._sheet(plan_arbo['plan'])
        lignes = list(self._lignes_bloc_haut(ws))
        gauche = [ws.cell(r, 7).value for r in lignes]
        droite = [ws.cell(r, GR_MET).value for r in lignes]
        # « Hauteur » occupe deux lignes (deux actions) : la grille aussi
        assert gauche == ['Recouvrement', 'Hauteur', None, 'Densité'], gauche
        assert droite == gauche, droite
        r_hauteur = lignes[1]
        fusions = [str(m) for m in ws.merged_cells.ranges]
        col = get_column_letter(GR_MET)
        assert f'{col}{r_hauteur}:{col}{r_hauteur + 1}' in fusions, fusions

    # ---- #937 : indicateurs de réponse en face de leur action -------------

    def _reponse(self, action, nom, parent):
        """Indicateur de réponse de `action`, rangé sous le même niveau
        d'exigence que `parent` (comme `create-indicator`)."""
        from apps.plans.models_operations import CorOperationMetrique
        t_rep = _nomenclature('TYPE_INDICATEUR', 'REPONSE', 'Réponse')
        ind = IndicateurFactory(
            id_ne=parent.id_ne, type_indicateur=t_rep, nom_indicateur=nom)
        met = MetriqueFactory(id_indicateur=ind, nom_metrique='')
        CorOperationMetrique.objects.create(id_operation=action, id_metrique=met)
        return ind

    def test_indicateur_de_reponse_en_face_de_son_action(self, plan_arbo):
        """#937 — sous un même niveau d'exigence, chaque indicateur de réponse
        sort en face de SON action. La colonne réunissait tous ceux du niveau
        d'exigence dans une seule case fusionnée sur toutes ses lignes."""
        met = plan_arbo['met']
        ind = met.id_indicateur
        cs = plan_arbo['op'].id_categorie_action_reserve
        autre = MetriqueFactory(id_indicateur=ind, nom_metrique='Hauteur')
        MetriqueFactory(id_indicateur=ind, nom_metrique='Sans action')
        op2 = OperationFactory(metriques=[autre], id_categorie_action_reserve=cs,
                               libelle='Seconde action')
        self._reponse(plan_arbo['op'], 'Liste des espèces', ind)
        self._reponse(op2, 'Fait / pas fait', ind)

        ws = self._sheet(plan_arbo['plan'])
        lignes = list(self._lignes_bloc_haut(ws))
        assert [ws.cell(r, 7).value for r in lignes] == [
            'Recouvrement', 'Hauteur', 'Sans action']
        assert [ws.cell(r, 10).value or '' for r in lignes] == [
            'Liste des espèces', 'Fait / pas fait', '']
        # plus de fusion dans la colonne des indicateurs de réponse
        fusions_j = [str(m) for m in ws.merged_cells.ranges
                     if m.min_col <= 10 <= m.max_col
                     and lignes[0] <= m.min_row <= lignes[-1]]
        assert fusions_j == [], fusions_j

    def test_plusieurs_indicateurs_de_reponse_d_une_action(self, plan_arbo):
        """#937 — une action à deux indicateurs de réponse les porte tous les
        deux, dans sa case ; ils ne sortent pas en face d'une autre action."""
        met = plan_arbo['met']
        ind = met.id_indicateur
        cs = plan_arbo['op'].id_categorie_action_reserve
        autre = MetriqueFactory(id_indicateur=ind, nom_metrique='Hauteur')
        OperationFactory(metriques=[autre], id_categorie_action_reserve=cs)
        self._reponse(plan_arbo['op'], 'Liste des espèces', ind)
        self._reponse(plan_arbo['op'], 'Nombre de stations', ind)

        ws = self._sheet(plan_arbo['plan'])
        lignes = list(self._lignes_bloc_haut(ws))
        assert [ws.cell(r, 10).value or '' for r in lignes] == [
            'Liste des espèces ; Nombre de stations', '']

    def test_indicateur_de_reponse_dans_la_strategie_d_action(self, plan_arbo):
        """#937 — même règle dans le bloc « Stratégie d'action » : sous un
        résultat attendu, chaque indicateur de réponse est en face de son action."""
        from apps.plans.models_operations import CorOperationMetrique
        met_p = plan_arbo['met_pression']
        ind_p = met_p.id_indicateur
        cs = plan_arbo['op'].id_categorie_action_reserve
        autre = MetriqueFactory(id_indicateur=ind_p, nom_metrique='Largeur')
        OperationFactory(metriques=[met_p], id_categorie_action_reserve=cs,
                         libelle='Canaliser')
        op_b = OperationFactory(metriques=[autre], id_categorie_action_reserve=cs,
                                libelle='Fermer')
        t_rep = _nomenclature('TYPE_INDICATEUR', 'REPONSE', 'Réponse')
        rep = IndicateurFactory(id_resultat_attendu=ind_p.id_resultat_attendu,
                                id_ne=None, type_indicateur=t_rep,
                                nom_indicateur='Linéaire fermé')
        # l'indicateur répond à la SECONDE action : l'ancienne case fusionnée
        # l'affichait en face de la première
        CorOperationMetrique.objects.create(
            id_operation=op_b, id_metrique=MetriqueFactory(id_indicateur=rep))

        ws = self._sheet(plan_arbo['plan'])
        r_a = _find_row(ws, 'Canaliser', col=9)
        r_b = _find_row(ws, 'Fermer', col=9)
        assert ws.cell(r_a, 10).value in (None, '')
        assert ws.cell(r_b, 10).value == 'Linéaire fermé'

    def test_indicateur_de_reponse_sans_action_n_est_pas_affiche(self, plan_arbo):
        """#937 (retour du 16/12) — un indicateur de réponse qui n'a plus d'action
        (action supprimée, lien retiré) n'a plus de ligne à lui : l'écran ne le
        montre nulle part, et le classeur affichait une réponse sans action."""
        from apps.plans.models_operations import CorOperationMetrique
        met = plan_arbo['met']
        ind = met.id_indicateur
        orphelin = self._reponse(plan_arbo['op'], 'Indicateur orphelin', ind)
        CorOperationMetrique.objects.filter(
            id_metrique__id_indicateur=orphelin).delete()

        ws = self._sheet(plan_arbo['plan'])
        lignes = list(self._lignes_bloc_haut(ws))
        assert [ws.cell(r, 7).value for r in lignes] == ['Recouvrement']
        assert [ws.cell(r, 10).value or '' for r in lignes] == ['']
        assert _find_row(ws, 'Indicateur orphelin', col=10) is None

    def test_indicateur_de_reponse_d_une_action_supprimee_dans_la_strategie(self, plan_arbo):
        """#937 (retour du 16/12) — le cas de la capture : sous un résultat
        attendu, l'action d'un indicateur de réponse a été supprimée. Les
        actions restantes gardent leur ligne et leur réponse, et aucune ligne
        ne porte une réponse sans action."""
        met_p = plan_arbo['met_pression']
        ind_p = met_p.id_indicateur
        cs = plan_arbo['op'].id_categorie_action_reserve
        garde = OperationFactory(metriques=[met_p], id_categorie_action_reserve=cs,
                                 libelle='Suivre les pratiques')
        supprimee = OperationFactory(metriques=[met_p], id_categorie_action_reserve=cs,
                                     libelle='Co-construire les plans de pâturage')
        t_rep = _nomenclature('TYPE_INDICATEUR', 'REPONSE', 'Réponse')

        def reponse(action, nom):
            from apps.plans.models_operations import CorOperationMetrique
            rep = IndicateurFactory(
                id_resultat_attendu=ind_p.id_resultat_attendu, id_ne=None,
                type_indicateur=t_rep, nom_indicateur=nom)
            CorOperationMetrique.objects.create(
                id_operation=action,
                id_metrique=MetriqueFactory(id_indicateur=rep, nom_metrique=''))

        reponse(garde, 'Suivis réalisés')
        reponse(supprimee, 'Plans de pâturage co-construits')
        supprimee.delete()

        ws = self._sheet(plan_arbo['plan'])
        r_garde = _find_row(ws, 'Suivre les pratiques', col=9)
        assert ws.cell(r_garde, 10).value == 'Suivis réalisés'
        assert _find_row(ws, 'Plans de pâturage co-construits', col=10) is None
        # aucune ligne du classeur ne porte une réponse sans action en face
        sans_action = [
            ws.cell(r, 10).value for r in range(1, ws.max_row + 1)
            if ws.cell(r, 10).value and not ws.cell(r, 9).value
            and not str(ws.cell(r, 10).value).startswith('Indicateurs de réponse')
        ]
        assert sans_action == [], sans_action

    def test_action_sous_plusieurs_metriques_reponse_sur_chaque_ligne(self, plan_arbo):
        """#937 (retour du 04/12) — une action rattachée à des métriques de deux
        niveaux d'exigence sort sur deux lignes : son indicateur de réponse,
        rangé sous un seul des deux niveaux, est sur les deux lignes."""
        from tests.factories.enjeux import NiveauExigenceFactory
        met = plan_arbo['met']
        ind = met.id_indicateur
        ne2 = NiveauExigenceFactory(id_olt=ind.id_ne.id_olt, libelle='Second niveau')
        # Type posé : la fabrique tire parfois REPONSE, qui écarterait la ligne.
        ind2 = IndicateurFactory(id_ne=ne2, nom_indicateur='Autre indicateur',
                                 type_indicateur=None)
        met2 = MetriqueFactory(id_indicateur=ind2, nom_metrique='Surface en bon état')
        plan_arbo['op'].metriques.add(met2)
        self._reponse(plan_arbo['op'], 'Étude réalisée', ind)

        ws = self._sheet(plan_arbo['plan'])
        lignes = list(self._lignes_bloc_haut(ws))
        valeurs = {ws.cell(r, 7).value: ws.cell(r, 10).value or '' for r in lignes}
        assert valeurs == {'Recouvrement': 'Étude réalisée',
                           'Surface en bon état': 'Étude réalisée'}, valeurs



# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestExportEndpoints:
    ENDPOINTS = [
        'export-arborescence-presentation-xlsx',
        'export-fiches-actions-xlsx',
        'export-fiches-actions-docx',
        'export-plan-docx',
        'export-rh-previsionnel-xlsx',
        'export-rh-suivi-xlsx',
        'export-budget-previsionnel-xlsx',
        'export-budget-suivi-xlsx',
    ]

    def test_endpoints_return_file(self, api_client, plan_finance):
        api_client.force_authenticate(user=SuperAdminFactory())
        plan = plan_finance['plan']
        for ep in self.ENDPOINTS:
            resp = api_client.get(f'/api/plans/plans/{plan.id_pg}/{ep}/')
            assert resp.status_code == 200, ep
            assert resp['Content-Type'].startswith('application/vnd.openxmlformats'), ep
            content = b''.join(resp.streaming_content) if resp.streaming else resp.content
            assert content[:2] == b'PK', ep

    def test_endpoints_require_auth(self, api_client, plan_finance):
        plan = plan_finance['plan']
        resp = api_client.get(f'/api/plans/plans/{plan.id_pg}/export-budget-previsionnel-xlsx/')
        assert resp.status_code in (401, 403)

    def test_membre_non_referent_ne_peut_pas_exporter(self, api_client, plan_finance):
        """Un utilisateur simplement lié au plan (membre) consulte mais n'exporte pas."""
        plan = plan_finance['plan']
        membre = RoleFactory()
        CorRolePlan.objects.create(id_role=membre, plan_de_gestion=plan, referent=False)
        api_client.force_authenticate(user=membre)

        # Il voit bien le plan (lecture seule) …
        assert api_client.get(f'/api/plans/plans/{plan.id_pg}/').status_code == 200
        # … mais tous les exports lui sont refusés.
        for ep in self.ENDPOINTS + ['export-arborescence-xlsx', 'export-actions-xlsx']:
            resp = api_client.get(f'/api/plans/plans/{plan.id_pg}/{ep}/')
            assert resp.status_code == 403, ep

    def test_referent_du_plan_peut_exporter(self, api_client, plan_finance):
        plan = plan_finance['plan']
        referent = RoleFactory()
        plan.referents.add(referent)
        api_client.force_authenticate(user=referent)

        for ep in self.ENDPOINTS:
            resp = api_client.get(f'/api/plans/plans/{plan.id_pg}/{ep}/')
            assert resp.status_code == 200, ep


# ---------------------------------------------------------------------------
# Tableau de bord (#638) — mise en forme du tableau affiché
# ---------------------------------------------------------------------------

def _payload_tableau_bord():
    """
    Deux lignes minimales : un indicateur scoré et sa métrique.

    Les types de ligne sont ceux **réellement** émis par le tableau de bord
    (`normal` / `detail`) : un type inconnu ne recevait pas de trame, et le test
    passait donc à côté du défaut de coloration des sous-lignes (#638).
    """
    return {
        'titre': 'Tableau de bord — Plan test',
        'meta': [['Onglet', 'État'], ['Recherche', 'Balbuzard']],
        'entetes': ['Enjeu', 'Objectif', 'Niveau', 'Indicateur', 'Métrique',
                    '2024', 'Évaluation globale', 'Actions'],
        'lignes': [
            {'type': 'normal', 'cellules': [
                'Enjeu 1', 'OLT 1 : Objectif A', 'NE 1', 'Indicateur 1', '',
                {'t': 'Bon', 's': 'good'}, {'t': 'Très mauvais', 's': 'very-bad'}, 'CS01',
            ]},
            {'type': 'detail', 'cellules': [
                'Enjeu 1', 'OLT 1 : Objectif A', 'NE 1', 'Indicateur 1', 'Surface (ha)',
                {'t': 'Moyen', 's': 'neutral'}, '', '',
            ]},
        ],
    }


@pytest.mark.django_db
class TestExportGrilleAffichee:
    """
    Retour de recette : le tableau sortait en CSV, sans mise en forme. Le
    classeur doit reprendre les couleurs de l'interface — en-tête à la couleur
    de l'instance et cases de score à la palette du design system.
    """

    URL = '/api/plans/plans/{}/export-tableau-de-bord-xlsx/'

    def _workbook(self, api_client, plan, payload=None):
        resp = api_client.post(
            self.URL.format(plan.id_pg), payload or _payload_tableau_bord(), format='json')
        assert resp.status_code == 200
        assert resp['Content-Type'].startswith(
            'application/vnd.openxmlformats-officedocument')
        return load_workbook(io.BytesIO(resp.content))

    def test_colore_les_cases_de_score_avec_la_palette(self, api_client, plan_finance):
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._workbook(api_client, plan_finance['plan']).active

        entete = next(
            r for r in ws.iter_rows() if r[0].value == 'Enjeu'
        )
        ligne_indic = ws[entete[0].row + 1]
        ligne_metrique = ws[entete[0].row + 2]

        # 6e colonne = année 2024, 7e = évaluation globale.
        assert ligne_indic[5].value == 'Bon'
        assert ligne_indic[5].fill.fgColor.rgb == 'FF82DB8A'        # good
        assert ligne_indic[6].fill.fgColor.rgb == 'FFFF7579'        # very-bad
        assert ligne_metrique[5].fill.fgColor.rgb == 'FFF7D35C'     # neutral

    def test_sous_ligne_metrique_garde_sa_trame_hors_score(self, api_client, plan_finance):
        """
        La couleur de score prime sur la trame de la sous-ligne (#638), mais
        seulement là où il y a un score : les colonnes d'identification gardent
        le beige qui rattache la métrique à son indicateur.
        """
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._workbook(api_client, plan_finance['plan']).active

        entete = next(r for r in ws.iter_rows() if r[0].value == 'Enjeu')
        ligne_metrique = ws[entete[0].row + 2]
        assert ligne_metrique[4].value == 'Surface (ha)'
        assert ligne_metrique[4].fill.fgColor.rgb == 'FFF8F5F1'     # trame beige

    def test_entete_a_la_couleur_de_l_instance(self, api_client, plan_finance):
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._workbook(api_client, plan_finance['plan']).active

        entete = next(r for r in ws.iter_rows() if r[0].value == 'Enjeu')
        assert entete[0].fill.fgColor.rgb == 'FF025359'
        assert entete[0].font.color.rgb == 'FFFFFFFF'
        assert entete[0].font.bold

    def test_reprend_le_titre_et_le_rappel_des_filtres(self, api_client, plan_finance):
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._workbook(api_client, plan_finance['plan']).active

        valeurs = [c.value for col in ws.iter_cols(min_col=1, max_col=2) for c in col]
        assert 'Tableau de bord — Plan test' in valeurs
        assert 'Balbuzard' in valeurs

    def test_case_sans_score_reste_incolore(self, api_client, plan_finance):
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._workbook(api_client, plan_finance['plan']).active

        entete = next(r for r in ws.iter_rows() if r[0].value == 'Enjeu')
        # Évaluation globale de la ligne métrique : vide, donc pas d'aplat de score.
        case = ws[entete[0].row + 2][6]
        assert case.value in (None, '')
        assert case.fill.fgColor.rgb != 'FF82DB8A'

    def test_exportable_meme_quand_le_plan_est_valide(self, api_client, plan_finance):
        """
        Le POST ne modifie pas le plan : le verrou « hors brouillon » (#248) ne
        doit pas l'intercepter, sinon aucun plan validé ne serait exportable —
        or c'est justement l'état dans lequel on lit un tableau de bord.
        """
        plan = plan_finance['plan']
        plan.statut = 'valide'
        plan.save(update_fields=['statut'])
        api_client.force_authenticate(user=SuperAdminFactory())

        resp = api_client.post(
            self.URL.format(plan.id_pg), _payload_tableau_bord(), format='json')
        assert resp.status_code == 200

    def test_membre_non_referent_ne_peut_pas_exporter(self, api_client, plan_finance):
        plan = plan_finance['plan']
        membre = RoleFactory()
        CorRolePlan.objects.create(id_role=membre, plan_de_gestion=plan, referent=False)
        api_client.force_authenticate(user=membre)

        resp = api_client.post(
            self.URL.format(plan.id_pg), _payload_tableau_bord(), format='json')
        assert resp.status_code == 403


@pytest.mark.django_db
class TestExportSuiviActions:
    """
    Retour de recette #637 : le total du groupe ouvrait le tableau, son libellé
    logé dans la colonne « Code », et rien ne le distinguait des autres lignes.
    """

    URL = '/api/plans/plans/{}/export-suivi-actions-xlsx/'

    PAYLOAD = {
        'titre': 'Suivi des actions — Plan test',
        'onglet': 'Budget',
        'meta': [['Onglet', 'Budget']],
        'entetes': ['Organisme', 'Code', 'Code opération', 'Action',
                    'Enjeu', 'Catégorie', 'Priorité', 'Total (€)', 'Jours'],
        'formats': [None, None, None, None, None, None, None, 'euro', None],
        'lignes': [
            {'cellules': ['Org Alpha', 'CS1', 'CAM-SE01', 'Action A',
                          'Enjeu 1', 'Connaissance', 'Priorité 1', 1200, 12.5]},
            {'type': 'total',
             'cellules': ['Total Org Alpha', '', '', '', '', '', '', 1200, 12.5]},
        ],
    }

    def _sheet(self, api_client, plan):
        resp = api_client.post(self.URL.format(plan.id_pg), self.PAYLOAD, format='json')
        assert resp.status_code == 200
        return load_workbook(io.BytesIO(resp.content)).active

    def test_ligne_de_total_detachee_du_reste(self, api_client, plan_finance):
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._sheet(api_client, plan_finance['plan'])

        entete = next(r for r in ws.iter_rows() if r[0].value == 'Organisme')
        action, total = ws[entete[0].row + 1], ws[entete[0].row + 2]

        assert action[0].value == 'Org Alpha'
        assert not action[0].fill.fill_type or action[0].fill.fgColor.rgb != 'FFC0E3CF'
        # Le total porte l'aplat vert pâle réservé aux synthèses, et son libellé
        # est dans la colonne « Organisme », pas dans « Code ».
        assert total[0].fill.fgColor.rgb == 'FFC0E3CF'
        assert total[0].value == 'Total Org Alpha'
        assert total[1].value in (None, '')
        assert total[0].font.bold

    def test_montants_ecrits_comme_des_nombres(self, api_client, plan_finance):
        """Un montant en texte ne se somme pas dans le tableur : il doit rester numérique."""
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._sheet(api_client, plan_finance['plan'])

        entete = next(r for r in ws.iter_rows() if r[0].value == 'Organisme')
        assert ws[entete[0].row + 1][7].value == 1200
        assert isinstance(ws[entete[0].row + 1][7].value, (int, float))

    def test_montant_entier_affiche_un_euro_sans_virgule_finale(
            self, api_client, plan_finance):
        """
        Retour de recette #644 : un montant entier sortait « 12 345, » — le
        tableur affiche le séparateur décimal même quand rien ne suit. Un
        entier n'a donc pas de décimales dans son format, et une colonne de
        montants porte son « € ».
        """
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._sheet(api_client, plan_finance['plan'])

        entete = next(r for r in ws.iter_rows() if r[0].value == 'Organisme')
        for ligne in (entete[0].row + 1, entete[0].row + 2):   # action ET total
            fmt = ws[ligne][7].number_format
            assert '€' in fmt
            assert '.' not in fmt

    def test_les_jours_gardent_leurs_decimales_et_restent_sans_euro(
            self, api_client, plan_finance):
        """Une colonne non monétaire n'hérite pas du « € », et 12,5 jours
        conservent leur décimale."""
        api_client.force_authenticate(user=SuperAdminFactory())
        ws = self._sheet(api_client, plan_finance['plan'])

        entete = next(r for r in ws.iter_rows() if r[0].value == 'Organisme')
        fmt = ws[entete[0].row + 1][8].number_format
        assert '€' not in fmt
        assert '.' in fmt

    def test_membre_non_referent_ne_peut_pas_exporter(self, api_client, plan_finance):
        plan = plan_finance['plan']
        membre = RoleFactory()
        CorRolePlan.objects.create(id_role=membre, plan_de_gestion=plan, referent=False)
        api_client.force_authenticate(user=membre)

        resp = api_client.post(self.URL.format(plan.id_pg), self.PAYLOAD, format='json')
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# #642 — Export d'UNE fiche action depuis sa page de visualisation
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestExportFicheActionEndpoint:
    """GET /api/plans/operations/{id}/export-fiche-xlsx/"""

    def _url(self, op):
        return f'/api/plans/operations/{op.id_operation}/export-fiche-xlsx/'

    def test_exporte_un_classeur_avec_le_seul_onglet_de_l_action(self, api_client, plan_finance):
        api_client.force_authenticate(user=SuperAdminFactory())
        resp = api_client.get(self._url(plan_finance['op']))

        assert resp.status_code == 200
        assert resp['Content-Type'].startswith('application/vnd.openxmlformats')
        assert 'fiche-action-CS01.xlsx' in resp['Content-Disposition']

        wb = load_workbook(io.BytesIO(resp.content))
        assert wb.sheetnames == ['CS01']
        ws = wb['CS01']
        labels = [ws.cell(r, 1).value for r in range(1, ws.max_row + 1)]
        # Même rendu que l'export « fiches action » du plan (variante CS).
        assert any(l == "Indicateur d'état" for l in labels)

    def test_requiert_authentification(self, api_client, plan_finance):
        resp = api_client.get(self._url(plan_finance['op']))
        assert resp.status_code in (401, 403)

    def test_membre_non_referent_ne_peut_pas_exporter(self, api_client, plan_finance):
        """La lecture seule (#610) n'ouvre pas les exports."""
        membre = RoleFactory()
        CorRolePlan.objects.create(
            id_role=membre, plan_de_gestion=plan_finance['plan'], referent=False)
        api_client.force_authenticate(user=membre)

        resp = api_client.get(self._url(plan_finance['op']))
        assert resp.status_code == 403

    def test_referent_du_plan_peut_exporter(self, api_client, plan_finance):
        referent = RoleFactory()
        plan_finance['plan'].referents.add(referent)
        api_client.force_authenticate(user=referent)

        resp = api_client.get(self._url(plan_finance['op']))
        assert resp.status_code == 200
        assert resp.content[:2] == b'PK'


# ---------------------------------------------------------------------------
# #662 — Fiches action au format Word (même contenu que la fiche Excel)
# ---------------------------------------------------------------------------

def _docx_text(content):
    """Tout le texte d'un .docx : paragraphes puis cellules des tableaux."""
    from docx import Document
    doc = Document(io.BytesIO(content))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return doc, "\n".join(parts)


@pytest.mark.django_db
class TestExportFichesActionWord:
    """GET /api/plans/plans/{id}/export-fiches-actions-docx/ et
    GET /api/plans/operations/{id}/export-fiche-docx/"""

    DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

    def _plan_url(self, plan):
        return f'/api/plans/plans/{plan.id_pg}/export-fiches-actions-docx/'

    def _op_url(self, op):
        return f'/api/plans/operations/{op.id_operation}/export-fiche-docx/'

    def test_document_du_plan_reprend_le_contenu_de_la_fiche_excel(self, api_client, plan_finance):
        plan_finance['op'].libelle = 'Suivi des chiroptères'
        plan_finance['op'].save()
        api_client.force_authenticate(user=SuperAdminFactory())

        resp = api_client.get(self._plan_url(plan_finance['plan']))

        assert resp.status_code == 200
        assert resp['Content-Type'] == self.DOCX
        assert 'fiches-actions-' in resp['Content-Disposition']
        assert resp['Content-Disposition'].endswith('.docx')
        _, texte = _docx_text(resp.content)
        # En-tête et les quatre parties de la fiche Excel
        assert 'Suivi des chiroptères' in texte
        # Code local calculé dans le plan, comme la fiche Excel (#626)
        assert 'Code action (local)' in texte and 'CS1' in texte
        for section in ("1) Cadre de l'action", "2) Détails de l'opération",
                        "3) Détail du volet administratif et financier de l'opération",
                        "4) Indicateurs de réponse"):
            assert section in texte, section
        # Variante CS du cadre
        assert "Indicateur d'état" in texte
        assert "Niveau d'exigence" in texte
        # Volet financier prévisionnel (fixture : 10 j × 300 €, prestataire 500 €)
        assert 'Org Alpha' in texte
        assert 'Programmation annuelle' in texte
        assert '2024' in texte and '2026' in texte
        assert '3 000 €' in texte.replace('\u202f', ' ').replace('\xa0', ' ')
        assert 'Programmation mensuelle' in texte

    def test_une_page_par_action(self, api_client, plan_finance):
        """Deux actions → deux fiches, la seconde commence sur une nouvelle page."""
        from docx.enum.text import WD_BREAK
        autre = OperationFactory(
            metriques=list(plan_finance['op'].metriques.all()),
            libelle='Animation nature', code_operation='PA01')
        api_client.force_authenticate(user=SuperAdminFactory())

        resp = api_client.get(self._plan_url(plan_finance['plan']))

        doc, texte = _docx_text(resp.content)
        assert 'Animation nature' in texte and 'Opération' in texte
        sauts = [r for p in doc.paragraphs for r in p.runs
                 if any(br.get('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type') == 'page'
                        for br in r._r.findall('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}br'))]
        assert len(sauts) == 1
        assert autre.pk

    def test_une_seule_fiche_depuis_la_page_de_l_action(self, api_client, plan_finance):
        OperationFactory(metriques=list(plan_finance['op'].metriques.all()),
                         libelle='Animation nature', code_operation='PA01')
        api_client.force_authenticate(user=SuperAdminFactory())

        resp = api_client.get(self._op_url(plan_finance['op']))

        assert resp.status_code == 200
        assert resp['Content-Type'] == self.DOCX
        assert 'fiche-action-CS01.docx' in resp['Content-Disposition']
        _, texte = _docx_text(resp.content)
        assert 'Code action (local)' in texte
        assert 'Animation nature' not in texte

    def test_membre_non_referent_ne_peut_pas_exporter_la_fiche(self, api_client, plan_finance):
        membre = RoleFactory()
        CorRolePlan.objects.create(
            id_role=membre, plan_de_gestion=plan_finance['plan'], referent=False)
        api_client.force_authenticate(user=membre)

        assert api_client.get(self._op_url(plan_finance['op'])).status_code == 403

    def test_referent_du_plan_peut_exporter_la_fiche(self, api_client, plan_finance):
        referent = RoleFactory()
        plan_finance['plan'].referents.add(referent)
        api_client.force_authenticate(user=referent)

        resp = api_client.get(self._op_url(plan_finance['op']))
        assert resp.status_code == 200
        assert resp.content[:2] == b'PK'

    def test_plan_sans_action(self, api_client):
        api_client.force_authenticate(user=SuperAdminFactory())
        resp = api_client.get(self._plan_url(PlanGestionFactory()))
        assert resp.status_code == 200
        _, texte = _docx_text(resp.content)
        assert "Ce plan ne contient pas encore d'action." in texte
