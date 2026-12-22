"""Seeder « Types d'action » — le jeu d'essai est sur le référentiel des
instances : la version de Gestref livrée avec le code (aujourd'hui Gestref V1).

Une base neuve démarre sur la codification unique Eden 62 (la nomenclature
d'origine) ; les instances, elles, sont passées à Gestref. Ce seeder applique
le passage, comme le ferait la page *Administration › Référentiels*, avant
que les seeders suivants ne créent des actions : elles portent donc d'emblée
des types Gestref, sans rien « à actualiser ».

Idempotent : rien n'est fait quand la version est déjà en service. Sur une base
qui a déjà des actions, le passage les convertit (table de correspondance)
comme sur une instance. `--reset` ne revient pas à Eden 62.
"""
from typing import List

from apps.core.models import Nomenclature
from apps.plans import referentiel_actions as ref

from .base import BaseSeeder


def dossier_livre() -> str:
    """La version livrée : un seul dossier, celui de la dernière (#791)."""
    dossiers = sorted(d.name for d in ref.DOSSIER_REFERENTIELS.iterdir() if d.is_dir())
    if len(dossiers) != 1:
        raise ref.ReferentielErreur(
            f"Une seule version de types d'action attendue dans "
            f"{ref.DOSSIER_REFERENTIELS}, trouvé : {', '.join(dossiers) or 'aucune'}")
    return dossiers[0]


class TypesActionSeeder(BaseSeeder):
    """Passage au référentiel Gestref livré, avant toute action."""

    name = 'types_action'
    dependencies: List[str] = []

    def seed(self):
        self.log_header("Référentiel des types d'action")
        if not Nomenclature.objects.filter(id_type__mnemonique=ref.TYPE_ACTION).exists():
            # Base sans nomenclatures (`import_nomenclatures` pas lancé) : aucun type à poser.
            self.log_item('ignoré', "nomenclatures des types d'action absentes")
            return None
        definition = ref.charger_version(dossier_livre())
        courante = ref.version_courante()
        if courante is not None and courante.code == definition.code:
            self.log_item('déjà', f'{definition.libelle} en service')
            return courante
        passage = ref.appliquer(definition, envoyer_email=False)
        self.log_item('appliqué', f'{passage.source.libelle} → {definition.libelle}')
        return passage.cible

    def reset(self) -> int:
        # Le référentiel n'est pas une donnée d'essai : il reste en service.
        return 0

    def get_dry_run_summary(self) -> List[str]:
        return [f"Passage au référentiel des types d'action livré ({dossier_livre()})"]
