"""#969 — Un plan dont un indicateur de réponse a une métrique sans nom se
réimporte.

Un indicateur de réponse saisi dans une action est enregistré avec une
métrique **sans nom** : seul l'indicateur est nommé (#398, sinon le nom de
l'indicateur s'affichait à tort comme une métrique sous l'action). L'export au
format d'import l'écrit telle quelle, et l'import exigeait un nom pour toute
métrique : le classeur d'un plan exporté était refusé (« nom » en rouge sur
ces lignes).
"""
import pytest

from apps.plans.models_indicateurs import Metrique
from apps.plans.services_import import (
    build_arborescence_workbook, execute_import, parse_workbook, validate_import,
)
from tests.factories.enjeux import (
    EnjeuFactory, IndicateurFactory, MetriqueFactory, NiveauExigenceFactory,
    NomenclatureTypeIndicateurFactory, NomenclatureTypeMetriqueFactory,
    ObjectifLongTermeFactory, OperationFactory,
)
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


@pytest.fixture
def plan_avec_reponse():
    user = SuperAdminFactory()
    etat = NomenclatureTypeIndicateurFactory(mnemonique="ETAT", cd_nomenclature="ETAT", label="État")
    reponse = NomenclatureTypeIndicateurFactory(
        mnemonique="REPONSE", cd_nomenclature="REPONSE", label="Réponse")
    simple = NomenclatureTypeMetriqueFactory(
        mnemonique="NUMERIQUE", cd_nomenclature="NUMERIQUE", label="Intervalle numérique")
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=EnjeuFactory(id_pg=plan)))
    met_etat = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=ne, type_indicateur=etat),
                               nom_metrique="Surface", type_metrique=simple)
    ind_rep = IndicateurFactory(id_ne=ne, type_indicateur=reponse, nom_indicateur="Suivis réalisés")
    met_rep = MetriqueFactory(id_indicateur=ind_rep, nom_metrique="", type_metrique=simple)
    OperationFactory(metriques=[met_etat, met_rep])
    return plan, user, etat


def test_le_classeur_d_un_plan_avec_indicateur_de_reponse_se_reimporte(plan_avec_reponse):
    plan, user, _etat = plan_avec_reponse
    parsed = parse_workbook(build_arborescence_workbook(plan=plan))
    cible = PlanGestionFactory(id_utilisateur_ajout=user)

    report = validate_import(cible, parsed)

    assert report.can_import, report.errors
    execute_import(cible, parsed, user)
    importee = Metrique.objects.get(
        id_indicateur__nom_indicateur="Suivis réalisés",
        id_indicateur__id_ne__id_olt__id_enjeu__id_pg=cible)
    # Elle reste sans nom, comme à la saisie.
    assert importee.nom_metrique == ""


def test_une_metrique_d_etat_sans_nom_reste_refusee(plan_avec_reponse):
    plan, user, etat = plan_avec_reponse
    Metrique.objects.filter(nom_metrique="Surface").update(nom_metrique="")
    parsed = parse_workbook(build_arborescence_workbook(plan=plan))

    report = validate_import(PlanGestionFactory(id_utilisateur_ajout=user), parsed)

    assert not report.can_import
    assert any(e.get("column") == "nom_metrique" or "nom" in str(e) for e in report.errors)
