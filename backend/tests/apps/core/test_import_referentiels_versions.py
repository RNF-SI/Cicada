"""#905 — Les référentiels livrés avec le code se complètent et changent de
version au démarrage, par le bouton de mise à jour seul.

- Nomenclatures : le contrôle « déjà importé » ne compte que les identifiants
  livrés par les fichiers SQL (< REFERENTIEL_ID_BASE). Ceux qu'un passage de
  référentiel crée (Gestref, PressRef…) masquaient sinon une valeur ajoutée par
  une version de CICADA, jamais chargée.
- TaxRef : plus d'adresse devinée (année figée) pour une version inconnue.
- HabRef : la version chargée est retenue ; une autre version livrée se charge
  au démarrage, comme TaxRef.
"""
import pytest
from django.core.management.base import CommandError
from django.db import connection

from apps.core.management.commands.import_nomenclatures import Command as ImportNomenclatures
from apps.core.models import Nomenclature, TypeNomenclature
from apps.plans.referentiel_actions import REFERENTIEL_ID_BASE

pytestmark = pytest.mark.django_db


def _fichiers(tmp_path, n_types, n_noms):
    (tmp_path / 'types_inserts.sql').write_text('INSERT …;\n' * n_types)
    (tmp_path / 'nomenclatures_inserts.sql').write_text('INSERT …;\n' * n_noms)
    return tmp_path


def test_une_valeur_ajoutee_au_sql_est_chargee_meme_apres_un_passage(tmp_path):
    from django.db.models import Max
    type_ = TypeNomenclature.objects.create(mnemonique='TEST_905', label='Test')
    dernier = Nomenclature.objects.filter(id_nomenclature__lt=REFERENTIEL_ID_BASE).aggregate(
        m=Max('id_nomenclature'))['m'] or 0
    Nomenclature.objects.create(id_nomenclature=dernier + 1, id_type=type_, mnemonique='A', label='A')
    livres = Nomenclature.objects.filter(id_nomenclature__lt=REFERENTIEL_ID_BASE).count()
    # Un passage de référentiel a créé des nomenclatures au-delà de la base.
    for i in range(3):
        Nomenclature.objects.create(id_nomenclature=REFERENTIEL_ID_BASE + i, id_type=type_,
                                    mnemonique=f'P{i}', label=f'P{i}')
    types = TypeNomenclature.objects.count()
    commande = ImportNomenclatures()

    # La version livre une valeur de plus : il faut charger.
    assert commande._nomenclatures_already_exist(_fichiers(tmp_path, types, livres + 1)) is False
    # Rien de nouveau : on saute.
    assert commande._nomenclatures_already_exist(_fichiers(tmp_path, types, livres)) is True


class TestTaxrefVersions:
    def test_une_version_connue_a_son_adresse(self):
        from apps.taxonomy.management.commands.import_taxref import TAXREF_VERSIONS, adresse_taxref
        assert adresse_taxref('17') == TAXREF_VERSIONS['17']
        assert adresse_taxref('18').endswith('TAXREF_v18_2025.zip')

    def test_une_version_inconnue_est_refusee_sans_adresse_devinee(self):
        from apps.taxonomy.management.commands.import_taxref import adresse_taxref
        with pytest.raises(CommandError, match='TAXREF_VERSIONS'):
            adresse_taxref('19')


class TestHabrefVersions:
    def _commande(self):
        from apps.habitats.management.commands.import_habref import Command
        return Command()

    def _habref_charge(self):
        with connection.cursor() as c:
            c.execute('CREATE SCHEMA IF NOT EXISTS ref_habitats')
            c.execute('CREATE TABLE IF NOT EXISTS ref_habitats.habref (cd_hab integer)')
            c.execute('INSERT INTO ref_habitats.habref (cd_hab) VALUES (1)')

    def test_une_version_deja_chargee_est_sautee(self):
        self._habref_charge()
        commande = self._commande()
        commande._noter_version('50')
        assert commande._is_installed('50') is True

    def test_une_autre_version_livree_se_charge(self):
        self._habref_charge()
        commande = self._commande()
        commande._noter_version('50')
        assert commande._is_installed('51') is False

    def test_une_instance_d_avant_le_suivi_des_versions_a_la_version_50(self):
        """HabRef chargé avant #905 : pas de version notée, c'était la v50."""
        self._habref_charge()
        with connection.cursor() as c:
            c.execute('DROP TABLE IF EXISTS ref_habitats.t_meta_habref')
        commande = self._commande()
        assert commande._is_installed('50') is True
        assert commande._is_installed('51') is False

    def test_une_version_inconnue_est_refusee(self):
        from apps.habitats.management.commands.import_habref import adresse_habref
        with pytest.raises(CommandError, match='HABREF_VERSIONS'):
            adresse_habref('99')
