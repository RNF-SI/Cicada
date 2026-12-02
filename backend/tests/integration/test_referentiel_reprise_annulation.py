"""
#920 — annuler un passage du référentiel des types d'action, puis le réappliquer.

- À l'annulation, les référents sont prévenus (une notification dans
  l'application par destinataire) ; seules les notifications **de ce passage**
  sont retirées.
- À la réapplication vers la même version, le choix fait par un référent est
  repris (statut « actualisé », auteur et date d'origine) si personne n'a
  touché à l'action depuis l'annulation et si le type choisi existe encore ;
  sinon l'action suit la table, et sa note dit pourquoi.
"""
import pytest

from apps.notifications.models import Notification
from apps.plans import referentiel_actions as ref
from apps.plans.models_referentiel import PassageReferentielObjet
from tests.integration.test_referentiel_types_action import (  # noqa: F401 (fixtures)
    _appliquer, _type, plans, referentiel,
)

pytestmark = pytest.mark.django_db


def _annuler(referentiel):
    return ref.annuler(ref.charger_version(referentiel['nom']))


def _choisir(op, code, user, **kw):
    op.refresh_from_db()
    return ref.actualiser_type(op, _type(code), user, type_attendu_id=op.id_type_action_id, **kw)


def _entree(op):
    return (PassageReferentielObjet.objects.filter(operation=op)
            .select_related('passage', 'actualise_par').order_by('-pk').first())


@pytest.fixture
def choix_puis_annulation(referentiel, plans):
    """Bob choisit CS.1.1 pour l'action « à arbitrer » de p1, puis le passage
    est annulé."""
    _appliquer(referentiel, envoyer_email=False)
    choix = _choisir(plans['op_arb'], 'CS.1.1', plans['bob'])
    _annuler(referentiel)
    plans['op_arb'].refresh_from_db()
    assert plans['op_arb'].id_type_action == referentiel['cs8']
    return choix


class TestReprise:
    def test_le_choix_est_repris_avec_son_auteur_et_sa_date(self, referentiel, plans,
                                                            choix_puis_annulation):
        _appliquer(referentiel, envoyer_email=False)
        op = plans['op_arb']
        op.refresh_from_db()
        assert op.id_type_action == _type('CS.1.1')
        entree = _entree(op)
        assert entree.statut == PassageReferentielObjet.STATUT_ACTUALISE
        assert entree.actualise_par == plans['bob']
        assert entree.actualise_le == choix_puis_annulation.actualise_le
        assert entree.type_choisi == _type('CS.1.1')
        assert entree.precedent_id == choix_puis_annulation.pk
        assert entree.note.startswith('Repris du passage annulé du ')
        assert '(choix de ' in entree.note
        # Le suivi suit le type de l'action, comme lors du choix.
        plans['suivi'].refresh_from_db()
        assert plans['suivi'].id_type_action == _type('CS.1.1')

    def test_les_autres_actions_suivent_la_table(self, referentiel, plans, choix_puis_annulation):
        _appliquer(referentiel, envoyer_email=False)
        assert _entree(plans['op_arb2']).statut == PassageReferentielObjet.STATUT_A_ACTUALISER
        assert _entree(plans['op_sure']).statut == PassageReferentielObjet.STATUT_APPLIQUE

    def test_une_action_modifiee_depuis_n_est_pas_reprise(self, referentiel, plans,
                                                         choix_puis_annulation):
        op = plans['op_arb']
        op.id_type_action = referentiel['ei3']
        op.save(update_fields=['id_type_action'])
        _appliquer(referentiel, envoyer_email=False)
        entree = _entree(op)
        assert entree.statut == PassageReferentielObjet.STATUT_A_ACTUALISER
        assert entree.precedent_id is None
        assert "n'a pas pu être repris : l'action a été modifiée depuis" in entree.note
        assert '(CS.1.1)' in entree.note

    def test_un_type_qui_n_existe_plus_n_est_pas_repris(self, referentiel, plans,
                                                       choix_puis_annulation):
        # Le type choisi n'est pas un type de la version réappliquée.
        PassageReferentielObjet.objects.filter(pk=choix_puis_annulation.pk).update(
            type_choisi=referentiel['ms7'])
        _appliquer(referentiel, envoyer_email=False)
        entree = _entree(plans['op_arb'])
        assert entree.statut == PassageReferentielObjet.STATUT_A_ACTUALISER
        assert "ce type n'existe plus" in entree.note
        plans['op_arb'].refresh_from_db()
        assert plans['op_arb'].id_type_action == referentiel['cs8']

    def test_une_action_devenue_cs_garde_son_suivi(self, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        op = plans['op_ei']
        _choisir(op, 'CS.1', plans['alice'], suivi={'id_suivi': plans['suivi'].pk})
        _annuler(referentiel)
        op.refresh_from_db()
        assert op.id_suivi_id == plans['suivi'].pk
        _appliquer(referentiel, envoyer_email=False)
        op.refresh_from_db()
        assert op.id_type_action == _type('CS.1') and op.id_suivi_id == plans['suivi'].pk
        assert _entree(op).statut == PassageReferentielObjet.STATUT_ACTUALISE

    def test_suivi_supprime_entre_temps_l_action_redevient_a_actualiser(self, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        op = plans['op_ei']
        _choisir(op, 'CS.1', plans['alice'], suivi={'id_suivi': plans['suivi'].pk})
        _annuler(referentiel)
        op.refresh_from_db()
        op.id_suivi = None
        op.save(update_fields=['id_suivi'])
        _appliquer(referentiel, envoyer_email=False)
        op.refresh_from_db()
        assert op.id_type_action == referentiel['ei3']
        entree = _entree(op)
        assert entree.statut == PassageReferentielObjet.STATUT_A_ACTUALISER
        assert 'suivi' in entree.note

    def test_la_simulation_compte_les_choix_repris(self, referentiel, plans, choix_puis_annulation):
        rapport = ref.simuler(ref.charger_version(referentiel['nom']))
        assert rapport['choix_repris'] == 1 and rapport['choix_non_repris'] == 0
        op = plans['op_arb']
        op.id_type_action = referentiel['ei3']
        op.save(update_fields=['id_type_action'])
        rapport = ref.simuler(ref.charger_version(referentiel['nom']))
        assert rapport['choix_repris'] == 0 and rapport['choix_non_repris'] == 1

    def test_la_notification_de_reapplication_compte_les_choix_repris(
            self, referentiel, plans, choix_puis_annulation):
        _appliquer(referentiel, envoyer_email=False)
        notif = Notification.objects.get(notification_type='referentiel_actions',
                                         recipient=plans['bob'])
        assert '1 choix fait(s) avant l\'annulation' in notif.message

    def test_la_liste_signale_le_choix_repris(self, api_client, referentiel, plans,
                                              choix_puis_annulation):
        _appliquer(referentiel, envoyer_email=False)
        api_client.force_authenticate(user=plans['bob'])
        r = api_client.get('/api/plans/referentiel-actions/a-actualiser/')
        item, = r.data['plans'][0]['actualisees']
        assert item['repris'] is True and item['note'].startswith('Repris du passage annulé')

    def test_annuler_la_reapplication_puis_reappliquer(self, referentiel, plans,
                                                       choix_puis_annulation):
        """Le choix repris reste un choix : une deuxième annulation le garde."""
        _appliquer(referentiel, envoyer_email=False)
        _annuler(referentiel)
        _appliquer(referentiel, envoyer_email=False)
        entree = _entree(plans['op_arb'])
        assert entree.statut == PassageReferentielObjet.STATUT_ACTUALISE
        assert entree.actualise_par == plans['bob']


class TestNotificationsDeLAnnulation:
    def test_chaque_destinataire_est_prevenu(self, referentiel, plans, choix_puis_annulation):
        notifs = Notification.objects.filter(notification_type='referentiel_annule')
        assert set(notifs.values_list('recipient', flat=True)) == {plans['alice'].pk, plans['bob'].pk}
        bob = notifs.get(recipient=plans['bob'])
        assert 'a été annulé' in bob.message
        assert 'Les choix faits dans vos plans (1) sont conservés' in bob.message
        assert 'sauf pour les actions modifiées entre-temps' in bob.message
        assert not bob.email_sent

    def test_sans_choix_plus_rien_a_actualiser(self, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        _annuler(referentiel)
        bob = Notification.objects.get(notification_type='referentiel_annule', recipient=plans['bob'])
        assert "vous n'avez plus rien à actualiser pour l'instant" in bob.message

    def test_seules_les_notifications_du_passage_sont_retirees(self, referentiel, plans):
        _appliquer(referentiel, envoyer_email=False)
        autre = Notification.objects.create(
            recipient=plans['alice'], notification_type='referentiel_actions',
            title="Types de pression (PressRef) : éléments à actualiser", message='…',
            reference='passage-referentiel:999999')
        _annuler(referentiel)
        assert Notification.objects.filter(pk=autre.pk).exists()
        assert not Notification.objects.filter(
            notification_type__in=('referentiel_actions', 'referentiel_actions_suivi'),
        ).exclude(pk=autre.pk).exists()

    def test_les_notifications_d_avant_la_mise_a_jour_sont_retirees(self, referentiel, plans):
        """Une notification créée avant #920 n'a pas de référence : elle est
        retirée d'après sa date et son titre, comme avant."""
        passage = _appliquer(referentiel, envoyer_email=False)
        Notification.objects.filter(notification_type='referentiel_actions').update(reference='')
        _annuler(referentiel)
        assert not Notification.objects.filter(
            notification_type='referentiel_actions', created_at__gte=passage.date_application,
        ).exists()
