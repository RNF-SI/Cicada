"""#832 — un objectif opérationnel rattaché par ses pressions part avec la
dernière d'entre elles (pression, facteur, enjeu, plan supprimés), au lieu de
rester en base sans rattachement, avec tout son sous-arbre.

La garde du suivi (#829) voit ce sous-arbre : supprimer une pression ou
détacher la dernière d'un objectif qui porte du suivi est refusé (409).
"""
import importlib

import pytest
from django.apps import apps as django_apps
from rest_framework.test import APIClient

from apps.plans.models_enjeux import CorOoPression, ObjectifOperationnel, ResultatAttendu
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, IndicateurFactory, MesureFactory, MetriqueFactory,
    ObjectifOperationnelFactory, PressionFactory, ResultatAttenduFactory,
)
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db


def _arbre(plan=None, avec_suivi=False):
    """Enjeu → facteur → pression → OO → RA → indicateur → métrique (→ mesure)."""
    enjeu = EnjeuFactory(id_pg=plan or PlanGestionFactory(statut='draft'))
    facteur = FacteurInfluenceFactory(id_enjeu=enjeu)
    pression = PressionFactory(id_facteur_influence=facteur)
    oo = ObjectifOperationnelFactory()
    CorOoPression.objects.create(id_oo=oo, id_pression=pression)
    ra = ResultatAttenduFactory(id_oo=oo)
    metrique = MetriqueFactory(id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra))
    if avec_suivi:
        MesureFactory(id_metrique=metrique)
    return enjeu, facteur, pression, oo, ra


def _client():
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    return client


class TestObjectifOrphelin:

    def test_supprimer_la_derniere_pression_supprime_l_objectif_et_son_sous_arbre(self):
        _enjeu, _facteur, pression, oo, ra = _arbre()
        pression.delete()
        assert not ObjectifOperationnel.objects.filter(pk=oo.pk).exists()
        assert not ResultatAttendu.objects.filter(pk=ra.pk).exists()

    def test_un_objectif_encore_rattache_ailleurs_reste(self):
        _enjeu, facteur, pression, oo, _ra = _arbre()
        autre = PressionFactory(id_facteur_influence=facteur)
        CorOoPression.objects.create(id_oo=oo, id_pression=autre)
        pression.delete()
        assert ObjectifOperationnel.objects.filter(pk=oo.pk).exists()

    def test_un_objectif_de_fcr_rattache_a_son_enjeu_reste(self):
        enjeu, _facteur, pression, oo, _ra = _arbre()
        oo.id_enjeu = enjeu
        oo.save(update_fields=['id_enjeu'])
        pression.delete()
        assert ObjectifOperationnel.objects.filter(pk=oo.pk).exists()

    def test_supprimer_le_plan_ne_laisse_aucun_objectif(self):
        plan = PlanGestionFactory(statut='draft')
        _enjeu, _facteur, _pression, oo, ra = _arbre(plan)
        plan.delete()
        assert not ObjectifOperationnel.objects.filter(pk=oo.pk).exists()
        assert not ResultatAttendu.objects.filter(pk=ra.pk).exists()


class TestGardeDuSuivi:

    def test_supprimer_une_pression_dont_l_objectif_porte_du_suivi_est_refuse(self):
        _enjeu, _facteur, pression, oo, _ra = _arbre(avec_suivi=True)
        reponse = _client().delete(f'/api/plans/pressions/{pression.pk}/')
        assert reponse.status_code == 409, reponse.content[:300]
        assert ObjectifOperationnel.objects.filter(pk=oo.pk).exists()

    def test_detacher_la_derniere_pression_d_un_objectif_suivi_est_refuse(self):
        _enjeu, _facteur, pression, oo, _ra = _arbre(avec_suivi=True)
        reponse = _client().post(f'/api/plans/objectifs-operationnels/{oo.pk}/unlink/',
                                 {'pression_id': pression.pk}, format='json')
        assert reponse.status_code == 409, reponse.content[:300]
        assert CorOoPression.objects.filter(id_oo=oo, id_pression=pression).exists()

    def test_detacher_la_derniere_pression_sans_suivi_supprime_l_objectif(self):
        _enjeu, _facteur, pression, oo, _ra = _arbre()
        reponse = _client().post(f'/api/plans/objectifs-operationnels/{oo.pk}/unlink/',
                                 {'pression_id': pression.pk}, format='json')
        assert reponse.status_code == 204, reponse.content[:300]
        assert not ObjectifOperationnel.objects.filter(pk=oo.pk).exists()


def test_la_migration_nettoie_les_objectifs_orphelins_existants():
    orphelin = ObjectifOperationnelFactory()          # ni pression, ni enjeu
    ra = ResultatAttenduFactory(id_oo=orphelin)
    _enjeu, _facteur, _pression, rattache, _ra = _arbre()
    migration = importlib.import_module('apps.plans.migrations.0159_oo_orphelins')
    migration.nettoyer(django_apps, None)
    assert not ObjectifOperationnel.objects.filter(pk=orphelin.pk).exists()
    assert not ResultatAttendu.objects.filter(pk=ra.pk).exists()
    assert ObjectifOperationnel.objects.filter(pk=rattache.pk).exists()


class TestEnfantsPartages:
    """#832 — un enfant partagé (#585) entre plusieurs parents survit à la
    suppression de son parent porteur : il change de porteur au lieu de
    partir avec lui."""

    def test_un_resultat_partage_survit_a_son_objectif_porteur(self):
        from apps.plans.models_enjeux import CorRaOo
        _enjeu, facteur, pression, oo1, ra = _arbre()
        oo2 = ObjectifOperationnelFactory()
        CorOoPression.objects.create(id_oo=oo2, id_pression=PressionFactory(id_facteur_influence=facteur))
        CorRaOo.objects.create(id_ra=ra, id_oo=oo2, ordre=1)

        reponse = _client().delete(f'/api/plans/objectifs-operationnels/{oo1.pk}/')

        assert reponse.status_code == 204, reponse.content[:300]
        ra.refresh_from_db()
        assert ra.id_oo_id == oo2.pk

    def test_un_resultat_partage_survit_quand_la_pression_rend_son_porteur_orphelin(self):
        from apps.plans.models_enjeux import CorRaOo
        _enjeu, facteur, pression, oo1, ra = _arbre()
        oo2 = ObjectifOperationnelFactory()
        CorOoPression.objects.create(id_oo=oo2, id_pression=PressionFactory(id_facteur_influence=facteur))
        CorRaOo.objects.create(id_ra=ra, id_oo=oo2, ordre=1)

        reponse = _client().delete(f'/api/plans/pressions/{pression.pk}/')

        assert reponse.status_code == 204, reponse.content[:300]
        assert not ObjectifOperationnel.objects.filter(pk=oo1.pk).exists()
        ra.refresh_from_db()
        assert ra.id_oo_id == oo2.pk

    def test_un_indicateur_partage_survit_a_son_resultat_porteur(self):
        from apps.plans.models_indicateurs import CorIndicateurRa, Indicateur
        _enjeu, _facteur, _pression, oo, ra1 = _arbre()
        ra2 = ResultatAttenduFactory(id_oo=oo)
        indicateur = Indicateur.objects.get(id_resultat_attendu=ra1)
        CorIndicateurRa.objects.create(id_indicateur=indicateur, id_resultat_attendu=ra2, ordre=1)

        reponse = _client().delete(f'/api/plans/resultats-attendus/{ra1.pk}/')

        assert reponse.status_code == 204, reponse.content[:300]
        indicateur.refresh_from_db()
        assert indicateur.id_resultat_attendu_id == ra2.pk

    def test_un_objectif_de_fcr_aussi_rattache_par_pression_survit_a_son_enjeu(self):
        enjeu_fcr = EnjeuFactory(id_pg=PlanGestionFactory(statut='draft'))
        _enjeu, _facteur, _pression, oo, _ra = _arbre()
        oo.id_enjeu = enjeu_fcr
        oo.save(update_fields=['id_enjeu'])

        reponse = _client().delete(f'/api/plans/enjeux/{enjeu_fcr.pk}/')

        assert reponse.status_code == 204, reponse.content[:300]
        oo.refresh_from_db()
        assert oo.id_enjeu_id is None
