"""#851 — Redis ou base indisponibles : échouer vite, jamais bloquer une
requête 20 s à 2 minutes."""
import time

import pytest
from django.conf import settings


def test_broker_injoignable_la_mise_en_file_echoue_en_moins_de_5_s(monkeypatch):
    """Une vue qui notifie appelle `.delay()` : broker injoignable → échec
    rapide (les appels sont protégés), pas vingt essais à 1 s."""
    from celery import Celery
    monkeypatch.delenv('CELERY_BROKER_URL', raising=False)  # sinon prime sur la configuration
    app = Celery('essai-851')
    app.conf.update({nom[len('CELERY_'):].lower(): getattr(settings, nom) for nom in dir(settings)
                     if nom.startswith('CELERY_')})
    app.conf.update(broker_url='redis://10.255.255.1:6379/0',  # adresse qui ne répond pas (paquets perdus)
                    task_always_eager=False)

    @app.task(name='essai.851')
    def tache():
        pass

    # `.delay()` comme les vues, et non `send_task` : celui-ci ignore
    # `task_ignore_result` et ouvre le backend de résultats (vingt relances
    # quand il est injoignable — ce qu'une vue ne fait jamais).
    debut = time.monotonic()
    with pytest.raises(Exception):
        tache.delay()
    assert time.monotonic() - debut < 5


def test_les_resultats_des_taches_ne_sont_pas_stockes():
    assert settings.CELERY_TASK_IGNORE_RESULT is True


def test_base_principale_delai_de_connexion():
    assert 0 < int(settings.DATABASES['default']['OPTIONS']['connect_timeout']) <= 10


def test_base_usershub_delais_de_requete_et_keepalive(monkeypatch):
    from apps.authentication.providers import usershub_base
    recu = {}
    monkeypatch.setattr(usershub_base.psycopg, 'connect', lambda **kw: recu.update(kw))

    class R:
        db_host, db_port, db_name, db_user, db_password = 'h', 5432, 'n', 'u', 'p'
        db_sslmode, db_sslrootcert, timeout = 'prefer', '', 10
    usershub_base._connexion(R())
    assert 'statement_timeout=' in recu['options']
    assert recu['keepalives'] == 1 and recu['tcp_user_timeout'] > 0


@pytest.mark.django_db
def test_vues_systeme_heritees_sans_erreur_500(tmp_path, monkeypatch):
    from apps.system import views
    from tests.factories.users import SuperAdminFactory
    fichier = tmp_path / 'update_available.json'
    fichier.write_text('{pas du json')
    monkeypatch.setattr(views, 'FICHIER_MISE_A_JOUR', fichier)
    assert views.get_update_info()['update_available'] is False
    # Appel direct : `/admin/system/` est masqué par l'administration Django
    # montée avant lui sur `admin/` (voir le commentaire de l'issue).
    from django.test import RequestFactory
    requete = RequestFactory().post('/admin/system/trigger-update/', data='{pas du json',
                                    content_type='application/json')
    requete.user = SuperAdminFactory(is_staff=True, is_superuser=True)
    assert views.trigger_update(requete).status_code == 400
