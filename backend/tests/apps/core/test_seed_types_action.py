"""Le jeu d'essai met en service la version de Gestref livrée (seeder `types_action`)."""
import pytest
from django.core.management import call_command

from apps.core.models import Nomenclature
from apps.plans.models_referentiel import PassageReferentielActions
from apps.plans.referentiel_actions import version_courante

pytestmark = [pytest.mark.django_db]


def test_gestref_v1_en_service_une_seule_fois():
    call_command('import_nomenclatures', verbosity=0)
    assert version_courante() is None  # base neuve : Eden 62

    call_command('seed_testdata', only='types_action', verbosity=0)
    assert version_courante().code == 'GESTREF_V1'
    actifs = Nomenclature.objects.filter(id_type__mnemonique='TYPE_ACTION', actif=True)
    assert actifs.filter(cd_nomenclature='CS.4.13').exists()
    assert not actifs.filter(cd_nomenclature='CS8').exists()

    # Rejoué, puis après --reset : rien ne bouge.
    call_command('seed_testdata', only='types_action', verbosity=0)
    call_command('seed_testdata', reset=True, verbosity=0)
    assert version_courante().code == 'GESTREF_V1'
    assert PassageReferentielActions.objects.filter(cible__code='GESTREF_V1').count() == 1
