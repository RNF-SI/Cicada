"""Filet « perte de données » — #829 : supprimer un élément de l'arborescence
n'emporte jamais du suivi saisi.

Un plan validé peut repasser en brouillon : son arborescence redevient
modifiable, alors qu'elle porte le suivi saisi (réalisations des actions,
mesures des métriques, scores des indicateurs). Supprimer une action ou l'un
de ses parents l'effaçait en cascade, sans un mot. La suppression est
désormais refusée (409), avec la liste de ce qu'il faut effacer d'abord.

Le prévu (programmation, ajustements de la planification annuelle) part avec
l'action, comme avant : seul le suivi réalisé bloque.
"""
from datetime import date

import pytest
from rest_framework.test import APIClient

from apps.plans.models_indicateurs import Mesure
from apps.plans.models_operations import Operation
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, IndicateurFactory, MesureFactory, MetriqueFactory,
    ObjectifOperationnelFactory, OperationFactory, PressionFactory, ResultatAttenduFactory,
)
from tests.integrite.socle import construire_plan_complet, ecarts, inventaire

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _refus(pc, url):
    """La suppression est refusée et ne change rien en base."""
    avant = inventaire()
    reponse = _client(pc.referent).delete(url)
    assert reponse.status_code == 409, (url, reponse.status_code, reponse.content[:400])
    assert not ecarts(avant, inventaire()), url
    corps = reponse.json()
    assert corps['code'] == 'porte_du_suivi'
    assert corps['detail']
    return corps


def _libelles(corps):
    return [e['libelle'] for e in corps['elements']]


def test_supprimer_une_action_suivie_est_refuse():
    pc = construire_plan_complet()
    corps = _refus(pc, f'/api/plans/operations/{pc.action.pk}/')
    (element,) = corps['elements']
    assert element['type'] == 'action'
    assert 'Action PC-01' in element['libelle']
    # Les deux années suivies.
    annee = pc.annee
    assert f'{annee - 1}' in element['suivi'] and f'{annee}' in element['suivi']


def test_sur_un_brouillon_le_refus_propose_une_nouvelle_version():
    """#901 — Une suppression n'a lieu que sur un brouillon, où le suivi ne
    s'efface pas : le refus ne renvoie plus vers « Effacer la saisie »
    (indisponible), il propose une nouvelle version du plan."""
    pc = construire_plan_complet()  # brouillon : plan remis en brouillon après validation
    corps = _refus(pc, f'/api/plans/operations/{pc.action.pk}/')
    assert corps['statut_plan'] == 'draft'
    assert 'nouvelle version' in corps['detail']
    assert 'Effacez' not in corps['detail']
    assert all(e['ou'] == '' for e in corps['elements'])


@pytest.mark.parametrize('niveau', ['metrique', 'indicateur', 'ne', 'olt', 'enjeu'])
def test_supprimer_un_parent_d_un_suivi_est_refuse(niveau):
    pc = construire_plan_complet()
    indicateur = pc.metrique.id_indicateur
    ne = indicateur.id_ne
    url = {
        'metrique': f'/api/plans/metriques/{pc.metrique.pk}/',
        'indicateur': f'/api/plans/indicateurs/{indicateur.pk}/',
        'ne': f'/api/plans/niveaux-exigence/{ne.pk}/',
        'olt': f'/api/plans/objectifs-long-terme/{ne.id_olt.pk}/',
        'enjeu': f'/api/plans/enjeux/{ne.id_olt.id_enjeu.pk}/',
    }[niveau]
    corps = _refus(pc, url)
    types = {e['type'] for e in corps['elements']}
    # Les deux mesures de la métrique sont nommées.
    assert 'metrique' in types, corps
    metrique = next(e for e in corps['elements'] if e['type'] == 'metrique')
    assert '2 mesures' in metrique['suivi']


@pytest.mark.parametrize('niveau', ['ra', 'oo'])
def test_branche_pression_refusee(niveau):
    pc = construire_plan_complet()
    enjeu = EnjeuFactory(id_pg=pc.plan)
    oo = ObjectifOperationnelFactory(id_enjeu=enjeu)
    ra = ResultatAttenduFactory(id_oo=oo)
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra))
    MesureFactory(id_metrique=metrique, valeur='3', date_mesure=date(pc.annee, 3, 1))
    url = (f'/api/plans/resultats-attendus/{ra.pk}/' if niveau == 'ra'
           else f'/api/plans/objectifs-operationnels/{oo.pk}/')
    corps = _refus(pc, url)
    assert any(metrique.nom_metrique in libelle for libelle in _libelles(corps))


def test_sans_suivi_la_suppression_passe():
    """Le garde-fou ne bloque que le suivi : une action sans suivi, ou une
    métrique sans mesure, se supprime comme avant."""
    pc = construire_plan_complet()
    action = OperationFactory(metriques=[pc.metrique], code_operation='PC-09')
    reponse = _client(pc.referent).delete(f'/api/plans/operations/{action.pk}/')
    assert reponse.status_code == 204, reponse.content[:300]
    assert not Operation.objects.filter(pk=action.pk).exists()
    metrique = MetriqueFactory(id_indicateur=pc.metrique.id_indicateur)
    reponse = _client(pc.referent).delete(f'/api/plans/metriques/{metrique.pk}/')
    assert reponse.status_code == 204, reponse.content[:300]


def test_une_fois_le_suivi_efface_la_suppression_passe():
    """Le message dit quoi effacer : une fois fait, la suppression passe."""
    pc = construire_plan_complet()
    client = _client(pc.referent)
    for oa in pc.action.operation_annees.all():
        assert client.post('/api/plans/realisations/effacer/',
                           {'id_operation_annee': oa.pk}, format='json').status_code == 204
    reponse = client.delete(f'/api/plans/operations/{pc.action.pk}/')
    assert reponse.status_code == 204, reponse.content[:300]
    # Les mesures de la métrique, elles, sont intactes.
    assert Mesure.objects.filter(id_metrique=pc.metrique).count() == 2


def test_detacher_le_dernier_lien_d_un_oo_suivi_est_refuse():
    """« Détacher » un OO de sa dernière pression le supprime : refusé s'il
    porte du suivi, et le lien reste en place."""
    pc = construire_plan_complet()
    pression = PressionFactory(id_facteur_influence=FacteurInfluenceFactory(
        enjeux=[EnjeuFactory(id_pg=pc.plan)]))
    oo = ObjectifOperationnelFactory(pressions=[pression])
    ra = ResultatAttenduFactory(id_oo=oo)
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra))
    MesureFactory(id_metrique=metrique, valeur='3', date_mesure=date(pc.annee, 3, 1))
    avant = inventaire()
    reponse = _client(pc.referent).post(
        f'/api/plans/objectifs-operationnels/{oo.pk}/unlink/', {'pression_id': pression.pk},
        format='json')
    assert reponse.status_code == 409, reponse.content[:300]
    assert reponse.json()['code'] == 'porte_du_suivi'
    assert not ecarts(avant, inventaire())


# ---------------------------------------------------------------------------
# #907 — Import « Remplacer tout le contenu » : même garde-fou que la
# suppression élément par élément.
# ---------------------------------------------------------------------------

_REMPLACEMENT = {
    'mode': 'replace',
    'data': {'enjeux': [{'code': 'E1', 'categorie': 'ENJEU', 'libelle': 'Nouvel enjeu'}]},
}


def _nomenclatures_import():
    from tests.factories.enjeux import NomenclatureEnjeuFactory
    NomenclatureEnjeuFactory()  # CATEGORIE_ENJEU / ENJEU


def test_import_remplacer_un_plan_suivi_est_refuse():
    """Un brouillon qui porte du suivi (plan repassé en brouillon) ne se
    remplace pas : 409, rien ne bouge, et le refus nomme ce qui est suivi."""
    pc = construire_plan_complet()
    _nomenclatures_import()
    avant = inventaire()
    reponse = _client(pc.referent).post(
        f'/api/plans/plans/{pc.plan.pk}/import-arborescence/import-data/',
        _REMPLACEMENT, format='json')
    assert reponse.status_code == 409, (reponse.status_code, reponse.content[:400])
    assert not ecarts(avant, inventaire())
    corps = reponse.json()
    assert corps['code'] == 'porte_du_suivi'
    assert corps['detail']
    types = {e['type'] for e in corps['elements']}
    # Les mesures (effacées en cascade) et les actions suivies (que la purge
    # détacherait du plan, donc invisibles) sont nommées.
    assert {'metrique', 'action'} <= types, corps
    assert any('Action PC-01' in libelle for libelle in _libelles(corps))


def test_import_remplacer_la_verification_annonce_le_refus():
    """L'étape de vérification (sans écriture) passe au rouge : le bouton
    d'import reste fermé, avec ce qui bloque."""
    pc = construire_plan_complet()
    _nomenclatures_import()
    reponse = _client(pc.referent).post(
        f'/api/plans/plans/{pc.plan.pk}/import-arborescence/validate-data/',
        _REMPLACEMENT, format='json')
    assert reponse.status_code == 200, reponse.content[:300]
    rapport = reponse.json()
    assert rapport['can_import'] is False
    assert any(i['level'] == 'error' and 'suivi' in i['message'] for i in rapport['issues'])
    assert rapport['suivi_bloquant']
    # Le même fichier s'ajoute sans rien effacer.
    ajout = _client(pc.referent).post(
        f'/api/plans/plans/{pc.plan.pk}/import-arborescence/validate-data/',
        {**_REMPLACEMENT, 'mode': 'add'}, format='json').json()
    assert ajout['can_import'] is True, ajout['issues']


def test_import_remplacer_refuse_pour_une_action_suivie_sans_mesure():
    """Une action n'est rattachée au plan que par ses métriques : la purge ne
    l'efface pas, elle la détache — son suivi deviendrait invisible."""
    pc = construire_plan_complet()
    _nomenclatures_import()
    Mesure.objects.filter(id_metrique=pc.metrique).delete()
    avant = inventaire()
    reponse = _client(pc.referent).post(
        f'/api/plans/plans/{pc.plan.pk}/import-arborescence/import-data/',
        _REMPLACEMENT, format='json')
    assert reponse.status_code == 409, (reponse.status_code, reponse.content[:400])
    assert not ecarts(avant, inventaire())
    assert {e['type'] for e in reponse.json()['elements']} == {'action'}


def test_import_remplacer_un_plan_sans_suivi_passe():
    """Le garde-fou ne bloque que le suivi : sans réalisation ni mesure, le
    remplacement se fait comme avant."""
    from tests.factories.plans import PlanGestionFactory

    pc = construire_plan_complet()
    _nomenclatures_import()
    plan = PlanGestionFactory(statut='draft', sites=[pc.site], referents=[pc.referent])
    ancien = EnjeuFactory(id_pg=plan, libelle='À remplacer')
    reponse = _client(pc.referent).post(
        f'/api/plans/plans/{plan.pk}/import-arborescence/import-data/',
        _REMPLACEMENT, format='json')
    assert reponse.status_code == 201, reponse.content[:400]
    assert not type(ancien).objects.filter(pk=ancien.pk).exists()
    assert list(plan.enjeux.values_list('libelle', flat=True)) == ['Nouvel enjeu']


# ---------------------------------------------------------------------------
# #885 — Une action ne tient au plan que par ses métriques : supprimer la
# dernière (ou un parent) la laissait orpheline, invisible avec son suivi.
# ---------------------------------------------------------------------------

def _actions_du_plan(plan):
    from apps.plans.access import plan_operation_ids
    return plan_operation_ids(plan)


def test_supprimer_l_enjeu_d_une_action_suivie_est_refuse_meme_sans_mesures():
    """Scénario de l'issue : mesures effacées, puis suppression de l'enjeu.
    L'action garde son suivi et perdrait son dernier rattachement : refus."""
    pc = construire_plan_complet()
    Mesure.objects.filter(id_metrique=pc.metrique).delete()
    enjeu = pc.metrique.id_indicateur.id_ne.id_olt.id_enjeu
    avant = _actions_du_plan(pc.plan)

    corps = _refus(pc, f'/api/plans/enjeux/{enjeu.pk}/')

    assert any('Action PC-01' in libelle for libelle in _libelles(corps))
    assert _actions_du_plan(pc.plan) == avant


def test_une_action_sans_suivi_part_avec_sa_derniere_metrique():
    """Comme le reste du contenu : supprimer un élément supprime ce qu'il
    contient (notice § 4.5.1) ; une action sans suivi ne reste pas orpheline."""
    pc = construire_plan_complet()
    seule = OperationFactory(metriques=[MetriqueFactory(id_indicateur=pc.metrique.id_indicateur)],
                             code_operation='PC-08')
    metrique = seule.metriques.get()
    reponse = _client(pc.referent).delete(f'/api/plans/metriques/{metrique.pk}/')
    assert reponse.status_code == 204, reponse.content[:300]
    assert not Operation.objects.filter(pk=seule.pk).exists()


def test_une_action_qui_garde_une_autre_metrique_reste():
    pc = construire_plan_complet()
    indicateur = pc.metrique.id_indicateur
    m1, m2 = MetriqueFactory(id_indicateur=indicateur), MetriqueFactory(id_indicateur=indicateur)
    partagee = OperationFactory(metriques=[m1, m2], code_operation='PC-07')
    reponse = _client(pc.referent).delete(f'/api/plans/metriques/{m1.pk}/')
    assert reponse.status_code == 204, reponse.content[:300]
    assert Operation.objects.filter(pk=partagee.pk).exists()
    assert partagee.pk in _actions_du_plan(pc.plan)


def test_detacher_un_oo_dont_l_action_suivie_perdrait_son_rattachement_est_refuse():
    pc = construire_plan_complet()
    pression = PressionFactory(id_facteur_influence=FacteurInfluenceFactory(
        enjeux=[EnjeuFactory(id_pg=pc.plan)]))
    oo = ObjectifOperationnelFactory(pressions=[pression])
    ra = ResultatAttenduFactory(id_oo=oo)
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra))
    pc.action.metriques.set([metrique])   # l'action suivie ne tient plus que par cet OO
    avant = inventaire()
    reponse = _client(pc.referent).post(
        f'/api/plans/objectifs-operationnels/{oo.pk}/unlink/', {'pression_id': pression.pk},
        format='json')
    assert reponse.status_code == 409, reponse.content[:300]
    assert any('Action PC-01' in e['libelle'] for e in reponse.json()['elements'])
    assert not ecarts(avant, inventaire())


# ---------------------------------------------------------------------------
# #919 — La suppression n'est plus interdite : elle se confirme. Sans
# confirmation, rien ne part (409, comme avant) ; le refus dit comment
# confirmer. Avec, l'élément part avec son suivi, et le journal le note.
# ---------------------------------------------------------------------------

CONFIRMER = '?effacer_suivi=1'


def test_le_refus_dit_que_la_suppression_peut_etre_confirmee():
    pc = construire_plan_complet()
    corps = _refus(pc, f'/api/plans/operations/{pc.action.pk}/')
    # Nom du paramètre à renvoyer pour confirmer.
    assert corps['confirmation'] == 'effacer_suivi'
    assert 'définitivement' in corps['detail']
    assert 'ne peut pas être supprimé' not in corps['detail']


def test_confirmee_la_suppression_efface_l_action_et_son_suivi():
    from apps.core.models import ActivityLog
    from apps.plans.models_operations import RealisationOperationAnnee

    pc = construire_plan_complet()
    assert RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation=pc.action).exists()
    reponse = _client(pc.referent).delete(f'/api/plans/operations/{pc.action.pk}/{CONFIRMER}')
    assert reponse.status_code == 204, reponse.content[:300]
    assert not Operation.objects.filter(pk=pc.action.pk).exists()
    assert not RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation_id=pc.action.pk).exists()
    # Le journal garde la trace de ce qui a été effacé, et par qui.
    trace = ActivityLog.objects.filter(metadata__suivi_efface__isnull=False).latest('pk')
    assert trace.actor == pc.referent
    assert trace.related_plan == pc.plan
    assert any('Action PC-01' in e['libelle'] for e in trace.metadata['suivi_efface'])


@pytest.mark.parametrize('niveau', ['metrique', 'indicateur', 'ne', 'olt', 'enjeu'])
def test_confirmee_la_suppression_d_un_parent_emporte_mesures_et_action(niveau):
    pc = construire_plan_complet()
    cible = {
        'metrique': ('metriques', pc.metrique),
        'indicateur': ('indicateurs', pc.metrique.id_indicateur),
        'ne': ('niveaux-exigence', pc.metrique.id_indicateur.id_ne),
        'olt': ('objectifs-long-terme', pc.metrique.id_indicateur.id_ne.id_olt),
        'enjeu': ('enjeux', pc.metrique.id_indicateur.id_ne.id_olt.id_enjeu),
    }[niveau]
    route, objet = cible
    reponse = _client(pc.referent).delete(f'/api/plans/{route}/{objet.pk}/{CONFIRMER}')
    assert reponse.status_code == 204, (niveau, reponse.content[:300])
    assert not Mesure.objects.filter(id_metrique_id=pc.metrique.pk).exists()
    # L'action suivie que la suppression aurait laissée sans rattachement part
    # avec elle (#885) : elle ne reste pas, invisible, avec son suivi.
    assert not Operation.objects.filter(pk=pc.action.pk).exists()


def test_confirme_detacher_le_dernier_lien_d_un_oo_suivi_le_supprime():
    from apps.plans.models_enjeux import ObjectifOperationnel

    pc = construire_plan_complet()
    pression = PressionFactory(id_facteur_influence=FacteurInfluenceFactory(
        enjeux=[EnjeuFactory(id_pg=pc.plan)]))
    oo = ObjectifOperationnelFactory(pressions=[pression])
    ra = ResultatAttenduFactory(id_oo=oo)
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra))
    MesureFactory(id_metrique=metrique, valeur='3', date_mesure=date(pc.annee, 3, 1))
    reponse = _client(pc.referent).post(
        f'/api/plans/objectifs-operationnels/{oo.pk}/unlink/{CONFIRMER}',
        {'pression_id': pression.pk}, format='json')
    assert reponse.status_code < 300, reponse.content[:300]
    assert not ObjectifOperationnel.objects.filter(pk=oo.pk).exists()
    assert not Mesure.objects.filter(id_metrique_id=metrique.pk).exists()


def test_la_confirmation_ne_donne_aucun_droit():
    """Confirmer ne dispense ni du droit d'écrire le plan ni du verrou brouillon."""
    from tests.factories.users import RoleFactory

    pc = construire_plan_complet()
    reponse = _client(RoleFactory()).delete(f'/api/plans/operations/{pc.action.pk}/{CONFIRMER}')
    assert reponse.status_code in (403, 404), reponse.status_code
    assert Operation.objects.filter(pk=pc.action.pk).exists()


def test_import_remplacer_reste_refuse_meme_confirme():
    """Le remplacement de toute l'arborescence n'est pas concerné : il efface
    le suivi de tout le plan, et reste refusé (#907)."""
    pc = construire_plan_complet()
    _nomenclatures_import()
    avant = inventaire()
    reponse = _client(pc.referent).post(
        f'/api/plans/plans/{pc.plan.pk}/import-arborescence/import-data/{CONFIRMER}',
        _REMPLACEMENT, format='json')
    assert reponse.status_code == 409, reponse.content[:300]
    assert 'confirmation' not in reponse.json()
    assert not ecarts(avant, inventaire())
