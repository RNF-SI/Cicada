"""Série d'un indicateur et identifiant public d'un suivi.

``uuid_serie`` est commun à un indicateur (ou une métrique) et à ses copies dans
les versions et rangs suivants : c'est l'amorce des indicateurs partagés entre
plans (#432, #491). Une copie dans le plan est un autre indicateur. Un suivi
copié tire son propre ``uuid_suivi`` (unique).
"""
import importlib

import pytest

from apps.plans.element_copy import ElementCopyService
from apps.plans.models_indicateurs import Indicateur, Metrique
from apps.plans.models_operations import SuiviInventaire
from apps.plans.services import PlanDuplicationService
from tests.factories.enjeux import IndicateurFactory, SuiviInventaireFactory
from tests.factories.users import SuperAdminFactory
from tests.integrite.socle import construire_plan_complet

pytestmark = [pytest.mark.django_db, pytest.mark.integration]

migration = importlib.import_module('apps.plans.migrations.0157_series_indicateurs_uuid_suivi')


def _copie(modele, original, plan):
    if modele is Indicateur:
        return Indicateur.objects.get(origine=original, id_ne__id_olt__id_enjeu__id_pg=plan)
    return Metrique.objects.get(origine=original, id_indicateur__id_ne__id_olt__id_enjeu__id_pg=plan)


class TestSerieALaCreation:
    def test_deux_indicateurs_deux_series(self):
        a, b = IndicateurFactory(), IndicateurFactory()
        assert a.uuid_serie and b.uuid_serie
        assert a.uuid_serie != b.uuid_serie


class TestSerieSuitLesVersions:
    @pytest.mark.parametrize('rang_suivant', [False, True])
    def test_la_copie_d_une_version_garde_la_serie(self, rang_suivant):
        pc = construire_plan_complet(statut='valide')
        user = SuperAdminFactory()
        overrides = {'rang': (pc.plan.rang or 1) + 1} if rang_suivant else {}
        v2 = PlanDuplicationService.creer_version(pc.plan, user, nom='v2', **overrides)
        v3 = PlanDuplicationService.creer_version(v2, user, nom='v3')

        ind = pc.metrique.id_indicateur
        ind2 = _copie(Indicateur, ind, v2)
        ind3 = _copie(Indicateur, ind2, v3)
        assert ind.uuid_serie == ind2.uuid_serie == ind3.uuid_serie
        met2 = _copie(Metrique, pc.metrique, v2)
        assert met2.uuid_serie == pc.metrique.uuid_serie
        assert met2.uuid_serie != ind.uuid_serie

    def test_duplication_de_plan_garde_la_serie(self):
        pc = construire_plan_complet(statut='valide')
        copie = PlanDuplicationService.duplicate_plan(pc.plan, SuperAdminFactory())
        ind = pc.metrique.id_indicateur
        assert _copie(Indicateur, ind, copie).uuid_serie == ind.uuid_serie

    def test_copie_dans_le_plan_ouvre_une_nouvelle_serie(self):
        pc = construire_plan_complet()
        ind = pc.metrique.id_indicateur
        copie = ElementCopyService._copy_indicateur(ind, SuperAdminFactory(), id_ne=ind.id_ne)
        assert copie.origine is None
        assert copie.uuid_serie != ind.uuid_serie
        nouvelle_metrique = copie.metriques.get()
        assert nouvelle_metrique.uuid_serie != pc.metrique.uuid_serie


class TestUuidSuivi:
    def test_unique_a_la_creation(self):
        a, b = SuiviInventaireFactory(), SuiviInventaireFactory()
        assert a.uuid_suivi != b.uuid_suivi

    def test_une_copie_tire_le_sien(self):
        suivi = SuiviInventaireFactory()
        copie = PlanDuplicationService._dup(suivi, SuperAdminFactory())
        copie.save()
        assert SuiviInventaire.objects.count() == 2
        assert copie.uuid_suivi != suivi.uuid_suivi


class TestRacinesDeLaMigration:
    """Remplissage de l'existant : une chaîne de copies partage la série de sa racine."""

    def test_chaine_et_isoles(self):
        # 1 ← 2 ← 3 (chaîne de versions), 4 seul, 5 copié d'un objet supprimé.
        racines = migration._racines([(3, 2), (1, None), (2, 1), (4, None), (5, 99)])
        assert racines == {1: 1, 2: 1, 3: 1, 4: 4, 5: 5}

    def test_cycle_ne_boucle_pas(self):
        racines = migration._racines([(1, 2), (2, 1)])
        assert set(racines) == {1, 2}
        assert racines[1] == racines[2]
