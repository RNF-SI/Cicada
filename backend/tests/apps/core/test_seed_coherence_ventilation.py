"""
#763 — Jeu d'essai : des plans et des actions conformes aux règles actuelles.

Une donnée seedée qui ne respecte plus les règles de saisie rend la recette
illisible : on ne sait plus si un défaut est un bug ou une donnée ancienne. Ce
test relance le jeu d'essai complet (deux fois : il doit rester idempotent) et
passe chaque action au crible des règles de la programmation et du suivi :

- « aucune ventilation » : un seul temps de travail total (#759) ;
- temps décliné par poste si et seulement si la programmation l'est (#735) ;
- pas d'investissement sans type de budget (#735, retour 21/10) ;
- coûts détaillés ↔ composants stockés, enveloppes sinon (#600 / #735) ;
- coût salarial stocké seulement quand il est saisi (#600 / #722 / #741) ;
- temps réalisé par poste selon la déclinaison du suivi (#760) ;
- programmation globale : une ligne de période, des années sans montant (#735) ;
- suivis : rattachés à une action CS, du même type d'action, avec protocole (#715) ;
- emprise réalisée distincte de la prévue sur les suivis saisis (carte #727) ;
- types d'action de Gestref V1, le référentiel des instances (seeder `types_action`).

Il vérifie aussi que les plans composites couvrent les combinaisons attendues.
"""
from datetime import date
from decimal import Decimal

import pytest
from django.core.management import call_command

from apps.core.management.commands.seeders.plans_conserves_seeder import (
    PLANS as PLANS_CONSERVES,
)
from apps.core.models import Nomenclature
from apps.plans.access import plan_operation_ids
from apps.plans.models import PlanGestion
from apps.plans.models_operations import (
    CorOperationTypeAction, Operation, OperationAnnee, OperationAnneeOrganisme,
    RealisationOperationAnnee, RealisationOperationAnneeOrganisme, SuiviInventaire,
)
from apps.plans.models_referentiel import AppariementTypeAction
from apps.plans.referentiel_actions import version_courante
from apps.plans.rh_total import est_temps_total_unique
from apps.plans.serializers_operations import OperationCreateSerializer
from tests.factories.enjeux import (
    EnjeuFactory, IndicateurFactory, MetriqueFactory, NiveauExigenceFactory,
    ObjectifLongTermeFactory, OperationFactory, SuiviInventaireFactory,
)
from tests.factories.plans import PlanGestionFactory

pytestmark = [pytest.mark.django_db]

#: #794 (retour 13/11) — réglages propres à l'année en cours de CS1, par plan
#: « Ventilation validée — … » (les deux autres plans gardent ceux de l'action).
REGLAGES_CS1_ANNEE = {
    'aucune ventilation': {'declinaison_par_type_cout': True},
    'par organisme': {'declinaison_par_type_cout': True},
    'par type de budget': {'declinaison_par_poste': True},
    'par type de budget et type de poste': {'cout_salarial_auto': False},
}

ORG_MODES = ('by_org', 'by_org_type', 'by_org_type_poste')
TYPE_MODES = ('by_type', 'by_org_type', 'by_type_poste', 'by_org_type_poste')
ENVELOPPES = ('budget_fonctionnement', 'budget_investissement')
COMPOSANTS = ('cout_salarial', 'cout_salarial_invest', 'cout_stage', 'cout_prestataire',
              'autre_cout', 'cout_prestataire_invest', 'autre_cout_invest')
INVEST = ('budget_investissement', 'cout_salarial_invest', 'cout_prestataire_invest',
          'autre_cout_invest')
SALARIAL = ('cout_salarial', 'cout_salarial_invest')

PLAN_COMPOSITE_PROG = 'Ventilation composite — programmation'
PLAN_COMPOSITE_SUIVI = 'Ventilation composite — suivi'


def _seed():
    call_command('import_nomenclatures', verbosity=0)
    call_command('seed_testdata', verbosity=0)


def _actions(plan):
    return [o for o in Operation.objects.all() if o.get_plan_de_gestion() == plan]


def _rempli(obj, champ):
    return getattr(obj, champ, None) not in (None, 0)


def _action_d_un_vrai_utilisateur():
    """Action hors jeu d'essai, volontairement non conforme (suivi sur une
    action qui n'est pas CS) : le seed ne doit pas y toucher."""
    plan = PlanGestionFactory(nom="Plan d'un vrai utilisateur")
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=NiveauExigenceFactory(
        id_olt=ObjectifLongTermeFactory(id_enjeu=EnjeuFactory(id_pg=plan)))))
    non_cs = Nomenclature.objects.filter(
        id_type__mnemonique='TYPE_ACTION').exclude(cd_nomenclature__startswith='CS').exclude(
        mnemonique__startswith='CS').first()
    return OperationFactory(metriques=[metrique], id_type_action=non_cs,
                            id_suivi=SuiviInventaireFactory(), code_operation='HORS-SEED-01')


def incoherences(operations):
    """Écarts aux règles actuelles, une ligne lisible par écart."""
    ecarts = []
    for op in operations:
        plan = op.get_plan_de_gestion()
        nom = f"{plan.nom if plan else '—'} / {op.code_operation or op.libelle}"
        mode = op.ventilation_mode or 'none'

        def ecart(regle):
            ecarts.append(f"{regle} : {nom}")

        annees = list(OperationAnnee.tous.filter(id_operation=op))
        globales = [a for a in annees if a.annee is None]
        if bool(globales) != op.programmation_globale:
            ecart("programmation globale sans sa ligne de période (ou l'inverse)")
        par_poste = op.temps_par_poste()
        for a in annees:
            orgs = list(OperationAnneeOrganisme.objects.filter(id_operation_annee=a))
            porteurs = [a, *orgs]
            rh = list(a.rh_lignes.all())
            if op.programmation_globale and a.annee is not None and (
                    rh or any(_rempli(x, c) for x in porteurs for c in ('budget', *ENVELOPPES, *COMPOSANTS))):
                ecart("programmation globale avec des montants annuels")
            if est_temps_total_unique(op) and (
                    len(rh) > 1 or any(ligne.id_poste_id or ligne.id_organisme_id for ligne in rh)):
                ecart("« aucune ventilation » : plusieurs lignes de temps (#759)")
            if par_poste and any(ligne.id_poste_id is None for ligne in rh):
                ecart("temps décliné par poste avec une ligne sans poste")
            if not par_poste and any(ligne.id_poste_id for ligne in rh):
                ecart("temps saisi par poste sans déclinaison par poste")
            if mode not in TYPE_MODES and (
                    any(_rempli(x, c) for x in porteurs for c in INVEST)
                    or any(ligne.categorie_depense == 'investissement' for ligne in rh)):
                ecart("investissement sans type de budget")
            if mode not in ORG_MODES and any(
                    _rempli(o, c) for o in orgs for c in (*ENVELOPPES, *COMPOSANTS)):
                ecart("montants par organisme hors mode par organisme")
            if op.declinaison_par_type_cout and any(_rempli(x, c) for x in porteurs for c in ENVELOPPES):
                ecart("coûts détaillés mais enveloppes stockées")
            if not op.declinaison_par_type_cout and any(_rempli(x, c) for x in porteurs for c in COMPOSANTS):
                ecart("composants de coût stockés sans déclinaison par type de coût")
            if op.cout_salarial_auto and any(_rempli(x, c) for x in porteurs for c in SALARIAL):
                ecart("coût salarial stocké alors qu'il est calculé")

            realisation = RealisationOperationAnnee.objects.filter(id_operation_annee=a).first()
            if realisation is None:
                continue
            reel = list(realisation.rh_lignes.all())
            poste_reel = op.get_declinaison_par_poste_realise()
            if poste_reel and any(ligne.id_poste_id is None for ligne in reel):
                ecart("temps réalisé par poste avec une ligne sans poste (#760)")
            if not poste_reel and any(ligne.id_poste_id for ligne in reel):
                ecart("temps réalisé par poste sans déclinaison au suivi (#760)")
            if not poste_reel and est_temps_total_unique(op) and len(reel) > 1:
                ecart("« aucune ventilation » : plusieurs lignes de temps réalisé (#759)")
            if mode not in TYPE_MODES and any(ligne.categorie_depense == 'investissement' for ligne in reel):
                ecart("temps réalisé en investissement sans type de budget")
            if op.get_cout_salarial_auto_realise() and any(
                    _rempli(realisation, f'{c}_realise') for c in SALARIAL):
                ecart("coût salarial réalisé stocké alors qu'il est calculé (#722)")

        suivi = op.id_suivi
        if suivi is not None:
            # Même règle que le serveur : le type d'action fait foi.
            if not OperationCreateSerializer._accepte_un_suivi(op.id_type_action):
                ecart("suivi rattaché à une action qui n'est pas CS (#715)")
            if suivi.id_type_action_id != op.id_type_action_id:
                ecart("suivi d'un autre type d'action que son action (#715)")
            if not suivi.protocoles.exists():
                ecart("suivi sans protocole")
    return ecarts


def test_jeu_d_essai_coherent_et_idempotent():
    _seed()
    nb_operations = Operation.objects.count()
    hors_seed = _action_d_un_vrai_utilisateur()
    _seed()
    assert Operation.objects.count() == nb_operations + 1

    # Une instance de recette porte aussi les plans de vrais utilisateurs.
    hors_seed.refresh_from_db()
    assert hors_seed.id_suivi_id is not None

    # Les plans conservés sont recopiés tels que saisis en recette (un suivi
    # sans protocole y est permis, comme à l'écran) : hors de ces règles.
    conserves = set()
    for plan in PlanGestion.objects.filter(nom__in=[d['nom'] for d in PLANS_CONSERVES]):
        conserves |= plan_operation_ids(plan)
    assert conserves
    assert incoherences(
        Operation.objects.exclude(pk=hors_seed.pk).exclude(pk__in=conserves)) == []

    # Gestref V1 en service, et aucun type d'une autre version (rien « à actualiser »).
    assert version_courante().code == 'GESTREF_V1'
    perime = {'id_type_action__actif': False}
    assert not Operation.objects.exclude(pk=hors_seed.pk).filter(**perime).exists()
    assert not SuiviInventaire.objects.exclude(pk=hors_seed.id_suivi_id).filter(**perime).exists()
    assert not CorOperationTypeAction.objects.filter(**perime).exists()
    assert not AppariementTypeAction.objects.filter(**perime).exists()

    # Composite de programmation : toutes les variantes dans un même plan.
    prog = PlanGestion.objects.get(nom=PLAN_COMPOSITE_PROG)
    assert prog.statut == 'draft'
    ops = _actions(prog)
    assert {o.ventilation_mode for o in ops} == {
        'none', 'by_org', 'by_type', 'by_org_type', 'by_type_poste', 'by_org_type_poste'}
    assert {o.declinaison_par_type_cout for o in ops} == {True, False}
    assert {o.cout_salarial_auto for o in ops if o.declinaison_par_type_cout} == {True, False}
    assert {o.programmation_globale for o in ops} == {True, False}
    assert {o.temps_par_poste() for o in ops} == {True, False}
    # #773 — coûts détaillés sans déclinaison par type de poste (coût salarial saisi).
    sans_poste = [o for o in ops if o.declinaison_par_type_cout and not o.temps_par_poste()]
    assert sans_poste and all(not o.cout_salarial_auto for o in sans_poste)

    # Composite de suivi : plan validé, réglages du suivi ≠ programmation.
    suivi = PlanGestion.objects.get(nom=PLAN_COMPOSITE_SUIVI)
    assert suivi.statut == 'valide'
    ops = _actions(suivi)
    assert any(not o.temps_par_poste() and o.get_declinaison_par_poste_realise() for o in ops)
    assert any(not o.declinaison_par_type_cout and o.get_declinaison_par_type_cout_realise() for o in ops)
    assert any(
        o.declinaison_par_type_cout and not o.get_cout_salarial_auto_realise() and (
            RealisationOperationAnnee.objects.filter(
                id_operation_annee__id_operation=o, cout_salarial_realise__gt=0).exists()
            or RealisationOperationAnneeOrganisme.objects.filter(
                id_operation_annee_organisme__id_operation_annee__id_operation=o,
                cout_salarial_realise__gt=0).exists())
        for o in ops)
    # #727 — la carte de la fiche de suivi montre prévu et réalisé.
    reels = RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation__in=ops, geom_realisee__isnull=False)
    assert reels.exists()
    assert all(not r.geom_realisee.equals(r.id_operation_annee.id_operation.geom) for r in reels)
    # #761 — une action sans réglage ni suivi, qui se verra proposer ceux du plan.
    assert any(not o.reglages_suivi_definis() and not RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation=o).exists() for o in ops)
    # Années saisies, partielles et non saisies.
    annee = date.today().year
    saisies = {
        y: {o.pk for o in ops if RealisationOperationAnnee.objects.filter(
            id_operation_annee__id_operation=o, id_operation_annee__annee=y).exists()}
        for y in range(annee - 2, annee + 1)
    }
    programmees = {
        y: {o.pk for o in ops if OperationAnnee.objects.filter(id_operation=o, annee=y).exists()}
        for y in saisies
    }
    assert any(saisies[y] and saisies[y] == programmees[y] for y in saisies)
    assert any(saisies[y] and saisies[y] < programmees[y] for y in saisies)

    # #794 — planification annuelle ajustée de l'année en cours, même scénario
    # dans les 6 plans validés (rejouer le seed ne la double pas) : CS1 revue
    # à +10 %, IP1 reportée en année + 1 (suite décalée), PA1 à revoir.
    from apps.plans.models_planification import AjustementAnnuel
    from apps.plans.planification_annuelle import Planification
    from apps.plans.services_export_finance import plan_operations
    valides = PlanGestion.objects.filter(nom__startswith='Ventilation validée — ')
    assert valides.count() == 6
    resumes = set()
    for plan in valides:
        operations = plan_operations(plan)
        planif = Planification(plan, operations)
        par = {o.code_operation.rsplit('-', 1)[-1]: o.pk for o in operations}
        assert AjustementAnnuel.objects.filter(
            id_operation__in=operations, annee=annee).count() == 2
        cs = planif.resume(par['CS1'], planif.effectif(par['CS1'], annee))
        cs_pg = planif.resume(par['CS1'], planif.pg(par['CS1'], annee))
        assert cs['budget'] == (cs_pg['budget'] * Decimal('1.10')).quantize(Decimal('0.01'))
        assert planif.effectif(par['IP1'], annee)['statut'] == 'reportee'
        assert planif.reports_entrants(par['IP1'], annee + 1) == [{'annee': annee, 'partiel': False}]
        assert planif.ajustement(par['PA1'], annee) is None
        resumes.add((cs['budget'], cs['jours']))
        # Retour 13/11 — réglages propres à l'année, totaux inchangés : CS1 est
        # détaillée par type de coût (sans ventilation, par organisme), par poste
        # (par type de budget), à coût salarial saisi (type de budget + poste).
        contenu = planif.effectif(par['CS1'], annee)
        reglages = {nom: contenu[nom] for nom in (
            'declinaison_par_type_cout', 'declinaison_par_poste', 'cout_salarial_auto')}
        attendu = REGLAGES_CS1_ANNEE.get(plan.nom.removeprefix('Ventilation validée — '), {})
        assert {k: v for k, v in reglages.items() if v is not None} == attendu, plan.nom
        if attendu.get('declinaison_par_type_cout'):
            # L'enveloppe est passée en « autres coûts » là où elle compte :
            # sur les organismes (ventilation par organisme), sinon l'année.
            seaux = contenu['organismes'] or [contenu]
            assert not any(x.get('budget_fonctionnement') or x.get('budget') for x in seaux)
            assert any(x.get('autre_cout') for x in seaux)
        if attendu.get('declinaison_par_poste'):
            assert contenu['rh_lignes'] and all(l['id_poste'] for l in contenu['rh_lignes'])
    assert len(resumes) == 1

    # #803 — un seul suivi par rang : deux chaînes v1 → v2 au même rang.
    def _suivi(plan, fin_du_code):
        op = Operation.objects.get(
            pk__in=plan_operation_ids(plan), code_operation__endswith=fin_du_code)
        return dict(RealisationOperationAnnee.objects.filter(
            id_operation_annee__id_operation=op).values_list(
                'id_operation_annee__annee', 'commentaires'))

    prefixe = 'Suivi entre versions — '
    assert PlanGestion.objects.filter(nom__startswith=prefixe).count() == 4  # idempotent
    a1 = PlanGestion.objects.get(nom=f'{prefixe}à valider (v1)')
    a2 = PlanGestion.objects.get(nom=f'{prefixe}à valider (v2)')
    assert (a1.statut, a2.statut, a2.plan_parent_id) == ('valide', 'draft', a1.pk)
    assert a1.suivi_poursuivi_dans_id is None and _suivi(a1, '-CS1') and _suivi(a1, '-PA1')
    assert not _suivi(a2, '-CS1')
    assert not Operation.objects.filter(
        pk__in=plan_operation_ids(a2), code_operation__endswith='-PA1').exists()

    b1 = PlanGestion.objects.get(nom=f'{prefixe}déjà basculé (v1)')
    b2 = PlanGestion.objects.get(nom=f'{prefixe}déjà basculé (v2)')
    assert (b1.statut, b2.statut, b1.suivi_poursuivi_dans_id) == ('archive', 'modifie', b2.pk)
    cs1_v2 = _suivi(b2, '-CS1')
    assert annee - 2 in cs1_v2                         # année retirée de la programmation
    assert cs1_v2[annee - 1].startswith('Ressaisi')    # la saisie de la v2 prime
    assert list(_suivi(b1, '-CS1')) == [annee - 1]     # … celle de la v1 y reste
    assert list(_suivi(b1, '-PA1')) == [annee - 1]     # action supprimée : reste sur la v1
    assert _suivi(b2, '-IP1')                          # action renommée : suit
    assert not _suivi(b2, 'NEW1')                      # action ajoutée : vide
