"""
#921 — une version arrive alors que des éléments attendent encore le choix
d'un référent depuis le passage précédent.

- Les tables de chaque version appliquée sont gardées en base : seul le
  dossier de la dernière version est livré (#791).
- Un élément resté « à actualiser » garde ses aides : options et suggestion
  converties par la nouvelle table, notes mises bout à bout ; l'ancienne
  entrée passe « reportée », la nouvelle la désigne (`precedent`).
- Une table livrée directement depuis la version de l'élément passe avant.
- Un élément sans entrée au journal, dont le type vient d'une version plus
  ancienne, suit les tables gardées jusqu'à la nouvelle version.
- Annuler le nouveau passage remet l'ancienne entrée « à actualiser ».
- Un choix fait dans un passage annulé vers une autre version est repris
  s'il a un équivalent unique.
"""
import csv
import json

import pytest

from apps.notifications.models import Notification
from apps.plans import referentiel_actions as ref
from apps.plans.models_referentiel import PassageReferentielObjet, VersionReferentielActions
from apps.plans.referentiels import enchainement, moteur
from tests.factories.enjeux import OperationFactory
from tests.integration.test_referentiel_types_action import (  # noqa: F401 (fixtures)
    _appliquer, _type, plans, referentiel,
)
from tests.integration.test_referentiels_generiques import (  # noqa: F401 (fixtures)
    _appliquer as _appliquer_generique, _ecrire, donnees,
)

pytestmark = pytest.mark.django_db

S = PassageReferentielObjet


def _ecrire_v2(dossier, *, tables=None, eden=None):
    """Test V2 : CS.1 devient CS.2, CS.1.1 se scinde en CS.2.1 / CS.2.2,
    GE.1 devient GE.2."""
    d = dossier / 'test_v2'
    d.mkdir()
    meta = {'code': 'TEST_V2', 'libelle': 'Test V2', 'depuis': 'TEST_V1',
            'exclure_categories': ['CP']}
    if eden is not None:
        meta['tables'] = {'TEST_V1': 'correspondance.csv', 'EDEN62': 'depuis_eden.csv'}
        with open(d / 'depuis_eden.csv', 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['ancien_code', 'nouveau_code', 'confiance', 'options', 'note'])
            w.writerows(eden)
    (d / 'version.json').write_text(json.dumps(meta), encoding='utf-8')
    with open(d / 'referentiel.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['code', 'libelle'])
        w.writerows([['CS', 'Connaissance (V2)'], ['CS.2', 'Études des eaux'],
                     ['CS.2.1', 'Hydrologie'], ['CS.2.2', 'Hydrogéologie'],
                     ['GE', 'Gestion des équipements'], ['GE.2', 'Infrastructures']])
    with open(d / 'correspondance.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['ancien_code', 'nouveau_code', 'confiance', 'options', 'note'])
        w.writerows(tables or [['CS.1', 'CS.2', 'sure', '', 'Renuméroté'],
                               ['CS.1.1', '', 'a_arbitrer', 'CS.2.1|CS.2.2', 'Scindé'],
                               ['GE.1', 'GE.2', 'sure', '', '']])
    return 'test_v2'


@pytest.fixture
def v2(referentiel, plans, tmp_path):
    """Test V1 appliqué ; Test V2 livré."""
    _appliquer(referentiel, envoyer_email=False)
    return _ecrire_v2(tmp_path)


def _v2(nom='test_v2'):
    return ref.charger_version(nom)


def _derniere(op):
    return S.objects.filter(operation=op).select_related('passage', 'precedent').order_by('-pk').first()


class TestTablesGardees:
    def test_le_passage_garde_ses_tables(self, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        v1 = VersionReferentielActions.objects.get(code='TEST_V1')
        assert v1.tables['EDEN62']['CS8'] == ['CS.1', 'a_arbitrer', 'Faune : à préciser',
                                              ['CS.1', 'CS.1.1']]
        assert v1.tables['EDEN62']['CS14'][:2] == ['CS.1.1', 'sure']

    def test_releve_des_tables_d_une_version_deja_appliquee(self, referentiel, plans):
        """La migration relève les tables d'une version appliquée avant #921,
        tant que son dossier est livré ; une version déjà relevée n'est pas
        touchée."""
        _appliquer(referentiel, envoyer_email=False)
        VersionReferentielActions.objects.filter(code='TEST_V1').update(tables={})
        assert enchainement.relever_tables_livrees(VersionReferentielActions) == 1
        assert VersionReferentielActions.objects.get(code='TEST_V1').tables['EDEN62']['CS8'][0] == 'CS.1'
        assert enchainement.relever_tables_livrees(VersionReferentielActions) == 0


class TestEnAttenteDuPassagePrecedent:
    def test_les_aides_sont_converties(self, v2, plans):
        ref.appliquer(_v2(), envoyer_email=False)
        op = plans['op_arb']
        op.refresh_from_db()
        assert op.id_type_action.cd_nomenclature == 'CS8'       # toujours en attente
        e = _derniere(op)
        assert e.statut == S.STATUT_A_ACTUALISER
        # CS.1 → CS.2 (la suggestion, équivalent unique), CS.1.1 → CS.2.1 | CS.2.2.
        assert e.suggestion_code == 'CS.2'
        assert e.options == ['CS.2', 'CS.2.1', 'CS.2.2']
        assert e.note == ('Codification unique Eden 62 → Test V1 : Faune : à préciser · '
                          'Test V1 → Test V2 : Renuméroté ; Scindé')
        assert e.precedent.passage.cible.code == 'TEST_V1'
        assert e.precedent.statut == S.STATUT_REPORTE

    def test_une_suggestion_sans_equivalent_est_retiree_avec_une_note(self, v2, plans):
        S.objects.filter(operation=plans['op_ei']).update(suggestion_code='XX.9',
                                                          options=['XX.9', 'CS.1'])
        ref.appliquer(_v2(), envoyer_email=False)
        e = _derniere(plans['op_ei'])
        assert e.suggestion_code == '' and e.options == ['CS.2']
        assert 'La suggestion du passage précédent (XX.9) n\'existe plus en Test V2' in e.note

    def test_le_choix_se_fait_ensuite_comme_d_habitude(self, v2, plans):
        ref.appliquer(_v2(), envoyer_email=False)
        op = plans['op_arb2']
        op.refresh_from_db()
        ref.actualiser_type(op, _type('CS.2.1'), plans['alice'], type_attendu_id=op.id_type_action_id)
        op.refresh_from_db()
        assert op.id_type_action.cd_nomenclature == 'CS.2.1'

    def test_une_table_directe_passe_avant(self, referentiel, plans, tmp_path):
        _appliquer(referentiel, envoyer_email=False)
        _ecrire_v2(tmp_path, eden=[['CS8', '', 'a_arbitrer', 'CS.2.2', 'Faune : directement']])
        ref.appliquer(_v2(), envoyer_email=False)
        e = _derniere(plans['op_arb'])
        assert e.statut == S.STATUT_A_ACTUALISER
        assert e.options == ['CS.2.2'] and e.note == 'Faune : directement'
        assert e.precedent.statut == S.STATUT_REPORTE

    def test_la_simulation_annonce_les_elements_en_attente(self, v2, plans):
        rapport = ref.simuler(_v2())
        attente = rapport['attente']
        assert attente['total'] == 3 and attente['vers'] == 'Test V1'
        assert attente['suggestions_perdues'] == 0
        assert {p['plan']: p['n'] for p in attente['plans']} == {
            plans['p1'].nom: 2, plans['p2'].nom: 1}

    def test_la_page_des_referents_dit_depuis_quand(self, api_client, v2, plans):
        v1 = ref.passage_en_service()
        ref.appliquer(_v2(), envoyer_email=False)
        api_client.force_authenticate(user=plans['alice'])
        r = api_client.get('/api/plans/referentiel-actions/a-actualiser/')
        items = [a for p in r.data['plans'] for a in p['a_actualiser']]
        arb = next(a for a in items if a['id_operation'] == plans['op_arb'].pk)
        assert arb['en_attente_depuis'] == v1.date_application

    def test_une_seule_notification_par_referent(self, v2, plans):
        ref.appliquer(_v2(), envoyer_email=False)
        notifs = Notification.objects.filter(notification_type='referentiel_actions',
                                             recipient=plans['alice'])
        assert notifs.count() == 1
        assert 'attendaient encore votre choix depuis le passage du' in notifs.get().message

    def test_annuler_remet_l_ancienne_entree_a_actualiser(self, v2, plans):
        ref.appliquer(_v2(), envoyer_email=False)
        ref.annuler(_v2())
        e = ref.objet_en_attente(plans['op_arb'])
        assert e is not None and e.passage.cible.code == 'TEST_V1'
        bob = Notification.objects.get(notification_type='referentiel_annule', recipient=plans['bob'])
        assert 'attendent de nouveau votre choix' in bob.message


class TestSansEntreeAuJournal:
    def test_le_type_d_une_version_ancienne_suit_les_tables(self, v2, referentiel, plans):
        """Une action saisie après Test V1 avec un type Eden (import d'un
        ancien classeur) : Eden → V1 (gardée en base) → V2 (livrée)."""
        op = OperationFactory(id_type_action=referentiel['ci2'])
        ref.appliquer(_v2(), envoyer_email=False)
        op.refresh_from_db()
        assert op.id_type_action.cd_nomenclature == 'GE.2'
        e = _derniere(op)
        assert e.confiance == 'probable' and e.statut == S.STATUT_APPLIQUE
        assert 'Codification unique Eden 62 → Test V1' in e.note

    def test_sans_equivalent_unique_l_action_attend_un_choix(self, v2, referentiel, plans):
        op = OperationFactory(id_type_action=referentiel['cs14'])   # → CS.1.1 → scindé
        ref.appliquer(_v2(), envoyer_email=False)
        e = _derniere(op)
        assert e.statut == S.STATUT_A_ACTUALISER and e.options == ['CS.2.1', 'CS.2.2']


class TestRepriseVersUneAutreVersion:
    def test_un_choix_a_equivalent_unique_est_repris(self, referentiel, plans, tmp_path):
        _appliquer(referentiel, envoyer_email=False)
        op = plans['op_arb2']
        op.refresh_from_db()
        ref.actualiser_type(op, _type('CS.1'), plans['alice'], type_attendu_id=op.id_type_action_id)
        ref.annuler(ref.charger_version(referentiel['nom']))
        _ecrire_v2(tmp_path, eden=[['CS8', '', 'a_arbitrer', 'CS.2.1|CS.2.2', '']])
        ref.appliquer(_v2(), envoyer_email=False)
        op.refresh_from_db()
        assert op.id_type_action.cd_nomenclature == 'CS.2'
        e = _derniere(op)
        assert e.statut == S.STATUT_ACTUALISE and e.actualise_par == plans['alice']
        assert 'Repris du passage annulé vers Test V1' in e.note

    def test_un_choix_sans_equivalent_unique_ne_l_est_pas(self, referentiel, plans, tmp_path):
        _appliquer(referentiel, envoyer_email=False)
        op = plans['op_arb2']
        op.refresh_from_db()
        ref.actualiser_type(op, _type('CS.1.1'), plans['alice'], type_attendu_id=op.id_type_action_id)
        ref.annuler(ref.charger_version(referentiel['nom']))
        _ecrire_v2(tmp_path, eden=[['CS8', '', 'a_arbitrer', 'CS.2.1|CS.2.2', '']])
        ref.appliquer(_v2(), envoyer_email=False)
        e = _derniere(op)
        assert e.statut == S.STATUT_A_ACTUALISER
        assert "n'a pas pu être repris : pas d'équivalent unique en Test V2" in e.note


class TestMoteurGenerique:
    @pytest.fixture
    def v20(self, donnees, tmp_path):
        _appliquer_generique('TAXREF', 'v19')
        _ecrire(tmp_path, 'taxref', 'v20', {'code': 'TAXREF_V20', 'libelle': 'TaxRef v20',
                                            'depuis': 'TAXREF_V19'},
                [['200', 'Taxon fusionné'], ['301', 'Taxon A'], ['302', 'Taxon B1'],
                 ['303', 'Taxon B2']],
                [['201', '301', 'sure', '', ''], ['202', '', 'a_arbitrer', '302|303', 'Scission']])
        return 'v20'

    def test_l_element_en_attente_garde_ses_aides(self, v20, donnees):
        _appliquer_generique('TAXREF', v20)
        e = S.objects.filter(cible='enjeu_taxon', ancien_code='101').order_by('-pk').first()
        assert e.passage.cible.code == 'TAXREF_V20' and e.statut == S.STATUT_A_ACTUALISER
        assert e.options == ['301', '302', '303']
        assert e.precedent.statut == S.STATUT_REPORTE
        assert e.note.startswith('TaxRef v18 → TaxRef v19 : Scission · TaxRef v19 → TaxRef v20')

    def test_tables_gardees_et_annulation(self, v20, donnees):
        assert VersionReferentielActions.objects.get(code='TAXREF_V19').tables['TAXREF_V18']['101'][1] \
            == 'a_arbitrer'
        _appliquer_generique('TAXREF', v20)
        r = moteur.referentiel('TAXREF')
        moteur.annuler(r, moteur.charger(r, v20))
        e = moteur.objets_courants(r).get(cible='enjeu_taxon', ancien_code='101')
        assert e.passage.cible.code == 'TAXREF_V19' and e.statut == S.STATUT_A_ACTUALISER

    def test_simulation(self, v20, donnees):
        r = moteur.referentiel('TAXREF')
        rapport = moteur.simuler(r, moteur.charger(r, v20))
        assert rapport['attente']['total'] == 1


def test_convertir_enchainer_unitaires():
    C = ref.Correspondance
    etape = enchainement.Etape('V1', 'V2', {'A': C('B', 'sure', 'n1', ['B']),
                                            'X': C('', 'a_arbitrer', '', ['Y', 'Z'])}, {'B', 'Y', 'Z', 'K'})
    assert enchainement.convertir('K', etape) == (['K'], 'sure', '')
    assert enchainement.convertir('Q', etape) == ([], 'a_arbitrer', '')
    assert enchainement.enchainer('A', [etape]) == ('B', 'sure', 'V1 → V2 : n1', ['B'])
    code, confiance, _note, options = enchainement.enchainer('X', [etape])
    assert (code, confiance, options) == ('', 'a_arbitrer', ['Y', 'Z'])
    assert enchainement.chemin('a', 'c', {'b': {'a'}, 'c': {'b', 'x'}}) == [('a', 'b'), ('b', 'c')]
    assert enchainement.chemin('a', 'z', {'b': {'a'}}) is None


def test_moteur_reprise_vers_une_autre_version(donnees, tmp_path):
    """TaxRef : un choix fait vers la v19, passage annulé ; la v20 (table
    depuis la v19) le reprend converti."""
    _appliquer_generique('TAXREF', 'v19')
    r = moteur.referentiel('TAXREF')
    obj = S.objects.get(cible='enjeu_taxon', ancien_code='101')
    moteur.actualiser(r, obj, '201', donnees['alice'], attendu='101')
    moteur.annuler(r, moteur.charger(r, 'v19'))
    _ecrire(tmp_path, 'taxref', 'v20', {'code': 'TAXREF_V20', 'libelle': 'TaxRef v20',
                                        'depuis': 'TAXREF_V19'},
            [['200', 'Taxon fusionné'], ['301', 'Taxon A'], ['302', 'Taxon B1']],
            [['201', '301', 'sure', '', '']])
    _appliquer_generique('TAXREF', 'v20')
    e = S.objects.filter(cible='enjeu_taxon', ancien_code='101').order_by('-pk').first()
    assert e.statut == S.STATUT_ACTUALISE and e.nouveau_code == '301'
    assert 'Repris du passage annulé vers TaxRef v19' in e.note
