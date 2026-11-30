"""#833 — Fichiers des documents (plan, enjeu) sur le disque.

- La duplication « avec les fichiers » copie chaque fichier : la copie se
  télécharge, avec le même contenu ; deux documents homonymes restent distincts.
- Supprimer un document, un enjeu ou un plan supprime ses fichiers, après le
  commit ; une transaction annulée n'en supprime aucun.
- Les fichiers orphelins (sans ligne) sont ramassés par une tâche périodique,
  après un délai de grâce.
"""
import os
import time

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction

from apps.plans.models import CorPgFichier
from apps.plans.models_enjeux import CorEnjeuFichier
from tests.factories.enjeux import EnjeuFactory
from tests.factories.plans import PlanGestionFactory
from tests.factories.users import SuperAdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def media(settings, tmp_path):
    """Médias dans un dossier temporaire (le stockage par défaut suit le
    changement de MEDIA_ROOT par le signal ``setting_changed``)."""
    settings.MEDIA_ROOT = str(tmp_path)
    return tmp_path


def _absolu(chemin):
    from django.conf import settings
    return chemin if os.path.isabs(chemin) else os.path.join(settings.MEDIA_ROOT, chemin)


def _document(plan, nom, contenu):
    fichier = CorPgFichier(plan_de_gestion=plan, nom_fichier=nom,
                           id_utilisateur_upload=SuperAdminFactory())
    fichier.handle_file_upload(SimpleUploadedFile(nom, contenu))
    return fichier


def _document_enjeu(enjeu, nom, contenu):
    fichier = CorEnjeuFichier(id_enjeu=enjeu, nom_fichier=nom)
    fichier.handle_file_upload(SimpleUploadedFile(nom, contenu))
    return fichier


class TestDuplicationAvecFichiers:

    def test_chaque_copie_a_son_fichier_au_meme_contenu_et_les_homonymes_restent_distincts(self, media):
        from apps.plans.services import PlanDuplicationService
        source = PlanGestionFactory(statut='valide')
        _document(source, 'rapport.pdf', b'premier')
        _document(source, 'rapport.pdf', b'second')    # homonyme
        _document(source, 'carte.png', b'image')

        copie = PlanDuplicationService.duplicate_plan(
            source, SuperAdminFactory(), copy_fichiers=True, copy_enjeux=False)

        copies = list(CorPgFichier.objects.filter(plan_de_gestion=copie).order_by('pk'))
        assert len(copies) == 3
        contenus = []
        for f in copies:
            assert f.chemin_fichier, f.nom_fichier
            assert not os.path.isabs(f.chemin_fichier)
            with open(_absolu(f.chemin_fichier), 'rb') as flux:
                contenus.append(flux.read())
        assert sorted(contenus) == sorted([b'premier', b'second', b'image'])
        assert len({f.chemin_fichier for f in copies}) == 3
        sources = set(CorPgFichier.objects.filter(plan_de_gestion=source)
                      .values_list('chemin_fichier', flat=True))
        assert not sources & {f.chemin_fichier for f in copies}

    def test_une_source_en_chemin_absolu_est_copiee(self, media):
        from apps.plans.services import PlanDuplicationService
        source = PlanGestionFactory(statut='valide')
        chemin = media / 'plans' / str(source.id_pg) / 'ancien.pdf'
        chemin.parent.mkdir(parents=True)
        chemin.write_bytes(b'ancien')
        CorPgFichier.objects.create(plan_de_gestion=source, nom_fichier='ancien.pdf',
                                    chemin_fichier=str(chemin), extension='.pdf',
                                    id_utilisateur_upload=SuperAdminFactory())

        copie = PlanDuplicationService.duplicate_plan(
            source, SuperAdminFactory(), copy_fichiers=True, copy_enjeux=False)

        f = CorPgFichier.objects.get(plan_de_gestion=copie)
        with open(_absolu(f.chemin_fichier), 'rb') as flux:
            assert flux.read() == b'ancien'

    def test_le_telechargement_de_la_copie_repond(self, media):
        from rest_framework.test import APIClient
        from apps.plans.services import PlanDuplicationService
        admin = SuperAdminFactory()
        source = PlanGestionFactory(statut='valide')
        _document(source, 'rapport.pdf', b'contenu')
        copie = PlanDuplicationService.duplicate_plan(source, admin, copy_fichiers=True, copy_enjeux=False)
        f = CorPgFichier.objects.get(plan_de_gestion=copie)
        client = APIClient()
        client.force_authenticate(admin)
        reponse = client.get(f'/api/plans/fichiers/{f.pk}/download/')
        assert reponse.status_code == 200, reponse.content[:200]
        assert b''.join(reponse.streaming_content) == b'contenu'


class TestSuppressionDesFichiers:

    def test_supprimer_un_document_supprime_son_fichier_apres_le_commit(
            self, media, django_capture_on_commit_callbacks):
        f = _document(PlanGestionFactory(), 'rapport.pdf', b'x')
        chemin = _absolu(f.chemin_fichier)
        with django_capture_on_commit_callbacks(execute=True):
            f.delete()
        assert not os.path.exists(chemin)

    def test_une_transaction_annulee_ne_supprime_aucun_fichier(
            self, media, django_capture_on_commit_callbacks):
        f = _document(PlanGestionFactory(), 'rapport.pdf', b'x')
        chemin = _absolu(f.chemin_fichier)
        with django_capture_on_commit_callbacks(execute=False) as rappels:
            try:
                with transaction.atomic():
                    CorPgFichier.objects.filter(pk=f.pk).delete()
                    raise RuntimeError('annulée')
            except RuntimeError:
                pass
        for rappel in rappels:
            rappel()
        assert os.path.exists(chemin)
        assert CorPgFichier.objects.filter(pk=f.pk).exists()

    def test_supprimer_un_plan_supprime_les_fichiers_de_ses_documents_et_enjeux(
            self, media, django_capture_on_commit_callbacks):
        plan = PlanGestionFactory(statut='draft')
        doc = _document(plan, 'rapport.pdf', b'x')
        doc_enjeu = _document_enjeu(EnjeuFactory(id_pg=plan), 'photo.jpg', b'y')
        chemins = [_absolu(doc.chemin_fichier), _absolu(doc_enjeu.chemin_fichier)]
        with django_capture_on_commit_callbacks(execute=True):
            plan.delete()
        assert not any(os.path.exists(c) for c in chemins)

    def test_un_fichier_encore_reference_par_une_autre_ligne_reste(
            self, media, django_capture_on_commit_callbacks):
        plan = PlanGestionFactory()
        f = _document(plan, 'rapport.pdf', b'x')
        jumeau = CorPgFichier.objects.create(plan_de_gestion=plan, nom_fichier='rapport.pdf',
                                             chemin_fichier=f.chemin_fichier,
                                             id_utilisateur_upload=SuperAdminFactory())
        with django_capture_on_commit_callbacks(execute=True):
            f.delete()
        assert os.path.exists(_absolu(jumeau.chemin_fichier))

    def test_un_chemin_hors_des_medias_n_est_jamais_supprime(
            self, media, tmp_path_factory, django_capture_on_commit_callbacks):
        dehors = tmp_path_factory.mktemp('dehors') / 'a-garder.txt'
        dehors.write_bytes(b'x')
        f = CorPgFichier.objects.create(plan_de_gestion=PlanGestionFactory(),
                                        nom_fichier='a.txt', chemin_fichier=str(dehors),
                                        id_utilisateur_upload=SuperAdminFactory())
        with django_capture_on_commit_callbacks(execute=True):
            f.delete()
        assert dehors.exists()


class TestRamassageDesOrphelins:

    def _vieux(self, chemin):
        il_y_a_deux_jours = time.time() - 2 * 86400
        os.utime(chemin, (il_y_a_deux_jours, il_y_a_deux_jours))

    def test_ramasse_les_orphelins_anciens_et_garde_le_reste(self, media):
        from apps.plans.fichiers_documents import ramasser_orphelins
        plan = PlanGestionFactory()
        garde = _document(plan, 'garde.pdf', b'x')
        self._vieux(_absolu(garde.chemin_fichier))
        orphelin = media / 'plans' / '999999' / 'orphelin.pdf'
        orphelin.parent.mkdir(parents=True)
        orphelin.write_bytes(b'x')
        self._vieux(orphelin)
        orphelin_enjeu = media / 'enjeux' / '999999' / 'orphelin.jpg'
        orphelin_enjeu.parent.mkdir(parents=True)
        orphelin_enjeu.write_bytes(b'x')
        self._vieux(orphelin_enjeu)
        recent = media / 'plans' / '999999' / 'en-cours.pdf'
        recent.write_bytes(b'x')
        logo = media / 'settings' / 'logo' / 'logo.png'
        logo.parent.mkdir(parents=True)
        logo.write_bytes(b'x')
        self._vieux(logo)

        bilan = ramasser_orphelins()

        assert bilan['supprimes'] == 2
        assert not orphelin.exists() and not orphelin_enjeu.exists()
        assert os.path.exists(_absolu(garde.chemin_fichier))
        assert recent.exists()        # délai de grâce : dépôt peut-être en cours
        assert logo.exists()          # hors des dossiers de documents

    def test_un_chemin_absolu_enregistre_protege_son_fichier(self, media):
        from apps.plans.fichiers_documents import ramasser_orphelins
        plan = PlanGestionFactory()
        chemin = media / 'plans' / str(plan.id_pg) / 'seed.pdf'
        chemin.parent.mkdir(parents=True)
        chemin.write_bytes(b'x')
        self._vieux(chemin)
        CorPgFichier.objects.create(plan_de_gestion=plan, nom_fichier='seed.pdf',
                                    chemin_fichier=str(chemin),
                                    id_utilisateur_upload=SuperAdminFactory())
        assert ramasser_orphelins()['supprimes'] == 0
        assert chemin.exists()

    def test_la_tache_est_planifiee(self, settings):
        taches = {e['task'] for e in settings.CELERY_BEAT_SCHEDULE.values()}
        assert 'plans.ramasser_fichiers_orphelins' in taches
