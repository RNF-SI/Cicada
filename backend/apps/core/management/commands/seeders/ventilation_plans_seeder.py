"""
Seeder « Ventilation » — un plan de gestion par mode de ventilation budgétaire.

Objectif : pouvoir ouvrir côte à côte, en recette, les 6 modes de ventilation
d'une action (``Operation.ventilation_mode``) sans avoir à ressaisir la
programmation à la main.

Les 6 plans portent **exactement le même contenu** (même enjeu, mêmes 3
actions, mêmes jours de travail, mêmes composants de coût) : seul l'endroit où
la donnée est stockée change, conformément au contrat du formulaire d'action :

| Mode                 | Budget porté par                                        |
|----------------------|---------------------------------------------------------|
| ``none``             | ``OperationAnnee.budget``                                |
| ``by_type``          | ``budget_fonctionnement`` / ``budget_investissement``     |
| ``by_org``           | 1 ligne organisme, total dans ``budget_fonctionnement``   |
| ``by_org_type``      | 1 ligne organisme, fonctionnement / investissement        |
| ``by_type_poste``    | détail des coûts sur l'année + salarial calculé (#624)    |
| ``by_org_type_poste``| détail des coûts par organisme + salarial calculé (#602)  |

Dans les deux modes « + type de poste », les enveloppes fonctionnement /
investissement ne sont volontairement PAS stockées : elles se recalculent
depuis leurs composants (coût salarial = jours × coût jour du poste, stage,
prestataire, autres coûts). Les seeder les stocker les ferait compter deux fois
à l'export.

Conséquence pratique : **les 6 plans affichent les mêmes totaux en euros et en
jours**. Toute différence constatée dans l'application est un bug de la vue.

Le temps de travail suit le même principe : les jours sont identiques, seule la
cible des lignes RH change (globale / par organisme / par poste), comme le fait
``syncRhLines()`` côté formulaire.

Deux réglages du tableau budgétaire (#600) sont eux aussi couverts par ce jeu
d'essai, ce qui en fait le support de recette de la reprise du paramétrage d'une
action à l'autre (#641) :

* ``declinaison_par_type_cout`` est **décochée** dans les modes ``by_type`` /
  ``by_org_type`` (ils stockent des enveloppes) et cochée dans les modes
  « + type de poste » (ils stockent les composants) ;
* ``cout_salarial_auto`` est **décochée** dans le seul plan
  ``by_org_type_poste``, qui stocke donc le coût salarial « saisi » — à la
  valeur exacte que le calcul automatique donnerait, pour ne pas casser
  l'égalité des totaux entre les 6 plans.

Enfin, l'action CS de chaque plan porte un **suivi et ses deux protocoles** (un
standardisé, un libre), sans quoi la fiche action — et son export Excel (#642) —
n'aurait rien à montrer dans la section « Protocole & objectifs ».

Années : ``année courante − 2`` → ``année courante + 2``, pour avoir toujours du
réalisé (2 années passées), l'année en cours et du prévisionnel pur.

#720 — chaque plan existe aussi en version **validée** (« Ventilation validée —
… »), même contenu, pour recetter le passage de la fiche action à la saisie du
suivi : la programmation y est figée (verrou #248) et le suivi est **en cours de
saisie** — année courante − 2 complète, suivi de l'animation de l'année − 1 à
saisir, année en cours entamée sur la seule action CS (cf. ``_VARIANTES``).

#763 — deux plans « composites » mélangent les réglages dans un même plan :
« Ventilation composite — programmation » (brouillon : modes, coûts détaillés
ou non, coût salarial calculé ou saisi, programmation annuelle ou globale) et
« Ventilation composite — suivi » (validé : réglages du suivi différents de la
programmation, années saisies, partielles et non saisies). Sans type de budget,
l'investissement de l'action type passe en fonctionnement (#735). Le test
``test_seed_coherence_ventilation.py`` vérifie le tout contre les règles.
"""
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List

from django.db.models import Q

from apps.core.models import Nomenclature
from apps.plans.models import PlanGestion, CorSitePg, CorRolePlan
from apps.plans.models_enjeux import Enjeu, ObjectifLongTerme, NiveauExigence
from apps.plans.models_indicateurs import Indicateur, Metrique, Mesure
from apps.plans.models_operations import (
    CategorieDepense,
    CorOperationMetrique,
    CorOperationSite,
    CorOperationTypeAction,
    FinanceOperation,
    Financeur,
    RealisationFinanceur,
    Fonction,
    Operation,
    OperationAnnee,
    OperationAnneeOrganisme,
    OperationAnneeRH,
    Poste,
    PosteFonction,
    Protocole,
    SuiviInventaire,
    OperationRealisationGlobale,
    RealisationOperationAnnee,
    RealisationOperationAnneeOrganisme,
    RealisationOperationAnneeRH,
)
from apps.users.models import CorOgSite, Site

from .base import BaseSeeder
from ._geo_helpers import make_operation_geom, make_realised_geom


# Site support des 6 plans : il porte 2 organismes gestionnaires (RNF + OFB),
# indispensable pour les modes ventilés par organisme.
_SITE_KEYWORD = 'Camargue'

# (mode, libellé du mode, suffixe des codes d'action)
_MODES = [
    ('none', 'aucune ventilation', 'NONE'),
    ('by_org', 'par organisme', 'ORG'),
    ('by_type', 'par type de budget', 'TYPE'),
    ('by_org_type', 'par organisme et type de budget', 'ORGTYPE'),
    ('by_type_poste', 'par type de budget et type de poste', 'TYPEPOSTE'),
    ('by_org_type_poste', 'par organisme, type de budget et type de poste', 'ORGTYPEPOSTE'),
]

_PLAN_PREFIX = 'Ventilation — '
_PLAN_PREFIX_VALIDE = 'Ventilation validée — '

# #794 (retour 13/11) — réglages propres à l'année en cours de CS1 dans les
# plans validés, par mode : chacun montre un réglage que la fiche action n'a
# pas, sans changer les totaux (identiques d'un plan à l'autre). Les modes
# « par organisme et type de budget » et « … et type de poste » gardent ceux
# de l'action.
_REGLAGES_CS1_ANNEE = {
    'none': {'declinaison_par_type_cout': True},
    'by_org': {'declinaison_par_type_cout': True},
    'by_type': {'declinaison_par_poste': True},
    'by_type_poste': {'cout_salarial_auto': False},
}

# #720 — chaque mode existe en deux exemplaires au contenu identique :
# - le brouillon, pour modifier la fiche action (programmation) ;
# - le plan validé (programmation figée, verrou #248), dont le suivi est EN COURS
#   DE SAISIE : c'est là que se recette le passage de la fiche action à la saisie
#   du suivi. `suivi` = actions déjà saisies, par ancienneté de l'année
#   (2 = année courante − 2, 0 = année courante) ; `None` = tout est saisi.
# (préfixe du nom, statut, segment de code des actions, suivi saisi)
_VARIANTES = [
    (_PLAN_PREFIX, 'draft', '', None),
    (_PLAN_PREFIX_VALIDE, 'valide', 'VAL-', {
        2: {'CS1', 'IP1', 'PA1'},  # année close : tout est saisi
        1: {'CS1', 'IP1'},         # le suivi de l'animation reste à saisir
        0: {'CS1'},                # année en cours : seul le suivi des habitats est entamé
    }),
]

# #735 — plan brouillon dont les actions sont programmées GLOBALEMENT sur leur
# période (budget et temps de travail sans répartition annuelle), dans le mode
# le plus détaillé. Même contenu, donc mêmes totaux, que les plans annuels.
_PLAN_PREFIX_GLOBAL = 'Ventilation globale — '
_PLAN_PREFIX_GLOBAL_VALIDE = 'Ventilation globale validée — '
_MODE_GLOBAL = 'by_org_type_poste'
_CODE_GLOBAL = 'GLOB-ORGTYPEPOSTE'
# Brouillon (saisie de la fiche action) + validé (saisie du suivi).
_VARIANTES_GLOBAL = [
    (_PLAN_PREFIX_GLOBAL, 'draft', ''),
    (_PLAN_PREFIX_GLOBAL_VALIDE, 'valide', 'VAL-'),
]

# #763 — plans « composites » : dans un même plan, des actions aux réglages
# différents. Chaque action reprend le contenu d'une action type (`modele`) ;
# son libellé dit ce qui la distingue, pour s'y retrouver en recette.
_PLAN_COMPOSITE_PROG = 'Ventilation composite — programmation'
_PLAN_COMPOSITE_SUIVI = 'Ventilation composite — suivi'
_CODE_COMPOSITE = 'COMPO'
_CODE_COMPOSITE_SUIVI = 'COMPO-VAL'

# Programmation (brouillon) : tous les modes, coûts détaillés ou non, coût
# salarial calculé ou saisi, programmation annuelle ou globale.
# (suffixe, modèle, mode, coûts détaillés, salarial auto, global, libellé)
_COMPOSITE_PROG = [
    ('P1', 'CS1', 'none', False, True, False, 'aucune ventilation, enveloppe annuelle'),
    ('P2', 'IP1', 'none', True, True, False, 'aucune ventilation, coûts détaillés'),
    ('P3', 'PA1', 'by_org', False, True, False, 'par organisme, enveloppes'),
    ('P4', 'IP1', 'by_org', True, False, False,
     'par organisme, coûts détaillés, coût salarial saisi'),
    ('P5', 'CS1', 'by_type', False, True, True, 'par type de budget, programmation globale'),
    ('P6', 'PA1', 'by_org_type', False, True, False, 'par organisme et type de budget'),
    ('P7', 'IP1', 'by_type_poste', True, True, True,
     'par type de budget et type de poste, programmation globale'),
    ('P8', 'CS1', 'by_org_type_poste', True, False, False,
     'ventilation maximale, coût salarial saisi'),
    # #773 — coûts détaillés sans déclinaison par type de poste : temps total
    # unique, coût salarial saisi (pas de coût jour).
    ('P9', 'IP1', 'none', True, False, False,
     'aucune ventilation, coûts détaillés sans type de poste'),
]
# #773 — actions dont la case « Déclinaison par type de poste » reste décochée
# malgré des coûts détaillés.
_COMPOSITE_SANS_POSTE = {'P9'}

# Suivi (plan validé) : réglages du suivi différents de la programmation
# (#741 / #760 / #722), années saisies, partielles et non saisies.
# (suffixe, modèle, mode, coûts détaillés, salarial auto, réglages du suivi, libellé)
_COMPOSITE_SUIVI = [
    ('S1', 'CS1', 'none', False, True, {'declinaison_par_poste_realise': True},
     'temps réalisé par poste, non décliné à la programmation'),
    ('S2', 'IP1', 'by_type', False, True, {
        'declinaison_par_type_cout_realise': True,
        'declinaison_par_poste_realise': True,
        'cout_salarial_auto_realise': True,
    }, 'coûts détaillés au seul suivi'),
    ('S3', 'CS1', 'by_org_type_poste', True, True, {'cout_salarial_auto_realise': False},
     'coût salarial réalisé saisi'),
    # #761 — ni réglage ni suivi : la saisie du suivi propose ceux du 1er
    # suivi saisi du plan (S1).
    ('S4', 'PA1', 'by_org', False, True, None, 'suivi à saisir, réglages proposés'),
]
# Suivi saisi, par ancienneté de l'année : année − 2 complète, année − 1
# partielle, année en cours entamée ; S4 n'a aucun suivi.
_COMPOSITE_SUIVI_SAISI = {2: {'S1', 'S2', 'S3'}, 1: {'S1', 'S2'}, 0: {'S1'}}

_ORG_MODES = ('by_org', 'by_org_type', 'by_org_type_poste')
_TYPE_MODES = ('by_type', 'by_org_type', 'by_type_poste', 'by_org_type_poste')

# Mode dont les actions saisissent le coût salarial à la main (#600) plutôt que
# de le laisser calculer depuis les jours × coût jour. Sert de support de recette
# à la reprise du paramétrage d'une action à l'autre (#641).
_MODE_SALAIRE_MANUEL = 'by_org_type_poste'

# Préfixe des codes d'action de ce seeder. `RealisationsSeeder` s'en sert pour
# laisser ces actions tranquilles : leur suivi est posé ici, cohérent avec le
# mode de ventilation (ce que la distribution générique ne sait pas faire).
VENTILATION_OP_CODE_PREFIX = 'CAM-VENT-'

# Postes du plan (aucun nominatif, RGPD — cf. #560). L'organisme est désigné par
# sa place dans les gestionnaires du site : « principal » = 1er, « secondaire »
# = 2e. Un poste prestataire porte un organisme saisi librement et pas de coût
# jour (coût forfaitaire, facturé en « prestataire »).
# (clé, org, nombre, ETP total, fonction, coût jour)
_POSTES = [
    ('conservateur', 'principal', 1, '1.00', 'Conservateur', '300.00'),
    ('garde', 'principal', 2, '2.00', 'Garde-technicien', '250.00'),
    ('stagiaire', 'secondaire', 3, '1.50', 'Stagiaire', '80.00'),
    ('benevoles', 'principal', 10, '0.50', 'Bénévole', '0.00'),
    ('prestataire', None, 1, None, 'Prestataire', None),
]

# Type de poste déduit du libellé de la fonction (#596), comme dans rh_seeder.
_TYPE_PAR_LIBELLE = [
    ('stagiaire', Fonction.TYPE_STAGIAIRE),
    ('bénévole', Fonction.TYPE_BENEVOLE),
    ('prestataire', Fonction.TYPE_PRESTATAIRE),
    ('partenaire', Fonction.TYPE_PARTENAIRE),
]
_NON_FINANCEES = {'bénévole', 'partenaire'}

_FONCT = CategorieDepense.FONCTIONNEMENT
_INVEST = CategorieDepense.INVESTISSEMENT
_BENEVOLAT = CategorieDepense.BENEVOLAT_PARTENARIAT

# Les 3 actions du plan. `annees` = (offset début, offset fin) dans la période
# du plan. `rh` = (poste, jours/an, catégorie de dépense). `couts` = composants
# de coût annuels, par organisme porteur.
_ACTIONS = [
    {
        'suffix': 'CS1',
        'cat': 'CS',
        'prio': 'PRIORITE_1',
        'libelle': 'Suivi annuel des habitats humides',
        'description': "Cartographie et relevés phytosociologiques annuels des "
                       "habitats humides, sur les mêmes placettes permanentes.",
        'annees': (0, 4),
        'freq': (1, 'an'),
        'mens': {"5": True, "6": True, "7": True},
        'operateurs': 'Conservateur, garde-technicien, stagiaire',
        'partenaires': 'Tour du Valat, CBN méditerranéen',
        'financeurs': "Agence de l'eau, Région",
        'finances': [("Agence de l'eau — contrat de milieu", 'ETAT'),
                     ("Région — dotation annuelle", 'REGION')],
        'rh': [
            ('conservateur', '5', _FONCT),
            ('stagiaire', '20', _FONCT),
            ('benevoles', '6', _BENEVOLAT),
        ],
        'couts': {
            'principal': {
                'cout_prestataire': '2500',
                'autre_cout': '800',
                'autre_cout_commentaire': 'Frais de déplacement et analyses',
            },
            'secondaire': {
                'cout_stage': '1200',
            },
        },
        # #642 — l'action CS porte un suivi et ses protocoles : sans eux, la
        # section « Protocole & objectifs » de la fiche action (et son export
        # Excel, variante « Action CS ») reste vide et ne montre rien à recetter.
        'suivi': {
            'intitule': 'Suivi des habitats humides sur placettes permanentes',
            'objectif_principal': 'OBJ_ETAT_CONSERVATION',
            'cibles_principales': 'HABITATS_VEGETATIONS',
            'cible_secondaire': 'Végétations amphibies et prairies humides',
            'habitat_ref': 'Prairies humides méditerranéennes (Molinio-Holoschoenion)',
            'taxon_taxref': '',
            'statut': 'EN_COURS',
            'type_action': 'CS.8.3',
            'frequence': (1, 'an'),
            'outil_bancarisation': 'BDD_INTERNE',
            'outil_saisie': 'ADAPTE',
            'transmission_donnee': True,
            'commentaires': "Placettes permanentes relevées chaque année à la "
                            "même période, par les mêmes opérateurs.",
            'protocoles': [
                {
                    'standardise': True,
                    'nom': 'Relevés phytosociologiques (sigmatiste)',
                    'cd_protocole_campanule': 3,
                    'description': "Relevés de végétation sur placettes permanentes, "
                                   "selon la méthode phytosociologique sigmatiste.",
                    'objectif': "Suivre l'évolution de la composition floristique "
                                "et l'état de conservation des habitats humides.",
                    'periode': 'Mai à juillet',
                    'respect': True,
                },
                {
                    'standardise': False,
                    'nom': 'Cartographie des habitats par photo-interprétation',
                    'description': "Photo-interprétation des orthophotos annuelles, "
                                   "vérifiée par des points de contrôle terrain.",
                    'objectif': "Actualiser la surface des habitats humides en bon "
                                "état de conservation.",
                    'periode': 'Septembre',
                    'respect': False,
                    'justification': "Adapté à la taille du site : la grille "
                                     "d'échantillonnage nationale est trop lâche ici.",
                    'nb_etp_cycle': '0.25',
                },
            ],
        },
    },
    {
        'suffix': 'IP1',
        'cat': 'IP',
        'prio': 'PRIORITE_1',
        'libelle': 'Restauration hydraulique des annexes du marais',
        'description': "Travaux de curage et de reconnexion des annexes "
                       "hydrauliques, avec pose de deux ouvrages de régulation.",
        'annees': (0, 3),
        'freq': (1, 'an'),
        'mens': {"9": True, "10": True, "11": True},
        'operateurs': 'Garde-technicien, entreprise de travaux',
        'partenaires': 'Syndicat mixte du delta',
        'financeurs': "Agence de l'eau, FEDER",
        'finances': [("FEDER — axe biodiversité", 'EUROPE'),
                     ("Département — travaux hydrauliques", 'DEPARTEMENT')],
        'rh': [
            ('conservateur', '3', _FONCT),
            ('garde', '15', _INVEST),
            ('benevoles', '4', _BENEVOLAT),
        ],
        'couts': {
            'principal': {
                'autre_cout': '500',
                'autre_cout_commentaire': 'Consommables de chantier',
                'cout_prestataire_invest': '12000',
                'autre_cout_invest': '3000',
                'autre_cout_invest_commentaire': "Ouvrages de régulation",
            },
        },
    },
    {
        'suffix': 'PA1',
        'cat': 'PA',
        'prio': 'PRIORITE_2',
        'libelle': 'Animations et sorties nature grand public',
        'description': "Programme annuel de sorties guidées et d'ateliers "
                       "scolaires autour des zones humides.",
        'annees': (1, 4),
        'freq': (6, 'an'),
        'mens': {"3": True, "4": True, "5": True, "6": True, "9": True, "10": True},
        'operateurs': 'Garde-technicien, stagiaire, bénévoles',
        'partenaires': 'Écoles du territoire, association locale',
        'financeurs': 'Commune, Région',
        'finances': [("Commune — convention d'animation", 'COMMUNE')],
        'rh': [
            ('garde', '8', _FONCT),
            ('stagiaire', '10', _FONCT),
            ('benevoles', '12', _BENEVOLAT),
        ],
        'couts': {
            'principal': {
                'cout_prestataire': '1500',
                'autre_cout': '400',
                'autre_cout_commentaire': 'Impression des supports',
            },
            'secondaire': {
                'cout_stage': '600',
            },
        },
    },
]

# Suivi de réalisation : niveau + ratio appliqué au prévisionnel, par ancienneté
# de l'année. Les années futures ne sont pas suivies.
_REALISATION_PAR_ANNEE_MNEMO = (
    ('TERMINE', Decimal('0.95')), ('PARTIEL', Decimal('0.55')), ('EN_COURS', Decimal('0.40')),
)

_REALISATION_PAR_ANNEE = [
    ('TERMINE', Decimal('0.95')),   # année courante − 2
    ('PARTIEL', Decimal('0.55')),   # année courante − 1
    ('EN_COURS', Decimal('0.40')),  # année courante
]

# Chaîne enjeu → OLT → NE → indicateur → métrique, identique sur les 6 plans.
_ENJEU = {
    'libelle': 'Habitats humides et fonctionnement hydraulique',
    'court': 'Habitats humides',
    'olt': "Maintenir en bon état de conservation les habitats humides du site",
    'ne': "Surface d'habitats humides en bon état ≥ 120 ha",
    'indicateur': "Surface d'habitats humides en bon état de conservation",
    'metrique': 'Surface en bon état (ha)',
    'unite': 'ha',
    'cible': '≥ 120 ha',
    'mesures': ['112', '116', '119'],  # une par année écoulée (2 passées + courante)
    # #727 — grille de scores (croissante) : les mesures tombent en « Moyen »
    # puis « Bon », de quoi remplir la grille de résultat de la fiche de suivi.
    'grille': {
        'score_1_sup': 80, 'score_2_inf': 80, 'score_2_sup': 100,
        'score_3_inf': 100, 'score_3_sup': 115, 'score_4_inf': 115,
        'score_4_sup': 120, 'score_5_inf': 120,
    },
}

_COUT_FIELDS = (
    'cout_stage', 'cout_prestataire', 'autre_cout',
    'cout_prestataire_invest', 'autre_cout_invest',
)


def _dec(value) -> Decimal:
    """Décimal tolérant : None / '' → 0."""
    if value in (None, ''):
        return Decimal('0')
    return Decimal(str(value))


def _q(value: Decimal) -> Decimal:
    return value.quantize(Decimal('0.01'))


def _sans_invest(action: dict) -> dict:
    """
    #735 (retour 21/10) — sans type de budget, ni le budget ni le temps de
    travail ne distinguent l'investissement : tout passe en fonctionnement.
    Les montants sont inchangés, seule leur catégorie l'est.
    """
    couts = {}
    for org_key, c in action['couts'].items():
        c = dict(c)
        for invest, fonct in (('cout_prestataire_invest', 'cout_prestataire'),
                              ('autre_cout_invest', 'autre_cout')):
            if c.get(invest):
                c[fonct] = str(_dec(c.get(fonct)) + _dec(c.pop(invest)))
            c.pop(invest, None)
        if c.get('autre_cout_invest_commentaire') and not c.get('autre_cout_commentaire'):
            c['autre_cout_commentaire'] = c['autre_cout_invest_commentaire']
        c.pop('autre_cout_invest_commentaire', None)
        couts[org_key] = c
    rh = [(cle, jours, _FONCT if cat == _INVEST else cat) for cle, jours, cat in action['rh']]
    return {**action, 'couts': couts, 'rh': rh}


class VentilationPlansSeeder(BaseSeeder):
    """Crée 1 plan de gestion par mode de ventilation, entièrement programmé."""

    name = 'ventilation_plans'
    dependencies = ['plans']

    # ------------------------------------------------------------------ utils

    def _nomenclature(self, type_mnemonique: str, mnemonique: str):
        return Nomenclature.objects.filter(
            id_type__mnemonique=type_mnemonique, mnemonique=mnemonique,
        ).order_by('-actif', 'id_nomenclature').first()

    def _fonction(self, libelle: str) -> Fonction:
        fonction = Fonction.objects.filter(libelle__iexact=libelle).first()
        if fonction:
            return fonction
        key = libelle.lower()
        type_poste = next(
            (t for needle, t in _TYPE_PAR_LIBELLE if needle in key),
            Fonction.TYPE_SALARIE,
        )
        return Fonction.objects.create(
            libelle=libelle,
            type_poste=type_poste,
            finance_par_defaut=key not in _NON_FINANCEES,
            is_socle=False,
        )

    # ------------------------------------------------------------------- seed

    def seed(self) -> dict:
        self.log_header('Plans « Ventilation » (1 par mode de ventilation)')

        users = self.context.require('users')
        admin = users[0] if users else None

        site = Site.objects.filter(nom_site__icontains=_SITE_KEYWORD).first()
        if not site:
            self.log(f'Site « {_SITE_KEYWORD} » introuvable — seeder ignoré.', 'WARNING')
            return {}

        # Gestionnaires du site, principal en tête : ce sont eux que le
        # formulaire propose pour la ventilation par organisme.
        organismes = [
            cor.uuid_og
            for cor in CorOgSite.objects.filter(id_site=site)
            .select_related('uuid_og')
            .order_by('-principal', 'uuid_og__nom_organisme')
        ]
        if not organismes:
            self.log(
                f'Aucun organisme gestionnaire sur « {site.nom_site} » — '
                'les modes ventilés par organisme seraient vides, seeder ignoré.',
                'WARNING',
            )
            return {}
        org_map = {
            'principal': organismes[0],
            'secondaire': organismes[1] if len(organismes) > 1 else organismes[0],
        }

        nomenclatures = self._load_nomenclatures()
        if not nomenclatures:
            return {}

        current_year = date.today().year
        annee_debut, annee_fin = current_year - 2, current_year + 2
        years = list(range(annee_debut, annee_fin + 1))

        plans: List[PlanGestion] = []
        nb_ops = 0
        for prefixe, statut, code_variante, suivi_saisi in _VARIANTES:
            for mode, libelle_mode, code_suffix in _MODES:
                plan = self._create_plan(
                    prefixe, statut, libelle_mode, site, admin, users,
                    annee_debut, annee_fin, nomenclatures,
                )
                postes = self._create_postes(plan, org_map)
                metrique = self._create_arborescence(plan, admin, years, nomenclatures)
                for action in _ACTIONS:
                    op = self._create_operation(
                        plan, prefixe, action, f'{code_variante}{code_suffix}', site,
                        metrique, admin, years, nomenclatures,
                    )
                    self._program_operation(
                        op, action, mode, postes, org_map, years, current_year,
                        admin, nomenclatures, suivi_saisi,
                    )
                    nb_ops += 1
                plans.append(plan)
                self.log_item('plan', f'{plan.nom} ({len(_ACTIONS)} actions, {len(years)} années)')

        # #735 — programmation globale sur la période.
        libelle_global = next(lib for m, lib, _s in _MODES if m == _MODE_GLOBAL)
        for prefixe, statut, code_variante in _VARIANTES_GLOBAL:
            plan = self._create_plan(
                prefixe, statut, libelle_global, site, admin, users,
                annee_debut, annee_fin, nomenclatures,
            )
            postes = self._create_postes(plan, org_map)
            metrique = self._create_arborescence(plan, admin, years, nomenclatures)
            for action in _ACTIONS:
                op = self._create_operation(
                    plan, prefixe, action, f'{code_variante}{_CODE_GLOBAL}', site,
                    metrique, admin, years, nomenclatures,
                )
                self._program_operation(
                    op, action, _MODE_GLOBAL, postes, org_map, years, current_year,
                    admin, nomenclatures, None,
                )
                self._globaliser(op)
                nb_ops += 1
            plans.append(plan)
            self.log_item('plan', f'{plan.nom} ({len(_ACTIONS)} actions programmées globalement)')

        # #763 — plans composites : réglages mélangés dans un même plan.
        modeles = {a['suffix']: a for a in _ACTIONS}
        composites = [
            (_PLAN_COMPOSITE_PROG, 'draft', _CODE_COMPOSITE, None, [
                (suffixe, modeles[modele], mode, {
                    'decl': decl, 'auto': auto, 'globale': glob,
                    'poste': suffixe not in _COMPOSITE_SANS_POSTE,
                }, libelle)
                for suffixe, modele, mode, decl, auto, glob, libelle in _COMPOSITE_PROG
            ]),
            (_PLAN_COMPOSITE_SUIVI, 'valide', _CODE_COMPOSITE_SUIVI, _COMPOSITE_SUIVI_SAISI, [
                (suffixe, modeles[modele], mode, {'decl': decl, 'auto': auto, 'suivi': suivi},
                 libelle)
                for suffixe, modele, mode, decl, auto, suivi, libelle in _COMPOSITE_SUIVI
            ]),
        ]
        for nom, statut, code, suivi_saisi, actions in composites:
            plan = self._create_plan(
                nom, statut, '', site, admin, users, annee_debut, annee_fin, nomenclatures,
                commentaire=(
                    "Plan de démonstration (#763) : chaque action a ses propres "
                    "réglages de ventilation, indiqués dans son libellé. Les totaux "
                    "ne sont pas comparables à ceux des plans « Ventilation — … »."
                ),
            )
            postes = self._create_postes(plan, org_map)
            metrique = self._create_arborescence(plan, admin, years, nomenclatures)
            for suffixe, modele, mode, reglages, libelle in actions:
                action = {
                    **modele, 'suffix': suffixe,
                    'libelle': f"{modele['libelle']} — {libelle}",
                }
                op = self._create_operation(
                    plan, nom, action, code, site, metrique, admin, years, nomenclatures,
                )
                self._program_operation(
                    op, action, mode, postes, org_map, years, current_year,
                    admin, nomenclatures, suivi_saisi, reglages,
                )
                if reglages.get('globale'):
                    self._globaliser(op)
                nb_ops += 1
            plans.append(plan)
            self.log_item('plan', f'{plan.nom} ({len(actions)} actions aux réglages différents)')

        for op in Operation.objects.filter(code_operation__startswith=VENTILATION_OP_CODE_PREFIX):
            self._financer(op)

        self._ajuster_planification(plans, admin, current_year)

        self.log_summary(len(plans), 'plans « Ventilation » créés (brouillons + validés)')
        self.log_summary(nb_ops, 'actions programmées (budget + RH + suivi)')
        self.context.set('ventilation_plans', plans)
        return {'ventilation_plans': plans}

    def _load_nomenclatures(self) -> Dict:
        """Charge les nomenclatures nécessaires ; None si l'une manque."""
        noms = {
            'cat_enjeu': self._nomenclature('CATEGORIE_ENJEU', 'ENJEU'),
            'type_ind': self._nomenclature('TYPE_INDICATEUR', 'ETAT'),
            'type_met': self._nomenclature('TYPE_METRIQUE', 'NUMERIQUE'),
            'type_doc': self._nomenclature('TYPE_DOCUMENT_PLAN', 'PLAN_INITIAL')
            or Nomenclature.objects.filter(mnemonique='PLAN_INITIAL').first(),
        }
        if not all((noms['cat_enjeu'], noms['type_ind'], noms['type_met'])):
            self.log(
                'Nomenclatures de base manquantes (CATEGORIE_ENJEU / '
                'TYPE_INDICATEUR / TYPE_METRIQUE) — seeder ignoré.',
                'WARNING',
            )
            return {}
        noms['importance'] = {
            mn: self._nomenclature('IMPORTANCE_ENJEU', mn)
            for mn in ('PRIORITE_1', 'PRIORITE_2')
        }
        noms['priorite_op'] = {
            mn: self._nomenclature('PRIORITE_OPERATION', mn)
            for mn in ('PRIORITE_1', 'PRIORITE_2')
        }
        noms['cat_reserve'] = {
            code: self._nomenclature('CATEGORIE_ACTION_RESERVE', code)
            for code in ('CS', 'IP', 'PA')
        }
        # #588 — le type d'action est obligatoire dans le formulaire : les
        # actions seedées doivent en porter un, sinon leur fiche est
        # inéditable (formulaire invalide dès l'ouverture).
        noms['type_action'] = {
            cat: self._nomenclature('TYPE_ACTION', mn)
            # #763 — l'action CS prend le type de son suivi (#715).
            for cat, mn in (('CS', 'CS.8.3'), ('IP', 'IP.2.8'), ('PA', 'CO.1.1'))
        }
        noms['finance'] = {
            code: self._nomenclature('CATEGORIE_FINANCE', code)
            for code in ('ETAT', 'REGION', 'DEPARTEMENT', 'EUROPE', 'COMMUNE')
        }
        noms['niveaux'] = {
            mn: self._nomenclature('NIVEAU_REALISATION', mn)
            for mn in ('TERMINE', 'PARTIEL', 'EN_COURS')
        }
        # #642 — statut du suivi porté par l'action CS.
        noms['statut_suivi'] = {
            mn: self._nomenclature('STATUT_SUIVI', mn)
            for mn in ('EN_COURS', 'TERMINE', 'A_VENIR')
        }
        return noms

    # ------------------------------------------------------------------ plans

    def _create_plan(self, prefixe, statut, libelle_mode, site, admin, users,
                     annee_debut, annee_fin, nomenclatures, commentaire=None) -> PlanGestion:
        """
        Plan porté par le site de démonstration : en brouillon (fiche action
        éditable) ou validé (suivi en cours de saisie, #720).
        """
        plan, _ = PlanGestion.objects.update_or_create(
            nom=f'{prefixe}{libelle_mode}',
            defaults={
                'annee_debut': annee_debut,
                'annee_fin': annee_fin,
                'rang': 1,
                'version': '1',
                'statut': statut,
                'surface': Decimal(str(site.surf_off)) if site.surf_off else None,
                'id_type_document': nomenclatures.get('type_doc'),
                'redacteur_nom': 'Jeu de démonstration CICADA',
                'commentaire': commentaire or (
                    "Plan de démonstration : toutes les actions utilisent le mode "
                    f"de ventilation « {libelle_mode} ». Les 6 plans « Ventilation "
                    "— … » portent le même contenu (mêmes jours, mêmes coûts) : "
                    "seul le stockage de la donnée budgétaire change, les totaux "
                    "affichés doivent donc être identiques d'un plan à l'autre."
                    + (
                        " Plan validé : la programmation est figée et le suivi est "
                        "en cours de saisie (année en cours entamée, suivi de "
                        "l'animation de l'an dernier à compléter)."
                        if statut != 'draft' else ''
                    )
                ),
                'id_utilisateur_ajout': admin,
                'id_utilisateur_maj': admin,
            },
        )
        CorSitePg.objects.get_or_create(
            site=site, plan_de_gestion=plan, defaults={'rang': 1},
        )
        # Référents : super admin + admin organisme, plus un utilisateur simple
        # comme membre (permet de tester les vues en lecture seule).
        membres = [(u, i < 2) for i, u in enumerate(users[:3])]
        referents = []
        for user, is_referent in membres:
            CorRolePlan.objects.update_or_create(
                id_role=user, plan_de_gestion=plan,
                defaults={'referent': is_referent},
            )
            if is_referent:
                referents.append(user)
        plan.referents.set(referents)
        return plan

    def _create_postes(self, plan, org_map) -> Dict[str, Poste]:
        """Postes du plan (identiques d'un plan à l'autre)."""
        Poste.objects.filter(id_pg=plan).delete()
        postes = {}
        for cle, org_key, nombre, etp, fonction, cout_jour in _POSTES:
            poste = Poste.objects.create(
                id_pg=plan,
                id_organisme=org_map[org_key] if org_key else None,
                organisme_libre='' if org_key else "Bureau d'études Hydro-Concept",
                nombre=nombre,
                etp=Decimal(etp) if etp else None,
                cout_jour=Decimal(cout_jour) if cout_jour else None,
            )
            PosteFonction.objects.create(
                id_poste=poste, id_fonction=self._fonction(fonction),
            )
            postes[cle] = poste
        return postes

    def _create_arborescence(self, plan, admin, years, nomenclatures) -> Metrique:
        """Enjeu → OLT → NE → indicateur → métrique + mesures des années écoulées."""
        enjeu, _ = Enjeu.objects.update_or_create(
            id_pg=plan, libelle=_ENJEU['libelle'],
            defaults={
                'id_categorie': nomenclatures['cat_enjeu'],
                'intitule_court': _ENJEU['court'],
                'rang': 1,
                'id_importance': nomenclatures['importance'].get('PRIORITE_1'),
                'categorie_ecologique': True,
                'habitat': True,
                'description': "Enjeu de démonstration servant de support aux "
                               "actions de test de la ventilation budgétaire.",
                'id_utilisateur_ajout': admin,
            },
        )
        olt, _ = ObjectifLongTerme.objects.update_or_create(
            id_enjeu=enjeu, libelle=_ENJEU['olt'],
            defaults={'id_utilisateur_ajout': admin},
        )
        ne, _ = NiveauExigence.objects.update_or_create(
            id_olt=olt, libelle=_ENJEU['ne'],
            defaults={'id_utilisateur_ajout': admin},
        )
        indicateur, _ = Indicateur.objects.update_or_create(
            id_ne=ne, nom_indicateur=_ENJEU['indicateur'],
            defaults={
                'type_indicateur': nomenclatures['type_ind'],
                'id_utilisateur_ajout': admin,
            },
        )
        metrique, _ = Metrique.objects.update_or_create(
            id_indicateur=indicateur, nom_metrique=_ENJEU['metrique'],
            defaults={
                'type_metrique': nomenclatures['type_met'],
                'unite': _ENJEU['unite'],
                'sens_variation': 'CROISSANT',
                'etat_reference': _ENJEU['cible'],
                'id_utilisateur_ajout': admin,
                **_ENJEU['grille'],
            },
        )
        for offset, valeur in enumerate(_ENJEU['mesures']):
            Mesure.objects.update_or_create(
                id_metrique=metrique, date_mesure=date(years[offset], 6, 15),
                defaults={
                    'valeur': valeur,
                    'commentaire': 'Mesure de démonstration (seed ventilation).',
                    'id_utilisateur_ajout': admin,
                },
            )
        return metrique

    # --------------------------------------------------------------- actions

    def _create_operation(self, plan, prefixe, action, code_suffix, site, metrique,
                          admin, years, nomenclatures) -> Operation:
        code = f"{VENTILATION_OP_CODE_PREFIX}{code_suffix}-{action['suffix']}"
        debut, fin = action['annees']
        op, _ = Operation.objects.update_or_create(
            code_operation=code,
            defaults={
                'libelle': action['libelle'],
                'description': action['description'],
                'id_priorite': nomenclatures['priorite_op'].get(action['prio']),
                'id_categorie_action_reserve': nomenclatures['cat_reserve'].get(action['cat']),
                'id_type_action': nomenclatures['type_action'].get(action['cat']),
                'annee_min': years[debut],
                'annee_max': years[fin],
                'frequence_nombre': action['freq'][0],
                'frequence_unite': action['freq'][1],
                'operateurs': action['operateurs'],
                'partenaires': action['partenaires'],
                'financeurs': action['financeurs'],
                'programmation_mensuelle_defaut': action['mens'],
                'id_utilisateur_ajout': admin,
            },
        )
        if not op.geom:
            op.geom = make_operation_geom(code, len(code))
            op.save(update_fields=['geom'])
        self._create_suivi(op, plan, prefixe, action, admin, nomenclatures)
        CorOperationMetrique.objects.get_or_create(id_operation=op, id_metrique=metrique)
        CorOperationSite.objects.get_or_create(id_operation=op, id_site=site)
        # #792 — l'action IP (entretien) a un type complémentaire, l'animation
        # (PA) : le type principal reste celui du Bilan et des totaux.
        if action['cat'] == 'IP' and nomenclatures['type_action'].get('PA'):
            CorOperationTypeAction.objects.get_or_create(
                id_operation=op, id_type_action=nomenclatures['type_action']['PA'],
                defaults={'ordre': 0})
        # #790 — financeurs du plan (même nom + même catégorie = un seul) ;
        # montants posés après la programmation (``_financer``).
        for libelle, categorie in action['finances']:
            financeur = Financeur.pour(plan, libelle, nomenclatures['finance'].get(categorie))
            FinanceOperation.objects.update_or_create(
                id_operation=op, libelle=libelle,
                defaults={'id_categorie': financeur.id_categorie, 'id_financeur': financeur},
            )
        return op

    @staticmethod
    def _financer(op) -> None:
        """#790 — montant prévu par financeur (le budget prévu de l'action,
        réparti 60 / 40, au dernier le reste) et réalisé annuel : la même part
        du budget réalisé de chaque année suivie (niveau × prévu / nb années)."""
        from apps.plans.financeurs import budget_prevu

        lignes = list(op.finances.order_by('id_finance_operation'))
        if not lignes:
            return
        budget = budget_prevu(op).quantize(Decimal('1'))
        parts = [Decimal('0.6'), Decimal('0.4')] if len(lignes) == 2 else [Decimal(1)]
        reste = budget
        for i, fin in enumerate(lignes):
            montant = reste if i == len(lignes) - 1 else (budget * parts[i]).quantize(Decimal('1'))
            reste -= montant
            fin.montant = montant
            fin.save(update_fields=['montant'])
        annees = OperationAnnee.objects.filter(id_operation=op).count() or 1
        for real in RealisationOperationAnnee.objects.filter(
                id_operation_annee__id_operation=op).select_related('id_operation_annee'):
            ratio = dict(_REALISATION_PAR_ANNEE_MNEMO).get(
                getattr(real.id_niveau_realisation, 'mnemonique', None), Decimal('0'))
            for fin in lignes:
                RealisationFinanceur.objects.update_or_create(
                    id_realisation_operation_annee=real, id_financeur=fin.id_financeur,
                    defaults={'montant': (fin.montant / annees * ratio).quantize(Decimal('1'))},
                )

    def _create_suivi(self, op, plan, prefixe, action, admin, nomenclatures) -> None:
        """
        #642 — Suivi/inventaire + protocoles de l'action CS.

        Recréé à chaque passage (les protocoles sont en M2M sans clé naturelle) :
        c'est la seule façon de rester idempotent sans accumuler des doublons.
        """
        config = action.get('suivi')
        if not config:
            return
        ancien = op.id_suivi
        suivi = SuiviInventaire.objects.create(
            intitule=(f"{config['intitule']} — {plan.nom.replace(prefixe, '')}"
                      if plan.nom != prefixe
                      else f"{config['intitule']} — {plan.nom} ({action['suffix']})"),
            id_pg=plan,
            integre_plan_gestion=True,
            suit_indicateur=True,
            type_indicateur='ETAT',
            objectif_principal=config['objectif_principal'],
            cibles_principales=config['cibles_principales'],
            cible_secondaire=config.get('cible_secondaire', ''),
            habitat_ref=config.get('habitat_ref', ''),
            taxon_taxref=config.get('taxon_taxref', ''),
            date_lancement_suivi=date(op.annee_min, 5, 15) if op.annee_min else None,
            id_statut=nomenclatures['statut_suivi'].get(config['statut']),
            id_type_action=self._nomenclature('TYPE_ACTION', config['type_action']),
            frequence_nombre=config['frequence'][0],
            frequence_unite=config['frequence'][1],
            outil_bancarisation=config.get('outil_bancarisation', ''),
            outil_saisie=config.get('outil_saisie', ''),
            transmission_donnee=config.get('transmission_donnee'),
            commentaires=config.get('commentaires', ''),
            id_utilisateur_ajout=admin,
        )
        for pr in config['protocoles']:
            protocole = Protocole.objects.create(
                protocole_dans_campanule=pr['standardise'],
                protocole_campanule_nom=pr['nom'] if pr['standardise'] else '',
                cd_protocole_campanule=pr.get('cd_protocole_campanule'),
                nom_protocole='' if pr['standardise'] else pr['nom'],
                nb_etp_cycle=Decimal(pr['nb_etp_cycle']) if pr.get('nb_etp_cycle') else None,
                respect_protocole=pr['respect'],
                justification_non_respect=pr.get('justification', ''),
                description_protocole=pr['description'],
                objectif_protocole=pr['objectif'],
                periode_echantillonnage=pr['periode'],
                id_utilisateur_ajout=admin,
            )
            suivi.protocoles.add(protocole)
        op.id_suivi = suivi
        op.est_suivi_existant = False
        op.save(update_fields=['id_suivi', 'est_suivi_existant'])
        if ancien is not None:
            Protocole.objects.filter(suivis=ancien).delete()
            ancien.delete()

    # ------------------------------------------------------- coûts par action

    def _salarial(self, action, postes) -> Dict[str, Dict[str, Decimal]]:
        """
        Coût salarial annuel de l'action, par organisme du poste et par
        catégorie de dépense : Σ jours × coût jour. Le bénévolat est valorisé en
        jours seulement, jamais en euros.
        """
        totaux: Dict[str, Dict[str, Decimal]] = {}
        for cle, jours, categorie in action['rh']:
            if categorie == _BENEVOLAT:
                continue
            poste = postes[cle]
            org_key = self._org_key_of_poste(cle)
            cout = _dec(poste.cout_jour) * _dec(jours)
            totaux.setdefault(org_key, {_FONCT: Decimal('0'), _INVEST: Decimal('0')})
            totaux[org_key][categorie] += cout
        return totaux

    @staticmethod
    def _org_key_of_poste(cle_poste: str) -> str:
        for cle, org_key, *_ in _POSTES:
            if cle == cle_poste:
                return org_key or 'principal'
        return 'principal'

    def _org_totaux(self, action, postes) -> Dict[str, Dict[str, Decimal]]:
        """
        Enveloppes fonctionnement / investissement d'une année, par organisme.

        C'est la source unique des montants : les modes ventilés par organisme
        les stockent tels quels, les modes globaux en stockent la somme, et les
        modes « + type de poste » stockent leurs composants (le total se
        recalcule alors à l'identique).
        """
        salarial = self._salarial(action, postes)
        totaux: Dict[str, Dict[str, Decimal]] = {}

        def cell(org_key):
            return totaux.setdefault(
                org_key, {'fonct': Decimal('0'), 'invest': Decimal('0')},
            )

        for org_key, par_categorie in salarial.items():
            c = cell(org_key)
            c['fonct'] += par_categorie[_FONCT]
            c['invest'] += par_categorie[_INVEST]
        for org_key, couts in action['couts'].items():
            c = cell(org_key)
            c['fonct'] += (_dec(couts.get('cout_stage'))
                           + _dec(couts.get('cout_prestataire'))
                           + _dec(couts.get('autre_cout')))
            c['invest'] += (_dec(couts.get('cout_prestataire_invest'))
                            + _dec(couts.get('autre_cout_invest')))
        return totaux

    # ------------------------------------------------- programmation annuelle

    def _program_operation(self, op, action, mode, postes, org_map, years,
                           current_year, admin, nomenclatures,
                           suivi_saisi=None, reglages=None) -> None:
        """
        Programme l'action année par année selon son mode de ventilation.

        `reglages` (plans composites, #763) remplace les réglages déduits du
        mode : `decl` (déclinaison par type de coût), `auto` (coût salarial
        calculé) et `suivi` (réglages propres au suivi, #741 / #760).
        """
        reglages = reglages or {}
        # #735 — sans type de budget, pas d'investissement (budget ni temps).
        if mode not in _TYPE_MODES:
            action = _sans_invest(action)
        op.ventilation_mode = mode
        # #600 — le détail des coûts (salarial / stage / prestataire / autres)
        # n'est saisi que dans les modes « + type de poste » de ce jeu d'essai :
        # les deux autres modes par type de budget stockent des enveloppes, la
        # case doit donc rester décochée pour afficher ce qui est enregistré.
        op.declinaison_par_type_cout = reglages.get(
            'decl', mode in Operation.VENTILATION_POSTE_MODES)
        # Temps décliné par poste : forcé en « + type de poste » ; les actions
        # composites à coûts détaillés cochent aussi la case (coût salarial
        # calculé depuis le coût jour des postes), sauf avis contraire (#773).
        op.declinaison_par_poste = (mode in Operation.VENTILATION_POSTE_MODES
                                    or (op.declinaison_par_type_cout
                                        and reglages.get('poste', True)))
        # #600/#641 — le mode de ventilation maximale sert aussi de démonstration
        # du coût salarial SAISI À LA MAIN : c'est le seul réglage du tableau
        # budgétaire qui n'était couvert par aucun plan du jeu d'essai, et donc
        # la seule façon de vérifier qu'une nouvelle action reprend bien les 3
        # réglages de la dernière action saisie (#641). Le montant stocké est
        # exactement celui que le mode automatique calculerait (jours × coût
        # jour) : les 6 plans affichent donc toujours les mêmes totaux.
        op.cout_salarial_auto = reglages.get('auto', mode != _MODE_SALAIRE_MANUEL)
        op.save(update_fields=[
            'ventilation_mode', 'declinaison_par_poste',
            'declinaison_par_type_cout', 'cout_salarial_auto',
        ])

        # Pas de statut global forcé : le niveau de réalisation affiché doit
        # découler du suivi annuel posé ci-dessous (nettoie une éventuelle
        # surcharge laissée par un passage de `RealisationsSeeder`).
        OperationRealisationGlobale.objects.filter(id_operation=op).delete()
        if reglages.get('suivi'):
            # #741 / #760 — réglages du suivi, posés avant le réalisé qui en dépend.
            OperationRealisationGlobale.objects.create(
                id_operation=op, id_utilisateur_maj=admin, **reglages['suivi'])
        op = Operation.objects.get(pk=op.pk)

        totaux = self._org_totaux(action, postes)
        total_fonct = sum((c['fonct'] for c in totaux.values()), Decimal('0'))
        total_invest = sum((c['invest'] for c in totaux.values()), Decimal('0'))
        jours_total = sum((_dec(j) for _, j, _ in action['rh']), Decimal('0'))
        # Coût salarial par organisme, stocké seulement quand il est « saisi »
        # (ce qui suppose des coûts détaillés).
        salarial = (self._salarial(action, postes)
                    if op.declinaison_par_type_cout and not op.cout_salarial_auto else None)

        debut, fin = action['annees']
        for year in years[debut:fin + 1]:
            oa = self._create_annee(
                op, action, mode, year, totaux, total_fonct, total_invest,
                jours_total, org_map, salarial,
            )
            lignes_prev = self._create_rh_lines(oa, action, mode, postes, org_map)
            anciennete = current_year - year
            saisi = suivi_saisi is None or action['suffix'] in suivi_saisi.get(anciennete, ())
            if saisi:
                self._create_realisation(
                    oa, op, action, mode, year, current_year, lignes_prev,
                    admin, nomenclatures, postes, org_map,
                )
            else:
                # Suivi pas encore saisi : on efface celui d'un passage précédent.
                RealisationOperationAnnee.objects.filter(id_operation_annee=oa).delete()
                RealisationOperationAnneeOrganisme.objects.filter(
                    id_operation_annee_organisme__id_operation_annee=oa,
                ).delete()

    def _create_annee(self, op, action, mode, year, totaux, total_fonct,
                      total_invest, jours_total, org_map,
                      salarial=None) -> OperationAnnee:
        """Crée l'``OperationAnnee`` et, si le mode l'exige, ses lignes organisme."""
        defaults = {
            'periodicite': True,
            'periodicite_mensuelle': action['mens'],
            'budget': _q(total_fonct + total_invest),
            'etp': _q(jours_total),
            'budget_fonctionnement': None,
            'budget_investissement': None,
        }
        # Les composants de coût ne sont portés par l'année que lorsque les
        # coûts sont détaillés hors ventilation par organisme.
        for champ in (*_COUT_FIELDS, 'cout_salarial', 'cout_salarial_invest'):
            defaults[champ] = None
        defaults['autre_cout_commentaire'] = ''
        defaults['autre_cout_invest_commentaire'] = ''
        par_org = mode in _ORG_MODES
        detail = op.declinaison_par_type_cout

        if not par_org and detail:
            # #624 — détail des coûts sur l'année, budgets fonct/invest dérivés
            # (donc NON stockés) ; le coût salarial vient des lignes RH, ou est
            # saisi (#600).
            fusion = self._fusion_couts(action)
            for champ in _COUT_FIELDS:
                defaults[champ] = _q(_dec(fusion.get(champ))) if fusion.get(champ) else None
            defaults['autre_cout_commentaire'] = fusion.get('autre_cout_commentaire', '')
            defaults['autre_cout_invest_commentaire'] = fusion.get(
                'autre_cout_invest_commentaire', '')
            if salarial is not None:
                fonct = sum((c.get(_FONCT, Decimal('0')) for c in salarial.values()), Decimal('0'))
                invest = sum((c.get(_INVEST, Decimal('0')) for c in salarial.values()), Decimal('0'))
                defaults['cout_salarial'] = _q(fonct) if fonct else None
                defaults['cout_salarial_invest'] = _q(invest) if invest else None
        elif mode == 'by_type':
            defaults['budget_fonctionnement'] = _q(total_fonct)
            defaults['budget_investissement'] = _q(total_invest)

        oa, _ = OperationAnnee.objects.update_or_create(
            id_operation=op, annee=year, defaults=defaults,
        )

        OperationAnneeOrganisme.objects.filter(id_operation_annee=oa).delete()
        if not par_org:
            return oa

        for org_key, cell in totaux.items():
            organisme = org_map[org_key]
            org_defaults = {
                'budget_fonctionnement': None,
                'budget_investissement': None,
                'cout_salarial': None,
                'cout_salarial_invest': None,
                'cout_stage': None,
                'cout_prestataire': None,
                'autre_cout': None,
                'autre_cout_commentaire': '',
                'cout_prestataire_invest': None,
                'autre_cout_invest': None,
                'autre_cout_invest_commentaire': '',
                'etp': None,
            }
            if not detail and mode == 'by_org':
                # Un seul montant par organisme : le total, stocké côté
                # fonctionnement (le mode ne distingue pas les types).
                org_defaults['budget_fonctionnement'] = _q(cell['fonct'] + cell['invest'])
                org_defaults['etp'] = _q(self._jours_org(action, org_key))
            elif not detail:
                org_defaults['budget_fonctionnement'] = _q(cell['fonct'])
                org_defaults['budget_investissement'] = _q(cell['invest'])
                org_defaults['etp'] = _q(self._jours_org(action, org_key))
            else:
                # Coûts détaillés : composants de coût par organisme ; les
                # budgets fonct/invest sont dérivés (jamais stockés) et le temps
                # de travail est décliné par poste, pas par organisme.
                couts = action['couts'].get(org_key, {})
                for champ in _COUT_FIELDS:
                    org_defaults[champ] = _q(_dec(couts[champ])) if couts.get(champ) else None
                org_defaults['autre_cout_commentaire'] = couts.get('autre_cout_commentaire', '')
                org_defaults['autre_cout_invest_commentaire'] = couts.get(
                    'autre_cout_invest_commentaire', '')
                # #600 — coût salarial saisi : on stocke ce que le calcul
                # automatique aurait donné, pour ne pas décaler les totaux.
                if salarial is not None:
                    par_categorie = salarial.get(org_key, {})
                    fonct = par_categorie.get(_FONCT, Decimal('0'))
                    invest = par_categorie.get(_INVEST, Decimal('0'))
                    org_defaults['cout_salarial'] = _q(fonct) if fonct else None
                    org_defaults['cout_salarial_invest'] = _q(invest) if invest else None
            OperationAnneeOrganisme.objects.update_or_create(
                id_operation_annee=oa, id_organisme=organisme, defaults=org_defaults,
            )
        return oa

    @staticmethod
    def _globaliser(op) -> None:
        """
        #735 — reporte le budget et le temps de travail des années sur la ligne
        globale (sans année) : sommes par champ, par organisme et par ligne RH.
        Les années gardent leur programmation et leurs organismes (vides), le
        réalisé par organisme s'y rattachant.
        """
        montants = ('budget', 'etp', 'budget_fonctionnement', 'budget_investissement',
                    'cout_salarial', 'cout_salarial_invest', *_COUT_FIELDS)
        textes = ('autre_cout_commentaire', 'autre_cout_invest_commentaire')
        org_montants = (*montants[2:], 'etp')
        annees = list(OperationAnnee.objects.filter(id_operation=op))

        def somme(objs, champ):
            vals = [getattr(o, champ) for o in objs if getattr(o, champ) is not None]
            return _q(sum(vals, Decimal('0'))) if vals else None

        def premier(objs, champ):
            return next((getattr(o, champ) for o in objs if getattr(o, champ)), '')

        OperationAnnee.tous.filter(id_operation=op, annee__isnull=True).delete()
        globale = OperationAnnee.objects.create(
            id_operation=op, annee=None,
            **{c: somme(annees, c) for c in montants},
            **{c: premier(annees, c) for c in textes},
        )
        orgs = OperationAnneeOrganisme.objects.filter(id_operation_annee__in=annees)
        par_org: Dict[int, list] = {}
        for oao in orgs:
            par_org.setdefault(oao.id_organisme_id, []).append(oao)
        for org_id, lignes in par_org.items():
            OperationAnneeOrganisme.objects.create(
                id_operation_annee=globale, id_organisme_id=org_id,
                **{c: somme(lignes, c) for c in org_montants},
                **{c: premier(lignes, c) for c in textes},
            )
        par_rh: Dict[tuple, Decimal] = {}
        rh = OperationAnneeRH.objects.filter(id_operation_annee__in=annees)
        for ligne in rh:
            cle = (ligne.id_poste_id, ligne.id_organisme_id, ligne.categorie_depense)
            par_rh[cle] = par_rh.get(cle, Decimal('0')) + _dec(ligne.jours)
        rh.delete()
        OperationAnneeRH.objects.bulk_create([
            OperationAnneeRH(
                id_operation_annee=globale, id_poste_id=poste, id_organisme_id=org,
                jours=jours, categorie_depense=cat,
                finance=cat != CategorieDepense.BENEVOLAT_PARTENARIAT,
            )
            for (poste, org, cat), jours in par_rh.items()
        ])
        vides = {c: None for c in montants}
        OperationAnnee.objects.filter(pk__in=[a.pk for a in annees]).update(
            **vides, **{c: '' for c in textes})
        orgs.update(**{c: None for c in org_montants}, **{c: '' for c in textes})
        op.programmation_globale = True
        op.save(update_fields=['programmation_globale'])

    @staticmethod
    def _fusion_couts(action) -> dict:
        """Composants de coût cumulés tous organismes (mode sans organisme)."""
        fusion: dict = {}
        for couts in action['couts'].values():
            for champ in _COUT_FIELDS:
                if couts.get(champ):
                    fusion[champ] = _dec(fusion.get(champ)) + _dec(couts[champ])
            for champ in ('autre_cout_commentaire', 'autre_cout_invest_commentaire'):
                if couts.get(champ) and not fusion.get(champ):
                    fusion[champ] = couts[champ]
        return fusion

    def _jours_org(self, action, org_key) -> Decimal:
        """Jours annuels imputés à un organisme (via l'organisme de chaque poste)."""
        return sum(
            (_dec(jours) for cle, jours, _cat in action['rh']
             if self._org_key_of_poste(cle) == org_key),
            Decimal('0'),
        )

    # ---------------------------------------------------------------- RH (#560)

    def _create_rh_lines(self, oa, action, mode, postes, org_map) -> List[OperationAnneeRH]:
        """
        Lignes de temps de travail prévisionnel. Les jours sont les mêmes dans
        les 6 plans ; seule la cible change, comme dans le formulaire :
        globale (aucune ventilation), par organisme, ou par poste.
        """
        OperationAnneeRH.objects.filter(id_operation_annee=oa).delete()
        lignes = []

        # Modes « + type de poste » ou case « Déclinaison par type de poste ».
        if oa.id_operation.temps_par_poste():
            for cle, jours, categorie in action['rh']:
                lignes.append(OperationAnneeRH.objects.create(
                    id_operation_annee=oa,
                    id_poste=postes[cle],
                    jours=_dec(jours),
                    categorie_depense=categorie,
                    finance=categorie != _BENEVOLAT,
                ))
            return lignes

        if mode in ('by_org', 'by_org_type'):
            # Une ligne par organisme et par catégorie de dépense présente.
            cumul: Dict[tuple, Decimal] = {}
            for cle, jours, categorie in action['rh']:
                key = (self._org_key_of_poste(cle), categorie)
                cumul[key] = cumul.get(key, Decimal('0')) + _dec(jours)
            for (org_key, categorie), jours in cumul.items():
                lignes.append(OperationAnneeRH.objects.create(
                    id_operation_annee=oa,
                    id_organisme=org_map[org_key],
                    jours=jours,
                    categorie_depense=categorie,
                    finance=categorie != _BENEVOLAT,
                ))
            return lignes

        # #759 — aucune ventilation : un seul temps de travail total, sans
        # distinction agent / partenaire.
        if mode == 'none':
            return [OperationAnneeRH.objects.create(
                id_operation_annee=oa,
                jours=sum((_dec(jours) for _cle, jours, _cat in action['rh']), Decimal('0')),
                categorie_depense=_FONCT,
                finance=True,
            )]

        # Par type de budget : une ligne de temps total par catégorie de dépense.
        cumul_cat: Dict[str, Decimal] = {}
        for _cle, jours, categorie in action['rh']:
            cumul_cat[categorie] = cumul_cat.get(categorie, Decimal('0')) + _dec(jours)
        for categorie, jours in cumul_cat.items():
            lignes.append(OperationAnneeRH.objects.create(
                id_operation_annee=oa,
                jours=jours,
                categorie_depense=categorie,
                finance=categorie != _BENEVOLAT,
            ))
        return lignes

    # ------------------------------------------------------------- réalisation

    def _create_realisation(self, oa, op, action, mode, year, current_year,
                            lignes_prev, admin, nomenclatures, postes, org_map) -> None:
        """
        Suivi des années écoulées et de l'année en cours (rien au-delà).

        Le réalisé suit les réglages du SUIVI (#741 / #760), qui valent ceux de
        la programmation sauf choix contraire : il peut être plus détaillé
        qu'elle (coûts détaillés, temps par poste), jamais moins.
        """
        anciennete = current_year - year
        if anciennete < 0 or anciennete >= len(_REALISATION_PAR_ANNEE):
            return
        mnemo, ratio = _REALISATION_PAR_ANNEE[len(_REALISATION_PAR_ANNEE) - 1 - anciennete]
        niveau = nomenclatures['niveaux'].get(mnemo)

        defaults = {
            'id_niveau_realisation': niveau,
            'periodicite_realisee': mnemo in ('TERMINE', 'PARTIEL'),
            'periodicite_mensuelle_realisee': action['mens'] if mnemo == 'TERMINE' else {},
            'commentaires': f"Suivi {year} (seed ventilation) — {mnemo.lower()}.",
            'operateurs_realises': action['operateurs'],
            # #790 (retour 13/11) : plus de saisie libre des financeurs réalisés,
            # les financeurs de l'année sont ceux du tableau des montants.
            'financeurs_realises': '',
            'id_utilisateur_maj': admin,
            # Emprise réalisée distincte de la prévue (carte de la fiche de suivi, #727).
            'geom_realisee': make_realised_geom(op.geom, float(ratio)),
            # Réinitialisés puis renseignés selon le mode.
            'budget_realise': None,
            'budget_fonctionnement_realise': None,
            'budget_investissement_realise': None,
            'etp_realise': None,
            'cout_salarial_realise': None,
            'cout_salarial_invest_realise': None,
            'cout_stage_realise': None,
            'cout_prestataire_realise': None,
            'autre_cout_realise': None,
            'autre_cout_commentaire_realise': '',
            'cout_prestataire_invest_realise': None,
            'autre_cout_invest_realise': None,
            'autre_cout_invest_commentaire_realise': '',
        }

        par_org = mode in _ORG_MODES
        detail_reel = op.get_declinaison_par_type_cout_realise()
        poste_reel = op.get_declinaison_par_poste_realise()

        def composants(couts):
            """Composants réalisés, au ratio de l'année (prévu non détaillé
            compris : ils viennent du contenu de l'action, pas des lignes)."""
            champs = {
                f'{champ}_realise': _q(_dec(couts[champ]) * ratio)
                for champ in _COUT_FIELDS if couts.get(champ)
            }
            champs['autre_cout_commentaire_realise'] = couts.get('autre_cout_commentaire', '')
            champs['autre_cout_invest_commentaire_realise'] = couts.get(
                'autre_cout_invest_commentaire', '')
            return champs

        if not par_org and detail_reel:
            defaults.update(composants(self._fusion_couts(action)))
        elif mode == 'none':
            defaults['budget_realise'] = _q(_dec(oa.budget) * ratio)
            defaults['etp_realise'] = _q(_dec(oa.etp) * ratio)
        elif mode == 'by_type':
            defaults['budget_fonctionnement_realise'] = _q(_dec(oa.budget_fonctionnement) * ratio)
            defaults['budget_investissement_realise'] = _q(_dec(oa.budget_investissement) * ratio)
            defaults['etp_realise'] = _q(_dec(oa.etp) * ratio)

        realisation, _ = RealisationOperationAnnee.objects.update_or_create(
            id_operation_annee=oa, defaults=defaults,
        )

        # Ventilation réalisée par organisme, miroir du prévisionnel.
        for oao in OperationAnneeOrganisme.objects.filter(id_operation_annee=oa):
            org_defaults = {
                'budget_fonctionnement_realise': None,
                'budget_investissement_realise': None,
                'etp_realise': None,
                'cout_salarial_realise': None,
                'cout_salarial_invest_realise': None,
                'cout_stage_realise': None,
                'cout_prestataire_realise': None,
                'autre_cout_realise': None,
                'autre_cout_commentaire_realise': '',
                'cout_prestataire_invest_realise': None,
                'autre_cout_invest_realise': None,
                'autre_cout_invest_commentaire_realise': '',
            }
            if detail_reel:
                org_key = next((k for k, org in org_map.items()
                                if org.pk == oao.id_organisme_id), 'principal')
                org_defaults.update(composants(action['couts'].get(org_key, {})))
            else:
                if oao.budget_fonctionnement is not None:
                    org_defaults['budget_fonctionnement_realise'] = _q(
                        _dec(oao.budget_fonctionnement) * ratio)
                if oao.budget_investissement is not None:
                    org_defaults['budget_investissement_realise'] = _q(
                        _dec(oao.budget_investissement) * ratio)
                if oao.etp is not None:
                    org_defaults['etp_realise'] = _q(_dec(oao.etp) * ratio)
            RealisationOperationAnneeOrganisme.objects.update_or_create(
                id_operation_annee_organisme=oao, defaults=org_defaults,
            )

        # Temps de travail réalisé : miroir des lignes prévues, au même ratio —
        # ou par poste quand seul le suivi est décliné par poste (#760).
        RealisationOperationAnneeRH.objects.filter(
            id_realisation_operation_annee=realisation,
        ).delete()
        if poste_reel and not op.temps_par_poste():
            for cle, jours, categorie in action['rh']:
                RealisationOperationAnneeRH.objects.create(
                    id_realisation_operation_annee=realisation,
                    id_poste=postes[cle],
                    jours=_q(_dec(jours) * ratio),
                    categorie_depense=categorie,
                    finance=categorie != _BENEVOLAT,
                )
            lignes_prev = []
        for ligne in lignes_prev:
            RealisationOperationAnneeRH.objects.create(
                id_realisation_operation_annee=realisation,
                id_operation_annee_rh=ligne,
                id_poste=ligne.id_poste,
                id_organisme=ligne.id_organisme,
                jours=_q(_dec(ligne.jours) * ratio),
                categorie_depense=ligne.categorie_depense,
                finance=ligne.finance,
            )

        # #722 / #741 — coût salarial réalisé saisi (réalisé détaillé par type
        # de coût). On stocke ce que le calcul aurait donné (jours réalisés ×
        # coût jour), pour que les totaux restent identiques d'un plan de
        # ventilation à l'autre.
        if detail_reel and not op.get_cout_salarial_auto_realise():
            self._store_salarial_realise(realisation, oa)

    @staticmethod
    def _store_salarial_realise(realisation, oa) -> None:
        cumul: Dict[Any, Dict[str, Decimal]] = {}
        for ligne in RealisationOperationAnneeRH.objects.filter(
            id_realisation_operation_annee=realisation,
        ).select_related('id_poste'):
            if ligne.categorie_depense == _BENEVOLAT or ligne.id_poste is None:
                continue
            org_id = ligne.id_poste.id_organisme_id
            cout = _dec(ligne.jours) * _dec(ligne.id_poste.cout_jour)
            cumul.setdefault(org_id, {_FONCT: Decimal('0'), _INVEST: Decimal('0')})
            cumul[org_id][ligne.categorie_depense] += cout

        def champs(par_cat):
            return {
                'cout_salarial_realise': _q(par_cat[_FONCT]) if par_cat[_FONCT] else None,
                'cout_salarial_invest_realise': _q(par_cat[_INVEST]) if par_cat[_INVEST] else None,
            }

        oaos = list(OperationAnneeOrganisme.objects.filter(id_operation_annee=oa))
        if oaos:
            for oao in oaos:
                vide = {_FONCT: Decimal('0'), _INVEST: Decimal('0')}
                RealisationOperationAnneeOrganisme.objects.filter(
                    id_operation_annee_organisme=oao,
                ).update(**champs(cumul.get(oao.id_organisme_id, vide)))
        else:
            total = {_FONCT: Decimal('0'), _INVEST: Decimal('0')}
            for par_cat in cumul.values():
                total[_FONCT] += par_cat[_FONCT]
                total[_INVEST] += par_cat[_INVEST]
            RealisationOperationAnnee.objects.filter(pk=realisation.pk).update(**champs(total))

    @staticmethod
    def _ajuster_planification(plans, admin, current_year) -> None:
        """
        #794 — Planification annuelle ajustée de l'année en cours, sur les plans
        « Ventilation validée — … » (même scénario dans les 6 modes) :

        - CS1 revue : coûts et temps réévalués de +10 %, mois décalés à l'automne ;
          retour 13/11, avec des réglages propres à l'année, totaux inchangés
          (``_REGLAGES_CS1_ANNEE``) : coûts détaillés (aucune ventilation, par
          organisme), temps par poste (par type de budget), coût salarial
          saisi (type de budget + type de poste) ;
        - IP1 reportée en année + 1 : la suite de sa programmation est décalée ;
        - PA1 pas encore revue (« 2 / 3 actions revues »).

        Le plan de gestion n'est pas touché. Relancer le seed repart de zéro.
        """
        from apps.plans.access import plan_operation_ids
        from apps.plans.models_planification import (
            CHAMPS_COUTS_ANNEE, CHAMPS_COUTS_ORGANISME, AjustementAnnuel,
        )
        from apps.plans.planification_annuelle import Planification, convertir, ecrire

        def _majorer(valeur):
            return None if valeur is None else _q(_dec(valeur) * Decimal('1.10'))

        for plan in plans:
            if not plan.nom.startswith(_PLAN_PREFIX_VALIDE):
                continue
            operations = list(Operation.objects.filter(pk__in=plan_operation_ids(plan)))
            AjustementAnnuel.objects.filter(id_operation__in=operations).delete()
            par_suffixe = {op.code_operation.rsplit('-', 1)[-1]: op for op in operations}
            cs, ip = par_suffixe.get('CS1'), par_suffixe.get('IP1')
            if cs is not None:
                contenu = Planification(plan, operations).effectif(cs.pk, current_year)
                for champ in CHAMPS_COUTS_ANNEE:
                    contenu[champ] = _majorer(contenu[champ])
                for org in contenu['organismes']:
                    for champ in CHAMPS_COUTS_ORGANISME:
                        org[champ] = _majorer(org[champ])
                for ligne in contenu['rh_lignes']:
                    ligne['jours'] = _majorer(ligne['jours'])
                contenu['periodicite_mensuelle'] = {'9': True, '10': True}
                contenu['commentaire'] = (
                    "Coûts réévalués (+10 %) ; relevés décalés à l'automne (crue printanière).")
                reglages = _REGLAGES_CS1_ANNEE.get(cs.ventilation_mode)
                if reglages:
                    postes = {p.pk: p for p in Poste.objects.filter(id_pg=plan)}
                    if reglages.get('declinaison_par_poste'):
                        # Le temps total de l'année passe sur les postes du plan :
                        # agents sur un poste financé, bénévolat sur un bénévole.
                        finance = next(p for p in postes.values() if p.is_finance_par_defaut())
                        benevole = next(p for p in postes.values() if not p.is_finance_par_defaut())
                        for ligne in contenu['rh_lignes']:
                            ligne['id_poste'] = (
                                benevole if ligne['categorie_depense'] == 'benevolat_partenariat'
                                else finance).pk
                            ligne['id_organisme'] = None
                    contenu = convertir(cs, contenu, reglages, postes)
                ecrire(cs, current_year, contenu, admin)
            if ip is not None:
                Planification(plan, operations).reporter(
                    ip.pk, current_year, current_year + 1, admin)

    # ------------------------------------------------------------------ reset

    def reset(self) -> int:
        codes = [
            f"{VENTILATION_OP_CODE_PREFIX}{variante}{suffix}-{action['suffix']}"
            for _prefixe, _statut, variante, _suivi in _VARIANTES
            for _mode, _libelle, suffix in _MODES
            for action in _ACTIONS
        ] + [
            f"{VENTILATION_OP_CODE_PREFIX}{variante}{_CODE_GLOBAL}-{a['suffix']}"
            for _p, _s, variante in _VARIANTES_GLOBAL for a in _ACTIONS
        ] + [
            f"{VENTILATION_OP_CODE_PREFIX}{_CODE_COMPOSITE}-{a[0]}" for a in _COMPOSITE_PROG
        ] + [
            f"{VENTILATION_OP_CODE_PREFIX}{_CODE_COMPOSITE_SUIVI}-{a[0]}" for a in _COMPOSITE_SUIVI
        ]
        prefixes = Q(nom__in=[_PLAN_COMPOSITE_PROG, _PLAN_COMPOSITE_SUIVI])
        for prefixe, *_ in _VARIANTES_GLOBAL:
            prefixes |= Q(nom__startswith=prefixe)
        for prefixe, *_ in _VARIANTES:
            prefixes |= Q(nom__startswith=prefixe)
        plans = PlanGestion.objects.filter(prefixes)
        # #642 — les suivis (et leurs protocoles) ne partent pas en cascade avec
        # l'action : c'est l'action qui pointe vers le suivi, pas l'inverse.
        suivis = SuiviInventaire.objects.filter(id_pg__in=plans)
        count = Protocole.objects.filter(suivis__in=suivis).delete()[0]
        count += suivis.delete()[0]
        count += Operation.objects.filter(code_operation__in=codes).delete()[0]
        count += plans.delete()[0]
        return count

    def get_dry_run_summary(self) -> List[str]:
        return [
            '\nPlans « Ventilation » (1 par mode de ventilation) :',
            f'  - {len(_MODES)} plans en brouillon + {len(_MODES)} plans validés '
            f'(suivi en cours de saisie, #720) sur le site {_SITE_KEYWORD}, '
            "années : année courante −2 → +2",
            f'  - {len(_MODES) * len(_VARIANTES)} × 1 enjeu → OLT → NE → indicateur → métrique',
            f'  - {len(_MODES) * len(_VARIANTES) * len(_ACTIONS)} actions programmées '
            '(budget, temps de travail, suivi de réalisation)',
            f'  - {len(_MODES) * len(_VARIANTES) * len(_POSTES)} postes (dont bénévoles et prestataire)',
            f'  - {len(_MODES) * len(_VARIANTES)} suivis + {len(_MODES) * len(_VARIANTES) * 2} protocoles '
            '(action CS, pour la fiche action et son export — #642)',
            f'  - coût salarial saisi à la main sur le plan « {_MODE_SALAIRE_MANUEL} » '
            '(reprise du paramétrage de ventilation — #641)',
            f'  - 2 plans « {_PLAN_PREFIX_GLOBAL}… » (brouillon + validé) : actions '
            'programmées globalement sur leur période (#735), mêmes totaux',
            f'  - « {_PLAN_COMPOSITE_PROG} » (brouillon, {len(_COMPOSITE_PROG)} actions aux '
            f'réglages différents) et « {_PLAN_COMPOSITE_SUIVI} » (validé, '
            f'{len(_COMPOSITE_SUIVI)} actions, réglages du suivi ≠ programmation) — #763',
        ]
