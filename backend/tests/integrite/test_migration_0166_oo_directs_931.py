"""#931 — Migration plans.0166 : les versions créées avant le correctif
reçoivent les objectifs opérationnels rattachés directement à un FCR que la
copie perdait (brouillons), ou sont signalées à leurs référents (validées).
Exécutée dans son état historique (outils : ``historique.py``)."""
import importlib
from datetime import date
from decimal import Decimal

import pytest

from tests.integrite.historique import auteur, migrer, revenir_au_dernier_etat

AVANT = ('plans', '0165_referentiel_enchainement')
APRES = ('plans', '0166_completer_oo_directs_versions')
FCR, OO_DIRECT = 'Connaissance des espèces', "Compléter l'inventaire des espèces"


def _base(apps):
    m = lambda nom: apps.get_model('plans', nom)  # noqa: E731
    qui = auteur(apps)
    a = {'id_utilisateur_ajout': qui}
    annee = date.today().year
    plans = {}
    Nomenclature, TypeNomenclature = apps.get_model('core', 'Nomenclature'), apps.get_model('core', 'TypeNomenclature')
    type_cat, _ = TypeNomenclature.objects.get_or_create(mnemonique='CAT_HISTORIQUE', defaults={'label': 'Catégorie'})
    categorie, _ = Nomenclature.objects.get_or_create(id_type=type_cat, cd_nomenclature='CO',
                                                      defaults={'label': 'Connaissance'})

    def plan(cle, statut, parent=None):
        p = m('PlanGestion').objects.create(
            nom=f'Réserve {cle}', statut=statut, rang=1, version=len(plans) + 1, plan_parent=parent,
            annee_debut=annee - 2, annee_fin=annee + 3, slug=f'reserve-931-{cle}', **a)
        referent = apps.get_model('users', 'Role').objects.create(email=f'referent.{cle}@test.fr')
        p.referents.add(referent)
        plans[cle] = p
        return p

    def fcr(p, libelle=FCR):
        return m('Enjeu').objects.create(id_pg=p, libelle=libelle, id_categorie=categorie,
                                           slug=f'fcr-{p.pk}-{len(libelle)}', **a)

    # v1 validée : FCR avec un OO direct, tout son sous-arbre et une action programmée.
    v1 = plan('v1', 'valide')
    fcr_v1 = fcr(v1)
    oo = m('ObjectifOperationnel').objects.create(id_enjeu=fcr_v1, libelle=OO_DIRECT, ordre=3, **a)
    ra = m('ResultatAttendu').objects.create(id_oo=oo, libelle='Inventaire à jour', **a)
    ind = m('Indicateur').objects.create(id_resultat_attendu=ra, nom_indicateur='Espèces inventoriées', **a)
    met = m('Metrique').objects.create(id_indicateur=ind, nom_metrique="Nombre d'espèces", **a)
    m('MetriqueScoreBlock').objects.create(id_metrique=met, position=1, intitule='Bloc')
    action = m('Operation').objects.create(code_operation='CS-01', libelle='Inventaire', annee_min=annee,
                                           annee_max=annee + 1, **a)
    action.metriques.add(met)
    m('OperationAnnee').objects.create(id_operation=action, annee=annee, budget=Decimal('1000.00'))
    m('OperationAnnee').objects.create(id_operation=action, annee=None, budget=Decimal('2500.00'))
    poste_v1 = m('Poste').objects.create(id_pg=v1, nom_local='Garde', cout_jour=Decimal('250.00'))
    oa = m('OperationAnnee').objects.get(id_operation=action, annee=annee)
    m('OperationAnneeRH').objects.create(id_operation_annee=oa, id_poste=poste_v1, jours=Decimal('4'))
    financeur_v1 = m('Financeur').objects.create(id_pg=v1, nom='Agence de l’eau', categorie_libre='Public')
    m('FinanceOperation').objects.create(id_operation=action, id_financeur=financeur_v1,
                                         montant=Decimal('900.00'), libelle='Agence de l’eau')

    # v2 brouillon, copie d'avant le correctif : le FCR, son poste, sans l'OO.
    v2 = plan('v2', 'draft', parent=v1)
    fcr_v2 = fcr(v2)
    poste_v2 = m('Poste').objects.create(id_pg=v2, nom_local='Garde', cout_jour=Decimal('250.00'), origine=poste_v1)
    # … et un OO recopié par sa pression, resté rattaché au FCR de la v1.
    prairies = m('Enjeu').objects.create(id_pg=v2, libelle='Prairies', id_categorie=categorie,
                                       slug='prairies-v2', **a)
    facteur = m('FacteurInfluence').objects.create(libelle='Piétinement', **a)
    m('CorFacteurEnjeu').objects.create(id_facteur_influence=facteur, id_enjeu=prairies)
    pression = m('Pression').objects.create(id_facteur_influence=facteur, libelle='Fréquentation', **a)
    croise = m('ObjectifOperationnel').objects.create(id_enjeu=fcr_v1, libelle='Canaliser le public', **a)
    croise.pressions.add(pression)

    # v3 modifiée, même oubli : signalée, pas modifiée.
    v3 = plan('v3', 'modifie', parent=v1)
    fcr(v3)
    # v4 brouillon qui a déjà l'OO (ressaisi, casse différente) : rien à faire.
    v4 = plan('v4', 'draft', parent=v1)
    m('ObjectifOperationnel').objects.create(id_enjeu=fcr(v4), libelle=OO_DIRECT.upper(), **a)
    # v5 brouillon qui n'est pas une copie (aucun FCR de même libellé) : ignoré.
    v5 = plan('v5', 'draft', parent=v1)
    fcr(v5, 'Autre enjeu')

    return {**{k: p.pk for k, p in plans.items()}, 'fcr_v1': fcr_v1.pk, 'fcr_v2': fcr_v2.pk,
            'oo': oo.pk, 'ind': ind.pk, 'met': met.pk, 'action': action.pk, 'poste_v2': poste_v2.pk,
            'croise': croise.pk, 'annee': annee}


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_0166_complete_les_brouillons_et_signale_les_versions_validees():
    try:
        ids = _base(migrer(AVANT))
        apps = migrer(APRES)
        m = lambda nom: apps.get_model('plans', nom)  # noqa: E731
        OO, Operation = m('ObjectifOperationnel'), m('Operation')
        Notification = apps.get_model('notifications', 'Notification')

        # v2 : l'OO est recopié sous son FCR, avec tout son sous-arbre.
        oo_v2 = OO.objects.get(id_enjeu_id=ids['fcr_v2'], libelle=OO_DIRECT)
        assert oo_v2.pk != ids['oo'] and oo_v2.ordre == 3
        ind_v2 = m('Indicateur').objects.get(id_resultat_attendu__id_oo=oo_v2)
        assert ind_v2.origine_id == ids['ind']
        met_v2 = m('Metrique').objects.get(id_indicateur=ind_v2)
        assert met_v2.origine_id == ids['met']
        assert m('MetriqueScoreBlock').objects.filter(id_metrique=met_v2).count() == 1

        # … et son action : programmation (ligne globale comprise), RH sur le
        # poste de la v2, financement sur le financeur de la v2.
        action_v2 = Operation.objects.get(origine_id=ids['action'])
        assert list(action_v2.metriques.values_list('pk', flat=True)) == [met_v2.pk]
        annees = m('OperationAnnee').objects.filter(id_operation=action_v2)
        assert sorted(annees.values_list('budget', flat=True)) == [Decimal('1000.00'), Decimal('2500.00')]
        assert annees.filter(annee__isnull=True).count() == 1
        assert m('OperationAnneeRH').objects.get(id_operation_annee__id_operation=action_v2).id_poste_id == ids['poste_v2']
        fin = m('FinanceOperation').objects.get(id_operation=action_v2)
        assert fin.id_financeur.id_pg_id == ids['v2'] and fin.montant == Decimal('900.00')

        # L'OO recopié par sa pression est reposé sur le FCR de sa version.
        assert OO.objects.get(pk=ids['croise']).id_enjeu_id == ids['fcr_v2']

        # v1 intacte ; v3 (modifiée) signalée sans être modifiée ; v4, v5 intactes.
        assert OO.objects.filter(id_enjeu_id=ids['fcr_v1']).count() == 1
        assert Operation.objects.filter(origine_id=ids['action']).count() == 1
        assert not OO.objects.filter(id_enjeu__id_pg_id=ids['v3']).exists()
        assert OO.objects.filter(id_enjeu__id_pg_id=ids['v4']).count() == 1
        assert not OO.objects.filter(id_enjeu__id_pg_id=ids['v5']).exists()

        notes = {n.related_plan_id: n for n in Notification.objects.filter(notification_type='info')}
        assert set(notes) == {ids['v2'], ids['v3']}
        assert notes[ids['v2']].title.startswith('Objectifs opérationnels repris')
        assert notes[ids['v2']].recipient.email == 'referent.v2@test.fr'
        assert OO_DIRECT in notes[ids['v2']].message and '1 action(s)' in notes[ids['v2']].message
        assert notes[ids['v3']].title.startswith('Objectifs opérationnels absents')
        assert notes[ids['v3']].action_url == '/plans/reserve-931-v3/tableau-d-arborescence'

        # Rejouée : plus rien à faire.
        module = importlib.import_module('apps.plans.migrations.0166_completer_oo_directs_versions')
        bilan = module.Reparation(apps).appliquer()
        assert bilan['completees'] == {} and bilan['rattachements'] == 0
        assert OO.objects.filter(id_enjeu_id=ids['fcr_v2'], libelle=OO_DIRECT).count() == 1
    finally:
        revenir_au_dernier_etat()
