"""
Partage d'un niveau d'exigence entre plusieurs objectifs à long terme (#963).

Même modèle que le résultat attendu partagé entre objectifs opérationnels
(#585) : c'est le MÊME niveau d'exigence, avec ses indicateurs, qui apparaît
sous chaque OLT lié. L'OLT **porteur** (`NiveauExigence.id_olt`) reste le
rattachement de référence ; il ne se détache pas, il se remplace quand il est
supprimé alors que le NE est encore lié ailleurs.
"""
import io

import pytest
from openpyxl import load_workbook
from rest_framework import status
from rest_framework.test import APIClient

from apps.plans.models_enjeux import CorNeOlt, NiveauExigence
from apps.plans.services import PlanDuplicationService
from tests.factories.enjeux import (
    EnjeuFactory, IndicateurFactory, NiveauExigenceFactory, NomenclatureTypeIndicateurFactory,
    ObjectifLongTermeFactory,
)
from tests.factories.plans import CorSitePgFactory, PlanGestionFactory
from tests.factories.users import RoleFactory, SiteFactory, SuperAdminFactory


@pytest.fixture
def contexte(db):
    """Un plan en brouillon, deux enjeux, un OLT sous chacun, un NE sous le premier."""
    referent = RoleFactory()
    plan = PlanGestionFactory(statut='draft')
    CorSitePgFactory(plan_de_gestion=plan, site=SiteFactory())
    plan.referents.add(referent)
    enjeu1 = EnjeuFactory(id_pg=plan, libelle='Tourbières')
    enjeu2 = EnjeuFactory(id_pg=plan, libelle='Cours d’eau')
    olt_porteur = ObjectifLongTermeFactory(id_enjeu=enjeu1, libelle='OLT porteur')
    olt_autre = ObjectifLongTermeFactory(id_enjeu=enjeu2, libelle='OLT accueil')
    ne = NiveauExigenceFactory(id_olt=olt_porteur, libelle='NE partagé',
                               id_utilisateur_ajout=referent)
    # Type épinglé : la fabrique tourne sur ÉTAT / PRESSION / RÉPONSE, et un
    # indicateur de réponse ne s'affiche pas dans l'arborescence.
    etat = NomenclatureTypeIndicateurFactory(cd_nomenclature='ETAT', mnemonique='ETAT', label='État')
    IndicateurFactory(id_ne=ne, id_resultat_attendu=None, nom_indicateur='IND du NE',
                      type_indicateur=etat)
    client = APIClient()
    client.force_authenticate(user=referent)
    return {
        'plan': plan, 'referent': referent, 'client': client,
        'olt_porteur': olt_porteur, 'olt_autre': olt_autre, 'ne': ne,
    }


def _url(ne, verbe):
    return f'/api/plans/niveaux-exigence/{ne.pk}/{verbe}/'


def _lier(contexte):
    reponse = contexte['client'].post(
        _url(contexte['ne'], 'link'), {'olt_id': contexte['olt_autre'].pk}, format='json')
    assert reponse.status_code == status.HTTP_200_OK, reponse.data
    return reponse


@pytest.mark.unit
class TestInvariantPorteur:

    def test_la_creation_pose_le_lien_de_l_olt_porteur(self, contexte):
        assert list(CorNeOlt.objects.filter(id_ne=contexte['ne'])
                    .values_list('id_olt', flat=True)) == [contexte['olt_porteur'].pk]

    def test_le_lien_ne_se_duplique_pas_a_chaque_sauvegarde(self, contexte):
        ne = contexte['ne']
        ne.libelle = 'Modifié'
        ne.save()
        ne.save()
        assert CorNeOlt.objects.filter(id_ne=ne).count() == 1


@pytest.mark.integration
class TestPartageApi:

    def test_lier_un_ne_a_un_olt_d_un_autre_enjeu(self, contexte):
        reponse = _lier(contexte)
        assert reponse.data['olt_ids'] == sorted(
            [contexte['olt_porteur'].pk, contexte['olt_autre'].pk])
        # Le même NE : le porteur ne change pas.
        contexte['ne'].refresh_from_db()
        assert contexte['ne'].id_olt_id == contexte['olt_porteur'].pk

    def test_lier_deux_fois_est_sans_effet(self, contexte):
        _lier(contexte)
        _lier(contexte)
        assert CorNeOlt.objects.filter(id_ne=contexte['ne']).count() == 2

    def test_un_olt_d_un_autre_plan_est_refuse(self, contexte):
        etranger = ObjectifLongTermeFactory(
            id_enjeu=EnjeuFactory(id_pg=PlanGestionFactory(statut='draft')))
        reponse = contexte['client'].post(
            _url(contexte['ne'], 'link'), {'olt_id': etranger.pk}, format='json')
        assert reponse.status_code == status.HTTP_400_BAD_REQUEST

    def test_un_plan_valide_est_refuse(self, contexte):
        contexte['plan'].statut = 'valide'
        contexte['plan'].save(update_fields=['statut'])
        reponse = contexte['client'].post(
            _url(contexte['ne'], 'link'), {'olt_id': contexte['olt_autre'].pk}, format='json')
        assert reponse.status_code == status.HTTP_403_FORBIDDEN

    def test_retirer_d_un_olt_d_accueil(self, contexte):
        _lier(contexte)
        reponse = contexte['client'].post(
            _url(contexte['ne'], 'unlink'), {'olt_id': contexte['olt_autre'].pk}, format='json')
        assert reponse.status_code == status.HTTP_200_OK
        assert reponse.data['olt_ids'] == [contexte['olt_porteur'].pk]

    def test_l_olt_porteur_ne_se_detache_pas(self, contexte):
        _lier(contexte)
        reponse = contexte['client'].post(
            _url(contexte['ne'], 'unlink'), {'olt_id': contexte['olt_porteur'].pk},
            format='json')
        assert reponse.status_code == status.HTTP_400_BAD_REQUEST
        assert CorNeOlt.objects.filter(id_ne=contexte['ne']).count() == 2

    def test_copier_cree_un_ne_independant_avec_ses_indicateurs(self, contexte):
        reponse = contexte['client'].post(
            _url(contexte['ne'], 'copy'), {'olt_id': contexte['olt_autre'].pk}, format='json')
        assert reponse.status_code == status.HTTP_201_CREATED, reponse.data
        copie = NiveauExigence.objects.get(pk=reponse.data['id_ne'])
        assert copie.pk != contexte['ne'].pk
        assert copie.id_olt_id == contexte['olt_autre'].pk
        assert reponse.data['olt_ids'] == [contexte['olt_autre'].pk]
        assert list(copie.indicateurs.values_list('nom_indicateur', flat=True)) == ['IND du NE']

    def test_by_olt_rend_aussi_les_ne_partages(self, contexte):
        _lier(contexte)
        reponse = contexte['client'].get(
            f"/api/plans/niveaux-exigence/by-olt/{contexte['olt_autre'].pk}/")
        assert [n['id_ne'] for n in reponse.data['niveaux_exigence']] == [contexte['ne'].pk]


@pytest.mark.integration
class TestArborescence:

    def _ne_par_olt(self, contexte):
        reponse = contexte['client'].get(f"/api/plans/enjeux/by-plan/{contexte['plan'].id_pg}/")
        assert reponse.status_code == status.HTTP_200_OK, reponse.data
        par_olt = {}
        for enjeu in reponse.data['enjeux']:
            for olt in enjeu.get('objectifs_long_terme') or []:
                par_olt[olt['id_olt']] = (
                    [(ne['libelle'], [i['nom_indicateur'] for i in ne['indicateurs']])
                     for ne in olt['niveaux_exigence']],
                    olt['nb_niveaux_exigence'],
                )
        return par_olt

    def test_le_ne_partage_apparait_sous_les_deux_olt(self, contexte):
        _lier(contexte)
        par_olt = self._ne_par_olt(contexte)
        attendu = ([('NE partagé', ['IND du NE'])], 1)
        assert par_olt[contexte['olt_porteur'].pk] == attendu
        assert par_olt[contexte['olt_autre'].pk] == attendu

    def test_sans_partage_l_arborescence_est_inchangee(self, contexte):
        par_olt = self._ne_par_olt(contexte)
        assert par_olt[contexte['olt_porteur'].pk] == ([('NE partagé', ['IND du NE'])], 1)
        assert par_olt[contexte['olt_autre'].pk] == ([], 0)


@pytest.mark.integration
class TestCycleDeVie:

    def test_la_copie_d_une_version_garde_le_partage(self, contexte):
        CorNeOlt.objects.create(id_ne=contexte['ne'], id_olt=contexte['olt_autre'], ordre=4)
        copie = PlanDuplicationService.duplicate_plan(
            contexte['plan'], RoleFactory(role_level='super_admin'))

        ne = NiveauExigence.objects.get(id_olt__id_enjeu__id_pg=copie, libelle='NE partagé')
        liens = {c.id_olt.libelle: c.ordre for c in CorNeOlt.objects.filter(id_ne=ne)}
        assert set(liens) == {'OLT porteur', 'OLT accueil'}
        assert liens['OLT accueil'] == 4
        # L'original garde les siens.
        assert CorNeOlt.objects.filter(id_ne=contexte['ne']).count() == 2

    def test_le_ne_partage_survit_a_son_olt_porteur(self, contexte):
        _lier(contexte)
        client = APIClient()
        client.force_authenticate(SuperAdminFactory())

        reponse = client.delete(f"/api/plans/objectifs-long-terme/{contexte['olt_porteur'].pk}/")

        assert reponse.status_code == 204, reponse.content[:300]
        ne = NiveauExigence.objects.get(pk=contexte['ne'].pk)
        assert ne.id_olt_id == contexte['olt_autre'].pk
        assert ne.indicateurs.count() == 1

    def test_supprimer_l_olt_porteur_d_un_ne_non_partage_l_emporte(self, contexte):
        client = APIClient()
        client.force_authenticate(SuperAdminFactory())
        client.delete(f"/api/plans/objectifs-long-terme/{contexte['olt_porteur'].pk}/")
        assert not NiveauExigence.objects.filter(pk=contexte['ne'].pk).exists()


@pytest.mark.integration
def test_l_export_arborescence_repete_le_ne_sous_chaque_olt(contexte):
    _lier(contexte)
    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    reponse = client.get(f"/api/plans/plans/{contexte['plan'].id_pg}/export-arborescence-presentation-xlsx/")
    assert reponse.status_code == 200, reponse.content[:300]
    classeur = load_workbook(io.BytesIO(reponse.content))
    cellules = [str(c) for feuille in classeur.worksheets
                for ligne in feuille.iter_rows(values_only=True) for c in ligne if c]
    assert sum('NE partagé' in c for c in cellules) == 2, [c for c in cellules if 'NE' in c]
