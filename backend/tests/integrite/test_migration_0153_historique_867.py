"""#867 § 4 — Migration plans.0153 (rattrapage du suivi par rang, sans retour)
exécutée sur une base dans l'état de la migration, avec les modèles
historiques — pas les modèles courants (outils : ``historique.py``)."""
from datetime import date
from decimal import Decimal

import pytest

from tests.integrite.historique import auteur, migrer, plan_et_action, revenir_au_dernier_etat

AVANT = ('plans', '0152_suivi_version_origine')
APRES = ('plans', '0153_suivi_version_rattrapage')


def _chaine(apps):
    """v1 validée (rang 1) avec une action suivie en Y-1 ; v2 copie validée du
    même rang, créée avant #803 : aucun lien ``origine``."""
    OperationAnnee = apps.get_model('plans', 'OperationAnnee')
    annee = date.today().year
    qui = auteur(apps)
    v1, action_v1, metrique_v1 = plan_et_action(apps, qui, 1)
    v2, action_v2, metrique_v2 = plan_et_action(apps, qui, 2, parent=v1)
    for action in (action_v1, action_v2):
        for an in (annee - 1, annee):
            OperationAnnee.objects.create(id_operation=action, annee=an, periodicite=True,
                                          budget=Decimal('1000.00'))
    oa = OperationAnnee.objects.get(id_operation=action_v1, annee=annee - 1)
    apps.get_model('plans', 'RealisationOperationAnnee').objects.create(
        id_operation_annee=oa, budget_realise=Decimal('800.00'))
    apps.get_model('plans', 'Mesure').objects.create(
        id_metrique=metrique_v1, valeur='12', date_mesure=date(annee - 1, 6, 1), id_utilisateur_ajout=qui)
    return {'v1': v1.pk, 'v2': v2.pk, 'action_v1': action_v1.pk, 'action_v2': action_v2.pk,
            'metrique_v2': metrique_v2.pk, 'annee': annee}


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_0153_deplace_le_suivi_avec_les_modeles_historiques():
    try:
        ids = _chaine(migrer(AVANT))
        apps = migrer(APRES)

        PlanGestion = apps.get_model('plans', 'PlanGestion')
        Operation = apps.get_model('plans', 'Operation')
        Realisation = apps.get_model('plans', 'RealisationOperationAnnee')
        Mesure = apps.get_model('plans', 'Mesure')

        # Les actions sont appariées (code et libellé), le suivi suit la v2.
        assert Operation.objects.get(pk=ids['action_v2']).origine_id == ids['action_v1']
        realisation = Realisation.objects.get(id_operation_annee__annee=ids['annee'] - 1)
        assert realisation.id_operation_annee.id_operation_id == ids['action_v2']
        assert realisation.budget_realise == Decimal('800.00')
        assert Mesure.objects.get().id_metrique_id == ids['metrique_v2']
        assert PlanGestion.objects.get(pk=ids['v1']).suivi_poursuivi_dans_id == ids['v2']
        assert PlanGestion.objects.get(pk=ids['v2']).suivi_poursuivi_dans_id is None
    finally:
        revenir_au_dernier_etat()
