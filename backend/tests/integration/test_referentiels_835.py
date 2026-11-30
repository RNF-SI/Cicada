"""#835 — Référentiels versionnés (suite de #779).

1. Enregistrer le formulaire d'un enjeu ou d'une responsabilité garde ses
   lignes de taxons et d'habitats (mise à jour en place, par code) : l'élément
   « à actualiser » d'un passage reste actualisable, le bandeau reste juste.
   Retirer l'élément clôt sa ligne du journal ; les lignes déjà orphelines sont
   rattachées à la ligne recréée, ou closes (migration).
2. Deux applications simultanées d'un passage : une seule aboutit.
"""
import importlib

import pytest
from django.apps import apps as django_apps
from django.db import connection

from apps.plans.models_enjeux import CorEnjeuHabitat, CorEnjeuTaxon, CorResponsabiliteTaxon, Responsabilite
from apps.plans.models_referentiel import PassageReferentielActions, PassageReferentielObjet
from apps.plans.referentiels import moteur
from tests.integration.test_referentiels_generiques import _appliquer, donnees  # noqa: F401

pytestmark = pytest.mark.django_db


def _brouillon(donnees):
    type(donnees['plan']).objects.filter(pk=donnees['plan'].pk).update(statut='draft')


def _ligne(cible, ancien_code):
    return PassageReferentielObjet.objects.get(cible=cible, ancien_code=ancien_code)


def _compte(api_client, user):
    api_client.force_authenticate(user=user)
    return api_client.get('/api/plans/referentiel-actions/a-actualiser/compte/').data['total']


TAXONS = [{'cd_nom': 101, 'nom_complet': 'Taxon 101'}, {'cd_nom': 200, 'nom_complet': 'Taxon fusionné'}]


class TestEnregistrerLeFormulaire:

    def test_l_enjeu_reenregistre_garde_son_taxon_a_actualiser(self, api_client, donnees):
        _appliquer('TAXREF', 'v19')
        ligne = _ligne('enjeu_taxon', '101')
        _brouillon(donnees)
        api_client.force_authenticate(user=donnees['alice'])

        r = api_client.patch(f"/api/plans/enjeux/{donnees['enjeu'].pk}/",
                             {'libelle': 'Prairies humides', 'taxons_data': TAXONS}, format='json')
        assert r.status_code == 200, r.content[:300]

        assert CorEnjeuTaxon.objects.filter(pk=ligne.objet_id, cd_nom=101).exists()
        r = api_client.post(f'/api/plans/referentiels/objets/{ligne.pk}/actualiser/',
                            {'code': '201', 'attendu': '101'}, format='json')
        assert r.status_code == 200, r.content[:300]
        assert _compte(api_client, donnees['alice']) == 0

    def test_un_taxon_ajoute_et_un_retire_seulement(self, api_client, donnees):
        _brouillon(donnees)
        avant = {t.cd_nom: t.pk for t in CorEnjeuTaxon.objects.filter(id_enjeu=donnees['enjeu'])}
        api_client.force_authenticate(user=donnees['alice'])
        r = api_client.patch(f"/api/plans/enjeux/{donnees['enjeu'].pk}/", {'taxons_data': [
            {'cd_nom': 100, 'nom_complet': 'Taxon 100'}, {'cd_nom': 101, 'nom_complet': 'Taxon 101'},
            {'cd_nom': 300, 'nom_complet': 'Nouveau'}]}, format='json')
        assert r.status_code == 200, r.content[:300]
        apres = {t.cd_nom: t.pk for t in CorEnjeuTaxon.objects.filter(id_enjeu=donnees['enjeu'])}
        assert set(apres) == {100, 101, 300}
        assert apres[100] == avant[100] and apres[101] == avant[101]

    def test_l_habitat_a_actualiser_garde_sa_ligne(self, api_client, donnees):
        _appliquer('HABREF', 'v6')
        ligne = _ligne('enjeu_habitat', '12')
        _brouillon(donnees)
        api_client.force_authenticate(user=donnees['alice'])
        r = api_client.patch(f"/api/plans/enjeux/{donnees['enjeu'].pk}/", {'habitats_data': [
            {'cd_hab': '12', 'lb_hab_fr': 'Habitat 12'}, {'cd_hab': '', 'lb_hab_fr': 'Habitat libre'}]},
            format='json')
        assert r.status_code == 200, r.content[:300]
        assert CorEnjeuHabitat.objects.filter(pk=ligne.objet_id, cd_hab='12').exists()
        assert CorEnjeuHabitat.objects.filter(id_enjeu=donnees['enjeu'], cd_hab__isnull=True,
                                              lb_hab_fr='Habitat libre').exists()

    def test_la_responsabilite_reenregistree_garde_son_taxon(self, donnees):
        from apps.plans.serializers_enjeux import ResponsabiliteCreateSerializer
        from tests.factories.core import NomenclatureFactory
        from tests.factories.users import SiteFactory
        resp = Responsabilite.objects.create(
            id_site=SiteFactory(), description='Tourbière', id_type_responsabilite=NomenclatureFactory(),
            id_niveau_responsabilite=NomenclatureFactory(), id_utilisateur_ajout=donnees['alice'])
        taxon = CorResponsabiliteTaxon.objects.create(id_responsabilite=resp, cd_nom=101, nom_complet='Taxon 101')
        s = ResponsabiliteCreateSerializer(resp, data={'taxons_data': [
            {'cd_nom': 101, 'nom_complet': 'Taxon 101'}]}, partial=True)
        assert s.is_valid(), s.errors
        s.save()
        assert list(CorResponsabiliteTaxon.objects.filter(id_responsabilite=resp)
                    .values_list('pk', flat=True)) == [taxon.pk]


class TestElementRetire:

    def test_retirer_le_taxon_clot_sa_ligne_et_le_bandeau_suit(self, api_client, donnees):
        _appliquer('TAXREF', 'v19')
        ligne = _ligne('enjeu_taxon', '101')
        _brouillon(donnees)
        assert _compte(api_client, donnees['alice']) == 1
        r = api_client.patch(f"/api/plans/enjeux/{donnees['enjeu'].pk}/",
                             {'taxons_data': [TAXONS[1]]}, format='json')
        assert r.status_code == 200, r.content[:300]
        ligne.refresh_from_db()
        assert ligne.statut == PassageReferentielObjet.STATUT_RETIRE
        assert _compte(api_client, donnees['alice']) == 0


class TestMigrationDesLignesOrphelines:

    def _migration(self):
        return importlib.import_module('apps.plans.migrations.0160_referentiels_lignes_orphelines')

    def test_la_ligne_suit_le_taxon_recree_ou_est_close(self, donnees):
        _appliquer('TAXREF', 'v19')
        ligne = _ligne('enjeu_taxon', '101')
        # Ancien comportement : supprimé puis recréé sous une autre clé.
        CorEnjeuTaxon.objects.filter(pk=ligne.objet_id).delete()
        PassageReferentielObjet.objects.filter(pk=ligne.pk).update(statut='a_actualiser')
        recree = CorEnjeuTaxon.objects.create(id_enjeu=donnees['enjeu'], cd_nom=101, nom_complet='Taxon 101')
        # Une autre ligne dont l'objet a disparu sans être recréé.
        perdue = PassageReferentielObjet.objects.create(
            passage=ligne.passage, cible='enjeu_habitat', objet_id=999999, plan=donnees['plan'],
            ancien_code='77', statut='a_actualiser')

        self._migration().reparer(django_apps, None)

        ligne.refresh_from_db()
        perdue.refresh_from_db()
        assert ligne.objet_id == recree.pk and ligne.statut == 'a_actualiser'
        assert perdue.statut == PassageReferentielObjet.STATUT_RETIRE


class TestPassagesSimultanes:
    """Le passage est sérialisé par un verrou consultatif PostgreSQL pris en
    tête de `appliquer` / `annuler`, AVANT le contrôle « déjà en service » :
    le second appel attend la fin du premier, puis voit la version en service
    et est refusé. Vérifié ici sans fil d'exécution (un test transactionnel
    viderait la base de test) : une autre connexion tient le verrou, et
    `appliquer` l'attend au lieu de passer."""

    def _tenir(self, code):
        from django.db import connections
        autre = connections.create_connection('default')
        autre.connect()
        with autre.cursor() as c:
            c.execute('SELECT pg_advisory_lock(%s)', [moteur.cle_verrou(code)])
        return autre

    def _appel_bloque(self, appel):
        from django.db import OperationalError
        with connection.cursor() as c:
            c.execute("SET LOCAL lock_timeout = '300ms'")
        with pytest.raises(OperationalError, match='lock timeout'):
            appel()

    def test_appliquer_attend_le_passage_en_cours(self, donnees):
        autre = self._tenir('PRESSREF')
        try:
            self._appel_bloque(lambda: _appliquer('PRESSREF', 'v2'))
        finally:
            autre.close()
        assert not PassageReferentielActions.objects.filter(cible__code='PRESSREF_V2').exists()

    def test_annuler_prend_le_verrou_avant_tout(self, donnees, monkeypatch):
        """Le verrou d'un `appliquer` est tenu jusqu'à la fin de la transaction
        du test : on vérifie donc ici l'ordre, sans seconde connexion."""
        ref = moteur.referentiel('PRESSREF')
        definition = moteur.charger(ref, 'v2')
        pris = []
        monkeypatch.setattr(moteur, 'verrouiller', lambda code: pris.append(code))
        with pytest.raises(moteur.ReferentielErreur, match='Aucun passage'):
            moteur.annuler(ref, definition)
        assert pris == ['PRESSREF']

    def test_le_passage_des_types_d_action_aussi(self, donnees, monkeypatch):
        from apps.plans import referentiel_actions
        pris = []
        monkeypatch.setattr(moteur, 'verrouiller', lambda code: pris.append(code))
        for fonction in (referentiel_actions.appliquer, referentiel_actions.annuler):
            try:
                fonction(object())
            except Exception:  # noqa: BLE001 — seul compte le verrou pris en tête
                pass
        assert pris == ['TYPE_ACTION', 'TYPE_ACTION']
