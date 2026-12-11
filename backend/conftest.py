"""
Root conftest.py - Shared fixtures across all test modules.
Configuration pytest pour le projet CICADA.
"""
import pytest
from django.conf import settings
from django.test import Client
from rest_framework.test import APIClient

# Import all factories
pytest_plugins = ['tests.factories']


# =============================================================================
# CELERY CONFIGURATION FOR TESTS
# =============================================================================
# Execute Celery tasks synchronously during tests (no broker required)
# This ensures email tasks are executed immediately and can be verified

# Les tests transactionnels (`django_db(transaction=True)`) vident la base à
# la fin par `flush` : sans CASCADE, la table des groupes de comptes
# (`t_roles_groups` → `auth_group`) bloque le TRUNCATE. Avec
# `serialized_rollback=True`, les tables qualifiées sont vidées aussi.
from django.core.management.commands.flush import Command as _FlushCommand  # noqa: E402
from django.db.backends.base.creation import BaseDatabaseCreation as _Creation  # noqa: E402

_flush_d_origine = _FlushCommand.handle


def _flush_en_cascade(self, *args, **options):
    options['allow_cascade'] = True
    resultat = _flush_d_origine(self, *args, **options)
    if options.get('inhibit_post_migrate'):
        # Rollback sérialisé (`serialized_rollback=True`, #867).
        _vider_tables_qualifiees(options.get('database') or 'default')
    return resultat


def _vider_tables_qualifiees(alias):
    """`flush` ne voit que les tables au nom nu du `search_path` : celles de
    CICADA, qualifiées par leur schéma (`"utilisateurs"."t_roles"`), gardaient
    les données du test. Les données des migrations sont rechargées aussitôt
    (la restauration vide d'abord ces tables) — le test suivant,
    transactionnel ou non, repart de la base de début de session."""
    from django.db import connections
    connection = connections[alias]
    contenu = getattr(connection, '_test_serialized_contents', None)
    if contenu:
        connection.creation.deserialize_db_from_string(contenu)
    else:
        _vider_avant_restauration(connection)


def _vider_avant_restauration(connection):
    """Vide ce que la restauration sérialisée va réécrire. Après un test
    transactionnel sans `serialized_rollback`, `flush` a laissé les content
    types recréés par `post_migrate` sous de nouveaux identifiants, et les
    tables qualifiées pleines : la restauration se heurtait à l'unicité
    (`admin.logentry` déjà présent). Les permissions et tout ce qui désigne un
    content type partent avec lui (CASCADE), la restauration les réécrit."""
    from django.apps import apps
    tables = sorted({m._meta.db_table for m in apps.get_models(include_auto_created=True)
                     if '.' in m._meta.db_table and m._meta.managed})
    tables.append('django_content_type')
    with connection.cursor() as cur:
        existantes = []
        for table in tables:
            cur.execute('SELECT to_regclass(%s)', [table])
            if cur.fetchone()[0] is not None:
                existantes.append(table)
        if existantes:
            cur.execute(f"TRUNCATE {', '.join(existantes)} CASCADE")


_restauration_d_origine = _Creation.deserialize_db_from_string


def _restaurer_sur_base_videe(self, data):
    _vider_avant_restauration(self.connection)
    return _restauration_d_origine(self, data)


_FlushCommand.handle = _flush_en_cascade
_Creation.deserialize_db_from_string = _restaurer_sur_base_videe


@pytest.fixture(scope='session', autouse=True)
def celery_eager_mode():
    """Configure Celery to run tasks synchronously during tests."""
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.CELERY_TASK_EAGER_PROPAGATES = True


@pytest.fixture(scope='session', autouse=True)
def bump_nomenclature_sequences(django_db_setup, django_db_blocker):
    """
    Évite les conflits de clé primaire sur bib_nomenclatures_types /
    t_nomenclatures : plusieurs migrations data réservent des ids fixes
    (ex: 40, 48, 66, 67). Les factories qui créent dynamiquement des
    nomenclatures via la sequence finissent par tomber sur ces ids.

    On bump les deux séquences à 10000 au début de la session de tests.
    """
    from django.db import connection
    with django_db_blocker.unblock():
        with connection.cursor() as cur:
            for seq in (
                'ref_nomenclatures.bib_nomenclatures_types_id_type_seq',
                'ref_nomenclatures.t_nomenclatures_id_nomenclature_seq',
            ):
                try:
                    cur.execute(f"SELECT setval('{seq}', 10000, false);")
                except Exception:
                    pass


@pytest.fixture(scope='session', autouse=True)
def medias_de_test(tmp_path_factory):
    """#833 — Les tests écrivent leurs fichiers dans un dossier temporaire, pas
    dans le ``media/`` de l'instance de développement (mêmes réglages) : la
    suppression d'un document supprime son fichier, et les chemins relatifs
    des tests (``plans/<id>/…``) recouvrent ceux de la base de développement.
    """
    from django.test.utils import override_settings
    with override_settings(MEDIA_ROOT=str(tmp_path_factory.mktemp('media'))):
        yield


@pytest.fixture(autouse=True)
def clear_cache():
    """Clear Django cache before each test to ensure test isolation."""
    from django.core.cache import cache
    cache.clear()
    yield
    # Clear again after test for good measure
    cache.clear()


@pytest.fixture(autouse=True)
def coupe_circuit_du_hub_ferme():
    """#849 — Le relais vers le hub garde, par processus, la trace d'un échec
    récent (coupe-circuit) : sans cette remise à zéro, l'échec simulé d'un test
    couperait les appels des suivants."""
    from apps.plans import services_export_fiche_action as fiche
    from apps.search import relay
    relay.reinitialiser_coupe_circuit()
    fiche.reinitialiser_fond_de_carte()  # #850 — idem pour les tuiles des exports
    yield
    relay.reinitialiser_coupe_circuit()
    fiche.reinitialiser_fond_de_carte()


@pytest.fixture(autouse=True)
def identite_instance_non_gardee():
    """
    L'identité de l'instance lue en base est gardée quelques secondes par
    processus (`apps.search.identite`) : sans cet oubli, celle d'un test
    (annulée avec sa transaction) serait encore servie au suivant.
    """
    from apps.search import identite
    identite.oublier()
    yield
    identite.oublier()


@pytest.fixture
def api_client():
    """Return an unauthenticated DRF API client."""
    return APIClient()


@pytest.fixture
def django_client():
    """Return a standard Django test client."""
    return Client()


@pytest.fixture
def authenticated_client(api_client, db):
    """
    Return an authenticated API client with a basic user.
    Returns tuple (client, user) for access to both.
    """
    from tests.factories.users import UserFactory

    user = UserFactory()
    api_client.force_authenticate(user=user)
    return api_client, user


@pytest.fixture
def super_admin_client(api_client, db):
    """
    Return an authenticated API client with a super admin user.
    Returns tuple (client, user) for access to both.
    """
    from tests.factories.users import SuperAdminFactory

    admin = SuperAdminFactory()
    api_client.force_authenticate(user=admin)
    return api_client, admin


@pytest.fixture
def admin_og_client(api_client, db):
    """
    Return an authenticated API client with an organisme admin user.
    Returns tuple (client, user) for access to both.
    """
    from tests.factories.users import AdminOrganismeFactory

    admin_og = AdminOrganismeFactory()
    api_client.force_authenticate(user=admin_og)
    return api_client, admin_og


@pytest.fixture
def referent_client(api_client, db):
    """
    Return an authenticated API client with a referent user.
    Returns tuple (client, user) for access to both.
    """
    from tests.factories.users import ReferentFactory

    referent = ReferentFactory()
    api_client.force_authenticate(user=referent)
    return api_client, referent


# Convenience fixtures for creating model instances
@pytest.fixture
def user_factory(db):
    """Return the UserFactory for creating users in tests."""
    from tests.factories.users import UserFactory
    return UserFactory


@pytest.fixture
def super_admin_factory(db):
    """Return the SuperAdminFactory for creating super admins in tests."""
    from tests.factories.users import SuperAdminFactory
    return SuperAdminFactory


@pytest.fixture
def admin_organisme_factory(db):
    """Return the AdminOrganismeFactory for creating org admins in tests."""
    from tests.factories.users import AdminOrganismeFactory
    return AdminOrganismeFactory


@pytest.fixture
def referent_factory(db):
    """Return the ReferentFactory for creating referents in tests."""
    from tests.factories.users import ReferentFactory
    return ReferentFactory


@pytest.fixture
def organisme_factory(db):
    """Return the OrganismeFactory for creating organismes in tests."""
    from tests.factories.users import OrganismeFactory
    return OrganismeFactory


@pytest.fixture
def site_factory(db):
    """Return the SiteFactory for creating sites in tests."""
    from tests.factories.users import SiteFactory
    return SiteFactory


@pytest.fixture
def plan_factory(db):
    """Return the PlanGestionFactory for creating plans in tests."""
    from tests.factories.plans import PlanGestionFactory
    return PlanGestionFactory


@pytest.fixture
def nomenclature_factory(db):
    """Return the NomenclatureFactory for creating nomenclatures in tests."""
    from tests.factories.core import NomenclatureFactory
    return NomenclatureFactory
