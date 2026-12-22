"""
Jeu d'essai : les plans saisis en recette et recopiés dans le jeu d'essai
(``seeders/plans_conserves/``) reviennent à chaque ``seed_testdata``, même
après ``--reset``, sous la même adresse.

Un seul test : chaque seed réimporte les nomenclatures et deux classeurs, le
découper multiplierait la durée.
"""
import pytest
from django.core.management import call_command

from apps.plans.access import plan_operation_ids
from apps.plans.models import PlanGestion
from apps.plans.models_enjeux import Enjeu
from apps.plans.models_operations import Operation

pytestmark = [pytest.mark.django_db, pytest.mark.integration]

PG_TEST_4 = 'PG test 4 Val de Loire Bourbonnais'


def _seed():
    call_command('seed_testdata', only='plans_conserves', verbosity=0)


def test_pg_test_4_recharge_idempotent_et_rendu_apres_reset():
    call_command('import_nomenclatures', verbosity=0)
    _seed()
    plan = PlanGestion.objects.get(nom=PG_TEST_4)
    assert plan.slug == 'pg-test-4-val-de-loire-bourbonnais'
    assert plan.statut == 'draft'
    assert [c.site.id_inpn for c in plan.sites.all()] == ['FR3600112']
    assert Enjeu.objects.filter(id_pg=plan).count() == 8
    actions = Operation.objects.filter(pk__in=plan_operation_ids(plan))
    assert actions.count() == 70
    # Deux indicateurs homonymes « Fermeture des milieux », chacun son action.
    fermeture = actions.filter(id_indicateur__nom_indicateur='Fermeture des milieux')
    assert fermeture.values('id_indicateur').distinct().count() == 2

    # Relancé, le seed ne touche pas aux essais du testeur.
    enjeu = Enjeu.objects.filter(id_pg=plan).first()
    enjeu.libelle = 'Modifié par le testeur'
    enjeu.save()
    _seed()
    assert PlanGestion.objects.filter(nom=PG_TEST_4).count() == 1
    assert Enjeu.objects.filter(id_pg=plan).count() == 8
    assert Enjeu.objects.filter(id_pg=plan, libelle='Modifié par le testeur').exists()

    # `--reset` le supprime, le seed suivant le rend, sous la même adresse.
    call_command('seed_testdata', reset=True, verbosity=0)
    assert not PlanGestion.objects.filter(nom=PG_TEST_4).exists()
    _seed()
    plan = PlanGestion.objects.get(nom=PG_TEST_4)
    assert plan.slug == 'pg-test-4-val-de-loire-bourbonnais'
    assert Enjeu.objects.filter(id_pg=plan).count() == 8
    assert not Enjeu.objects.filter(id_pg=plan, libelle='Modifié par le testeur').exists()
