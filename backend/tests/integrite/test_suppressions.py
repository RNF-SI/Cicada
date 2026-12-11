"""Filet « perte de données » — famille C : les gestes destructeurs bornés."""
import pytest
from rest_framework.test import APIClient

from apps.plans.models import PlanGestion
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import (
    AdminOrganismeFactory, CorOgSiteFactory, CorRoleSiteFactory, OrganismeFactory, RoleFactory,
    SiteFactory, SuperAdminFactory,
)
from tests.integrite.socle import construire_plan_complet, ecarts, inventaire

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_une_version_validee_ne_se_supprime_pas(db):
    referent = RoleFactory()
    plan = PlanGestionFactory(statut='valide', referents=[referent])
    avant = inventaire()
    reponse = _client(referent).post(f'/api/plans/plans/{plan.pk}/delete-version/', {}, format='json')
    assert reponse.status_code in (403, 409), reponse.content[:300]
    assert PlanGestion.objects.filter(pk=plan.pk).exists()
    assert not ecarts(avant, inventaire())


def test_un_brouillon_se_supprime_toujours(db):
    referent = RoleFactory()
    plan = PlanGestionFactory(statut='draft', referents=[referent])
    PlanGestionFactory(statut='valide')  # la chaîne n'est pas en jeu
    reponse = _client(referent).post(f'/api/plans/plans/{plan.pk}/delete-version/', {}, format='json')
    assert reponse.status_code == 200, reponse.content[:300]


def test_un_financeur_qui_porte_du_suivi_ne_se_supprime_pas():
    pc = construire_plan_complet()
    avant = inventaire()
    reponse = _client(pc.admin).delete(f'/api/plans/financeurs/{pc.financeur.pk}/')
    assert reponse.status_code == 409, reponse.content[:300]
    assert not ecarts(avant, inventaire())


def test_un_poste_qui_porte_du_temps_realise_ne_se_supprime_pas():
    pc = construire_plan_complet()
    avant = inventaire()
    reponse = _client(pc.admin).delete(f'/api/plans/postes/{pc.poste.pk}/')
    assert reponse.status_code == 409, reponse.content[:300]
    assert not ecarts(avant, inventaire())


def test_un_organisme_qui_porte_du_budget_ne_se_supprime_pas():
    pc = construire_plan_complet()
    admin = SuperAdminFactory()
    avant = inventaire()
    reponse = _client(admin).delete(f'/api/users/organismes/{pc.org_a.pk}/')
    assert reponse.status_code == 409, reponse.content[:300]
    assert not ecarts(avant, inventaire())


def test_un_site_lie_a_un_plan_valide_ne_se_supprime_pas(db):
    site = SiteFactory()
    referent_site = RoleFactory()
    CorRoleSiteFactory(id_role=referent_site, id_site=site, referent=True, referent_valid=True)
    PlanGestionFactory(statut='valide', sites=[site])
    reponse = _client(referent_site).delete(f'/api/users/sites/{site.slug}/')
    assert reponse.status_code == 409, reponse.content[:300]


def test_un_site_partage_avec_un_autre_organisme_ne_se_supprime_pas(db):
    site = SiteFactory()
    admin_a = AdminOrganismeFactory()
    CorOgSiteFactory(id_site=site, uuid_og=admin_a.id_organisme)
    CorOgSiteFactory(id_site=site, uuid_og=OrganismeFactory())
    reponse = _client(admin_a).delete(f'/api/users/sites/{site.slug}/')
    assert reponse.status_code == 409, reponse.content[:300]


# ---------------------------------------------------------------------------
# #836 — Une fonction propre au plan, portée par un poste, ne bloque plus la
# suppression du plan ; une erreur d'intégrité ne répond plus 500.
# ---------------------------------------------------------------------------

def _plan_avec_fonction_propre(statut='draft'):
    from decimal import Decimal

    from apps.plans.models_operations import Fonction, Poste, PosteFonction

    referent = RoleFactory()
    plan = PlanGestionFactory(statut=statut, referents=[referent])
    fonction = Fonction.objects.create(id_pg=plan, libelle='Berger du plan')
    poste = Poste.objects.create(
        id_pg=plan, id_organisme=OrganismeFactory(), nom_local='Berger', nombre=1,
        cout_jour=Decimal('200.00'))
    PosteFonction.objects.create(id_poste=poste, id_fonction=fonction)
    return referent, plan, fonction, poste


def test_un_plan_dont_un_poste_porte_une_fonction_propre_se_supprime():
    from apps.plans.models_operations import Fonction, Poste

    referent, plan, fonction, poste = _plan_avec_fonction_propre()
    reponse = _client(SuperAdminFactory()).delete(f'/api/plans/plans/{plan.pk}/')
    assert reponse.status_code == 204, (reponse.status_code, reponse.content[:300])
    assert not PlanGestion.objects.filter(pk=plan.pk).exists()
    assert not Fonction.objects.filter(pk=fonction.pk).exists()
    assert not Poste.objects.filter(pk=poste.pk).exists()


def test_une_version_dont_un_poste_porte_une_fonction_propre_se_supprime():
    referent, plan, _fonction, _poste = _plan_avec_fonction_propre()
    reponse = _client(referent).post(f'/api/plans/plans/{plan.pk}/delete-version/', {}, format='json')
    assert reponse.status_code == 200, (reponse.status_code, reponse.content[:300])
    assert not PlanGestion.objects.filter(pk=plan.pk).exists()


def test_une_fonction_portee_par_un_poste_ne_se_supprime_pas():
    """Refus lisible (409), pas une erreur 500 : la fonction et le poste restent."""
    referent, _plan, fonction, _poste = _plan_avec_fonction_propre()
    avant = inventaire()
    reponse = _client(referent).delete(f'/api/plans/fonctions/{fonction.pk}/')
    assert reponse.status_code == 409, (reponse.status_code, reponse.content[:300])
    corps = reponse.json()
    assert corps['code'] == 'element_utilise'
    assert '1 poste' in corps['detail']
    assert not ecarts(avant, inventaire())


def test_une_erreur_d_integrite_non_prevue_repond_409():
    """Le gestionnaire d'exceptions traduit une contrainte violée : plus de 500,
    un message et le `correlation_id` pour retrouver l'erreur dans les journaux."""
    from django.db import IntegrityError

    from apps.core.exception_handler import exception_handler

    reponse = exception_handler(
        IntegrityError('duplicate key value violates unique constraint "t_plan_gestion_nom_key"'), {})
    assert reponse.status_code == 409
    assert reponse.data['code'] == 'conflit_de_donnees'
    assert 'correlation_id' in reponse.data
    # Le texte de la base (noms de tables, valeurs) ne sort pas.
    assert 't_plan_gestion' not in str(reponse.data)


def test_supprimer_un_plan_ne_laisse_aucune_ligne_de_son_arborescence():
    """#832 — les objectifs opérationnels tiennent à leurs pressions par une
    table de liaison : sans nettoyage, ils restaient en base (avec RA,
    indicateurs, métriques) une fois le plan supprimé."""
    from apps.plans.models_enjeux import (
        CorOoPression, Enjeu, FacteurInfluence, ObjectifOperationnel, Pression, ResultatAttendu,
    )
    from apps.plans.models_indicateurs import Indicateur, Metrique
    from tests.factories.enjeux import (
        EnjeuFactory, FacteurInfluenceFactory, IndicateurFactory, MetriqueFactory,
        ObjectifOperationnelFactory, PressionFactory, ResultatAttenduFactory,
    )

    pc = construire_plan_complet()
    enjeu = EnjeuFactory(id_pg=pc.plan)
    pression = PressionFactory(id_facteur_influence=FacteurInfluenceFactory(id_enjeu=enjeu))
    oo = ObjectifOperationnelFactory()
    CorOoPression.objects.create(id_oo=oo, id_pression=pression)
    ra = ResultatAttenduFactory(id_oo=oo)
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra))
    enjeux = list(Enjeu.objects.filter(id_pg=pc.plan).values_list('pk', flat=True))

    # Le plan complet porte du suivi : sa suppression se confirme (#940).
    reponse = _client(pc.admin).delete(f'/api/plans/plans/{pc.plan.pk}/?effacer_suivi=1')
    assert reponse.status_code in (200, 204), reponse.content[:300]

    assert not Enjeu.objects.filter(pk__in=enjeux).exists()
    assert not FacteurInfluence.objects.filter(pk=pression.id_facteur_influence_id).exists()
    assert not Pression.objects.filter(pk=pression.pk).exists()
    assert not ObjectifOperationnel.objects.filter(pk=oo.pk).exists()
    assert not ResultatAttendu.objects.filter(pk=ra.pk).exists()
    assert not Indicateur.objects.filter(pk=metrique.id_indicateur_id).exists()
    assert not Metrique.objects.filter(pk=metrique.pk).exists()


@pytest.mark.parametrize('route', ['destroy', 'delete-version'])
def test_supprimer_un_plan_supprime_ses_actions(route):
    """#941 — une action tient à son plan par ses métriques (plusieurs-à-plusieurs) :
    la cascade n'emportait que la liaison, l'action restait en base, fantôme,
    avec sa programmation et ses postes."""
    from apps.plans.access import plan_operation_ids
    from apps.plans.models_operations import Operation, OperationAnnee

    pc = construire_plan_complet()
    actions = plan_operation_ids(pc.plan)
    assert pc.action.pk in actions

    client = _client(pc.admin)
    if route == 'destroy':
        reponse = client.delete(f'/api/plans/plans/{pc.plan.pk}/?effacer_suivi=1')
    else:
        reponse = client.post(f'/api/plans/plans/{pc.plan.pk}/delete-version/?effacer_suivi=1')
    assert reponse.status_code in (200, 204), reponse.content[:300]

    assert not Operation.objects.filter(pk__in=actions).exists()
    assert not OperationAnnee.tous.filter(id_operation__in=actions).exists()


def test_une_action_liee_aussi_a_un_autre_plan_reste():
    """Une action qu'une métrique d'un autre plan porte encore n'est pas supprimée."""
    from apps.plans.models_operations import Operation

    pc = construire_plan_complet()
    autre = construire_plan_complet()
    pc.action.metriques.add(autre.metrique)

    reponse = _client(pc.admin).delete(f'/api/plans/plans/{pc.plan.pk}/?effacer_suivi=1')
    assert reponse.status_code in (200, 204), reponse.content[:300]

    assert Operation.objects.filter(pk=pc.action.pk).exists()
