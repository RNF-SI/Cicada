"""Filet « perte de données » — famille A : l'aller-retour à l'identique.

Relire une ressource puis la renvoyer telle quelle (``GET`` puis ``PATCH`` ou
``PUT`` du même corps) ne doit rien perdre. C'est le geste « enregistrer sans
rien changer » de l'interface ; il effaçait tout le suivi d'une action
(programmation supprimée puis recréée, réalisations parties en cascade).

Une écriture refusée (400) ne perd rien non plus : seul compte l'inventaire.
"""
from decimal import Decimal

import pytest

from tests.integrite.socle import construire_plan_complet, ecarts, inventaire

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


@pytest.fixture
def pc():
    return construire_plan_complet()


def _aller_retour(api_client, utilisateur, url, methode):
    api_client.force_authenticate(user=utilisateur)
    lu = api_client.get(url)
    assert lu.status_code == 200, (url, lu.status_code, lu.content[:300])
    avant = inventaire()
    envoi = getattr(api_client, methode)(url, lu.json(), format='json')
    apres = inventaire()
    return envoi, ecarts(avant, apres)


RESSOURCES = {
    'action annuelle': lambda pc: f'/api/plans/operations/{pc.action.pk}/',
    'action globale': lambda pc: f'/api/plans/operations/{pc.action_globale.pk}/',
    'plan': lambda pc: f'/api/plans/plans/{pc.plan.pk}/',
    'enjeu': lambda pc: f'/api/plans/enjeux/{pc.metrique.id_indicateur.id_ne.id_olt.id_enjeu_id}/',
    'indicateur': lambda pc: f'/api/plans/indicateurs/{pc.metrique.id_indicateur_id}/',
    'métrique': lambda pc: f'/api/plans/metriques/{pc.metrique.pk}/',
    'poste': lambda pc: f'/api/plans/postes/{pc.poste.pk}/',
    'financeur': lambda pc: f'/api/plans/financeurs/{pc.financeur.pk}/',
    'suivi-inventaire': lambda pc: f'/api/inventaires/suivis/{pc.suivi.pk}/',
    # #867 — le reste de l'arborescence, le site et la saisie du suivi.
    'OLT': lambda pc: f'/api/plans/objectifs-long-terme/{pc.olt.pk}/',
    'NE': lambda pc: f'/api/plans/niveaux-exigence/{pc.ne.pk}/',
    'facteur': lambda pc: f'/api/plans/facteurs-influence/{pc.facteur.pk}/',
    'pression': lambda pc: f'/api/plans/pressions/{pc.pression.pk}/',
    'OO': lambda pc: f'/api/plans/objectifs-operationnels/{pc.oo.pk}/',
    'RA': lambda pc: f'/api/plans/resultats-attendus/{pc.ra.pk}/',
    'responsabilité': lambda pc: f'/api/plans/responsabilites/{pc.responsabilite.pk}/',
    'site': lambda pc: f'/api/users/sites/{pc.site.slug}/',
    'saisie du suivi': lambda pc: f'/api/plans/realisations/{pc.realisation.pk}/',
}


@pytest.mark.parametrize('methode', ['patch', 'put'])
@pytest.mark.parametrize('ressource', list(RESSOURCES))
def test_enregistrer_sans_rien_changer_ne_perd_rien(api_client, pc, ressource, methode):
    envoi, differences = _aller_retour(api_client, pc.admin, RESSOURCES[ressource](pc), methode)
    assert envoi.status_code in (200, 400, 405), (envoi.status_code, envoi.content[:500])
    assert not differences, f"{ressource} ({methode}, {envoi.status_code}) : " + " | ".join(differences)


def test_enregistrer_l_action_garde_son_suivi(api_client, pc):
    """Le cas observé : 4 années de suivi saisies, 0 après un enregistrement."""
    from apps.plans.models_operations import RealisationOperationAnnee
    suivis = RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation=pc.action).count()
    assert suivis == 2
    envoi, differences = _aller_retour(
        api_client, pc.admin, f'/api/plans/operations/{pc.action.pk}/', 'patch')
    assert envoi.status_code == 200, envoi.content[:500]
    assert RealisationOperationAnnee.objects.filter(
        id_operation_annee__id_operation=pc.action).count() == suivis
    assert not differences, differences


def test_enregistrer_l_ajustement_annuel_sans_rien_changer(api_client):
    """#867 — L'écran relit l'année puis renvoie son contenu (`effectif`).
    Seule la revue de l'année change : c'est le geste « marquer revue »."""
    from apps.plans.models_planification import AjustementAnnuel
    pc = construire_plan_complet(statut='valide')
    api_client.force_authenticate(user=pc.admin)
    url = f'/api/plans/planification-annuelle/operation/{pc.action.pk}/{pc.annee + 1}/'
    lu = api_client.get(url)
    assert lu.status_code == 200, lu.content[:300]
    avant = inventaire()
    envoi = api_client.put(url, lu.json()['effectif'], format='json')
    assert envoi.status_code == 200, envoi.content[:500]
    differences = [d for d in ecarts(avant, inventaire()) if not d.startswith('plans.AjustementAnnuel :')]
    assert not differences, differences
    ajustement = AjustementAnnuel.objects.get(id_operation=pc.action, annee=pc.annee + 1)
    assert ajustement.date_revue is not None
    assert (ajustement.budget, ajustement.commentaire) == (Decimal('11000.00'), 'Coûts réévalués')
    assert ajustement.periodicite_mensuelle == {'4': True, '5': True}
