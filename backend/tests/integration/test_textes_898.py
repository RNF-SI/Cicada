"""#898 — ce que l'interface affiche doit dire ce que fait l'application.

- *Administration › Plans* : le filtre « Validé » couvre les versions
  « Modifié » (``statut__in``), liste et compteurs ;
- refus de suppression d'un site : le message emploie les statuts de l'écran
  (« Terminé », pas « archivé »).
"""
import pytest
from rest_framework.test import APIClient

from apps.users.viewsets_org_sites import _suppression_du_site_refusee
from tests.factories.plans import CorSitePgFactory, PlanGestionFactory
from tests.factories.users import AdminOrganismeFactory, SiteFactory, SuperAdminFactory

pytestmark = pytest.mark.django_db


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class TestFiltrePlusieursStatuts:

    def test_liste_et_compteurs_filtrent_valide_et_modifie(self):
        valide = PlanGestionFactory(statut='valide')
        modifie = PlanGestionFactory(statut='modifie')
        brouillon = PlanGestionFactory(statut='draft')
        client = _client(SuperAdminFactory())

        reponse = client.get('/api/plans/plans/', {'statut__in': 'valide,modifie', 'page_size': 100})
        assert reponse.status_code == 200, reponse.data
        lignes = reponse.data['results'] if isinstance(reponse.data, dict) else reponse.data
        ids = {ligne['id_pg'] for ligne in lignes}
        assert {valide.id_pg, modifie.id_pg} <= ids
        assert brouillon.id_pg not in ids

        stats = client.get('/api/plans/plans/stats/', {'statut__in': 'valide,modifie'}).data
        assert stats['par_statut']['draft'] == 0
        assert stats['par_statut']['valide'] >= 1 and stats['par_statut']['modifie'] >= 1


class TestRefusDeSuppressionDUnSite:

    def test_le_message_dit_termine_et_non_archive(self):
        admin = AdminOrganismeFactory()
        site = SiteFactory()
        CorSitePgFactory(site=site, plan_de_gestion=PlanGestionFactory(statut='archive'))

        message = _suppression_du_site_refusee(admin, site)

        assert message and 'terminés' in message
        assert 'archivés' not in message
