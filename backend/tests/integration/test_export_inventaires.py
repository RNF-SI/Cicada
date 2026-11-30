"""#828 — « Générer » de la page Inventaires et suivis : export Excel de la liste.

L'export reprend exactement la liste de l'écran : même périmètre de lecture
(`get_queryset`), mêmes filtres et même recherche (`filter_queryset`), sans
pagination. Les nomenclatures (objectif, cible…) sont écrites en libellés.
"""
import io

import pytest
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.core.models import Nomenclature
from tests.factories.core import TypeNomenclatureFactory
from tests.factories.enjeux import SuiviInventaireFactory
from tests.factories.plans import CorRolePlanFactory, PlanGestionFactory
from tests.factories.users import RoleFactory

pytestmark = pytest.mark.django_db

URL_LISTE = '/api/inventaires/suivis/'
URL_EXPORT = '/api/inventaires/suivis/export/'


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _lignes(reponse):
    classeur = load_workbook(io.BytesIO(reponse.content))
    feuille = classeur.active
    lignes = [[c.value for c in ligne] for ligne in feuille.iter_rows()]
    entete = next(i for i, ligne in enumerate(lignes) if 'Intitulé' in ligne)
    return lignes[entete], lignes[entete + 1:]


@pytest.fixture
def referent_et_suivis():
    plan = PlanGestionFactory(nom='Plan des Marais')
    referent = RoleFactory(active=True)
    CorRolePlanFactory(plan_de_gestion=plan, id_role=referent, referent=True)
    type_objectif = TypeNomenclatureFactory(mnemonique='OBJECTIF_SUIVI')
    Nomenclature.objects.create(id_type=type_objectif, mnemonique='OBJ_ETAT', label='État de conservation',
                                cd_nomenclature='OBJ_ETAT')
    visible = SuiviInventaireFactory(intitule='Suivi des limicoles', id_pg=plan, actif=True,
                                     objectif_principal='OBJ_ETAT', id_utilisateur_ajout=referent)
    inactif = SuiviInventaireFactory(intitule='Inventaire des odonates', id_pg=plan, actif=False,
                                     id_utilisateur_ajout=referent)
    autre = SuiviInventaireFactory(intitule='Suivi hors périmètre', id_pg=PlanGestionFactory())
    return referent, visible, inactif, autre


class TestExportInventaires:

    def test_classeur_excel_avec_les_libelles(self, referent_et_suivis):
        referent, visible, _inactif, _autre = referent_et_suivis

        reponse = _client(referent).get(URL_EXPORT)

        assert reponse.status_code == 200
        assert reponse['Content-Type'].startswith(
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        assert 'attachment' in reponse['Content-Disposition']
        entete, lignes = _lignes(reponse)
        for colonne in ('Intitulé', "Type d'action", 'Plan de gestion', 'Objectif principal', 'Protocoles'):
            assert colonne in entete
        ligne = next(l for l in lignes if l[entete.index('Intitulé')] == 'Suivi des limicoles')
        assert ligne[entete.index('Objectif principal')] == 'État de conservation'
        assert ligne[entete.index('Plan de gestion')] == 'Plan des Marais'

    def test_meme_contenu_que_la_liste_avec_les_memes_filtres(self, referent_et_suivis):
        referent, _visible, _inactif, _autre = referent_et_suivis
        client = _client(referent)
        for params in ({}, {'actif': 'false'}, {'search': 'limicoles'}):
            liste = client.get(URL_LISTE, {**params, 'page_size': 500}).data
            attendus = sorted(s['intitule'] for s in (liste['results'] if isinstance(liste, dict) else liste))
            entete, lignes = _lignes(client.get(URL_EXPORT, params))
            obtenus = sorted(l[entete.index('Intitulé')] for l in lignes)
            assert obtenus == attendus, params

    def test_rien_hors_du_perimetre(self, referent_et_suivis):
        referent, _visible, _inactif, autre = referent_et_suivis
        entete, lignes = _lignes(_client(referent).get(URL_EXPORT))
        assert autre.intitule not in [l[entete.index('Intitulé')] for l in lignes]

    def test_connexion_exigee(self):
        assert APIClient().get(URL_EXPORT).status_code == 401
