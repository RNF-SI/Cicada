"""#843 — Validation d'une liste de taxons : une correspondance approximative
n'est jamais rendue comme trouvée ; les correspondances exactes sont cherchées
en une seule requête."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.taxonomy.models import Taxref
from tests.factories import RoleFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    Taxref.objects.create(cd_nom=60577, cd_ref=60577, lb_nom='Canis lupus',
                          nom_complet='Canis lupus Linnaeus, 1758', nom_valide='Canis lupus Linnaeus, 1758',
                          nom_vern='Loup gris')
    Taxref.objects.create(cd_nom=3811, cd_ref=3811, lb_nom='Aquila chrysaetos',
                          nom_complet='Aquila chrysaetos (Linnaeus, 1758)',
                          nom_valide='Aquila chrysaetos (Linnaeus, 1758)', nom_vern='Aigle royal')
    Taxref.objects.create(cd_nom=500, cd_ref=500, lb_nom='Rosa canina', nom_complet='Rosa canina L.',
                          nom_valide='Rosa canina L.', nom_vern='Églantier')
    c = APIClient()
    c.force_authenticate(RoleFactory())
    return c


def _valider(client, items):
    reponse = client.post('/api/taxref/validate-bulk/', {'items': items}, format='json')
    assert reponse.status_code == 200, reponse.content[:300]
    return reponse.json()


def test_un_nom_sans_correspondance_exacte_n_est_jamais_trouve(client):
    resultat = _valider(client, ['Rosa', 'lupus'])
    assert resultat['found'] == []
    assert {e['input'] for e in resultat['not_found']} == {'Rosa', 'lupus'}


def test_correspondances_exactes_insensibles_a_la_casse(client):
    resultat = _valider(client, ['canis lupus', 'Aigle royal', '500', 'Rosa canina L.'])
    trouves = {e['input']: e['cd_nom'] for e in resultat['found']}
    assert trouves == {'canis lupus': 60577, 'Aigle royal': 3811, '500': 500}
    # « Rosa canina L. » désigne le même taxon que « 500 » : déjà rendu une fois.
    assert not resultat['not_found']


def test_les_noms_exacts_en_une_requete(client):
    noms = [f'Inconnu {i}' for i in range(40)] + ['Canis lupus']
    with CaptureQueriesContext(connection) as requetes:
        _valider(client, noms)
    exactes = [q for q in requetes.captured_queries if 'taxonomie"."taxref"' in q['sql'] or 'FROM "taxonomie"."taxref"' in q['sql']]
    assert len(exactes) <= 2, len(exactes)
