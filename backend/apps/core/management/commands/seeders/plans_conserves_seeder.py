"""Seeder « Plans conservés » — des plans saisis sur une instance de recette,
recopiés dans le jeu d'essai pour ne jamais les perdre.

Chaque plan est rangé dans ``plans_conserves/`` sous la forme de ses deux
classeurs réimportables (« Exporter le contenu de ce plan » et « Exporter les
actions (format réimportable) »), et rechargé ici par l'import de l'écran : le
test d'aller-retour (``tests/apps/plans/test_import_aller_retour.py``) garantit
qu'il revient à l'identique, même quand les modèles changent.

Ce que les classeurs ne portent pas (fiche du plan, site) est décrit dans
``PLANS`` ; le suivi saisi (réalisations, mesures) n'y est pas : n'y verser
qu'un plan sans suivi.

Idempotent : un plan qui a déjà ses enjeux n'est pas rechargé, pour ne pas
défaire les essais du testeur ; ``--reset`` le fait repartir des classeurs.

Un type d'action inconnu du référentiel en service (classeur exporté d'une
instance passée à une autre version de Gestref) est laissé vide, avec un
avertissement : l'action reste, son type est à reprendre.
"""
from pathlib import Path
from typing import List

from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.db import transaction

from apps.core.models import Nomenclature
from apps.plans.models import CorRolePlan, CorSitePg, PlanGestion
from apps.plans.models_enjeux import Enjeu
from apps.plans.services_import import execute_import, parse_workbook, validate_import
from apps.plans.services_import_actions import (
    execute_actions_import,
    parse_actions_workbook,
    validate_actions_import,
)
from apps.users.models import BibOrganismes, CorOgSite, Site

from .base import BaseSeeder

DOSSIER = Path(__file__).resolve().parent / 'plans_conserves'

#: Onglets du classeur des actions qui portent un type d'action : clé du
#: classeur lu, colonnes.
COLONNES_TYPE = {
    'Actions': ('actions', ('type_action', 'types_action_complementaires')),
    'Suivis': ('suivis', ('id_type_action',)),
}

PLANS = (
    {
        # https://cicadamandine.reserves-naturelles.org/plans/pg-test-4-val-de-loire-bourbonnais
        # exporté le 21/12/2026 (format 1.1), sans suivi saisi.
        'nom': 'PG test 4 Val de Loire Bourbonnais',
        'fichier': 'pg-test-4',
        'annee_debut': 2026,
        'annee_fin': 2031,
        'statut': 'draft',
        'site': {
            'nom_site': 'Réserve Naturelle du Val de Loire Bourbonnais',
            'id_inpn': 'FR3600112',
            'id_local': 'RN112',
            'type': 'RNN',
            'centre': (3.33, 46.56, 0.06),  # Loire, en amont de Moulins
            'organisme': 'Réserves Naturelles de France',
        },
    },
)


class PlansConservesSeeder(BaseSeeder):
    """Plans recopiés d'une instance de recette (classeurs réimportables)."""

    name = 'plans_conserves'
    # Comptes (référents), organismes et référentiel Gestref seulement : sans
    # `plans`, `--only` ne reconstruit pas tout l'index de recherche.
    dependencies = ['users', 'types_action']

    def seed(self) -> List[PlanGestion]:
        self.log_header('Plans conservés (classeurs réimportables)')
        users = self.context.require('users')
        admin = users[0] if users else None
        plans = []
        for donnees in PLANS:
            plan = self._plan(donnees, self._site(donnees['site']), users, admin)
            plans.append(plan)
            if Enjeu.objects.filter(id_pg=plan).exists():
                self.log_item('déjà', plan.nom)
                continue
            self._importer(plan, donnees['fichier'], admin)
            self.log_item('créé', f'{plan.nom} ({plan.slug})')
        self.log_summary(len(plans), 'plans conservés')
        self.context.set('plans_conserves', plans)
        return plans

    # ------------------------------------------------------------ site, plan

    def _site(self, donnees) -> Site:
        lon, lat, demi = donnees['centre']
        carre = Polygon(
            ((lon - demi, lat - demi), (lon + demi, lat - demi), (lon + demi, lat + demi),
             (lon - demi, lat + demi), (lon - demi, lat - demi)),
            srid=4326,
        )
        site, _ = Site.objects.update_or_create(
            id_inpn=donnees['id_inpn'],
            defaults={
                'nom_site': donnees['nom_site'],
                'id_local': donnees['id_local'],
                'id_type_site': Nomenclature.objects.filter(mnemonique=donnees['type']).first(),
                'geom': MultiPolygon(carre, srid=4326),
                'geom_pt': Point(lon, lat, srid=4326),
                'marin': False,
                'outre_mer': False,
                'active': True,
            },
        )
        organisme = BibOrganismes.objects.filter(nom_organisme=donnees['organisme']).first()
        if organisme is not None:
            CorOgSite.objects.update_or_create(
                id_site=site, uuid_og=organisme, defaults={'principal': True})
        return site

    def _plan(self, donnees, site, users, admin) -> PlanGestion:
        plan, _ = PlanGestion.objects.update_or_create(
            nom=donnees['nom'],
            defaults={
                'annee_debut': donnees['annee_debut'],
                'annee_fin': donnees['annee_fin'],
                'rang': 1,
                'version': '1',
                'statut': donnees['statut'],
                'id_type_document': Nomenclature.objects.filter(
                    mnemonique='PLAN_INITIAL').first(),
                'id_utilisateur_ajout': admin,
                'id_utilisateur_maj': admin,
            },
        )
        CorSitePg.objects.get_or_create(site=site, plan_de_gestion=plan, defaults={'rang': 1})
        # Référents : super admin + admin d'organisme RNF.
        referents = users[:2]
        for user in referents:
            CorRolePlan.objects.update_or_create(
                id_role=user, plan_de_gestion=plan, defaults={'referent': True})
        plan.referents.set(referents)
        return plan

    # ---------------------------------------------------------------- import

    @transaction.atomic
    def _importer(self, plan, fichier, admin) -> None:
        with open(DOSSIER / f'{fichier}-arborescence.xlsx', 'rb') as f:
            parsed = parse_workbook(f)
        rapport = validate_import(plan, parsed)
        if not rapport.can_import:
            raise ValueError(f'{plan.nom} — arborescence refusée : {rapport.errors}')
        execute_import(plan, parsed, admin)

        with open(DOSSIER / f'{fichier}-actions.xlsx', 'rb') as f:
            parsed = parse_actions_workbook(f)
        self._vider_types_inconnus(plan, parsed, admin)
        rapport = validate_actions_import(plan, parsed, None, admin)
        if not rapport.can_import:
            raise ValueError(f'{plan.nom} — actions refusées : {rapport.errors}')
        execute_actions_import(plan, parsed, admin)

    def _vider_types_inconnus(self, plan, parsed, admin) -> None:
        """Type d'action absent du référentiel en service : cellule vidée,
        l'action est importée sans ce type."""
        rapport = validate_actions_import(plan, parsed, None, admin)
        a_vider = {(i['sheet'], i['row'], i['column']) for i in rapport.errors}
        for onglet, (cle, colonnes) in COLONNES_TYPE.items():
            for ligne in parsed.get(cle, []):
                for colonne in colonnes:
                    if (onglet, ligne['_row'], colonne) in a_vider:
                        self.log(f"  {plan.nom} — {onglet} {ligne.get('code')} : type "
                                 f"« {ligne.get(colonne)} » inconnu du référentiel en "
                                 "service, laissé vide.", 'WARNING')
                        ligne[colonne] = None

    # ------------------------------------------------------------ reset, etc.

    def reset(self) -> int:
        return PlanGestion.objects.filter(nom__in=[d['nom'] for d in PLANS]).delete()[0]

    def get_dry_run_summary(self) -> List[str]:
        lignes = ['\nPlans conservés (classeurs réimportables) :']
        for donnees in PLANS:
            lignes.append(f"  - {donnees['nom']} ({donnees['statut']}), "
                          f"site {donnees['site']['id_inpn']}")
        return lignes
