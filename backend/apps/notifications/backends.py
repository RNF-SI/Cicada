"""Envoi des e-mails d'une instance sans serveur mail (#889).

Sans ``EMAIL_HOST``, les réglages de production branchent ce backend à la place
de SMTP : rien ne part, la tâche n'échoue pas (donc aucune relance pendant
4 heures), et une ligne dit ce qui n'a pas été envoyé.

Le corps du message n'est jamais écrit : il porte des liens personnels
(réinitialisation du mot de passe), et les journaux se lisent depuis
*Administration › Logs serveur*.
"""
import logging

from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)


class SansServeurMail(BaseEmailBackend):
    """N'envoie rien : consigne l'objet et le nombre de destinataires."""

    def send_messages(self, email_messages):
        messages = list(email_messages or [])
        for message in messages:
            logger.warning(
                "E-mail non envoyé, aucun serveur mail n'est configuré (EMAIL_HOST) : "
                "« %s », %d destinataire(s)", message.subject, len(message.recipients()))
        return len(messages)
