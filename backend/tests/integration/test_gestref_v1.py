"""
Gestref V1 (23/11/2026) et passage depuis plusieurs versions de départ.

La version livrée en octobre 2026 sous le nom « Gestref V1 » était une bêta.
La vraie V1 se rejoint donc depuis deux situations : Eden 62 (instances jamais
passées, dont la production RNF) ou la bêta. Entre la bêta et la V1, des codes
ont été **renumérotés** : « CS.1.2 » y désignait la qualité des eaux, il
désigne maintenant les dynamiques hydrologiques. Ce fichier vérifie :

- la version livrée (trois niveaux de types, le quatrième en mots-clés) ;
- qu'une version porte une table par version de départ ;
- surtout, qu'un code réutilisé **ne change pas de sens en silence** ;
- le renommage de la bêta sur les instances qui l'avaient appliquée.
"""
import csv
import importlib
import json
import re

import pytest
from django.db import connection
from django.db.migrations.loader import MigrationLoader

from apps.core.models import Nomenclature
from apps.plans import referentiel_actions as ref
from apps.plans.models_referentiel import PassageReferentielObjet, VersionReferentielActions
from apps.search import equivalences
from tests.integration.test_referentiel_types_action import _nom, _plan_avec_actions

pytestmark = pytest.mark.django_db


# --------------------------------------------------------------------------- #
# La version livrée
# --------------------------------------------------------------------------- #

class TestVersionLivree:
    @pytest.fixture(scope='class')
    def v1(self):
        return ref.charger_version('gestref_v1')

    def test_trois_niveaux_de_types_le_quatrieme_n_en_est_pas_un(self, v1):
        assert v1.code == 'GESTREF_V1' and v1.libelle == 'Gestref V1'
        assert sorted(v1.codes_categories) == ['AP', 'CO', 'CP', 'CS', 'GE', 'IP', 'SP']
        # Niveau 2 (CS.1) et niveau 3 (CS.1.1) ; jamais de niveau 4 (CS.1.1.1).
        assert {c.count('.') for c in v1.codes_types} == {1, 2}
        assert len(v1.codes_types) == 211

    def test_le_niveau_4_devient_des_mots_cles_de_recherche(self, v1):
        assert v1.mots_cles['CS.1.1'][0].startswith("Suivis des niveaux d'eau")
        assert sum(len(m) for m in v1.mots_cles.values()) == 464
        assert set(v1.mots_cles) <= v1.codes_types
        # Un libellé qui contient un point-virgule reste un seul mot-clé.
        assert any('Reprofilage des berges ; bouchage' in m for m in v1.mots_cles['IP.2.6'])
        assert ref.definition_du_type(v1, 'CS.1.1', 'Études hydrologiques').startswith('Comprend : Suivis')
        assert ref.definition_du_type(v1, 'CS.1', 'Études des eaux') == 'Études des eaux'

    def test_la_beta_est_declaree_provisoire(self, v1):
        assert v1.provisoires == ['GESTREF_BETA']

    def test_une_table_par_version_de_depart(self, v1):
        assert set(v1.tables) == {'EDEN62', 'GESTREF_BETA'}
        assert len(v1.tables['EDEN62']) == 318
        # Chaque cible d'une table est un type de la V1 (vérifié au chargement),
        # jamais une catégorie.
        for table in v1.tables.values():
            for corr in table.values():
                assert all('.' in c for c in corr.options)

    def test_correspondance_officielle_depuis_eden(self, v1):
        eden = v1.tables['EDEN62']
        # Éq. → posé d'office ; Inc. → au choix du référent ; Auc. → sans proposition.
        assert (eden['IP1.1'].nouveau_code, eden['IP1.1'].confiance) == ('IP.2.1', 'sure')
        assert (eden['CS14.2'].nouveau_code, eden['CS14.2'].confiance) == ('CS.1.1', 'sure')
        assert eden['EI3.2'].confiance == 'a_arbitrer'
        assert set(eden['EI3.2'].options) == {'CS.1.1', 'CS.1.2', 'CS.1.4', 'CS.1.5'}
        assert (eden['MS5'].nouveau_code, eden['MS5'].confiance, eden['MS5'].options) == ('', 'a_arbitrer', [])
        # La catégorie CP, écartée de la bêta, est proposée.
        assert 'CP.2.5' in eden['IP1.5.3'].options

    def test_codes_renumerotes_depuis_la_beta(self, v1):
        beta = v1.tables['GESTREF_BETA']
        # Toute la série « études des eaux » a tourné d'un cran.
        assert [beta[c].nouveau_code for c in ('CS.1.2', 'CS.1.3', 'CS.1.4', 'CS.1.5')] == [
            'CS.1.3', 'CS.1.4', 'CS.1.5', 'CS.1.2']
        assert all(beta[c].confiance == 'sure' for c in ('CS.1.2', 'IP.2.2', 'CS.14', 'CS.16'))
        # Un type scindé : au référent de choisir.
        assert beta['GE.2.1'].confiance == 'a_arbitrer' and beta['GE.2.1'].options == ['GE.1.5', 'GE.2.1']
        # Un code qui ne change pas de sens n'a pas de ligne : il est repris tel quel.
        assert 'CS.4.1' not in beta and 'CS.4.1' in v1.codes_types


# --------------------------------------------------------------------------- #
# Passer de la bêta à la V1 : un code réutilisé ne change pas de sens en silence
# --------------------------------------------------------------------------- #

def _ecrire(dossier, nom, meta, types, tables):
    d = dossier / nom
    d.mkdir()
    (d / 'version.json').write_text(json.dumps(meta), encoding='utf-8')
    with open(d / 'referentiel.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['code', 'libelle', 'mots_cles'])
        w.writerows(types)
    for fichier, lignes in tables.items():
        with open(d / fichier, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['ancien_code', 'nouveau_code', 'confiance', 'options', 'note'])
            w.writerows(lignes)
    return nom


@pytest.fixture
def versions(tmp_path, monkeypatch):
    """Une bêta puis une V1 miniatures, avec la renumérotation de Gestref."""
    monkeypatch.setattr(ref, 'DOSSIER_REFERENTIELS', tmp_path)
    monkeypatch.setattr(ref.transaction, 'on_commit', lambda f, *a, **k: f())
    _ecrire(tmp_path, 'beta', {'code': 'TEST_BETA', 'libelle': 'Bêta', 'depuis': 'EDEN62'}, [
        ['CS', 'Connaissance', ''], ['GE', 'Équipements', ''],
        ['CS.1.2', 'Qualité des eaux', ''], ['CS.1.3', "Cours d'eau", ''],
        ['CS.4.1', 'Arachnides', ''], ['GE.2.1', 'Signalétique et équipements', ''],
    ], {'correspondance.csv': [
        # Table d'essai : fausse (les facteurs abiotiques ne sont pas des arachnides).
        ['CS14', 'CS.4.1', 'sure', '', ''],
        ['EI3', '', 'a_arbitrer', '', ''],
    ]})
    _ecrire(tmp_path, 'v1', {
        'code': 'TEST_V1', 'libelle': 'V1', 'depuis': 'EDEN62',
        'tables': {'EDEN62': 'correspondance.csv', 'TEST_BETA': 'correspondance_TEST_BETA.csv'},
        'versions_provisoires': ['TEST_BETA'],
    }, [
        ['CS', 'Connaissance', ''], ['GE', 'Équipements', ''],
        ['CS.1.2', 'Dynamiques hydrologiques', ''], ['CS.1.3', 'Qualité des eaux', 'État chimique | État écologique'],
        ['CS.1.4', "Cours d'eau", ''], ['CS.4.1', 'Arachnides et araignées', ''],
        ['GE.1.5', 'Signalétique', ''], ['GE.2.1', 'Équipements de travail', ''],
    ], {
        'correspondance.csv': [['CS14', 'CS.1.3', 'sure', '', ''],
                               ['EI3', 'CS.1.2', 'probable', '', 'Correspondance officielle']],
        'correspondance_TEST_BETA.csv': [
            ['CS.1.2', 'CS.1.3', 'sure', '', 'Renuméroté'],
            ['CS.1.3', 'CS.1.4', 'sure', '', 'Renuméroté'],
            ['GE.2.1', 'GE.1.5', 'a_arbitrer', 'GE.1.5|GE.2.1', 'Scindé'],
        ],
    })
    return {'cs14': _nom(ref.TYPE_ACTION, 'CS14', 'Suivi des facteurs abiotiques'),
            'ei3': _nom(ref.TYPE_ACTION, 'EI3', 'État des lieux des facteurs abiotiques')}


def _type(code, actif=True):
    return Nomenclature.objects.get(id_type__mnemonique=ref.TYPE_ACTION, cd_nomenclature=code, actif=actif)


@pytest.fixture
def en_beta(versions):
    """Une instance passée en bêta, avec quatre actions classées dans ses types."""
    ref.appliquer(ref.charger_version('beta'), envoyer_email=False)
    plan, ops = _plan_avec_actions(
        'valide', *[(_type(c), None) for c in ('CS.1.2', 'CS.1.3', 'CS.4.1', 'GE.2.1')])
    return dict(zip(('qualite', 'cours_eau', 'arachnides', 'signaletique'), ops))


def _relu(op):
    op.refresh_from_db()
    return op.id_type_action.cd_nomenclature, op.id_type_action.label


class TestDeLaBetaALaV1:
    def test_la_simulation_prend_la_table_de_la_beta(self, en_beta):
        rapport = ref.simuler(ref.charger_version('v1'))
        assert rapport['en_service'] == 'TEST_BETA' and rapport['sans_table'] is False
        assert rapport['tables'] == ['EDEN62', 'TEST_BETA']
        assert rapport['actions']['sure'] == 3 and rapport['actions']['a_arbitrer'] == 1

    def test_une_action_garde_son_sens_pas_son_code(self, en_beta):
        """« Qualité des eaux » était CS.1.2 ; ce code désigne maintenant les
        dynamiques hydrologiques. L'action doit rester « qualité des eaux »."""
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        assert _relu(en_beta['qualite']) == ('CS.1.3', 'Qualité des eaux')
        assert _relu(en_beta['cours_eau']) == ('CS.1.4', "Cours d'eau")

    def test_l_ancienne_ligne_n_est_pas_relibellee(self, en_beta):
        avant = _type('CS.1.2').pk
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        ancienne = Nomenclature.objects.get(pk=avant)
        assert (ancienne.actif, ancienne.label) == (False, 'Qualité des eaux')
        nouvelle = _type('CS.1.2')
        assert nouvelle.pk != avant and nouvelle.label == 'Dynamiques hydrologiques'

    def test_un_code_inchange_garde_sa_ligne(self, en_beta):
        """Libellé retouché, même sens : rien à faire pour l'action."""
        avant = _type('CS.4.1').pk
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        en_beta['arachnides'].refresh_from_db()
        assert en_beta['arachnides'].id_type_action_id == avant
        assert _type('CS.4.1').label == 'Arachnides et araignées'

    def test_un_type_scinde_reste_a_arbitrer_sous_son_ancien_libelle(self, en_beta):
        """Cohabitation : l'action garde l'ancien type, visible comme ancien —
        pas le type de même code de la V1, qui dit autre chose."""
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        op = en_beta['signaletique']
        assert _relu(op) == ('GE.2.1', 'Signalétique et équipements')
        assert op.id_type_action.actif is False
        assert _type('GE.2.1').label == 'Équipements de travail'
        attente = PassageReferentielObjet.objects.get(operation=op)
        assert attente.statut == PassageReferentielObjet.STATUT_A_ACTUALISER
        assert attente.options == ['GE.1.5', 'GE.2.1']

    def test_les_mots_cles_accompagnent_le_type(self, en_beta):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        assert _type('CS.1.3').definition == 'Comprend : État chimique ; État écologique'
        assert _type('CS.1.4').definition == "Cours d'eau"

    def test_annuler_rend_la_beta_telle_qu_elle_etait(self, en_beta):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        ref.annuler(ref.charger_version('v1'))
        assert _relu(en_beta['qualite']) == ('CS.1.2', 'Qualité des eaux')
        assert _relu(en_beta['cours_eau']) == ('CS.1.3', "Cours d'eau")
        assert en_beta['qualite'].id_type_action.actif is True
        assert ref.version_courante().code == 'TEST_BETA'

    def test_rejouer_le_passage_ne_multiplie_pas_les_lignes(self, en_beta):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        lignes = Nomenclature.objects.filter(id_type__mnemonique=ref.TYPE_ACTION).count()
        ref.annuler(ref.charger_version('v1'))
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        assert Nomenclature.objects.filter(id_type__mnemonique=ref.TYPE_ACTION).count() == lignes
        assert _relu(en_beta['qualite']) == ('CS.1.3', 'Qualité des eaux')


class TestLaBetaEtaitUnEssai:
    """La bêta avait été livrée avec une table d'essai depuis Eden 62 : ce que
    son passage a converti d'office ne vaut rien. Ces actions repartent de leur
    type Eden 62 et suivent la correspondance officielle."""

    @pytest.fixture
    def instance(self, versions):
        from tests.factories.users import SuperAdminFactory
        plan, (auto, corrigee, en_attente) = _plan_avec_actions(
            'valide', (versions['cs14'], None), (versions['cs14'], None), (versions['ei3'], None))
        ref.appliquer(ref.charger_version('beta'), envoyer_email=False)
        # Un référent corrige une action à la main, dans les termes de la bêta.
        corrigee.refresh_from_db()
        ref.actualiser_type(corrigee, _type('CS.1.2'), SuperAdminFactory(),
                            type_attendu_id=corrigee.id_type_action_id)
        # Une action est saisie après coup, directement dans la bêta.
        _plan2, (saisie,) = _plan_avec_actions('draft', (_type('CS.1.3'), None))
        return {'auto': auto, 'corrigee': corrigee, 'en_attente': en_attente, 'saisie': saisie}

    def test_la_beta_avait_mal_converti(self, instance):
        assert _relu(instance['auto']) == ('CS.4.1', 'Arachnides')
        assert _relu(instance['en_attente'])[0] == 'EI3'

    def test_la_simulation_dit_combien_repartent_de_leur_origine(self, instance):
        rapport = ref.simuler(ref.charger_version('v1'))
        assert rapport['repris_de_l_origine'] == 2

    def test_une_action_convertie_d_office_suit_la_correspondance_officielle(self, instance):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        # Pas « Arachnides et araignées » (même code CS.4.1, repris tel quel
        # par la V1) : son type Eden 62 était « facteurs abiotiques ».
        assert _relu(instance['auto']) == ('CS.1.3', 'Qualité des eaux')
        entree = PassageReferentielObjet.objects.filter(operation=instance['auto']).order_by('-pk').first()
        assert entree.ancien_code == 'CS.4.1' and 'CS14' in entree.note

    def test_une_action_restee_a_arbitrer_recoit_la_proposition_officielle(self, instance):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        assert _relu(instance['en_attente']) == ('CS.1.2', 'Dynamiques hydrologiques')

    def test_un_choix_fait_a_la_main_est_respecte(self, instance):
        """Le référent avait choisi « qualité des eaux » (CS.1.2 de la bêta) :
        ce choix suit la table de la bêta, pas le type Eden 62 d'origine."""
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        assert _relu(instance['corrigee']) == ('CS.1.3', 'Qualité des eaux')
        entree = PassageReferentielObjet.objects.filter(operation=instance['corrigee']).order_by('-pk').first()
        assert 'CS14' not in entree.note

    def test_une_action_saisie_dans_la_beta_suit_sa_table(self, instance):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        assert _relu(instance['saisie']) == ('CS.1.4', "Cours d'eau")

    def test_annuler_rend_l_etat_de_la_beta(self, instance):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        ref.annuler(ref.charger_version('v1'))
        assert _relu(instance['auto']) == ('CS.4.1', 'Arachnides')
        assert _relu(instance['en_attente'])[0] == 'EI3'

    def test_sans_version_provisoire_les_conversions_sont_enchainees(self, instance, tmp_path):
        """Entre deux versions officielles, on part du type en service."""
        meta = json.loads((tmp_path / 'v1' / 'version.json').read_text())
        del meta['versions_provisoires']
        (tmp_path / 'v1' / 'version.json').write_text(json.dumps(meta))
        assert ref.simuler(ref.charger_version('v1'))['repris_de_l_origine'] == 0
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        assert _relu(instance['auto']) == ('CS.4.1', 'Arachnides et araignées')


class TestImportDUnClasseurDUneAutreVersion:
    """Un classeur d'actions écrit « CODE — libellé ». Exporté d'une instance en
    bêta, il cite des codes qui ont changé de sens : on suit le libellé."""

    def test_instance_passee_de_la_beta_a_la_v1(self, en_beta):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        resolveur = ref.ResolveurTypesImport()
        # « CS.1.2 » de la bêta : converti par la table de la bêta.
        ancien = resolveur.resoudre('CS.1.2 — Qualité des eaux')
        assert (ancien.type.cd_nomenclature, ancien.type.label) == ('CS.1.3', 'Qualité des eaux')
        assert ancien.converti is True
        # « CS.1.2 » de la V1 : le type en service.
        actuel = resolveur.resoudre('CS.1.2 — Dynamiques hydrologiques')
        assert (actuel.type.cd_nomenclature, actuel.converti) == ('CS.1.2', False)
        # Type scindé : gardé tel quel, « à actualiser ».
        scinde = resolveur.resoudre('GE.2.1 — Signalétique et équipements')
        assert scinde.a_actualiser is True and scinde.type.actif is False

    def test_instance_venue_d_eden_qui_n_a_jamais_connu_la_beta(self, versions):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        importe = ref.ResolveurTypesImport().resoudre('CS.1.2 — Qualité des eaux')
        assert (importe.type.cd_nomenclature, importe.type.label) == ('CS.1.3', 'Qualité des eaux')

    def test_libelle_simplement_retouche_le_code_fait_foi(self, en_beta):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        importe = ref.ResolveurTypesImport().resoudre('CS.4.1 — Arachnides')
        assert (importe.type.cd_nomenclature, importe.converti) == ('CS.4.1', False)


class TestImportParUnePrecisionDeNiveau4:
    """#914 — une cellule qui donne un libellé de niveau 4 (une précision du
    type, « Comprend : … ») désigne son type de niveau 3, s'il est seul à
    l'avoir parmi les types actifs."""

    @pytest.fixture
    def en_v1(self, versions):
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        return ref.ResolveurTypesImport

    def test_une_precision_designe_son_type(self, en_v1):
        importe = en_v1().resoudre('État chimique')
        assert importe is not None
        assert (importe.type.cd_nomenclature, importe.converti) == ('CS.1.3', False)

    def test_sans_accent_ni_majuscule(self, en_v1):
        assert en_v1().resoudre('etat ECOLOGIQUE').type.cd_nomenclature == 'CS.1.3'

    def test_la_parenthese_de_la_precision_est_facultative(self, en_v1):
        Nomenclature.objects.filter(cd_nomenclature='CS.1.2', actif=True).update(
            definition="Comprend : Suivis des niveaux d'eau ; "
                       "Suivis piézométriques (dont relevés des piézomètres)")
        resolveur = en_v1()
        assert resolveur.resoudre('Suivis piézométriques').type.cd_nomenclature == 'CS.1.2'
        assert resolveur.resoudre(
            'Suivis piézométriques (dont relevés des piézomètres)').type.cd_nomenclature == 'CS.1.2'

    def test_une_precision_qui_contient_un_point_virgule(self, en_v1):
        Nomenclature.objects.filter(cd_nomenclature='CS.1.4', actif=True).update(
            definition='Comprend : Reprofilage des berges ; bouchage des drains ; Curage')
        resolveur = en_v1()
        assert resolveur.resoudre('Reprofilage des berges ; bouchage des drains').type.cd_nomenclature == 'CS.1.4'
        assert resolveur.resoudre('Curage').type.cd_nomenclature == 'CS.1.4'

    def test_une_precision_de_plusieurs_types_ne_designe_rien(self, en_v1):
        Nomenclature.objects.filter(cd_nomenclature='CS.1.4', actif=True).update(
            definition='Comprend : État chimique')
        assert en_v1().resoudre('État chimique') is None

    def test_une_valeur_inconnue_ne_designe_rien(self, en_v1):
        assert en_v1().resoudre('Comprend') is None
        assert en_v1().resoudre('Inventaire des licornes') is None

    def test_le_libelle_d_un_type_passe_avant_une_precision(self, en_v1):
        Nomenclature.objects.filter(cd_nomenclature='CS.1.4', actif=True).update(
            definition='Comprend : Qualité des eaux')
        assert en_v1().resoudre('Qualité des eaux').type.cd_nomenclature == 'CS.1.3'


class TestDepuisEden:
    def test_une_instance_jamais_passee_va_droit_a_la_v1(self, versions):
        """La production n'a jamais appliqué la bêta : elle prend la table d'Eden 62."""
        _plan, (op,) = _plan_avec_actions('valide', (versions['cs14'], None))
        rapport = ref.simuler(ref.charger_version('v1'))
        assert rapport['en_service'] == 'EDEN62' and rapport['sans_table'] is False
        ref.appliquer(ref.charger_version('v1'), envoyer_email=False)
        assert _relu(op) == ('CS.1.3', 'Qualité des eaux')

    def test_version_de_depart_sans_table(self, versions):
        VersionReferentielActions.objects.create(
            code='AUTRE', libelle='Autre', referentiel=ref.REFERENTIEL_TYPES_ACTION,
            courante=True, lignes=[])
        rapport = ref.simuler(ref.charger_version('v1'))
        assert rapport['sans_table'] is True and rapport['en_service'] == 'AUTRE'

    def test_table_annoncee_mais_absente(self, versions, tmp_path):
        (tmp_path / 'v1' / 'correspondance_TEST_BETA.csv').unlink()
        with pytest.raises(ref.ReferentielErreur, match='introuvable'):
            ref.charger_version('v1')

    def test_la_version_de_depart_declaree_doit_avoir_sa_table(self, versions, tmp_path):
        meta = json.loads((tmp_path / 'v1' / 'version.json').read_text())
        meta['tables'] = {'TEST_BETA': 'correspondance_TEST_BETA.csv'}
        (tmp_path / 'v1' / 'version.json').write_text(json.dumps(meta))
        with pytest.raises(ref.ReferentielErreur, match='EDEN62'):
            ref.charger_version('v1')


# --------------------------------------------------------------------------- #
# La bêta change de nom sur les instances qui l'avaient appliquée
# --------------------------------------------------------------------------- #

class TestRenommageDeLaBeta:
    @pytest.fixture
    def migration(self):
        module = importlib.import_module('apps.plans.migrations.0156_gestref_beta')
        etat = MigrationLoader(connection).project_state(('plans', '0156_gestref_beta'))
        return module, etat.apps

    def test_instance_en_beta(self, migration):
        module, apps = migration
        ligne = _nom(ref.TYPE_ACTION, 'CS.1.2', 'Qualité des eaux')
        Nomenclature.objects.filter(pk=ligne.pk).update(source='GESTREF_V1')
        VersionReferentielActions.objects.create(
            code='GESTREF_V1', libelle='Gestref V1', referentiel=ref.REFERENTIEL_TYPES_ACTION,
            courante=True, lignes=[{'id': ligne.pk, 'code': 'CS.1.2'}])

        module.renommer_la_beta(apps, None)
        module.renommer_la_beta(apps, None)   # rejouée : ne change plus rien

        version = VersionReferentielActions.objects.get()
        assert (version.code, version.courante) == ('GESTREF_BETA', True)
        assert 'bêta' in version.libelle
        assert version.lignes == [{'id': ligne.pk, 'code': 'CS.1.2'}]
        assert Nomenclature.objects.get(pk=ligne.pk).source == 'GESTREF_BETA'
        # Le passage vers la vraie V1 n'est plus refusé comme « déjà en service ».
        assert ref.version_de_depart(ref.charger_version('gestref_v1')).code == 'GESTREF_BETA'

    def test_instance_restee_en_eden_rien_a_renommer(self, migration):
        module, apps = migration
        module.renommer_la_beta(apps, None)
        assert not VersionReferentielActions.objects.exists()

    def test_retour(self, migration):
        module, apps = migration
        VersionReferentielActions.objects.create(
            code='GESTREF_BETA', libelle='Gestref bêta', referentiel=ref.REFERENTIEL_TYPES_ACTION, lignes=[])
        module.rendre_son_nom(apps, None)
        assert VersionReferentielActions.objects.get().code == 'GESTREF_V1'


# --------------------------------------------------------------------------- #
# Exploration : les deux tables alimentent les équivalences
# --------------------------------------------------------------------------- #

def test_equivalences_lisent_toutes_les_tables(tmp_path):
    d = tmp_path / 'referentiels_types_action' / 'v1'
    d.mkdir(parents=True)
    (d / 'correspondance.csv').write_text(
        'ancien_code,nouveau_code,confiance,options,note\nCS14,CS.1.3,sure,,\n', encoding='utf-8')
    (d / 'correspondance_BETA.csv').write_text(
        'ancien_code,nouveau_code,confiance,options,note\nCS.1.2,CS.1.3,sure,,\n', encoding='utf-8')
    equivalences._graphe.cache_clear()
    assert equivalences.equivalents('TYPE_ACTION', ['CS.1.3'], tmp_path) == {'CS.1.3', 'CS14', 'CS.1.2'}
    equivalences._graphe.cache_clear()


def test_aucun_code_de_niveau_4_dans_les_tables_livrees():
    v1 = ref.charger_version('gestref_v1')
    niveau_4 = re.compile(r'^[A-Z]{2}\.\d+\.\d+\.\d+$')
    for table in v1.tables.values():
        for corr in table.values():
            assert not any(niveau_4.match(c) for c in [corr.nouveau_code, *corr.options])
