"""#803 — Migration plans.0174 : un brouillon ne garde pas le suivi de son rang.

Une version validée puis repassée en brouillon gardait le suivi repris à sa
validation, et la version en vigueur renvoyait vers elle : plus aucune saisie
possible. La migration le rend à la version en vigueur. Exécutée avec les
modèles historiques (outils : ``historique.py``)."""
from datetime import date
from decimal import Decimal

import pytest

from tests.integrite.historique import auteur, migrer, plan_et_action, revenir_au_dernier_etat

AVANT = ('plans', '0173_facteur_groupe')
APRES = ('plans', '0174_suivi_rendu_aux_versions_en_vigueur')


def _chaine(apps, statut_v2):
    """v1 validée ; v2 du même rang, copie liée (``origine``), qui porte le
    suivi (déjà basculé) et vers laquelle la v1 renvoie."""
    m = lambda nom: apps.get_model('plans', nom)  # noqa: E731
    annee = date.today().year
    qui = auteur(apps)
    v1, action_v1, metrique_v1 = plan_et_action(apps, qui, 1)
    v2, action_v2, metrique_v2 = plan_et_action(apps, qui, 2, parent=v1, statut=statut_v2)
    m('Operation').objects.filter(pk=action_v2.pk).update(origine=action_v1)
    m('Metrique').objects.filter(pk=metrique_v2.pk).update(origine=metrique_v1)
    m('Indicateur').objects.filter(pk=metrique_v2.id_indicateur_id).update(
        origine_id=metrique_v1.id_indicateur_id)
    oa = m('OperationAnnee').objects.create(
        id_operation=action_v2, annee=annee - 1, periodicite=True, budget=Decimal('1000.00'))
    m('RealisationOperationAnnee').objects.create(
        id_operation_annee=oa, budget_realise=Decimal('800.00'))
    m('Mesure').objects.create(
        id_metrique=metrique_v2, valeur='12', date_mesure=date(annee - 1, 6, 1), id_utilisateur_ajout=qui)
    m('PlanGestion').objects.filter(pk=v1.pk).update(suivi_poursuivi_dans=v2)
    return {'v1': v1.pk, 'v2': v2.pk, 'action_v1': action_v1.pk, 'metrique_v1': metrique_v1.pk,
            'annee': annee}


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_0174_rend_le_suivi_d_un_brouillon_a_la_version_en_vigueur():
    try:
        ids = _chaine(migrer(AVANT), 'draft')
        apps = migrer(APRES)

        PlanGestion = apps.get_model('plans', 'PlanGestion')
        realisation = apps.get_model('plans', 'RealisationOperationAnnee').objects.get()
        assert realisation.id_operation_annee.id_operation_id == ids['action_v1']
        assert realisation.id_operation_annee.annee == ids['annee'] - 1
        assert realisation.budget_realise == Decimal('800.00')
        assert apps.get_model('plans', 'Mesure').objects.get().id_metrique_id == ids['metrique_v1']
        assert PlanGestion.objects.get(pk=ids['v1']).suivi_poursuivi_dans_id is None
        assert PlanGestion.objects.get(pk=ids['v2']).suivi_poursuivi_dans_id is None
    finally:
        revenir_au_dernier_etat()


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_0174_ne_touche_pas_une_version_validee_qui_porte_le_suivi():
    try:
        ids = _chaine(migrer(AVANT), 'modifie')
        apps = migrer(APRES)

        realisation = apps.get_model('plans', 'RealisationOperationAnnee').objects.get()
        assert apps.get_model('plans', 'PlanGestion').objects.get(
            pk=ids['v1']).suivi_poursuivi_dans_id == ids['v2']
        assert realisation.id_operation_annee.id_operation_id != ids['action_v1']
    finally:
        revenir_au_dernier_etat()
