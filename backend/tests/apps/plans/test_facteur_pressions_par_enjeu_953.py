"""#953 — Un facteur d'influence lié à plusieurs enjeux, avec des pressions
propres à certains d'entre eux.

Décisions (issue #953 et échange avec le mainteneur) :
- un facteur lié peut avoir des pressions différentes d'un enjeu à l'autre, sans
  geste « séparer » : c'est son fonctionnement normal ;
- à l'ajout d'une pression, on coche les enjeux du facteur concernés ;
- une pression présente sous plusieurs enjeux est UNE pression (mêmes objectifs
  opérationnels, mêmes actions) ;
- à la modification du facteur, on choisit : le même facteur (modifié sous tous
  ses enjeux) ou un facteur dupliqué pour l'enjeu affiché.

Sous le capot, le « même » facteur est porté par plusieurs lignes d'un même
``groupe`` quand ses pressions diffèrent ; les pressions communes y sont liées
(#932).
"""
import pytest
from rest_framework.test import APIClient

from apps.plans.models_enjeux import (
    FacteurInfluence, ObjectifOperationnel, Pression, pressions_du_facteur,
)
from apps.plans.services import PlanDuplicationService
from tests.factories.enjeux import (
    EnjeuFactory, FacteurInfluenceFactory, IndicateurFactory, MesureFactory, MetriqueFactory,
    ObjectifOperationnelFactory, PressionFactory, ResultatAttenduFactory,
)
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    return SuperAdminFactory()


@pytest.fixture
def client(admin):
    c = APIClient()
    c.force_authenticate(admin)
    return c


class Arbre:
    """Plan en brouillon : trois enjeux A, B, C sous un facteur « Pastoralisme »
    (P1, P2), et un enjeu D sans facteur."""

    def __init__(self, statut='draft'):
        self.plan = PlanGestionFactory(statut=statut)
        self.a, self.b, self.c, self.d = (
            EnjeuFactory(id_pg=self.plan, libelle=nom) for nom in ('A', 'B', 'C', 'D'))
        self.facteur = FacteurInfluenceFactory(
            enjeux=[self.a, self.b, self.c], libelle='Pastoralisme', description='Estive')
        self.p1 = PressionFactory(id_facteur_influence=self.facteur, libelle='P1', ordre=0)
        self.p2 = PressionFactory(id_facteur_influence=self.facteur, libelle='P2', ordre=1)
        self.oo = ObjectifOperationnelFactory(libelle='OO de P1')
        self.oo.pressions.add(self.p1)
        self.groupe = self.facteur.groupe

    def variante(self, enjeu):
        """La ligne du facteur « Pastoralisme » (son groupe) sous cet enjeu."""
        return FacteurInfluence.objects.filter(groupe=self.groupe, enjeux=enjeu).first()

    def sous(self, enjeu):
        """Libellés des pressions du facteur sous cet enjeu, dans l'ordre."""
        variante = self.variante(enjeu)
        return None if variante is None else [p.libelle for p in pressions_du_facteur(variante)]


def _repartir(client, pression, facteur, enjeux):
    return client.post(
        f'/api/plans/pressions/{pression.pk}/repartir/',
        {'facteur_id': facteur.pk, 'enjeu_ids': [e.pk for e in enjeux]}, format='json')


def _arbre_api(client, plan):
    reponse = client.get(f'/api/plans/enjeux/by-plan/{plan.pk}/')
    assert reponse.status_code == 200, reponse.content[:300]
    donnees = reponse.json()
    return {e['libelle']: e for e in donnees['enjeux'] + donnees['fcr']}


class TestRepartirUnePression:
    def test_la_pression_disparait_des_enjeux_decoches_et_reste_ailleurs(self, client):
        """Le cas de l'issue : la pression et son OO restent sous A et B, plus sous C."""
        arbre = Arbre()
        reponse = _repartir(client, arbre.p1, arbre.facteur, [arbre.a, arbre.b])
        assert reponse.status_code == 200, reponse.content[:300]

        assert arbre.sous(arbre.a) == ['P1', 'P2']
        assert arbre.sous(arbre.b) == ['P1', 'P2']
        assert arbre.sous(arbre.c) == ['P2']
        # Rien n'est copié : toujours deux pressions et un OO.
        assert Pression.objects.count() == 2
        assert ObjectifOperationnel.objects.count() == 1
        assert list(arbre.oo.pressions.all()) == [arbre.p1]

    def test_le_facteur_garde_son_intitule_sous_chaque_enjeu(self, client):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        ecran = _arbre_api(client, arbre.plan)
        for nom, attendues in (('A', ['P1', 'P2']), ('B', ['P2']), ('C', ['P2'])):
            facteurs = ecran[nom]['facteurs_influence']
            assert [f['libelle'] for f in facteurs] == ['Pastoralisme']
            assert [p['libelle'] for p in facteurs[0]['pressions']] == attendues
        # Le même facteur : un seul groupe sous les trois enjeux.
        assert len({ecran[nom]['facteurs_influence'][0]['groupe'] for nom in 'ABC'}) == 1

    def test_recocher_tous_les_enjeux_revient_a_un_seul_facteur(self, client):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        assert FacteurInfluence.objects.count() == 2
        reponse = _repartir(client, arbre.p1, arbre.variante(arbre.a), [arbre.a, arbre.b, arbre.c])
        assert reponse.status_code == 200, reponse.content[:300]
        assert [arbre.sous(e) for e in (arbre.a, arbre.b, arbre.c)] == [['P1', 'P2']] * 3
        assert FacteurInfluence.objects.count() == 1

    def test_ajouter_sous_un_enjeu_ou_elle_manquait(self, client):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        _repartir(client, arbre.p1, arbre.variante(arbre.a), [arbre.a, arbre.c])
        assert arbre.sous(arbre.a) == ['P1', 'P2']
        assert arbre.sous(arbre.b) == ['P2']
        assert sorted(arbre.sous(arbre.c)) == ['P1', 'P2']
        assert Pression.objects.count() == 2

    def test_aucun_enjeu_coche_est_refuse(self, client):
        arbre = Arbre()
        assert _repartir(client, arbre.p1, arbre.facteur, []).status_code == 400
        assert arbre.sous(arbre.a) == ['P1', 'P2']

    def test_un_enjeu_etranger_au_facteur_est_refuse(self, client):
        arbre = Arbre()
        assert _repartir(client, arbre.p1, arbre.facteur, [arbre.a, arbre.d]).status_code == 400

    def test_refuse_hors_brouillon(self, client):
        arbre = Arbre(statut='valide')
        assert _repartir(client, arbre.p1, arbre.facteur, [arbre.a]).status_code == 403
        assert arbre.sous(arbre.c) == ['P1', 'P2']


class TestAjouterUnePression:
    def _creer(self, client, arbre, **extra):
        return client.post('/api/plans/pressions/', {
            'id_facteur_influence': arbre.facteur.pk, 'libelle': 'P3', 'ordre': 2, **extra},
            format='json')

    def test_sous_les_seuls_enjeux_coches(self, client):
        arbre = Arbre()
        reponse = self._creer(client, arbre, enjeu_ids=[arbre.a.pk])
        assert reponse.status_code == 201, reponse.content[:300]
        assert arbre.sous(arbre.a) == ['P1', 'P2', 'P3']
        assert arbre.sous(arbre.b) == ['P1', 'P2']
        assert arbre.sous(arbre.c) == ['P1', 'P2']
        assert Pression.objects.count() == 3

    def test_sans_precision_elle_va_sous_tous_les_enjeux_du_facteur(self, client):
        arbre = Arbre()
        assert self._creer(client, arbre).status_code == 201
        assert [arbre.sous(e) for e in (arbre.a, arbre.b, arbre.c)] == [['P1', 'P2', 'P3']] * 3
        assert FacteurInfluence.objects.count() == 1

    def test_un_enjeu_etranger_au_facteur_est_refuse(self, client):
        arbre = Arbre()
        assert self._creer(client, arbre, enjeu_ids=[arbre.d.pk]).status_code == 400
        assert Pression.objects.count() == 2


class TestLierLeFacteurAUnEnjeu:
    def _lier(self, client, arbre, enjeu, **extra):
        return client.post(
            f'/api/plans/facteurs-influence/{arbre.facteur.pk}/link/',
            {'enjeu_id': enjeu.pk, **extra}, format='json')

    def test_avec_une_partie_des_pressions(self, client):
        arbre = Arbre()
        reponse = self._lier(client, arbre, arbre.d, pression_ids=[arbre.p2.pk])
        assert reponse.status_code == 200, reponse.content[:300]
        assert arbre.sous(arbre.d) == ['P2']
        assert arbre.sous(arbre.a) == ['P1', 'P2']
        assert Pression.objects.count() == 2

    def test_avec_toutes_les_pressions_c_est_la_meme_ligne(self, client):
        arbre = Arbre()
        assert self._lier(client, arbre, arbre.d).status_code == 200
        assert arbre.sous(arbre.d) == ['P1', 'P2']
        assert FacteurInfluence.objects.count() == 1

    def test_un_enjeu_qui_a_deja_ce_facteur_est_refuse(self, client):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        # C porte déjà le facteur (autre ligne du même groupe).
        assert self._lier(client, arbre, arbre.c).status_code == 400


class TestModifierLeFacteur:
    def test_le_meme_facteur_est_modifie_sous_tous_ses_enjeux(self, client):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        reponse = client.patch(
            f'/api/plans/facteurs-influence/{arbre.variante(arbre.c).pk}/',
            {'libelle': 'Pâturage', 'description': 'Ovins'}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        assert set(FacteurInfluence.objects.values_list('libelle', 'description')) == {
            ('Pâturage', 'Ovins')}

    def test_dupliquer_pour_un_enjeu_laisse_les_autres_inchanges(self, client):
        arbre = Arbre()
        reponse = client.post(
            f'/api/plans/facteurs-influence/{arbre.facteur.pk}/detacher/',
            {'enjeu_id': arbre.c.pk, 'libelle': 'Pâturage ovin'}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        propre = FacteurInfluence.objects.get(enjeux=arbre.c)
        assert propre.pk == reponse.json()['id_facteur_influence']
        assert propre.libelle == 'Pâturage ovin'
        assert propre.description == 'Estive'
        assert propre.groupe != arbre.groupe
        # Les pressions restent les mêmes, liées sous le facteur dupliqué.
        assert [p.pk for p in pressions_du_facteur(propre)] == [arbre.p1.pk, arbre.p2.pk]
        assert Pression.objects.count() == 2
        # Sous A et B : l'ancien intitulé.
        assert FacteurInfluence.objects.get(enjeux=arbre.a).libelle == 'Pastoralisme'
        assert FacteurInfluence.objects.get(enjeux=arbre.b).libelle == 'Pastoralisme'

    def test_dupliquer_une_ligne_deja_propre_a_l_enjeu_ne_la_copie_pas(self, client):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a, arbre.b])
        ligne_c = arbre.variante(arbre.c)
        reponse = client.post(
            f'/api/plans/facteurs-influence/{ligne_c.pk}/detacher/',
            {'enjeu_id': arbre.c.pk, 'libelle': 'Autre'}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]
        assert reponse.json()['id_facteur_influence'] == ligne_c.pk
        assert FacteurInfluence.objects.count() == 2
        ligne_c.refresh_from_db()
        assert ligne_c.libelle == 'Autre'
        assert ligne_c.groupe != arbre.groupe

    def test_dupliquer_refuse_un_enjeu_qui_ne_porte_pas_le_facteur(self, client):
        arbre = Arbre()
        reponse = client.post(
            f'/api/plans/facteurs-influence/{arbre.facteur.pk}/detacher/',
            {'enjeu_id': arbre.d.pk, 'libelle': 'Autre'}, format='json')
        assert reponse.status_code == 400


class TestSupprimerLeFacteur:
    def test_sous_tous_ses_enjeux(self, client):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        reponse = client.delete(f'/api/plans/facteurs-influence/{arbre.facteur.pk}/?variantes=1')
        assert reponse.status_code == 204, reponse.content[:300]
        assert not FacteurInfluence.objects.exists()
        assert not Pression.objects.exists()

    def test_partout_est_refuse_si_du_suivi_part_avec_et_rien_ne_bouge(self, client):
        """La garde du suivi (#829) vaut pour la suppression sous tous les
        enjeux ; refusée, elle laisse la répartition telle qu'elle était."""
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        ra = ResultatAttenduFactory(id_oo=arbre.oo)
        MesureFactory(id_metrique=MetriqueFactory(
            id_indicateur=IndicateurFactory(id_ne=None, id_resultat_attendu=ra)))
        ligne_b = arbre.variante(arbre.b)

        reponse = client.delete(f'/api/plans/facteurs-influence/{ligne_b.pk}/?variantes=1')

        assert reponse.status_code == 409, reponse.content[:300]
        assert reponse.json()['code'] == 'porte_du_suivi'
        assert arbre.sous(arbre.a) == ['P1', 'P2']
        assert arbre.sous(arbre.b) == ['P2']
        assert arbre.sous(arbre.c) == ['P2']

        confirme = client.delete(
            f'/api/plans/facteurs-influence/{ligne_b.pk}/?variantes=1&effacer_suivi=1')
        assert confirme.status_code == 204, confirme.content[:300]
        assert not FacteurInfluence.objects.filter(groupe=arbre.groupe).exists()

    def test_une_seule_ligne_laisse_les_pressions_communes(self, client):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        ligne_a = arbre.variante(arbre.a)
        assert client.delete(f'/api/plans/facteurs-influence/{ligne_a.pk}/').status_code == 204
        assert arbre.sous(arbre.a) is None
        assert arbre.sous(arbre.b) == ['P2']
        # P2 reste (elle est aussi sous B et C) ; P1 n'était que sous A.
        assert list(Pression.objects.values_list('libelle', flat=True)) == ['P2']


class TestCopies:
    def test_la_copie_d_un_facteur_est_un_autre_facteur(self, client):
        arbre = Arbre()
        reponse = client.post(
            f'/api/plans/facteurs-influence/{arbre.facteur.pk}/copy/',
            {'enjeu_id': arbre.d.pk}, format='json')
        assert reponse.status_code == 201, reponse.content[:300]
        copie = FacteurInfluence.objects.get(pk=reponse.json()['id_facteur_influence'])
        assert copie.groupe != arbre.groupe

    def test_une_nouvelle_version_garde_la_repartition_sans_lier_les_deux_plans(self, client, admin):
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        groupes_source = set(FacteurInfluence.objects.values_list('groupe', flat=True))
        assert len(groupes_source) == 1

        copie = PlanDuplicationService.duplicate_plan(arbre.plan, admin)
        facteurs = FacteurInfluence.objects.filter(enjeux__id_pg=copie).distinct()
        assert facteurs.count() == 2
        groupes_copie = {f.groupe for f in facteurs}
        assert len(groupes_copie) == 1
        assert not groupes_copie & groupes_source
        par_enjeu = {
            e.libelle: sorted(p.libelle for p in pressions_du_facteur(f))
            for f in facteurs for e in f.enjeux.all()}
        assert par_enjeu == {'A': ['P1', 'P2'], 'B': ['P2'], 'C': ['P2']}


class TestUneSeuleLigneParEnjeu:
    def test_un_enjeu_ne_recoit_pas_deux_lignes_du_meme_facteur(self, client):
        """Une liaison écrite hors de l'API (jeu d'essai, script) ne peut pas
        afficher deux fois le facteur sous un enjeu."""
        from django.core.exceptions import ValidationError

        from apps.plans.models_enjeux import CorFacteurEnjeu

        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        ligne_a = arbre.variante(arbre.a)
        with pytest.raises(ValidationError):
            CorFacteurEnjeu.objects.create(id_facteur_influence=ligne_a, id_enjeu=arbre.c)
        assert FacteurInfluence.objects.filter(groupe=arbre.groupe, enjeux=arbre.c).count() == 1


class TestAvecLesAutresLiaisons:
    def test_une_pression_liee_a_un_autre_facteur_peut_quitter_tous_les_enjeux_de_celui_ci(self, client):
        """#932 — liée à un autre facteur, la pression y reste : aucun enjeu coché
        pour ce facteur-ci ne la supprime pas."""
        arbre = Arbre()
        autre = FacteurInfluenceFactory(id_enjeu=arbre.d, libelle='Tourisme')
        reponse = client.post(
            f'/api/plans/pressions/{arbre.p1.pk}/link/', {'facteur_id': autre.pk}, format='json')
        assert reponse.status_code == 200, reponse.content[:300]

        assert _repartir(client, arbre.p1, arbre.facteur, []).status_code == 200
        assert [arbre.sous(e) for e in (arbre.a, arbre.b, arbre.c)] == [['P2']] * 3
        assert [p.pk for p in pressions_du_facteur(autre)] == [arbre.p1.pk]
        assert FacteurInfluence.objects.filter(groupe=arbre.groupe).count() == 1

    def test_le_facteur_duplique_ne_suit_plus_les_modifications(self, client):
        arbre = Arbre()
        client.post(f'/api/plans/facteurs-influence/{arbre.facteur.pk}/detacher/',
                    {'enjeu_id': arbre.c.pk, 'libelle': 'Pâturage ovin'}, format='json')
        client.patch(f'/api/plans/facteurs-influence/{arbre.facteur.pk}/',
                     {'libelle': 'Pastoralisme bovin'}, format='json')
        assert FacteurInfluence.objects.get(enjeux=arbre.c).libelle == 'Pâturage ovin'
        assert FacteurInfluence.objects.get(enjeux=arbre.a).libelle == 'Pastoralisme bovin'


class TestExportArborescence:
    def _pressions(self, plan):
        import io

        from openpyxl import load_workbook

        from apps.plans.services_export_arbo import build_presentation_workbook

        wb = load_workbook(io.BytesIO(build_presentation_workbook(plan)))
        return {
            ws.title: sorted({str(c.value) for row in ws.iter_rows() for c in row
                              if c.value and str(c.value).startswith(('P1', 'P2'))})
            for ws in wb.worksheets}

    def test_chaque_enjeu_montre_ses_seules_pressions_sans_mention_de_lien(self, client):
        """Une pression commune à deux enjeux du même facteur n'est pas un
        « élément lié » : à l'écran non plus."""
        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        par_feuille = self._pressions(arbre.plan)
        feuilles = [v for v in par_feuille.values() if v]
        assert sorted(feuilles) == [['P1', 'P2'], ['P2'], ['P2']], par_feuille

    def test_la_mention_reste_pour_une_pression_liee_a_un_autre_facteur(self, client):
        arbre = Arbre()
        autre = FacteurInfluenceFactory(enjeux=[arbre.d], libelle='Tourisme')
        reponse = client.post(
            f'/api/plans/pressions/{arbre.p1.pk}/link/', {'facteur_id': autre.pk}, format='json')
        assert reponse.status_code in (200, 201), reponse.content[:300]
        valeurs = {v for feuille in self._pressions(arbre.plan).values() for v in feuille}
        assert 'P1 (élément lié)' in valeurs and 'P2' in valeurs, valeurs


class TestHorsDeLArborescence:
    def test_la_fiche_publique_montre_les_pressions_de_chaque_enjeu(self, client):
        from apps.search.fiche import construire_fiche

        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        fiche = construire_fiche(arbre.plan)
        par_enjeu = {
            enjeu.libelle: [sorted(p.libelle for p in f.pressions_pub) for f in enjeu.facteurs_pub]
            for enjeu in fiche.enjeux_pub}
        assert par_enjeu['A'] == [['P1', 'P2']]
        assert par_enjeu['B'] == [['P2']]
        assert par_enjeu['C'] == [['P2']]

    def test_la_recherche_ne_montre_le_facteur_qu_une_fois(self, client):
        from apps.search.indexing import construire_documents
        from apps.search.models import ContenuIndexe

        arbre = Arbre()
        _repartir(client, arbre.p1, arbre.facteur, [arbre.a])
        facteurs = [d for d in construire_documents(arbre.plan)
                    if d.type_contenu == ContenuIndexe.TYPE_FACTEUR]
        assert [d.titre for d in facteurs] == ['Pastoralisme']
