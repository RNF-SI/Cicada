"""
#973 — Les fonctions du socle RH s'affichent en écriture inclusive
(« Conservateur·rice »), sans que rien ne change en base.
"""
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.plans.models_operations import Fonction, Poste, PosteFonction
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


@pytest.fixture
def client():
    c = APIClient()
    c.force_authenticate(SuperAdminFactory())
    return c


def _socle(libelle):
    return Fonction.objects.get(libelle=libelle, id_pg__isnull=True)


def test_liste_des_fonctions_inclusive_sans_toucher_la_base(client):
    data = client.get('/api/plans/fonctions/').json()
    libelles = {f['id_fonction']: f['libelle'] for f in data}

    assert libelles[_socle('Conservateur').id_fonction] == 'Conservateur·rice'
    assert libelles[_socle('Chargé de mission').id_fonction] == 'Chargé·e de mission'
    assert libelles[_socle('Garde').id_fonction] == 'Garde'  # épicène
    # La base garde ses libellés.
    assert _socle('Conservateur').libelle == 'Conservateur'
    assert not Fonction.objects.filter(libelle__contains='·').exists()


def test_fonction_propre_au_plan_affichee_telle_quelle(client):
    plan = PlanGestionFactory()
    propre = Fonction.objects.create(libelle='Technicien', id_pg=plan)
    data = client.get(f'/api/plans/fonctions/?id_pg={plan.id_pg}').json()
    assert next(f for f in data if f['id_fonction'] == propre.id_fonction)['libelle'] == 'Technicien'


def test_libelle_du_poste_inclusif(client):
    plan = PlanGestionFactory()
    poste = Poste.objects.create(id_pg=plan, nombre=1)
    PosteFonction.objects.create(id_poste=poste, id_fonction=_socle('Conservateur'))
    PosteFonction.objects.create(id_poste=poste, id_fonction=_socle('Technicien'),
                                 pourcentage=Decimal('50'))

    body = client.get(f'/api/plans/postes/{poste.id_poste}/').json()
    assert body['libelle'] == 'Conservateur·rice · Technicien·ne 50 %'
    assert sorted(f['fonction_libelle'] for f in body['fonctions']) == [
        'Conservateur·rice', 'Technicien·ne']


def test_saisir_la_forme_inclusive_retrouve_le_socle(client):
    plan = PlanGestionFactory()
    avant = Fonction.objects.count()
    r = client.post('/api/plans/fonctions/',
                    {'libelle': 'Conservateur·rice', 'id_pg': plan.id_pg}, format='json')
    assert r.status_code in (200, 201), r.content
    assert r.json()['id_fonction'] == _socle('Conservateur').id_fonction
    assert r.json()['libelle'] == 'Conservateur·rice'
    assert Fonction.objects.count() == avant


def test_modifier_une_fonction_du_socle_garde_la_forme_enregistree(client):
    conservateur = _socle('Conservateur')
    r = client.patch(f'/api/plans/fonctions/{conservateur.id_fonction}/',
                     {'libelle': 'Conservateur·rice'}, format='json')
    assert r.status_code == 200, r.content
    conservateur.refresh_from_db()
    assert conservateur.libelle == 'Conservateur'


def test_import_d_un_classeur_en_forme_inclusive_retrouve_le_socle():
    """Le classeur d'actions montre « Conservateur·rice » ; le réimporter
    rattache le poste à la fonction du socle, sans homonyme propre au plan."""
    from apps.plans.services_import_actions_fiche import creer_postes

    plan = PlanGestionFactory()
    parsed = {
        "postes_a_creer": {"Q1": {"nombre": 1, "organisme": ""}},
        "fonctions": [{"poste": "Q1", "fonction": "Conservateur·rice"}],
    }
    crees = creer_postes(plan, parsed)

    poste = Poste.objects.get(pk=crees["Q1"])
    assert [pf.id_fonction_id for pf in poste.fonctions.all()] == [_socle('Conservateur').id_fonction]
    assert not Fonction.objects.filter(id_pg=plan).exists()
    assert poste.libelle == 'Conservateur·rice'
