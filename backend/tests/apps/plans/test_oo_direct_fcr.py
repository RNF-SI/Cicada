"""
#931 — un objectif opérationnel rattaché directement à un FCR (sans facteur
d'influence ni pression, #337) figure partout où l'arborescence est parcourue :

- le tableau d'arborescence, vue par enjeux (`mindmap`) ;
- le tableau d'arborescence, vue par actions (`mindmap-inverse`) ;
- la liste des actions du plan (`operations/by-plan`) ;
- la numérotation des actions (code « CS1 », jamais « CS? »).
"""
import pytest
from rest_framework.test import APIClient

from apps.plans.serializers_operations import compute_operation_codes_for_plan
from tests.factories import PlanGestionFactory, SuperAdminFactory
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, FcrFactory, IndicateurFactory, MetriqueFactory,
    ObjectifOperationnelFactory, OperationFactory, PressionFactory, ResultatAttenduFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    api = APIClient()
    api.force_authenticate(user=SuperAdminFactory())
    return api


@pytest.fixture
def fcr_sans_pression():
    """FCR → OO direct → RA → indicateur → métrique → action, sans facteur."""
    plan = PlanGestionFactory(nom='Plan #931')
    fcr = FcrFactory(id_pg=plan, libelle='Gouvernance')
    oo = ObjectifOperationnelFactory(id_enjeu=fcr, libelle='OO sans pression')
    ra = ResultatAttenduFactory(id_oo=oo, libelle='RA du FCR')
    indicateur = IndicateurFactory(id_resultat_attendu=ra, id_ne=None, type_indicateur=None)
    metrique = MetriqueFactory(id_indicateur=indicateur)
    action = OperationFactory(libelle='Action du FCR', metriques=[metrique])
    return {'plan': plan, 'fcr': fcr, 'oo': oo, 'ra': ra, 'indicateur': indicateur,
            'metrique': metrique, 'action': action}


def _noeud(arbre, type_entite, identifiant):
    if arbre.get('entityType') == type_entite and arbre.get('id') == identifiant:
        return arbre
    for enfant in arbre.get('children', []):
        trouve = _noeud(enfant, type_entite, identifiant)
        if trouve:
            return trouve
    return None


def _types(noeud):
    """Types rencontrés en descendant le premier enfant, à partir du nœud."""
    types = [noeud['entityType']]
    while noeud.get('children'):
        noeud = noeud['children'][0]
        types.append(noeud['entityType'])
    return types


class TestTableauParEnjeux:
    def test_l_oo_figure_sous_son_fcr(self, client, fcr_sans_pression):
        d = fcr_sans_pression
        arbre = client.get(f"/api/plans/plans/{d['plan'].id_pg}/mindmap/").data
        fcr = _noeud(arbre, 'fcr', d['fcr'].id_enjeu)
        oo = _noeud(fcr, 'oo', d['oo'].id_oo)
        assert oo is not None, "l'OO rattaché directement au FCR manque au tableau"
        # Enfant direct du FCR : ni facteur ni pression inventés.
        assert oo in fcr['children']
        assert _types(oo) == ['oo', 'resultat_attendu', 'indicateur', 'metrique', 'operation']
        assert _noeud(oo, 'indicateur', d['indicateur'].id_indicateur)['branche'] == 'pression'

    def test_l_etat_reste_en_tete_et_le_facteur_sans_objectif_suit_l_oo(self, client, fcr_sans_pression):
        """#948 (retour du 16/12) — les OO guident l'ordre : ce qui n'a pas
        d'objectif (ici un facteur sans pression) vient après eux. Avant, les
        facteurs passaient tous devant les OO rattachés à l'enjeu."""
        d = fcr_sans_pression
        facteur = FacteurInfluenceFactory(enjeux=[d['fcr']])
        arbre = client.get(f"/api/plans/plans/{d['plan'].id_pg}/mindmap/").data
        fcr = _noeud(arbre, 'fcr', d['fcr'].id_enjeu)
        assert [(n['entityType'], n['id']) for n in fcr['children']] == [
            ('etat_enjeu', d['fcr'].id_enjeu),
            ('oo', d['oo'].id_oo),
            ('facteur', facteur.id_facteur_influence),
        ]

    def test_un_oo_deja_range_sous_une_pression_n_est_pas_repete(self, client, fcr_sans_pression):
        d = fcr_sans_pression
        facteur = FacteurInfluenceFactory(enjeux=[d['fcr']])
        pression = PressionFactory(id_facteur_influence=facteur)
        d['oo'].pressions.set([pression])
        arbre = client.get(f"/api/plans/plans/{d['plan'].id_pg}/mindmap/").data
        fcr = _noeud(arbre, 'fcr', d['fcr'].id_enjeu)
        assert [n['entityType'] for n in fcr['children']] == ['etat_enjeu', 'facteur']
        assert _noeud(fcr, 'oo', d['oo'].id_oo) is not None

    def test_un_enjeu_classique_est_inchange(self, client):
        plan = PlanGestionFactory()
        enjeu = EnjeuFactory(id_pg=plan)
        facteur = FacteurInfluenceFactory(enjeux=[enjeu])
        pression = PressionFactory(id_facteur_influence=facteur)
        oo = ObjectifOperationnelFactory(pressions=[pression])
        arbre = client.get(f'/api/plans/plans/{plan.id_pg}/mindmap/').data
        noeud = _noeud(arbre, 'enjeu', enjeu.id_enjeu)
        assert [n['entityType'] for n in noeud['children']] == ['etat_enjeu', 'facteur']
        assert _types(noeud['children'][1]) == ['facteur', 'pression', 'oo']
        assert _noeud(noeud, 'oo', oo.id_oo) is not None


class TestTableauParActions:
    def test_l_action_remonte_a_son_fcr_sans_facteur_ni_pression(self, client, fcr_sans_pression):
        d = fcr_sans_pression
        arbre = client.get(f"/api/plans/plans/{d['plan'].id_pg}/mindmap-inverse/").data
        action = _noeud(arbre, 'operation', d['action'].id_operation)
        assert action is not None, "l'action d'un OO rattaché directement au FCR manque"
        assert _types(action) == [
            'operation', 'metrique', 'indicateur', 'resultat_attendu', 'oo', 'fcr']
        assert _noeud(action, 'fcr', d['fcr'].id_enjeu) is not None

    def test_action_rattachee_a_l_indicateur_sans_metrique(self, client, fcr_sans_pression):
        d = fcr_sans_pression
        directe = OperationFactory(libelle='Sans métrique', id_indicateur=d['indicateur'])
        arbre = client.get(f"/api/plans/plans/{d['plan'].id_pg}/mindmap-inverse/").data
        action = _noeud(arbre, 'operation', directe.id_operation)
        assert action is not None
        assert _types(action) == ['operation', 'indicateur', 'resultat_attendu', 'oo', 'fcr']


class TestActionsDuPlan:
    def test_l_action_est_dans_la_liste_des_actions(self, client, fcr_sans_pression):
        d = fcr_sans_pression
        corps = client.get(f"/api/plans/operations/by-plan/{d['plan'].id_pg}/").json()
        ids = {op['id_operation'] for groupe in corps['groups'] for op in groupe['operations']}
        assert d['action'].id_operation in ids

    def test_l_action_recoit_un_numero(self, fcr_sans_pression):
        d = fcr_sans_pression
        codes = compute_operation_codes_for_plan(d['plan'].pk)
        assert codes.get(d['action'].id_operation) == f"{d['action'].code_prefix}1"

    def test_la_numerotation_suit_les_facteurs_puis_les_oo_directs(self, fcr_sans_pression):
        d = fcr_sans_pression
        facteur = FacteurInfluenceFactory(enjeux=[d['fcr']])
        pression = PressionFactory(id_facteur_influence=facteur)
        oo = ObjectifOperationnelFactory(pressions=[pression])
        ra = ResultatAttenduFactory(id_oo=oo)
        indicateur = IndicateurFactory(id_resultat_attendu=ra, id_ne=None, type_indicateur=None)
        sous_pression = OperationFactory(metriques=[MetriqueFactory(id_indicateur=indicateur)])
        codes = compute_operation_codes_for_plan(d['plan'].pk)
        # Même préfixe (aucun type posé) : le rang dit l'ordre de parcours.
        prefixe = d['action'].code_prefix
        assert sous_pression.code_prefix == prefixe
        assert codes[sous_pression.id_operation] == f'{prefixe}1'
        assert codes[d['action'].id_operation] == f'{prefixe}2'


class TestCopieDuPlan:
    """Une nouvelle version garde l'OO du FCR, son RA, son indicateur et son action."""

    def test_la_copie_garde_l_oo_direct_et_ce_qu_il_porte(self, fcr_sans_pression):
        from apps.plans.models_enjeux import ObjectifOperationnel
        from apps.plans.access import plan_operation_ids
        from apps.plans.services import PlanDuplicationService

        d = fcr_sans_pression
        copie = PlanDuplicationService.duplicate_plan(d['plan'], SuperAdminFactory())
        oos = ObjectifOperationnel.objects.filter(id_enjeu__id_pg=copie)
        assert [oo.libelle for oo in oos] == ['OO sans pression']
        nouveau = oos.get()
        assert nouveau.pk != d['oo'].pk
        assert [ra.libelle for ra in nouveau.resultats_attendus.all()] == ['RA du FCR']
        assert len(plan_operation_ids(copie)) == 1
        # La source garde son OO, rattaché à son propre FCR.
        d['oo'].refresh_from_db()
        assert d['oo'].id_enjeu_id == d['fcr'].id_enjeu

    def test_un_oo_direct_qui_a_aussi_une_pression_suit_le_nouveau_fcr(self, fcr_sans_pression):
        from apps.plans.models_enjeux import ObjectifOperationnel
        from apps.plans.services import PlanDuplicationService

        d = fcr_sans_pression
        facteur = FacteurInfluenceFactory(enjeux=[d['fcr']])
        d['oo'].pressions.set([PressionFactory(id_facteur_influence=facteur)])
        copie = PlanDuplicationService.duplicate_plan(d['plan'], SuperAdminFactory())
        # Un seul OO dans la copie, et il ne pointe pas sur le FCR de la source.
        assert ObjectifOperationnel.objects.filter(id_enjeu=d['fcr']).count() == 1
        nouveau = ObjectifOperationnel.objects.get(
            pressions__id_facteur_influence__enjeux__id_pg=copie)
        assert nouveau.id_enjeu is not None and nouveau.id_enjeu.id_pg_id == copie.pk
