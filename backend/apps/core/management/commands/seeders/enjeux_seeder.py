"""
Seeder pour les Enjeux, FCR et Responsabilités.
"""
from collections import defaultdict
from decimal import Decimal
from typing import List

from django.db.models import Max

from apps.core.models import Nomenclature
from apps.plans.models import PlanGestion
from apps.plans.models_enjeux import (
    Enjeu, FacteurInfluence, Pression, Responsabilite,
    ObjectifLongTerme, NiveauExigence,
    ObjectifOperationnel, ResultatAttendu,
    CorEnjeuTaxon, CorEnjeuHabitat, CorEnjeuGeologie, CorEnjeuObjetGeologique,
    CorEnjeuFichier, CorFacteurEnjeu, CorNeOlt, CorRaOo,
    CorResponsabiliteTaxon, CorResponsabiliteHabitat, CorResponsabiliteGeologie,
    CorResponsabiliteEnjeu
)
from apps.plans.models_indicateurs import (
    Indicateur, CorIndicateurGeologie, CorIndicateurNe, CorIndicateurRa,
    Metrique, MetriqueScoreBlock, Mesure
)
from apps.plans.models_operations import (
    Protocole, SuiviInventaire, Operation,
    CorOperationSite, OperationAnnee, OperationAnneeOrganisme, FinanceOperation, Financeur
)
from apps.users.models import Role, Site

from .base import BaseSeeder
from ._coherence import MONTANTS_VIDES, aligner_suivis_sur_actions, couts_detailles



# #715 — suivi autonome multi-protocoles, support de recette du suivi partagé
# entre le module Inventaires et la fiche action.
SUIVI_RECETTE_715 = 'Suivi des prairies humides'

class EnjeuxSeeder(BaseSeeder):
    """
    Crée les enjeux, FCR et responsabilités de test.

    Enjeux (19 au total):
    - 5 enjeux pour Plan Camargue (priorités 1, 2, 3)
    - 5 enjeux pour Plan Aiguilles Rouges (priorités 1, 2, 3) dont 1 géologique
    - 3 enjeux pour Plan Vercors-Écrins dont 1 géologique
    - 6 enjeux pour Plan Lac de Remoray (priorités 1, 2, 3) dont 1 géologique

    FCR (8 au total):
    - 2 FCR pour Plan Camargue
    - 2 FCR pour Plan Aiguilles Rouges
    - 2 FCR pour Plan Vercors-Écrins
    - 2 FCR pour Plan Lac de Remoray

    Responsabilités (12 au total):
    - 3 pour Camargue
    - 4 pour Aiguilles Rouges (dont 1 géologique)
    - 3 pour Vercors (dont 1 géologique)
    - 2 pour Lac de Remoray
    """

    name = 'enjeux'
    dependencies = ['plans']

    def _get_nomenclature(self, type_mnemonique: str, mnemonique: str) -> Nomenclature:
        """Récupère une nomenclature par type et mnémonique (la ligne active
        d'abord : un code de Gestref peut exister aussi dans une version passée)."""
        return Nomenclature.objects.filter(
            id_type__mnemonique=type_mnemonique,
            mnemonique=mnemonique
        ).order_by('-actif', 'id_nomenclature').first()

    def _get_pressref(self, cd_nomenclature: str) -> Nomenclature:
        """Récupère une nomenclature PressRef par son code."""
        return Nomenclature.objects.filter(
            id_type__mnemonique='TYPE_PRESSION',
            cd_nomenclature=cd_nomenclature
        ).first()

    def _upsert_facteur(self, id_enjeu, libelle, defaults=None):
        """Crée/met à jour un facteur d'influence rattaché à un enjeu (#552).

        Remplace `self._upsert_facteur(id_enjeu=…)` : le
        facteur ne porte plus de FK vers l'enjeu mais un M2M via
        ``CorFacteurEnjeu``. Le libellé n'étant pas unique en base (deux plans
        peuvent avoir le même facteur), la clé naturelle du seed reste
        **(enjeu lié, libellé)** — résolue à travers la liaison, sans quoi on
        récupérerait le facteur d'un autre plan.

        Garde la signature de `update_or_create` et retourne `(facteur, created)`.
        """
        defaults = defaults or {}
        facteur = FacteurInfluence.objects.filter(
            enjeux=id_enjeu, libelle=libelle
        ).first()
        created = facteur is None

        if created:
            facteur = FacteurInfluence.objects.create(libelle=libelle, **defaults)
        else:
            for field, value in defaults.items():
                setattr(facteur, field, value)
            facteur.save()

        # Idempotent : le seeder peut être rejoué sur une base déjà peuplée.
        CorFacteurEnjeu.objects.get_or_create(
            id_facteur_influence=facteur, id_enjeu=id_enjeu
        )
        return facteur, created

    def _upsert_oo(self, ancre, libelle, defaults=None):
        """Crée/met à jour un OO rattaché à une pression, clé (pression, libellé).

        Un OO n'a pas de plan en propre : chercher par le seul libellé
        récupérait aussi les copies d'un plan dupliqué (nouvelle version,
        évaluation, tests E2E) et ``update_or_create`` échouait sur
        « get() returned more than one ». La pression, elle, appartient à un
        seul plan. Sans pression connue, on retombe sur un OO orphelin.

        Retourne ``(oo, created)`` comme ``update_or_create`` ; l'appelant
        rattache ensuite la ou les pressions.
        """
        defaults = defaults or {}
        qs = ObjectifOperationnel.objects.filter(libelle=libelle)
        qs = qs.filter(pressions=ancre) if ancre else qs.filter(pressions__isnull=True, id_enjeu__isnull=True)
        oo = qs.first()
        if oo is None:
            return ObjectifOperationnel.objects.create(libelle=libelle, **defaults), True
        for field, value in defaults.items():
            setattr(oo, field, value)
        oo.save()
        return oo, False

    def seed(self) -> dict:
        """
        Crée les enjeux, FCR et responsabilités de test.

        Returns:
            Dictionnaire avec les listes créées
        """
        self.log_header('Création des enjeux, FCR et responsabilités')

        plans = self.context.require('plans')
        sites = self.context.require('sites')
        users = self.context.require('users')

        admin = users[0]  # Pour id_utilisateur_ajout

        # Récupérer les nomenclatures
        cat_enjeu = self._get_nomenclature('CATEGORIE_ENJEU', 'ENJEU')
        cat_fcr = self._get_nomenclature('CATEGORIE_ENJEU', 'FCR')
        fcr_connaissance = self._get_nomenclature('CATEGORIE_FCR', 'CONNAISSANCE')
        fcr_ancrage = self._get_nomenclature('CATEGORIE_FCR', 'ANCRAGE')
        fcr_fonctionnement = self._get_nomenclature('CATEGORIE_FCR', 'FONCTIONNEMENT')
        fcr_surveillance = self._get_nomenclature('CATEGORIE_FCR', 'SURVEILLANCE')  # #370
        fcr_autre = self._get_nomenclature('CATEGORIE_FCR', 'AUTRE')

        # Importance / priorité
        priorite_1 = self._get_nomenclature('IMPORTANCE_ENJEU', 'PRIORITE_1')
        priorite_2 = self._get_nomenclature('IMPORTANCE_ENJEU', 'PRIORITE_2')
        priorite_3 = self._get_nomenclature('IMPORTANCE_ENJEU', 'PRIORITE_3')

        # Types de responsabilité
        resp_floristique = self._get_nomenclature('TYPE_RESPONSABILITE', 'FLORISTIQUE')
        resp_faunistique = self._get_nomenclature('TYPE_RESPONSABILITE', 'FAUNISTIQUE')
        resp_habitat = self._get_nomenclature('TYPE_RESPONSABILITE', 'HABITAT')
        resp_geologique = self._get_nomenclature('TYPE_RESPONSABILITE', 'GEOLOGIQUE')

        # Niveaux de responsabilité
        niveau_local = self._get_nomenclature('NIVEAU_RESPONSABILITE', 'LOCAL')
        niveau_regional = self._get_nomenclature('NIVEAU_RESPONSABILITE', 'REGIONAL')
        niveau_national = self._get_nomenclature('NIVEAU_RESPONSABILITE', 'NATIONAL')
        niveau_international = self._get_nomenclature('NIVEAU_RESPONSABILITE', 'INTERNATIONAL')

        if not cat_enjeu or not cat_fcr:
            self.stdout.write('  Nomenclatures CATEGORIE_ENJEU non trouvées, seeder ignoré')
            return {'enjeux': [], 'fcr': [], 'responsabilites': []}

        # Plans de référence
        plan_camargue = plans[0] if len(plans) > 0 else None
        plan_aiguilles = plans[1] if len(plans) > 1 else None
        plan_vercors = plans[3] if len(plans) > 3 else None
        plan_remoray = plans[5] if len(plans) > 5 else None

        # Sites de référence
        site_camargue = sites[0] if len(sites) > 0 else None
        site_aiguilles = sites[1] if len(sites) > 1 else None
        site_vercors = sites[3] if len(sites) > 3 else None
        site_remoray = sites[6] if len(sites) > 6 else None

        enjeux_created = []
        fcr_created = []
        responsabilites_created = []

        # ==================== ENJEUX - CAMARGUE (5) ====================

        if plan_camargue:
            # Enjeu 1 - Priorité 1 - Écologique - Habitat
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_camargue,
                libelle='Conservation des habitats humides méditerranéens',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Hab. humides',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': False,
                    'processus': False,
                    'etat_enjeu': 'Les habitats humides sont menacés par l\'assèchement et l\'urbanisation. '
                                  'Les sansouires, roselières et lagunes représentent 65% de la surface de la réserve.',
                    'description': 'Maintenir et restaurer les zones humides caractéristiques du delta du Rhône. '
                                   'Objectif : préserver les 8 500 ha de zones humides et restaurer 200 ha de marais dégradés.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='1150',
                defaults={'lb_hab_fr': 'Lagunes côtières'}
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='1410',
                defaults={'lb_hab_fr': 'Prés-salés méditerranéens (Juncetalia maritimi)'}
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='1420',
                defaults={'lb_hab_fr': 'Fourrés halophiles méditerranéens (Sarcocornetea)'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 2 - Priorité 1 - Écologique - Espèce
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_camargue,
                libelle='Protection du Flamant rose et des colonies nicheuses',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Flamant rose',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': False,
                    'espece': True,
                    'processus': False,
                    'etat_enjeu': 'Population stable mais sensible aux perturbations pendant la nidification. '
                                  'Environ 10 000 couples nicheurs sur l\'étang du Fangassier.',
                    'description': 'Assurer la tranquillité des sites de nidification et d\'alimentation. '
                                   'Suivi démographique annuel et contrôle de l\'accès aux zones sensibles.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuTaxon.objects.get_or_create(
                id_enjeu=enjeu, cd_nom=2517,
                defaults={'nom_complet': 'Phoenicopterus roseus', 'nom_vern': 'Flamant rose'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 3 - Priorité 2 - Socio-économique
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_camargue,
                libelle='Maintien des activités traditionnelles compatibles',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Activités trad.',
                    'rang': 2,
                    'id_importance': priorite_2,
                    'categorie_ecologique': False,
                    'habitat': False,
                    'espece': False,
                    'processus': True,
                    'etat_enjeu': 'Cohabitation parfois difficile entre conservation et activités économiques. '
                                  'Pression foncière croissante autour de la réserve.',
                    'description': 'Concilier pâturage extensif, saliculture et objectifs de conservation. '
                                   'Maintien de 3 exploitations de sel et 12 manades de taureaux et chevaux.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 4 - Priorité 2 - Écologique - Processus + Habitat
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_camargue,
                libelle='Gestion hydraulique et fonctionnement des marais',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Hydraulique',
                    'rang': 2,
                    'id_importance': priorite_2,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': False,
                    'processus': True,
                    'etat_enjeu': 'Le fonctionnement hydraulique est perturbé par les aménagements '
                                  'du Rhône et la gestion rizicole en périphérie.',
                    'description': 'Restaurer la dynamique naturelle des échanges d\'eau entre le Rhône, '
                                   'les marais et la mer. Maintien de 45 km d\'ouvrages hydrauliques.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='1310',
                defaults={'lb_hab_fr': 'Végétations pionnières à Salicornia (prés-salés)'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 5 - Priorité 3 - Écologique - Espèce
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_camargue,
                libelle='Protection des populations de tortue cistude',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Cistude',
                    'rang': 3,
                    'id_importance': priorite_3,
                    'categorie_ecologique': True,
                    'habitat': False,
                    'espece': True,
                    'processus': False,
                    'etat_enjeu': 'Population estimée à 1 500 individus. '
                                  'Menacée par la tortue de Floride et la destruction d\'habitats.',
                    'description': 'Suivi des populations de Cistude d\'Europe (Emys orbicularis) '
                                   'et lutte contre la tortue de Floride envahissante.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuTaxon.objects.get_or_create(
                id_enjeu=enjeu, cd_nom=77634,
                defaults={'nom_complet': 'Emys orbicularis', 'nom_vern': 'Cistude d\'Europe'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

        # ==================== ENJEUX - AIGUILLES ROUGES (4) ====================

        if plan_aiguilles:
            # Enjeu 1 - Priorité 1 - Écologique - Habitat et espèce
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_aiguilles,
                libelle='Préservation des pelouses alpines et de leur faune associée',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Pelouses alp.',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': True,
                    'processus': False,
                    'etat_enjeu': 'Habitats sensibles au piétinement et au changement climatique. '
                                  'Remontée altitudinale des espèces de basse altitude observée.',
                    'description': 'Protection des pelouses et de l\'avifaune nicheuse de haute montagne. '
                                   'Suivi de 12 placettes permanentes entre 2 000 et 2 700 m d\'altitude.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='6170',
                defaults={'lb_hab_fr': 'Pelouses calcaires alpines et subalpines'}
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='6150',
                defaults={'lb_hab_fr': 'Pelouses boréo-alpines siliceuses'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 2 - Priorité 2 - Habitat
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_aiguilles,
                libelle='Conservation des zones humides d\'altitude',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Zones humides alt.',
                    'rang': 2,
                    'id_importance': priorite_2,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': False,
                    'processus': False,
                    'etat_enjeu': 'Menacées par le réchauffement climatique. '
                                  'Assèchement progressif de 3 tourbières sur les 8 inventoriées.',
                    'description': 'Suivi et protection des lacs, tourbières et marais d\'altitude. '
                                   'Réseau de 15 piézomètres pour le suivi hydrique.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='7110',
                defaults={'lb_hab_fr': 'Tourbières hautes actives'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 3 - Priorité 1 - Écologique - Espèce + Habitat
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_aiguilles,
                libelle='Conservation du Tétras-lyre et de son habitat',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Tétras-lyre',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': True,
                    'processus': False,
                    'etat_enjeu': 'Population en déclin de 15% sur les 10 dernières années. '
                                  'Dérangement hivernal par les activités de ski de randonnée.',
                    'description': 'Suivi des coqs au chant, protection des zones de nidification '
                                   'et sensibilisation des pratiquants de sports de montagne.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuTaxon.objects.get_or_create(
                id_enjeu=enjeu, cd_nom=2923,
                defaults={'nom_complet': 'Lyrurus tetrix', 'nom_vern': 'Tétras lyre'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 4 - Priorité 3 - Socio-économique
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_aiguilles,
                libelle='Maîtrise de la fréquentation touristique',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Fréquentation',
                    'rang': 3,
                    'id_importance': priorite_3,
                    'categorie_ecologique': False,
                    'habitat': False,
                    'espece': False,
                    'processus': True,
                    'etat_enjeu': 'Surfréquentation estivale sur le sentier du Lac Blanc '
                                  '(>500 passages/jour en juillet-août). Érosion des sentiers.',
                    'description': 'Canaliser les flux de randonneurs, restaurer les sentiers dégradés '
                                   'et sensibiliser le public à la fragilité des milieux alpins.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 5 - Priorité 2 - Patrimoine géologique glaciaire
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_aiguilles,
                libelle='Patrimoine géologique glaciaire et métamorphique',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Géol. glaciaire',
                    'rang': 2,
                    'id_importance': priorite_2,
                    'categorie_ecologique': True,
                    'habitat': False,
                    'espece': False,
                    'patrimoine_geologique': True,
                    'geo_in_situ': True,
                    # #237 — démontre les patrimoines Documents + Autre (avec précision)
                    'geo_documents': True,
                    'geo_autre': True,
                    'geo_autre_precision': 'Patrimoine glaciaire (modelés et stries glaciaires)',
                    'etat_enjeu': 'Le massif des Aiguilles Rouges présente un patrimoine géologique '
                                  'remarquable : gneiss précambriens, éclogites paléozoïques et '
                                  'modelés glaciaires quaternaires. Recul glaciaire accéléré.',
                    'description': 'Documenter et protéger les affleurements géologiques remarquables. '
                                   'Suivre l\'évolution des formes glaciaires dans le contexte '
                                   'du changement climatique.',
                    'id_utilisateur_ajout': admin
                }
            )
            # Granite carbonifère du Mont-Blanc au Plan de l'Aiguille (INPG ARA0058)
            CorEnjeuGeologie.objects.get_or_create(
                id_enjeu=enjeu, id_inpg='61',
                defaults={'nom': 'Granite carbonifère du Mont-Blanc au Plan de l\'Aiguille'}
            )
            # Eclogites paléozoïques du lac Cornu (INPG RHA0323)
            CorEnjeuGeologie.objects.get_or_create(
                id_enjeu=enjeu, id_inpg='2590',
                defaults={'nom': 'Eclogites paléozoïques du lac Cornu (Aiguilles Rouges)'}
            )
            # #237 — objets géologiques de la typologie (in situ + « Autre » avec précision).
            # Le patrimoine Documents (geo_documents) n'a pas de détail dans la typologie V2.
            for code, libelle, precision in [
                ('IS_AFFLEUREMENT', 'Affleurement remarquable', ''),
                ('IS_SITE_PALEO', 'Site paléontologique', ''),
                ('IS_GISEMENT_FOSSILIFERE', 'Gisement fossilifère', ''),
                ('IS_GEOMORPHO', 'Site géomorphologique, paysage géologique remarquable', ''),
                ('IS_AUTRE', 'Autre', 'Stries et polis glaciaires'),
            ]:
                _nom_obj = Nomenclature.objects.filter(
                    id_type__mnemonique='TYPE_OBJET_GEOLOGIQUE', cd_nomenclature=code
                ).first()
                if _nom_obj:
                    CorEnjeuObjetGeologique.objects.get_or_create(
                        id_enjeu=enjeu, id_objet_geologique=_nom_obj,
                        defaults={'precision': precision}
                    )
            # #237 — patrimoine Documents : référence papier d'exemple
            CorEnjeuFichier.objects.get_or_create(
                id_enjeu=enjeu, support='papier',
                titre='Cartographie géologique du massif (1968, archives papier)',
                defaults={'id_utilisateur_upload': admin}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

        # ==================== ENJEUX - VERCORS-ECRINS (2) ====================

        if plan_vercors:
            # Enjeu multi-sites
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_vercors,
                libelle='Continuité écologique des corridors forestiers',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Corridors forest.',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': True,
                    'processus': True,
                    'etat_enjeu': 'Fragmentation croissante due aux infrastructures.',
                    'description': 'Maintenir les connexions entre massifs forestiers pour la grande faune.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_vercors,
                libelle='Protection des populations de grands rapaces',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Grands rapaces',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': False,
                    'espece': True,
                    'processus': False,
                    'etat_enjeu': 'Populations fragiles, sensibles au dérangement.',
                    'description': 'Vautour fauve, Gypaète barbu, Aigle royal : suivi et protection.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuTaxon.objects.get_or_create(
                id_enjeu=enjeu, cd_nom=2873,
                defaults={'nom_complet': 'Gypaetus barbatus', 'nom_vern': 'Gypaète barbu'}
            )
            CorEnjeuTaxon.objects.get_or_create(
                id_enjeu=enjeu, cd_nom=2852,
                defaults={'nom_complet': 'Aquila chrysaetos', 'nom_vern': 'Aigle royal'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 3 - Priorité 2 - Patrimoine géologique - Karst
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_vercors,
                libelle='Patrimoine géologique karstique du Vercors',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Géol. karstique',
                    'rang': 2,
                    'id_importance': priorite_2,
                    'categorie_ecologique': True,
                    'habitat': False,
                    'espece': False,
                    'patrimoine_geologique': True,
                    'geo_in_situ': True,
                    'etat_enjeu': 'Le karst du Vercors constitue un patrimoine géomorphologique '
                                  'exceptionnel avec des lapiaz, grottes et réseaux souterrains. '
                                  'Certains sites sont menacés par la surfréquentation.',
                    'description': 'Protéger et valoriser le patrimoine karstique du massif : '
                                   'escarpements urgoniens, grottes, résurgences et lapiaz. '
                                   'Réguler l\'accès aux sites sensibles.',
                    'id_utilisateur_ajout': admin
                }
            )
            # Escarpements urgoniens du Cirque d'Archiane (INPG RHA0097)
            CorEnjeuGeologie.objects.get_or_create(
                id_enjeu=enjeu, id_inpg='2249',
                defaults={'nom': 'Escarpements urgoniens du Cirque d\'Archiane'}
            )
            # Faille-pli miocène de Sassenage (INPG RHA0141)
            CorEnjeuGeologie.objects.get_or_create(
                id_enjeu=enjeu, id_inpg='3927',
                defaults={'nom': 'Faille-pli miocène de Sassenage (Vercors)'}
            )
            # #237 — objets géologiques in situ : site souterrain + sous-types (cavités), géomorphologie
            for code, libelle, precision in [
                ('IS_SOUTERRAIN', 'Site souterrain', ''),
                ('IS_CAVITE_NATURELLE', 'Cavité naturelle', ''),
                ('IS_GEOMORPHO', 'Site géomorphologique, paysage géologique remarquable', ''),
                ('IS_HYDROGEO', 'Site hydrogéologique', ''),
            ]:
                _nom_obj = Nomenclature.objects.filter(
                    id_type__mnemonique='TYPE_OBJET_GEOLOGIQUE', cd_nomenclature=code
                ).first()
                if _nom_obj:
                    CorEnjeuObjetGeologique.objects.get_or_create(
                        id_enjeu=enjeu, id_objet_geologique=_nom_obj,
                        defaults={'precision': precision}
                    )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

        # ==================== ENJEUX - LAC DE REMORAY (5) ====================

        if plan_remoray:
            # Enjeu 1 - Priorité 1 - Écologique - Habitat + Processus
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Préservation de la qualité des eaux du lac',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Qualité eaux',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': False,
                    'processus': True,
                    'etat_enjeu': 'Eutrophisation modérée, surveillance nécessaire. '
                                  'Taux de phosphore total en hausse de 12% depuis 2018.',
                    'description': 'Maintenir le bon état écologique du lac et de son bassin versant. '
                                   'Suivi physico-chimique mensuel et biologique semestriel sur 6 stations.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='3150',
                defaults={'lb_hab_fr': 'Lacs eutrophes naturels avec végétation du Magnopotamion'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 2 - Priorité 1 - Écologique - Habitat + Espèce
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Conservation des tourbières et prairies humides',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Tourbières',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': True,
                    'processus': False,
                    'etat_enjeu': 'État de conservation variable selon les secteurs. '
                                  'Tourbière de Frasne bien conservée, celle du Crossat en voie d\'assèchement.',
                    'description': 'Protection et restauration des milieux tourbeux du bassin. '
                                   '45 ha de tourbières dont 12 ha en bon état de conservation.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='7110',
                defaults={'lb_hab_fr': 'Tourbières hautes actives'}
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='7230',
                defaults={'lb_hab_fr': 'Tourbières basses alcalines'}
            )
            CorEnjeuTaxon.objects.get_or_create(
                id_enjeu=enjeu, cd_nom=104398,
                defaults={'nom_complet': 'Drosera rotundifolia', 'nom_vern': 'Droséra à feuilles rondes'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 3 - Priorité 1 - Écologique - Espèce
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Protection du Balbuzard pêcheur en halte migratoire',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Balbuzard',
                    'rang': 1,
                    'id_importance': priorite_1,
                    'categorie_ecologique': True,
                    'habitat': False,
                    'espece': True,
                    'processus': False,
                    'etat_enjeu': 'Site de halte migratoire régulier pour 2-4 individus au printemps '
                                  'et 3-6 individus en automne. Possibilité de nidification future.',
                    'description': 'Suivi du Balbuzard pêcheur (Pandion haliaetus) en halte migratoire '
                                   'et préparation d\'un programme de nidification assistée.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuTaxon.objects.get_or_create(
                id_enjeu=enjeu, cd_nom=2840,
                defaults={'nom_complet': 'Pandion haliaetus', 'nom_vern': 'Balbuzard pêcheur'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 4 - Priorité 2 - Écologique - Habitat
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Conservation des prairies de fauche de montagne',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Prairies fauche',
                    'rang': 2,
                    'id_importance': priorite_2,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'espece': False,
                    'processus': False,
                    'etat_enjeu': 'Prairies menacées par l\'intensification agricole et l\'abandon. '
                                  '35 ha encore gérés traditionnellement.',
                    'description': 'Maintien des pratiques de fauche tardive et pâturage extensif. '
                                   'Convention avec 5 exploitants agricoles locaux.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuHabitat.objects.get_or_create(
                id_enjeu=enjeu, cd_hab='6520',
                defaults={'lb_hab_fr': 'Prairies de fauche de montagne'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 5 - Priorité 3 - Écologique - Processus
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Gestion des espèces exotiques envahissantes',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'EEE',
                    'rang': 3,
                    'id_importance': priorite_3,
                    'categorie_ecologique': True,
                    'habitat': False,
                    'espece': True,
                    'processus': True,
                    'etat_enjeu': 'Présence de Renouée du Japon sur 3 stations le long du Drugeon. '
                                  'Écrevisse de Californie détectée dans le lac en 2021.',
                    'description': 'Programme de lutte et de veille contre les espèces exotiques envahissantes. '
                                   'Arrachage annuel de la Renouée et piégeage des écrevisses invasives.',
                    'id_utilisateur_ajout': admin
                }
            )
            CorEnjeuTaxon.objects.get_or_create(
                id_enjeu=enjeu, cd_nom=117835,
                defaults={'nom_complet': 'Reynoutria japonica', 'nom_vern': 'Renouée du Japon'}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

            # Enjeu 6 - Priorité 3 - Patrimoine géologique - Moraines
            enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Patrimoine géomorphologique glaciaire et jurassien',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Géol. moraines',
                    'rang': 3,
                    'id_importance': priorite_3,
                    'categorie_ecologique': True,
                    'habitat': False,
                    'espece': False,
                    'patrimoine_geologique': True,
                    'geo_in_situ': True,
                    # #237 — démontre les patrimoines Ex situ + Documents
                    'geo_ex_situ': True,
                    'geo_documents': True,
                    'etat_enjeu': 'Les moraines würmiennes et le modelé glaciaire du bassin de Remoray '
                                  'témoignent de l\'histoire glaciaire du Jura. Sites bien conservés '
                                  'mais peu documentés et non valorisés.',
                    'description': 'Inventorier et protéger les formes géomorphologiques glaciaires '
                                   'du bassin : moraines, reculées, pertes et résurgences karstiques.',
                    'id_utilisateur_ajout': admin
                }
            )
            # Moraine de Joux à la Cluse-et-Mijoux (INPG FCO0021)
            CorEnjeuGeologie.objects.get_or_create(
                id_enjeu=enjeu, id_inpg='2129',
                defaults={'nom': 'Moraine de Joux à la Cluse-et-Mijoux'}
            )
            # Reculée, lac et moraine de Chalain (INPG FCO0061)
            CorEnjeuGeologie.objects.get_or_create(
                id_enjeu=enjeu, id_inpg='2185',
                defaults={'nom': 'Reculée, lac et moraine de Chalain'}
            )
            # Pertes du Doubs à Arçon (INPG FCO0018)
            CorEnjeuGeologie.objects.get_or_create(
                id_enjeu=enjeu, id_inpg='2125',
                defaults={'nom': 'Pertes du Doubs à Arçon'}
            )
            # #237 — objets géologiques in situ + ex situ (collections).
            # Le patrimoine Documents (geo_documents) n'a pas de détail dans la typologie V2.
            for code, libelle, precision in [
                ('IS_GEOMORPHO', 'Site géomorphologique, paysage géologique remarquable', ''),
                ('ES_COLL_LITHOLOGIQUE', 'Collection lithologique', ''),
                ('ES_AUTRE', 'Autre', 'Collection de blocs erratiques glaciaires'),
            ]:
                _nom_obj = Nomenclature.objects.filter(
                    id_type__mnemonique='TYPE_OBJET_GEOLOGIQUE', cd_nomenclature=code
                ).first()
                if _nom_obj:
                    CorEnjeuObjetGeologique.objects.get_or_create(
                        id_enjeu=enjeu, id_objet_geologique=_nom_obj,
                        defaults={'precision': precision}
                    )
            # #237 — patrimoine Documents : référence papier d'exemple
            CorEnjeuFichier.objects.get_or_create(
                id_enjeu=enjeu, support='papier',
                titre='Inventaire des moraines würmiennes (rapport papier, 1995)',
                defaults={'id_utilisateur_upload': admin}
            )
            enjeux_created.append(enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {enjeu.intitule_court}')

        # ==================== FCR - CAMARGUE (2) ====================

        if plan_camargue and fcr_connaissance:
            fcr, created = Enjeu.objects.update_or_create(
                id_pg=plan_camargue,
                libelle='Amélioration des connaissances sur les espèces patrimoniales',
                defaults={
                    'id_categorie': cat_fcr,
                    'intitule_court': 'Connaissance esp.',
                    'id_categorie_fcr': fcr_connaissance,
                    'description': 'Poursuivre les inventaires et le suivi des populations. '
                                   'Renforcement des partenariats avec la Tour du Valat et le CNRS.',
                    'id_utilisateur_ajout': admin
                }
            )
            fcr_created.append(fcr)
            self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

            fcr, created = Enjeu.objects.update_or_create(
                id_pg=plan_camargue,
                libelle='Renforcement des partenariats locaux',
                defaults={
                    'id_categorie': cat_fcr,
                    'intitule_court': 'Partenariats',
                    'id_categorie_fcr': fcr_ancrage,
                    'description': 'Développer les collaborations avec les acteurs du territoire. '
                                   'Conventions avec le Parc naturel régional de Camargue et les mairies.',
                    'id_utilisateur_ajout': admin
                }
            )
            fcr_created.append(fcr)
            self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

            # #370 — FCR de catégorie « Surveillance » (nouvelle catégorie)
            if fcr_surveillance:
                fcr, created = Enjeu.objects.update_or_create(
                    id_pg=plan_camargue,
                    libelle='Surveillance et police de l\'environnement sur le site',
                    defaults={
                        'id_categorie': cat_fcr,
                        'intitule_court': 'Surveillance',
                        'id_categorie_fcr': fcr_surveillance,
                        'description': 'Renforcer la surveillance du territoire et la police de '
                                       'l\'environnement (lutte contre le braconnage, contrôle de la '
                                       'fréquentation et des activités sur la réserve).',
                        'id_utilisateur_ajout': admin
                    }
                )
                fcr_created.append(fcr)
                self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

        # ==================== FCR - AIGUILLES ROUGES (2) ====================

        if plan_aiguilles and fcr_fonctionnement:
            fcr, created = Enjeu.objects.update_or_create(
                id_pg=plan_aiguilles,
                libelle='Optimisation des moyens humains et financiers',
                defaults={
                    'id_categorie': cat_fcr,
                    'intitule_court': 'Moyens',
                    'id_categorie_fcr': fcr_fonctionnement,
                    'description': 'Assurer la pérennité des moyens de gestion. '
                                   'Mutualisation des gardes avec la RNN des Contamines-Montjoie.',
                    'id_utilisateur_ajout': admin
                }
            )
            fcr_created.append(fcr)
            self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

            fcr, created = Enjeu.objects.update_or_create(
                id_pg=plan_aiguilles,
                libelle='Développement des connaissances sur le changement climatique',
                defaults={
                    'id_categorie': cat_fcr,
                    'intitule_court': 'Climat',
                    'id_categorie_fcr': fcr_connaissance,
                    'description': 'Suivre les impacts du changement climatique sur les milieux. '
                                   'Participation au programme Sentinelles du Climat.',
                    'id_utilisateur_ajout': admin
                }
            )
            fcr_created.append(fcr)
            self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

        # ==================== FCR - VERCORS-ECRINS (2) ====================

        if plan_vercors and fcr_ancrage:
            fcr, created = Enjeu.objects.update_or_create(
                id_pg=plan_vercors,
                libelle='Coordination inter-sites et inter-gestionnaires',
                defaults={
                    'id_categorie': cat_fcr,
                    'intitule_court': 'Coordination',
                    'id_categorie_fcr': fcr_fonctionnement,
                    'description': 'Harmoniser les pratiques de gestion entre les deux sites.',
                    'id_utilisateur_ajout': admin
                }
            )
            fcr_created.append(fcr)
            self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

            fcr, created = Enjeu.objects.update_or_create(
                id_pg=plan_vercors,
                libelle='Sensibilisation des usagers de la montagne',
                defaults={
                    'id_categorie': cat_fcr,
                    'intitule_court': 'Sensibilisation',
                    'id_categorie_fcr': fcr_ancrage,
                    'description': 'Informer les randonneurs et pratiquants de sports de nature.',
                    'id_utilisateur_ajout': admin
                }
            )
            fcr_created.append(fcr)
            self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

        # ==================== FCR - LAC DE REMORAY (2) ====================

        if plan_remoray and fcr_connaissance:
            fcr, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Mise en place d\'un suivi hydrologique intégré',
                defaults={
                    'id_categorie': cat_fcr,
                    'intitule_court': 'Suivi hydro.',
                    'id_categorie_fcr': fcr_connaissance,
                    'description': 'Déploiement d\'un réseau de suivi hydrologique '
                                   'couvrant le lac, les tourbières et le bassin du Drugeon. '
                                   'Partenariat avec l\'Université de Franche-Comté.',
                    'id_utilisateur_ajout': admin
                }
            )
            fcr_created.append(fcr)
            self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

            fcr, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Intégration dans les politiques territoriales',
                defaults={
                    'id_categorie': cat_fcr,
                    'intitule_court': 'Territ. intégr.',
                    'id_categorie_fcr': fcr_ancrage,
                    'description': 'Inscrire le plan de gestion dans le SAGE Haut-Doubs '
                                   'et le Contrat de rivière Drugeon. Collaboration avec la '
                                   'Communauté de communes Frasne-Drugeon.',
                    'id_utilisateur_ajout': admin
                }
            )
            fcr_created.append(fcr)
            self.log_item('créé' if created else 'mis à jour', f'FCR: {fcr.intitule_court}')

            # #731 — FCR (plan en brouillon) dont les OO ont été saisis avant
            # ses facteurs et pressions : un OO relié à la pression du FCR, un
            # autre relié à aucune → alerte en « Stratégie opérationnelle ».
            fi_fcr, _ = self._upsert_facteur(
                id_enjeu=fcr,
                libelle='Faible prise en compte de la réserve dans les documents d\'urbanisme',
                defaults={'id_utilisateur_ajout': admin},
            )
            pression_fcr, _ = Pression.objects.update_or_create(
                id_facteur_influence=fi_fcr,
                libelle='Projets d\'aménagement sans concertation avec le gestionnaire',
                defaults={'id_utilisateur_ajout': admin},
            )
            oo_relie, _ = ObjectifOperationnel.objects.update_or_create(
                id_enjeu=fcr,
                libelle='Être associé à la révision du PLUi',
                defaults={'id_utilisateur_ajout': admin},
            )
            oo_relie.pressions.set([pression_fcr])
            oo_seul, _ = ObjectifOperationnel.objects.update_or_create(
                id_enjeu=fcr,
                libelle='Siéger à la commission locale de l\'eau du SAGE',
                defaults={'id_utilisateur_ajout': admin},
            )
            oo_seul.pressions.clear()
            self.log_item('créé', 'FCR: OO sans pression (#731)')

        # ==================== RESPONSABILITÉS - CAMARGUE (3) ====================

        if site_camargue and resp_faunistique and niveau_national:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_camargue,
                id_type_responsabilite=resp_faunistique,
                id_niveau_responsabilite=niveau_national,
                defaults={
                    'description': 'Site majeur pour la reproduction du Flamant rose en France. '
                                   'Seule colonie de nidification régulière en France métropolitaine '
                                   '(10 000 couples). Accueille 50 000 oiseaux d\'eau en hiver.',
                    'id_utilisateur_ajout': admin
                }
            )
            # Lier à l'enjeu Flamant rose si existe
            enjeu_flamant = next((e for e in enjeux_created if 'Flamant' in e.libelle), None)
            if enjeu_flamant:
                CorResponsabiliteEnjeu.objects.get_or_create(
                    id_responsabilite=resp,
                    id_enjeu=enjeu_flamant
                )
            # Taxon lié
            CorResponsabiliteTaxon.objects.get_or_create(
                id_responsabilite=resp, cd_nom=2517,
                defaults={'nom_complet': 'Phoenicopterus roseus', 'nom_vern': 'Flamant rose'}
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Camargue - Faune nat.')

            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_camargue,
                id_type_responsabilite=resp_habitat,
                id_niveau_responsabilite=niveau_regional,
                defaults={
                    'description': 'Habitats saumâtres uniques en région méditerranéenne française. '
                                   'Plus grande zone humide de France (13 000 ha de marais et lagunes).',
                    'id_utilisateur_ajout': admin
                }
            )
            # Habitat lié
            CorResponsabiliteHabitat.objects.get_or_create(
                id_responsabilite=resp, cd_hab='1150',
                defaults={'lb_hab_fr': 'Lagunes côtières'}
            )
            CorResponsabiliteHabitat.objects.get_or_create(
                id_responsabilite=resp, cd_hab='1410',
                defaults={'lb_hab_fr': 'Prés-salés méditerranéens (Juncetalia maritimi)'}
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Camargue - Habitat rég.')

        if site_camargue and resp_faunistique and niveau_international:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_camargue,
                id_type_responsabilite=resp_faunistique,
                id_niveau_responsabilite=niveau_international,
                defaults={
                    'description': 'Site Ramsar d\'importance internationale pour les oiseaux d\'eau migrateurs. '
                                   'Halte migratoire majeure sur la voie de migration ouest-méditerranéenne.',
                    'id_utilisateur_ajout': admin
                }
            )
            # Lier à l'enjeu cistude si existe
            enjeu_cistude = next((e for e in enjeux_created if 'cistude' in e.libelle), None)
            if enjeu_cistude:
                CorResponsabiliteEnjeu.objects.get_or_create(
                    id_responsabilite=resp,
                    id_enjeu=enjeu_cistude
                )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Camargue - Faune internat.')

        # ==================== RESPONSABILITÉS - AIGUILLES ROUGES (3) ====================

        if site_aiguilles and resp_floristique and niveau_regional:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_aiguilles,
                id_type_responsabilite=resp_floristique,
                id_niveau_responsabilite=niveau_regional,
                defaults={
                    'description': 'Flore alpine rare et endémique des Alpes du Nord. '
                                   '847 espèces végétales inventoriées dont 23 protégées au niveau régional.',
                    'id_utilisateur_ajout': admin
                }
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Aiguilles Rouges - Flore rég.')

            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_aiguilles,
                id_type_responsabilite=resp_faunistique,
                id_niveau_responsabilite=niveau_local,
                defaults={
                    'description': 'Populations de bouquetins et chamois en expansion. '
                                   'Harde de 180 bouquetins et 350 chamois sur le massif.',
                    'id_utilisateur_ajout': admin
                }
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Aiguilles Rouges - Faune loc.')

        if site_aiguilles and resp_faunistique and niveau_regional:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_aiguilles,
                id_type_responsabilite=resp_faunistique,
                id_niveau_responsabilite=niveau_regional,
                defaults={
                    'description': 'Population de Tétras-lyre parmi les plus importantes de Haute-Savoie. '
                                   'Site de reproduction de l\'Aigle royal et du Lagopède alpin.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeu_tetras = next((e for e in enjeux_created if 'Tétras' in e.libelle), None)
            if enjeu_tetras:
                CorResponsabiliteEnjeu.objects.get_or_create(
                    id_responsabilite=resp,
                    id_enjeu=enjeu_tetras
                )
            CorResponsabiliteTaxon.objects.get_or_create(
                id_responsabilite=resp, cd_nom=2923,
                defaults={'nom_complet': 'Lyrurus tetrix', 'nom_vern': 'Tétras lyre'}
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Aiguilles Rouges - Faune rég.')

        # ==================== RESPONSABILITÉS - VERCORS (2) ====================

        if site_vercors and resp_faunistique and niveau_national:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_vercors,
                id_type_responsabilite=resp_faunistique,
                id_niveau_responsabilite=niveau_national,
                defaults={
                    'description': 'Site majeur pour la réintroduction des grands rapaces.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeu_rapaces = next((e for e in enjeux_created if 'rapaces' in e.libelle), None)
            if enjeu_rapaces:
                CorResponsabiliteEnjeu.objects.get_or_create(
                    id_responsabilite=resp,
                    id_enjeu=enjeu_rapaces
                )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Vercors - Rapaces')

            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_vercors,
                id_type_responsabilite=resp_habitat,
                id_niveau_responsabilite=niveau_regional,
                defaults={
                    'description': 'Forêts anciennes et falaises calcaires remarquables.',
                    'id_utilisateur_ajout': admin
                }
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Vercors - Habitat')

        if site_vercors and resp_geologique and niveau_regional:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_vercors,
                id_type_responsabilite=resp_geologique,
                id_niveau_responsabilite=niveau_regional,
                defaults={
                    'description': 'Patrimoine karstique d\'intérêt régional : escarpements urgoniens, '
                                   'grottes et réseaux souterrains. Le Vercors est l\'un des principaux '
                                   'massifs karstiques des Alpes françaises.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeu_karst = next((e for e in enjeux_created if 'karstique' in e.libelle), None)
            if enjeu_karst:
                CorResponsabiliteEnjeu.objects.get_or_create(
                    id_responsabilite=resp,
                    id_enjeu=enjeu_karst
                )
            CorResponsabiliteGeologie.objects.get_or_create(
                id_responsabilite=resp, id_inpg='2249',
                defaults={'nom': 'Escarpements urgoniens du Cirque d\'Archiane'}
            )
            CorResponsabiliteGeologie.objects.get_or_create(
                id_responsabilite=resp, id_inpg='3927',
                defaults={'nom': 'Faille-pli miocène de Sassenage (Vercors)'}
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Vercors - Géologie rég.')

        if site_aiguilles and resp_geologique and niveau_local:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_aiguilles,
                id_type_responsabilite=resp_geologique,
                id_niveau_responsabilite=niveau_local,
                defaults={
                    'description': 'Affleurements géologiques remarquables : gneiss précambriens, '
                                   'éclogites paléozoïques et granite du Mont-Blanc. Témoins de '
                                   'l\'histoire géologique alpine accessibles sur le massif.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeu_glaciaire = next((e for e in enjeux_created if 'glaciaire' in e.libelle), None)
            if enjeu_glaciaire:
                CorResponsabiliteEnjeu.objects.get_or_create(
                    id_responsabilite=resp,
                    id_enjeu=enjeu_glaciaire
                )
            CorResponsabiliteGeologie.objects.get_or_create(
                id_responsabilite=resp, id_inpg='61',
                defaults={'nom': 'Granite carbonifère du Mont-Blanc au Plan de l\'Aiguille'}
            )
            CorResponsabiliteGeologie.objects.get_or_create(
                id_responsabilite=resp, id_inpg='2590',
                defaults={'nom': 'Eclogites paléozoïques du lac Cornu (Aiguilles Rouges)'}
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Aiguilles Rouges - Géologie loc.')

        # ==================== RESPONSABILITÉS - LAC DE REMORAY (2) ====================

        if site_remoray and resp_faunistique and niveau_regional:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_remoray,
                id_type_responsabilite=resp_faunistique,
                id_niveau_responsabilite=niveau_regional,
                defaults={
                    'description': 'Site de halte migratoire du Balbuzard pêcheur. '
                                   'Zone d\'hivernage de la Bécassine des marais et du Râle d\'eau.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeu_balbuzard = next((e for e in enjeux_created if 'Balbuzard' in e.libelle), None)
            if enjeu_balbuzard:
                CorResponsabiliteEnjeu.objects.get_or_create(
                    id_responsabilite=resp,
                    id_enjeu=enjeu_balbuzard
                )
            CorResponsabiliteTaxon.objects.get_or_create(
                id_responsabilite=resp, cd_nom=2840,
                defaults={'nom_complet': 'Pandion haliaetus', 'nom_vern': 'Balbuzard pêcheur'}
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Remoray - Faune rég.')

        if site_remoray and resp_habitat and niveau_national:
            resp, created = Responsabilite.objects.update_or_create(
                id_site=site_remoray,
                id_type_responsabilite=resp_habitat,
                id_niveau_responsabilite=niveau_national,
                defaults={
                    'description': 'Tourbières d\'importance nationale : complexe tourbeux de Frasne-Remoray, '
                                   'inscrit au réseau national des tourbières. '
                                   'Habitats rares en bon état de conservation.',
                    'id_utilisateur_ajout': admin
                }
            )
            enjeu_tourbieres = next((e for e in enjeux_created if 'tourbières' in e.libelle), None)
            if enjeu_tourbieres:
                CorResponsabiliteEnjeu.objects.get_or_create(
                    id_responsabilite=resp,
                    id_enjeu=enjeu_tourbieres
                )
            CorResponsabiliteHabitat.objects.get_or_create(
                id_responsabilite=resp, cd_hab='7110',
                defaults={'lb_hab_fr': 'Tourbières hautes actives'}
            )
            CorResponsabiliteHabitat.objects.get_or_create(
                id_responsabilite=resp, cd_hab='7230',
                defaults={'lb_hab_fr': 'Tourbières basses alcalines'}
            )
            responsabilites_created.append(resp)
            self.log_item('créé' if created else 'mis à jour', f'Responsabilité: Remoray - Habitat nat.')

        # ==================== FACTEURS D'INFLUENCE ET PRESSIONS ====================

        facteurs_created = []
        pressions_created = []

        # Camargue - Habitats humides : facteurs d'influence
        enjeu_hab_humides = next((e for e in enjeux_created if 'habitats humides' in e.libelle), None)
        if enjeu_hab_humides:
            fi, created = self._upsert_facteur(
                id_enjeu=enjeu_hab_humides,
                libelle='Modification du régime hydrologique',
                defaults={
                    'description': 'Les aménagements du Rhône et la gestion agricole perturbent '
                                   'le fonctionnement hydrologique naturel des zones humides.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi)
            self.log_item('créé' if created else 'mis à jour', f'Facteur: {fi.libelle}')

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Endiguement du Rhône',
                defaults={
                    'description': 'Les digues limitent les échanges naturels entre le fleuve et les marais.',
                    'id_type_pression': self._get_pressref('2.1.1'),
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Pompages agricoles',
                defaults={
                    'description': 'Les prélèvements d\'eau pour la riziculture réduisent les niveaux des nappes.',
                    'id_type_pression': self._get_pressref('2.1.1'),
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

            fi, created = self._upsert_facteur(
                id_enjeu=enjeu_hab_humides,
                libelle='Urbanisation et artificialisation',
                defaults={
                    'description': 'Pression foncière croissante en périphérie de la réserve.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi)
            self.log_item('créé' if created else 'mis à jour', f'Facteur: {fi.libelle}')

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Extension des zones bâties',
                defaults={
                    'description': 'Construction de lotissements et infrastructures touristiques.',
                    'id_type_pression': self._get_pressref('1.1'),
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

        # Camargue - Flamant rose : facteur d'influence
        enjeu_flamant = next((e for e in enjeux_created if 'Flamant' in e.libelle), None)
        if enjeu_flamant:
            fi, created = self._upsert_facteur(
                id_enjeu=enjeu_flamant,
                libelle='Fréquentation touristique',
                defaults={
                    'description': 'L\'afflux de visiteurs perturbe les zones de nidification et d\'alimentation.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi)
            self.log_item('créé' if created else 'mis à jour', f'Facteur: {fi.libelle}')

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Dérangement en période de nidification',
                defaults={
                    'description': 'Survol de drones et approche des photographes perturbant les colonies.',
                    'id_type_pression': self._get_pressref('1.4.2'),
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Bruit des activités nautiques',
                defaults={
                    'description': 'Navigation motorisée à proximité des zones de repos.',
                    'id_type_pression': self._get_pressref('2.4'),
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

        # Aiguilles Rouges - Pelouses alpines : facteur d'influence
        enjeu_pelouses = next((e for e in enjeux_created if 'pelouses alpines' in e.libelle), None)
        if enjeu_pelouses:
            fi, created = self._upsert_facteur(
                id_enjeu=enjeu_pelouses,
                libelle='Changement climatique',
                defaults={
                    'description': 'Le réchauffement modifie la distribution altitudinale des espèces végétales.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi)
            self.log_item('créé' if created else 'mis à jour', f'Facteur: {fi.libelle}')

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Remontée de la limite forestière',
                defaults={
                    'description': 'Les arbustes colonisent progressivement les pelouses d\'altitude.',
                    'id_type_pression': self._get_pressref('3.3'),
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

            fi, created = self._upsert_facteur(
                id_enjeu=enjeu_pelouses,
                libelle='Surfréquentation des sentiers',
                defaults={
                    'description': 'Le piétinement des randonneurs dégrade les pelouses fragiles.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi)
            self.log_item('créé' if created else 'mis à jour', f'Facteur: {fi.libelle}')

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Érosion des sentiers de randonnée',
                defaults={
                    'description': 'Plus de 500 passages par jour en haute saison sur certains sentiers.',
                    'id_type_pression': self._get_pressref('1.3.1'),
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

        # Aiguilles Rouges - Tétras-lyre : facteur d'influence
        enjeu_tetras = next((e for e in enjeux_created if 'Tétras-lyre' in e.libelle), None)
        if enjeu_tetras:
            fi, created = self._upsert_facteur(
                id_enjeu=enjeu_tetras,
                libelle='Activités hivernales',
                defaults={
                    'description': 'Le ski de randonnée et les raquettes perturbent les zones d\'hivernage.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi)
            self.log_item('créé' if created else 'mis à jour', f'Facteur: {fi.libelle}')

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Dérangement hivernal du tétras-lyre',
                defaults={
                    'description': 'L\'envol forcé des oiseaux en hiver augmente leur dépense énergétique.',
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

        # Remoray - Qualité eaux : facteur d'influence
        enjeu_qualite = next((e for e in enjeux_created if 'qualité des eaux' in e.libelle), None)
        if enjeu_qualite:
            fi, created = self._upsert_facteur(
                id_enjeu=enjeu_qualite,
                libelle='Activités agricoles du bassin versant',
                defaults={
                    'description': 'Les pratiques agricoles intensives contribuent à l\'eutrophisation du lac.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi)
            self.log_item('créé' if created else 'mis à jour', f'Facteur: {fi.libelle}')

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Lessivage des engrais',
                defaults={
                    'description': 'Apports de nitrates et phosphates par ruissellement.',
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Effluents d\'élevage',
                defaults={
                    'description': 'Rejets des exploitations laitières dans les affluents du lac.',
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

        # Remoray - Tourbières : facteur d'influence
        enjeu_tourbieres = next((e for e in enjeux_created if 'tourbières' in e.libelle.lower()), None)
        if enjeu_tourbieres:
            fi, created = self._upsert_facteur(
                id_enjeu=enjeu_tourbieres,
                libelle='Assèchement des zones humides',
                defaults={
                    'description': 'Le drainage ancien et le changement climatique entraînent '
                                   'un assèchement progressif des tourbières.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi)
            self.log_item('créé' if created else 'mis à jour', f'Facteur: {fi.libelle}')

            p, created = Pression.objects.update_or_create(
                id_facteur_influence=fi,
                libelle='Réseaux de drainage historiques',
                defaults={
                    'description': 'Fossés de drainage creusés au XIXe siècle toujours actifs.',
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p)

        # =====================================================================
        # OLTs et Niveaux d'Exigence
        # =====================================================================
        olts_created = []
        nes_created = []

        # Camargue - Habitats humides : OLT + niveaux d'exigence
        enjeu_hab_humides = next((e for e in enjeux_created if 'habitats humides' in e.libelle.lower()), None)
        if enjeu_hab_humides:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_hab_humides,
                libelle='Restaurer et maintenir un fonctionnement hydrologique naturel',
                defaults={
                    'description': 'Atteindre un régime hydrologique permettant le maintien '
                                   'des communautés végétales et animales caractéristiques '
                                   'des zones humides camarguaises.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Surface en bon état de conservation ≥ 70%',
                defaults={
                    'description': 'Au moins 70% de la surface des habitats humides '
                                   'doit être en bon état de conservation.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

            ne2, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Débit écologique minimal respecté 90% du temps',
                defaults={
                    'description': 'Le débit écologique minimal doit être respecté '
                                   'au moins 90% du temps sur les cours d\'eau alimentant les zones humides.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne2)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne2.libelle[:50]}')

        # Camargue - Flamant rose : OLT
        enjeu_flamant = next((e for e in enjeux_created if 'flamant' in e.libelle.lower()), None)
        if enjeu_flamant:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_flamant,
                libelle='Maintenir une population nicheuse viable à long terme',
                defaults={
                    'description': 'Assurer le maintien d\'une population reproductrice '
                                   'de flamants roses en Camargue avec un succès de '
                                   'reproduction régulier.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Succès de reproduction ≥ 0.5 jeune/couple/an',
                defaults={
                    'description': 'Le taux de reproduction moyen doit atteindre '
                                   'au moins 0.5 jeune à l\'envol par couple reproducteur.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

        # Camargue - Cistude : OLT + NE
        enjeu_cistude = next((e for e in enjeux_created if 'cistude' in e.libelle.lower()), None)
        if enjeu_cistude:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_cistude,
                libelle='Restaurer la connectivité entre les noyaux de population',
                defaults={
                    'description': 'Rétablir des corridors fonctionnels entre les '
                                   'sous-populations de cistude et maintenir des sites '
                                   'de ponte favorables.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Au moins 3 sites de ponte actifs maintenus',
                defaults={
                    'description': 'Maintenir au minimum 3 sites de ponte '
                                   'régulièrement fréquentés par les femelles.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

        # Aiguilles Rouges - Pelouses alpines : 2 OLTs
        enjeu_pelouses = next((e for e in enjeux_created if 'pelouses alpines' in e.libelle.lower()), None)
        if enjeu_pelouses:
            # OLT 1 : flore
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_pelouses,
                libelle='Préserver les stations relictuelles d\'espèces arctico-alpines',
                defaults={
                    'description': 'Protéger et suivre les stations d\'espèces '
                                   'arctico-alpines en limite d\'aire comme témoins '
                                   'du changement climatique.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Pas de disparition de station connue sur 10 ans',
                defaults={
                    'description': 'Aucune station d\'espèce arctico-alpine recensée '
                                   'ne doit disparaître sur la durée du plan.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

            # OLT 2 : érosion
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_pelouses,
                libelle='Canaliser la fréquentation pour limiter l\'érosion',
                defaults={
                    'description': 'Réduire l\'impact du piétinement hors sentier '
                                   'et restaurer les zones dégradées par une '
                                   'gestion adaptée de la fréquentation.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Réduction de 50% des surfaces érodées hors sentier',
                defaults={
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

        # Aiguilles Rouges - Tétras-lyre : OLT + NE
        enjeu_tetras = next((e for e in enjeux_created if 'tétras' in e.libelle.lower()), None)
        if enjeu_tetras:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_tetras,
                libelle='Stabiliser la population de tétras-lyre',
                defaults={
                    'description': 'Maintenir un effectif viable de tétras-lyre '
                                   'en réduisant les sources de dérangement '
                                   'en période critique (hivernage, reproduction).',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Tendance démographique stable ou positive sur 5 ans',
                defaults={
                    'description': 'L\'indice d\'abondance au chant doit montrer '
                                   'une tendance stable ou en hausse.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

        # Vercors - Grands rapaces : OLT + NE
        enjeu_rapaces = next((e for e in enjeux_created if 'rapaces' in e.libelle.lower()), None)
        if enjeu_rapaces:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_rapaces,
                libelle='Consolider les noyaux de population de grands rapaces',
                defaults={
                    'description': 'Assurer la pérennité des couples nicheurs et '
                                   'favoriser l\'installation de nouveaux couples '
                                   'dans les zones favorables du massif.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Au moins 2 couples nicheurs de gypaète dans le massif',
                defaults={
                    'description': 'L\'objectif est d\'atteindre au minimum 2 couples '
                                   'nicheurs de gypaète barbu installés durablement.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

            ne2, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Succès de reproduction du gypaète ≥ 0.4 jeune/couple/an',
                defaults={
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne2)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne2.libelle[:50]}')

        # Remoray - Qualité des eaux : OLT + NE
        enjeu_eaux = next((e for e in enjeux_created if 'qualité' in e.libelle.lower() and 'eaux' in e.libelle.lower()), None)
        if enjeu_eaux:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_eaux,
                libelle='Atteindre le bon état écologique du lac',
                defaults={
                    'description': 'Réduire les apports en nutriments pour atteindre '
                                   'le bon état écologique au sens de la DCE.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Concentration en phosphore total < 20 µg/L',
                defaults={
                    'description': 'La concentration moyenne annuelle en phosphore '
                                   'total dans la colonne d\'eau doit rester '
                                   'inférieure au seuil de bon état.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

        # Remoray - Tourbières : OLT + NE
        enjeu_tourbieres = next((e for e in enjeux_created if 'tourbières' in e.libelle.lower()), None)
        if enjeu_tourbieres:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_tourbieres,
                libelle='Restaurer le fonctionnement hydrologique des tourbières',
                defaults={
                    'description': 'Rétablir des niveaux d\'eau favorables au '
                                   'maintien des communautés turficoles et à '
                                   'l\'accumulation de tourbe.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Niveau piézométrique moyen ≤ 20 cm sous la surface',
                defaults={
                    'description': 'Le niveau moyen de la nappe ne doit pas '
                                   'descendre à plus de 20 cm sous la surface '
                                   'pendant la saison de végétation.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

        # Remoray - Balbuzard pêcheur : OLT + NE
        enjeu_balbuzard = next((e for e in enjeux_created if 'balbuzard' in e.libelle.lower()), None)
        if enjeu_balbuzard:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_balbuzard,
                libelle='Garantir la quiétude du site en période de migration',
                defaults={
                    'description': 'Assurer des conditions d\'accueil optimales '
                                   'pour les balbuzards en halte migratoire '
                                   'en limitant les dérangements sur le lac.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Présence régulière ≥ 3 individus en halte migratoire',
                defaults={
                    'description': 'Le site doit accueillir au minimum 3 balbuzards '
                                   'en halte migratoire régulière chaque saison '
                                   '(printemps et automne).',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

            ne2, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Durée moyenne de halte ≥ 5 jours par individu',
                defaults={
                    'description': 'La durée moyenne de séjour des balbuzards en halte '
                                   'doit atteindre au moins 5 jours, indicateur de la '
                                   'qualité du site d\'accueil.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne2)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne2.libelle[:50]}')

        # Remoray - Prairies de fauche : OLT + NE
        enjeu_prairies = next((e for e in enjeux_created if 'prairies de fauche' in e.libelle.lower()), None)
        if enjeu_prairies:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_prairies,
                libelle='Maintenir les prairies de fauche en gestion extensive',
                defaults={
                    'description': 'Conserver les surfaces de prairies de fauche '
                                   'gérées de manière extensive et restaurer les '
                                   'parcelles abandonnées ou intensifiées.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Surface en fauche tardive ≥ 30 ha',
                defaults={
                    'description': 'Maintenir au minimum 30 ha de prairies '
                                   'gérées en fauche tardive (après le 15 juillet).',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

            ne2, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Richesse floristique ≥ 25 espèces/relevé',
                defaults={
                    'description': 'La richesse spécifique moyenne des relevés '
                                   'phytosociologiques doit rester supérieure à '
                                   '25 espèces par relevé standardisé.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne2)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne2.libelle[:50]}')

        # Remoray - EEE : OLT + NE
        enjeu_eee = next((e for e in enjeux_created if e.intitule_court == 'EEE'), None)
        if enjeu_eee:
            olt, created = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_eee,
                libelle='Contenir et réduire les populations d\'EEE',
                defaults={
                    'description': 'Empêcher l\'extension des espèces exotiques '
                                   'envahissantes et réduire les surfaces colonisées '
                                   'par des campagnes d\'arrachage et de piégeage.',
                    'id_utilisateur_ajout': admin
                }
            )
            olts_created.append(olt)
            self.log_item('créé' if created else 'mis à jour', f'OLT: {olt.libelle[:50]}')

            ne, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Pas de nouvelle station de Renouée du Japon',
                defaults={
                    'description': 'Aucune nouvelle station de Renouée du Japon '
                                   'ne doit apparaître sur le bassin versant du lac.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne.libelle[:50]}')

            ne2, created = NiveauExigence.objects.update_or_create(
                id_olt=olt,
                libelle='Réduction de 50% des surfaces colonisées par la Renouée',
                defaults={
                    'description': 'Réduire de moitié les surfaces colonisées par '
                                   'la Renouée du Japon grâce aux campagnes annuelles '
                                   'd\'arrachage.',
                    'id_utilisateur_ajout': admin
                }
            )
            nes_created.append(ne2)
            self.log_item('créé' if created else 'mis à jour', f'NE: {ne2.libelle[:50]}')

        # =====================================================================
        # Objectifs Opérationnels (OO) et Résultats Attendus (RA)
        # =====================================================================
        oos_created = []
        ras_created = []

        # Camargue - Habitats humides : OO liés aux facteurs d'influence
        if enjeu_hab_humides:
            facteur_urbain = next((f for f in facteurs_created if 'urbanisation' in f.libelle.lower() or 'urbain' in f.libelle.lower()), None)
            facteur_hydro = next((f for f in facteurs_created if 'hydrologique' in f.libelle.lower() or 'hydraulique' in f.libelle.lower()), None)

            pression_urbain = Pression.objects.filter(id_facteur_influence=facteur_urbain).first()
            oo, created = self._upsert_oo(
                ancre=pression_urbain,
                libelle='Réduire la pression urbaine sur les zones humides',
                defaults={
                    'description': 'Mettre en place des mesures de protection et de gestion '
                                   'pour limiter l\'impact de l\'urbanisation sur les habitats humides.',
                    'id_utilisateur_ajout': admin
                }
            )
            if pression_urbain:
                oo.pressions.add(pression_urbain)
            oos_created.append(oo)
            self.log_item('créé' if created else 'mis à jour', f'OO: {oo.libelle[:50]}')

            ra, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo,
                libelle='Zéro nouvelle emprise urbaine dans le périmètre de protection',
                defaults={
                    'description': 'Aucune nouvelle construction ou emprise urbaine ne doit être autorisée '
                                   'dans le périmètre de protection rapprochée de la réserve.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra.libelle[:50]}')

            ra2, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo,
                libelle='Réduction de 30% des rejets polluants',
                defaults={
                    'description': 'Réduire de 30% les rejets polluants d\'origine urbaine '
                                   'dans les cours d\'eau alimentant la réserve.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra2)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra2.libelle[:50]}')

            pression_hydro = Pression.objects.filter(id_facteur_influence=facteur_hydro).first()
            oo2, created = self._upsert_oo(
                ancre=pression_hydro,
                libelle='Restaurer le régime hydrologique naturel',
                defaults={
                    'description': 'Agir sur les ouvrages hydrauliques pour restaurer un régime '
                                   'hydrologique compatible avec le maintien des habitats humides.',
                    'id_utilisateur_ajout': admin
                }
            )
            if pression_hydro:
                oo2.pressions.add(pression_hydro)
            oos_created.append(oo2)
            self.log_item('créé' if created else 'mis à jour', f'OO: {oo2.libelle[:50]}')

            ra3, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo2,
                libelle='Débit écologique respecté sur 3 ouvrages principaux',
                defaults={
                    'description': 'Les 3 ouvrages hydrauliques principaux respectent '
                                   'le débit écologique minimal 90% du temps.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra3)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra3.libelle[:50]}')

        # Lac de Remoray - Tourbières : OO
        enjeu_tourbieres = next((e for e in enjeux_created if 'tourbières' in e.libelle.lower()), None)
        facteur_assechement = next((f for f in facteurs_created if 'assèchement' in f.libelle.lower()), None)
        if enjeu_tourbieres:
            pression_assechement = Pression.objects.filter(id_facteur_influence=facteur_assechement).first()
            oo_tourb, created = self._upsert_oo(
                ancre=pression_assechement,
                libelle='Maintenir le niveau piézométrique des tourbières',
                defaults={
                    'description': 'Surveiller et maintenir le niveau piézométrique '
                                   'compatible avec le fonctionnement des tourbières.',
                    'id_utilisateur_ajout': admin
                }
            )
            if pression_assechement:
                oo_tourb.pressions.add(pression_assechement)
            oos_created.append(oo_tourb)
            self.log_item('créé' if created else 'mis à jour', f'OO: {oo_tourb.libelle[:50]}')

            ra_piezo, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo_tourb,
                libelle='Niveau piézométrique stable à ±10 cm sur 5 ans',
                defaults={
                    'description': 'Le niveau piézométrique des tourbières reste stable '
                                   'avec une variation maximale de ±10 cm sur 5 années consécutives.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra_piezo)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra_piezo.libelle[:50]}')

            ra_drains, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo_tourb,
                libelle='80% des drains historiques neutralisés',
                defaults={
                    'description': 'Bouchage ou mise hors service d\'au moins 80% des fossés '
                                   'de drainage historiques identifiés sur les 8 tourbières.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra_drains)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra_drains.libelle[:50]}')

            # OO 2 : Restauration végétation turficole
            # Créer un facteur d'influence pour la colonisation ligneuse
            fi_colonisation, _ = self._upsert_facteur(
                id_enjeu=enjeu_tourbieres,
                libelle='Colonisation ligneuse des tourbières',
                defaults={
                    'description': 'La colonisation par les bouleaux et saules, '
                                   'favorisée par l\'assèchement, dégrade les '
                                   'communautés végétales turficoles.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi_colonisation)

            pression_colonisation = Pression.objects.filter(id_facteur_influence=fi_colonisation).first()
            if not pression_colonisation:
                pression_colonisation, _ = Pression.objects.update_or_create(
                    id_facteur_influence=fi_colonisation,
                    libelle='Colonisation par bouleaux et saules',
                    defaults={
                        'description': 'Progression des ligneux favorisée par l\'assèchement des tourbières.',
                        'id_utilisateur_ajout': admin
                    }
                )
                pressions_created.append(pression_colonisation)
            oo_veg, created = self._upsert_oo(
                ancre=pression_colonisation,
                libelle='Restaurer les communautés végétales turficoles',
                defaults={
                    'description': 'Favoriser la recolonisation par les sphaignes et espèces '
                                   'caractéristiques des tourbières actives (droséras, linaigrettes).',
                    'id_utilisateur_ajout': admin
                }
            )
            if pression_colonisation:
                oo_veg.pressions.add(pression_colonisation)
            # Also link to assechement pression to test M2M multi-link
            if pression_assechement:
                oo_veg.pressions.add(pression_assechement)
            oos_created.append(oo_veg)
            self.log_item('créé' if created else 'mis à jour', f'OO: {oo_veg.libelle[:50]}')

            ra_sphaignes, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo_veg,
                libelle='Recouvrement des sphaignes > 30% sur 5 tourbières',
                defaults={
                    'description': 'Augmenter le recouvrement des sphaignes à plus de 30% '
                                   'sur au moins 5 des 8 tourbières inventoriées.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra_sphaignes)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra_sphaignes.libelle[:50]}')

        # Lac de Remoray - Qualité des eaux : OO
        enjeu_qualite = next((e for e in enjeux_created if 'qualité des eaux' in e.libelle), None)
        facteur_agricole = next((f for f in facteurs_created if 'agricoles du bassin' in f.libelle.lower()), None)
        if enjeu_qualite:
            pression_agricole = Pression.objects.filter(id_facteur_influence=facteur_agricole).first()
            oo_qualite, created = self._upsert_oo(
                ancre=pression_agricole,
                libelle='Réduire les apports en nutriments d\'origine agricole',
                defaults={
                    'description': 'Réduire de 30% les flux de phosphore et d\'azote '
                                   'entrant dans le lac depuis le bassin versant agricole.',
                    'id_utilisateur_ajout': admin
                }
            )
            if pression_agricole:
                oo_qualite.pressions.add(pression_agricole)
            oos_created.append(oo_qualite)
            self.log_item('créé' if created else 'mis à jour', f'OO: {oo_qualite.libelle[:50]}')

            ra_phosphore, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo_qualite,
                libelle='Flux de phosphore < 80 kg P/an d\'ici 2028',
                defaults={
                    'description': 'Réduction du flux annuel de phosphore entrant dans le lac '
                                   'en dessous de 80 kg P/an (contre 125 kg actuellement).',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra_phosphore)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra_phosphore.libelle[:50]}')

            ra_conventions, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo_qualite,
                libelle='100% des exploitations riveraines sous convention',
                defaults={
                    'description': '12 exploitations agricoles du bassin versant signent '
                                   'une convention de bonnes pratiques (limitation intrants, bandes enherbées).',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra_conventions)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra_conventions.libelle[:50]}')

        # Lac de Remoray - EEE : OO
        enjeu_eee = next((e for e in enjeux_created if 'exotiques envahissantes' in e.libelle.lower()), None)
        if enjeu_eee:
            # Créer un facteur d'influence pour les EEE
            fi_eee, _ = self._upsert_facteur(
                id_enjeu=enjeu_eee,
                libelle='Propagation des espèces exotiques envahissantes',
                defaults={
                    'description': 'La Renouée du Japon et l\'écrevisse de Californie '
                                   'se propagent le long du Drugeon et dans le lac.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi_eee)

            pression_eee = Pression.objects.filter(id_facteur_influence=fi_eee).first()
            if not pression_eee:
                pression_eee, _ = Pression.objects.update_or_create(
                    id_facteur_influence=fi_eee,
                    libelle='Introduction et propagation d\'espèces exotiques',
                    defaults={
                        'description': 'Progression de la Renouée du Japon et de l\'écrevisse de Californie.',
                        'id_utilisateur_ajout': admin
                    }
                )
                pressions_created.append(pression_eee)
            oo_eee, created = self._upsert_oo(
                ancre=pression_eee,
                libelle='Contenir l\'expansion de la Renouée du Japon',
                defaults={
                    'description': 'Empêcher la progression des 3 stations connues de Renouée '
                                   'du Japon et réduire leur surface de 50% d\'ici 2030.',
                    'id_utilisateur_ajout': admin
                }
            )
            if pression_eee:
                oo_eee.pressions.add(pression_eee)
            oos_created.append(oo_eee)
            self.log_item('créé' if created else 'mis à jour', f'OO: {oo_eee.libelle[:50]}')

            ra_renouee, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo_eee,
                libelle='Surface des stations de Renouée réduite de 50%',
                defaults={
                    'description': 'La surface cumulée des 3 stations de Renouée du Japon '
                                   'passe de 450 m² à moins de 225 m² d\'ici 2030.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra_renouee)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra_renouee.libelle[:50]}')

        # =====================================================================
        # Objectifs Opérationnels des FCR — démonstration du modèle FCR
        # =====================================================================
        # Évolution du modèle FCR : un OO de FCR est rattaché DIRECTEMENT au FCR
        # (champ ``id_enjeu``), sans passer par un facteur d'influence ni une
        # pression — contrairement à un enjeu classique où l'OO descend
        # obligatoirement d'une pression. Les facteurs/pressions d'un FCR, quand
        # ils existent, sont purement DESCRIPTIFS et n'ancrent jamais un OO.
        #
        # On illustre ici les deux configurations désormais possibles pour un FCR :
        #   (A) un FCR avec des OO rattachés directement, SANS aucun facteur/pression ;
        #   (B) un FCR portant des facteurs/pressions DESCRIPTIFS, avec malgré tout
        #       ses OO rattachés directement au FCR (et non aux pressions).

        # --- (A) FCR Camargue « Connaissance esp. » : OO directs, sans facteur ---
        fcr_connaissance_camargue = next(
            (f for f in fcr_created
             if 'connaissances sur les espèces patrimoniales' in f.libelle.lower()),
            None
        )
        if fcr_connaissance_camargue:
            # OO rattaché directement au FCR via id_enjeu : aucune pression.
            oo_fcr_a, created = ObjectifOperationnel.objects.update_or_create(
                id_enjeu=fcr_connaissance_camargue,
                libelle='Compléter l\'inventaire des espèces patrimoniales du site',
                defaults={
                    'description': 'Mener les campagnes d\'inventaire ciblées (avifaune, '
                                   'entomofaune, flore) pour combler les lacunes de connaissance. '
                                   'OO rattaché directement au FCR, sans facteur ni pression.',
                    'id_utilisateur_ajout': admin
                }
            )
            oos_created.append(oo_fcr_a)
            self.log_item('créé' if created else 'mis à jour', f'OO (FCR direct): {oo_fcr_a.libelle[:50]}')

            ra_fcr_a, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo_fcr_a,
                libelle='Atlas des espèces patrimoniales publié d\'ici 2030',
                defaults={
                    'description': 'Un atlas synthétisant les données d\'inventaire est publié '
                                   'et mis à disposition des partenaires scientifiques.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra_fcr_a)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra_fcr_a.libelle[:50]}')

        # --- (B) FCR Camargue « Partenariats » : facteurs descriptifs + OO directs ---
        fcr_partenariats_camargue = next(
            (f for f in fcr_created
             if 'renforcement des partenariats locaux' in f.libelle.lower()),
            None
        )
        if fcr_partenariats_camargue:
            # Facteur d'influence DESCRIPTIF rattaché au FCR (n'ancre aucun OO).
            fi_fcr, created = self._upsert_facteur(
                id_enjeu=fcr_partenariats_camargue,
                libelle='Multiplicité des acteurs du territoire',
                defaults={
                    'description': 'Le territoire compte de nombreux acteurs (collectivités, '
                                   'agriculteurs, associations) dont la coordination conditionne '
                                   'la réussite de la gestion. Facteur purement descriptif.',
                    'id_utilisateur_ajout': admin
                }
            )
            facteurs_created.append(fi_fcr)
            self.log_item('créé' if created else 'mis à jour', f'Facteur (FCR): {fi_fcr.libelle[:50]}')

            # Pression DESCRIPTIVE sous ce facteur (toujours sans lien avec l'OO).
            p_fcr, created = Pression.objects.update_or_create(
                id_facteur_influence=fi_fcr,
                libelle='Concurrence des usages sur le foncier',
                defaults={
                    'description': 'Les intérêts agricoles, touristiques et de conservation '
                                   'entrent parfois en concurrence. Élément de contexte.',
                    'id_utilisateur_ajout': admin
                }
            )
            pressions_created.append(p_fcr)

            # OO rattaché DIRECTEMENT au FCR (id_enjeu) malgré la présence du
            # facteur/pression ci-dessus : on ne lie surtout pas l'OO à p_fcr.
            oo_fcr_b, created = ObjectifOperationnel.objects.update_or_create(
                id_enjeu=fcr_partenariats_camargue,
                libelle='Formaliser des conventions de partenariat avec les acteurs clés',
                defaults={
                    'description': 'Signer des conventions pluriannuelles avec le PNR de Camargue '
                                   'et les communes riveraines. OO rattaché directement au FCR, '
                                   'les facteurs/pressions du FCR restant descriptifs.',
                    'id_utilisateur_ajout': admin
                }
            )
            oos_created.append(oo_fcr_b)
            self.log_item('créé' if created else 'mis à jour', f'OO (FCR direct): {oo_fcr_b.libelle[:50]}')

            ra_fcr_b, created = ResultatAttendu.objects.update_or_create(
                id_oo=oo_fcr_b,
                libelle='Au moins 5 conventions actives signées',
                defaults={
                    'description': 'Cinq conventions de partenariat au minimum sont signées '
                                   'et effectives sur la durée du plan.',
                    'id_utilisateur_ajout': admin
                }
            )
            ras_created.append(ra_fcr_b)
            self.log_item('créé' if created else 'mis à jour', f'RA: {ra_fcr_b.libelle[:50]}')

        self.log_summary(len(oos_created), 'objectifs opérationnels')
        self.log_summary(len(ras_created), 'résultats attendus')

        # =====================================================================
        # Indicateurs, Métriques et Mesures
        # =====================================================================
        indicateurs_created = []
        metriques_created = []
        mesures_created = []

        # Récupérer nomenclatures indicateurs/métriques
        type_ind_etat = self._get_nomenclature('TYPE_INDICATEUR', 'ETAT')
        type_ind_pression = self._get_nomenclature('TYPE_INDICATEUR', 'PRESSION')
        type_ind_reponse = self._get_nomenclature('TYPE_INDICATEUR', 'REPONSE')
        type_met_numerique = self._get_nomenclature('TYPE_METRIQUE', 'NUMERIQUE')
        type_met_chiffre = self._get_nomenclature('TYPE_METRIQUE', 'CHIFFRE')
        type_met_texte = self._get_nomenclature('TYPE_METRIQUE', 'TEXTE')
        type_met_indetermine = self._get_nomenclature('TYPE_METRIQUE', 'INDETERMINE')
        # #452 — Format de métrique : GRILLE active la grille de scoring 5 niveaux
        # (comme les indicateurs d'état/pression) pour un indicateur de réponse.
        format_grille = self._get_nomenclature('FORMAT_METRIQUE', 'GRILLE')

        from datetime import date

        # --- Camargue - NE "Surface en bon état de conservation ≥ 70%" ---
        ne_surface = next((ne for ne in nes_created if 'Surface en bon état' in ne.libelle), None)
        if ne_surface and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_surface,
                nom_indicateur='Surface des habitats humides en bon état de conservation',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': True,
                    'description': 'Pourcentage de la surface totale des habitats humides '
                                   'en bon ou très bon état de conservation.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            # Métrique 1 : numérique avec seuils
            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Pourcentage de surface en bon état',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': '%',
                    'ponderation': 1.0,
                    'etat_reference': 'Référence : 85% en 2015',
                    'sens_variation': 'CROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 0, 'score_1_sup': 20,
                    'score_1_label': 'Très dégradé',
                    'score_2_inf': 20, 'score_2_sup': 40,
                    'score_2_label': 'Dégradé',
                    'score_2_sup_inclusive': False,
                    'score_3_inf': 40, 'score_3_sup': 60,
                    'score_3_label': 'Moyen',
                    'score_4_inf': 60, 'score_4_sup': 80,
                    'score_4_label': 'Bon',
                    'score_4_sup_inclusive': False,
                    'score_5_inf': 80, 'score_5_sup': 100,
                    'score_5_label': 'Très bon',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            # Mesures
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2022, 6, 15),
                defaults={'valeur': '62', 'commentaire': 'Campagne terrain juin 2022', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 6, 20),
                defaults={'valeur': '65', 'commentaire': 'Amélioration après restauration du marais sud', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # #247 — Bloc de scoring complémentaire : grille décroissante en OU.
            # Si la valeur passe en territoire négatif (anomalie capteur),
            # on applique une grille inverse pour signaler une dégradation.
            met.score_blocks.all().delete()
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=1, logical_op='OR',
                sens_variation='DECROISSANT',
                score_1_inf=110, score_1_sup=200,
                score_2_inf=105, score_2_sup=110,
                score_3_inf=100, score_3_sup=105,
                score_4_inf=-10, score_4_sup=0,
                score_5_inf=-100, score_5_sup=-10,
                has_borne_score1=True, has_borne_score5=True,
            )

            # Métrique 2 : qualitative
            met2, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='État de la végétation halophile',
                defaults={
                    'type_metrique': type_met_texte,
                    'score_1_label': 'Absente',
                    'score_2_label': 'Résiduelle',
                    'score_3_label': 'Partielle',
                    'score_4_label': 'Bien développée',
                    'score_5_label': 'Optimale',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met2)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met2, date_mesure=date(2023, 7, 10),
                defaults={'valeur': 'Bien développée', 'commentaire': 'Relevé phytosociologique', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # Métrique 3 : type indéterminé (#208) — saisie à préciser plus tard
            met3, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Diversité fonctionnelle (à préciser)',
                defaults={
                    'type_metrique': type_met_indetermine,
                    'description': 'Méthodologie de mesure à définir avec le comité scientifique. '
                                   'Pourra basculer en numérique (indice multivarié) ou texte qualitatif.',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met3)

            # #339 — Métrique de type indéterminé SANS intitulé (l'intitulé n'est
            # plus obligatoire pour ce type). Démontre la saisie d'une métrique
            # « à préciser » avant même d'en avoir défini le nom.
            met_sans_nom, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='',
                type_metrique=type_met_indetermine,
                defaults={
                    'description': 'Métrique indéterminée laissée sans intitulé (#339).',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_sans_nom)

            # #917 / #918 — grille numérique à niveaux « non utilisés » :
            # « mauvais » et « bon » décochés, limites 0,3 (incluse dans
            # « moyen ») et 0,4 (incluse dans « très bon »). Le « inclus dans »
            # d'une limite qui saute un niveau décoché est porté par le niveau
            # actif de valeur inférieure (`inclusivite_palier()`).
            met_niveaux, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique="Ratio d'espèces typiques (niveaux non utilisés)",
                defaults={
                    'type_metrique': type_met_numerique,
                    'ponderation': 1.0,
                    'sens_variation': 'CROISSANT',
                    'inactive_levels': [2, 4],
                    'score_1_inf': None, 'score_1_sup': Decimal('0.3'),
                    'score_1_sup_inclusive': False,
                    'score_2_inf': None, 'score_2_sup': None,
                    'score_3_inf': Decimal('0.3'), 'score_3_sup': Decimal('0.4'),
                    'score_3_sup_inclusive': False,
                    'score_4_inf': None, 'score_4_sup': None,
                    'score_5_inf': Decimal('0.4'), 'score_5_sup': None,
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_niveaux)

        # --- Camargue - NE "Succès de reproduction ≥ 0.5" (flamant) ---
        ne_flamant = next((ne for ne in nes_created if 'reproduction' in ne.libelle and 'jeune' in ne.libelle), None)
        if ne_flamant and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_flamant,
                nom_indicateur='Succès de reproduction du Flamant rose',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': True,
                    'description': 'Nombre moyen de jeunes à l\'envol par couple reproducteur.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Ratio jeunes/couples reproducteurs',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'jeune/couple',
                    'ponderation': 1.0,
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 0, 'score_1_sup': 0.1,
                    'score_1_label': 'Échec total',
                    'score_2_inf': 0.1, 'score_2_sup': 0.3,
                    'score_2_label': 'Très faible',
                    'score_3_inf': 0.3, 'score_3_sup': 0.5,
                    'score_3_label': 'Insuffisant',
                    'score_4_inf': 0.5, 'score_4_sup': 0.7,
                    'score_4_label': 'Satisfaisant',
                    'score_5_inf': 0.7, 'score_5_sup': 1.0,
                    'score_5_label': 'Excellent',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2022, 9, 1),
                defaults={'valeur': '0.55', 'commentaire': 'Saison 2022 - bonne année', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 9, 1),
                defaults={'valeur': '0.42', 'commentaire': 'Saison 2023 - perturbations juin', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # #247 — Bloc complémentaire (OU) : grille spécifique pour les
            # années à très haut succès (1.2-2.0+). Permet de moduler le score
            # quand le ratio dépasse largement les attendus standard.
            met.score_blocks.all().delete()
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=1, logical_op='OR',
                sens_variation='CROISSANT',
                score_1_inf=1.2, score_1_sup=1.3,
                score_2_inf=1.3, score_2_sup=1.5,
                score_3_inf=1.5, score_3_sup=1.7,
                score_4_inf=1.7, score_4_sup=1.9,
                score_5_inf=1.9, score_5_sup=3.0,
                has_borne_score1=True, has_borne_score5=True,
            )

            # 2e métrique : indicateur d'état qualitatif (TEXTE) — illustre
            # la coexistence de plusieurs types dans la même table (#242).
            met_qual, _ = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Pression de dérangement humain sur la colonie',
                defaults={
                    'type_metrique': type_met_texte,
                    'etat_reference': 'Absence de dérangement notable depuis 2019',
                    'score_1_label': 'Très forte',
                    'score_2_label': 'Forte',
                    'score_3_label': 'Modérée',
                    'score_4_label': 'Faible',
                    'score_5_label': 'Absente',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_qual)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_qual, date_mesure=date(2023, 7, 1),
                defaults={'valeur': 'Modérée', 'commentaire': 'Survols de drone touristique en juin', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Camargue - NE "Débit écologique" : indicateur pression ---
        ne_debit = next((ne for ne in nes_created if 'Débit écologique' in ne.libelle), None)
        if ne_debit and type_ind_pression:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_debit,
                nom_indicateur='Pression des prélèvements d\'eau sur le débit écologique',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': False,
                    'description': 'Suivi de l\'impact des pompages agricoles sur le respect du débit minimum.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Nombre de jours sous le débit minimum',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'jours/an',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 60, 'score_1_sup': 365,
                    'score_1_label': 'Critique',
                    'score_1_sup_inclusive': False,
                    'score_2_inf': 40, 'score_2_sup': 60,
                    'score_2_label': 'Mauvais',
                    'score_3_inf': 20, 'score_3_sup': 40,
                    'score_3_label': 'Moyen',
                    'score_4_inf': 5, 'score_4_sup': 20,
                    'score_4_label': 'Bon',
                    'score_5_inf': 0, 'score_5_sup': 5,
                    'score_5_label': 'Très bon',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 12, 31),
                defaults={'valeur': '28', 'commentaire': 'Bilan annuel 2023', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # #247 — Bloc complémentaire ET : ne s'applique qu'en plus de la
            # grille principale. Décroissant : plus le total cumulé est bas,
            # mieux c'est. Couvre les cas extrêmes (>200 jours sur 2 ans).
            met.score_blocks.all().delete()
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=1, logical_op='AND',
                sens_variation='DECROISSANT',
                score_1_inf=200, score_1_sup=730,
                score_2_inf=120, score_2_sup=200,
                score_3_inf=60, score_3_sup=120,
                score_4_inf=30, score_4_sup=60,
                score_5_inf=0, score_5_sup=30,
                has_borne_score1=True, has_borne_score5=True,
            )

            # 2e métrique : valeur ponctuelle (CHIFFRE)
            met_volume, _ = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Volume annuel prélevé pour l\'irrigation',
                defaults={
                    'type_metrique': type_met_chiffre,
                    'unite': 'm³',
                    'etat_reference': 'Référence 2015 : 4,2 millions de m³',
                    'score_1_val': 6000000, 'score_1_label': 'Critique',
                    'score_2_val': 5000000, 'score_2_label': 'Mauvais',
                    'score_3_val': 4000000, 'score_3_label': 'Moyen',
                    'score_4_val': 3000000, 'score_4_label': 'Bon',
                    'score_5_val': 2000000, 'score_5_label': 'Très bon',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_volume)

            # 3e métrique : type indéterminé (#208) — saisie à définir
            met_resilience, _ = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Capacité de résilience hydrique de la zone humide',
                defaults={
                    'type_metrique': type_met_indetermine,
                    'description': 'Indicateur composite combinant niveau piézométrique, '
                                   'salinité et état végétation. Protocole à arbitrer.',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_resilience)

        # --- Aiguilles Rouges - NE "Pas de disparition de station" ---
        ne_stations = next((ne for ne in nes_created if 'disparition de station' in ne.libelle), None)
        if ne_stations and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_stations,
                nom_indicateur='Nombre de stations d\'espèces arctico-alpines',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': False,
                    'description': 'Suivi du nombre de stations connues d\'espèces arctico-alpines '
                                   'sur les placettes permanentes.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Nombre de stations actives',
                defaults={
                    'type_metrique': type_met_chiffre,
                    'unite': 'stations',
                    'etat_reference': 'Référence : 24 stations en 2015',
                    'score_1_val': 5,
                    'score_2_val': 13,
                    'score_3_val': 18,
                    'score_4_val': 22,
                    'score_5_val': 27,
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 8, 15),
                defaults={'valeur': '22', 'commentaire': 'Inventaire été 2023 - 2 stations non retrouvées', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # Métrique 2 : type indéterminé (#208) — placeholder en attente de protocole
            met_ind, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Connectivité des stations (à définir)',
                defaults={
                    'type_metrique': type_met_indetermine,
                    'description': 'Mesure de connectivité écologique entre stations. '
                                   'Protocole en discussion avec le CSRPN — sera précisé '
                                   'lors de la prochaine évaluation.',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_ind)

        # --- Aiguilles Rouges - NE "Tendance démographique tétras" : indicateur réponse ---
        ne_tetras = next((ne for ne in nes_created if 'démographique' in ne.libelle.lower()), None)
        if ne_tetras and type_ind_reponse:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_tetras,
                nom_indicateur='Efficacité des zones de quiétude hivernale',
                defaults={
                    'type_indicateur': type_ind_reponse,
                    'est_standardise': False,
                    'description': 'Évaluation de l\'efficacité des zones de protection '
                                   'mises en place pour limiter le dérangement hivernal.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Respect des zones de quiétude',
                defaults={
                    'type_metrique': type_met_texte,
                    'score_1_label': 'Non respecté',
                    'score_2_label': 'Peu respecté',
                    'score_3_label': 'Partiellement respecté',
                    'score_4_label': 'Bien respecté',
                    'score_5_label': 'Totalement respecté',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2024, 3, 15),
                defaults={'valeur': 'Bien respecté', 'commentaire': 'Hiver 2023-2024 - bonne compliance', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # =====================================================================
        # Indicateurs Vercors-Écrins
        # =====================================================================

        # --- Vercors - NE "Au moins 2 couples nicheurs de gypaète dans le massif" ---
        ne_couples_gypaete = next(
            (ne for ne in nes_created
             if 'couples nicheurs de gypaète' in ne.libelle.lower() or '2 couples nicheurs' in ne.libelle.lower()),
            None,
        )
        if ne_couples_gypaete and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_couples_gypaete,
                nom_indicateur='Nombre de couples nicheurs de gypaète barbu',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': True,
                    'description': 'Nombre de couples nicheurs de gypaète barbu identifiés '
                                   'dans le massif Vercors-Écrins par campagne annuelle.',
                    'id_utilisateur_ajout': admin,
                },
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, _ = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Nombre de couples nicheurs',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'couples',
                    'ponderation': 1.0,
                    'etat_reference': 'Référence : 1 couple en 2018',
                    'sens_variation': 'CROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 0, 'score_1_sup': 0, 'score_1_label': 'Aucun',
                    'score_2_inf': 1, 'score_2_sup': 1, 'score_2_label': 'Un seul',
                    'score_3_inf': 2, 'score_3_sup': 2, 'score_3_label': 'Objectif minimum',
                    'score_4_inf': 3, 'score_4_sup': 4, 'score_4_label': 'Bon',
                    'score_5_inf': 5, 'score_5_sup': 10, 'score_5_label': 'Très bon',
                    'id_utilisateur_ajout': admin,
                },
            )
            metriques_created.append(met)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2022, 7, 10),
                defaults={'valeur': '2', 'commentaire': 'Campagne 2022, deux couples confirmés', 'id_utilisateur_ajout': admin},
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2024, 7, 12),
                defaults={'valeur': '3', 'commentaire': 'Installation d\'un 3e couple en 2024', 'id_utilisateur_ajout': admin},
            )
            mesures_created.append(m)

        # --- Vercors - NE "Succès de reproduction du gypaète ≥ 0.4 jeune/couple/an" ---
        ne_succes_gypaete = next(
            (ne for ne in nes_created if 'succès de reproduction du gypaète' in ne.libelle.lower()),
            None,
        )
        if ne_succes_gypaete and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_succes_gypaete,
                nom_indicateur='Taux de succès de reproduction du gypaète',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'description': 'Nombre de jeunes envolés par couple suivi sur la saison.',
                    'id_utilisateur_ajout': admin,
                },
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, _ = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Jeunes envolés / couple / an',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'jeunes/couple/an',
                    'ponderation': 1.0,
                    'etat_reference': 'Référence : 0.30 en 2021',
                    'sens_variation': 'CROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 0, 'score_1_sup': 0.1, 'score_1_label': 'Très faible',
                    'score_2_inf': 0.1, 'score_2_sup': 0.3, 'score_2_label': 'Faible',
                    'score_3_inf': 0.3, 'score_3_sup': 0.5, 'score_3_label': 'Moyen',
                    'score_4_inf': 0.5, 'score_4_sup': 0.7, 'score_4_label': 'Bon',
                    'score_5_inf': 0.7, 'score_5_sup': 1.5, 'score_5_label': 'Excellent',
                    'id_utilisateur_ajout': admin,
                },
            )
            metriques_created.append(met)

        # =====================================================================
        # Indicateurs Lac de Remoray
        # =====================================================================

        # --- Remoray - NE "Concentration en phosphore total < 20 µg/L" ---
        ne_phosphore = next((ne for ne in nes_created if 'phosphore' in ne.libelle.lower()), None)
        if ne_phosphore and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_phosphore,
                nom_indicateur='Concentration en phosphore total dans le lac',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': True,
                    'description': 'Suivi de la concentration en phosphore total '
                                   'dans la colonne d\'eau du lac de Remoray. '
                                   'Indicateur clé de l\'état trophique.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Phosphore total moyen annuel',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'µg/L',
                    'ponderation': 1.0,
                    'etat_reference': 'Référence DCE : seuil bon état = 20 µg/L',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': False, 'has_borne_score5': True,
                    'score_1_inf': 50, 'score_1_sup': None,
                    'score_1_label': 'Hypereutrophe',
                    'score_2_inf': 35, 'score_2_sup': 50,
                    'score_2_label': 'Eutrophe',
                    'score_3_inf': 20, 'score_3_sup': 35,
                    'score_3_label': 'Mésotrophe',
                    'score_4_inf': 10, 'score_4_sup': 20,
                    'score_4_label': 'Oligo-mésotrophe',
                    'score_5_inf': 0, 'score_5_sup': 10,
                    'score_5_label': 'Oligotrophe',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            # #247 — valeurs par bloc (métrique phosphore multi-blocs : 3 blocs complémentaires).
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2022, 12, 31),
                defaults={'valeur': '18.5', 'valeurs_blocs': {'1': '16', '2': '30', '3': '12'},
                          'commentaire': 'Moyenne annuelle 2022 - 6 prélèvements', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 12, 31),
                defaults={'valeur': '21.2', 'valeurs_blocs': {'1': '22', '2': '15', '3': '20'},
                          'commentaire': 'Moyenne annuelle 2023 - dépassement du seuil', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # #247 — Exemple riche avec parenthésage : structure logique
            #   Principal OR (Bloc1 AND Bloc2) OR Bloc3
            # Permet de tester la précédence ET/OU + l'UX des parenthèses
            # sur le plan zones humides (plus utilisé par l'équipe).
            met.score_blocks.all().delete()
            # Bloc 1 : ouvre une parenthèse, combiné en OR au principal
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=1, logical_op='OR',
                group_open=1, group_close=0,
                sens_variation='CROISSANT',
                score_1_inf=0, score_1_sup=5,
                score_2_inf=5, score_2_sup=10,
                score_3_inf=10, score_3_sup=15,
                score_4_inf=15, score_4_sup=20,
                score_5_inf=20, score_5_sup=30,
                has_borne_score1=True, has_borne_score5=True,
            )
            # Bloc 2 : combiné en AND au bloc 1, ferme la parenthèse
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=2, logical_op='AND',
                group_open=0, group_close=1,
                sens_variation='DECROISSANT',
                score_1_inf=80, score_1_sup=200,
                score_2_inf=60, score_2_sup=80,
                score_3_inf=40, score_3_sup=60,
                score_4_inf=20, score_4_sup=40,
                score_5_inf=0, score_5_sup=20,
                has_borne_score1=True, has_borne_score5=True,
            )
            # Bloc 3 : combiné en OR au groupe précédent, sans parenthèses
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=3, logical_op='OR',
                group_open=0, group_close=0,
                sens_variation='CROISSANT',
                score_1_inf=0, score_1_sup=2,
                score_2_inf=2, score_2_sup=5,
                score_3_inf=5, score_3_sup=10,
                score_4_inf=10, score_4_sup=15,
                score_5_inf=15, score_5_sup=25,
                has_borne_score1=True, has_borne_score5=True,
            )

            # Indicateur pression sur le phosphore
            ind_p, created = Indicateur.objects.update_or_create(
                id_ne=ne_phosphore,
                nom_indicateur='Apports en nutriments du bassin versant',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': False,
                    'description': 'Suivi des flux de nutriments (azote, phosphore) '
                                   'provenant des activités agricoles du bassin versant.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind_p)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_p.nom_indicateur[:50]}')

            met_p, created = Metrique.objects.update_or_create(
                id_indicateur=ind_p,
                nom_metrique='Flux annuel de phosphore entrant',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'kg P/an',
                    # #247 — pression multi-blocs : « Flux P OU (Flux N ET Turbidité) ».
                    'bloc_intitule': 'Flux de phosphore (kg P/an)',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 200, 'score_1_sup': 1000,
                    'score_1_label': 'Critique',
                    'score_2_inf': 150, 'score_2_sup': 200,
                    'score_2_label': 'Fort',
                    'score_3_inf': 100, 'score_3_sup': 150,
                    'score_3_label': 'Modéré',
                    'score_4_inf': 50, 'score_4_sup': 100,
                    'score_4_label': 'Faible',
                    'score_5_inf': 0, 'score_5_sup': 50,
                    'score_5_label': 'Très faible',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_p)
            # #247 — deux blocs complémentaires : « Flux P OU (Flux N ET Turbidité) ».
            met_p.score_blocks.all().delete()
            MetriqueScoreBlock.objects.create(
                id_metrique=met_p, position=1, logical_op='OR',
                intitule='Flux d\'azote', unite='kg N/an',
                group_open=0, group_close=0, sens_variation='DECROISSANT',
                has_borne_score1=True, has_borne_score5=True,
                score_1_inf=1500, score_1_sup=5000,
                score_2_inf=1000, score_2_sup=1500,
                score_3_inf=600, score_3_sup=1000,
                score_4_inf=300, score_4_sup=600,
                score_5_inf=0, score_5_sup=300,
            )
            MetriqueScoreBlock.objects.create(
                id_metrique=met_p, position=2, logical_op='AND',
                intitule='Turbidité', unite='NTU',
                group_open=0, group_close=0, sens_variation='DECROISSANT',
                has_borne_score1=True, has_borne_score5=True,
                score_1_inf=40, score_1_sup=200,
                score_2_inf=25, score_2_sup=40,
                score_3_inf=15, score_3_sup=25,
                score_4_inf=8, score_4_sup=15,
                score_5_inf=0, score_5_sup=8,
            )

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_p, date_mesure=date(2023, 12, 31),
                defaults={'valeur': '125', 'valeurs_blocs': {'1': '800', '2': '18'},
                          'commentaire': 'Bilan annuel 2023 - affluents + ruissellement', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_p, date_mesure=date(2024, 12, 31),
                defaults={'valeur': '90', 'valeurs_blocs': {'1': '450', '2': '10'},
                          'commentaire': 'Bilan annuel 2024 - baisse après conventions agricoles', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray - NE "Niveau piézométrique ≤ 20 cm" (Tourbières) ---
        ne_piezo = next((ne for ne in nes_created if 'piézométrique' in ne.libelle.lower()), None)
        if ne_piezo and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_piezo,
                nom_indicateur='Niveau piézométrique des tourbières',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': True,
                    'description': 'Suivi du niveau de la nappe dans les tourbières '
                                   'via le réseau de 15 piézomètres.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Profondeur moyenne de la nappe en saison de végétation',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'cm',
                    'ponderation': 1.0,
                    'etat_reference': 'Référence : nappe affleurante en tourbière active',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 50, 'score_1_sup': 200,
                    'score_1_label': 'Très asséché',
                    'score_2_inf': 30, 'score_2_sup': 50,
                    'score_2_label': 'Asséché',
                    'score_3_inf': 20, 'score_3_sup': 30,
                    'score_3_label': 'Moyennement humide',
                    'score_4_inf': 10, 'score_4_sup': 20,
                    'score_4_label': 'Humide',
                    'score_5_inf': 0, 'score_5_sup': 10,
                    'score_5_label': 'Très humide',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2022, 9, 30),
                defaults={'valeur': '18', 'commentaire': 'Moyenne sept. 2022 - fin saison végétation', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 9, 30),
                defaults={'valeur': '24', 'commentaire': 'Moyenne sept. 2023 - été sec, dégradation', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # Indicateur état qualitatif - végétation turficole
            ind_veg, created = Indicateur.objects.update_or_create(
                id_ne=ne_piezo,
                nom_indicateur='État de la végétation turficole',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': False,
                    'description': 'Évaluation qualitative de l\'état des communautés '
                                   'végétales caractéristiques des tourbières.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind_veg)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_veg.nom_indicateur[:50]}')

            met_veg, created = Metrique.objects.update_or_create(
                id_indicateur=ind_veg,
                nom_metrique='Recouvrement des sphaignes',
                defaults={
                    'type_metrique': type_met_texte,
                    'unite': '%',
                    'score_1_label': 'Absent (0%)',
                    'score_2_label': 'Résiduel (<10%)',
                    'score_3_label': 'Partiel (10-30%)',
                    'score_4_label': 'Bien développé (30-60%)',
                    'score_5_label': 'Dominant (>60%)',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_veg)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_veg, date_mesure=date(2023, 7, 15),
                defaults={'valeur': 'Partiel (10-30%)', 'commentaire': 'Relevé phytosociologique été 2023', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # Métrique type CHIFFRE - Nombre d'espèces turficoles caractéristiques
            met_chiffre_turb, created = Metrique.objects.update_or_create(
                id_indicateur=ind_veg,
                nom_metrique='Nombre d\'espèces turficoles caractéristiques',
                defaults={
                    'type_metrique': type_met_chiffre,
                    'unite': 'espèces',
                    'etat_reference': 'Référence : 15 espèces caractéristiques en 2010',
                    'score_1_val': 3,
                    'score_2_val': 6,
                    'score_3_val': 9,
                    'score_4_val': 12,
                    'score_5_val': 15,
                    'score_1_label': 'Très dégradé',
                    'score_2_label': 'Dégradé',
                    'score_3_label': 'Moyen',
                    'score_4_label': 'Bon',
                    'score_5_label': 'Très bon',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met_chiffre_turb)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_chiffre_turb, date_mesure=date(2022, 7, 20),
                defaults={'valeur': '13', 'commentaire': 'Relevé été 2022 - bon état végétation turficole', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_chiffre_turb, date_mesure=date(2023, 7, 15),
                defaults={'valeur': '11', 'commentaire': 'Relevé été 2023 - légère baisse par rapport à 2022', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray - NE "Présence régulière ≥ 3 individus" (Balbuzard) ---
        ne_balbuzard = next((ne for ne in nes_created if 'balbuzard' in ne.libelle.lower() or '3 individus' in ne.libelle), None)
        if ne_balbuzard and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_balbuzard,
                nom_indicateur='Fréquentation du lac par le Balbuzard pêcheur',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': False,
                    'description': 'Suivi du nombre de balbuzards pêcheurs observés '
                                   'en halte migratoire sur le lac de Remoray.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Nombre maximum d\'individus simultanés en halte',
                defaults={
                    'type_metrique': type_met_chiffre,
                    'unite': 'individus',
                    'score_1_val': 0,
                    'score_2_val': 1,
                    'score_3_val': 3,
                    'score_4_val': 5,
                    'score_5_val': 10,
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 4, 15),
                defaults={'valeur': '3', 'commentaire': 'Migration prénuptiale 2023 - 3 ind. simultanés', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 9, 20),
                defaults={'valeur': '5', 'commentaire': 'Migration postnuptiale 2023 - pic de 5 ind.', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray - NE "Durée moyenne de halte ≥ 5 jours" (Balbuzard) ---
        ne_duree_halte = next((ne for ne in nes_created if 'halte' in ne.libelle.lower() and 'jours' in ne.libelle.lower()), None)
        if ne_duree_halte and type_ind_reponse:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_duree_halte,
                nom_indicateur='Qualité d\'accueil du site pour le Balbuzard',
                defaults={
                    'type_indicateur': type_ind_reponse,
                    'est_standardise': False,
                    'description': 'Évaluation de la qualité du site d\'accueil '
                                   'par la durée de séjour des balbuzards.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            # #452 — Indicateur de réponse en grille de scoring (NUMERIQUE) :
            # le score est calculé automatiquement depuis les seuils (saisie d'une
            # valeur numérique en suivi → badge de score dans la fiche action).
            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Durée moyenne de séjour',
                defaults={
                    'type_metrique': type_met_numerique,
                    'format_metrique': format_grille,
                    'unite': 'jours',
                    'sens_variation': 'CROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 0, 'score_1_sup': 1,
                    'score_1_label': 'Transit',
                    'score_2_inf': 1, 'score_2_sup': 3,
                    'score_2_label': 'Halte courte',
                    'score_3_inf': 3, 'score_3_sup': 5,
                    'score_3_label': 'Halte moyenne',
                    'score_4_inf': 5, 'score_4_sup': 10,
                    'score_4_label': 'Halte prolongée',
                    'score_5_inf': 10, 'score_5_sup': 60,
                    'score_5_label': 'Stationnement long',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 10, 15),
                defaults={'valeur': '6.5', 'commentaire': 'Automne 2023 - moyenne sur 4 ind. suivis', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            # Remplissage du suivi pour les années de l'action REM-BA02 (2024-2026).
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2024, 10, 12),
                defaults={'valeur': '8', 'commentaire': 'Automne 2024 - halte prolongée après aménagement', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2025, 10, 10),
                defaults={'valeur': '11', 'commentaire': 'Automne 2025 - stationnement long', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- #452/#464 — Indicateur de réponse en grille TEXTUELLE ---
        # En suivi des actions, le résultat se choisit dans un menu déroulant des
        # 5 libellés (cf. #464). Rattaché au même NE que « Qualité d'accueil »,
        # lié à l'action REM-BA02 plus bas.
        if ne_duree_halte and type_ind_reponse and format_grille:
            ind_resp_texte, created = Indicateur.objects.update_or_create(
                id_ne=ne_duree_halte,
                nom_indicateur='Niveau de mise en œuvre de la zone de quiétude',
                defaults={
                    'type_indicateur': type_ind_reponse,
                    'est_standardise': False,
                    'description': 'Évaluation qualitative du déploiement de la zone de '
                                   'quiétude lacustre (balisage, surveillance, respect).',
                    'id_utilisateur_ajout': admin,
                },
            )
            indicateurs_created.append(ind_resp_texte)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_resp_texte.nom_indicateur[:50]}')

            met_resp_texte, _ = Metrique.objects.update_or_create(
                id_indicateur=ind_resp_texte,
                nom_metrique='Niveau de déploiement',
                defaults={
                    'type_metrique': type_met_texte,
                    'format_metrique': format_grille,
                    'etat_reference': 'Pleinement opérationnelle',
                    'score_1_label': 'Non engagé',
                    'score_2_label': 'Balisage partiel',
                    'score_3_label': 'Balisage complet',
                    'score_4_label': 'Balisage et surveillance',
                    'score_5_label': 'Pleinement opérationnelle',
                    'id_utilisateur_ajout': admin,
                },
            )
            metriques_created.append(met_resp_texte)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_resp_texte, date_mesure=date(2024, 9, 1),
                defaults={'valeur': 'Balisage complet', 'commentaire': '2024 - bouées posées, surveillance à organiser', 'id_utilisateur_ajout': admin},
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_resp_texte, date_mesure=date(2025, 9, 1),
                defaults={'valeur': 'Balisage et surveillance', 'commentaire': '2025 - rondes hebdomadaires en place', 'id_utilisateur_ajout': admin},
            )
            mesures_created.append(m)

        # --- #452/#465 — Indicateur de réponse en grille CHIFFRÉE ---
        # En suivi des actions, le résultat se choisit dans un menu déroulant des
        # 5 valeurs (cf. #465). Rattaché au même NE, lié à l'action REM-BA02.
        if ne_duree_halte and type_ind_reponse and format_grille:
            ind_resp_chiffre, created = Indicateur.objects.update_or_create(
                id_ne=ne_duree_halte,
                nom_indicateur='Taux de réalisation du suivi Balbuzard',
                defaults={
                    'type_indicateur': type_ind_reponse,
                    'est_standardise': False,
                    'description': 'Part des campagnes d\'observation prévues effectivement '
                                   'réalisées dans la saison (en %).',
                    'id_utilisateur_ajout': admin,
                },
            )
            indicateurs_created.append(ind_resp_chiffre)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_resp_chiffre.nom_indicateur[:50]}')

            met_resp_chiffre, _ = Metrique.objects.update_or_create(
                id_indicateur=ind_resp_chiffre,
                nom_metrique='Taux de réalisation des campagnes',
                defaults={
                    'type_metrique': type_met_chiffre,
                    'format_metrique': format_grille,
                    'unite': '%',
                    'etat_reference': '100',
                    'score_1_val': 0,
                    'score_2_val': 25,
                    'score_3_val': 50,
                    'score_4_val': 75,
                    'score_5_val': 100,
                    'id_utilisateur_ajout': admin,
                },
            )
            metriques_created.append(met_resp_chiffre)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_resp_chiffre, date_mesure=date(2024, 11, 1),
                defaults={'valeur': '75', 'commentaire': '2024 - 3 campagnes sur 4 réalisées', 'id_utilisateur_ajout': admin},
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met_resp_chiffre, date_mesure=date(2025, 11, 1),
                defaults={'valeur': '100', 'commentaire': '2025 - toutes les campagnes réalisées', 'id_utilisateur_ajout': admin},
            )
            mesures_created.append(m)

        # --- Remoray - NE "Surface en fauche tardive ≥ 30 ha" (Prairies) ---
        ne_fauche = next((ne for ne in nes_created if 'fauche tardive' in ne.libelle.lower()), None)
        if ne_fauche and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_fauche,
                nom_indicateur='Surface de prairies en gestion extensive',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': False,
                    'description': 'Suivi des surfaces de prairies de fauche '
                                   'gérées en fauche tardive (après le 15 juillet) '
                                   'dans le cadre des conventions agricoles.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Surface totale en fauche tardive',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'ha',
                    'ponderation': 1.0,
                    'etat_reference': 'Référence : 40 ha historiquement gérés en fauche tardive',
                    'has_borne_score1': False, 'has_borne_score5': True,
                    'score_1_inf': None, 'score_1_sup': 10,
                    'score_1_label': 'Critique',
                    'score_2_inf': 10, 'score_2_sup': 20,
                    'score_2_label': 'Insuffisant',
                    'score_3_inf': 20, 'score_3_sup': 30,
                    'score_3_label': 'Moyen',
                    'score_4_inf': 30, 'score_4_sup': 40,
                    'score_4_label': 'Bon',
                    'score_5_inf': 40, 'score_5_sup': 60,
                    'score_5_label': 'Très bon',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2022, 10, 1),
                defaults={'valeur': '33', 'commentaire': 'Bilan 2022 - 5 conventions actives', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 10, 1),
                defaults={'valeur': '35', 'commentaire': 'Bilan 2023 - renouvellement convention Morel', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray - NE "Richesse floristique ≥ 25 espèces/relevé" (Prairies) ---
        ne_flore = next((ne for ne in nes_created if 'richesse floristique' in ne.libelle.lower()), None)
        if ne_flore and type_ind_etat:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_flore,
                nom_indicateur='Diversité floristique des prairies de fauche',
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': True,
                    'description': 'Suivi de la richesse spécifique des prairies '
                                   'via des relevés phytosociologiques standardisés '
                                   'sur 10 placettes permanentes.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Nombre moyen d\'espèces par relevé',
                defaults={
                    'type_metrique': type_met_chiffre,
                    'unite': 'espèces/relevé',
                    'etat_reference': 'Référence : 32 espèces/relevé en 2010',
                    'score_1_val': 8,
                    'score_2_val': 15,
                    'score_3_val': 22,
                    'score_4_val': 30,
                    'score_5_val': 40,
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 7, 20),
                defaults={'valeur': '28', 'commentaire': 'Relevés juillet 2023 - moyenne 10 placettes', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray - NE "Pas de nouvelle station de Renouée" (EEE) ---
        ne_renouee = next((ne for ne in nes_created if 'nouvelle station' in ne.libelle.lower() and 'renouée' in ne.libelle.lower()), None)
        if ne_renouee and type_ind_pression:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_renouee,
                nom_indicateur='Expansion de la Renouée du Japon',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': False,
                    'description': 'Suivi de l\'extension des stations de Renouée du Japon '
                                   'le long du Drugeon et de ses affluents.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Nombre de stations actives de Renouée',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'stations',
                    'etat_reference': 'Référence : 3 stations en 2020',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 6, 'score_1_sup': 20,
                    'score_1_label': 'Expansion forte',
                    'score_2_inf': 4, 'score_2_sup': 6,
                    'score_2_label': 'Expansion',
                    'score_3_inf': 3, 'score_3_sup': 4,
                    'score_3_label': 'Stable',
                    'score_4_inf': 1, 'score_4_sup': 3,
                    'score_4_label': 'En régression',
                    'score_5_inf': 0, 'score_5_sup': 1,
                    'score_5_label': 'Quasi éradiqué',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2022, 9, 1),
                defaults={'valeur': '3', 'commentaire': 'Cartographie 2022 - stations stables', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 9, 1),
                defaults={'valeur': '3', 'commentaire': 'Cartographie 2023 - pas de nouvelle station', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray - NE "Réduction 50% surfaces colonisées" (EEE) ---
        ne_reduction_eee = next((ne for ne in nes_created if 'réduction' in ne.libelle.lower() and 'renouée' in ne.libelle.lower()), None)
        if ne_reduction_eee and type_ind_reponse:
            ind, created = Indicateur.objects.update_or_create(
                id_ne=ne_reduction_eee,
                nom_indicateur='Efficacité des campagnes d\'arrachage de la Renouée',
                defaults={
                    'type_indicateur': type_ind_reponse,
                    'est_standardise': False,
                    'description': 'Évaluation de l\'efficacité des campagnes annuelles '
                                   'd\'arrachage de la Renouée du Japon sur le bassin.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind)
            self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind,
                nom_metrique='Surface cumulée des stations de Renouée',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'm²',
                    'etat_reference': 'Référence : 450 m² en 2020 (avant campagnes)',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 400, 'score_1_sup': 1000,
                    'score_1_label': 'En expansion',
                    'score_2_inf': 300, 'score_2_sup': 400,
                    'score_2_label': 'Stable',
                    'score_3_inf': 225, 'score_3_sup': 300,
                    'score_3_label': 'Réduction faible',
                    'score_4_inf': 100, 'score_4_sup': 225,
                    'score_4_label': 'Réduction significative',
                    'score_5_inf': 0, 'score_5_sup': 100,
                    'score_5_label': 'Quasi éradiqué',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2022, 10, 15),
                defaults={'valeur': '380', 'commentaire': 'Post-arrachage 2022 - 3 campagnes', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)
            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 10, 15),
                defaults={'valeur': '320', 'commentaire': 'Post-arrachage 2023 - régression confirmée', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # =====================================================================
        # Indicateurs de pression liés aux Résultats Attendus (chaîne OO)
        # =====================================================================

        # --- Remoray OO Tourbières - RA "Niveau piézométrique stable" ---
        ra_piezo_obj = next((r for r in ras_created if 'piézométrique stable' in r.libelle), None)
        if ra_piezo_obj and type_ind_pression:
            ind_pression_piezo, created = Indicateur.objects.update_or_create(
                id_resultat_attendu=ra_piezo_obj,
                nom_indicateur='Variation du niveau piézométrique saisonnier',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': True,
                    'description': 'Suivi de la variation saisonnière du niveau piézométrique '
                                   'comme indicateur de la pression d\'assèchement sur les tourbières.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind_pression_piezo)
            self.log_item('créé' if created else 'mis à jour',
                          f'Indicateur pression OO: {ind_pression_piezo.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind_pression_piezo,
                nom_metrique='Amplitude piézométrique estivale',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'cm',
                    'ponderation': 1.0,
                    'etat_reference': 'Référence : amplitude < 10 cm en tourbière fonctionnelle',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 40, 'score_1_sup': 100,
                    'score_1_label': 'Assèchement sévère',
                    'score_2_inf': 25, 'score_2_sup': 40,
                    'score_2_label': 'Assèchement marqué',
                    'score_3_inf': 15, 'score_3_sup': 25,
                    'score_3_label': 'Fluctuation modérée',
                    'score_4_inf': 10, 'score_4_sup': 15,
                    'score_4_label': 'Fluctuation acceptable',
                    'score_5_inf': 0, 'score_5_sup': 10,
                    'score_5_label': 'Stable',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 9, 30),
                defaults={'valeur': '22', 'commentaire': 'Amplitude mai-sept 2023 - été sec', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

            # #247 — Exemple à 4 blocs avec parenthésage double :
            #   Principal AND (Bloc1 OR Bloc2) AND (Bloc3 OR Bloc4)
            # Permet de tester la combinaison de plusieurs groupes parenthésés.
            met.score_blocks.all().delete()
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=1, logical_op='AND',
                group_open=1, group_close=0,
                sens_variation='CROISSANT',
                score_1_inf=0, score_1_sup=5,
                score_3_inf=10, score_3_sup=20,
                score_5_inf=25, score_5_sup=40,
                has_borne_score1=True, has_borne_score5=True,
            )
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=2, logical_op='OR',
                group_open=0, group_close=1,
                sens_variation='DECROISSANT',
                score_1_inf=80, score_1_sup=150,
                score_3_inf=40, score_3_sup=60,
                score_5_inf=0, score_5_sup=20,
                has_borne_score1=True, has_borne_score5=True,
            )
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=3, logical_op='AND',
                group_open=1, group_close=0,
                sens_variation='CROISSANT',
                score_1_inf=0, score_1_sup=2,
                score_3_inf=5, score_3_sup=10,
                score_5_inf=15, score_5_sup=25,
                has_borne_score1=True, has_borne_score5=True,
            )
            MetriqueScoreBlock.objects.create(
                id_metrique=met, position=4, logical_op='OR',
                group_open=0, group_close=1,
                sens_variation='DECROISSANT',
                score_1_inf=60, score_1_sup=120,
                score_3_inf=20, score_3_sup=40,
                score_5_inf=0, score_5_sup=10,
                has_borne_score1=True, has_borne_score5=True,
            )

        # --- Remoray OO Tourbières - RA "80% drains neutralisés" ---
        ra_drains_obj = next((r for r in ras_created if 'drains' in r.libelle.lower()), None)
        if ra_drains_obj and type_ind_pression:
            ind_pression_drains, created = Indicateur.objects.update_or_create(
                id_resultat_attendu=ra_drains_obj,
                nom_indicateur='État de fonctionnement des drains historiques',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': False,
                    'description': 'Suivi du nombre et du débit des fossés de drainage '
                                   'encore actifs sur les 8 tourbières inventoriées.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind_pression_drains)
            self.log_item('créé' if created else 'mis à jour',
                          f'Indicateur pression OO: {ind_pression_drains.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind_pression_drains,
                nom_metrique='Pourcentage de drains encore actifs',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': '%',
                    'etat_reference': 'Référence : 14 drains identifiés en 2020, objectif < 20% actifs',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 80, 'score_1_sup': 100,
                    'score_1_label': 'Quasi tous actifs',
                    'score_2_inf': 50, 'score_2_sup': 80,
                    'score_2_label': 'Majorité active',
                    'score_3_inf': 30, 'score_3_sup': 50,
                    'score_3_label': 'Partiellement neutralisés',
                    'score_4_inf': 20, 'score_4_sup': 30,
                    'score_4_label': 'Bien avancé',
                    'score_5_inf': 0, 'score_5_sup': 20,
                    'score_5_label': 'Objectif atteint',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 11, 15),
                defaults={'valeur': '65', 'commentaire': 'Diagnostic 2023 - 9 drains sur 14 encore actifs', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray OO Tourbières - RA "Recouvrement sphaignes > 30%" ---
        ra_sphaignes_obj = next((r for r in ras_created if 'sphaignes' in r.libelle.lower()), None)
        if ra_sphaignes_obj and type_ind_pression:
            ind_pression_colonisation, created = Indicateur.objects.update_or_create(
                id_resultat_attendu=ra_sphaignes_obj,
                nom_indicateur='Progression de la colonisation ligneuse',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': False,
                    'description': 'Suivi de l\'envahissement des tourbières par les ligneux '
                                   '(bouleaux, saules) en lien avec l\'assèchement.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind_pression_colonisation)
            self.log_item('créé' if created else 'mis à jour',
                          f'Indicateur pression OO: {ind_pression_colonisation.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind_pression_colonisation,
                nom_metrique='Taux de recouvrement ligneux sur les tourbières',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': '%',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 40, 'score_1_sup': 100,
                    'score_1_label': 'Boisement avancé',
                    'score_2_inf': 25, 'score_2_sup': 40,
                    'score_2_label': 'Colonisation forte',
                    'score_3_inf': 15, 'score_3_sup': 25,
                    'score_3_label': 'Colonisation modérée',
                    'score_4_inf': 5, 'score_4_sup': 15,
                    'score_4_label': 'Colonisation faible',
                    'score_5_inf': 0, 'score_5_sup': 5,
                    'score_5_label': 'Milieu ouvert',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 8, 15),
                defaults={'valeur': '22', 'commentaire': 'Photo-interprétation été 2023 - progression bouleaux', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray OO Qualité eaux - RA "Flux phosphore < 80 kg/an" ---
        ra_phosphore_obj = next((r for r in ras_created if 'phosphore' in r.libelle.lower() and '80 kg' in r.libelle), None)
        if ra_phosphore_obj and type_ind_pression:
            ind_pression_phosphore, created = Indicateur.objects.update_or_create(
                id_resultat_attendu=ra_phosphore_obj,
                nom_indicateur='Charge en phosphore des affluents du lac',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': True,
                    'description': 'Mesure de la charge en phosphore total transportée '
                                   'par les 4 affluents principaux du lac de Remoray.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind_pression_phosphore)
            self.log_item('créé' if created else 'mis à jour',
                          f'Indicateur pression OO: {ind_pression_phosphore.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind_pression_phosphore,
                nom_metrique='Flux annuel de phosphore total des affluents',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'kg P/an',
                    'ponderation': 1.0,
                    'etat_reference': 'Objectif OO : < 80 kg P/an d\'ici 2028',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 150, 'score_1_sup': 500,
                    'score_1_label': 'Charge très élevée',
                    'score_2_inf': 100, 'score_2_sup': 150,
                    'score_2_label': 'Charge élevée',
                    'score_3_inf': 80, 'score_3_sup': 100,
                    'score_3_label': 'Charge modérée',
                    'score_4_inf': 50, 'score_4_sup': 80,
                    'score_4_label': 'Charge faible',
                    'score_5_inf': 0, 'score_5_sup': 50,
                    'score_5_label': 'Charge très faible',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 12, 31),
                defaults={'valeur': '118', 'commentaire': 'Bilan 2023 - 4 affluents cumulés, prélèvements mensuels', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray OO Qualité eaux - RA "100% exploitations sous convention" ---
        ra_conventions_obj = next((r for r in ras_created if 'exploitations' in r.libelle.lower() and 'convention' in r.libelle.lower()), None)
        if ra_conventions_obj and type_ind_pression:
            ind_pression_conventions, created = Indicateur.objects.update_or_create(
                id_resultat_attendu=ra_conventions_obj,
                nom_indicateur='Taux d\'adhésion des exploitants aux conventions',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': False,
                    'description': 'Suivi du nombre d\'exploitations agricoles ayant signé '
                                   'une convention de bonnes pratiques sur le bassin versant.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind_pression_conventions)
            self.log_item('créé' if created else 'mis à jour',
                          f'Indicateur pression OO: {ind_pression_conventions.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind_pression_conventions,
                nom_metrique='Nombre d\'exploitations sous convention',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': 'exploitations',
                    'etat_reference': 'Objectif : 12 exploitations (100% du bassin versant)',
                    'sens_variation': 'CROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 0, 'score_1_sup': 3,
                    'score_1_label': 'Très insuffisant',
                    'score_2_inf': 3, 'score_2_sup': 6,
                    'score_2_label': 'Insuffisant',
                    'score_3_inf': 6, 'score_3_sup': 9,
                    'score_3_label': 'En progrès',
                    'score_4_inf': 9, 'score_4_sup': 12,
                    'score_4_label': 'Presque complet',
                    'score_5_inf': 12, 'score_5_sup': 15,
                    'score_5_label': 'Objectif atteint',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 12, 31),
                defaults={'valeur': '5', 'commentaire': 'Bilan 2023 - 5 conventions signées sur 12 exploitations', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # --- Remoray OO EEE - RA "Surface Renouée réduite de 50%" ---
        ra_renouee_obj = next((r for r in ras_created if 'renouée' in r.libelle.lower() and 'réduite' in r.libelle.lower()), None)
        if ra_renouee_obj and type_ind_pression:
            ind_pression_renouee, created = Indicateur.objects.update_or_create(
                id_resultat_attendu=ra_renouee_obj,
                nom_indicateur='Dynamique de recolonisation de la Renouée post-arrachage',
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': False,
                    'description': 'Suivi de la vitesse de repousse de la Renouée du Japon '
                                   'après les campagnes d\'arrachage annuelles.',
                    'id_utilisateur_ajout': admin
                }
            )
            indicateurs_created.append(ind_pression_renouee)
            self.log_item('créé' if created else 'mis à jour',
                          f'Indicateur pression OO: {ind_pression_renouee.nom_indicateur[:50]}')

            met, created = Metrique.objects.update_or_create(
                id_indicateur=ind_pression_renouee,
                nom_metrique='Taux de repousse post-arrachage à 3 mois',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': '%',
                    'sens_variation': 'DECROISSANT',
                    'has_borne_score1': True, 'has_borne_score5': True,
                    'score_1_inf': 80, 'score_1_sup': 100,
                    'score_1_label': 'Repousse totale',
                    'score_2_inf': 50, 'score_2_sup': 80,
                    'score_2_label': 'Repousse forte',
                    'score_3_inf': 30, 'score_3_sup': 50,
                    'score_3_label': 'Repousse modérée',
                    'score_4_inf': 10, 'score_4_sup': 30,
                    'score_4_label': 'Repousse faible',
                    'score_5_inf': 0, 'score_5_sup': 10,
                    'score_5_label': 'Quasi nul',
                    'id_utilisateur_ajout': admin
                }
            )
            metriques_created.append(met)

            m, _ = Mesure.objects.update_or_create(
                id_metrique=met, date_mesure=date(2023, 12, 1),
                defaults={'valeur': '35', 'commentaire': '3 mois post-arrachage sept. 2023 - repousse modérée', 'id_utilisateur_ajout': admin}
            )
            mesures_created.append(m)

        # =====================================================================
        # Opérations (Actions)
        # =====================================================================
        operations_created = []

        def _link_op_to_indicateur(operation, indicateur):
            """Add the first metrique of the indicateur to operation.metriques M2M."""
            met = Metrique.objects.filter(id_indicateur=indicateur).first()
            if met and not operation.metriques.filter(id_metrique=met.id_metrique).exists():
                operation.metriques.add(met)

        # Récupérer nomenclatures de priorité d'opération
        prio_op_1 = self._get_nomenclature('PRIORITE_OPERATION', 'PRIORITE_1')
        prio_op_2 = self._get_nomenclature('PRIORITE_OPERATION', 'PRIORITE_2')
        prio_op_3 = self._get_nomenclature('PRIORITE_OPERATION', 'PRIORITE_3')

        # #228 (2026-05-12) — Nomenclatures CATEGORIE_ACTION_RESERVE (CT88).
        # Préfixe 2 lettres utilisé pour le calcul du code d'affichage des actions.
        cat_reserve_sp = self._get_nomenclature('CATEGORIE_ACTION_RESERVE', 'SP')  # Surveillance
        cat_reserve_cs = self._get_nomenclature('CATEGORIE_ACTION_RESERVE', 'CS')  # Connaissance et suivi
        cat_reserve_ip = self._get_nomenclature('CATEGORIE_ACTION_RESERVE', 'IP')  # Interventions
        cat_reserve_ci = self._get_nomenclature('CATEGORIE_ACTION_RESERVE', 'CI')  # Infrastructures
        cat_reserve_ms = self._get_nomenclature('CATEGORIE_ACTION_RESERVE', 'MS')  # Management
        cat_reserve_pa = self._get_nomenclature('CATEGORIE_ACTION_RESERVE', 'PA')  # Accueil/animation
        cat_reserve_cc = self._get_nomenclature('CATEGORIE_ACTION_RESERVE', 'CC')  # Création supports comm/péda

        # --- Opérations Camargue ---
        # Liée à l'indicateur "Surface des habitats humides en bon état de conservation"
        ind_surface = next((i for i in indicateurs_created if 'Surface des habitats humides' in i.nom_indicateur), None)
        if ind_surface and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='CAM-SE01',
                defaults={
                    'libelle': 'Restauration hydraulique du marais sud',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'SE',
                    'id_categorie_action_reserve': cat_reserve_ip,
                    'description': 'Travaux de remise en eau du marais sud par suppression '
                                   'des endiguements et restauration des connexions hydrauliques.',
                    'annee_min': 2020,
                    'annee_max': 2026,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_surface)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

            op2, created = Operation.objects.update_or_create(
                code_operation='CAM-SE02',
                defaults={
                    'libelle': 'Suivi cartographique des habitats humides',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'SE',
                    'id_categorie_action_reserve': cat_reserve_cs,
                    'description': 'Cartographie annuelle de l\'état de conservation '
                                   'des habitats humides par télédétection et terrain.',
                    'annee_min': 2021,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op2, ind_surface)
            operations_created.append(op2)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op2.libelle[:50]}')

            # #367 — Action rattachée DIRECTEMENT à l'indicateur, sans métrique.
            # Démontre la possibilité de créer une action de gestion sans avoir
            # saisi de métrique au préalable (id_indicateur, pas de M2M métrique).
            op_directe, created = Operation.objects.update_or_create(
                code_operation='CAM-IP02',
                defaults={
                    'libelle': 'Entretien des ouvrages hydrauliques (action sans métrique)',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'IP',
                    'id_categorie_action_reserve': cat_reserve_ip,
                    'id_indicateur': ind_surface,
                    'description': 'Action de gestion rattachée directement à l\'indicateur, '
                                   'sans métrique associée (#367).',
                    'annee_min': 2022,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            operations_created.append(op_directe)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op_directe.libelle[:50]}')

        # Liée à l'indicateur "Succès de reproduction du Flamant rose"
        ind_flamant = next((i for i in indicateurs_created if 'Flamant rose' in i.nom_indicateur), None)
        if ind_flamant and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='CAM-IP01',
                defaults={
                    'libelle': 'Régulation de la fréquentation autour des colonies',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'IP',
                    'description': 'Mise en place de zones d\'exclusion temporaires '
                                   'autour des colonies de nidification en période de reproduction.',
                    'annee_min': 2022,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_flamant)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

        # Liée à l'indicateur "Pression des prélèvements d'eau"
        ind_debit = next((i for i in indicateurs_created if 'prélèvements d\'eau' in i.nom_indicateur), None)
        if ind_debit and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='CAM-GE01',
                defaults={
                    'libelle': 'Négociation de quotas de prélèvement avec les irrigants',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'GE',
                    'description': 'Animation de la concertation avec les acteurs agricoles '
                                   'pour la définition de quotas respectant le débit écologique.',
                    'annee_min': 2023,
                    'annee_max': 2028,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_debit)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

        # --- Opérations Aiguilles Rouges ---
        # Liée à l'indicateur "Nombre de stations d'espèces arctico-alpines"
        ind_stations = next((i for i in indicateurs_created if 'stations d\'espèces arctico-alpines' in i.nom_indicateur), None)
        if ind_stations and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='AR-CS01',
                defaults={
                    'libelle': 'Inventaire annuel des placettes permanentes',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'CS',
                    'description': 'Suivi annuel des 24 placettes permanentes pour le comptage '
                                   'des stations d\'espèces arctico-alpines.',
                    'annee_min': 2019,
                    'annee_max': 2028,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_stations)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

        # Liée à l'indicateur "Efficacité des zones de quiétude hivernale"
        ind_quietude = next((i for i in indicateurs_created if 'zones de quiétude' in i.nom_indicateur), None)
        if ind_quietude and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='AR-PR01',
                defaults={
                    'libelle': 'Mise en défens hivernale des zones de quiétude',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'PR',
                    'description': 'Balisage et surveillance des zones de quiétude '
                                   'pour le tétras-lyre en période hivernale (nov-avr).',
                    'annee_min': 2020,
                    'annee_max': 2028,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_quietude)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

            op2, created = Operation.objects.update_or_create(
                code_operation='AR-CC01',
                defaults={
                    'libelle': 'Sensibilisation des pratiquants de sports d\'hiver',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'CC',
                    'description': 'Campagnes de communication et panneaux d\'information '
                                   'auprès des randonneurs et skieurs de randonnée.',
                    'annee_min': 2021,
                    'annee_max': 2028,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op2, ind_quietude)
            operations_created.append(op2)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op2.libelle[:50]}')

        # --- Opérations Vercors-Écrins ---
        # Liées à l'indicateur "Nombre de couples nicheurs de gypaète"
        ind_gyp_couples = next((i for i in indicateurs_created if 'couples nicheurs de gypaète' in i.nom_indicateur), None)
        ind_gyp_succes = next((i for i in indicateurs_created if 'succès de reproduction du gypaète' in i.nom_indicateur), None)

        if ind_gyp_couples and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='VER-CS01',
                defaults={
                    'libelle': 'Suivi annuel des couples nicheurs de gypaète barbu',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'CS',
                    'id_categorie_action_reserve': cat_reserve_cs,
                    'description': 'Recensement annuel des couples nicheurs de gypaète '
                                   'sur l\'ensemble du massif Vercors-Écrins, en partenariat '
                                   'avec le réseau Casseur d\'Os de l\'OFB.',
                    'annee_min': 2021,
                    'annee_max': 2031,
                    'id_utilisateur_ajout': admin,
                },
            )
            _link_op_to_indicateur(op, ind_gyp_couples)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

            op2, created = Operation.objects.update_or_create(
                code_operation='VER-PR01',
                defaults={
                    'libelle': 'Surveillance des sites de nidification en période sensible',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'PR',
                    'id_categorie_action_reserve': cat_reserve_sp,
                    'description': 'Patrouilles ciblées sur les sites de nidification du gypaète '
                                   'en période de reproduction (janv-juin) pour limiter le dérangement.',
                    'annee_min': 2022,
                    'annee_max': 2031,
                    'id_utilisateur_ajout': admin,
                },
            )
            _link_op_to_indicateur(op2, ind_gyp_couples)
            operations_created.append(op2)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op2.libelle[:50]}')

        if ind_gyp_succes and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='VER-CC01',
                defaults={
                    'libelle': 'Sensibilisation des grimpeurs et alpinistes aux zones sensibles',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'CC',
                    'id_categorie_action_reserve': cat_reserve_cc,
                    'description': 'Information ciblée auprès des fédérations sportives '
                                   'et balisage saisonnier des falaises de nidification.',
                    'annee_min': 2023,
                    'annee_max': 2031,
                    'id_utilisateur_ajout': admin,
                },
            )
            _link_op_to_indicateur(op, ind_gyp_succes)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

            op2, created = Operation.objects.update_or_create(
                code_operation='VER-CS02',
                defaults={
                    'libelle': 'Caméras nichoirs et suivi photographique de la reproduction',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'CS',
                    'id_categorie_action_reserve': cat_reserve_cs,
                    'description': 'Installation et exploitation de pièges photographiques '
                                   'pour documenter le succès reproducteur sans dérangement.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin,
                },
            )
            _link_op_to_indicateur(op2, ind_gyp_succes)
            operations_created.append(op2)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op2.libelle[:50]}')

        # --- Opérations Lac de Remoray ---
        # Liée à l'indicateur "Concentration en phosphore total"
        ind_phosphore = next((i for i in indicateurs_created if 'phosphore total' in i.nom_indicateur), None)
        if ind_phosphore and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-CS01',
                defaults={
                    'libelle': 'Prélèvements mensuels qualité eau lac',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'CS',
                    'description': 'Campagnes de prélèvements mensuels sur 3 points '
                                   'du lac pour le suivi de la qualité physico-chimique.',
                    'annee_min': 2023,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_phosphore)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

        # Liée à l'indicateur "Apports en nutriments du bassin versant"
        ind_nutriments = next((i for i in indicateurs_created if 'nutriments' in i.nom_indicateur), None)
        if ind_nutriments and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-GE01',
                defaults={
                    'libelle': 'Diagnostic des pratiques agricoles du bassin versant',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'GE',
                    'description': 'Enquête et accompagnement des exploitants agricoles '
                                   'pour la réduction des intrants sur le bassin versant.',
                    'annee_min': 2023,
                    'annee_max': 2027,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_nutriments)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

        # Liée à l'indicateur "Surface de prairies en gestion extensive"
        ind_prairies = next((i for i in indicateurs_created if 'prairies en gestion extensive' in i.nom_indicateur), None)
        if ind_prairies and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-GE02',
                defaults={
                    'libelle': 'Renouvellement des conventions de fauche tardive',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'GE',
                    'description': 'Négociation et renouvellement des conventions '
                                   'avec les agriculteurs pour la fauche tardive (après le 15 juillet).',
                    'annee_min': 2023,
                    'annee_max': 2028,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_prairies)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

        # Liée à l'indicateur "Expansion de la Renouée du Japon"
        ind_renouee = next((i for i in indicateurs_created if 'Renouée du Japon' in i.nom_indicateur and 'Expansion' in i.nom_indicateur), None)
        if ind_renouee and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-SE01',
                defaults={
                    'libelle': 'Campagnes d\'arrachage de la Renouée du Japon',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'SE',
                    'description': 'Trois campagnes annuelles d\'arrachage mécanique '
                                   'et de suivi des repousses sur les 3 stations connues.',
                    'annee_min': 2023,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_renouee)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

        # Opération multi-indicateurs : liée à la fois au phosphore et aux nutriments
        if ind_phosphore and ind_nutriments and prio_op_3:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-CS02',
                defaults={
                    'libelle': 'Étude globale du fonctionnement hydrologique du bassin',
                    'id_priorite': prio_op_3,
                    'id_referentiel_operations': 'CS',
                    'description': 'Étude hydrologique intégrée pour comprendre les flux '
                                   'de nutriments et la dynamique de la qualité des eaux.',
                    'annee_min': 2025,
                    'annee_max': 2026,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_phosphore)
            _link_op_to_indicateur(op, ind_nutriments)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération: {op.libelle[:50]}')

        # --- Opérations liées aux indicateurs de pression OO (Remoray) ---

        # OO Tourbières : bouchage des drains → lié à ind_pression_drains
        ind_pression_drains_ref = next((i for i in indicateurs_created if 'drains historiques' in i.nom_indicateur), None)
        if ind_pression_drains_ref and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU01',
                defaults={
                    'libelle': 'Bouchage et neutralisation des drains historiques',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'GE',
                    'description': 'Travaux de bouchage des fossés de drainage du XIXe siècle '
                                   'sur les tourbières du Crossat et de Frasne. '
                                   'Objectif : neutraliser 80% des 14 drains identifiés.',
                    'annee_min': 2024,
                    'annee_max': 2028,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_drains_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération OO: {op.libelle[:50]}')

        # OO Tourbières : suivi piézométrique → lié à ind_pression_piezo
        ind_pression_piezo_ref = next((i for i in indicateurs_created if 'piézométrique saisonnier' in i.nom_indicateur), None)
        if ind_pression_piezo_ref and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU02',
                defaults={
                    'libelle': 'Suivi piézométrique mensuel des tourbières',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'SE',
                    'description': 'Relevé mensuel des 15 piézomètres installés sur les '
                                   '8 tourbières. Analyse des tendances inter-annuelles.',
                    'annee_min': 2023,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_piezo_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération OO: {op.libelle[:50]}')

        # OO Tourbières : débroussaillage ligneux → lié à ind_pression_colonisation
        ind_pression_col_ref = next((i for i in indicateurs_created if 'colonisation ligneuse' in i.nom_indicateur), None)
        if ind_pression_col_ref and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU03',
                defaults={
                    'libelle': 'Débroussaillage sélectif des bouleaux sur tourbières',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'GE',
                    'description': 'Coupes sélectives de bouleaux et saules colonisant '
                                   'les zones de sphaignes. Export des rémanents hors tourbière.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_col_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération OO: {op.libelle[:50]}')

        # OO Qualité eaux : suivi affluents → lié à ind_pression_phosphore
        ind_pression_phosphore_ref = next((i for i in indicateurs_created if 'phosphore des affluents' in i.nom_indicateur), None)
        if ind_pression_phosphore_ref and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-QE01',
                defaults={
                    'libelle': 'Suivi mensuel de la charge en phosphore des affluents',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'SE',
                    'description': 'Prélèvements mensuels sur les 4 affluents principaux '
                                   'du lac pour mesurer les flux de phosphore total.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_phosphore_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération OO: {op.libelle[:50]}')

        # OO Qualité eaux : conventions agricoles → lié à ind_pression_conventions
        ind_pression_conv_ref = next((i for i in indicateurs_created if 'adhésion des exploitants' in i.nom_indicateur), None)
        if ind_pression_conv_ref and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-QE02',
                defaults={
                    'libelle': 'Animation des conventions agricoles du bassin versant',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'GE',
                    'description': 'Démarchage, accompagnement et suivi des 12 exploitations '
                                   'du bassin versant pour la signature de conventions '
                                   'de bonnes pratiques (bandes enherbées, limitation intrants).',
                    'annee_min': 2024,
                    'annee_max': 2028,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_conv_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération OO: {op.libelle[:50]}')

        # OO EEE : arrachage Renouée (OO) → lié à ind_pression_renouee
        ind_pression_ren_ref = next((i for i in indicateurs_created if 'recolonisation de la Renouée' in i.nom_indicateur), None)
        if ind_pression_ren_ref and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-EE01',
                defaults={
                    'libelle': 'Campagnes d\'arrachage intensif de la Renouée (OO)',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'GE',
                    'description': 'Trois campagnes annuelles d\'arrachage mécanique '
                                   'ciblant la réduction de 50% des surfaces colonisées. '
                                   'Suivi post-intervention à 3 mois.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_ren_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération OO: {op.libelle[:50]}')

        # =====================================================================
        # Opérations Balbuzard (Remoray)
        # =====================================================================
        ind_balbuzard_freq = next((i for i in indicateurs_created if 'Fréquentation du lac par le Balbuzard' in i.nom_indicateur), None)
        ind_balbuzard_qual = next((i for i in indicateurs_created if 'Qualité d\'accueil du site pour le Balbuzard' in i.nom_indicateur), None)
        # #452 — indicateurs de réponse en grille (textuelle #464 / chiffrée #465)
        ind_resp_texte = next((i for i in indicateurs_created if i.nom_indicateur == 'Niveau de mise en œuvre de la zone de quiétude'), None)
        ind_resp_chiffre = next((i for i in indicateurs_created if i.nom_indicateur == 'Taux de réalisation du suivi Balbuzard'), None)

        if ind_balbuzard_freq and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-BA01',
                defaults={
                    'libelle': 'Suivi visuel des haltes migratoires du Balbuzard',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'SE',
                    'description': 'Campagnes d\'observation bi-quotidiennes (aube et crépuscule) '
                                   'durant les périodes de migration prénuptiale (mars-mai) et '
                                   'postnuptiale (août-octobre). Comptage des individus, durée '
                                   'de halte, comportement alimentaire.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'frequence_nombre': 2,
                    'frequence_unite': 'JOUR',
                    'operateurs': 'Conservateur, Garde-technicien',
                    'partenaires': 'LPO Franche-Comté, Groupe Balbuzard France',
                    'financeurs': 'DREAL Bourgogne-Franche-Comté, Agence de l\'Eau Rhône-Méditerranée',
                    'programmation_mensuelle_defaut': {
                        "3": True, "4": True, "5": True,
                        "8": True, "9": True, "10": True
                    },
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_balbuzard_freq)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Balbuzard: {op.libelle[:50]}')

        if ind_balbuzard_qual and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-BA02',
                defaults={
                    'libelle': 'Aménagement de perchoirs et zones de quiétude lacustres',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'GE',
                    'description': 'Installation de 3 perchoirs artificiels sur les berges '
                                   'sud et est du lac. Mise en place de bouées de délimitation '
                                   'd\'une zone de quiétude de 2 ha interdite à la navigation '
                                   'pendant les périodes de migration.',
                    'annee_min': 2024,
                    'annee_max': 2026,
                    'frequence_nombre': 1,
                    'frequence_unite': 'AN',
                    'operateurs': 'Équipe technique de la réserve',
                    'partenaires': 'ONF, Commune de Remoray-Boujeons',
                    'financeurs': 'Région Bourgogne-Franche-Comté, FEDER',
                    'programmation_mensuelle_defaut': {"2": True, "3": True},
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_balbuzard_qual)
            # #452 — l'action REM-BA02 porte aussi deux indicateurs de réponse en
            # grille (textuelle #464 et chiffrée #465) pour illustrer la saisie
            # type-aware (menus déroulants) dans le suivi des actions.
            if ind_resp_texte:
                _link_op_to_indicateur(op, ind_resp_texte)
            if ind_resp_chiffre:
                _link_op_to_indicateur(op, ind_resp_chiffre)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Balbuzard: {op.libelle[:50]}')

        if ind_balbuzard_qual and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-BA03',
                defaults={
                    'libelle': 'Sensibilisation des usagers du lac (pêcheurs, kayakistes)',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'CC',
                    'description': 'Programme de sensibilisation ciblant les pêcheurs et '
                                   'pratiquants de sports nautiques. Panneaux d\'information, '
                                   'plaquettes distribuées aux loueurs de barques, animations '
                                   'scolaires et grand public autour du Balbuzard.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'frequence_nombre': 4,
                    'frequence_unite': 'AN',
                    'operateurs': 'Animateur nature, Service civique',
                    'partenaires': 'Office de Tourisme, AAPPMA du Haut-Doubs',
                    'financeurs': 'Département du Doubs',
                    'programmation_mensuelle_defaut': {
                        "4": True, "5": True, "6": True,
                        "7": True, "8": True, "9": True
                    },
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_balbuzard_qual)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Balbuzard: {op.libelle[:50]}')

        if ind_balbuzard_freq and ind_balbuzard_qual and prio_op_3:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-BA04',
                defaults={
                    'libelle': 'Étude de faisabilité nidification assistée du Balbuzard',
                    'id_priorite': prio_op_3,
                    'id_referentiel_operations': 'CS',
                    'description': 'Étude de faisabilité pour l\'installation d\'une plateforme '
                                   'de nidification artificielle. Analyse des sites potentiels, '
                                   'retour d\'expérience des programmes écossais et français '
                                   '(Sologne, Moselle). Consultation experts internationaux.',
                    'annee_min': 2025,
                    'annee_max': 2027,
                    'frequence_nombre': 1,
                    'frequence_unite': 'AN',
                    'operateurs': 'Bureau d\'études spécialisé rapaces',
                    'partenaires': 'Groupe Balbuzard France, MNHN, Université de Franche-Comté',
                    'financeurs': 'OFB, Fondation pour la Nature et l\'Homme',
                    'programmation_mensuelle_defaut': {
                        "1": True, "2": True, "3": True, "4": True,
                        "5": True, "6": True
                    },
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_balbuzard_freq)
            _link_op_to_indicateur(op, ind_balbuzard_qual)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Balbuzard: {op.libelle[:50]}')

        # =====================================================================
        # Opérations supplémentaires Tourbières (Remoray)
        # =====================================================================
        if ind_pression_col_ref and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU04',
                defaults={
                    'libelle': 'Cartographie annuelle des sphaignes et végétation tourbeuse',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'CS',
                    'description': 'Cartographie par drone et relevés phytosociologiques '
                                   'de la végétation des tourbières. Suivi de la dynamique '
                                   'des sphaignes et de la recolonisation post-travaux.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'frequence_nombre': 1,
                    'frequence_unite': 'AN',
                    'operateurs': 'Conservateur botanique, Pilote drone',
                    'partenaires': 'CBNFC-ORI, Université de Franche-Comté',
                    'financeurs': 'Agence de l\'Eau Rhône-Méditerranée',
                    'programmation_mensuelle_defaut': {"6": True, "7": True, "8": True},
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_col_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Tourbières: {op.libelle[:50]}')

        if ind_pression_drains_ref and prio_op_3:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU05',
                defaults={
                    'libelle': 'Pose de passerelles caillebotis sur sentier tourbière',
                    'id_priorite': prio_op_3,
                    'id_referentiel_operations': 'GE',
                    'description': 'Installation de 450 m de caillebotis bois sur le sentier '
                                   'de découverte des tourbières pour limiter le piétinement '
                                   'et le tassement du sol tourbeux. Matériaux locaux certifiés.',
                    'annee_min': 2025,
                    'annee_max': 2026,
                    'frequence_nombre': 1,
                    'frequence_unite': 'AN',
                    'operateurs': 'Chantier nature bénévole, Entreprise paysagère',
                    'partenaires': 'ONF, Lycée agricole de Levier',
                    'financeurs': 'Leader GAL Haut-Doubs, Département du Doubs',
                    'programmation_mensuelle_defaut': {"9": True, "10": True},
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_drains_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Tourbières: {op.libelle[:50]}')

        if ind_pression_piezo_ref and ind_pression_col_ref and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU06',
                defaults={
                    'libelle': 'Animation pédagogique « La tourbière vivante »',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'CC',
                    'description': 'Programme pédagogique à destination des scolaires (cycle 3 '
                                   'et collège) et du grand public. Sorties guidées sur la '
                                   'tourbière de Frasne, ateliers microscope (sphaignes, '
                                   'droséras), expositions itinérantes.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'frequence_nombre': 12,
                    'frequence_unite': 'AN',
                    'operateurs': 'Animateur nature CPIE',
                    'partenaires': 'CPIE du Haut-Doubs, Éducation Nationale',
                    'financeurs': 'Région Bourgogne-Franche-Comté, DREAL',
                    'programmation_mensuelle_defaut': {
                        "4": True, "5": True, "6": True,
                        "9": True, "10": True
                    },
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_pression_piezo_ref)
            _link_op_to_indicateur(op, ind_pression_col_ref)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Tourbières: {op.libelle[:50]}')

        # =====================================================================
        # Opérations liées aux indicateurs NE Tourbières (sans opérations)
        # Indicateurs: "Niveau piézométrique des tourbières" et
        #              "État de la végétation turficole"
        # =====================================================================
        ind_ne_piezo = next((i for i in indicateurs_created if i.nom_indicateur == 'Niveau piézométrique des tourbières'), None)
        ind_ne_veg = next((i for i in indicateurs_created if i.nom_indicateur == 'État de la végétation turficole'), None)

        if ind_ne_piezo and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU07',
                defaults={
                    'libelle': 'Maintenance et étalonnage du réseau piézométrique',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'GE',
                    'description': 'Vérification annuelle et étalonnage des 15 sondes '
                                   'piézométriques automatiques. Remplacement des sondes '
                                   'défaillantes, nettoyage des tubes, relevé des données '
                                   'enregistrées et téléchargement vers la base ADES.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'frequence_nombre': 2,
                    'frequence_unite': 'AN',
                    'operateurs': 'Garde-technicien de la réserve, Technicien BRGM',
                    'partenaires': 'BRGM, Université de Franche-Comté (Chrono-Environnement)',
                    'financeurs': 'OFB, Agence de l\'Eau Rhône-Méditerranée',
                    'programmation_mensuelle_defaut': {"4": True, "10": True},
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_ne_piezo)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Tourbières NE: {op.libelle[:50]}')

        if ind_ne_piezo and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU08',
                defaults={
                    'libelle': 'Analyse inter-annuelle des chroniques piézométriques',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'CS',
                    'description': 'Traitement statistique des données piézométriques '
                                   'cumulées depuis 2012. Modélisation des tendances, '
                                   'corrélation avec les données climatiques (ETP, '
                                   'précipitations), détection des seuils critiques.',
                    'annee_min': 2025,
                    'annee_max': 2028,
                    'frequence_nombre': 1,
                    'frequence_unite': 'AN',
                    'operateurs': 'Hydrogéologue (bureau d\'études ANTEA Group)',
                    'partenaires': 'BRGM, Météo-France, Université de Franche-Comté',
                    'financeurs': 'Agence de l\'Eau, DREAL Bourgogne-Franche-Comté',
                    'programmation_mensuelle_defaut': {
                        "1": True, "2": True, "3": True, "11": True, "12": True
                    },
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_ne_piezo)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Tourbières NE: {op.libelle[:50]}')

        if ind_ne_veg and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU09',
                defaults={
                    'libelle': 'Relevés phytosociologiques des communautés turficoles',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'SE',
                    'description': 'Relevés phytosociologiques annuels sur 20 quadrats '
                                   'permanents (2×2 m) répartis sur les 8 tourbières. '
                                   'Évaluation du recouvrement des sphaignes, présence '
                                   'des espèces caractéristiques (Drosera, Menyanthes, '
                                   'Scheuchzeria), détection des espèces invasives.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'frequence_nombre': 1,
                    'frequence_unite': 'AN',
                    'operateurs': 'Conservateur botanique de la réserve, Stagiaire M2',
                    'partenaires': 'CBNFC-ORI (Conservatoire botanique national), '
                                   'Université de Franche-Comté',
                    'financeurs': 'OFB, Région Bourgogne-Franche-Comté',
                    'programmation_mensuelle_defaut': {"6": True, "7": True},
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_ne_veg)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Tourbières NE: {op.libelle[:50]}')

        if ind_ne_veg and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU10',
                defaults={
                    'libelle': 'Suivi photographique par drone des tourbières',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'SE',
                    'description': 'Survols drone bi-annuels (début et fin de saison de '
                                   'végétation) pour cartographie haute résolution de la '
                                   'couverture végétale. Comparaison diachronique des '
                                   'mosaïques sphaignes/ligneux/eau libre. Ortho-mosaïques '
                                   'et indices NDVI pour détecter le stress hydrique.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'frequence_nombre': 2,
                    'frequence_unite': 'AN',
                    'operateurs': 'Pilote drone certifié (prestataire), Écologue SIG',
                    'partenaires': 'CBNFC-ORI, IGN',
                    'financeurs': 'Agence de l\'Eau Rhône-Méditerranée, Life Tourbières Jura',
                    'programmation_mensuelle_defaut': {"5": True, "9": True},
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_ne_veg)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Tourbières NE: {op.libelle[:50]}')

        if ind_ne_piezo and ind_ne_veg and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TU11',
                defaults={
                    'libelle': 'Évaluation globale de l\'état de conservation des tourbières',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'CS',
                    'description': 'Synthèse triennale croisant les données piézométriques, '
                                   'phytosociologiques et de télédétection pour produire '
                                   'un diagnostic global de l\'état de conservation de '
                                   'chacune des 8 tourbières. Rapport transmis au CSRPN '
                                   'et à la DREAL pour actualiser la cotation Natura 2000.',
                    'annee_min': 2025,
                    'annee_max': 2031,
                    'frequence_nombre': 1,
                    'frequence_unite': 'AN',
                    'operateurs': 'Conservateur, Bureau d\'études écologie (Biotope)',
                    'partenaires': 'CBNFC-ORI, CSRPN Bourgogne-Franche-Comté, DREAL',
                    'financeurs': 'DREAL BFC, OFB, Région Bourgogne-Franche-Comté',
                    'programmation_mensuelle_defaut': {
                        "10": True, "11": True, "12": True
                    },
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_ne_piezo)
            _link_op_to_indicateur(op, ind_ne_veg)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération Tourbières NE: {op.libelle[:50]}')

        # ============================================
        # Opérations partagées entre enjeux différents (M2M multi-métriques)
        # Démonstration de la fonctionnalité issue #136
        # ============================================
        self.log_header('Opérations partagées entre enjeux (multi-métriques)')

        # Camargue : une opération de suivi hydrologique transversale
        # liée à la fois aux habitats humides (ind_surface) et à la qualité de l'eau (ind_debit)
        if ind_surface and ind_debit and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='CAM-TRANS01',
                defaults={
                    'libelle': 'Suivi hydrologique intégré du bassin versant',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'CS',
                    'description': 'Suivi transversal combinant le monitoring des niveaux d\'eau '
                                   '(surfaces inondées) et des débits de prélèvement. '
                                   'Cette action est partagée entre l\'enjeu "habitats humides" '
                                   'et l\'enjeu "ressource en eau" car elle contribue aux deux.',
                    'annee_min': 2024,
                    'annee_max': 2030,
                    'frequence_nombre': 1,
                    'frequence_unite': 'mois',
                    'operateurs': 'Tour du Valat, SNPN',
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_surface)
            _link_op_to_indicateur(op, ind_debit)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération transversale: {op.libelle[:50]}')

        # Remoray : une opération de sensibilisation partagée entre
        # les prairies (ind_prairies) et la lutte contre la Renouée (ind_renouee)
        if ind_prairies and ind_renouee and prio_op_2:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TRANS01',
                defaults={
                    'libelle': 'Sensibilisation agriculteurs – gestion extensive et espèces invasives',
                    'id_priorite': prio_op_2,
                    'id_referentiel_operations': 'CC',
                    'description': 'Programme de sensibilisation des exploitants agricoles riverains '
                                   'sur la gestion extensive des prairies ET la lutte contre '
                                   'les espèces invasives (Renouée du Japon). Action transversale '
                                   'car elle contribue à la fois à la préservation des prairies '
                                   'et au contrôle des invasives.',
                    'annee_min': 2025,
                    'annee_max': 2028,
                    'frequence_nombre': 2,
                    'frequence_unite': 'an',
                    'operateurs': 'Réserve naturelle du lac de Remoray',
                    'partenaires': 'Chambre d\'agriculture du Doubs, FREDON BFC',
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_prairies)
            _link_op_to_indicateur(op, ind_renouee)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération transversale: {op.libelle[:50]}')

        # Remoray : opération partagée entre 3 métriques (phosphore + nutriments + prairies)
        if ind_phosphore and ind_nutriments and ind_prairies and prio_op_1:
            op, created = Operation.objects.update_or_create(
                code_operation='REM-TRANS02',
                defaults={
                    'libelle': 'Diagnostic agro-environnemental du bassin versant',
                    'id_priorite': prio_op_1,
                    'id_referentiel_operations': 'CS',
                    'description': 'Diagnostic complet des pratiques agricoles et de leur impact '
                                   'sur la qualité de l\'eau (phosphore, nutriments) et sur le '
                                   'maintien des prairies extensives. Action liée à 3 métriques '
                                   'dans 3 enjeux/OO différents.',
                    'annee_min': 2024,
                    'annee_max': 2025,
                    'operateurs': 'Bureau d\'études environnement',
                    'financeurs': 'Agence de l\'eau Rhône-Méditerranée-Corse',
                    'id_utilisateur_ajout': admin
                }
            )
            _link_op_to_indicateur(op, ind_phosphore)
            _link_op_to_indicateur(op, ind_nutriments)
            _link_op_to_indicateur(op, ind_prairies)
            operations_created.append(op)
            self.log_item('créé' if created else 'mis à jour', f'Opération transversale: {op.libelle[:50]}')

        # =====================================================================
        # #247/#452 — Indicateurs de RÉPONSE en grille NUMERIQUE MULTI-BLOCS (ET/OU)
        # Illustrent le système de blocs de scoring complémentaires sur des
        # indicateurs de réponse : la fiche d'action (onglet « Réponse ») affiche
        # alors la grille multi-blocs, à l'identique des indicateurs état/pression.
        #   - REM-SE01 : « Principal OU Bloc1 » (2 blocs, OU simple)
        #   - REM-TU01 : « (Principal OU Bloc1) ET Bloc2 » (parenthésage ET/OU)
        # =====================================================================
        if type_ind_reponse and format_grille and type_met_numerique:

            # --- REM-SE01 (Renouée) : « Principal OU Bloc1 » -----------------
            op_se01 = Operation.objects.filter(code_operation='REM-SE01').first()
            if op_se01 and ne_reduction_eee:
                ind_bl1, created = Indicateur.objects.update_or_create(
                    id_ne=ne_reduction_eee,
                    nom_indicateur="Effort d'éradication de la Renouée du Japon",
                    defaults={
                        'type_indicateur': type_ind_reponse,
                        'est_standardise': False,
                        'description': "Effort d'arrachage de la Renouée : le résultat est "
                                       "satisfaisant si la surface traitée OU le nombre de foyers "
                                       "traités atteint le seuil (deux blocs combinés en OU).",
                        'id_utilisateur_ajout': admin,
                    },
                )
                indicateurs_created.append(ind_bl1)
                self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_bl1.nom_indicateur[:50]}')

                met_bl1, _ = Metrique.objects.update_or_create(
                    id_indicateur=ind_bl1,
                    nom_metrique='Maîtrise de la Renouée',
                    defaults={
                        'type_metrique': type_met_numerique,
                        'format_metrique': format_grille,
                        'unite': 'ha',
                        'ponderation': 1.0,
                        'bloc_intitule': 'Surface arrachée (ha)',
                        'etat_reference': 'Objectif : ≥ 2 ha traités par an',
                        'sens_variation': 'CROISSANT',
                        'has_borne_score1': True, 'has_borne_score5': True,
                        'group_open': 0, 'group_close': 0,
                        'score_1_inf': 0, 'score_1_sup': 0.5, 'score_1_label': 'Très insuffisant',
                        'score_2_inf': 0.5, 'score_2_sup': 1, 'score_2_label': 'Insuffisant',
                        'score_3_inf': 1, 'score_3_sup': 1.5, 'score_3_label': 'Moyen',
                        'score_4_inf': 1.5, 'score_4_sup': 2, 'score_4_label': 'Satisfaisant',
                        'score_5_inf': 2, 'score_5_sup': 5, 'score_5_label': 'Optimal',
                        'id_utilisateur_ajout': admin,
                    },
                )
                metriques_created.append(met_bl1)
                # Bloc complémentaire : nombre de foyers traités, combiné en OU.
                met_bl1.score_blocks.all().delete()
                MetriqueScoreBlock.objects.create(
                    id_metrique=met_bl1, position=1, logical_op='OR',
                    intitule='Foyers traités', unite='foyers',
                    group_open=0, group_close=0, sens_variation='CROISSANT',
                    has_borne_score1=True, has_borne_score5=True,
                    score_1_inf=0, score_1_sup=2,
                    score_2_inf=2, score_2_sup=4,
                    score_3_inf=4, score_3_sup=6,
                    score_4_inf=6, score_4_sup=8,
                    score_5_inf=8, score_5_sup=20,
                )
                # #247 — bloc complémentaire (position 1) : nombre de foyers traités.
                m, _ = Mesure.objects.update_or_create(
                    id_metrique=met_bl1, date_mesure=date(2024, 10, 1),
                    defaults={'valeur': '1.2', 'valeurs_blocs': {'1': '5'},
                              'commentaire': '2024 - 1,2 ha arrachés sur 5 foyers', 'id_utilisateur_ajout': admin},
                )
                mesures_created.append(m)
                m, _ = Mesure.objects.update_or_create(
                    id_metrique=met_bl1, date_mesure=date(2025, 10, 1),
                    defaults={'valeur': '2.3', 'valeurs_blocs': {'1': '9'},
                              'commentaire': '2025 - 2,3 ha arrachés, tous foyers traités', 'id_utilisateur_ajout': admin},
                )
                mesures_created.append(m)
                _link_op_to_indicateur(op_se01, ind_bl1)

            # --- REM-TU01 (drains) : « (Principal OU Bloc1) ET Bloc2 » -------
            op_tu01 = Operation.objects.filter(code_operation='REM-TU01').first()
            if op_tu01 and ne_piezo:
                ind_bl2, created = Indicateur.objects.update_or_create(
                    id_ne=ne_piezo,
                    nom_indicateur='Effort de neutralisation du drainage',
                    defaults={
                        'type_indicateur': type_ind_reponse,
                        'est_standardise': False,
                        'description': "Efficacité du bouchage des drains : (linéaire neutralisé "
                                       "OU nombre d'ouvrages posés) ET remontée de la nappe. "
                                       "Structure parenthésée « (A OU B) ET C ».",
                        'id_utilisateur_ajout': admin,
                    },
                )
                indicateurs_created.append(ind_bl2)
                self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_bl2.nom_indicateur[:50]}')

                met_bl2, _ = Metrique.objects.update_or_create(
                    id_indicateur=ind_bl2,
                    nom_metrique='Neutralisation du réseau de drains',
                    defaults={
                        'type_metrique': type_met_numerique,
                        'format_metrique': format_grille,
                        'unite': 'm',
                        'ponderation': 1.0,
                        'bloc_intitule': 'Linéaire neutralisé (m)',
                        'etat_reference': 'Objectif : réseau de drains historiques neutralisé',
                        'sens_variation': 'CROISSANT',
                        'has_borne_score1': True, 'has_borne_score5': True,
                        # Ouvre la parenthèse du groupe « (Principal OU Bloc1) ».
                        'group_open': 1, 'group_close': 0,
                        'score_1_inf': 0, 'score_1_sup': 100, 'score_1_label': 'Amorcé',
                        'score_2_inf': 100, 'score_2_sup': 300, 'score_2_label': 'Partiel',
                        'score_3_inf': 300, 'score_3_sup': 600, 'score_3_label': 'Avancé',
                        'score_4_inf': 600, 'score_4_sup': 1000, 'score_4_label': 'Quasi complet',
                        'score_5_inf': 1000, 'score_5_sup': 3000, 'score_5_label': 'Complet',
                        'id_utilisateur_ajout': admin,
                    },
                )
                metriques_created.append(met_bl2)
                met_bl2.score_blocks.all().delete()
                # Bloc 1 : nombre d'ouvrages, combiné en OU, ferme la parenthèse.
                MetriqueScoreBlock.objects.create(
                    id_metrique=met_bl2, position=1, logical_op='OR',
                    intitule='Ouvrages de bouchage', unite='ouvrages',
                    group_open=0, group_close=1, sens_variation='CROISSANT',
                    has_borne_score1=True, has_borne_score5=True,
                    score_1_inf=0, score_1_sup=5,
                    score_2_inf=5, score_2_sup=15,
                    score_3_inf=15, score_3_sup=30,
                    score_4_inf=30, score_4_sup=50,
                    score_5_inf=50, score_5_sup=150,
                )
                # Bloc 2 : remontée de la nappe, condition supplémentaire en ET.
                MetriqueScoreBlock.objects.create(
                    id_metrique=met_bl2, position=2, logical_op='AND',
                    intitule='Remontée de la nappe', unite='cm',
                    group_open=0, group_close=0, sens_variation='CROISSANT',
                    has_borne_score1=True, has_borne_score5=True,
                    score_1_inf=0, score_1_sup=2,
                    score_2_inf=2, score_2_sup=5,
                    score_3_inf=5, score_3_sup=10,
                    score_4_inf=10, score_4_sup=20,
                    score_5_inf=20, score_5_sup=50,
                )
                # #247 — blocs complémentaires : ouvrages (pos.1), remontée nappe cm (pos.2).
                m, _ = Mesure.objects.update_or_create(
                    id_metrique=met_bl2, date_mesure=date(2024, 11, 15),
                    defaults={'valeur': '350', 'valeurs_blocs': {'1': '18', '2': '8'},
                              'commentaire': '2024 - 350 m de drains neutralisés, 18 ouvrages', 'id_utilisateur_ajout': admin},
                )
                mesures_created.append(m)
                m, _ = Mesure.objects.update_or_create(
                    id_metrique=met_bl2, date_mesure=date(2025, 11, 15),
                    defaults={'valeur': '820', 'valeurs_blocs': {'1': '40', '2': '12'},
                              'commentaire': '2025 - 820 m neutralisés, nappe remontée de 12 cm', 'id_utilisateur_ajout': admin},
                )
                mesures_created.append(m)
                _link_op_to_indicateur(op_tu01, ind_bl2)

        # =====================================================================
        # #452 — Couverture des 3 types de métrique (TEXTE / CHIFFRE / NUMERIQUE)
        # avec des suivis renseignés (mesures pluriannuelles). Complète le plan
        # Remoray : la saisie « Résultats des indicateurs » propose alors une
        # liste de libellés (TEXTE), une liste de valeurs discrètes (CHIFFRE) et
        # un champ numérique (NUMERIQUE), chacun avec des mesures 2024→2026.
        # =====================================================================
        if type_met_texte and type_met_chiffre and type_met_numerique:

            def _seed_mesures(metrique, valeurs_par_annee):
                """Crée une mesure par année (valeur simple) pour une métrique."""
                for annee, valeur in valeurs_par_annee.items():
                    mm, _ = Mesure.objects.update_or_create(
                        id_metrique=metrique, date_mesure=date(annee, 12, 31),
                        defaults={'valeur': str(valeur),
                                  'commentaire': f'Suivi {annee}', 'id_utilisateur_ajout': admin},
                    )
                    mesures_created.append(mm)

            # --- ÉTAT (ne_phosphore) : herbiers aquatiques — TEXTE + CHIFFRE ---
            if type_ind_etat and ne_phosphore:
                ind_herb, created = Indicateur.objects.update_or_create(
                    id_ne=ne_phosphore,
                    nom_indicateur='État de conservation des herbiers aquatiques',
                    defaults={
                        'type_indicateur': type_ind_etat,
                        'est_standardise': False,
                        'description': "Suivi qualitatif (classe d'état) et quantitatif "
                                       "(nombre d'herbiers) des herbiers aquatiques du lac.",
                        'id_utilisateur_ajout': admin,
                    },
                )
                indicateurs_created.append(ind_herb)
                self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_herb.nom_indicateur[:50]}')

                met_txt, _ = Metrique.objects.update_or_create(
                    id_indicateur=ind_herb, nom_metrique="Classe d'état de conservation",
                    defaults={
                        'type_metrique': type_met_texte,
                        'score_1_label': 'Mauvais', 'score_2_label': 'Défavorable',
                        'score_3_label': 'Moyen', 'score_4_label': 'Favorable',
                        'score_5_label': 'Optimal', 'id_utilisateur_ajout': admin,
                    },
                )
                metriques_created.append(met_txt)
                _seed_mesures(met_txt, {2024: 'Moyen', 2025: 'Favorable', 2026: 'Favorable'})

                met_chf, _ = Metrique.objects.update_or_create(
                    id_indicateur=ind_herb, nom_metrique="Nombre d'herbiers cartographiés",
                    defaults={
                        'type_metrique': type_met_chiffre, 'unite': 'herbiers',
                        'score_1_val': 1, 'score_2_val': 2, 'score_3_val': 3,
                        'score_4_val': 5, 'score_5_val': 8, 'id_utilisateur_ajout': admin,
                    },
                )
                metriques_created.append(met_chf)
                _seed_mesures(met_chf, {2024: 2, 2025: 5, 2026: 8})

            # --- PRESSION (ne_reduction_eee) : envahissement EEE — TEXTE + CHIFFRE ---
            if type_ind_pression and ne_reduction_eee:
                ind_env, created = Indicateur.objects.update_or_create(
                    id_ne=ne_reduction_eee,
                    nom_indicateur="Pression des espèces exotiques envahissantes",
                    defaults={
                        'type_indicateur': type_ind_pression,
                        'est_standardise': False,
                        'description': "Niveau d'envahissement (qualitatif) et nombre de "
                                       "stations d'EEE (quantitatif) sur le site.",
                        'id_utilisateur_ajout': admin,
                    },
                )
                indicateurs_created.append(ind_env)
                self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_env.nom_indicateur[:50]}')

                met_env_txt, _ = Metrique.objects.update_or_create(
                    id_indicateur=ind_env, nom_metrique="Niveau d'envahissement",
                    defaults={
                        'type_metrique': type_met_texte,
                        'score_1_label': 'Généralisé', 'score_2_label': 'Fort',
                        'score_3_label': 'Modéré', 'score_4_label': 'Localisé',
                        'score_5_label': 'Absent', 'id_utilisateur_ajout': admin,
                    },
                )
                metriques_created.append(met_env_txt)
                _seed_mesures(met_env_txt, {2024: 'Fort', 2025: 'Modéré', 2026: 'Localisé'})

                met_env_chf, _ = Metrique.objects.update_or_create(
                    id_indicateur=ind_env, nom_metrique="Nombre de stations d'EEE",
                    defaults={
                        'type_metrique': type_met_chiffre, 'unite': 'stations',
                        'sens_variation': 'DECROISSANT',
                        'score_1_val': 20, 'score_2_val': 12, 'score_3_val': 6,
                        'score_4_val': 2, 'score_5_val': 0, 'id_utilisateur_ajout': admin,
                    },
                )
                metriques_created.append(met_env_chf)
                _seed_mesures(met_env_chf, {2024: 12, 2025: 6, 2026: 2})

            # --- ÉTAT (ne_piezo) : métrique NUMERIQUE supplémentaire, bien suivie ---
            if type_ind_etat and ne_piezo:
                ind_temp, created = Indicateur.objects.update_or_create(
                    id_ne=ne_piezo,
                    nom_indicateur="Température moyenne estivale de la nappe",
                    defaults={
                        'type_indicateur': type_ind_etat,
                        'est_standardise': False,
                        'description': "Température moyenne (juin-août) mesurée dans les "
                                       "piézomètres, indicateur de fonctionnalité des tourbières.",
                        'id_utilisateur_ajout': admin,
                    },
                )
                indicateurs_created.append(ind_temp)
                self.log_item('créé' if created else 'mis à jour', f'Indicateur: {ind_temp.nom_indicateur[:50]}')

                met_temp, _ = Metrique.objects.update_or_create(
                    id_indicateur=ind_temp, nom_metrique="Température estivale moyenne",
                    defaults={
                        'type_metrique': type_met_numerique, 'unite': '°C',
                        'sens_variation': 'DECROISSANT',
                        'has_borne_score1': True, 'has_borne_score5': True,
                        'score_1_inf': 18, 'score_1_sup': 30,
                        'score_2_inf': 16, 'score_2_sup': 18,
                        'score_3_inf': 14, 'score_3_sup': 16,
                        'score_4_inf': 12, 'score_4_sup': 14,
                        'score_5_inf': 0, 'score_5_sup': 12,
                        'id_utilisateur_ajout': admin,
                    },
                )
                metriques_created.append(met_temp)
                _seed_mesures(met_temp, {2024: '15.2', 2025: '14.1', 2026: '13.4'})

        # ============================================
        # Enrichir les opérations avec données détaillées
        # (programmation annuelle, finances, suivi, fréquence, etc.)
        # ============================================
        self.log_header('Enrichissement des opérations avec données détaillées')

        # Gestref V1 (seeder `types_action`). Les noms des variables gardent
        # l'ancien code Eden 62 dont le type est l'équivalent.
        type_action_cs3 = self._get_nomenclature('TYPE_ACTION', 'CS.8.3')  # Dynamiques des communautés végétales
        type_action_cs8 = self._get_nomenclature('TYPE_ACTION', 'CS.4.13')  # Faune multigroupe
        type_action_ip2 = self._get_nomenclature('TYPE_ACTION', 'IP.2.1')  # Interventions mécaniques sur la végétation
        type_action_cc1 = self._get_nomenclature('TYPE_ACTION', 'CO.2.1')  # Outils de communication
        type_action_ip1 = self._get_nomenclature('TYPE_ACTION', 'IP.2.8')  # Autres interventions de génie écologique
        type_action_sp1 = self._get_nomenclature('TYPE_ACTION', 'SP.1.1')  # Tournées de surveillance et police
        type_action_pa1 = self._get_nomenclature('TYPE_ACTION', 'CO.1.1')  # Information et sensibilisation
        cat_finance_region = self._get_nomenclature('CATEGORIE_FINANCE', 'REGION')
        cat_finance_dept = self._get_nomenclature('CATEGORIE_FINANCE', 'DEPARTEMENT')
        cat_finance_etat = self._get_nomenclature('CATEGORIE_FINANCE', 'ETAT')
        cat_finance_europe = self._get_nomenclature('CATEGORIE_FINANCE', 'EUROPE')
        cat_finance_commune = self._get_nomenclature('CATEGORIE_FINANCE', 'COMMUNE')

        annees_created = 0
        finances_created = 0
        suivis_created = 0

        # Detailed per-operation enrichment data
        # Keys: operateurs, partenaires, financeurs, freq_nombre, freq_unite, mens_defaut
        op_enrichment = {
            'Restauration hydraulique du marais sud': {
                'freq_nombre': 1, 'freq_unite': 'an',
                'operateurs': 'Équipe technique de la réserve, Entreprise de génie écologique',
                'partenaires': 'Tour du Valat, Parc naturel régional de Camargue',
                'financeurs': 'Agence de l\'Eau RMC, FEDER, Région Sud',
                'mens': {"2": True, "3": True, "4": True, "9": True, "10": True, "11": True},
            },
            'Suivi cartographique des habitats humides': {
                'freq_nombre': 2, 'freq_unite': 'an',
                'operateurs': 'Chargé de mission SIG, Écologue terrain',
                'partenaires': 'CEFE-CNRS, IRD Montpellier',
                'financeurs': 'DREAL Occitanie, Fondation Tour du Valat',
                'mens': {"4": True, "5": True, "6": True, "9": True, "10": True},
            },
            'Régulation de la fréquentation autour des colonies': {
                'freq_nombre': 1, 'freq_unite': 'an',
                'operateurs': 'Garde du littoral, Brigade nature',
                'partenaires': 'OFB, Gendarmerie maritime',
                'financeurs': 'Conservatoire du Littoral',
                'mens': {"3": True, "4": True, "5": True, "6": True, "7": True},
            },
            'Négociation de quotas de prélèvement avec les irrigants': {
                'freq_nombre': 4, 'freq_unite': 'an',
                'operateurs': 'Chargé de mission concertation',
                'partenaires': 'Chambre d\'agriculture, Syndicat d\'irrigation',
                'financeurs': 'Agence de l\'Eau RMC, Département des Bouches-du-Rhône',
                'mens': {"1": True, "3": True, "6": True, "9": True, "11": True},
            },
            'Inventaire annuel des placettes permanentes': {
                'freq_nombre': 1, 'freq_unite': 'an',
                'operateurs': 'Botaniste de la réserve, Stagiaire Master 2',
                'partenaires': 'CBNMC, Université Savoie Mont-Blanc',
                'financeurs': 'DREAL Auvergne-Rhône-Alpes',
                'mens': {"6": True, "7": True, "8": True},
            },
            'Mise en défens hivernale des zones de quiétude': {
                'freq_nombre': 2, 'freq_unite': 'an',
                'operateurs': 'Garde-moniteur, Agent technique',
                'partenaires': 'ONCFS, Domaines skiables, Fédération de chasse 74',
                'financeurs': 'OFB, Département de Haute-Savoie',
                'mens': {"10": True, "11": True, "3": True, "4": True},
            },
            'Sensibilisation des pratiquants de sports d\'hiver': {
                'freq_nombre': 6, 'freq_unite': 'an',
                'operateurs': 'Animateur nature, Guide de montagne',
                'partenaires': 'CAF Chamonix, ESF, Office de Tourisme de la Vallée',
                'financeurs': 'Région Auvergne-Rhône-Alpes, Fondation Petzl',
                'mens': {"12": True, "1": True, "2": True, "3": True},
            },
            'Prélèvements mensuels qualité eau lac': {
                'freq_nombre': 12, 'freq_unite': 'an',
                'operateurs': 'Hydrobiologiste de la réserve',
                'partenaires': 'Laboratoire départemental d\'analyses, Université de Franche-Comté',
                'financeurs': 'Agence de l\'Eau Rhône-Méditerranée, Département du Doubs',
                'mens': {"1": True, "2": True, "3": True, "4": True, "5": True, "6": True,
                         "7": True, "8": True, "9": True, "10": True, "11": True, "12": True},
            },
            'Diagnostic des pratiques agricoles du bassin versant': {
                'freq_nombre': 1, 'freq_unite': 'an',
                'operateurs': 'Chargé de mission agriculture, Agronome conseil',
                'partenaires': 'Chambre d\'agriculture du Doubs, INRAE',
                'financeurs': 'DREAL Bourgogne-Franche-Comté, PAC (MAEC)',
                'mens': {"2": True, "3": True, "4": True, "10": True, "11": True},
            },
            'Renouvellement des conventions de fauche tardive': {
                'freq_nombre': 2, 'freq_unite': 'an',
                'operateurs': 'Conservateur, Chargé de mission pastoralisme',
                'partenaires': 'Chambre d\'agriculture, SAFER Franche-Comté',
                'financeurs': 'Agence de l\'Eau, Département du Doubs, PAC (MAEC)',
                'mens': {"1": True, "2": True, "3": True, "11": True, "12": True},
            },
            'Campagnes d\'arrachage de la Renouée du Japon': {
                'freq_nombre': 3, 'freq_unite': 'an',
                'operateurs': 'Équipe technique réserve, Chantier d\'insertion',
                'partenaires': 'CPIE du Haut-Doubs, FREDON Franche-Comté',
                'financeurs': 'Agence de l\'Eau Rhône-Méditerranée, Région BFC',
                'mens': {"5": True, "6": True, "7": True, "8": True, "9": True},
            },
            'Étude globale du fonctionnement hydrologique du bassin': {
                'freq_nombre': 1, 'freq_unite': 'an',
                'operateurs': 'Bureau d\'études hydrogéologie (ANTEA Group)',
                'partenaires': 'Université de Franche-Comté, BRGM',
                'financeurs': 'Agence de l\'Eau, DREAL, OFB',
                'mens': {"1": True, "2": True, "3": True, "4": True, "5": True, "6": True,
                         "7": True, "8": True, "9": True, "10": True, "11": True, "12": True},
            },
            'Bouchage et neutralisation des drains historiques': {
                'freq_nombre': 1, 'freq_unite': 'an',
                'operateurs': 'Entreprise de génie écologique, Équipe technique réserve',
                'partenaires': 'ONF, Syndicat mixte des milieux aquatiques du Haut-Doubs',
                'financeurs': 'Agence de l\'Eau, Région BFC, Life Tourbières Jura',
                'mens': {"8": True, "9": True, "10": True},
            },
            'Suivi piézométrique mensuel des tourbières': {
                'freq_nombre': 12, 'freq_unite': 'an',
                'operateurs': 'Garde-technicien de la réserve',
                'partenaires': 'BRGM, Université de Franche-Comté (labo Chrono-Environnement)',
                'financeurs': 'OFB, Agence de l\'Eau Rhône-Méditerranée',
                'mens': {"1": True, "2": True, "3": True, "4": True, "5": True, "6": True,
                         "7": True, "8": True, "9": True, "10": True, "11": True, "12": True},
            },
            'Débroussaillage sélectif des bouleaux sur tourbières': {
                'freq_nombre': 1, 'freq_unite': 'an',
                'operateurs': 'Bûcheron-élagueur, Équipe technique réserve',
                'partenaires': 'ONF, Chantier nature CEN Franche-Comté',
                'financeurs': 'Département du Doubs, Région BFC',
                'mens': {"1": True, "2": True, "10": True, "11": True, "12": True},
            },
            'Suivi mensuel de la charge en phosphore des affluents': {
                'freq_nombre': 12, 'freq_unite': 'an',
                'operateurs': 'Hydrobiologiste, Technicien de laboratoire',
                'partenaires': 'Laboratoire départemental d\'analyses du Doubs',
                'financeurs': 'Agence de l\'Eau, OFB',
                'mens': {"1": True, "2": True, "3": True, "4": True, "5": True, "6": True,
                         "7": True, "8": True, "9": True, "10": True, "11": True, "12": True},
            },
            'Animation des conventions agricoles du bassin versant': {
                'freq_nombre': 6, 'freq_unite': 'an',
                'operateurs': 'Chargé de mission agriculture',
                'partenaires': 'Chambre d\'agriculture du Doubs, Coopérative laitière',
                'financeurs': 'DREAL, PAC (MAEC), Agence de l\'Eau',
                'mens': {"1": True, "3": True, "5": True, "7": True, "9": True, "11": True},
            },
            'Campagnes d\'arrachage intensif de la Renouée (OO)': {
                'freq_nombre': 3, 'freq_unite': 'an',
                'operateurs': 'Équipe technique réserve, Chantier d\'insertion ADSEA',
                'partenaires': 'CPIE du Haut-Doubs, CEN Franche-Comté',
                'financeurs': 'Agence de l\'Eau, Département du Doubs',
                'mens': {"5": True, "7": True, "9": True},
            },
        }

        ref_to_type = {
            'SE': type_action_cs3, 'CS': type_action_cs8,
            'GE': type_action_ip2, 'CC': type_action_cc1,
            'IP': type_action_sp1, 'PR': type_action_sp1,
            'TU': type_action_ip1, 'PA': type_action_pa1,
        }

        # #228 — Mapping référentiel → catégorie d'action réserve CT88.
        # Permet à environ la moitié des actions seedées d'avoir une catégorie
        # réserve renseignée, pour démontrer l'effet sur le code calculé.
        ref_to_cat_reserve = {
            'SE': cat_reserve_cs, 'CS': cat_reserve_cs,
            'GE': cat_reserve_ip, 'CC': cat_reserve_pa,
            'IP': cat_reserve_sp, 'PR': cat_reserve_sp,
            'TU': cat_reserve_ip, 'PA': cat_reserve_pa,
        }

        # Budget/ETP profiles for variety
        budget_profiles = [
            {'base': 1500, 'var': 300},   # 0
            {'base': 800, 'var': 200},    # 1
            {'base': 3500, 'var': 500},   # 2
            {'base': 2000, 'var': 400},   # 3
            {'base': 500, 'var': 100},    # 4
        ]
        etp_profiles = [5, 3, 10, 8, 2, 15, 6, 4, 12, 7]

        for idx, op in enumerate(operations_created):
            # Set type_action based on id_referentiel_operations
            if op.id_referentiel_operations and op.id_referentiel_operations in ref_to_type:
                ta = ref_to_type[op.id_referentiel_operations]
                if ta:
                    op.id_type_action = ta

            # #228 — Seed la catégorie d'action réserve sur ~la moitié des
            # actions (celles d'index pair), pour démontrer la cohabitation
            # avec celles qui n'en ont pas (fallback type_action).
            if (idx % 2 == 0
                and op.id_categorie_action_reserve_id is None
                and op.id_referentiel_operations
                and op.id_referentiel_operations in ref_to_cat_reserve):
                cat = ref_to_cat_reserve[op.id_referentiel_operations]
                if cat:
                    op.id_categorie_action_reserve = cat

            # Per-operation enrichment or fallback
            enrich = op_enrichment.get(op.libelle, None)
            if enrich:
                op.frequence_nombre = enrich['freq_nombre']
                op.frequence_unite = enrich['freq_unite']
                op.operateurs = enrich['operateurs']
                op.partenaires = enrich['partenaires']
                op.financeurs = enrich['financeurs']
                op.programmation_mensuelle_defaut = enrich['mens']
            else:
                # Already has freq/operateurs from creation (new Balbuzard/Tourbières ops)
                if not op.frequence_nombre:
                    op.frequence_nombre = 1
                if not op.frequence_unite:
                    op.frequence_unite = 'an'
                if not op.operateurs:
                    op.operateurs = 'Agent de la réserve'

            # Emprise spatiale (MultiPolygon SRID 4326, format identique aux sites).
            # Centrée selon le préfixe du code opération (CAM, AR, VER, REM, ...).
            from ._geo_helpers import make_operation_geom
            if not op.geom:
                op.geom = make_operation_geom(op.code_operation, idx)

            op.save()

            # Create OperationAnnee entries with varied data
            # Alternate ventilation modes across operations (#602 : inclut les
            # deux modes « + type de poste »).
            ventilation_modes = [
                'none', 'by_org', 'by_type', 'by_org_type',
                'by_type_poste', 'by_org_type_poste',
            ]
            v_mode = ventilation_modes[idx % len(ventilation_modes)]
            op.ventilation_mode = v_mode
            # #602/#606 — les modes « + type de poste » déclinent le temps de
            # travail par poste.
            op.declinaison_par_poste = v_mode in ('by_type_poste', 'by_org_type_poste')
            # #763 — coûts détaillés (composants) seulement dans ces deux modes ;
            # les autres stockent des enveloppes, la case reste donc décochée
            # (cochée par défaut sur le modèle, elle décline aussi le temps par
            # poste — #735 — et afficherait des montants absents).
            op.declinaison_par_type_cout = op.declinaison_par_poste
            op.cout_salarial_auto = True
            op.save(update_fields=['ventilation_mode', 'declinaison_par_poste',
                                   'declinaison_par_type_cout', 'cout_salarial_auto'])

            if op.annee_min and op.annee_max:
                mens = enrich['mens'] if enrich else (
                    op.programmation_mensuelle_defaut
                    if op.programmation_mensuelle_defaut
                    else {"3": True, "4": True, "5": True, "6": True}
                )
                # Comme le formulaire : la grille commune et chaque année portent
                # les mêmes mois (sinon le formulaire s'ouvrait sur une grille vide).
                if op.programmation_mensuelle_defaut != mens:
                    op.programmation_mensuelle_defaut = mens
                    op.save(update_fields=['programmation_mensuelle_defaut'])
                bp = budget_profiles[idx % len(budget_profiles)]
                for year in range(op.annee_min, op.annee_max + 1):
                    year_offset = year - op.annee_min
                    budget = bp['base'] + (bp['var'] if year_offset % 2 == 0 else -bp['var'])
                    etp = etp_profiles[(idx + year_offset) % len(etp_profiles)]

                    # Adapt fields based on ventilation mode
                    defaults = {
                        **MONTANTS_VIDES,
                        'periodicite': True,
                        'periodicite_mensuelle': mens,
                    }
                    if v_mode == 'none':
                        defaults['budget'] = budget
                        defaults['etp'] = etp
                    elif v_mode == 'by_type':
                        defaults['budget'] = budget
                        defaults['etp'] = etp
                        defaults['budget_fonctionnement'] = round(budget * 0.6, 2)
                        defaults['budget_investissement'] = round(budget * 0.4, 2)
                    elif v_mode == 'by_type_poste':
                        # #624/#763 — détail des coûts, enveloppes dérivées
                        # (non stockées) ; le salarial vient des lignes RH.
                        defaults['budget'] = budget
                        defaults['etp'] = etp
                        defaults.update(couts_detailles(budget))
                    else:
                        # by_org / by_org_type / by_org_type_poste : budget total
                        # = somme des données par organisme.
                        defaults['budget'] = budget
                        defaults['etp'] = etp

                    oa, _ = OperationAnnee.objects.update_or_create(
                        id_operation=op, annee=year,
                        defaults=defaults,
                    )
                    annees_created += 1

        # Create SuiviInventaire + Protocole for selected operations
        protocoles_created = 0

        # Get statut nomenclatures for operation-linked suivis
        _statut_en_cours = self._get_nomenclature('STATUT_SUIVI', 'EN_COURS')
        _statut_termine = self._get_nomenclature('STATUT_SUIVI', 'TERMINE')
        _statut_a_venir = self._get_nomenclature('STATUT_SUIVI', 'A_VENIR')

        # Get TYPE_ACTION CS nomenclatures for operation-linked suivis
        _ta_cs3 = self._get_nomenclature('TYPE_ACTION', 'CS.8.3')     # Dynamiques des communautés végétales
        _ta_cs3_2 = self._get_nomenclature('TYPE_ACTION', 'CS.8.1')   # Distribution des habitats
        _ta_cs3_3 = self._get_nomenclature('TYPE_ACTION', 'CS.8.2')   # État des habitats et végétations
        _ta_cs9_2 = self._get_nomenclature('TYPE_ACTION', 'CS.4.7')   # Oiseaux
        _ta_cs9_6 = self._get_nomenclature('TYPE_ACTION', 'CS.4.3')   # Insectes
        _ta_cs12_op = self._get_nomenclature('TYPE_ACTION', 'CS.8.1')  # Suivi photographique des milieux
        _ta_cs14 = self._get_nomenclature('TYPE_ACTION', 'CS.1.3')    # Facteurs abiotiques (qualité des eaux)
        _ta_cs14_1_op = self._get_nomenclature('TYPE_ACTION', 'CS.1.3')  # Qualité des eaux
        _ta_cs14_2 = self._get_nomenclature('TYPE_ACTION', 'CS.1.1')  # Niveaux d'eau (hydrologie)

        suivi_configs = [
            {
                'op_match': 'Restauration hydraulique du marais sud',
                'intitule': 'Suivi entomologique des carabiques',
                'objectif_principal': 'OBJ_ETAT_CONSERVATION',
                'cibles_principales': 'ESPECES',
                'taxon_taxref': 'Coléoptères, Carabidae',
                # Habitats et fréquence sur un plan **validé** : c'est le seul
                # jeu où l'exploration peut les montrer (#634).
                'habitats': [
                    {'cd_hab': '1150', 'lb_hab_fr': 'Lagunes côtières'},
                    {'cd_hab': '1410',
                     'lb_hab_fr': 'Prés-salés méditerranéens (Juncetalia maritimi)'},
                ],
                'frequence_nombre': 2,
                'frequence_unite': 'an',
                'date_lancement_suivi': '1998-03-15',
                'id_statut': _statut_en_cours,
                'id_type_action': _ta_cs9_6,

                'outil_bancarisation': 'BDD_INTERNE',
                'outil_saisie': 'NON_ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': True,
                    'nom': 'Protocole STOC',
                    'cd_protocole_campanule': 1,
                    'description': 'Suivi Temporel des Oiseaux Communs - adaptation carabiques',
                    'objectif': 'Évaluer les tendances des populations indicatrices',
                    'periode': 'Avril - Juin',
                    'respect': True,
                },
            },
            {
                'op_match': 'Suivi cartographique des habitats humides',
                'intitule': 'Suivi démographique du flamant rose',
                'objectif_principal': 'OBJ_DYNAMIQUE_MILIEUX',
                'cibles_principales': 'ESPECES',
                'taxon_taxref': 'Phoenicopterus roseus',
                'frequence_nombre': 1,
                'frequence_unite': 'an',
                'date_lancement_suivi': '2010-06-01',
                'id_statut': _statut_en_cours,
                'id_type_action': _ta_cs9_2,

                'outil_bancarisation': 'CENTRALISEE_NATIONALE',
                'outil_saisie': 'ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole CMR Flamant',
                    'nb_etp_cycle': 3.5,
                    'description': 'Capture-Marquage-Recapture pour suivi démographique',
                    'objectif': 'Estimer les effectifs et la dynamique des populations',
                    'periode': 'Mai - Septembre',
                    'respect': True,
                    'periode_suivi': 'MAI',
                    'documentation_disponible': True,
                    'url_documentation': 'https://example.org/protocole-cmr-flamant',
                },
            },
            {
                'op_match': 'Régulation de la fréquentation autour des colonies',
                'intitule': 'Cartographie évolutive des habitats',
                'objectif_principal': 'OBJ_DYNAMIQUE_MILIEUX',
                'cibles_principales': 'HABITATS_VEGETATIONS',
                'taxon_taxref': '',
                'habitats': [
                    {'cd_hab': '1310',
                     'lb_hab_fr': 'Végétations pionnières à Salicornia (prés-salés)'},
                ],
                'date_lancement_suivi': None,
                'id_statut': _statut_a_venir,
                'id_type_action': _ta_cs3_2,

                'outil_bancarisation': '',
                'outil_saisie': '',
                'transmission_donnee': None,
                # Seul protocole **non respecté** d'un plan validé : sans lui,
                # la justification des écarts n'est recettable nulle part dans
                # l'exploration, alors que c'est ce qui rend la donnée lisible.
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole cartographie habitats colonies',
                    'nb_etp_cycle': 0.5,
                    'description': 'Cartographie annuelle des habitats par photo-interprétation '
                                   'sur ortho-images IGN, validée par relevés terrain ciblés.',
                    'objectif': 'Suivre l\'évolution spatiale des habitats sensibles aux abords '
                                'des colonies pour évaluer l\'impact de la régulation.',
                    'periode': 'Mai - Septembre',
                    'respect': False,
                    'justification_non_respect': 'Les survols validés par relevés terrain sont '
                                                 'impossibles en période de nidification : le '
                                                 'dérangement des colonies primerait sur le gain '
                                                 'de précision.',
                    'differences': 'Photo-interprétation seule sur les secteurs de colonies, sans '
                                   'validation terrain ; un seul passage annuel au lieu de deux.',
                    'periode_suivi': 'MAI',
                    'documentation_disponible': False,
                },
            },
            {
                'op_match': 'Suivi visuel des haltes migratoires du Balbuzard',
                'intitule': 'Suivi migration Balbuzard pêcheur - Lac de Remoray',
                'objectif_principal': 'OBJ_ACQUISITION_CONNAISSANCES',
                'cibles_principales': 'ESPECES',
                'taxon_taxref': 'Pandion haliaetus',
                'date_lancement_suivi': '2018-04-01',
                'id_statut': _statut_en_cours,
                'id_type_action': _ta_cs9_2,

                'outil_bancarisation': 'CENTRALISEE_NATIONALE',
                'outil_saisie': 'ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': True,
                    'nom': 'Protocole STOC-EPS adapté rapaces migrateurs',
                    'cd_protocole_campanule': 2,
                    'description': 'Points d\'observation fixes avec créneaux horaires '
                                   'standardisés (2h après le lever du soleil, 2h avant le coucher)',
                    'objectif': 'Standardiser le suivi de la halte migratoire pour permettre '
                                'des comparaisons inter-annuelles fiables',
                    'periode': 'Mars - Mai et Août - Octobre',
                    'respect': True,
                },
            },
            {
                'op_match': 'Suivi piézométrique mensuel des tourbières',
                'intitule': 'Suivi piézométrique mensuel des tourbières',
                'objectif_principal': 'OBJ_PHYSICO_CHIMIQUES',
                'cibles_principales': 'ABIOTIQUE',
                'taxon_taxref': '',
                'date_lancement_suivi': '2012-01-10',
                'id_statut': _statut_en_cours,
                'id_type_action': _ta_cs14_2,

                'outil_bancarisation': 'CENTRALISEE_NATIONALE',
                'outil_saisie': 'NON_ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole piézométrique tourbières RNR',
                    'nb_etp_cycle': 0.5,
                    'description': 'Mesure mensuelle des niveaux d\'eau par sondes '
                                   'piézométriques automatiques (enregistrement horaire) '
                                   'complétée par un relevé manuel de contrôle',
                    'objectif': 'Caractériser l\'hydropériode et détecter les anomalies '
                                'de fonctionnement hydrologique des tourbières',
                    'periode': 'Toute l\'année (mensuel)',
                    'respect': True,
                    'periode_suivi': 'JANVIER',
                    'documentation_disponible': False,
                },
            },
            {
                'op_match': 'Débroussaillage sélectif des bouleaux sur tourbières',
                'intitule': 'Débroussaillage sélectif des bouleaux sur tourbières',
                'objectif_principal': 'OBJ_EFFICACITE_GESTION',
                'cibles_principales': 'HABITATS_VEGETATIONS',
                'taxon_taxref': '',
                'date_lancement_suivi': '2020-09-15',
                'id_statut': _statut_en_cours,
                'id_type_action': _ta_cs3,

                'outil_bancarisation': 'FORMAT_UNIQUE',
                'outil_saisie': 'NON_ADAPTE',
                'transmission_donnee': False,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole suivi végétation post-gestion',
                    'nb_etp_cycle': 1.0,
                    'description': 'Relevés phytosociologiques sur quadrats permanents '
                                   '(2m x 2m) avant et après intervention, avec '
                                   'photographie verticale standardisée',
                    'objectif': 'Mesurer la vitesse de recolonisation par les bryophytes '
                                'et la régression des ligneux après coupe',
                    'periode': 'Juin - Août',
                    'respect': True,
                    'periode_suivi': 'JUIN',
                    'documentation_disponible': True,
                    'url_documentation': 'https://example.org/protocole-vegetation-post-gestion',
                },
            },
            {
                'op_match': 'Relevés phytosociologiques des communautés turficoles',
                'intitule': 'Relevés phytosociologiques des communautés turficoles',
                'objectif_principal': 'OBJ_ETAT_CONSERVATION',
                'cibles_principales': 'HABITATS_VEGETATIONS',
                'taxon_taxref': '',
                'habitat_ref': 'Tourbières hautes actives (7110), Tourbières de transition et tremblantes (7140), Dépressions sur substrats tourbeux du Rhynchosporion (7150)',
                'date_lancement_suivi': '2015-05-20',
                'id_statut': _statut_termine,
                'id_type_action': _ta_cs3_2,

                'outil_bancarisation': 'CENTRALISEE_REFERENT',
                'outil_saisie': 'NON_ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': True,
                    'nom': 'Protocole relevés phytosociologiques tourbières',
                    'cd_protocole_campanule': 3,
                    'description': 'Relevés Braun-Blanquet sur quadrats permanents '
                                   '(2×2 m), avec coefficients d\'abondance-dominance '
                                   'et photographie verticale calibrée',
                    'objectif': 'Évaluer l\'état de conservation des habitats tourbeux '
                                'par le suivi des espèces indicatrices',
                    'periode': 'Juin - Juillet',
                    'respect': True,
                },
            },
            {
                'op_match': 'Suivi photographique par drone des tourbières',
                'intitule': 'Suivi photographique par drone des tourbières',
                'objectif_principal': 'OBJ_DYNAMIQUE_MILIEUX',
                'cibles_principales': 'HABITATS_VEGETATIONS',
                'taxon_taxref': '',
                'date_lancement_suivi': '2022-07-01',
                'id_statut': _statut_en_cours,
                'id_type_action': _ta_cs12_op,

                'outil_bancarisation': 'BDD_INTERNE',
                'outil_saisie': 'ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole survol drone tourbières',
                    'nb_etp_cycle': 2.0,
                    'description': 'Survols planifiés à 50 m d\'altitude avec '
                                   'recouvrement 80%, traitement photogrammétrique '
                                   'et classification supervisée de l\'occupation du sol',
                    'objectif': 'Produire des ortho-mosaïques et des indices NDVI '
                                'pour le suivi diachronique de la végétation',
                    'periode': 'Mai et Septembre',
                    'respect': True,
                    'periode_suivi': 'SEPTEMBRE',
                    'documentation_disponible': True,
                    'url_documentation': 'https://example.org/protocole-drone-tourbieres',
                },
            },
            # --- Opérations CS non encore liées à des SuiviInventaire ---
            {
                'op_match': 'Cartographie annuelle des sphaignes et végétation tourbeuse',
                'intitule': 'Cartographie annuelle des sphaignes et végétation tourbeuse',
                'objectif_principal': 'OBJ_DYNAMIQUE_MILIEUX',
                'cibles_principales': 'HABITATS_VEGETATIONS',
                'taxon_taxref': '',
                'habitat_ref': 'Tourbières hautes actives (7110), Buttes à sphaignes',
                'date_lancement_suivi': '2024-06-01',
                'id_statut': _statut_en_cours,
                'id_type_action': _ta_cs3,

                'outil_bancarisation': 'BDD_INTERNE',
                'outil_saisie': 'ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole cartographie sphaignes',
                    'nb_etp_cycle': 1.5,
                    'description': 'Cartographie par drone et relevés terrain de la couverture '
                                   'en sphaignes et végétation tourbeuse. Classification '
                                   'supervisée sur ortho-mosaïque haute résolution.',
                    'objectif': 'Suivre la dynamique spatiale des sphaignes et détecter '
                                'les zones de régression ou de recolonisation',
                    'periode': 'Juin - Août',
                    'respect': True,
                    'periode_suivi': 'JUILLET',
                    'documentation_disponible': False,
                },
            },
            {
                'op_match': 'Analyse inter-annuelle des chroniques piézométriques',
                'intitule': 'Analyse inter-annuelle des chroniques piézométriques',
                'objectif_principal': 'OBJ_PHYSICO_CHIMIQUES',
                'cibles_principales': 'ABIOTIQUE',
                'taxon_taxref': '',
                'date_lancement_suivi': '2025-01-15',
                'id_statut': _statut_a_venir,
                'id_type_action': _ta_cs14_2,

                'outil_bancarisation': 'CENTRALISEE_NATIONALE',
                'outil_saisie': 'ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole analyse chroniques piézométriques',
                    'nb_etp_cycle': 3.0,
                    'description': 'Traitement statistique des chroniques piézométriques '
                                   'depuis 2012. Modélisation des tendances, corrélation '
                                   'avec les données climatiques (ETP, précipitations).',
                    'objectif': 'Détecter les seuils critiques d\'assèchement et modéliser '
                                'les tendances à long terme du fonctionnement hydrologique',
                    'periode': 'Janvier - Mars, Novembre - Décembre',
                    'respect': True,
                    'documentation_disponible': False,
                },
            },
            {
                'op_match': 'Évaluation globale de l\'état de conservation des tourbières',
                'intitule': 'Évaluation globale de l\'état de conservation des tourbières',
                'objectif_principal': 'OBJ_ETAT_CONSERVATION',
                'cibles_principales': 'HABITATS_VEGETATIONS',
                'taxon_taxref': '',
                'date_lancement_suivi': '2025-10-01',
                'id_statut': _statut_a_venir,
                'id_type_action': _ta_cs3_3,

                'outil_bancarisation': 'CENTRALISEE_REFERENT',
                'outil_saisie': 'ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole évaluation conservation tourbières',
                    'nb_etp_cycle': 5.0,
                    'description': 'Synthèse triennale croisant données piézométriques, '
                                   'phytosociologiques et télédétection. Diagnostic global '
                                   'par tourbière selon la grille Natura 2000.',
                    'objectif': 'Produire un diagnostic de l\'état de conservation de chacune '
                                'des 8 tourbières pour le CSRPN et la DREAL',
                    'periode': 'Octobre - Décembre',
                    'respect': True,
                    'documentation_disponible': False,
                },
            },
            {
                'op_match': 'Prélèvements mensuels qualité eau lac',
                'intitule': 'Prélèvements mensuels qualité eau lac',
                'objectif_principal': 'OBJ_PHYSICO_CHIMIQUES',
                'cibles_principales': 'ABIOTIQUE',
                'taxon_taxref': '',
                'date_lancement_suivi': '2015-01-10',
                'id_statut': _statut_en_cours,
                'id_type_action': _ta_cs14_1_op,

                'outil_bancarisation': 'CENTRALISEE_NATIONALE',
                'outil_saisie': 'ADAPTE',
                'transmission_donnee': True,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole qualité physico-chimique lac',
                    'nb_etp_cycle': 1.0,
                    'description': 'Prélèvements mensuels sur 3 points du lac (littoral, '
                                   'pélagique, profond). Paramètres : phosphore total, '
                                   'nitrates, chlorophylle a, oxygène dissous, turbidité.',
                    'objectif': 'Suivre l\'état trophique du lac et détecter les épisodes '
                                'd\'eutrophisation',
                    'periode': 'Toute l\'année (mensuel)',
                    'respect': True,
                    'periode_suivi': 'JANVIER',
                    'documentation_disponible': True,
                    'url_documentation': 'https://example.org/protocole-qualite-lac',
                },
            },
            {
                'op_match': 'Étude globale du fonctionnement hydrologique du bassin',
                'intitule': 'Étude globale du fonctionnement hydrologique du bassin',
                'objectif_principal': 'OBJ_PHYSICO_CHIMIQUES',
                'cibles_principales': 'ABIOTIQUE',
                'taxon_taxref': '',
                'date_lancement_suivi': '2025-03-01',
                'id_statut': _statut_a_venir,
                'id_type_action': _ta_cs14,

                'outil_bancarisation': 'BDD_INTERNE',
                'outil_saisie': 'NON_ADAPTE',
                'transmission_donnee': False,
                'protocole': {
                    'dans_campanule': False,
                    'nom_protocole': 'Protocole étude hydrologique intégrée',
                    'nb_etp_cycle': 8.0,
                    'description': 'Étude hydrologique intégrée du bassin versant : bilan '
                                   'hydrologique, modélisation des flux, cartographie des '
                                   'zones contributives aux apports en nutriments.',
                    'objectif': 'Comprendre les flux de nutriments et la dynamique de la '
                                'qualité des eaux pour orienter les actions de gestion',
                    'periode': 'Toute l\'année',
                    'respect': True,
                    'documentation_disponible': False,
                },
            },
        ]

        for config in suivi_configs:
            op = next((o for o in operations_created if o.libelle == config['op_match']), None)
            if not op:
                continue

            protocole = None
            if config.get('protocole'):
                pc = config['protocole']
                protocole = Protocole.objects.create(
                    protocole_dans_campanule=pc['dans_campanule'],
                    protocole_campanule_nom=pc.get('nom', ''),
                    cd_protocole_campanule=pc.get('cd_protocole_campanule'),
                    nom_protocole=pc.get('nom_protocole', ''),
                    nb_etp_cycle=pc.get('nb_etp_cycle'),
                    respect_protocole=pc['respect'],
                    # Un protocole appliqué avec des écarts ne se lit pas sans
                    # eux : la fiche action de l'exploration les publie (#634).
                    justification_non_respect=pc.get('justification_non_respect', ''),
                    differences_protocole=pc.get('differences', ''),
                    description_protocole=pc['description'],
                    objectif_protocole=pc['objectif'],
                    periode_echantillonnage=pc['periode'],
                    # Ces trois-là étaient déclarés par plusieurs configs et
                    # silencieusement ignorés : les mois de suivi et la
                    # documentation n'arrivaient jamais en base.
                    periode_suivi=pc.get('periode_suivi', ''),
                    documentation_disponible=pc.get('documentation_disponible'),
                    url_documentation=pc.get('url_documentation', ''),
                    id_utilisateur_ajout=admin,
                )
                protocoles_created += 1
                self.log_item('créé', f'Protocole: {protocole.protocole_campanule_nom}')

            suivi = SuiviInventaire.objects.create(
                intitule=config['intitule'],
                objectif_principal=config['objectif_principal'],
                cibles_principales=config['cibles_principales'],
                cible_secondaire=config.get('cible_secondaire', ''),
                taxon_taxref=config.get('taxon_taxref', ''),
                habitat_ref=config.get('habitat_ref', ''),
                # Habitats structurés (#368) : c'est la forme moderne, celle qui
                # porte le code HabRef. `habitat_ref` reste pour l'existant.
                habitats=config.get('habitats', []),
                frequence_nombre=config.get('frequence_nombre'),
                frequence_unite=config.get('frequence_unite'),
                date_lancement_suivi=config.get('date_lancement_suivi'),
                id_statut=config.get('id_statut'),
                id_type_action=config.get('id_type_action'),

                outil_bancarisation=config.get('outil_bancarisation', ''),
                outil_saisie=config.get('outil_saisie', ''),
                transmission_donnee=config.get('transmission_donnee'),
                id_utilisateur_ajout=admin,
            )
            if protocole:
                suivi.protocoles.add(protocole)
            op.est_suivi_existant = False
            op.id_suivi = suivi
            op.save()
            suivis_created += 1
            self.log_item('créé', f'SuiviInventaire pour: {op.libelle[:50]}')

        # Finances per operation (varied sources)
        finance_configs = {
            'Restauration hydraulique du marais sud': [
                ('Agence de l\'Eau RMC', cat_finance_etat),
                ('Région Sud PACA', cat_finance_region),
                ('FEDER Méditerranée', cat_finance_europe),
            ],
            'Suivi cartographique des habitats humides': [
                ('DREAL Occitanie', cat_finance_etat),
                ('Fondation Tour du Valat', cat_finance_dept),
            ],
            'Régulation de la fréquentation autour des colonies': [
                ('Conservatoire du Littoral', cat_finance_etat),
            ],
            'Négociation de quotas de prélèvement avec les irrigants': [
                ('Agence de l\'Eau RMC', cat_finance_etat),
                ('Département des Bouches-du-Rhône', cat_finance_dept),
            ],
            'Inventaire annuel des placettes permanentes': [
                ('DREAL Auvergne-Rhône-Alpes', cat_finance_etat),
                ('Région Auvergne-Rhône-Alpes', cat_finance_region),
            ],
            'Mise en défens hivernale des zones de quiétude': [
                ('OFB', cat_finance_etat),
                ('Département de Haute-Savoie', cat_finance_dept),
            ],
            'Sensibilisation des pratiquants de sports d\'hiver': [
                ('Région Auvergne-Rhône-Alpes', cat_finance_region),
                ('Fondation Petzl', cat_finance_dept),
            ],
            'Prélèvements mensuels qualité eau lac': [
                ('Agence de l\'Eau Rhône-Méditerranée', cat_finance_etat),
                ('Département du Doubs', cat_finance_dept),
            ],
            'Diagnostic des pratiques agricoles du bassin versant': [
                ('DREAL Bourgogne-Franche-Comté', cat_finance_etat),
                ('PAC (MAEC)', cat_finance_europe),
            ],
            'Renouvellement des conventions de fauche tardive': [
                ('Agence de l\'Eau', cat_finance_etat),
                ('Département du Doubs', cat_finance_dept),
                ('PAC (MAEC)', cat_finance_europe),
            ],
            'Campagnes d\'arrachage de la Renouée du Japon': [
                ('Agence de l\'Eau Rhône-Méditerranée', cat_finance_etat),
                ('Région Bourgogne-Franche-Comté', cat_finance_region),
            ],
            'Étude globale du fonctionnement hydrologique du bassin': [
                ('Agence de l\'Eau', cat_finance_etat),
                ('DREAL BFC', cat_finance_etat),
                ('OFB', cat_finance_etat),
            ],
            'Bouchage et neutralisation des drains historiques': [
                ('Agence de l\'Eau', cat_finance_etat),
                ('Région Bourgogne-Franche-Comté', cat_finance_region),
                ('Life Tourbières Jura', cat_finance_europe),
            ],
            'Suivi piézométrique mensuel des tourbières': [
                ('OFB', cat_finance_etat),
                ('Agence de l\'Eau Rhône-Méditerranée', cat_finance_etat),
            ],
            'Débroussaillage sélectif des bouleaux sur tourbières': [
                ('Département du Doubs', cat_finance_dept),
                ('Région Bourgogne-Franche-Comté', cat_finance_region),
            ],
            'Suivi mensuel de la charge en phosphore des affluents': [
                ('Agence de l\'Eau', cat_finance_etat),
                ('OFB', cat_finance_etat),
            ],
            'Animation des conventions agricoles du bassin versant': [
                ('DREAL BFC', cat_finance_etat),
                ('PAC (MAEC)', cat_finance_europe),
                ('Agence de l\'Eau', cat_finance_etat),
            ],
            'Campagnes d\'arrachage intensif de la Renouée (OO)': [
                ('Agence de l\'Eau', cat_finance_etat),
                ('Département du Doubs', cat_finance_dept),
            ],
            'Suivi visuel des haltes migratoires du Balbuzard': [
                ('DREAL Bourgogne-Franche-Comté', cat_finance_etat),
                ('Agence de l\'Eau Rhône-Méditerranée', cat_finance_etat),
            ],
            'Aménagement de perchoirs et zones de quiétude lacustres': [
                ('Région Bourgogne-Franche-Comté', cat_finance_region),
                ('FEDER', cat_finance_europe),
                ('Commune de Remoray-Boujeons', cat_finance_commune),
            ],
            'Sensibilisation des usagers du lac (pêcheurs, kayakistes)': [
                ('Département du Doubs', cat_finance_dept),
            ],
            'Étude de faisabilité nidification assistée du Balbuzard': [
                ('OFB', cat_finance_etat),
                ('Fondation pour la Nature et l\'Homme', cat_finance_dept),
            ],
            'Cartographie annuelle des sphaignes et végétation tourbeuse': [
                ('Agence de l\'Eau Rhône-Méditerranée', cat_finance_etat),
            ],
            'Pose de passerelles caillebotis sur sentier tourbière': [
                ('Leader GAL Haut-Doubs', cat_finance_europe),
                ('Département du Doubs', cat_finance_dept),
            ],
            'Animation pédagogique « La tourbière vivante »': [
                ('Région Bourgogne-Franche-Comté', cat_finance_region),
                ('DREAL BFC', cat_finance_etat),
            ],
            'Maintenance et étalonnage du réseau piézométrique': [
                ('OFB', cat_finance_etat),
                ('Agence de l\'Eau Rhône-Méditerranée', cat_finance_etat),
            ],
            'Analyse inter-annuelle des chroniques piézométriques': [
                ('Agence de l\'Eau', cat_finance_etat),
                ('DREAL Bourgogne-Franche-Comté', cat_finance_etat),
            ],
            'Relevés phytosociologiques des communautés turficoles': [
                ('OFB', cat_finance_etat),
                ('Région Bourgogne-Franche-Comté', cat_finance_region),
            ],
            'Suivi photographique par drone des tourbières': [
                ('Agence de l\'Eau Rhône-Méditerranée', cat_finance_etat),
                ('Life Tourbières Jura', cat_finance_europe),
            ],
            'Évaluation globale de l\'état de conservation des tourbières': [
                ('DREAL BFC', cat_finance_etat),
                ('OFB', cat_finance_etat),
                ('Région Bourgogne-Franche-Comté', cat_finance_region),
            ],
        }

        for op in operations_created:
            fdata = finance_configs.get(op.libelle, [('DREAL', cat_finance_etat)])
            for lib, cat in fdata:
                if cat:
                    # #790 — rattaché au financeur du plan (nom + catégorie).
                    plan = op.get_plan_de_gestion()
                    financeur = Financeur.pour(plan, lib, cat) if plan else None
                    FinanceOperation.objects.update_or_create(
                        id_operation=op, libelle=lib,
                        defaults={'id_categorie': cat, 'id_financeur': financeur}
                    )
                    finances_created += 1

        # Link operations to sites
        site_camargue = sites[0] if len(sites) > 0 else None
        site_aiguilles = sites[1] if len(sites) > 1 else None
        site_remoray = sites[6] if len(sites) > 6 else None

        site_map = {}
        for op in operations_created:
            code = op.code_operation or ''
            if code.startswith('CAM'):
                site_map[op.id_operation] = site_camargue
            elif code.startswith('AR'):
                site_map[op.id_operation] = site_aiguilles
            elif code.startswith('REM'):
                site_map[op.id_operation] = site_remoray

        for op_id, site in site_map.items():
            if site:
                CorOperationSite.objects.get_or_create(
                    id_operation_id=op_id, id_site=site
                )

        # Lier certaines opérations Remoray à Grand-Voyeux (multi-sites → multi-organismes)
        site_grand_voyeux = sites[2] if len(sites) > 2 else None
        if site_grand_voyeux:
            multi_site_op_labels = [
                'Suivi piézométrique mensuel des tourbières',
                'Évaluation globale de l\'état de conservation des tourbières',
                'Cartographie annuelle des sphaignes et végétation tourbeuse',
                'Relevés phytosociologiques des communautés turficoles',
                'Débroussaillage sélectif des bouleaux sur tourbières',
            ]
            for op in operations_created:
                if op.libelle in multi_site_op_labels:
                    CorOperationSite.objects.get_or_create(
                        id_operation_id=op.id_operation, id_site=site_grand_voyeux
                    )

        # Create per-organisme breakdown for OperationAnnee entries
        # Only for operations with ventilation_mode 'by_org' or 'by_org_type'
        from apps.users.models import CorOgSite
        orgs_created = 0
        for op in operations_created:
            if op.ventilation_mode not in ('by_org', 'by_org_type', 'by_org_type_poste'):
                continue
            plan_sites = op.sites.all()
            if not plan_sites.exists():
                continue
            # Collect unique organismes for this operation's sites
            org_list = []
            org_ids_seen = set()
            for site in plan_sites:
                for cor in CorOgSite.objects.filter(id_site=site).select_related('uuid_og'):
                    if cor.uuid_og_id not in org_ids_seen:
                        org_ids_seen.add(cor.uuid_og_id)
                        org_list.append(cor.uuid_og)
            if not org_list:
                continue
            nb_orgs = len(org_list)
            for oa in OperationAnnee.objects.filter(id_operation=op):
                budget = float(oa.budget or 0)
                etp = float(oa.etp or 0)
                per_org_budget = budget / nb_orgs
                per_org_etp = etp / nb_orgs
                for org in org_list:
                    if op.ventilation_mode == 'by_org':
                        # by_org: total budget per org (stored in budget_fonctionnement)
                        defaults = {
                            'budget_fonctionnement': round(per_org_budget, 2),
                            'budget_investissement': None,
                            'etp': round(per_org_etp, 2),
                        }
                    elif op.ventilation_mode == 'by_org_type_poste':
                        # #602 — ventilation maximale : budgets fonct/invest
                        # dérivés des composants ; on seed le détail des coûts
                        # (le coût salarial vient des lignes RH par poste).
                        defaults = {
                            'budget_fonctionnement': None,
                            'budget_investissement': None,
                            'etp': round(per_org_etp, 2),
                            'cout_prestataire': round(per_org_budget * 0.2, 2),
                            'autre_cout': round(per_org_budget * 0.1, 2),
                            'autre_cout_commentaire': 'Frais divers (seed)',
                            'cout_prestataire_invest': round(per_org_budget * 0.15, 2),
                            'autre_cout_invest': round(per_org_budget * 0.05, 2),
                            'autre_cout_invest_commentaire': 'Matériel (seed)',
                        }
                    else:
                        # by_org_type: split fonct/invest per org
                        defaults = {
                            'budget_fonctionnement': round(per_org_budget * 0.6, 2),
                            'budget_investissement': round(per_org_budget * 0.4, 2),
                            'etp': round(per_org_etp, 2),
                        }
                    OperationAnneeOrganisme.objects.update_or_create(
                        id_operation_annee=oa,
                        id_organisme=org,
                        defaults={**MONTANTS_VIDES, **defaults},
                    )
                    orgs_created += 1

        # =====================================================================
        # Standalone SuiviInventaire (not linked to operations)
        # =====================================================================
        standalone_suivis_created = 0

        # Get nomenclatures for standalone suivis
        statut_en_cours = self._get_nomenclature('STATUT_SUIVI', 'EN_COURS')
        statut_termine = self._get_nomenclature('STATUT_SUIVI', 'TERMINE')
        statut_a_venir = self._get_nomenclature('STATUT_SUIVI', 'A_VENIR')
        # Type d'action CS pour les suivis/inventaires
        ta_cs5 = self._get_nomenclature('TYPE_ACTION', 'CS.5.3')    # Plantes vasculaires
        ta_cs8_1 = self._get_nomenclature('TYPE_ACTION', 'CS.4.6')  # Mammifères
        ta_cs14_1 = self._get_nomenclature('TYPE_ACTION', 'CS.1.3')  # Qualité des eaux
        ta_cs6_2 = self._get_nomenclature('TYPE_ACTION', 'CS.5.2')  # Bryophytes
        ta_cs9_4 = self._get_nomenclature('TYPE_ACTION', 'CS.4.5')  # Amphibiens
        ta_cs12 = self._get_nomenclature('TYPE_ACTION', 'CS.8.1')   # Suivi photographique des milieux
        ta_cs8_6 = self._get_nomenclature('TYPE_ACTION', 'CS.4.3')  # Insectes

        # Reference to first plan for some suivis
        plan_ref = plans[0] if plans else None

        standalone_data = [
            {
                'intitule': 'Suivi phénologique des orchidées',
                'objectif_principal': 'OBJ_ACQUISITION_CONNAISSANCES',
                'cibles_principales': 'ESPECES',
                'taxon_taxref': 'Orchidaceae',
                'date_lancement_suivi': '2022-04-01',
                'actif': True,

                'id_type_action': ta_cs5,
                'id_statut': statut_en_cours,
                'integre_plan_gestion': True,
                'id_pg': plan_ref,
                'commentaires': 'Suivi mensuel d\'avril à juillet',
                'frequence_nombre': 1,
                'frequence_unite': 'MOIS',
            },
            {
                'intitule': 'Inventaire chiroptères estival',
                'objectif_principal': 'OBJ_ETAT_CONSERVATION',
                'cibles_principales': 'ESPECES',
                'taxon_taxref': 'Chiroptera',
                'date_lancement_suivi': '2019-06-01',
                'actif': True,

                'id_type_action': ta_cs8_1,
                'id_statut': statut_en_cours,
                'integre_plan_gestion': False,
                'commentaires': 'Comptage en sortie de gîte',
                'frequence_nombre': 2,
                'frequence_unite': 'AN',
            },
            {
                'intitule': 'Suivi qualité des eaux de surface',
                'objectif_principal': 'OBJ_PHYSICO_CHIMIQUES',
                'cibles_principales': 'ABIOTIQUE',
                'date_lancement_suivi': '2015-01-15',
                'annee_fin_suivi': 2025,
                'actif': True,

                'id_type_action': ta_cs14_1,
                'id_statut': statut_en_cours,
                'integre_plan_gestion': True,
                'id_pg': plan_ref,
                'commentaires': 'Prélèvements trimestriels',
                'frequence_nombre': 4,
                'frequence_unite': 'AN',
                'prix_indicatif': 3500,
            },
            {
                'intitule': 'Inventaire bryophytes tourbières',
                'objectif_principal': 'OBJ_INVENTAIRE_INITIAL',
                'cibles_principales': 'ESPECES',
                'date_lancement_suivi': '2020-03-01',
                'annee_fin_suivi': 2022,
                'actif': False,
                'integre_plan_gestion': False,

                'id_type_action': ta_cs6_2,
                'id_statut': statut_termine,
                'commentaires': 'Inventaire terminé, rapport final disponible',
                'frequence_nombre': 1,
                'frequence_unite': 'AN',
            },
            {
                'intitule': 'Suivi et inventaire amphibiens',
                'objectif_principal': 'OBJ_ETAT_CONSERVATION',
                'cibles_principales': 'ESPECES',
                'taxon_taxref': 'Amphibia',
                'date_lancement_suivi': '2024-02-15',
                'actif': True,

                'id_type_action': ta_cs9_4,
                'id_statut': statut_en_cours,
                'integre_plan_gestion': False,
                'commentaires': 'Points d\'écoute nocturne + pêche électrique',
                'frequence_nombre': 3,
                'frequence_unite': 'AN',
                'prix_indicatif': 5000,
            },
            {
                'intitule': 'Suivi photographique des paysages',
                'objectif_principal': 'OBJ_DYNAMIQUE_MILIEUX',
                'cibles_principales': 'STRUCTURES_PAYSAGE',
                'date_lancement_suivi': '2026-04-01',
                'actif': True,
                'integre_plan_gestion': False,

                'id_type_action': ta_cs12,
                'id_statut': statut_a_venir,
                'commentaires': 'Points de vue fixes, photographies saisonnières',
                'frequence_nombre': 4,
                'frequence_unite': 'AN',
            },
            {
                'intitule': 'Inventaire entomologique prairies',
                'objectif_principal': 'OBJ_INVENTAIRE_INITIAL',
                'cibles_principales': 'ESPECES',
                'date_lancement_suivi': '2016-05-01',
                'annee_fin_suivi': 2019,
                'actif': False,
                'integre_plan_gestion': False,

                'id_type_action': ta_cs8_6,
                'id_statut': statut_termine,
                'commentaires': 'Étude terminée, résultats publiés',
                'frequence_nombre': 1,
                'frequence_unite': 'AN',
            },
        ]

        # #715 — suivi autonome (sans plan, donc modifiable) qui réunit ce que
        # seul le module Inventaires saisit : 2 protocoles, période de suivi,
        # documentation, habitat structuré (correspondances). Support de recette
        # du suivi partagé entre le module Inventaires et la fiche action.
        from apps.habitats.models import Habref
        habitat_prairie = Habref.objects.filter(lb_code='E3.4', cd_typo=7).first()
        habitats_prairie = [{
            'cd_hab': str(habitat_prairie.cd_hab) if habitat_prairie else None,
            'lb_hab_fr': habitat_prairie.lb_hab_fr if habitat_prairie else 'Prairies humides',
            'lb_code': 'E3.4',
            'lb_typo': 'EUNIS',
        }]
        standalone_data.append({
            'intitule': SUIVI_RECETTE_715,
            'objectif_principal': 'OBJ_ETAT_CONSERVATION',
            'objectif_secondaire': 'OBJ_INVENTAIRE_INITIAL',
            'cibles_principales': 'HABITATS_VEGETATIONS',
            'habitats': habitats_prairie,
            'habitat_ref': habitats_prairie[0]['lb_hab_fr'],
            'date_lancement_suivi': '2021-05-01',
            'actif': True,
            'id_type_action': ta_cs5,
            'id_statut': statut_en_cours,
            'commentaires': 'Placettes permanentes, relevés phytosociologiques.',
            'frequence_nombre': 1,
            'frequence_unite': 'AN',
        })

        for index, data in enumerate(standalone_data):
            # Relançable : un suivi autonome déjà présent n'est pas recréé.
            if SuiviInventaire.objects.filter(
                intitule=data['intitule'], operations__isnull=True,
            ).exists():
                continue
            # Créer un Protocole minimal pour chaque suivi standalone afin que
            # l'édition via le formulaire d'inventaire passe les validators
            # conditionnels (protocole_dans_campanule, respect_protocole, etc.).
            protocole = Protocole.objects.create(
                protocole_dans_campanule=False,
                nom_protocole=f"Protocole {data['intitule'][:80]}",
                respect_protocole=True,
                description_protocole='Protocole standard décrit dans la fiche du suivi.',
                objectif_protocole=data.get('objectif_principal', '') or '',
                periode_echantillonnage='',
                documentation_disponible=False,
                nb_etp_cycle=1.0,
                id_utilisateur_ajout=admin,
            )
            protocoles_created += 1
            suivi = SuiviInventaire.objects.create(
                id_utilisateur_ajout=admin,
                **data,
            )
            suivi.protocoles.add(protocole)

            if data['intitule'] == SUIVI_RECETTE_715:
                protocole.periode_suivi = 'MAI,JUIN'
                protocole.documentation_disponible = True
                protocole.url_documentation = 'https://example.org/protocole-prairies'
                protocole.save()

            # Le premier suivi porte un second protocole complémentaire, pour
            # disposer d'un cas multi-protocoles dans les données de test (#252).
            if index == 0 or data['intitule'] == SUIVI_RECETTE_715:
                protocole_complementaire = Protocole.objects.create(
                    protocole_dans_campanule=False,
                    nom_protocole=f"Protocole complémentaire {data['intitule'][:60]}",
                    respect_protocole=False,
                    justification_non_respect='Adapté aux contraintes de terrain du site.',
                    differences_protocole='Points d\'écoute réduits de 20 à 12.',
                    description_protocole='Protocole complémentaire mobilisé sur le même suivi.',
                    objectif_protocole=data.get('objectif_principal', '') or '',
                    periode_echantillonnage='',
                    documentation_disponible=False,
                    nb_etp_cycle=0.5,
                    id_utilisateur_ajout=admin,
                )
                protocoles_created += 1
                suivi.protocoles.add(protocole_complementaire)

            standalone_suivis_created += 1
            self.log_item('créé', f'Standalone suivi: {suivi.intitule[:50]}')

        # =====================================================================
        # Brouillon Camargue eval mi-parcours 2025 — chaîne minimale
        # (#329 E2E) : enjeu → OLT → NE → OO → RA → indicateur → métrique
        # → opération → suivi. Le helper findPlan('Camargue') sélectionne ce
        # plan (draft + name match) ; sans contenu, les tests E2E
        # operations / enjeux skip massivement.
        # =====================================================================
        plan_camargue_brouillon = PlanGestion.objects.filter(
            nom__icontains='Évaluation mi-parcours 2025 - Camargue',
            statut='draft',
        ).first()

        if plan_camargue_brouillon and cat_enjeu and cat_fcr and priorite_2:
            # FCR (facteur clé de réussite) sur le brouillon Camargue — sert
            # aux tests E2E qui exigent au moins 1 FCR (cf. enjeux.spec.ts:88,
            # enjeu-forms.spec.ts FCR Form - Edit).
            fcr_brouillon, _ = Enjeu.objects.update_or_create(
                id_pg=plan_camargue_brouillon,
                libelle='Animation territoriale et gouvernance partagée',
                defaults={
                    'id_categorie': cat_fcr,
                    'id_categorie_fcr': fcr_ancrage,
                    'intitule_court': 'Gouv. partagée',
                    'description': 'Maintenir une dynamique partenariale active pour la mise en œuvre de l\'évaluation.',
                    'id_utilisateur_ajout': admin,
                },
            )
            fcr_created.append(fcr_brouillon)
            self.log_item('créé', f'FCR brouillon Camargue: {fcr_brouillon.libelle[:50]}')

            enjeu_brouillon, _ = Enjeu.objects.update_or_create(
                id_pg=plan_camargue_brouillon,
                libelle='Évaluation des habitats humides à mi-parcours',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Éval hab.',
                    'rang': 2,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'description': "Évaluation à mi-parcours de l'état des habitats humides du site.",
                    'etat_enjeu': 'Suivi en cours, premiers résultats encourageants.',
                    'id_utilisateur_ajout': admin,
                },
            )
            enjeux_created.append(enjeu_brouillon)
            self.log_item('créé', f'Enjeu brouillon Camargue: {enjeu_brouillon.libelle[:50]}')

            # Facteur d'influence + pression
            facteur_b, _ = self._upsert_facteur(
                id_enjeu=enjeu_brouillon,
                libelle='Évolution hydrologique du marais',
                defaults={'description': "Variations du niveau d'eau.", 'id_utilisateur_ajout': admin},
            )
            facteurs_created.append(facteur_b)

            pressref_assec = self._get_pressref('PR_HYDRO_ASSEC') or self._get_pressref('PR_HYDRO_NIVEAU')
            pression_b, _ = Pression.objects.update_or_create(
                id_facteur_influence=facteur_b,
                libelle='Assèchement saisonnier prolongé',
                defaults={
                    'id_pressref': pressref_assec,
                    'description': 'Assèchement précoce de certains marais.',
                    'id_utilisateur_ajout': admin,
                },
            )
            pressions_created.append(pression_b)

            # OLT + NE
            olt_b, _ = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=enjeu_brouillon,
                libelle='Maintenir des conditions hydriques favorables sur 80 % du site',
                defaults={
                    'description': "Garantir un niveau d'eau suffisant en saison.",
                    'id_utilisateur_ajout': admin,
                },
            )
            olts_created.append(olt_b)

            ne_b, _ = NiveauExigence.objects.update_or_create(
                id_olt=olt_b,
                libelle='Surface en eau ≥ 80 % d\'avril à septembre',
                defaults={
                    'description': 'Surface en eau minimum à respecter.',
                    'id_utilisateur_ajout': admin,
                },
            )
            nes_created.append(ne_b)

            # OO + RA + indicateur + métrique
            oo_b, _ = self._upsert_oo(
                ancre=pression_b,
                libelle='Surveiller et adapter la gestion hydraulique',
                defaults={
                    'description': 'Pilotage des ouvrages hydrauliques selon les niveaux observés.',
                    'id_utilisateur_ajout': admin,
                },
            )
            oo_b.pressions.add(pression_b)
            oos_created.append(oo_b)

            ra_b, _ = ResultatAttendu.objects.update_or_create(
                id_oo=oo_b,
                libelle="Stabilisation du niveau d'eau dans les marais cibles",
                defaults={
                    'description': "Maintenir un niveau d'eau opérationnel d'avril à septembre.",
                    'id_utilisateur_ajout': admin,
                },
            )
            ras_created.append(ra_b)

            ind_b, _ = Indicateur.objects.update_or_create(
                id_ne=ne_b,
                id_resultat_attendu=ra_b,
                nom_indicateur='Surface en eau (avril-septembre)',
                defaults={
                    'description': "Suivi mensuel de la surface en eau sur 6 marais.",
                    'id_utilisateur_ajout': admin,
                },
            )
            indicateurs_created.append(ind_b)

            met_b, _ = Metrique.objects.update_or_create(
                id_indicateur=ind_b,
                nom_metrique='Pourcentage de surface en eau',
                defaults={
                    'type_metrique': type_met_numerique,
                    'unite': '%',
                    'id_utilisateur_ajout': admin,
                },
            )
            metriques_created.append(met_b)

            # Opération + suivi inventaire
            if prio_op_2 and cat_reserve_cs:
                op_b, _ = Operation.objects.update_or_create(
                    code_operation='CAM-EVAL-CS01',
                    defaults={
                        'libelle': 'Suivi mensuel de la surface en eau (mi-parcours)',
                        'id_priorite': prio_op_2,
                        # #588 — le type d'action est obligatoire côté formulaire :
                        # cette opération est créée APRÈS la boucle qui déduit le
                        # type depuis `id_referentiel_operations`, il faut donc le
                        # poser ici (sinon le formulaire d'édition reste invalide).
                        'id_type_action': type_action_cs8,
                        'id_referentiel_operations': 'CS',
                        'id_categorie_action_reserve': cat_reserve_cs,
                        'description': 'Mesures de surface en eau sur 6 marais témoins, 6 fois/an.',
                        # Mêmes mois que les années créées plus bas (règle du formulaire).
                        'programmation_mensuelle_defaut': {"4": True, "5": True, "6": True,
                                                           "7": True, "8": True, "9": True},
                        'annee_min': 2025,
                        'annee_max': 2030,
                        'id_utilisateur_ajout': admin,
                    },
                )
                _link_op_to_indicateur(op_b, ind_b)
                operations_created.append(op_b)
                self.log_item('créé', f'Opération brouillon Camargue: {op_b.libelle[:50]}')

                # Programmation annuelle : cette opération est créée APRÈS la
                # boucle principale de génération des OperationAnnee, donc on
                # crée ses années ici. Indispensable aux tests E2E suivi-saisie
                # (findOperationWithAnnee exige ≥1 OperationAnnee sur le plan
                # brouillon Camargue sélectionné par findPlan).
                if op_b.annee_min and op_b.annee_max:
                    for year in range(op_b.annee_min, op_b.annee_max + 1):
                        OperationAnnee.objects.update_or_create(
                            id_operation=op_b, annee=year,
                            defaults={
                                'periodicite': True,
                                'periodicite_mensuelle': {"4": True, "5": True, "6": True,
                                                          "7": True, "8": True, "9": True},
                                'budget': 8000,
                                'etp': 12,
                            },
                        )
                        annees_created += 1

        self.log_summary(annees_created, 'années de programmation')
        self.log_summary(finances_created, 'sources de financement')
        self.log_summary(protocoles_created, 'protocoles')
        self.log_summary(suivis_created + standalone_suivis_created, 'suivis/inventaires (dont {} standalone)'.format(standalone_suivis_created))

        self.log_summary(len(enjeux_created), 'enjeux')
        self.log_summary(len(fcr_created), 'FCR')
        self.log_summary(len(responsabilites_created), 'responsabilités')
        self.log_summary(len(facteurs_created), "facteurs d'influence")
        self.log_summary(len(pressions_created), 'pressions')
        self.log_summary(len(olts_created), 'objectifs à long terme')
        self.log_summary(len(nes_created), "niveaux d'exigence")
        self.log_summary(len(oos_created), 'objectifs opérationnels')
        self.log_summary(len(ras_created), 'résultats attendus')
        self.log_summary(len(indicateurs_created), 'indicateurs')
        self.log_summary(len(metriques_created), 'métriques')
        self.log_summary(len(mesures_created), 'mesures')
        self.log_summary(len(operations_created), 'opérations')

        # #251 — Marquer quelques opérations comme brouillons (chip "Brouillon",
        # bordure terra-cotta, libellé italique) pour la QA visuelle. Réparti
        # sur les trois principales chaînes de plans.
        draft_codes = ['CAM-SE02', 'AR-CS01', 'REM-BA03', 'REM-TU02']
        n_drafts = Operation.objects.filter(code_operation__in=draft_codes).update(statut='draft')
        if n_drafts:
            self.log_item('mis à jour', f"{n_drafts} opération(s) marquée(s) en brouillon")

        # =====================================================================
        # #523 — Démonstration des boutons « Je n'ai pas de … »
        # Enjeu dédié sur un plan EN BROUILLON (Lac de Remoray) → arborescence
        # éditable, donc les boutons #523 sont réellement visibles. Illustre :
        #  - le RÉSULTAT du bouton : éléments avec le libellé placeholder « Non défini »
        #    (facteur, pression, NE, RA, indicateurs d'état et de pression) ;
        #  - les BRANCHES VIDES où le bouton « Je n'ai pas de … » s'affiche
        #    (facteur sans pression, OLT sans niveau d'exigence).
        # =====================================================================
        if plan_remoray and cat_enjeu:
            nd = 'Non défini'  # libellé placeholder (identique à enjeux.undefined.label)

            demo_enjeu, created = Enjeu.objects.update_or_create(
                id_pg=plan_remoray,
                libelle='Démonstration des boutons « Je n\'ai pas de … » (#523)',
                defaults={
                    'id_categorie': cat_enjeu,
                    'intitule_court': 'Démo « Non défini »',
                    'rang': 3,
                    'id_importance': priorite_3,
                    'categorie_ecologique': True,
                    'habitat': True,
                    'etat_enjeu': 'Enjeu de démonstration (#523) : illustre les placeholders '
                                  '« Non défini » et les branches encore vides où le bouton '
                                  '« Je n\'ai pas de … » s\'affiche.',
                    'description': 'Plan en brouillon → arborescence éditable, boutons #523 visibles.',
                    'id_utilisateur_ajout': admin,
                }
            )
            enjeux_created.append(demo_enjeu)
            self.log_item('créé' if created else 'mis à jour', f'Enjeu: {demo_enjeu.intitule_court}')

            # Facteur « Non défini » + pression « Non défini » (résultat des boutons)
            demo_fi, _ = self._upsert_facteur(
                id_enjeu=demo_enjeu, libelle=nd,
                defaults={'id_utilisateur_ajout': admin}
            )
            facteurs_created.append(demo_fi)
            demo_p, _ = Pression.objects.update_or_create(
                id_facteur_influence=demo_fi, libelle=nd,
                defaults={'id_utilisateur_ajout': admin}
            )
            pressions_created.append(demo_p)

            # Facteur réel SANS pression → bouton « Je n'ai pas de pression » visible
            demo_fi_empty, _ = self._upsert_facteur(
                id_enjeu=demo_enjeu,
                libelle='Facteur sans pression (branche vide — démo bouton)',
                defaults={'id_utilisateur_ajout': admin}
            )
            facteurs_created.append(demo_fi_empty)

            # OLT réel → NE « Non défini » → indicateur d'état « Non défini »
            demo_olt, _ = ObjectifLongTerme.objects.update_or_create(
                id_enjeu=demo_enjeu, libelle='OLT de démonstration',
                defaults={'id_utilisateur_ajout': admin}
            )
            olts_created.append(demo_olt)
            demo_ne, _ = NiveauExigence.objects.update_or_create(
                id_olt=demo_olt, libelle=nd,
                defaults={'id_utilisateur_ajout': admin}
            )
            nes_created.append(demo_ne)
            demo_ind_etat, _ = Indicateur.objects.update_or_create(
                id_ne=demo_ne, nom_indicateur=nd,
                defaults={
                    'type_indicateur': type_ind_etat,
                    'est_standardise': False,
                    'id_utilisateur_ajout': admin,
                }
            )
            indicateurs_created.append(demo_ind_etat)

            # OLT réel SANS NE → bouton « Je n'ai pas de niveau d'exigence » visible
            ObjectifLongTerme.objects.update_or_create(
                id_enjeu=demo_enjeu,
                libelle='OLT sans niveau d\'exigence (branche vide — démo bouton)',
                defaults={'id_utilisateur_ajout': admin}
            )

            # OO réel (lié à la pression « Non défini ») → RA « Non défini »
            # → indicateur de pression « Non défini »
            demo_oo, _ = self._upsert_oo(
                ancre=demo_p,
                libelle='OO de démonstration (#523)',
                defaults={'id_utilisateur_ajout': admin}
            )
            demo_oo.pressions.add(demo_p)
            oos_created.append(demo_oo)
            demo_ra, _ = ResultatAttendu.objects.update_or_create(
                id_oo=demo_oo, libelle=nd,
                defaults={'id_utilisateur_ajout': admin}
            )
            ras_created.append(demo_ra)
            demo_ind_p, _ = Indicateur.objects.update_or_create(
                id_resultat_attendu=demo_ra, nom_indicateur=nd,
                defaults={
                    'type_indicateur': type_ind_pression,
                    'est_standardise': False,
                    'id_utilisateur_ajout': admin,
                }
            )
            indicateurs_created.append(demo_ind_p)
            self.log_item('créé' if created else 'mis à jour',
                          'Démo #523 « Non défini » (plan Lac de Remoray, brouillon)')

        # ==================== #552 — DÉMO ÉLÉMENT PARTAGÉ ====================
        # Partage un facteur d'influence entre deux enjeux d'un même plan en
        # brouillon : le facteur (et tout son sous-arbre) devient une ENTITÉ
        # UNIQUE affichée sous les deux enjeux. Sert de support de démonstration
        # de la fonctionnalité « Lier » (#552) pour la recette.
        self._seed_shared_facteur_demo(plans, enjeux_created)
        # #953 — sous ce facteur partagé, une pression propre à un seul enjeu.
        self._seed_pression_par_enjeu_demo(plans)

        # ==================== #585 — DÉMO ÉLÉMENTS PARTAGÉS ====================
        # Même intention que ci-dessus, pour les trois relations arbitrées en
        # recette sur #585 : résultat attendu ↔ plusieurs objectifs
        # opérationnels, indicateur d'état ↔ plusieurs niveaux d'exigence,
        # indicateur de pression ↔ plusieurs résultats attendus. Sans ça, la
        # recette n'a aucun exemple d'élément partagé sous la main pour ces
        # branches — seul le facteur d'influence (#552) en avait un.
        self._seed_shared_ra_demo(plans)
        self._seed_shared_ne_demo(plans)
        self._seed_shared_indicateur_demo(plans)

        # #763 — suivis conformes à la règle #715 (action CS, même type), sur
        # les seules actions des plans du jeu d'essai : une instance de recette
        # porte aussi les plans de vrais utilisateurs, que le seed ne touche pas.
        plans_seed = {p.pk for p in plans}
        aligner_suivis_sur_actions(Operation.objects.filter(pk__in=[
            op.pk for op in Operation.objects.filter(id_suivi__isnull=False)
            .exclude(code_operation__startswith='CAM-VENT-')
            if getattr(op.get_plan_de_gestion(), 'pk', None) in plans_seed
        ]), self)

        result = {
            'enjeux': enjeux_created,
            'fcr': fcr_created,
            'responsabilites': responsabilites_created
        }
        self.context.set('enjeux', result)
        return result

    def _seed_shared_facteur_demo(self, plans, enjeux_created) -> None:
        """#552 — Lie un facteur d'un enjeu à un second enjeu du même plan
        brouillon, pour disposer d'un exemple d'élément partagé en base."""
        enjeux_by_plan = defaultdict(list)
        for e in enjeux_created:
            enjeux_by_plan[e.id_pg_id].append(e)

        for plan in plans:
            if getattr(plan, 'statut', None) != 'draft':
                continue
            plan_enjeux = enjeux_by_plan.get(plan.pk, [])
            if len(plan_enjeux) < 2:
                continue
            source_enjeu, target_enjeu = plan_enjeux[0], plan_enjeux[1]
            facteur = FacteurInfluence.objects.filter(enjeux=source_enjeu).first()
            if facteur is None:
                continue
            # #953 — le facteur peut être porté par plusieurs lignes du même
            # groupe (pressions propres à un enjeu) : c'est le groupe qui dit
            # s'il est déjà sous l'enjeu, pas la seule ligne de départ.
            if CorFacteurEnjeu.objects.filter(
                id_facteur_influence__groupe=facteur.groupe, id_enjeu=target_enjeu
            ).exists():
                self.log_item('déjà', f'Facteur partagé « {facteur.libelle} » (#552)')
                return
            max_ordre = CorFacteurEnjeu.objects.filter(
                id_enjeu=target_enjeu
            ).aggregate(m=Max('ordre'))['m']
            CorFacteurEnjeu.objects.create(
                id_facteur_influence=facteur, id_enjeu=target_enjeu,
                ordre=(max_ordre + 1) if max_ordre is not None else 0,
            )
            self.log_item(
                'créé',
                f'Facteur « {facteur.libelle} » partagé entre 2 enjeux (#552)',
            )
            return

    #: #953 — pression de démonstration, propre à un seul enjeu du facteur partagé.
    PRESSION_PROPRE_A_UN_ENJEU = 'Abreuvement direct du bétail dans les mares'

    def _seed_pression_par_enjeu_demo(self, plans) -> None:
        """#953 — Sous le facteur partagé entre deux enjeux (#552), une pression
        qui n'apparaît que sous le premier : le facteur garde son intitulé sous
        les deux, ses autres pressions restent communes."""
        from django.db.models import Count

        from apps.plans import facteur_variantes

        for plan in self._draft_plans(plans):
            if Pression.objects.filter(
                libelle=self.PRESSION_PROPRE_A_UN_ENJEU,
                id_facteur_influence__enjeux__id_pg=plan,
            ).exists():
                self.log_item('déjà', 'Pression propre à un enjeu sous un facteur partagé (#953)')
                return
            facteur = (
                FacteurInfluence.objects.filter(enjeux__id_pg=plan)
                .annotate(nb_enjeux=Count('enjeux')).filter(nb_enjeux__gt=1)
                .order_by('pk').first())
            if facteur is None:
                continue
            premier = (CorFacteurEnjeu.objects.filter(id_facteur_influence=facteur)
                       .order_by('id_enjeu_id').first())
            dernier = max(
                [ordre for _pk, ordre in facteur_variantes.pressions_ordonnees(facteur)], default=-1)
            pression = Pression.objects.create(
                id_facteur_influence=facteur,
                libelle=self.PRESSION_PROPRE_A_UN_ENJEU,
                description="Pression de démonstration : elle ne concerne qu'un des enjeux du facteur.",
                ordre=dernier + 1,
                id_utilisateur_ajout=facteur.id_utilisateur_ajout,
            )
            facteur_variantes.repartir(
                pression, facteur, [premier.id_enjeu_id], facteur.id_utilisateur_ajout)
            self.log_item(
                'créé',
                f'Pression « {pression.libelle} » sous un seul des enjeux de '
                f'« {facteur.libelle} » (#953)',
            )
            return

    def _draft_plans(self, plans):
        """Plans en brouillon — les seuls où le partage est modifiable (#248)."""
        return [p for p in plans if getattr(p, 'statut', None) == 'draft']

    def _seed_shared_ra_demo(self, plans) -> None:
        """#585 — Partage un résultat attendu entre deux objectifs opérationnels
        d'un même plan brouillon, pour disposer d'un exemple en base.

        C'est la MÊME entité qui apparaît sous les deux objectifs : ses
        indicateurs suivent, et le bouton « retirer de cet objectif » n'est
        proposé que sous l'objectif de partage (jamais sous le porteur).
        """
        for plan in self._draft_plans(plans):
            oos = list(
                ObjectifOperationnel.objects
                .filter(pressions__id_facteur_influence__enjeux__id_pg=plan)
                .distinct().order_by('pk')
            )
            if len(oos) < 2:
                continue
            # Porteur = le premier objectif qui porte un résultat attendu (le
            # premier du plan n'en a pas toujours : le partage n'était alors
            # jamais créé) ; cible = un autre objectif du même plan.
            ra = (ResultatAttendu.objects.filter(id_oo__in=oos)
                  .order_by('id_oo_id', 'pk').first())
            if ra is None:
                continue
            porteur = ra.id_oo
            cible = next(o for o in oos if o.pk != porteur.pk)
            if CorRaOo.objects.filter(id_ra=ra, id_oo=cible).exists():
                self.log_item('déjà', f'Résultat attendu partagé « {ra.libelle} » (#585)')
                return
            max_ordre = CorRaOo.objects.filter(id_oo=cible).aggregate(m=Max('ordre'))['m']
            CorRaOo.objects.create(
                id_ra=ra, id_oo=cible,
                ordre=(max_ordre + 1) if max_ordre is not None else 0,
            )
            self.log_item(
                'créé',
                f'Résultat attendu « {ra.libelle} » partagé entre 2 objectifs (#585)',
            )
            return

    def _seed_shared_ne_demo(self, plans) -> None:
        """#963 — Partage un niveau d'exigence entre deux objectifs à long
        terme de deux enjeux différents d'un même plan brouillon.

        Le bouton « Retirer de cet objectif à long terme » n'apparaît que sous
        l'OLT d'accueil (jamais sous le porteur).
        """
        for plan in self._draft_plans(plans):
            ne = (NiveauExigence.objects.filter(id_olt__id_enjeu__id_pg=plan)
                  .order_by('id_olt__id_enjeu_id', 'id_olt_id', 'pk').first())
            if ne is None:
                continue
            cible = (ObjectifLongTerme.objects.filter(id_enjeu__id_pg=plan)
                     .exclude(id_enjeu_id=ne.id_olt.id_enjeu_id).order_by('pk').first())
            if cible is None:
                continue
            if CorNeOlt.objects.filter(id_ne=ne, id_olt=cible).exists():
                self.log_item('déjà', f'Niveau d\'exigence partagé « {ne.libelle} » (#963)')
                return
            max_ordre = CorNeOlt.objects.filter(id_olt=cible).aggregate(m=Max('ordre'))['m']
            CorNeOlt.objects.create(
                id_ne=ne, id_olt=cible,
                ordre=(max_ordre + 1) if max_ordre is not None else 0,
            )
            self.log_item(
                'créé',
                f'Niveau d\'exigence « {ne.libelle} » partagé entre 2 objectifs à long terme (#963)',
            )
            return

    def _seed_shared_indicateur_demo(self, plans) -> None:
        """#585 — Partage un indicateur d'état entre deux niveaux d'exigence et
        un indicateur de pression entre deux résultats attendus.

        Les deux branches sont seedées séparément : ce sont deux relations
        distinctes, chacune avec sa table de liaison, et la recette doit pouvoir
        vérifier les deux. Le partage se fait toujours entre parents de MÊME
        nature — un indicateur d'état n'a rien à faire sous un résultat attendu.

        Chaque branche parcourt les plans jusqu'à en trouver un qui a la
        structure voulue : tous les plans brouillon n'ont pas deux niveaux
        d'exigence ni deux résultats attendus dont le premier porte un
        indicateur.
        """
        etat_fait = pression_fait = False

        for plan in self._draft_plans(plans):
            if etat_fait and pression_fait:
                return

            # --- Branche état : indicateur ↔ niveaux d'exigence ---
            if not etat_fait:
                nes = list(
                    NiveauExigence.objects
                    .filter(id_olt__id_enjeu__id_pg=plan).distinct().order_by('pk')
                )
                ind = Indicateur.objects.filter(id_ne=nes[0]).first() if len(nes) >= 2 else None
                if ind is not None:
                    if CorIndicateurNe.objects.filter(
                        id_indicateur=ind, id_ne=nes[1]
                    ).exists():
                        self.log_item(
                            'déjà',
                            f'Indicateur d\'état partagé « {ind.nom_indicateur} » (#585)',
                        )
                    else:
                        max_ordre = CorIndicateurNe.objects.filter(
                            id_ne=nes[1]
                        ).aggregate(m=Max('ordre'))['m']
                        CorIndicateurNe.objects.create(
                            id_indicateur=ind, id_ne=nes[1],
                            ordre=(max_ordre + 1) if max_ordre is not None else 0,
                        )
                        self.log_item(
                            'créé',
                            f'Indicateur d\'état « {ind.nom_indicateur} » partagé '
                            f'entre 2 niveaux d\'exigence (#585)',
                        )
                    etat_fait = True

            # --- Branche pression : indicateur ↔ résultats attendus ---
            if not pression_fait:
                ras = list(
                    ResultatAttendu.objects
                    .filter(id_oo__pressions__id_facteur_influence__enjeux__id_pg=plan)
                    .distinct().order_by('pk')
                )
                ind_p = (
                    Indicateur.objects.filter(id_resultat_attendu=ras[0]).first()
                    if len(ras) >= 2 else None
                )
                if ind_p is not None:
                    if CorIndicateurRa.objects.filter(
                        id_indicateur=ind_p, id_resultat_attendu=ras[1]
                    ).exists():
                        self.log_item(
                            'déjà',
                            f'Indicateur de pression partagé « {ind_p.nom_indicateur} » (#585)',
                        )
                    else:
                        max_ordre = CorIndicateurRa.objects.filter(
                            id_resultat_attendu=ras[1]
                        ).aggregate(m=Max('ordre'))['m']
                        CorIndicateurRa.objects.create(
                            id_indicateur=ind_p, id_resultat_attendu=ras[1],
                            ordre=(max_ordre + 1) if max_ordre is not None else 0,
                        )
                        self.log_item(
                            'créé',
                            f'Indicateur de pression « {ind_p.nom_indicateur} » partagé '
                            f'entre 2 résultats attendus (#585)',
                        )
                    pression_fait = True

    def reset(self) -> int:
        """
        Supprime les enjeux, FCR, facteurs d'influence, pressions,
        OLTs, niveaux d'exigence et responsabilités de test.

        Returns:
            Nombre total d'éléments supprimés
        """
        count = 0
        count += OperationAnneeOrganisme.objects.all().delete()[0]
        count += FinanceOperation.objects.all().delete()[0]
        count += OperationAnnee.objects.all().delete()[0]
        count += CorOperationSite.objects.all().delete()[0]
        count += Operation.objects.all().delete()[0]
        count += SuiviInventaire.objects.all().delete()[0]
        count += Protocole.objects.all().delete()[0]
        count += Mesure.objects.all().delete()[0]
        count += Metrique.objects.all().delete()[0]
        count += CorIndicateurGeologie.objects.all().delete()[0]
        count += Indicateur.objects.all().delete()[0]
        count += ResultatAttendu.objects.all().delete()[0]
        count += ObjectifOperationnel.objects.all().delete()[0]
        count += NiveauExigence.objects.all().delete()[0]
        count += ObjectifLongTerme.objects.all().delete()[0]
        count += Pression.objects.all().delete()[0]
        count += FacteurInfluence.objects.all().delete()[0]
        count += CorResponsabiliteEnjeu.objects.all().delete()[0]
        count += CorResponsabiliteTaxon.objects.all().delete()[0]
        count += CorResponsabiliteHabitat.objects.all().delete()[0]
        count += CorResponsabiliteGeologie.objects.all().delete()[0]
        count += CorEnjeuTaxon.objects.all().delete()[0]
        count += CorEnjeuHabitat.objects.all().delete()[0]
        count += CorEnjeuGeologie.objects.all().delete()[0]
        count += Responsabilite.objects.all().delete()[0]
        count += Enjeu.objects.all().delete()[0]
        return count

    def get_dry_run_summary(self) -> List[str]:
        """
        Résumé des éléments qui seraient créés.

        Returns:
            Liste des lignes du résumé
        """
        return [
            '\nEnjeux (19):',
            '  - Camargue: 5 enjeux (hab. humides, flamant rose, activités trad., hydraulique, cistude)',
            '  - Aiguilles Rouges: 5 enjeux (pelouses alpines, zones humides, tétras-lyre, fréquentation, géol. glaciaire)',
            '  - Vercors-Écrins: 3 enjeux (corridors, grands rapaces, géol. karstique)',
            '  - Lac de Remoray: 6 enjeux (qualité eaux, tourbières, balbuzard, prairies, EEE, géol. moraines)',
            '\nFCR (8):',
            '  - Camargue: 2 FCR (connaissance, partenariats)',
            '  - Aiguilles Rouges: 2 FCR (moyens, climat)',
            '  - Vercors-Écrins: 2 FCR (coordination, sensibilisation)',
            '  - Lac de Remoray: 2 FCR (suivi hydro., intégration territoriale)',
            '\nResponsabilités (12):',
            '  - Camargue: 3 (faune nationale, habitat régional, faune internationale)',
            '  - Aiguilles Rouges: 4 (flore régionale, faune locale, faune régionale, géologie locale)',
            '  - Vercors: 3 (rapaces national, habitat régional, géologie régionale)',
            '  - Lac de Remoray: 2 (faune régionale, habitat national)',
            "\nFacteurs d'influence (10):",
            "  - Camargue/Hab. humides: 2 (régime hydrologique, urbanisation)",
            "  - Camargue/Flamant: 1 (fréquentation touristique)",
            "  - Aiguilles Rouges/Pelouses: 2 (changement climatique, surfréquentation)",
            "  - Aiguilles Rouges/Tétras-lyre: 1 (activités hivernales)",
            "  - Remoray/Qualité eaux: 1 (activités agricoles)",
            "  - Remoray/Tourbières: 1 (assèchement)",
            "\nPressions (~14):",
            "  - Endiguement, pompages, extension zones bâties",
            "  - Dérangement nidification, bruit nautique",
            "  - Remontée limite forestière, érosion sentiers",
            "  - Dérangement hivernal tétras",
            "  - Lessivage engrais, effluents élevage",
            "  - Drainage historique",
            '\nLiens taxons: 9 (flamant, cistude, tétras, gypaète, aigle, balbuzard, droséra, renouée)',
            'Liens habitats: 13 (lagunes, prés-salés, sansouires, pelouses, tourbières, prairies, lacs)',
            'Liens géologie: 7 (granite Mont-Blanc, éclogites lac Cornu, escarpements Archiane, faille Sassenage, moraine Joux, reculée Chalain, pertes Doubs)',
            '\nObjectifs à long terme (10):',
            '  - Camargue: 3 (hydrologie, population flamant, connectivité cistude)',
            '  - Aiguilles Rouges: 3 (stations relictuelles, fréquentation, tétras)',
            '  - Vercors: 1 (noyaux rapaces)',
            '  - Remoray: 3 (état éco lac, hydrologie tourbières, quiétude balbuzard)',
            "\nNiveaux d'exigence (10):",
            '  - Camargue: 4 (surface 70%, débit 90%, reproduction flamant, sites cistude)',
            '  - Aiguilles Rouges: 3 (stations, érosion 50%, démographie tétras)',
            '  - Vercors: 2 (couples gypaète, reproduction)',
            '  - Remoray: 1 (phosphore < 20 µg/L, piézométrie tourbières)',
            '\nObjectifs opérationnels (6):',
            '  - Camargue/Hab. humides: 2 (gestion hydraulique, régulation urbanisation)',
            '  - Remoray/Tourbières: 2 (piézométrie, restauration végétation)',
            '  - Remoray/Qualité eaux: 1 (réduction nutriments agricoles)',
            '  - Remoray/EEE: 1 (contenir Renouée du Japon)',
            '\nRésultats attendus (9):',
            '  - Camargue OO1: 2 (restauration vannes, suivi piézométrique)',
            '  - Camargue OO2: 1 (cartographie pression urbaine)',
            '  - Remoray OO Tourbières 1: 2 (piézométrie stable, drains neutralisés)',
            '  - Remoray OO Tourbières 2: 1 (recouvrement sphaignes)',
            '  - Remoray OO Qualité: 2 (phosphore < 80 kg/an, conventions agricoles)',
            '  - Remoray OO EEE: 1 (surface Renouée réduite 50%)',
            '\nIndicateurs (5 NE + 6 pression OO):',
            '  - Camargue: 3 (surface habitats [état], reproduction flamant [état], pression débit [pression])',
            '  - Aiguilles Rouges: 2 (stations arctico-alpines [état], quiétude tétras [réponse])',
            '  - Remoray OO: 6 indicateurs de pression (piézo, drains, colonisation, phosphore, conventions, Renouée)',
            '\nMétriques (6 NE + 6 pression OO):',
            '  - NE: % surface bon état, végétation halophile, ratio jeunes/couples, jours sous débit min, etc.',
            '  - OO: amplitude piézo, % drains actifs, recouvrement ligneux, flux phosphore, exploitations, repousse',
            '\nMesures (8 NE + 6 pression OO):',
            '  - NE: 2 mesures par métrique (campagnes 2022-2024)',
            '  - OO: 1 mesure par métrique pression (2023)',
            '\nOpérations (20):',
            '  - Camargue: 4 (restauration hydraulique, suivi carto, régulation fréquentation, quotas prélèvement)',
            '  - Aiguilles Rouges: 3 (inventaire placettes, mise en défens, sensibilisation)',
            '  - Remoray NE: 7 (prélèvements eau, diagnostic agricole, conventions fauche, arrachage renouée, étude hydro, ...)',
            '  - Remoray OO: 6 (bouchage drains, suivi piézo, débroussaillage, suivi phosphore, conventions agricoles, arrachage Renouée)',
            '  - Dont 1 opération multi-indicateurs (phosphore + nutriments)',
        ]
