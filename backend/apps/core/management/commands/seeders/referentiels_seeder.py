"""
Seeder : passage de référentiel de recette (#835).

Aucune version de TaxRef n'est livrée avec l'application : sur une instance
de test, rien ne permettait de voir des taxons « à actualiser » (bandeau,
page « Référentiels à actualiser », actualisation après réenregistrement d'un
enjeu). Ce seeder pose un passage TaxRef **déjà appliqué** vers une version de
recette, qui laisse deux taxons d'un plan en brouillon à actualiser.

Rien n'est remappé : les taxons gardent leur code. La version de recette
devient la version TaxRef « en service » de l'instance de test.
"""
from typing import List

from apps.plans.models_enjeux import CorEnjeuTaxon
from apps.plans.models_referentiel import (
    PassageReferentielActions, PassageReferentielObjet, VersionReferentielActions,
)

from .base import BaseSeeder

CODE_RECETTE = 'TAXREF_V18_RECETTE'
PLAN_RECETTE = 'Lacs et zones humides continentales'
# cd_nom à actualiser → choix proposés (codes présents dans TaxRef v18)
A_ACTUALISER = {
    2840: ['2840', '2852'],       # Pandion haliaetus → lui-même ou Aquila chrysaetos
    104398: ['104398'],           # Drosera rotundifolia → une seule proposition
}


class ReferentielsSeeder(BaseSeeder):
    """Passage TaxRef de recette, avec deux taxons « à actualiser » (#835)."""

    name = 'referentiels'
    dependencies = ['enjeux']

    def seed(self):
        self.log_header('Passage de référentiel de recette (TaxRef)')
        taxons = list(CorEnjeuTaxon.objects.select_related('id_enjeu__id_pg').filter(
            cd_nom__in=A_ACTUALISER, id_enjeu__id_pg__nom__icontains=PLAN_RECETTE,
            id_enjeu__id_pg__statut='draft'))
        if not taxons:
            self.log_item('ignoré', f'aucun taxon du plan « {PLAN_RECETTE} » à actualiser')
            return None
        source, _ = VersionReferentielActions.objects.get_or_create(
            code='TAXREF_V18', defaults={'referentiel': 'TAXREF', 'libelle': 'TaxRef v18'})
        cible, _ = VersionReferentielActions.objects.update_or_create(
            code=CODE_RECETTE, defaults={
                'referentiel': 'TAXREF', 'libelle': 'TaxRef v18 — passage de recette (#835)',
                'lignes': [{'code': c, 'libelle': ''} for codes in A_ACTUALISER.values() for c in codes],
            })
        VersionReferentielActions.objects.filter(referentiel='TAXREF').exclude(pk=cible.pk).update(courante=False)
        VersionReferentielActions.objects.filter(pk=cible.pk).update(courante=True)
        passage, _ = PassageReferentielActions.objects.get_or_create(
            source=source, cible=cible, statut=PassageReferentielActions.STATUT_APPLIQUE,
            defaults={'resume': {'a_arbitrer': len(taxons)}})
        for taxon in taxons:
            options = A_ACTUALISER[taxon.cd_nom]
            PassageReferentielObjet.objects.update_or_create(
                passage=passage, cible='enjeu_taxon', objet_id=taxon.pk,
                defaults={
                    'plan': taxon.id_enjeu.id_pg, 'ancien_code': str(taxon.cd_nom),
                    'ancien_libelle': taxon.nom_complet or '', 'suggestion_code': options[0],
                    'options': options, 'confiance': 'a_arbitrer',
                    'note': 'Passage de recette (jeu d\'essai)',
                    'statut': PassageReferentielObjet.STATUT_A_ACTUALISER,
                })
            self.log_item('créé', f'{taxon.nom_complet} à actualiser ({taxon.id_enjeu.id_pg.nom[:40]})')
        self.log_summary(len(taxons), 'taxons à actualiser')
        return passage

    def reset(self) -> int:
        nombre = PassageReferentielActions.objects.filter(cible__code=CODE_RECETTE).delete()[0]
        nombre += VersionReferentielActions.objects.filter(code=CODE_RECETTE).delete()[0]
        return nombre

    def get_dry_run_summary(self) -> List[str]:
        return [f'Passage TaxRef de recette : {len(A_ACTUALISER)} taxons à actualiser '
                f'(plan « {PLAN_RECETTE} »)']
