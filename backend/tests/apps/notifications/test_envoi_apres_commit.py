"""#831 — E-mails de notification : mis en file après le commit, relancés sur
plusieurs heures, jamais bloqués par un serveur SMTP muet.

Le développement et les tests tournent en `CELERY_TASK_ALWAYS_EAGER` : ces
tests n'exécutent donc jamais la tâche. Ils observent la mise en file
(`.delay`) et la retiennent jusqu'au commit (`django_capture_on_commit_callbacks`),
comme le ferait un vrai worker.
"""
from unittest.mock import patch

import pytest
from celery.exceptions import Retry
from django.conf import settings
from django.db import transaction

from apps.notifications import tasks
from apps.notifications.services import NotificationService
from tests.factories.users import RoleFactory

pytestmark = [pytest.mark.django_db, pytest.mark.unit]


def _notifier(user):
    return NotificationService.create_notification(
        recipient=user, notification_type='info', title='Titre', message='Message',
        send_email=True)


class TestMiseEnFileApresCommit:
    def test_rien_ne_part_avant_le_commit(self, django_capture_on_commit_callbacks):
        user = RoleFactory(email='destinataire@test.fr')
        with patch.object(tasks.send_notification_email, 'delay') as delay:
            with django_capture_on_commit_callbacks(execute=False) as rappels:
                notification = _notifier(user)
                # La ligne n'est pas encore visible d'un worker : rien en file.
                delay.assert_not_called()
            for rappel in rappels:
                rappel()
        delay.assert_called_once_with(notification.id)

    def test_transaction_annulee_rien_ne_part(self, django_capture_on_commit_callbacks):
        user = RoleFactory(email='destinataire@test.fr')
        with patch.object(tasks.send_notification_email, 'delay') as delay:
            with django_capture_on_commit_callbacks(execute=True):
                try:
                    with transaction.atomic():
                        _notifier(user)
                        raise RuntimeError('annulée')
                except RuntimeError:
                    pass
        delay.assert_not_called()

    def test_sans_email_rien_en_file(self, django_capture_on_commit_callbacks):
        user = RoleFactory(email='destinataire@test.fr')
        with patch.object(tasks.send_notification_email, 'delay') as delay:
            with django_capture_on_commit_callbacks(execute=True):
                NotificationService.create_notification(
                    recipient=user, notification_type='info', title='T', message='M')
        delay.assert_not_called()

    def test_file_indisponible_ne_fait_pas_echouer(self, django_capture_on_commit_callbacks):
        """Celery injoignable : la requête aboutit, l'échec est consigné."""
        user = RoleFactory(email='destinataire@test.fr')
        with patch.object(tasks.send_notification_email, 'delay', side_effect=OSError('broker')):
            with django_capture_on_commit_callbacks(execute=True):
                notification = _notifier(user)
        assert notification.pk is not None


class TestRelances:
    def test_notification_pas_encore_lisible_relancee(self):
        """Ligne introuvable (transaction pas encore validée ailleurs) : la tâche
        se relance au lieu d'abandonner l'e-mail."""
        with patch.object(tasks.send_notification_email, 'retry', side_effect=Retry()) as retry:
            with pytest.raises(Retry):
                tasks.send_notification_email(999999)
        retry.assert_called_once()
        assert retry.call_args.kwargs['countdown'] > 0

    def test_une_panne_smtp_d_une_heure_ne_perd_rien(self):
        """Relances étalées sur plusieurs heures, chaque délai sous la
        visibilité du broker Redis (1 h) — sinon la tâche serait rejouée deux fois."""
        delais = [tasks.delai_relance_email(n) for n in range(tasks.RELANCES_EMAIL)]
        assert sum(delais) > 3 * 3600
        assert max(delais) <= tasks.DELAI_RELANCE_EMAIL_PLAFOND < 3600
        assert delais == sorted(delais)
        for tache in (tasks.send_notification_email, tasks.send_registration_pending_email,
                      tasks.send_registration_approved_email,
                      tasks.send_registration_rejected_email, tasks.send_password_reset_email):
            assert tache.max_retries == tasks.RELANCES_EMAIL, tache.name
            assert tache.soft_time_limit and tache.soft_time_limit <= 300, tache.name

    @patch('apps.notifications.tasks.render_to_string', return_value='<p>x</p>')
    @patch('apps.notifications.tasks.send_mail', side_effect=OSError('SMTP'))
    def test_echec_smtp_relance_avec_le_delai_de_la_tentative(self, _send, _render):
        from tests.factories.notifications import NotificationFactory
        notification = NotificationFactory(recipient=RoleFactory(email='a@test.fr'))
        with patch.object(tasks.send_notification_email, 'retry', side_effect=Retry()) as retry:
            with pytest.raises(Retry):
                tasks.send_notification_email(notification.id)
        assert retry.call_args.kwargs['countdown'] == tasks.delai_relance_email(0)


def test_delai_smtp_pose():
    """Un serveur SMTP qui accepte la connexion puis se tait ne tient plus un
    processus du worker jusqu'à sa limite dure."""
    assert getattr(settings, 'EMAIL_TIMEOUT', None) == 15
