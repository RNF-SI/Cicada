"""Une instance installée sans serveur mail n'essaie pas d'envoyer (#889).

Les réglages de production imposaient l'envoi SMTP, même sans `EMAIL_HOST` :
chaque e-mail partait dans la file Celery et échouait 8 fois sur 4 heures.
Sans serveur déclaré, rien ne part et une ligne de journal le dit, sans le
corps du message ; dès qu'un serveur est renseigné, l'envoi passe par SMTP,
quoi que dise la ligne `EMAIL_BACKEND` laissée par l'installateur.
"""
import importlib
import logging
import sys

import pytest
from django.core.mail import EmailMessage

from apps.notifications.backends import SansServeurMail

SMTP = 'django.core.mail.backends.smtp.EmailBackend'
CONSOLE = 'django.core.mail.backends.console.EmailBackend'
SANS_SERVEUR = 'apps.notifications.backends.SansServeurMail'


def _production(monkeypatch, **env):
    monkeypatch.setenv('SECRET_KEY', 'cle-de-test-uniquement')
    for nom in ('EMAIL_HOST', 'EMAIL_BACKEND'):
        monkeypatch.delenv(nom, raising=False)
    for nom, valeur in env.items():
        monkeypatch.setenv(nom, valeur)
    sys.modules.pop('config.settings.production', None)
    try:
        return importlib.import_module('config.settings.production')
    finally:
        sys.modules.pop('config.settings.production', None)


@pytest.mark.parametrize('env', [
    {},                                             # variable absente
    {'EMAIL_HOST': ''},                             # ce que transmet le compose du paquet
    {'EMAIL_HOST': '  '},
    {'EMAIL_HOST': '', 'EMAIL_BACKEND': CONSOLE},   # installation « sans serveur mail »
    {'EMAIL_HOST': '', 'EMAIL_BACKEND': SMTP},      # défaut du compose, sans serveur
])
def test_sans_serveur_mail_rien_n_est_envoye_en_smtp(monkeypatch, env):
    assert _production(monkeypatch, **env).EMAIL_BACKEND == SANS_SERVEUR


@pytest.mark.parametrize('env', [
    {'EMAIL_HOST': 'smtp.example.org'},
    {'EMAIL_HOST': 'smtp.example.org', 'EMAIL_BACKEND': SMTP},
    # Installée sans serveur mail, puis `EMAIL_HOST` renseigné à la main : la
    # ligne EMAIL_BACKEND de l'installateur est restée, l'envoi doit partir.
    {'EMAIL_HOST': 'smtp.example.org', 'EMAIL_BACKEND': CONSOLE},
])
def test_avec_un_serveur_mail_l_envoi_passe_par_smtp(monkeypatch, env):
    reglages = _production(monkeypatch, **env)
    assert reglages.EMAIL_BACKEND == SMTP
    assert reglages.EMAIL_HOST == 'smtp.example.org'


def test_sans_serveur_mail_une_ligne_de_journal_sans_le_corps(caplog):
    """L'envoi « réussit » (aucune relance), et le journal ne reçoit ni le
    lien du message ni l'adresse du destinataire."""
    message = EmailMessage(
        subject='Réinitialisation de votre mot de passe',
        body='Votre lien : https://cicada.example.org/reset/JETON-SECRET',
        to=['agnes@example.org'])
    with caplog.at_level(logging.INFO, logger='apps.notifications.backends'):
        assert SansServeurMail().send_messages([message]) == 1
    (ligne,) = [r.getMessage() for r in caplog.records]
    assert 'Réinitialisation de votre mot de passe' in ligne
    assert 'EMAIL_HOST' in ligne
    assert 'JETON-SECRET' not in ligne and 'agnes@example.org' not in ligne
