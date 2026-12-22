"""
Aller-retour d'un plan par ses deux classeurs réimportables : exporter le
contenu du plan et ses actions, les importer dans un plan vierge, puis exporter
à nouveau doit redonner les mêmes classeurs, cellule par cellule.

Le plan source réunit ce que l'arborescence sait faire depuis la V1 et qui se
perdait à l'import :

- niveau d'exigence partagé entre deux OLT (#963) ;
- résultat attendu partagé entre deux OO, indicateurs partagés entre deux
  niveaux d'exigence ou deux résultats attendus (#585) ;
- facteur lié à deux enjeux avec des pressions propres à l'un d'eux (#953) ;
- OO rattaché à la fois à une pression et directement à un enjeu (#931) ;
- patrimoine géologique et nom vernaculaire des taxons d'un enjeu ;
- deux métriques homonymes (« Surface (ha) ») sous deux indicateurs, l'action
  rattachée à celle qui n'est pas sous son indicateur ;
- un indicateur de réponse sans action (#970), absent des deux classeurs ;
- deux indicateurs homonymes sous le même enjeu, un par résultat attendu,
  l'action rattachée au second.
"""

import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from apps.plans.access import plan_operation_ids
from apps.plans.facteur_variantes import (
    lier_a_un_enjeu,
    nb_facteurs,
    pressions_ordonnees,
    variantes,
)
from apps.plans.models_enjeux import (
    CorEnjeuObjetGeologique,
    CorEnjeuTaxon,
    CorNeOlt,
    CorRaOo,
    FacteurInfluence,
    NiveauExigence,
    ObjectifOperationnel,
    Pression,
    ResultatAttendu,
)
from apps.plans.models_indicateurs import CorIndicateurNe, CorIndicateurRa, Indicateur
from apps.plans.models_operations import Operation
from apps.plans.services_import import (
    build_arborescence_workbook,
    execute_import,
    parse_workbook,
    validate_import,
)
from apps.plans.services_import_actions import (
    build_actions_workbook,
    execute_actions_import,
    parse_actions_workbook,
    validate_actions_import,
)
from tests.factories.core import NomenclatureFactory, TypeNomenclatureFactory
from tests.factories.enjeux import (
    CorEnjeuGeologieFactory,
    EnjeuFactory,
    FacteurInfluenceFactory,
    IndicateurFactory,
    MetriqueFactory,
    NiveauExigenceFactory,
    NomenclatureEnjeuFactory,
    ObjectifLongTermeFactory,
    ObjectifOperationnelFactory,
    OperationAnneeFactory,
    OperationFactory,
    PressionFactory,
    ResultatAttenduFactory,
)
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def _nom(type_mnemo, cd, label):
    return NomenclatureFactory(
        id_type=TypeNomenclatureFactory(mnemonique=type_mnemo),
        cd_nomenclature=cd,
        mnemonique=cd,
        label=label,
    )


@pytest.fixture
def noms():
    NomenclatureEnjeuFactory()
    return {
        "etat": _nom("TYPE_INDICATEUR", "ETAT", "État"),
        "pression": _nom("TYPE_INDICATEUR", "PRESSION", "Pression"),
        "reponse": _nom("TYPE_INDICATEUR", "REPONSE", "Réponse"),
        "numerique": _nom("TYPE_METRIQUE", "NUMERIQUE", "Intervalle numérique"),
        "objet": _nom("TYPE_OBJET_GEOLOGIQUE", "TOURBIERE", "Tourbière fossile"),
    }


@pytest.fixture
def user():
    return SuperAdminFactory()


@pytest.fixture
def source(user, noms):
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    prairies = EnjeuFactory(id_pg=plan, libelle="Prairies humides", ordre=0)
    tourbieres = EnjeuFactory(id_pg=plan, libelle="Tourbières", ordre=1)

    # #953 — « Pâturage » sous les deux enjeux ; « Surpâturage » seulement
    # sous les prairies.
    paturage = FacteurInfluenceFactory(
        enjeux=[prairies], libelle="Pâturage", description="Estive bovine"
    )
    pietinement = PressionFactory(
        id_facteur_influence=paturage, libelle="Piétinement", ordre=0
    )
    surpaturage = PressionFactory(
        id_facteur_influence=paturage, libelle="Surpâturage", ordre=1
    )
    lier_a_un_enjeu(paturage, tourbieres, user, pression_ids=[pietinement.pk])

    # OO à la fois sous une pression et rattaché directement à un enjeu.
    adapter = ObjectifOperationnelFactory(
        pressions=[pietinement], libelle="Adapter le pâturage", id_enjeu=tourbieres
    )
    reduire = ObjectifOperationnelFactory(
        pressions=[surpaturage], libelle="Réduire le chargement"
    )
    # #585 — résultat attendu partagé entre deux OO, indicateur entre deux RA.
    chargement = ResultatAttenduFactory(
        id_oo=adapter, libelle="Chargement < 0,8 UGB/ha"
    )
    CorRaOo.objects.create(id_ra=chargement, id_oo=reduire, ordre=1)
    stations = ResultatAttenduFactory(
        id_oo=reduire, libelle="Stations piétinées en recul"
    )
    ind_pression = IndicateurFactory(
        id_ne=None,
        id_resultat_attendu=chargement,
        nom_indicateur="Pression pastorale",
        type_indicateur=noms["pression"],
    )
    CorIndicateurRa.objects.create(
        id_indicateur=ind_pression, id_resultat_attendu=stations, ordre=1
    )

    # Deux indicateurs homonymes sous le même enjeu, un par résultat attendu.
    for ra in (chargement, stations):
        IndicateurFactory(
            id_ne=None,
            id_resultat_attendu=ra,
            nom_indicateur="Fermeture des milieux",
            type_indicateur=noms["pression"],
        )

    # #963 — niveau d'exigence partagé entre deux OLT ; indicateur entre deux NE.
    olt_prairies = ObjectifLongTermeFactory(
        id_enjeu=prairies, libelle="Prairies en bon état"
    )
    olt_tourbieres = ObjectifLongTermeFactory(
        id_enjeu=tourbieres, libelle="Tourbières actives"
    )
    surface = NiveauExigenceFactory(id_olt=olt_prairies, libelle="Surface ≥ 20 ha")
    CorNeOlt.objects.create(id_ne=surface, id_olt=olt_tourbieres, ordre=1)
    nappe = NiveauExigenceFactory(
        id_olt=olt_tourbieres, libelle="Nappe à moins de 20 cm"
    )
    ind_etat = IndicateurFactory(
        id_ne=surface,
        nom_indicateur="Surface de prairies",
        type_indicateur=noms["etat"],
    )
    CorIndicateurNe.objects.create(id_indicateur=ind_etat, id_ne=nappe, ordre=1)

    # Deux métriques homonymes, sous deux indicateurs.
    m_etat = MetriqueFactory(
        id_indicateur=ind_etat,
        nom_metrique="Surface (ha)",
        type_metrique=noms["numerique"],
    )
    m_pression = MetriqueFactory(
        id_indicateur=ind_pression,
        nom_metrique="Surface (ha)",
        type_metrique=noms["numerique"],
    )

    # #970 — indicateur de réponse sans action : dans aucun classeur.
    orphelin = IndicateurFactory(
        id_ne=nappe, nom_indicateur="Réponse orpheline", type_indicateur=noms["reponse"]
    )
    MetriqueFactory(
        id_indicateur=orphelin, nom_metrique="", type_metrique=noms["numerique"]
    )

    # Patrimoine géologique et taxon avec son nom vernaculaire.
    CorEnjeuGeologieFactory(
        id_enjeu=tourbieres, id_inpg="RAA0001", nom="Tourbière de pente"
    )
    CorEnjeuObjetGeologique.objects.create(
        id_enjeu=tourbieres, id_objet_geologique=noms["objet"], precision=""
    )
    CorEnjeuTaxon.objects.create(
        id_enjeu=prairies,
        cd_nom=81,
        nom_complet="Drosera rotundifolia",
        nom_vern="Droséra à feuilles rondes",
    )

    # L'action A1 suit la métrique de l'indicateur de pression, pas celle de
    # son indicateur : le nom seul ne suffit pas à la retrouver.
    for code, libelle, metrique in (
        ("A1", "Mise en défens", m_pression),
        ("A2", "Suivi des prairies", m_etat),
    ):
        op = OperationFactory(
            code_operation=code,
            libelle=libelle,
            id_indicateur=ind_etat,
            metriques=[metrique],
            annee_min=2024,
            annee_max=2025,
        )
        # Comme la fiche action : une ligne par année de la période.
        for annee, budget in ((2024, Decimal("1500")), (2025, Decimal("800"))):
            OperationAnneeFactory(id_operation=op, annee=annee, budget=budget, etp=None)
    # A3 suit le second « Fermeture des milieux » : le nom et l'enjeu ne
    # suffisent pas à le retrouver.
    op = OperationFactory(
        code_operation="A3",
        libelle="Débroussaillage",
        id_indicateur=Indicateur.objects.get(
            nom_indicateur="Fermeture des milieux", id_resultat_attendu=stations
        ),
        annee_min=2024,
        annee_max=2024,
    )
    OperationAnneeFactory(id_operation=op, annee=2024, budget=Decimal("300"), etp=None)
    return plan


def _importer(plan_cible, arbo, actions, user):
    parsed = parse_workbook(arbo)
    report = validate_import(plan_cible, parsed)
    assert report.can_import, report.errors
    execute_import(plan_cible, parsed, user)
    parsed_actions = parse_actions_workbook(actions)
    report = validate_actions_import(plan_cible, parsed_actions)
    assert report.can_import, report.errors
    execute_actions_import(plan_cible, parsed_actions, user)


def _cellules(content):
    """Contenu des onglets de données, sans les identifiants techniques
    (propres à chaque instance) ni la page « Lisez-moi » (nom du plan)."""
    wb = load_workbook(io.BytesIO(content))
    onglets = {}
    for ws in wb.worksheets:
        if ws.title == "Lisez-moi":
            continue
        lignes = [
            ["" if v is None else str(v) for v in row]
            for row in ws.iter_rows(values_only=True)
        ]
        entetes = lignes[1] if len(lignes) > 1 else []
        gardees = [
            j for j, h in enumerate(entetes) if not h.startswith("id (technique")
        ]
        onglets[ws.title] = [
            [ligne[j] for j in gardees if j < len(ligne)] for ligne in lignes
        ]
    return onglets


@pytest.fixture
def cible(source, user):
    arbo, actions = build_arborescence_workbook(plan=source), build_actions_workbook(
        source
    )
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    _importer(plan, arbo, actions, user)
    return plan


def test_reexport_identique_cellule_par_cellule(source, cible):
    for build in (
        lambda p: build_arborescence_workbook(plan=p),
        build_actions_workbook,
    ):
        avant, apres = _cellules(build(source)), _cellules(build(cible))
        assert avant.keys() == apres.keys()
        for onglet in avant:
            assert apres[onglet] == avant[onglet], onglet


def test_elements_partages_retrouves(cible):
    surface = NiveauExigence.objects.get(
        id_olt__id_enjeu__id_pg=cible, libelle="Surface ≥ 20 ha"
    )
    assert sorted(o.libelle for o in surface.objectifs_long_terme.all()) == [
        "Prairies en bon état",
        "Tourbières actives",
    ]
    assert surface.id_olt.libelle == "Prairies en bon état"

    chargement = ResultatAttendu.objects.get(
        libelle="Chargement < 0,8 UGB/ha", id_oo__id_enjeu__id_pg=cible
    )
    assert chargement.id_oo.libelle == "Adapter le pâturage"
    assert sorted(o.libelle for o in chargement.objectifs_operationnels.all()) == [
        "Adapter le pâturage",
        "Réduire le chargement",
    ]

    ind_etat = Indicateur.objects.get(
        nom_indicateur="Surface de prairies", id_ne=surface
    )
    assert sorted(n.libelle for n in ind_etat.niveaux_exigence.all()) == [
        "Nappe à moins de 20 cm",
        "Surface ≥ 20 ha",
    ]
    ind_pression = Indicateur.objects.get(
        nom_indicateur="Pression pastorale", id_resultat_attendu=chargement
    )
    assert sorted(r.libelle for r in ind_pression.resultats_attendus.all()) == [
        "Chargement < 0,8 UGB/ha",
        "Stations piétinées en recul",
    ]


def test_indicateurs_homonymes_departages(cible):
    action = Operation.objects.get(
        pk__in=plan_operation_ids(cible), code_operation="A3"
    )
    assert action.id_indicateur.nom_indicateur == "Fermeture des milieux"
    assert action.id_indicateur.id_resultat_attendu.libelle == (
        "Stations piétinées en recul"
    )


def test_oo_garde_sa_pression_et_son_enjeu_direct(cible):
    oo = ObjectifOperationnel.objects.get(
        libelle="Adapter le pâturage", id_enjeu__id_pg=cible
    )
    assert oo.id_enjeu.libelle == "Tourbières"
    assert [p.libelle for p in oo.pressions.all()] == ["Piétinement"]


def test_facteur_lie_a_deux_enjeux_reste_un_seul_facteur(cible):
    """#953 — deux lignes du même groupe, la pression commune n'est pas un
    « élément lié » ; la pression propre reste sous les seules prairies."""
    lignes = variantes(
        FacteurInfluence.objects.filter(enjeux__id_pg=cible, libelle="Pâturage").first()
    )
    assert len(lignes) == 2
    assert {ligne.description for ligne in lignes} == {"Estive bovine"}
    pietinement = Pression.objects.get(
        libelle="Piétinement", id_facteur_influence__in=lignes
    )
    assert nb_facteurs(pietinement) == 1
    sous = {
        e.libelle: sorted(
            Pression.objects.get(pk=pk).libelle
            for pk, _ordre in pressions_ordonnees(ligne)
        )
        for ligne in lignes
        for e in ligne.enjeux.all()
    }
    assert sous == {
        "Prairies humides": ["Piétinement", "Surpâturage"],
        "Tourbières": ["Piétinement"],
    }


def test_geologie_et_nom_vernaculaire_retrouves(cible):
    tourbieres = cible.enjeux.get(libelle="Tourbières")
    assert [(g.id_inpg, g.nom) for g in tourbieres.geologies.all()] == [
        ("RAA0001", "Tourbière de pente")
    ]
    assert [
        o.id_objet_geologique.label for o in tourbieres.objets_geologiques.all()
    ] == ["Tourbière fossile"]
    taxon = CorEnjeuTaxon.objects.get(id_enjeu__id_pg=cible)
    assert (taxon.nom_complet, taxon.nom_vern) == (
        "Drosera rotundifolia",
        "Droséra à feuilles rondes",
    )


def test_metrique_homonyme_rattachee_a_la_bonne(cible):
    a1 = Operation.objects.get(
        code_operation="A1", id_indicateur__id_ne__id_olt__id_enjeu__id_pg=cible
    )
    assert [
        (m.id_indicateur.nom_indicateur, m.nom_metrique) for m in a1.metriques.all()
    ] == [("Pression pastorale", "Surface (ha)")]


def test_indicateur_reponse_sans_action_absent_des_deux_classeurs(source):
    for content in (
        build_arborescence_workbook(plan=source),
        build_actions_workbook(source),
    ):
        valeurs = {
            str(v)
            for ws in load_workbook(io.BytesIO(content)).worksheets
            for row in ws.iter_rows(values_only=True)
            for v in row
            if v
        }
        assert "Réponse orpheline" not in valeurs


def test_indicateur_porte_par_un_ne_et_un_ra_ecrit_une_fois(user, noms):
    """Donnée ancienne : un indicateur porté à la fois par un niveau
    d'exigence et un résultat attendu ne sort qu'une fois, sinon son code est
    en double et le classeur ne se réimporte pas."""
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    enjeu = EnjeuFactory(id_pg=plan)
    ne = NiveauExigenceFactory(id_olt=ObjectifLongTermeFactory(id_enjeu=enjeu))
    pression = PressionFactory(
        id_facteur_influence=FacteurInfluenceFactory(enjeux=[enjeu])
    )
    ra = ResultatAttenduFactory(id_oo=ObjectifOperationnelFactory(pressions=[pression]))
    IndicateurFactory(id_ne=ne, id_resultat_attendu=ra, type_indicateur=noms["etat"])

    parsed = parse_workbook(build_arborescence_workbook(plan=plan))
    assert len(parsed["indicateurs"]) == 1
    assert validate_import(
        PlanGestionFactory(id_utilisateur_ajout=user), parsed
    ).can_import


def test_classeur_sans_les_colonnes_de_la_version_1_2_s_importe(source, user):
    """Un classeur 1.1 (ni « même facteur que », ni onglet Géologie) s'importe :
    le facteur y forme deux facteurs, rien n'est refusé."""
    wb = load_workbook(io.BytesIO(build_arborescence_workbook(plan=source)))
    del wb["Géologie"]
    ws = wb["Facteurs"]
    col = [c.value for c in ws[2]].index("même facteur que") + 1
    ws.delete_cols(col)
    buf = io.BytesIO()
    wb.save(buf)

    parsed = parse_workbook(buf.getvalue())
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    assert validate_import(plan, parsed).can_import
    execute_import(plan, parsed, user)
    assert (
        FacteurInfluence.objects.filter(enjeux__id_pg=plan, libelle="Pâturage").count()
        == 2
    )


def test_lignes_d_un_meme_facteur_controlees(source, user):
    parsed = parse_workbook(build_arborescence_workbook(plan=source))
    lignes = [r for r in parsed["facteurs"] if r.get("groupe")]
    assert len(lignes) == 2
    lignes[1]["libelle"] = "Autre libellé"
    lignes[1]["enjeux"] = lignes[0]["enjeux"]
    report = validate_import(PlanGestionFactory(id_utilisateur_ajout=user), parsed)
    messages = [e["message"] for e in report.errors]
    assert any("même libellé" in m for m in messages)
    assert any("déjà sous l'enjeu" in m for m in messages)


class TestHabitatsAuRetour:
    @pytest.fixture(autouse=True)
    def habref(self):
        from apps.habitats.models import Habref

        Habref.objects.create(
            cd_hab=1001, lb_code="1410", lb_hab_fr="Prés salés méditerranéens"
        )
        Habref.objects.create(
            cd_hab=1002, lb_code="1410", lb_hab_fr="Prés salés atlantiques"
        )

    def _parsed(self, **habitat):
        return {
            "enjeux": [
                {"code": "E1", "categorie": "ENJEU", "libelle": "Lagune", "_row": 3}
            ],
            "habitats": [{"cible": "E1", "_row": 3, **habitat}],
        }

    def test_code_typologique_ambigu_departage_par_le_libelle(self, user, noms):
        parsed = self._parsed(cd_hab="1410", nom="Prés salés atlantiques")
        plan = PlanGestionFactory(id_utilisateur_ajout=user)
        report = validate_import(plan, parsed)
        assert report.can_import, report.errors
        execute_import(plan, parsed, user)
        assert list(plan.enjeux.get().habitats.values_list("cd_hab", flat=True)) == [
            "1002"
        ]

    def test_habitat_sans_code_garde_son_libelle(self, user, noms):
        parsed = self._parsed(cd_hab="", nom="Habitat saisi à la main")
        plan = PlanGestionFactory(id_utilisateur_ajout=user)
        report = validate_import(plan, parsed)
        assert report.can_import, report.errors
        assert any("sans cd_hab" in w["message"] for w in report.warnings)
        execute_import(plan, parsed, user)
        habitat = plan.enjeux.get().habitats.get()
        assert (habitat.cd_hab, habitat.lb_hab_fr) == (None, "Habitat saisi à la main")
