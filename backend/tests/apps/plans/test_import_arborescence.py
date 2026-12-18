"""
Tests du moteur d'import / export Excel de l'arborescence d'un plan (#478).

Couvre :
- la construction du classeur modèle (vide et pré-rempli) ;
- le round-trip export → parse → validate → execute (les décomptes doivent
  correspondre à la source, y compris le partage de facteur #552) ;
- la validation (dry-run) : plan non vide, colonnes obligatoires, codes en
  double, références introuvables, nomenclature inconnue, parent d'indicateur ;
- l'exécution : création effective de l'arborescence et des rattachements.
"""

import io

import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter as get_col_letter

from apps.plans.models import PlanGestion
from apps.plans.models_enjeux import (
    Enjeu,
    FacteurInfluence,
    Pression,
    ObjectifLongTerme,
    NiveauExigence,
    ObjectifOperationnel,
    ResultatAttendu,
)
from apps.plans.models_enjeux import CorEnjeuTaxon, CorEnjeuHabitat
from apps.plans.models_indicateurs import (
    Indicateur,
    Metrique,
)
from apps.plans.models_operations import Operation
from apps.plans.services_import import (
    build_arborescence_workbook,
    build_example_workbook,
    parse_workbook,
    validate_import,
    execute_import,
    ArborescenceImportError,
)

from tests.factories.users import RoleFactory, SuperAdminFactory
from tests.factories.plans import PlanGestionFactory
from tests.factories.enjeux import (
    EnjeuFactory,
    FcrFactory,
    FacteurInfluenceFactory,
    PressionFactory,
    ObjectifLongTermeFactory,
    NiveauExigenceFactory,
    ObjectifOperationnelFactory,
    ResultatAttenduFactory,
    IndicateurFactory,
    MetriqueFactory,
    NomenclatureEnjeuFactory,
    NomenclatureFcrFactory,
    NomenclatureTypeIndicateurFactory,
    NomenclatureTypeMetriqueFactory,
    OperationFactory,
)

pytestmark = [pytest.mark.django_db, pytest.mark.integration]

DATA_SHEETS = (
    "enjeux",
    "facteurs",
    "pressions",
    "olt",
    "ne",
    "oo",
    "ra",
    "indicateurs",
    "metriques",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _row(**kwargs):
    """Construit une ligne parsée (ajoute un _row factice si absent)."""
    kwargs.setdefault("_row", 3)
    return kwargs


def _base_nomenclatures():
    """Crée les nomenclatures référencées par mnémonique dans les tests."""
    NomenclatureEnjeuFactory()  # CATEGORIE_ENJEU / ENJEU
    NomenclatureFcrFactory()  # CATEGORIE_ENJEU / FCR
    NomenclatureTypeIndicateurFactory(mnemonique="ETAT")
    NomenclatureTypeIndicateurFactory(mnemonique="REPONSE")
    NomenclatureTypeMetriqueFactory(mnemonique="NUMERIQUE")


def _valid_parsed():
    """Un jeu de lignes valide et complet (les deux branches + FCR direct)."""
    return {
        "enjeux": [
            _row(code="E1", categorie="ENJEU", libelle="Qualité des eaux"),
            _row(code="E2", categorie="FCR", libelle="Ancrage territorial", _row=4),
        ],
        "facteurs": [_row(code="F1", libelle="Déprise agricole", enjeux="E1")],
        "pressions": [_row(code="P1", facteur="F1", libelle="Fermeture du milieu")],
        "olt": [_row(code="O1", enjeu="E1", libelle="Maintenir le bon état")],
        "ne": [_row(code="N1", olt="O1", libelle="Seuil 18 ha")],
        "oo": [
            _row(code="OO1", pressions="P1", libelle="Rouvrir les milieux"),
            _row(code="OO2", enjeu="E2", libelle="Objectif du FCR", _row=4),
        ],
        "ra": [_row(code="R1", oo="OO1", libelle="5 ha/an restaurés")],
        "indicateurs": [
            _row(code="I1", parent="N1", type="ETAT", nom_indicateur="Surface"),
            _row(
                code="I2",
                parent="R1",
                type="REPONSE",
                nom_indicateur="Linéaire",
                _row=4,
            ),
        ],
        "metriques": [
            _row(
                code="M1",
                indicateur="I1",
                nom_metrique="Surface (ha)",
                type_metrique="NUMERIQUE",
            ),
        ],
    }


def _build_source_plan(user):
    """Construit un petit plan source avec les deux branches de l'arborescence."""
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    enjeu = EnjeuFactory(id_pg=plan, id_utilisateur_ajout=user)

    # Branche état : OLT → NE → Indicateur → Métrique
    olt = ObjectifLongTermeFactory(id_enjeu=enjeu, id_utilisateur_ajout=user)
    ne = NiveauExigenceFactory(id_olt=olt, id_utilisateur_ajout=user)
    # Types fixés : la fabrique fait tourner ETAT / PRESSION / REPONSE, et un
    # indicateur de réponse sans action n'est pas exporté (#970).
    ind_etat = IndicateurFactory(
        id_ne=ne, id_utilisateur_ajout=user,
        type_indicateur=NomenclatureTypeIndicateurFactory(
            cd_nomenclature="ETAT", mnemonique="ETAT", label="État"),
    )
    MetriqueFactory(id_indicateur=ind_etat, id_utilisateur_ajout=user)

    # Branche opérationnelle : Facteur → Pression → OO → RA → Indicateur → Métrique
    facteur = FacteurInfluenceFactory(id_enjeu=enjeu, id_utilisateur_ajout=user)
    pression = PressionFactory(id_facteur_influence=facteur, id_utilisateur_ajout=user)
    oo = ObjectifOperationnelFactory(pressions=[pression], id_utilisateur_ajout=user)
    ra = ResultatAttenduFactory(id_oo=oo, id_utilisateur_ajout=user)
    ind_rep = IndicateurFactory(
        id_ne=None,
        id_resultat_attendu=ra,
        id_utilisateur_ajout=user,
        type_indicateur=NomenclatureTypeIndicateurFactory(
            cd_nomenclature="PRESSION", mnemonique="PRESSION", label="Pression"),
    )
    MetriqueFactory(id_indicateur=ind_rep, id_utilisateur_ajout=user)

    return plan


# ---------------------------------------------------------------------------
# Construction du classeur
# ---------------------------------------------------------------------------


def test_build_empty_workbook_has_all_sheets():
    content = build_arborescence_workbook(plan=None)
    wb = load_workbook(io.BytesIO(content))
    assert "Lisez-moi" in wb.sheetnames
    assert wb["Listes"].sheet_state == "hidden"
    for name in (
        "Enjeux",
        "Facteurs",
        "Pressions",
        "OLT",
        "NE",
        "OO",
        "RA",
        "Indicateurs",
        "Metriques",
    ):
        assert name in wb.sheetnames
    assert "Taxons" in wb.sheetnames and "Habitats" in wb.sheetnames
    # Le modèle vide porte une ligne « exemple » (grisée) en L3, marquée par
    # « (exemple) » dans la 1re colonne — jamais importée (cf. test dédié).
    assert wb["Enjeux"].cell(row=3, column=1).value == "(exemple)"
    # …mais aucune donnée réelle : le parse d'un modèle vide ne renvoie rien.
    assert parse_workbook(content)["enjeux"] == []


def test_build_prefilled_workbook_writes_rows():
    user = RoleFactory()
    _base_nomenclatures()
    plan = _build_source_plan(user)
    content = build_arborescence_workbook(plan=plan)
    wb = load_workbook(io.BytesIO(content))
    # Première ligne de données = ligne 3 (pas de ligne exemple si pré-rempli).
    assert wb["Enjeux"].cell(row=3, column=1).value == "E1"
    assert wb["Indicateurs"].max_row >= 4  # 2 indicateurs


def test_empty_plan_export_shows_example_row():
    """Un plan sans arborescence exporte aussi la ligne exemple (comme le modèle)."""
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)  # brouillon vide
    content = build_arborescence_workbook(plan=plan)
    wb = load_workbook(io.BytesIO(content))
    assert wb["Enjeux"].cell(row=3, column=1).value == "(exemple)"
    # …et elle reste ignorée à l'import.
    assert parse_workbook(content)["enjeux"] == []


def test_reference_dropdowns_link_tabs():
    """Les colonnes de rattachement proposent la liste des codes de l'onglet cible."""
    wb = load_workbook(io.BytesIO(build_arborescence_workbook(plan=None)))

    def _formulas(sheet):
        return [dv.formula1 for dv in wb[sheet].data_validations.dataValidation]

    # La colonne « enjeux » d'un facteur pointe vers l'onglet Enjeux.
    assert any("Enjeux" in f for f in _formulas("Facteurs"))
    # La colonne « facteur » d'une pression pointe vers l'onglet Facteurs.
    assert any("Facteurs" in f for f in _formulas("Pressions"))
    # La colonne « indicateur » d'une métrique pointe vers l'onglet Indicateurs.
    assert any("Indicateurs" in f for f in _formulas("Metriques"))


def test_type_columns_have_nonblocking_dropdown():
    """Types écologiques / socio-éco = listes déroulantes (aide non bloquante)."""
    wb = load_workbook(io.BytesIO(build_arborescence_workbook(plan=None)))
    ws = wb["Enjeux"]
    headers = [c.value for c in ws[2]]
    col_eco = headers.index("types écologiques") + 1
    col_socio = headers.index("types socio-éco") + 1
    letters = {get_col_letter(col_eco), get_col_letter(col_socio)}
    covered = set()
    for dv in ws.data_validations.dataValidation:
        # Une DV multi-valeurs ne doit pas bloquer la saisie.
        for rng in str(dv.sqref).split():
            letter = "".join(ch for ch in rng.split(":")[0] if ch.isalpha())
            if letter in letters:
                covered.add(letter)
                assert dv.showErrorMessage is False
    assert covered == letters, "les deux colonnes de types doivent avoir une liste"


def test_example_workbook_full_structure():
    """L'exemple téléchargeable est complet et cohérent (parse sans erreur)."""
    content = build_example_workbook()
    parsed = parse_workbook(content)
    assert len(parsed["enjeux"]) == 4  # dont un FCR
    assert len(parsed["facteurs"]) == 3
    assert len(parsed["indicateurs"]) == 7
    assert len(parsed["taxons"]) == 3 and len(parsed["habitats"]) == 3
    # Facteur partagé entre deux enjeux (#552) : cellule multi-valeurs.
    partages = [f for f in parsed["facteurs"] if "," in _cell_str_test(f["enjeux"])]
    assert partages, "l'exemple doit illustrer un facteur partagé"
    # Un OO FCR rattaché directement à un enjeu (sans pression).
    assert any(
        _cell_str_test(oo.get("enjeu")) and not _cell_str_test(oo.get("pressions"))
        for oo in parsed["oo"]
    )


def _cell_str_test(value):
    return "" if value is None else str(value).strip()


# ---------------------------------------------------------------------------
# Round-trip export → import
# ---------------------------------------------------------------------------


def test_roundtrip_export_import_matches_counts():
    user = SuperAdminFactory()
    _base_nomenclatures()
    source = _build_source_plan(user)

    content = build_arborescence_workbook(plan=source)
    parsed = parse_workbook(content)

    target = PlanGestionFactory(id_utilisateur_ajout=user)
    report = validate_import(target, parsed)
    assert report.can_import, report.errors

    counts = execute_import(target, parsed, user)

    assert counts["enjeux"] == source.enjeux.count()
    assert target.enjeux.count() == source.enjeux.count()
    # Deux indicateurs (état + réponse), deux métriques.
    assert counts["indicateurs"] == 2
    assert counts["metriques"] == 2
    assert counts["oo"] == 1
    assert counts["ra"] == 1


def test_roundtrip_preserves_shared_factor():
    """Un facteur partagé entre deux enjeux (#552) reste partagé après import."""
    user = SuperAdminFactory()
    _base_nomenclatures()
    source = PlanGestionFactory(id_utilisateur_ajout=user)
    e1 = EnjeuFactory(id_pg=source, id_utilisateur_ajout=user)
    e2 = EnjeuFactory(id_pg=source, id_utilisateur_ajout=user)
    FacteurInfluenceFactory(enjeux=[e1, e2], id_utilisateur_ajout=user)

    content = build_arborescence_workbook(plan=source)
    parsed = parse_workbook(content)
    # Un seul facteur exporté, rattaché à deux enjeux.
    assert len(parsed["facteurs"]) == 1
    assert len(parsed["facteurs"][0]["enjeux"].split(",")) == 2

    target = PlanGestionFactory(id_utilisateur_ajout=user)
    execute_import(target, parsed, user)

    facteurs = FacteurInfluence.objects.filter(enjeux__id_pg=target).distinct()
    assert facteurs.count() == 1
    assert facteurs.first().enjeux.count() == 2


def test_roundtrip_preserves_linked_pression():
    """#932 — Une pression liée à un second facteur le reste après import."""
    from apps.plans.models_enjeux import CorPressionFacteur, Pression

    user = SuperAdminFactory()
    _base_nomenclatures()
    source = PlanGestionFactory(id_utilisateur_ajout=user)
    e1 = EnjeuFactory(id_pg=source, id_utilisateur_ajout=user)
    f1 = FacteurInfluenceFactory(enjeux=[e1], id_utilisateur_ajout=user, libelle='Fréquentation')
    f2 = FacteurInfluenceFactory(enjeux=[e1], id_utilisateur_ajout=user, libelle='Pâturage')
    pression = PressionFactory(id_facteur_influence=f1, libelle='Piétinement', id_utilisateur_ajout=user)
    CorPressionFacteur.objects.create(id_pression=pression, id_facteur_influence=f2)

    parsed = parse_workbook(build_arborescence_workbook(plan=source))
    assert len(parsed["pressions"]) == 1
    assert len(parsed["pressions"][0]["facteur"].split(",")) == 2

    target = PlanGestionFactory(id_utilisateur_ajout=user)
    report = validate_import(target, parsed)
    assert report.can_import, report.errors
    execute_import(target, parsed, user)

    copie = Pression.objects.get(id_facteur_influence__enjeux__id_pg=target)
    assert copie.id_facteur_influence.libelle == 'Fréquentation'
    assert [c.id_facteur_influence.libelle for c in copie.cor_facteurs.all()] == ['Pâturage']


# ---------------------------------------------------------------------------
# Validation (dry-run)
# ---------------------------------------------------------------------------


def test_validate_rejects_non_empty_plan():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    EnjeuFactory(id_pg=plan, id_utilisateur_ajout=user)  # arborescence existante

    report = validate_import(plan, _valid_parsed())
    assert not report.can_import
    assert any("déjà une arborescence" in i["message"] for i in report.errors)


def test_validate_ok_on_valid_parsed():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    report = validate_import(plan, _valid_parsed())
    assert report.can_import, report.errors
    assert report.summary["enjeux"] == 2
    assert report.summary["indicateurs"] == 2


def test_validate_missing_required_libelle():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["enjeux"][0]["libelle"] = ""
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Enjeux" and i["column"] == "libelle" for i in report.errors
    )


def test_validate_duplicate_code():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["enjeux"][1]["code"] = "E1"  # doublon
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any("double" in i["message"] for i in report.errors)


def test_validate_broken_parent_reference():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["pressions"][0]["facteur"] = "F999"  # facteur inexistant
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Pressions" and "F999" in i["message"] for i in report.errors
    )


def test_validate_unknown_nomenclature():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["enjeux"][0]["categorie"] = "Catégorie inexistante"
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(i["column"] == "categorie" for i in report.errors)


def test_validate_indicateur_parent_not_found():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["indicateurs"][0]["parent"] = "ZZZ"
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Indicateurs" and i["column"] == "parent" for i in report.errors
    )


def test_validate_oo_without_parent():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["oo"][0]["pressions"] = ""
    parsed["oo"][0]["enjeu"] = ""
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(i["sheet"] == "OO" for i in report.errors)


def test_validate_intitule_court_too_long():
    """L'intitulé court est plafonné à 25 caractères."""
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["enjeux"][0]["intitule_court"] = "x" * 26
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Enjeux" and i["column"] == "intitule_court"
        for i in report.errors
    )


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------


def test_execute_creates_full_arborescence_with_links():
    user = SuperAdminFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)

    counts = execute_import(plan, _valid_parsed(), user)

    assert counts == {
        "enjeux": 2,
        "facteurs": 1,
        "pressions": 1,
        "olt": 1,
        "ne": 1,
        "oo": 2,
        "ra": 1,
        "indicateurs": 2,
        "metriques": 1,
        "taxons": 0,
        "habitats": 0,
        "geologie": 0,
    }

    # Rattachements : facteur → enjeu E1, OO1 → pression, OO2 → enjeu FCR direct.
    facteur = FacteurInfluence.objects.filter(enjeux__id_pg=plan).first()
    assert facteur is not None and facteur.enjeux.count() == 1

    oo_direct = ObjectifOperationnel.objects.get(libelle="Objectif du FCR")
    assert oo_direct.id_enjeu is not None and oo_direct.pressions.count() == 0

    oo_pression = ObjectifOperationnel.objects.get(libelle="Rouvrir les milieux")
    assert oo_pression.pressions.count() == 1

    # Indicateur XOR : un rattaché au NE, l'autre au RA.
    ind_etat = Indicateur.objects.get(nom_indicateur="Surface")
    assert ind_etat.id_ne is not None and ind_etat.id_resultat_attendu is None
    ind_rep = Indicateur.objects.get(nom_indicateur="Linéaire")
    assert ind_rep.id_resultat_attendu is not None and ind_rep.id_ne is None


def test_execute_refuses_when_invalid():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["enjeux"][0]["libelle"] = ""  # rend le fichier invalide
    with pytest.raises(ValueError):
        execute_import(plan, parsed, user)
    assert plan.enjeux.count() == 0  # transaction annulée


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def test_parse_rejects_non_xlsx():
    with pytest.raises(ArborescenceImportError):
        parse_workbook(b"ceci n'est pas un classeur")


# ---------------------------------------------------------------------------
# Taxons / Habitats (TaxRef / HabRef)
# ---------------------------------------------------------------------------


def test_execute_creates_taxons_and_habitats():
    user = SuperAdminFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    # Les taxons / habitats se rattachent uniquement à un enjeu (jamais à un
    # indicateur).
    parsed["taxons"] = [
        {"cible": "E1", "cd_nom": 60585, "nom": "Loup gris", "_row": 3},
        {"cible": "E2", "cd_nom": "99999", "nom": "", "_row": 4},
    ]
    parsed["habitats"] = [
        {"cible": "E1", "cd_hab": "24.1", "nom": "Rivières", "_row": 3},
        {"cible": "E2", "cd_hab": "22.1", "nom": "Eaux douces", "_row": 4},
    ]

    counts = execute_import(plan, parsed, user)
    assert counts["taxons"] == 2
    assert counts["habitats"] == 2

    enjeu = Enjeu.objects.get(id_pg=plan, libelle="Qualité des eaux")
    assert enjeu.taxons.count() == 1
    assert enjeu.taxons.first().cd_nom == 60585
    assert enjeu.habitats.count() == 1


def test_validate_bio_rejects_indicateur_cible():
    """Une cible pointant sur un indicateur (I…) est refusée : les taxons /
    habitats se rattachent uniquement à un enjeu."""
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["taxons"] = [{"cible": "I1", "cd_nom": 60585, "nom": "Loup", "_row": 3}]
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Taxons" and i["column"] == "cible" for i in report.errors
    )


def test_roundtrip_preserves_taxons_habitats():
    user = SuperAdminFactory()
    _base_nomenclatures()
    source = _build_source_plan(user)
    enjeu = source.enjeux.first()
    CorEnjeuTaxon.objects.create(id_enjeu=enjeu, cd_nom=60585, nom_complet="Loup")
    CorEnjeuHabitat.objects.create(id_enjeu=enjeu, cd_hab="24.1", lb_hab_fr="Rivières")

    content = build_arborescence_workbook(plan=source)
    parsed = parse_workbook(content)
    assert len(parsed["taxons"]) >= 1
    assert len(parsed["habitats"]) >= 1

    target = PlanGestionFactory(id_utilisateur_ajout=user)
    execute_import(target, parsed, user)
    assert CorEnjeuTaxon.objects.filter(id_enjeu__id_pg=target, cd_nom=60585).exists()
    assert CorEnjeuHabitat.objects.filter(
        id_enjeu__id_pg=target, cd_hab="24.1"
    ).exists()


def test_validate_taxon_bad_cd_nom():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["taxons"] = [{"cible": "E1", "cd_nom": "abc", "_row": 3}]
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Taxons" and i["column"] == "cd_nom" for i in report.errors
    )


def test_validate_bio_unknown_cible():
    user = RoleFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["habitats"] = [{"cible": "Z9", "cd_hab": "24.1", "_row": 3}]
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Habitats" and i["column"] == "cible" for i in report.errors
    )


# ---------------------------------------------------------------------------
# Validation contre les référentiels TaxRef / HabRef (résolution à la volée)
# ---------------------------------------------------------------------------


def _seed_taxref(cd_nom=60585, lb_nom="Canis lupus"):
    from apps.taxonomy.models import Taxref

    return Taxref.objects.create(
        cd_nom=cd_nom, lb_nom=lb_nom, nom_complet=f"{lb_nom} Linné"
    )


def _seed_habref(cd_hab=5432, lb_code="7110", lb_hab_fr="Tourbières hautes actives"):
    from apps.habitats.models import Habref

    return Habref.objects.create(cd_hab=cd_hab, lb_code=lb_code, lb_hab_fr=lb_hab_fr)


def test_validate_taxon_unknown_in_taxref():
    user = SuperAdminFactory()
    _base_nomenclatures()
    _seed_taxref()  # référentiel « chargé » → validation d'existence active
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["taxons"] = [{"cible": "E1", "cd_nom": 999999, "nom": "", "_row": 3}]
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Taxons" and "introuvable" in i["message"] for i in report.errors
    )


def test_validate_taxon_resolved_by_name():
    """cd_nom absent + nom reconnu → correction à la volée (avertissement)."""
    user = SuperAdminFactory()
    _base_nomenclatures()
    _seed_taxref(cd_nom=60585, lb_nom="Canis lupus")
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["taxons"] = [{"cible": "E1", "cd_nom": "", "nom": "Canis lupus", "_row": 3}]
    report = validate_import(plan, parsed)
    assert report.can_import, report.errors
    assert any(
        i["level"] == "warning" and i["sheet"] == "Taxons" for i in report.issues
    )
    # L'exécution retient le cd_nom résolu.
    counts = execute_import(plan, parsed, user)
    assert counts["taxons"] == 1
    assert CorEnjeuTaxon.objects.filter(id_enjeu__id_pg=plan, cd_nom=60585).exists()


def test_validate_habitat_unknown_in_habref():
    user = SuperAdminFactory()
    _base_nomenclatures()
    _seed_habref()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["habitats"] = [{"cible": "E1", "cd_hab": 999999, "nom": "", "_row": 3}]
    report = validate_import(plan, parsed)
    assert not report.can_import
    assert any(
        i["sheet"] == "Habitats" and "introuvable" in i["message"]
        for i in report.errors
    )


def test_validate_habitat_resolved_by_typology_code():
    """L'utilisateur saisit le code typologique (lb_code) au lieu du cd_hab."""
    user = SuperAdminFactory()
    _base_nomenclatures()
    _seed_habref(cd_hab=5432, lb_code="7110")
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["habitats"] = [{"cible": "E1", "cd_hab": "7110", "nom": "", "_row": 3}]
    report = validate_import(plan, parsed)
    assert report.can_import, report.errors
    counts = execute_import(plan, parsed, user)
    assert counts["habitats"] == 1
    # Le vrai cd_hab HabRef (5432) est retenu, pas le code typologique.
    assert CorEnjeuHabitat.objects.filter(id_enjeu__id_pg=plan, cd_hab="5432").exists()


# ---------------------------------------------------------------------------
# Modes d'import : create / add / replace
# ---------------------------------------------------------------------------


def test_import_mode_add_appends_without_touching_existing():
    user = SuperAdminFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    EnjeuFactory(id_pg=plan, id_utilisateur_ajout=user, libelle="Enjeu existant")
    parsed = {"enjeux": [_row(code="E1", categorie="ENJEU", libelle="Nouvel enjeu")]}

    report = validate_import(plan, parsed, mode="add")
    assert report.can_import, report.errors
    counts = execute_import(plan, parsed, user, mode="add")
    assert counts["enjeux"] == 1
    assert plan.enjeux.count() == 2  # l'existant est conservé


def test_import_mode_add_rejects_duplicate_libelle():
    user = SuperAdminFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    EnjeuFactory(id_pg=plan, id_utilisateur_ajout=user, libelle="Qualité des eaux")
    parsed = _valid_parsed()  # contient « Qualité des eaux »

    report = validate_import(plan, parsed, mode="add")
    assert not report.can_import
    assert any(
        i["column"] == "libelle" and "existe déjà" in i["message"]
        for i in report.errors
    )


def test_import_mode_create_still_refuses_non_empty():
    user = SuperAdminFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    EnjeuFactory(id_pg=plan, id_utilisateur_ajout=user)
    report = validate_import(plan, _valid_parsed(), mode="create")
    assert not report.can_import


def test_import_mode_replace_purges_both_branches_and_recreates():
    user = SuperAdminFactory()
    _base_nomenclatures()
    source = _build_source_plan(user)  # 1 enjeu, 2 branches, 2 indicateurs
    ind = Indicateur.objects.filter(id_ne__id_olt__id_enjeu__id_pg=source).first()
    OperationFactory(id_indicateur=ind, id_utilisateur_ajout=user)
    old_enjeux = list(source.enjeux.values_list("id_enjeu", flat=True))
    assert source.enjeux.count() == 1
    assert FacteurInfluence.objects.filter(enjeux__id_pg=source).exists()

    parsed = _valid_parsed()
    report = validate_import(source, parsed, mode="replace")
    assert report.can_import, report.errors
    assert any(i["level"] == "warning" for i in report.issues)

    execute_import(source, parsed, user, mode="replace")

    # Ancien contenu (les deux branches + opération) supprimé.
    assert not Enjeu.objects.filter(id_enjeu__in=old_enjeux).exists()
    assert not Operation.objects.filter(id_indicateur=ind).exists()
    # Nouveau contenu créé (2 enjeux du jeu valide, 1 facteur).
    assert source.enjeux.count() == 2
    assert FacteurInfluence.objects.filter(enjeux__id_pg=source).count() == 1


# ---------------------------------------------------------------------------
# Types écologiques / socio-éco (colonnes multi-valeurs → booléens de l'enjeu)
# ---------------------------------------------------------------------------


def test_execute_maps_enjeu_type_flags():
    """Les types écologiques/socio-éco (multi-valeurs) alimentent les booléens."""
    user = SuperAdminFactory()
    _base_nomenclatures()
    plan = PlanGestionFactory(id_utilisateur_ajout=user)
    parsed = _valid_parsed()
    parsed["enjeux"][0]["categorie_ecologique"] = "Oui"
    parsed["enjeux"][0]["types_ecologiques"] = "Habitat,Espèce"
    parsed["enjeux"][1]["categorie_ecologique"] = "Non"
    parsed["enjeux"][1]["types_socioeco"] = "Usages,Développement durable"

    execute_import(plan, parsed, user)

    eco = Enjeu.objects.get(id_pg=plan, libelle="Qualité des eaux")
    assert eco.categorie_ecologique is True
    assert eco.habitat is True and eco.espece is True
    assert eco.patrimoine_geologique is False

    socio = Enjeu.objects.get(id_pg=plan, libelle="Ancrage territorial")
    assert socio.categorie_ecologique is False
    assert socio.usages is True and socio.developpement_durable is True
