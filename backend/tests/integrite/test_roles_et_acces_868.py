"""#868 § 2 — Gestes sur les rôles et accès jamais exécutés : l'état du compte
(tous les champs de droits) est relu en base après chaque geste."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.plans.models_enjeux import CorEnjeuFichier
from apps.users.models import CorOgSite, CorRoleSite, Role
from tests.factories.enjeux import EnjeuFactory
from tests.factories.plans import CorSitePgFactory, PlanGestionFactory
from tests.factories.users import (
    AdminOrganismeFactory, OrganismeFactory, RoleFactory, SiteFactory, SuperAdminFactory,
)

pytestmark = pytest.mark.django_db


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _droits(role):
    role = Role.objects.get(pk=role.pk)
    return {'role_level': role.role_level, 'is_staff': role.is_staff, 'is_superuser': role.is_superuser,
            'active': role.active, 'groupes': sorted(role.groups.values_list('name', flat=True))}


class TestRedacteurPrincipal:
    def test_attribution_puis_retrait_relus_en_base(self):
        cible = RoleFactory(role_level='utilisateur', is_staff=False)
        admin = _client(SuperAdminFactory())

        assert admin.post(f'/api/users/users/{cible.pk}/set-redacteur-principal/').status_code == 200
        apres = _droits(cible)
        assert (apres['role_level'], apres['is_staff'], apres['is_superuser'], apres['active']) == \
            ('redacteur_principal', True, False, True)

        assert admin.post(f'/api/users/users/{cible.pk}/remove-redacteur-principal/').status_code == 200
        retire = _droits(cible)
        assert (retire['role_level'], retire['is_staff'], retire['is_superuser'], retire['active']) == \
            ('utilisateur', False, False, True)

    def test_reserve_au_super_admin(self):
        cible = RoleFactory(role_level='utilisateur')
        avant = _droits(cible)
        organisme = cible.id_organisme or OrganismeFactory()
        reponse = _client(AdminOrganismeFactory(id_organisme=organisme)).post(
            f'/api/users/users/{cible.pk}/set-redacteur-principal/')
        assert reponse.status_code in (403, 404)
        assert _droits(cible) == avant

    def test_deja_redacteur_principal_refuse(self):
        cible = RoleFactory(role_level='redacteur_principal')
        assert _client(SuperAdminFactory()).post(
            f'/api/users/users/{cible.pk}/set-redacteur-principal/').status_code == 400


class TestAffectationAUnSite:
    def _site(self):
        organisme = OrganismeFactory()
        site = SiteFactory()
        CorOgSite.objects.create(id_site=site, uuid_og=organisme, principal=True)
        return organisme, site

    def test_affecter_puis_retirer_relu_en_base(self):
        organisme, site = self._site()
        admin = _client(AdminOrganismeFactory(id_organisme=organisme))
        membre = RoleFactory(id_organisme=organisme)
        avant = _droits(membre)
        reponse = admin.post(f'/api/users/sites/{site.slug}/assign_user/',
                             {'user_id': membre.pk, 'referent': True}, format='json')
        assert reponse.status_code in (200, 201), reponse.content[:200]
        lien = CorRoleSite.objects.get(id_role=membre, id_site=site)
        assert (lien.referent, lien.referent_valid, lien.conservateur) == (True, True, False)
        assert _droits(membre) == avant                      # le rôle ne change pas par le site

        reponse = admin.delete(f'/api/users/sites/{site.slug}/users/{membre.pk}/')
        assert reponse.status_code == 204, reponse.content[:200]
        assert not CorRoleSite.objects.filter(id_role=membre, id_site=site).exists()
        assert _droits(membre) == avant

    def test_qui_ne_gere_pas_le_site_est_refuse(self):
        _organisme, site = self._site()
        membre = RoleFactory()
        reponse = _client(AdminOrganismeFactory(id_organisme=OrganismeFactory())).post(
            f'/api/users/sites/{site.slug}/assign_user/', {'user_id': membre.pk}, format='json')
        assert reponse.status_code in (403, 404)
        assert not CorRoleSite.objects.filter(id_role=membre, id_site=site).exists()


class TestTelechargementDocumentDEnjeu:
    def test_cloisonne_au_perimetre_du_plan(self, settings, tmp_path):
        settings.MEDIA_ROOT = str(tmp_path)
        site = SiteFactory()
        plan = PlanGestionFactory(statut='draft')
        CorSitePgFactory(plan_de_gestion=plan, site=site)
        fichier = CorEnjeuFichier(id_enjeu=EnjeuFactory(id_pg=plan), nom_fichier='photo.jpg')
        fichier.handle_file_upload(SimpleUploadedFile('photo.jpg', b'image'))
        membre = RoleFactory()
        CorRoleSite.objects.create(id_role=membre, id_site=site)

        reponse = _client(membre).get(f'/api/plans/enjeux-fichiers/{fichier.pk}/download/')
        assert reponse.status_code == 200, reponse.content[:200]
        assert b''.join(reponse.streaming_content) == b'image'

        etranger = _client(RoleFactory())
        assert etranger.get(f'/api/plans/enjeux-fichiers/{fichier.pk}/download/').status_code in (403, 404)
