"""#942 — La copie d'une version garde les partages #585.

Un résultat attendu partagé entre deux OO, un indicateur d'état partagé entre
deux niveaux d'exigence, un indicateur de pression partagé entre deux RA :
la nouvelle version n'en recopiait que le lien au porteur.
"""
import pytest

from apps.plans.models_enjeux import CorRaOo, NiveauExigence, ObjectifOperationnel, ResultatAttendu
from apps.plans.models_indicateurs import CorIndicateurNe, CorIndicateurRa, Indicateur
from apps.plans.services import PlanDuplicationService
from tests.factories.enjeux import (
    EnjeuFactory, IndicateurFactory, NiveauExigenceFactory, ObjectifLongTermeFactory,
    ObjectifOperationnelFactory, ResultatAttenduFactory,
)
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import RoleFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def plan_partage():
    plan = PlanGestionFactory(statut='valide')
    enjeu = EnjeuFactory(id_pg=plan)
    oo1 = ObjectifOperationnelFactory(id_enjeu=enjeu, libelle='OO 1')
    oo2 = ObjectifOperationnelFactory(id_enjeu=enjeu, libelle='OO 2')
    ra = ResultatAttenduFactory(id_oo=oo1, libelle='RA partagé')
    CorRaOo.objects.create(id_ra=ra, id_oo=oo2, ordre=3)
    ra2 = ResultatAttenduFactory(id_oo=oo2, libelle='RA 2')
    ind_p = IndicateurFactory(id_ne=None, id_resultat_attendu=ra, nom_indicateur='Pression partagé')
    CorIndicateurRa.objects.create(id_indicateur=ind_p, id_resultat_attendu=ra2, ordre=2)

    olt = ObjectifLongTermeFactory(id_enjeu=enjeu)
    ne1 = NiveauExigenceFactory(id_olt=olt, libelle='NE 1')
    ne2 = NiveauExigenceFactory(id_olt=olt, libelle='NE 2')
    ind_e = IndicateurFactory(id_ne=ne1, id_resultat_attendu=None, nom_indicateur='État partagé')
    CorIndicateurNe.objects.create(id_indicateur=ind_e, id_ne=ne2, ordre=5)
    return plan


def _copie(plan):
    return PlanDuplicationService.duplicate_plan(plan, RoleFactory(role_level='super_admin'))


def test_le_ra_partage_reste_partage_entre_les_deux_oo_copies(plan_partage):
    v2 = _copie(plan_partage)
    ra = ResultatAttendu.objects.get(libelle='RA partagé', id_oo__id_enjeu__id_pg=v2)
    oos = {c.id_oo.libelle: c.ordre for c in CorRaOo.objects.filter(id_ra=ra).select_related('id_oo')}
    assert set(oos) == {'OO 1', 'OO 2'}
    assert oos['OO 2'] == 3
    assert all(o.id_enjeu.id_pg_id == v2.pk for o in ObjectifOperationnel.objects.filter(
        cor_resultats_attendus__id_ra=ra))


def test_l_indicateur_d_etat_partage_reste_partage(plan_partage):
    v2 = _copie(plan_partage)
    ind = Indicateur.objects.get(nom_indicateur='État partagé', id_ne__id_olt__id_enjeu__id_pg=v2)
    nes = {c.id_ne.libelle: c.ordre for c in CorIndicateurNe.objects.filter(id_indicateur=ind)}
    assert set(nes) == {'NE 1', 'NE 2'}
    assert nes['NE 2'] == 5
    assert NiveauExigence.objects.filter(
        cor_indicateurs__id_indicateur=ind, id_olt__id_enjeu__id_pg=v2).count() == 2


def test_l_indicateur_de_pression_partage_reste_partage(plan_partage):
    v2 = _copie(plan_partage)
    ind = Indicateur.objects.get(nom_indicateur='Pression partagé',
                                 id_resultat_attendu__id_oo__id_enjeu__id_pg=v2)
    ras = {c.id_resultat_attendu.libelle: c.ordre for c in CorIndicateurRa.objects.filter(id_indicateur=ind)}
    assert set(ras) == {'RA partagé', 'RA 2'}
    assert ras['RA 2'] == 2


def test_l_original_garde_ses_partages(plan_partage):
    avant = (CorRaOo.objects.count(), CorIndicateurNe.objects.count(), CorIndicateurRa.objects.count())
    _copie(plan_partage)
    assert CorRaOo.objects.filter(id_ra__id_oo__id_enjeu__id_pg=plan_partage).count() == 3
    assert CorRaOo.objects.count() == 2 * avant[0]
    assert CorIndicateurNe.objects.count() == 2 * avant[1]
    assert CorIndicateurRa.objects.count() == 2 * avant[2]
