"""
Champs additionnels définis par l'instance (#126).

Une structure ajoute elle-même les informations qui lui sont propres au
formulaire du plan — l'identifiant d'un plan dans la gestion documentaire de la
FCEN, par exemple, jusque-là champ en dur. Ce fichier vérifie :

- qui définit les champs, et ce qui ne change plus une fois un champ créé ;
- que les valeurs sont contrôlées **par le serveur** (type, obligatoire, liste) ;
- qu'un champ désactivé garde ses valeurs ;
- ce qu'une nouvelle version reprend, ce que l'API publique sert, et que rien
  ne part vers l'exploration ;
- la reprise de l'ancien « ID Doc'Gestion FCEN » par la migration.
"""

import pytest
from django.db import connection
from django.db.migrations.loader import MigrationLoader
from rest_framework.test import APIClient

from apps.core import champs_additionnels as regles
from apps.core.models import ChampAdditionnel, SiteConfiguration
from apps.plans.exploration import CLES_SENSIBLES, elaguer
from apps.plans.models import PlanGestion
from apps.plans.services import PlanDuplicationService
from tests.factories import (
    PlanGestionFactory, SiteFactory, SuperAdminFactory, UserFactory,
)
from tests.factories.plans import PlanGestionValideFactory
from tests.factories.users import AdminOrganismeFactory, RoleFactory

URL = '/api/champs-additionnels/'
pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def client(utilisateur=None):
    c = APIClient()
    if utilisateur is not None:
        c.force_authenticate(user=utilisateur)
    return c


@pytest.fixture
def admin():
    return client(SuperAdminFactory())


def champ(code='id_ged', **reglages):
    return ChampAdditionnel.objects.create(
        code=code, **{'libelle': code.replace('_', ' ').capitalize(), **reglages})


def plan_de(utilisateur, **champs):
    """Un plan dont `utilisateur` est référent."""
    return PlanGestionFactory(referents=[utilisateur], sites=[SiteFactory()], **champs)


# --------------------------------------------------------------------------- #
# Définition des champs
# --------------------------------------------------------------------------- #

class TestDefinition:
    def test_ecriture_reservee_au_super_admin(self):
        donnees = {'code': 'id_ged', 'libelle': 'Identifiant GED'}
        assert client().post(URL, donnees, format='json').status_code == 401
        for compte in (UserFactory(), AdminOrganismeFactory()):
            assert client(compte).post(URL, donnees, format='json').status_code == 403
        assert ChampAdditionnel.objects.count() == 0

    def test_creation(self, admin):
        r = admin.post(URL, {
            'code': 'id_ged', 'libelle': ' Identifiant GED ', 'aide': 'Dans notre outil',
            'type_champ': 'texte', 'repris_nouvelle_version': False, 'api_publique': True,
        }, format='json')
        assert r.status_code == 201, r.content
        cree = ChampAdditionnel.objects.get()
        assert (cree.code, cree.libelle, cree.emplacement) == ('id_ged', 'Identifiant GED', 'plan')
        assert cree.actif is True and cree.obligatoire is False
        assert cree.repris_nouvelle_version is False and cree.api_publique is True

    @pytest.mark.parametrize('code', ['ID', 'id ged', 'éte', '1champ', 'a' * 51, '', 'id-ged'])
    def test_nom_technique_refuse(self, admin, code):
        r = admin.post(URL, {'code': code, 'libelle': 'X'}, format='json')
        assert r.status_code == 400
        assert 'code' in r.json()

    def test_nom_technique_unique_meme_desactive(self, admin):
        champ(actif=False)
        r = admin.post(URL, {'code': 'id_ged', 'libelle': 'Autre'}, format='json')
        assert r.status_code == 400
        assert 'déjà' in r.json()['code'][0]

    @pytest.mark.parametrize('fige,valeur', [
        ('code', 'autre_nom'), ('type_champ', 'nombre'),
    ])
    def test_nom_technique_et_type_ne_changent_plus(self, admin, fige, valeur):
        """Ce sont eux qui donnent un sens aux valeurs déjà enregistrées."""
        c = champ()
        r = admin.patch(f'{URL}{c.pk}/', {fige: valeur}, format='json')
        assert r.status_code == 400 and fige in r.json()
        c.refresh_from_db()
        assert (c.code, c.type_champ) == ('id_ged', 'texte')

    def test_le_reste_se_modifie(self, admin):
        c = champ()
        r = admin.patch(f'{URL}{c.pk}/', {
            'libelle': 'Identifiant DOCenCEN', 'obligatoire': True, 'ordre': 3,
            'actif': False, 'modifiable_plan_valide': True,
            # Renvoyer les valeurs figées inchangées n'est pas une modification.
            'code': 'id_ged', 'type_champ': 'texte',
        }, format='json')
        assert r.status_code == 200, r.content
        c.refresh_from_db()
        assert (c.libelle, c.obligatoire, c.ordre, c.actif, c.modifiable_plan_valide) == (
            'Identifiant DOCenCEN', True, 3, False, True)

    def test_liste_a_besoin_de_choix_distincts(self, admin):
        base = {'code': 'etat', 'libelle': 'État', 'type_champ': 'liste'}
        assert admin.post(URL, base, format='json').status_code == 400
        doublon = [{'code': 'a', 'libelle': 'A'}, {'code': 'a', 'libelle': 'B'}]
        assert admin.post(URL, {**base, 'choix': doublon}, format='json').status_code == 400
        r = admin.post(URL, {**base, 'choix': [
            {'code': 'a', 'libelle': ' Archivé '}, {'code': 'c', 'libelle': 'En cours'},
        ]}, format='json')
        assert r.status_code == 201
        assert r.json()['choix'] == [
            {'code': 'a', 'libelle': 'Archivé'}, {'code': 'c', 'libelle': 'En cours'}]

    def test_un_choix_utilise_ne_se_retire_pas(self, admin):
        c = champ('etat', type_champ='liste', choix=[
            {'code': 'a', 'libelle': 'Archivé'}, {'code': 'c', 'libelle': 'En cours'}])
        PlanGestionFactory(champs_additionnels={'etat': 'a'})
        r = admin.patch(f'{URL}{c.pk}/', {'choix': [{'code': 'c', 'libelle': 'En cours'}]}, format='json')
        assert r.status_code == 400 and 'a' in r.json()['choix'][0]
        # Un choix que personne n'a pris se retire ; un libellé se corrige.
        r = admin.patch(f'{URL}{c.pk}/', {'choix': [{'code': 'a', 'libelle': 'Aux archives'}]}, format='json')
        assert r.status_code == 200, r.content

    def test_suppression_refusee_s_il_porte_des_valeurs(self, admin):
        c = champ()
        PlanGestionFactory(champs_additionnels={'id_ged': 'DG-1'})
        r = admin.delete(f'{URL}{c.pk}/')
        assert r.status_code == 409
        assert r.json()['erreur'] == 'porte_des_valeurs' and r.json()['nb_valeurs'] == 1
        assert ChampAdditionnel.objects.filter(pk=c.pk).exists()

    def test_suppression_d_un_champ_sans_valeur(self, admin):
        c = champ()
        assert admin.delete(f'{URL}{c.pk}/').status_code == 204
        assert not ChampAdditionnel.objects.exists()


class TestLecture:
    def test_connexion_requise(self):
        assert client().get(URL).status_code == 401

    def test_un_utilisateur_ne_voit_que_les_champs_actifs(self):
        champ('b_second', ordre=2)
        champ('a_premier', ordre=1)
        champ('masque', actif=False)
        r = client(UserFactory()).get(URL, {'emplacement': 'plan', 'tous': 'true'})
        assert [c['code'] for c in r.json()] == ['a_premier', 'b_second']

    def test_le_super_admin_voit_tout_avec_le_nombre_de_valeurs(self, admin):
        champ()
        champ('masque', actif=False)
        PlanGestionFactory(champs_additionnels={'id_ged': 'DG-1', 'masque': 'x'})
        PlanGestionFactory(champs_additionnels={'id_ged': 'DG-2'})
        r = admin.get(URL, {'tous': 'true'})
        assert {c['code']: c['nb_valeurs'] for c in r.json()} == {'id_ged': 2, 'masque': 1}


# --------------------------------------------------------------------------- #
# Contrôle des valeurs
# --------------------------------------------------------------------------- #

class TestControleDesValeurs:
    @pytest.mark.parametrize('type_champ,recu,enregistre', [
        ('texte', '  DG-42 ', 'DG-42'),
        ('texte_long', 'Ligne 1\nLigne 2', 'Ligne 1\nLigne 2'),
        ('nombre', '12', 12), ('nombre', '12,5', 12.5), ('nombre', 7, 7), ('nombre', 0, 0),
        ('date', '2026-11-26', '2026-11-26'),
        ('booleen', True, True), ('booleen', False, False),
        ('lien', 'https://ged.example/doc/42', 'https://ged.example/doc/42'),
    ])
    def test_valeur_acceptee(self, type_champ, recu, enregistre):
        champ('c', type_champ=type_champ)
        assert regles.valider('plan', {'c': recu}) == {'c': enregistre}

    @pytest.mark.parametrize('type_champ,recu', [
        ('texte', 12), ('texte', 'x' * 501), ('texte', ['a']),
        ('nombre', 'douze'), ('nombre', True), ('nombre', 'NaN'), ('nombre', 'Infinity'),
        ('date', '26/11/2026'), ('date', '2026-13-01'), ('date', 20261126),
        ('booleen', 'oui'), ('booleen', 1),
        ('lien', 'ged.example'), ('lien', 'javascript:alert(1)'),
    ])
    def test_valeur_refusee(self, type_champ, recu):
        champ('c', type_champ=type_champ)
        with pytest.raises(regles.ErreursChamps) as erreur:
            regles.valider('plan', {'c': recu})
        assert set(erreur.value.erreurs) == {'c'}

    def test_liste_le_code_est_enregistre_le_libelle_affiche(self):
        champ('etat', type_champ='liste', choix=[{'code': 'a', 'libelle': 'Archivé'}])
        assert regles.valider('plan', {'etat': 'a'}) == {'etat': 'a'}
        assert regles.presenter('plan', {'etat': 'a'})[0]['affichage'] == 'Archivé'
        for refuse in ('Archivé', 'z', 1):
            with pytest.raises(regles.ErreursChamps):
                regles.valider('plan', {'etat': refuse})

    @pytest.mark.parametrize('vide', [None, '', '   '])
    def test_valeur_videe(self, vide):
        champ('c')
        assert regles.valider('plan', {'c': vide}, {'c': 'ancien'}) == {}

    def test_obligatoire(self):
        champ('c', obligatoire=True)
        for recues in ({}, {'c': ''}, {'c': None}):
            with pytest.raises(regles.ErreursChamps) as erreur:
                regles.valider('plan', recues)
            assert erreur.value.erreurs == {'c': "Ce champ est obligatoire."}
        assert regles.valider('plan', {'c': 'x'}) == {'c': 'x'}
        # « Non » est une réponse, pas une absence de réponse.
        champ('accord', type_champ='booleen', obligatoire=True)
        assert regles.valider('plan', {'c': 'x', 'accord': False}) == {'c': 'x', 'accord': False}

    def test_cle_inconnue_ignoree(self):
        champ('c')
        assert regles.valider('plan', {'c': 'x', 'pirate': '<script>'}) == {'c': 'x'}

    def test_un_champ_desactive_garde_ses_valeurs(self):
        """Ni affichées, ni modifiables — et de retour si le champ est réactivé."""
        c = champ('ancien', actif=False)
        champ('actuel')
        existantes = {'ancien': 'gardé'}
        enregistre = regles.valider('plan', {'actuel': 'x', 'ancien': 'écrasé ?'}, existantes)
        assert enregistre == {'ancien': 'gardé', 'actuel': 'x'}
        assert [v['code'] for v in regles.presenter('plan', enregistre)] == ['actuel']
        c.actif = True
        c.save()
        assert [v['code'] for v in regles.presenter('plan', enregistre)] == ['ancien', 'actuel']

    def test_affichage(self):
        champ('d', type_champ='date', ordre=1)
        champ('b', type_champ='booleen', ordre=2)
        champ('n', type_champ='nombre', ordre=3)
        champ('vide', ordre=4)
        rendu = regles.presenter('plan', {'d': '2026-11-26', 'b': False, 'n': 12.5})
        assert [(v['code'], v['affichage']) for v in rendu] == [
            ('d', '26/11/2026'), ('b', 'Non'), ('n', '12,5')]


# --------------------------------------------------------------------------- #
# Sur le plan
# --------------------------------------------------------------------------- #

def corps_creation(**plus):
    return {
        'nom': 'Plan avec champs', 'annee_debut': 2024, 'annee_fin': 2034, 'statut': 'draft',
        'rang': 1, 'ct88': False, 'sites_ids': [SiteFactory().id_site], **plus,
    }


class TestPlan:
    def test_creation_avec_valeurs(self, admin):
        champ()
        r = admin.post('/api/plans/plans/', corps_creation(
            champs_additionnels={'id_ged': ' DG-42 '}), format='json')
        assert r.status_code == 201, r.content
        assert PlanGestion.objects.get(nom='Plan avec champs').champs_additionnels == {'id_ged': 'DG-42'}

    def test_creation_refusee_sans_un_champ_obligatoire(self, admin):
        """Contrôlé même si le client n'envoie rien : le serveur ne se fie pas à l'écran."""
        champ(obligatoire=True)
        r = admin.post('/api/plans/plans/', corps_creation(), format='json')
        assert r.status_code == 400
        assert r.json()['champs_additionnels'] == {'id_ged': "Ce champ est obligatoire."}
        assert not PlanGestion.objects.filter(nom='Plan avec champs').exists()

    def test_creation_refusee_sur_une_valeur_invalide(self, admin):
        champ('surface_ged', type_champ='nombre')
        r = admin.post('/api/plans/plans/', corps_creation(
            champs_additionnels={'surface_ged': 'beaucoup'}), format='json')
        assert r.status_code == 400
        assert 'surface_ged' in r.json()['champs_additionnels']

    def test_modification_et_lecture(self, admin):
        champ('etat', type_champ='liste', choix=[{'code': 'a', 'libelle': 'Archivé'}])
        plan = PlanGestionFactory()
        r = admin.patch(f'/api/plans/plans/{plan.pk}/', {'champs_additionnels': {'etat': 'a'}}, format='json')
        assert r.status_code == 200, r.content
        detail = admin.get(f'/api/plans/plans/{plan.pk}/').json()
        assert detail['champs_additionnels'] == {'etat': 'a'}
        assert detail['champs_additionnels_affiches'] == [
            {'code': 'etat', 'libelle': 'Etat', 'type': 'liste', 'valeur': 'a', 'affichage': 'Archivé'}]

    def test_un_autre_changement_ne_bute_pas_sur_un_champ_obligatoire_ajoute_depuis(self, admin):
        plan = PlanGestionFactory()
        champ(obligatoire=True)
        r = admin.patch(f'/api/plans/plans/{plan.pk}/', {'commentaire': 'Relu'}, format='json')
        assert r.status_code == 200, r.content
        # Mais dès que le formulaire envoie ses champs, l'obligatoire s'applique.
        r = admin.patch(f'/api/plans/plans/{plan.pk}/', {'champs_additionnels': {}}, format='json')
        assert r.status_code == 400

    def test_nouvelle_version_ce_qui_est_repris(self):
        champ('id_ged', repris_nouvelle_version=False)
        champ('programme', repris_nouvelle_version=True)
        champ('ancien', actif=False, repris_nouvelle_version=True)
        source = PlanGestionValideFactory(champs_additionnels={
            'id_ged': 'DG-42', 'programme': 'LIFE', 'ancien': 'gardé', 'supprime': 'x'})
        nouvelle = PlanDuplicationService.build_version_plan(source, RoleFactory(), nom='Version 2')
        nouvelle.save()
        # L'identifiant désigne CE document : la nouvelle version attend le sien.
        assert nouvelle.champs_additionnels == {'programme': 'LIFE', 'ancien': 'gardé'}
        source.refresh_from_db()
        assert source.champs_additionnels['id_ged'] == 'DG-42'


class TestPlanValide:
    """Le plan validé est verrouillé (#248) — sauf les champs que l'instance déclare."""

    URL_CHAMPS = '/api/plans/plans/{}/champs-additionnels/'

    def test_le_verrou_du_plan_tient_toujours(self, admin):
        champ(modifiable_plan_valide=True)
        plan = PlanGestionValideFactory()
        r = admin.patch(f'/api/plans/plans/{plan.pk}/', {'champs_additionnels': {'id_ged': 'x'}}, format='json')
        assert r.status_code == 403

    def test_seuls_les_champs_declares_se_modifient(self, admin):
        champ('id_ged', modifiable_plan_valide=True)
        champ('programme')
        plan = PlanGestionValideFactory(champs_additionnels={'programme': 'LIFE'})
        r = admin.patch(self.URL_CHAMPS.format(plan.pk), {
            'valeurs': {'id_ged': 'DG-42', 'programme': 'Changé ?'}}, format='json')
        assert r.status_code == 200, r.content
        plan.refresh_from_db()
        assert plan.champs_additionnels == {'programme': 'LIFE', 'id_ged': 'DG-42'}
        assert [v['code'] for v in r.json()['champs_additionnels_affiches']] == ['id_ged', 'programme']

    def test_un_champ_obligatoire_non_modifiable_ne_bloque_pas(self, admin):
        """Sur un plan validé, on ne contrôle que ce qu'on peut y saisir."""
        champ('id_ged', modifiable_plan_valide=True)
        champ('programme', obligatoire=True)
        plan = PlanGestionValideFactory()
        r = admin.patch(self.URL_CHAMPS.format(plan.pk), {'valeurs': {'id_ged': 'DG-42'}}, format='json')
        assert r.status_code == 200, r.content

    def test_aucun_champ_declare(self, admin):
        champ()
        plan = PlanGestionValideFactory()
        r = admin.patch(self.URL_CHAMPS.format(plan.pk), {'valeurs': {'id_ged': 'x'}}, format='json')
        assert r.status_code == 409 and r.json()['erreur'] == 'plan_verrouille'

    def test_brouillon_tous_les_champs(self):
        champ('id_ged')
        champ('surface_ged', type_champ='nombre')
        referent = RoleFactory()
        plan = plan_de(referent)
        r = client(referent).patch(self.URL_CHAMPS.format(plan.pk), {
            'valeurs': {'id_ged': 'DG-1', 'surface_ged': 'douze'}}, format='json')
        assert r.status_code == 400 and set(r.json()['champs_additionnels']) == {'surface_ged'}
        plan.refresh_from_db()
        assert plan.champs_additionnels == {}

    def test_reserve_a_qui_peut_ecrire_dans_ce_plan(self):
        champ(modifiable_plan_valide=True)
        plan = PlanGestionValideFactory()
        autre_referent = RoleFactory()
        plan_de(autre_referent)
        r = client(autre_referent).patch(self.URL_CHAMPS.format(plan.pk), {'valeurs': {'id_ged': 'x'}}, format='json')
        assert r.status_code in (403, 404)
        plan.refresh_from_db()
        assert plan.champs_additionnels == {}

    def test_corps_invalide(self, admin):
        champ(modifiable_plan_valide=True)
        plan = PlanGestionValideFactory()
        for corps in ({}, {'valeurs': 'x'}, {'valeurs': ['a']}):
            assert admin.patch(self.URL_CHAMPS.format(plan.pk), corps, format='json').status_code == 400


# --------------------------------------------------------------------------- #
# Ce qui sort de l'instance
# --------------------------------------------------------------------------- #

class TestSorties:
    def test_api_publique_champ_par_champ(self):
        SiteConfiguration.objects.create(api_publique_plans=True)
        champ('id_ged', api_publique=True)
        champ('note_interne', api_publique=False)
        champ('retire', api_publique=True, actif=False)
        plan = PlanGestionValideFactory(champs_additionnels={
            'id_ged': 'DG-42', 'note_interne': 'Confidentiel', 'retire': 'x'})
        fiche = client().get(f'/api/public/plans/{plan.uuid_plan}/').json()
        assert fiche['champs_additionnels'] == {'id_ged': 'DG-42'}
        assert 'Confidentiel' not in str(fiche)

    def test_api_publique_la_cle_historique_de_docencen_est_gardee(self):
        """#645 — DOCenCEN lit `id_docgestion_fcen` depuis avant les champs additionnels."""
        SiteConfiguration.objects.create(api_publique_plans=True)
        avec = PlanGestionValideFactory(champs_additionnels={'id_docgestion_fcen': 'DG-42'})
        sans = PlanGestionValideFactory()
        champ('id_docgestion_fcen', api_publique=True)
        assert client().get(f'/api/public/plans/{avec.uuid_plan}/').json()['id_docgestion_fcen'] == 'DG-42'
        assert client().get(f'/api/public/plans/{sans.uuid_plan}/').json()['id_docgestion_fcen'] is None
        liste = client().get('/api/public/plans/').json()['results']
        assert {p['id_docgestion_fcen'] for p in liste} == {'DG-42', None}

    def test_rien_ne_part_vers_l_exploration(self):
        assert {'champs_additionnels', 'champs_additionnels_affiches'} <= CLES_SENSIBLES
        detail = {'nom': 'Plan', 'champs_additionnels': {'id_ged': 'DG-42'},
                  'champs_additionnels_affiches': [{'affichage': 'DG-42'}]}
        assert elaguer(detail) == {'nom': 'Plan'}


# --------------------------------------------------------------------------- #
# Reprise de l'« ID Doc'Gestion FCEN » (migration plans.0154)
# --------------------------------------------------------------------------- #

class TestRepriseIdFcen:
    """
    La migration est rejouée sur le schéma d'avant, reconstitué dans la
    transaction du test (les deux colonnes retirées y sont remises, puis
    annulées avec elle).
    """

    @pytest.fixture
    def avant(self):
        with connection.cursor() as curseur:
            curseur.execute('ALTER TABLE "general"."t_plan_gestion" ADD COLUMN id_docgestion_fcen varchar(100)')
            curseur.execute('ALTER TABLE "ccd_commons"."t_site_configuration" '
                            'ADD COLUMN enable_docgestion_fcen boolean NOT NULL DEFAULT false')
        loader = MigrationLoader(connection)
        return loader.project_state([('plans', '0154_champs_additionnels')]).apps

    @staticmethod
    def _migration():
        import importlib
        return importlib.import_module('apps.plans.migrations.0154_champs_additionnels')

    def _poser(self, avant, plan, identifiant):
        avant.get_model('plans', 'PlanGestion').objects.filter(pk=plan.pk).update(
            id_docgestion_fcen=identifiant)

    def test_instance_qui_ne_s_en_sert_pas_rien_n_est_cree(self, avant):
        PlanGestionFactory()
        self._migration().reprendre_id_fcen(avant, None)
        assert not ChampAdditionnel.objects.exists()

    def test_instance_fcen_le_champ_et_ses_valeurs_sont_repris(self, avant):
        SiteConfiguration.objects.create()
        avant.get_model('core', 'SiteConfiguration').objects.update(enable_docgestion_fcen=True)
        renseigne, vide, blanc = PlanGestionValideFactory(), PlanGestionFactory(), PlanGestionFactory()
        self._poser(avant, renseigne, ' DG-42 ')
        self._poser(avant, blanc, '')
        date_avant = PlanGestion.objects.get(pk=renseigne.pk).date_maj

        self._migration().reprendre_id_fcen(avant, None)
        # Rejouée, elle ne duplique rien.
        self._migration().reprendre_id_fcen(avant, None)

        cree = ChampAdditionnel.objects.get()
        assert (cree.code, cree.emplacement, cree.type_champ, cree.actif) == (
            'id_docgestion_fcen', 'plan', 'texte', True)
        # Comme avant : propre à chaque version (#458), servi à DOCenCEN (#645).
        assert cree.repris_nouvelle_version is False and cree.api_publique is True
        renseigne.refresh_from_db()
        assert renseigne.champs_additionnels == {'id_docgestion_fcen': 'DG-42'}
        assert PlanGestion.objects.get(pk=vide.pk).champs_additionnels == {}
        assert PlanGestion.objects.get(pk=blanc.pk).champs_additionnels == {}
        # La date de modification ne bouge pas : c'est la borne de rattrapage
        # de l'API publique, une mise à jour ne doit pas tout faire relire.
        assert renseigne.date_maj == date_avant

    def test_champ_desactive_depuis_ses_valeurs_sont_gardees(self, avant):
        plan = PlanGestionFactory()
        self._poser(avant, plan, 'DG-7')
        self._migration().reprendre_id_fcen(avant, None)
        assert ChampAdditionnel.objects.get().actif is False
        plan.refresh_from_db()
        assert plan.champs_additionnels == {'id_docgestion_fcen': 'DG-7'}

    def test_retour_les_valeurs_regagnent_leur_colonne(self, avant):
        SiteConfiguration.objects.create()
        champ('id_docgestion_fcen', actif=True)
        plan = PlanGestionFactory(champs_additionnels={'id_docgestion_fcen': 'DG-42', 'autre': 'x'})
        self._migration().rendre_id_fcen(avant, None)
        Ancien = avant.get_model('plans', 'PlanGestion')
        assert Ancien.objects.get(pk=plan.pk).id_docgestion_fcen == 'DG-42'
        assert avant.get_model('core', 'SiteConfiguration').objects.get().enable_docgestion_fcen is True
