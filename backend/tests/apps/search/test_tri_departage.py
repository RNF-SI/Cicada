"""Tri de l'exploration : à titre égal, l'identité du document (type, objet)
départage, pas la ligne d'index — sinon l'index local et le hub, qui ont le
même `filters.py`, rendent des pages différentes (banc de fédération, parité)."""
import pytest

from apps.search.filters import TRI_ALPHABETIQUE, TRI_RECENT, trier_contenus
from apps.search.models import ContenuIndexe

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('tri', [None, TRI_ALPHABETIQUE, TRI_RECENT])
def test_homonymes_ranges_par_identite_et_non_par_ligne_d_index(tri):
    # Lignes d'index créées dans l'ordre inverse de leur identité.
    for id_objet in (30, 20, 10):
        ContenuIndexe.objects.create(instance_id='rnf', type_contenu='action', id_objet=id_objet,
                                     titre='Fauche tardive', statut_pg='valide')
    ContenuIndexe.objects.create(instance_id='rnf', type_contenu='enjeu', id_objet=5,
                                 titre='Fauche tardive', statut_pg='valide')
    ordre = list(trier_contenus(ContenuIndexe.objects.all(), {'tri': tri} if tri else {})
                 .values_list('type_contenu', 'id_objet'))
    assert ordre == [('action', 10), ('action', 20), ('action', 30), ('enjeu', 5)]
