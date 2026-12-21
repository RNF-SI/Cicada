"""
Jeu d'essai : deux plans où un facteur d'influence lié a des pressions propres
à certains enjeux (#953), recettables sans manipulation.
"""
import io

import pytest
from django.core.management import call_command
from django.core.management.base import OutputWrapper
from django.core.management.color import no_style

from apps.core.management.commands.seeders import PressionsParEnjeuSeeder, SeederContext
from apps.core.management.commands.seeders.pressions_par_enjeu_seeder import PREFIXE
from apps.plans import facteur_variantes
from apps.plans.models import PlanGestion
from apps.plans.models_enjeux import (
    Enjeu, FacteurInfluence, ObjectifOperationnel, Pression, pressions_du_facteur,
)

pytestmark = [pytest.mark.django_db]


def _seed():
    call_command('import_nomenclatures', verbosity=0)
    call_command('seed_testdata', only='pressions_par_enjeu', verbosity=0)


def _sous(plan, facteur_libelle):
    """Pressions du facteur sous chaque enjeu du plan où il apparaît."""
    resultat = {}
    for enjeu in Enjeu.objects.filter(id_pg=plan).order_by('rang'):
        ligne = FacteurInfluence.objects.filter(enjeux=enjeu, libelle=facteur_libelle).first()
        if ligne is not None:
            resultat[enjeu.intitule_court] = [p.libelle for p in pressions_du_facteur(ligne)]
    return resultat


def test_brouillon_des_pressions_differentes_d_un_enjeu_a_l_autre():
    _seed()
    plan = PlanGestion.objects.get(nom=f'{PREFIXE}estives et tourbières')
    assert plan.statut == 'draft'

    commune = 'Chargement instantané inadapté'
    pietinement = "Piétinement autour des points d'abreuvement"
    assert _sous(plan, 'Activité pastorale') == {
        'Complexe tourbeux': [commune, pietinement],
        "Cours d'eau": [commune, pietinement],
        'Prairies humides': [commune, 'Abandon du pâturage sur les parcelles les plus humides'],
        'Landes et pelouses': [commune, 'Écobuage non maîtrisé'],
    }
    # Pour l'utilisateur c'est un seul facteur : un groupe, un intitulé.
    lignes = FacteurInfluence.objects.filter(enjeux__id_pg=plan, libelle='Activité pastorale').distinct()
    assert len({ligne.groupe for ligne in lignes}) == 1
    assert facteur_variantes.enjeu_ids_du_groupe(lignes[0]) == set(
        Enjeu.objects.filter(id_pg=plan).values_list('pk', flat=True))
    # La pression commune est UNE pression, avec un seul objectif opérationnel.
    assert Pression.objects.filter(libelle=commune, id_facteur_influence__in=lignes).count() == 1
    assert ObjectifOperationnel.objects.filter(pressions__libelle=commune).count() == 1

    # Le facteur lié « d'avant » : les mêmes pressions partout, une seule ligne.
    climat = _sous(plan, 'Changement climatique')
    assert len(climat) == 3 and len({tuple(p) for p in climat.values()}) == 1
    assert FacteurInfluence.objects.filter(
        enjeux__id_pg=plan, libelle='Changement climatique').distinct().count() == 1


def test_valide_un_facteur_duplique_pour_un_enjeu():
    _seed()
    plan = PlanGestion.objects.get(nom=f'{PREFIXE}pelouses sèches et milieux aquatiques')
    assert plan.statut == 'valide'
    assert _sous(plan, 'Pastoralisme') == {
        'Pelouses sèches': ['Traitements antiparasitaires du bétail', 'Sous-pâturage et embroussaillement'],
        'Mares et sources': ['Traitements antiparasitaires du bétail', 'Piétinement des berges et des mares'],
    }
    origine = FacteurInfluence.objects.get(enjeux__id_pg=plan, libelle='Fréquentation')
    duplique = FacteurInfluence.objects.get(enjeux__id_pg=plan, libelle='Fréquentation des berges')
    assert origine.groupe != duplique.groupe
    # La pression n'est pas copiée : la même, liée aux deux facteurs.
    [pression] = pressions_du_facteur(origine)
    assert [p.pk for p in pressions_du_facteur(duplique)] == [pression.pk]
    assert facteur_variantes.nb_facteurs(pression) == 2


def test_idempotent_et_reset():
    _seed()
    plan = PlanGestion.objects.get(nom=f'{PREFIXE}estives et tourbières')
    # Un geste du testeur : il doit survivre à un nouveau passage du seed.
    ligne = FacteurInfluence.objects.filter(enjeux__id_pg=plan, libelle='Changement climatique').first()
    Pression.objects.create(
        id_facteur_influence=ligne, libelle='Pression du testeur',
        id_utilisateur_ajout=ligne.id_utilisateur_ajout)
    avant = (FacteurInfluence.objects.count(), Pression.objects.count(), ObjectifOperationnel.objects.count())

    _seed()

    assert PlanGestion.objects.filter(nom__startswith=PREFIXE).count() == 2
    assert (FacteurInfluence.objects.count(), Pression.objects.count(),
            ObjectifOperationnel.objects.count()) == avant
    assert Pression.objects.filter(libelle='Pression du testeur').exists()

    PressionsParEnjeuSeeder(OutputWrapper(io.StringIO()), no_style(), SeederContext(), 0).reset()
    assert not PlanGestion.objects.filter(nom__startswith=PREFIXE).exists()
    assert not FacteurInfluence.objects.filter(libelle__in=['Activité pastorale', 'Pastoralisme']).exists()
    assert not Pression.objects.filter(libelle='Pression du testeur').exists()
