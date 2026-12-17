"""#970 — Supprimer une action supprime ses indicateurs de réponse.

Un indicateur de réponse se saisit dans une action (``create-indicator``) : il
tient à elle par sa métrique, et n'est rangé sous le niveau d'exigence ou le
résultat attendu que pour le contexte. Supprimer l'action le laissait en base,
sans action, et aucun écran ne le montrait plus : il ne sortait plus que dans
les exports (#937, #969).

- Il part avec sa dernière action ; un indicateur de réponse qu'une autre
  action porte encore reste.
- S'il porte des mesures, la suppression de l'action est refusée (409
  ``porte_du_suivi``) tant qu'elle n'est pas confirmée, comme pour une action
  suivie.
- Les plans existants : une migration supprime ceux qui n'ont plus d'action ni
  de suivi ; ceux qui portent du suivi restent.
"""
import importlib
from datetime import date

import pytest
from django.apps import apps as django_apps
from rest_framework.test import APIClient

from apps.plans.models_indicateurs import Indicateur, Mesure, Metrique
from apps.plans.models_operations import Operation
from tests.factories.enjeux import (
    EnjeuFactory, IndicateurFactory, MesureFactory, MetriqueFactory, NiveauExigenceFactory,
    NomenclatureTypeIndicateurFactory, ObjectifLongTermeFactory, OperationFactory,
)
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]

CONFIRMER = '?effacer_suivi=1'


def _client():
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    return client


def _type(code, label):
    return NomenclatureTypeIndicateurFactory(cd_nomenclature=code, mnemonique=code, label=label)


@pytest.fixture
def arbre():
    """Un niveau d'exigence avec un indicateur d'état, sa métrique et une action
    qui y est liée, dans un plan en brouillon."""
    plan = PlanGestionFactory(statut='draft')
    ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=EnjeuFactory(id_pg=plan)))
    etat = IndicateurFactory(id_ne=ne, type_indicateur=_type('ETAT', 'État'))
    metrique = MetriqueFactory(id_indicateur=etat, nom_metrique='Surface')
    action = OperationFactory(metriques=[metrique], code_operation='CS1')
    return {'plan': plan, 'ne': ne, 'metrique': metrique, 'action': action,
            'reponse': _type('REPONSE', 'Réponse')}


def _indicateur_de_reponse(arbre, *actions, nom='Suivis réalisés'):
    """Comme ``create-indicator`` : un indicateur de réponse rangé sous le
    niveau d'exigence, une métrique sans nom, liée aux actions."""
    indicateur = IndicateurFactory(id_ne=arbre['ne'], type_indicateur=arbre['reponse'],
                                   nom_indicateur=nom)
    metrique = MetriqueFactory(id_indicateur=indicateur, nom_metrique='')
    for action in actions:
        action.metriques.add(metrique)
    return indicateur, metrique


def test_supprimer_l_action_supprime_son_indicateur_de_reponse(arbre):
    indicateur, metrique = _indicateur_de_reponse(arbre, arbre['action'])

    reponse = _client().delete(f"/api/plans/operations/{arbre['action'].pk}/")

    assert reponse.status_code == 204, reponse.content[:300]
    assert not Indicateur.objects.filter(pk=indicateur.pk).exists()
    assert not Metrique.objects.filter(pk=metrique.pk).exists()
    # L'indicateur d'état sous lequel l'action était rangée reste.
    assert Metrique.objects.filter(pk=arbre['metrique'].pk).exists()


def test_un_indicateur_de_reponse_d_une_autre_action_reste(arbre):
    autre = OperationFactory(metriques=[arbre['metrique']], code_operation='CS2')
    indicateur, _metrique = _indicateur_de_reponse(arbre, arbre['action'], autre)

    reponse = _client().delete(f"/api/plans/operations/{arbre['action'].pk}/")

    assert reponse.status_code == 204, reponse.content[:300]
    assert Indicateur.objects.filter(pk=indicateur.pk).exists()
    assert list(Operation.objects.filter(metriques__id_indicateur=indicateur)) == [autre]


def test_un_indicateur_d_etat_de_l_action_n_est_pas_touche(arbre):
    """Seuls les indicateurs de réponse appartiennent à l'action : un
    indicateur d'état dont elle était la seule action reste."""
    reponse = _client().delete(f"/api/plans/operations/{arbre['action'].pk}/")

    assert reponse.status_code == 204, reponse.content[:300]
    assert Indicateur.objects.filter(pk=arbre['metrique'].id_indicateur_id).exists()


def test_un_indicateur_de_reponse_suivi_bloque_la_suppression(arbre):
    indicateur, metrique = _indicateur_de_reponse(arbre, arbre['action'])
    MesureFactory(id_metrique=metrique, valeur='3', date_mesure=date(date.today().year, 3, 1))

    reponse = _client().delete(f"/api/plans/operations/{arbre['action'].pk}/")

    assert reponse.status_code == 409, reponse.content[:300]
    corps = reponse.json()
    assert corps['code'] == 'porte_du_suivi'
    assert corps['confirmation'] == 'effacer_suivi'
    # La métrique d'un indicateur de réponse n'a pas de nom : l'élément nomme
    # l'indicateur.
    (element,) = corps['elements']
    assert '« Suivis réalisés »' in element['libelle'], element
    assert '«  »' not in element['libelle'], element
    assert '1 mesure' in element['suivi']
    assert Operation.objects.filter(pk=arbre['action'].pk).exists()
    assert Indicateur.objects.filter(pk=indicateur.pk).exists()


def test_confirmee_la_suppression_emporte_l_indicateur_de_reponse_et_ses_mesures(arbre):
    indicateur, metrique = _indicateur_de_reponse(arbre, arbre['action'])
    MesureFactory(id_metrique=metrique, valeur='3', date_mesure=date(date.today().year, 3, 1))

    reponse = _client().delete(f"/api/plans/operations/{arbre['action'].pk}/{CONFIRMER}")

    assert reponse.status_code == 204, reponse.content[:300]
    assert not Indicateur.objects.filter(pk=indicateur.pk).exists()
    assert not Mesure.objects.filter(id_metrique_id=metrique.pk).exists()


def test_la_migration_supprime_les_indicateurs_de_reponse_sans_action_ni_suivi(arbre):
    garde, _ = _indicateur_de_reponse(arbre, arbre['action'], nom='Avec action')
    orphelin, _ = _indicateur_de_reponse(arbre, nom='Sans action')
    suivi, metrique_suivie = _indicateur_de_reponse(arbre, nom='Sans action, suivi')
    MesureFactory(id_metrique=metrique_suivie, valeur='1', date_mesure=date(date.today().year, 1, 1))
    etat_seul = IndicateurFactory(id_ne=arbre['ne'], type_indicateur=Indicateur.objects.get(
        pk=arbre['metrique'].id_indicateur_id).type_indicateur)

    migration = importlib.import_module('apps.plans.migrations.0175_indicateurs_reponse_sans_action')
    migration.nettoyer(django_apps, None)

    restants = set(Indicateur.objects.values_list('pk', flat=True))
    assert orphelin.pk not in restants
    assert {garde.pk, suivi.pk, etat_seul.pk} <= restants
    # Rejouée, elle ne change plus rien.
    migration.nettoyer(django_apps, None)
    assert set(Indicateur.objects.values_list('pk', flat=True)) == restants


def test_l_export_au_format_d_import_ignore_un_indicateur_de_reponse_sans_action(arbre):
    """Un indicateur de réponse sans action gardé pour son suivi ne sort pas
    dans le classeur d'import : il y redeviendrait un indicateur sans action
    (et sa métrique sans nom bloquerait l'import, #969)."""
    from apps.plans.services_import import _extract_plan

    garde, _ = _indicateur_de_reponse(arbre, arbre['action'], nom='Avec action')
    _suivi, metrique_suivie = _indicateur_de_reponse(arbre, nom='Sans action, suivi')
    MesureFactory(id_metrique=metrique_suivie, valeur='1', date_mesure=date(date.today().year, 1, 1))

    noms = {r['nom_indicateur'] for r in _extract_plan(arbre['plan']).indicateurs}

    assert 'Avec action' in noms
    assert 'Sans action, suivi' not in noms
