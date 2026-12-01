"""#867 § 4 — Migrations qui ont réécrit des montants ou leurs réglages
(0134, 0137, 0140, 0145), exécutées dans leur état historique (outils :
``historique.py``). Chaque test vérifie le cas transformé et le cas laissé
intact."""
from decimal import Decimal

import pytest

from tests.integrite.historique import auteur, migrer, plan_et_action, revenir_au_dernier_etat

pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)


@pytest.fixture
def depuis():
    yield migrer
    revenir_au_dernier_etat()


def test_0134_cout_salarial_fige_en_saisie_hors_modes_poste(depuis):
    apps = depuis(('plans', '0133_corredacteurplan_principal'))
    qui = auteur(apps)
    _, par_org, _ = plan_et_action(apps, qui, 1, ventilation_mode='by_org',
                                   declinaison_par_type_cout=True, cout_salarial_auto=True)
    _, par_poste, _ = plan_et_action(apps, qui, 2, ventilation_mode='by_type_poste',
                                     declinaison_par_type_cout=True, cout_salarial_auto=True)
    apps.get_model('plans', 'OperationRealisationGlobale').objects.create(
        id_operation=par_org, declinaison_par_type_cout_realise=True, cout_salarial_auto_realise=True)

    apps = depuis(('plans', '0134_cout_salarial_saisi_hors_modes_poste'))
    Operation = apps.get_model('plans', 'Operation')
    assert Operation.objects.get(pk=par_org.pk).cout_salarial_auto is False
    assert Operation.objects.get(pk=par_poste.pk).cout_salarial_auto is True
    globale = apps.get_model('plans', 'OperationRealisationGlobale').objects.get(id_operation_id=par_org.pk)
    assert globale.cout_salarial_auto_realise is False


def test_0137_un_seul_temps_total_et_le_realise_suit(depuis):
    apps = depuis(('plans', '0136_documents_uuid_public'))
    qui = auteur(apps)
    _, action, _ = plan_et_action(apps, qui, 1, ventilation_mode='none')
    m = lambda nom: apps.get_model('plans', nom)  # noqa: E731
    oa = m('OperationAnnee').objects.create(id_operation=action, annee=2026, periodicite=True)
    agent = m('OperationAnneeRH').objects.create(id_operation_annee=oa, jours=Decimal('5.00'), finance=True)
    benevole = m('OperationAnneeRH').objects.create(id_operation_annee=oa, jours=Decimal('3.00'), finance=False)
    rea = m('RealisationOperationAnnee').objects.create(id_operation_annee=oa)
    m('RealisationOperationAnneeRH').objects.create(
        id_realisation_operation_annee=rea, id_operation_annee_rh=agent, jours=Decimal('4.00'))
    m('RealisationOperationAnneeRH').objects.create(
        id_realisation_operation_annee=rea, id_operation_annee_rh=benevole, jours=Decimal('2.50'))

    apps = depuis(('plans', '0137_temps_total_unique_aucune_ventilation'))
    m = lambda nom: apps.get_model('plans', nom)  # noqa: E731
    (prevu,) = m('OperationAnneeRH').objects.filter(id_operation_annee_id=oa.pk)
    assert (prevu.pk, prevu.jours, prevu.finance) == (agent.pk, Decimal('8.00'), True)
    (realise,) = m('RealisationOperationAnneeRH').objects.filter(id_realisation_operation_annee_id=rea.pk)
    assert (realise.jours, realise.id_operation_annee_rh_id) == (Decimal('6.50'), agent.pk)


def test_0137_ne_touche_pas_une_action_ventilee(depuis):
    apps = depuis(('plans', '0136_documents_uuid_public'))
    _, action, _ = plan_et_action(apps, auteur(apps), 1, ventilation_mode='by_org')
    m = lambda nom: apps.get_model('plans', nom)  # noqa: E731
    oa = m('OperationAnnee').objects.create(id_operation=action, annee=2026, periodicite=True)
    for jours in ('5.00', '3.00'):
        m('OperationAnneeRH').objects.create(id_operation_annee=oa, jours=Decimal(jours))

    apps = depuis(('plans', '0137_temps_total_unique_aucune_ventilation'))
    assert apps.get_model('plans', 'OperationAnneeRH').objects.filter(id_operation_annee_id=oa.pk).count() == 2


def test_0140_declinaison_par_poste_posee_pour_les_couts_detailles(depuis):
    apps = depuis(('plans', '0139_referentiel_types_action'))
    qui = auteur(apps)
    _, detaillee, _ = plan_et_action(apps, qui, 1, ventilation_mode='by_org',
                                     declinaison_par_type_cout=True, declinaison_par_poste=False)
    _, enveloppe, _ = plan_et_action(apps, qui, 2, ventilation_mode='by_org',
                                     declinaison_par_type_cout=False, declinaison_par_poste=False)

    apps = depuis(('plans', '0140_declinaison_par_poste_explicite'))
    Operation = apps.get_model('plans', 'Operation')
    assert Operation.objects.get(pk=detaillee.pk).declinaison_par_poste is True
    assert Operation.objects.get(pk=enveloppe.pk).declinaison_par_poste is False


def test_0145_financeurs_regroupes_par_plan_nom_et_categorie(depuis):
    apps = depuis(('plans', '0144_referents_lignes_membres'))
    qui = auteur(apps)
    plan1, action1, _ = plan_et_action(apps, qui, 1)
    plan2, action2, _ = plan_et_action(apps, qui, 2)
    Fin = apps.get_model('plans', 'FinanceOperation')
    f1 = Fin.objects.create(id_operation=action1, libelle='Région Occitanie')
    f2 = Fin.objects.create(id_operation=action1, libelle='  région   occitanie ')
    f3 = Fin.objects.create(id_operation=action1, libelle='Agence de l’eau')
    f4 = Fin.objects.create(id_operation=action2, libelle='Région Occitanie')
    vide = Fin.objects.create(id_operation=action1, libelle='  ')

    apps = depuis(('plans', '0145_financeurs_du_plan'))
    Fin = apps.get_model('plans', 'FinanceOperation')
    lien = {f.pk: f.id_financeur_id for f in Fin.objects.all()}
    assert lien[f1.pk] == lien[f2.pk]                       # casse et espaces ignorés
    assert lien[f3.pk] not in (None, lien[f1.pk])           # autre nom : autre financeur
    assert lien[f4.pk] not in (None, lien[f1.pk])           # autre plan : autre financeur
    assert lien[vide.pk] is None                            # sans nom : rien n'est inventé
    Financeur = apps.get_model('plans', 'Financeur')
    assert Financeur.objects.get(pk=lien[f1.pk]).id_pg_id == plan1.pk
    assert Financeur.objects.get(pk=lien[f4.pk]).id_pg_id == plan2.pk
