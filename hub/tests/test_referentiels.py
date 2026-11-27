"""
#780 — le hub garde toutes les versions des référentiels et leurs
correspondances, et relie les codes d'une version à l'autre dans la recherche :
une action publiée « EI3 » (Eden 62) par une instance compte dans la catégorie
Gestref « CS » ; filtrer le type « CS.1 » la retrouve aussi.
"""
import csv
import json

import pytest

from apps.index import equivalences
from apps.index.models import ContenuIndexe
from apps.nomenclatures.management.commands.import_referentiels import importer
from apps.nomenclatures.models import CorrespondanceReferentiel, VersionReferentiel
from tests.test_exploration import lecture_autorisee, lire, publier_plan  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def referentiels(tmp_path):
    d = tmp_path / 'referentiels_types_action' / 'gestref_v1'
    d.mkdir(parents=True)
    (d / 'version.json').write_text(json.dumps(
        {'code': 'GESTREF_V1', 'libelle': 'Gestref V1', 'depuis': 'EDEN62'}), encoding='utf-8')
    with open(d / 'referentiel.csv', 'w', newline='', encoding='utf-8') as f:
        csv.writer(f).writerows([['code', 'libelle'], ['CS', 'Connaissance'], ['CS.1', 'Études'],
                                 ['IP', 'Interventions'], ['IP.2', 'Habitats']])
    with open(d / 'correspondance.csv', 'w', newline='', encoding='utf-8') as f:
        csv.writer(f).writerows([['ancien_code', 'nouveau_code', 'confiance', 'options', 'note'],
                                 ['EI3', 'CS.1', 'a_arbitrer', '', ''],
                                 ['IP1', 'IP.2', 'sure', '', '']])
    importer(tmp_path)
    return tmp_path


def test_import_garde_les_versions(referentiels):
    v = VersionReferentiel.objects.get(referentiel='TYPE_ACTION', code='GESTREF_V1')
    assert v.depuis == 'EDEN62' and v.lignes.count() == 4
    assert CorrespondanceReferentiel.objects.count() == 2
    # Réimporter ne duplique rien ; une version absente d'une livraison reste.
    importer(referentiels)
    assert CorrespondanceReferentiel.objects.count() == 2


def test_equivalences(referentiels):
    assert equivalences.equivalents('TYPE_ACTION', ['CS.1']) == {'CS.1', 'EI3'}
    assert equivalences.codes_des_categories(['CS']) == {'EI3'}


def _action(code, categorie, titre):
    return {'type_contenu': ContenuIndexe.TYPE_ACTION, 'titre': titre, 'sous_type': categorie,
            'codes_referentiel': [f'TYPE_ACTION:{code}']}


def test_recherche_transverse_entre_versions(referentiels, lire):
    publier_plan('rnf', 1, contenus=[_action('CS.1', 'CS', 'Étude Gestref')])
    publier_plan('cen', 2, contenus=[_action('EI3', 'EI', 'Étude Eden 62'),
                                     _action('IP1', 'IP', 'Restauration Eden 62')])
    titres = {r['titre'] for r in lire('/api/exploration/contenus/', categories_action='CS')['results']}
    assert titres == {'Étude Gestref', 'Étude Eden 62'}
    titres = {r['titre'] for r in lire('/api/exploration/contenus/', types_action='CS.1')['results']}
    assert titres == {'Étude Gestref', 'Étude Eden 62'}


# --------------------------------------------------------------------------- #
# Gestref V1 : une table par version de départ, et la bêta renommée
# --------------------------------------------------------------------------- #

def _version_v1(racine):
    """La vraie V1 : rejointe depuis Eden 62 ou depuis la bêta (renumérotée)."""
    d = racine / 'referentiels_types_action' / 'gestref_v1'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'version.json').write_text(json.dumps({
        'code': 'GESTREF_V1', 'libelle': 'Gestref V1', 'depuis': 'EDEN62',
        'tables': {'EDEN62': 'correspondance.csv', 'GESTREF_BETA': 'correspondance_GESTREF_BETA.csv'},
    }), encoding='utf-8')
    with open(d / 'referentiel.csv', 'w', newline='', encoding='utf-8') as f:
        csv.writer(f).writerows([['code', 'libelle', 'mots_cles'], ['CS', 'Connaissance', ''],
                                 ['CS.1.2', 'Dynamiques hydrologiques', ''],
                                 ['CS.1.3', 'Qualité des eaux', 'État chimique | État écologique']])
    with open(d / 'correspondance.csv', 'w', newline='', encoding='utf-8') as f:
        csv.writer(f).writerows([['ancien_code', 'nouveau_code', 'confiance', 'options', 'note'],
                                 ['CS14.1', 'CS.1.3', 'sure', '', '']])
    with open(d / 'correspondance_GESTREF_BETA.csv', 'w', newline='', encoding='utf-8') as f:
        csv.writer(f).writerows([['ancien_code', 'nouveau_code', 'confiance', 'options', 'note'],
                                 ['CS.1.2', 'CS.1.3', 'sure', '', 'Renuméroté']])


def test_import_lit_une_table_par_version_de_depart(tmp_path):
    _version_v1(tmp_path)
    importer(tmp_path)
    v1 = VersionReferentiel.objects.get(referentiel='TYPE_ACTION', code='GESTREF_V1')
    assert set(CorrespondanceReferentiel.objects.filter(version=v1)
               .values_list('ancien_code', 'nouveau_code')) == {('CS14.1', 'CS.1.3'), ('CS.1.2', 'CS.1.3')}
    # Les mots-clés (niveau 4) ne sont pas des codes du référentiel.
    assert set(v1.lignes.values_list('code', flat=True)) == {'CS', 'CS.1.2', 'CS.1.3'}
    # Une action publiée sous le code de la bêta est retrouvée sous celui de la V1.
    assert equivalences.equivalents('TYPE_ACTION', ['CS.1.3']) == {'CS.1.3', 'CS14.1', 'CS.1.2'}


def test_la_beta_garde_son_contenu_sous_son_nouveau_nom(referentiels):
    """La version importée sous `GESTREF_V1` était la bêta : la migration la
    renomme, et l'import de la vraie V1 ne s'y mêle pas."""
    import importlib

    from django.db import connection
    from django.db.migrations.loader import MigrationLoader

    module = importlib.import_module('apps.nomenclatures.migrations.0004_gestref_beta')
    apps_avant = MigrationLoader(connection).project_state(('nomenclatures', '0004_gestref_beta')).apps
    module.renommer_la_beta(apps_avant, None)
    module.renommer_la_beta(apps_avant, None)   # rejouée : ne change plus rien

    beta = VersionReferentiel.objects.get(referentiel='TYPE_ACTION', code='GESTREF_BETA')
    assert 'bêta' in beta.libelle and beta.lignes.count() == 4
    assert not VersionReferentiel.objects.filter(code='GESTREF_V1').exists()

    _version_v1(referentiels)
    importer(referentiels)
    v1 = VersionReferentiel.objects.get(referentiel='TYPE_ACTION', code='GESTREF_V1')
    assert v1.pk != beta.pk and v1.lignes.count() == 3
    # La bêta n'a rien perdu : ses lignes et ses correspondances depuis Eden 62.
    beta.refresh_from_db()
    assert beta.lignes.count() == 4
    assert CorrespondanceReferentiel.objects.filter(version=beta).count() == 2
