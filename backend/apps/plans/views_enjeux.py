"""
Vues API REST pour les Enjeux, FCR et Responsabilités.
"""
from django.db import transaction
from django.db.models import Q, Prefetch, Max
from django.shortcuts import get_object_or_404

from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from .models_enjeux import (
    Enjeu, FacteurInfluence, Pression, Responsabilite,
    ObjectifLongTerme, NiveauExigence,
    ObjectifOperationnel, ResultatAttendu,
    CorEnjeuTaxon, CorEnjeuHabitat, CorEnjeuGeologie, CorEnjeuFichier,
    CorFacteurEnjeu, CorNeOlt, CorOoEnjeu, CorPressionFacteur, CorRaOo, pressions_du_facteur,
    CorResponsabiliteTaxon, CorResponsabiliteHabitat, CorResponsabiliteGeologie
)
from .models import PlanGestion
from apps.users.models import Site
from .serializers_enjeux import (
    EnjeuListSerializer, EnjeuDetailSerializer, EnjeuCreateSerializer,
    FacteurInfluenceSerializer, FacteurInfluenceListSerializer, FacteurInfluenceCreateSerializer,
    FacteurDetacherSerializer,
    PressionSerializer, PressionCreateSerializer, PressionRepartirSerializer,
    ObjectifLongTermeSerializer, ObjectifLongTermeListSerializer, ObjectifLongTermeCreateSerializer,
    NiveauExigenceSerializer, NiveauExigenceCreateSerializer,
    ObjectifOperationnelSerializer, ObjectifOperationnelListSerializer, ObjectifOperationnelCreateSerializer,
    ResultatAttenduSerializer, ResultatAttenduCreateSerializer,
    ResponsabiliteListSerializer, ResponsabiliteDetailSerializer, ResponsabiliteCreateSerializer,
    CorEnjeuTaxonSerializer, CorEnjeuHabitatSerializer, CorEnjeuFichierSerializer
)
from apps.users.permissions import IsReferent, IsSuperAdmin, IsAdminOrganisme
from .permissions import CanModifyOnlyDraftPlan, IsReferentOrReadOnly, PeutEcrireLePlan, PeutGererLeSite
from .access import assert_plan_access, plan_scope_q, scope_by_plan
from . import facteur_variantes
from .exploration import LectureExplorationMixin
from .suivi_porte import (
    SuppressionSansPerteDeSuiviMixin, confirmation_donnee, refuser_si_suivi,
    supprimer_sans_orphelines,
)
from .filters_enjeux import EnjeuFilter, ResponsabiliteFilter
from .reorder import do_reorder


def payload_enjeux_du_plan(plan, enjeux, contexte_base=None):
    """
    Réponse de `enjeux/by-plan/{id}` — l'arborescence complète d'un plan.

    Partagée entre la vue et la publication vers le hub (`apps.search.ecrans`,
    #683) : ce que lit un plan distant doit être exactement ce que sert l'API
    locale, sinon les écrans réels divergent selon la provenance.

    :param enjeux: queryset d'enjeux du plan, déjà muni des prefetch profonds
        (`EnjeuViewSet._with_deep_prefetch`).
    """
    # Séparer enjeux et FCR. Pas de `.filter()` chaîné après — chaque
    # `.filter()` recommencerait l'évaluation des prefetch. On évalue une
    # seule fois et on partitionne en Python.
    enjeux_all = list(enjeux.order_by('id_enjeu'))
    enjeux_list = [e for e in enjeux_all if e.id_categorie and e.id_categorie.mnemonique == 'ENJEU']
    fcr_list = [e for e in enjeux_all if e.id_categorie and e.id_categorie.mnemonique == 'FCR']

    # #228 / 2026-05-12 — Pré-calcul du code d'affichage de toutes les
    # actions du plan (préfixe 2 lettres + rang), passé via context aux
    # serializers d'opération nichés dans EnjeuDetailSerializer. Évite
    # de recalculer le mapping pour chaque opération individuellement.
    from .serializers_operations import compute_operation_codes_for_plan
    from .serializers_enjeux import compute_oo_numeros_for_plan
    operation_codes = compute_operation_codes_for_plan(plan.pk)
    # #552 — numéro d'affichage plan-wide des OO (identique sous tous leurs
    # enjeux), calculé une fois et passé via context comme les codes d'action.
    oo_numeros = compute_oo_numeros_for_plan(plan.pk)
    ctx = {
        **(contexte_base or {}),
        'operation_codes': operation_codes,
        'oo_numeros': oo_numeros,
    }

    return {
        'plan_id': plan.pk,
        'plan_nom': plan.nom,
        'plan_slug': plan.slug,
        'plan_statut': plan.statut,
        'enjeux': EnjeuDetailSerializer(enjeux_list, many=True, context=ctx).data,
        'fcr': EnjeuDetailSerializer(fcr_list, many=True, context=ctx).data,
        'total_enjeux': len(enjeux_list),
        'total_fcr': len(fcr_list),
    }


class EnjeuViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Enjeux et FCR.

    Fonctionnalités:
    - CRUD complet avec permissions
    - Filtres par plan, catégorie, priorité
    - Recherche textuelle
    - Actions pour ajouter/supprimer des taxons, habitats

    Endpoints:
    - GET /api/plans/enjeux/ - Liste des enjeux/FCR
    - GET /api/plans/enjeux/{id}/ - Détail d'un enjeu/FCR
    - POST /api/plans/enjeux/ - Créer un enjeu/FCR
    - PATCH /api/plans/enjeux/{id}/ - Modifier un enjeu/FCR
    - DELETE /api/plans/enjeux/{id}/ - Supprimer un enjeu/FCR
    - GET /api/plans/enjeux/by-plan/{plan_id}/ - Enjeux d'un plan
    - POST /api/plans/enjeux/{id}/add_taxon/ - Ajouter un taxon
    - DELETE /api/plans/enjeux/{id}/remove_taxon/{cd_nom}/ - Supprimer un taxon
    - POST /api/plans/enjeux/{id}/add_habitat/ - Ajouter un habitat
    - DELETE /api/plans/enjeux/{id}/remove_habitat/{cd_hab}/ - Supprimer un habitat
    """

    # #263 — Perf : le queryset de base est minimal (select_related sur
    # les FKs directs). Les prefetch profonds (FI/OO/OLT/NE/RA/Ind/Met/Op)
    # sont construits à la volée dans `_with_deep_prefetch()` pour éviter
    # le partage d'état mutable entre requêtes.
    queryset = Enjeu.objects.select_related(
        'id_pg', 'id_categorie', 'id_categorie_fcr', 'id_importance',
        'id_utilisateur_ajout', 'id_utilisateur_maj'
    ).prefetch_related('taxons', 'habitats', 'geologies', 'objets_geologiques', 'fichiers')

    @classmethod
    def _build_deep_prefetches(cls):
        """Construit la liste de `Prefetch` profonds pour l'arborescence
        Enjeu → FI/Pression/OO/RA et Enjeu → OLT/NE → Indicateur/Métrique/Opération.

        Les FKs accédés par les serializers (createur, types, priorités…) sont
        passés en `select_related` sur la queryset interne du Prefetch, ce qui
        permet à chaque `obj.id_xxx` dans le serializer d'utiliser le cache
        sans déclencher de requête.
        """
        from django.db.models import Prefetch
        from .models_enjeux import (
            FacteurInfluence, Pression, ObjectifLongTerme, NiveauExigence,
            ObjectifOperationnel, ResultatAttendu,
        )
        from .models_indicateurs import Indicateur, Metrique, Mesure
        from .models_operations import (
            Fonction,
            Operation, OperationAnnee, OperationAnneeOrganisme, FinanceOperation,
            OperationAnneeRH, RealisationOperationAnneeRH,
        )

        # #560 — La chaîne RH est sérialisée sous chaque année d'opération
        # (`OperationAnneeSerializer.rh_lignes` + réalisations). Chaque ligne lit
        # `id_poste.libelle`, une PROPRIÉTÉ calculée qui parcourt
        # `poste.fonctions → fonction`. Sans préchargement, une seule page
        # « suivi des actions » d'un plan complet générait des milliers de
        # requêtes (poste + cor_poste_fonction + t_fonctions PAR ligne RH) et
        # ~7 s de latence. On précharge poste, organisme et fonctions pour que
        # la propriété `libelle` tape le cache.
        # #633 — le type de poste étant une nomenclature, on la charge avec la
        # fonction : sans cela chaque ligne RH la relirait une par une.
        poste_prefetch = Prefetch(
            'id_poste__fonctions__id_fonction',
            queryset=Fonction.objects.select_related('id_type_poste'),
        )
        op_annee_rh_qs = OperationAnneeRH.objects.select_related(
            'id_poste', 'id_poste__id_organisme', 'id_organisme',
        ).prefetch_related(poste_prefetch)
        real_rh_qs = RealisationOperationAnneeRH.objects.select_related(
            'id_poste', 'id_poste__id_organisme', 'id_organisme',
        ).prefetch_related(poste_prefetch)

        op_annee_organisme_qs = OperationAnneeOrganisme.objects.select_related(
            'id_organisme',
            # ventilation réalisée par organisme (reverse OneToOne)
            'realisation',
        )
        finance_qs = FinanceOperation.objects.select_related('id_categorie')

        op_qs = Operation.objects.select_related(
            'id_priorite', 'id_type_action',
            'id_categorie_action_reserve', 'id_utilisateur_ajout',
            # #355 — surcharge manuelle du niveau global (reverse OneToOne)
            'realisation_globale', 'realisation_globale__id_niveau_realisation',
        ).prefetch_related(
            # #452 — grille (score_blocks) + type/format lus par get_metriques,
            # sinon un N+1 par métrique d'action.
            Prefetch('metriques', queryset=Metrique.objects.select_related(
                'id_indicateur', 'id_indicateur__type_indicateur',
                'type_metrique', 'format_metrique',
            ).prefetch_related('score_blocks')),
            'sites',
            Prefetch(
                'operation_annees',
                # #355 — réalisation annuelle + niveau pour le calcul du statut global
                queryset=OperationAnnee.objects.select_related(
                    'realisation', 'realisation__id_niveau_realisation',
                ).prefetch_related(
                    Prefetch('organismes', queryset=op_annee_organisme_qs),
                    # #560 — lignes RH prévisionnelles et réalisées (voir note ci-dessus)
                    Prefetch('rh_lignes', queryset=op_annee_rh_qs),
                    Prefetch('realisation__rh_lignes', queryset=real_rh_qs),
                ),
            ),
            Prefetch('finances', queryset=finance_qs),
        )

        metrique_qs = Metrique.objects.select_related(
            'type_metrique', 'id_indicateur', 'id_utilisateur_ajout',
        ).prefetch_related(
            # createur_nom lit `id_utilisateur_ajout.get_full_name` sur chaque
            # mesure → select_related pour éviter un N+1 par mesure (tableau de bord).
            Prefetch('mesures', queryset=Mesure.objects.select_related('id_utilisateur_ajout')),
            'score_blocks',
            Prefetch('operations', queryset=op_qs),
        )

        indicateur_qs = Indicateur.objects.select_related(
            'type_indicateur', 'id_utilisateur_ajout',
            # #518 — surcharge manuelle de l'évaluation globale (#356), lue par
            # la colonne « Global » du tableau de bord (reverse OneToOne).
            'realisation_globale',
        ).exclude(
            # #477 — les indicateurs de RÉPONSE sont propres à une action (créés
            # via la fiche action, rattachés au même NE/RA pour le contexte) et ne
            # doivent JAMAIS apparaître comme des indicateurs autonomes dans
            # l'arborescence de l'enjeu ni dans le tableau de bord (où ils
            # s'affichaient à tort comme « Indicateur d'état/pression »). Ils
            # restent gérés à part via la fiche action et l'onglet « Réponse ».
            type_indicateur__mnemonique='REPONSE',
        ).prefetch_related(
            # `Indicateur` n'a QUE `geologies` (via `CorIndicateurGeologie`). `taxons` et
            # `habitats` n'existent que sur `Enjeu` et `Responsabilite` : les précharger ici
            # levait `AttributeError: Cannot find 'taxons' on Indicateur object` et renvoyait
            # un 500. Le bug restait latent car Django n'évalue les préchargements que si le
            # queryset ramène au moins une ligne — il ne se déclenchait donc que sur un plan
            # ayant au moins un indicateur non-RÉPONSE.
            'geologies',
            # #518 — overrides manuels du score par année (tableau de bord)
            'annual_mesures',
            # #585 — parents de partage, lus par `ne_ids` / `ra_ids` (badge
            # « lié à plusieurs … »). Sans préchargement, deux requêtes par
            # indicateur de l'arborescence.
            'niveaux_exigence',
            'resultats_attendus',
            Prefetch('metriques', queryset=metrique_qs),
            # #367 — actions rattachées directement à l'indicateur (sans métrique)
            Prefetch('operations', queryset=op_qs),
        )

        # #585 — via la liaison partagée : un indicateur lié à ce niveau /
        # résultat attendu doit apparaître sous lui, pas seulement ceux dont il
        # est porteur.
        ne_qs = NiveauExigence.objects.select_related('id_utilisateur_ajout').prefetch_related(
            Prefetch('indicateurs_partages', queryset=indicateur_qs),
            'objectifs_long_terme',  # #963 — `olt_ids` (badge « lié à plusieurs OLT »)
        )

        ra_qs = ResultatAttendu.objects.select_related('id_utilisateur_ajout').prefetch_related(
            Prefetch('indicateurs_partages', queryset=indicateur_qs),
        )

        oo_qs = ObjectifOperationnel.objects.select_related('id_utilisateur_ajout').prefetch_related(
            Prefetch(
                'pressions',
                # #552 — précharge les enjeux du facteur pour calculer
                # ``shared_enjeu_ids`` (bandeau « élément lié ») sans N+1.
                queryset=Pression.objects.select_related('id_facteur_influence').prefetch_related(
                    'id_facteur_influence__enjeux',
                    'cor_facteurs__id_facteur_influence__enjeux',  # #932
                ),
            ),
            # #585 — via la liaison partagée : un RA lié à cet objectif doit
            # apparaître sous lui, pas seulement ceux dont il est porteur.
            Prefetch('resultats_attendus_partages', queryset=ra_qs),
        )

        pression_qs = Pression.objects.select_related(
            'id_type_pression', 'id_facteur_influence', 'id_utilisateur_ajout',
        ).prefetch_related(
            Prefetch('objectifs_operationnels', queryset=oo_qs),
            'cor_facteurs', 'types_pression_complementaires',
        )
        # #932 — pressions liées au facteur (autre facteur d'origine), avec
        # le même sous-arbre.
        cor_pressions_qs = CorPressionFacteur.objects.select_related(
            'id_pression', 'id_pression__id_type_pression', 'id_pression__id_utilisateur_ajout',
        ).prefetch_related(
            Prefetch('id_pression__objectifs_operationnels', queryset=oo_qs),
            'id_pression__cor_facteurs', 'id_pression__types_pression_complementaires',
        )

        # #552 — le facteur est désormais partagé (M2M enjeux) et son ordre est
        # propre à chaque enjeu : on précharge via les lignes de liaison
        # ``cor_facteurs`` (ordonnées par ordre), en portant le sous-arbre du
        # facteur ainsi que ses enjeux (pour ``enjeu_ids``).
        cor_facteurs_qs = CorFacteurEnjeu.objects.select_related(
            'id_facteur_influence', 'id_facteur_influence__id_utilisateur_ajout',
        ).prefetch_related(
            'id_facteur_influence__enjeux',
            Prefetch('id_facteur_influence__pressions', queryset=pression_qs),
            Prefetch('id_facteur_influence__cor_pressions', queryset=cor_pressions_qs),
        ).order_by('ordre', 'id')

        olt_qs = ObjectifLongTerme.objects.select_related('id_utilisateur_ajout').prefetch_related(
            # #963 — via la liaison partagée : un NE lié à cet OLT doit
            # apparaître sous lui, pas seulement ceux dont il est porteur.
            Prefetch('niveaux_exigence_partages', queryset=ne_qs),
        )

        return [
            Prefetch('cor_facteurs', queryset=cor_facteurs_qs),
            Prefetch('objectifs_long_terme', queryset=olt_qs),
            # #337 — OO rattachés directement à l'enjeu/FCR (sans pression)
            Prefetch('objectifs_operationnels_directs', queryset=oo_qs),
            # #552 — ordre des OO propre à cet enjeu (surcharge CorOoEnjeu),
            # exposé au front via le map ``oo_ordre`` du serializer.
            'cor_oos',
        ]

    @classmethod
    def _with_deep_prefetch(cls, qs):
        """Applique les prefetch profonds à un queryset Enjeu."""
        return qs.prefetch_related(*cls._build_deep_prefetches())

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = EnjeuFilter
    search_fields = ['libelle', 'intitule_court', 'description', 'etat_enjeu']
    ordering_fields = ['rang', 'libelle', 'date_ajout', 'date_maj', 'id_enjeu']

    def get_plan_for_payload(self, data):
        """Pour le check draft à la création."""
        plan_id = data.get('id_pg')
        if not plan_id:
            return None
        try:
            return PlanGestion.objects.only('statut').get(pk=plan_id)
        except PlanGestion.DoesNotExist:
            return None
    ordering = ['id_enjeu']

    def get_serializer_class(self):
        """Choisir le serializer selon l'action."""
        if self.action == 'list':
            return EnjeuListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return EnjeuCreateSerializer
        return EnjeuDetailSerializer

    actions_exploration = ('retrieve', 'by_plan')

    def get_queryset(self):
        """Filtrer selon le périmètre de lecture du plan (#610, #683)."""
        return scope_by_plan(
            self.queryset, self.request.user, 'id_pg',
            exploration=self.lecture_exploration(),
        )

    def perform_create(self, serializer):
        """Définir l'utilisateur créateur."""
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        """Définir l'utilisateur modificateur."""
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        Réordonne les enjeux d'un plan (#249/#261).

        Payload: { "parent_id": <id_pg>, "ordered_ids": [id1, id2, ...] }
        """
        return do_reorder(self, request, parent_filter='id_pg')

    @action(detail=False, methods=['get'], url_path=r'by-plan/(?P<plan_id>\d+)')
    def by_plan(self, request, plan_id=None):
        """
        Récupérer les enjeux et FCR d'un plan spécifique.

        GET /api/plans/enjeux/by-plan/{plan_id}/
        """
        # Vérifier que le plan existe et que l'utilisateur y a accès (#610),
        # ou qu'il est validé (#683 — lecture d'exploration, réponse élaguée).
        plan = get_object_or_404(PlanGestion, id_pg=plan_id)
        assert_plan_access(request.user, plan, exploration=self.lecture_exploration())
        self.ancrer(plan)

        # #263 — Applique les prefetch profonds (Prefetch avec select_related
        # sur les FK des serializers) uniquement à cette vue, pas à toutes les
        # autres actions du ViewSet (list/retrieve restent légères).
        enjeux = self._with_deep_prefetch(self.get_queryset().filter(id_pg=plan))
        return Response(payload_enjeux_du_plan(plan, enjeux, self.get_serializer_context()))

    @action(detail=True, methods=['post'])
    def add_taxon(self, request, pk=None):
        """
        Ajouter un taxon à un enjeu.

        POST /api/plans/enjeux/{id}/add_taxon/
        Body: {"cd_nom": 123, "nom_complet": "...", "nom_vern": "..."}
        """
        enjeu = self.get_object()
        cd_nom = request.data.get('cd_nom')

        if not cd_nom:
            return Response(
                {'error': 'cd_nom est requis'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Vérifier si le taxon existe déjà
        if enjeu.taxons.filter(cd_nom=cd_nom).exists():
            return Response(
                {'error': 'Ce taxon est déjà associé à cet enjeu'},
                status=status.HTTP_400_BAD_REQUEST
            )

        taxon = CorEnjeuTaxon.objects.create(
            id_enjeu=enjeu,
            cd_nom=cd_nom,
            nom_complet=request.data.get('nom_complet', ''),
            nom_vern=request.data.get('nom_vern', '')
        )

        return Response(
            CorEnjeuTaxonSerializer(taxon).data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['delete'], url_path=r'remove_taxon/(?P<cd_nom>\d+)')
    def remove_taxon(self, request, pk=None, cd_nom=None):
        """
        Supprimer un taxon d'un enjeu.

        DELETE /api/plans/enjeux/{id}/remove_taxon/{cd_nom}/
        """
        enjeu = self.get_object()
        deleted, _ = enjeu.taxons.filter(cd_nom=cd_nom).delete()

        if deleted:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(
            {'error': 'Taxon non trouvé'},
            status=status.HTTP_404_NOT_FOUND
        )

    @action(detail=True, methods=['post'])
    def add_habitat(self, request, pk=None):
        """
        Ajouter un habitat à un enjeu.

        POST /api/plans/enjeux/{id}/add_habitat/
        Body: {"cd_hab": "1234", "lb_hab_fr": "..."}
        """
        enjeu = self.get_object()
        cd_hab = request.data.get('cd_hab')

        if not cd_hab:
            return Response(
                {'error': 'cd_hab est requis'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if enjeu.habitats.filter(cd_hab=cd_hab).exists():
            return Response(
                {'error': 'Cet habitat est déjà associé à cet enjeu'},
                status=status.HTTP_400_BAD_REQUEST
            )

        habitat = CorEnjeuHabitat.objects.create(
            id_enjeu=enjeu,
            cd_hab=cd_hab,
            lb_hab_fr=request.data.get('lb_hab_fr', '')
        )

        return Response(
            CorEnjeuHabitatSerializer(habitat).data,
            status=status.HTTP_201_CREATED
        )

    @extend_schema(
        summary="Retirer un habitat de l'enjeu",
        parameters=[OpenApiParameter('cd_hab', OpenApiTypes.INT, OpenApiParameter.PATH,
                                     description='Code HabRef de l\'habitat (`cd_hab`)')],
    )
    @action(detail=True, methods=['delete'], url_path=r'remove_habitat/(?P<cd_hab>[^/.]+)')
    def remove_habitat(self, request, pk=None, cd_hab=None):
        """
        Supprimer un habitat d'un enjeu.

        DELETE /api/plans/enjeux/{id}/remove_habitat/{cd_hab}/
        """
        enjeu = self.get_object()
        deleted, _ = enjeu.habitats.filter(cd_hab=cd_hab).delete()

        if deleted:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(
            {'error': 'Habitat non trouvé'},
            status=status.HTTP_404_NOT_FOUND
        )

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """
        Statistiques globales sur les enjeux et FCR.

        GET /api/plans/enjeux/stats/
        """
        queryset = self.get_queryset()

        return Response({
            'total_enjeux': queryset.filter(id_categorie__mnemonique='ENJEU').count(),
            'total_fcr': queryset.filter(id_categorie__mnemonique='FCR').count(),
            'par_priorite': {
                'priorite_1': queryset.filter(rang=1).count(),
                'priorite_2': queryset.filter(rang=2).count(),
                'priorite_3': queryset.filter(rang=3).count()
            },
            'par_type': {
                'habitat': queryset.filter(habitat=True).count(),
                'espece': queryset.filter(espece=True).count(),
                'processus': queryset.filter(processus=True).count()
            }
        })


class ResponsabiliteViewSet(viewsets.ModelViewSet):
    """
    ViewSet pour les Responsabilités.

    Fonctionnalités:
    - CRUD complet avec permissions
    - Filtres par site, type, niveau
    - Recherche textuelle

    Endpoints:
    - GET /api/plans/responsabilites/ - Liste des responsabilités
    - GET /api/plans/responsabilites/{id}/ - Détail d'une responsabilité
    - POST /api/plans/responsabilites/ - Créer une responsabilité
    - PATCH /api/plans/responsabilites/{id}/ - Modifier une responsabilité
    - DELETE /api/plans/responsabilites/{id}/ - Supprimer une responsabilité
    - GET /api/plans/responsabilites/by-site/{site_id}/ - Responsabilités d'un site
    """

    queryset = Responsabilite.objects.select_related(
        'id_site', 'id_type_responsabilite', 'id_niveau_responsabilite',
        'id_utilisateur_ajout', 'id_utilisateur_maj'
    ).prefetch_related('taxons', 'habitats', 'geologies', 'enjeux_lies')

    # Responsabilité est rattachée à un Site, pas à un Plan : pas de check draft,
    # mais le droit de gérer CE site (et, pour les enjeux liés, leur plan).
    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, PeutGererLeSite]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = ResponsabiliteFilter
    search_fields = ['description', 'id_site__nom_site']
    ordering_fields = ['id_type_responsabilite', 'id_niveau_responsabilite', 'date_ajout']
    ordering = ['id_type_responsabilite', 'id_niveau_responsabilite']

    def get_serializer_class(self):
        """Choisir le serializer selon l'action."""
        if self.action == 'list':
            return ResponsabiliteListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return ResponsabiliteCreateSerializer
        return ResponsabiliteDetailSerializer

    def get_queryset(self):
        """Filtrer selon les permissions utilisateur."""
        user = self.request.user
        queryset = self.queryset

        # Super admin : voir toutes les responsabilités
        if user.is_super_admin():
            return queryset

        # Rédacteur principal : voir toutes les responsabilités
        if user.is_redacteur_principal():
            return queryset

        # Admin organisme : voir les responsabilités des sites de son organisme
        if user.is_admin_organisme() and user.id_organisme:
            return queryset.filter(
                id_site__corogsite__uuid_og=user.id_organisme
            ).distinct()

        # #610 — Tout utilisateur rattaché au site, ou lié à un plan portant
        # sur ce site, consulte les responsabilités (lecture seule si non référent).
        return queryset.filter(
            Q(id_site__corrolesite__id_role=user) |
            Q(id_site__corsitepg__plan_de_gestion__in=PlanGestion.objects.filter(
                plan_scope_q(user)
            ))
        ).distinct()

    def perform_create(self, serializer):
        """Définir l'utilisateur créateur."""
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        """Définir l'utilisateur modificateur."""
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['get'], url_path=r'by-site/(?P<site_id>\d+)')
    def by_site(self, request, site_id=None):
        """
        Récupérer les responsabilités d'un site spécifique.

        GET /api/plans/responsabilites/by-site/{site_id}/
        """
        site = get_object_or_404(Site, id_site=site_id)

        # Vérifier les permissions
        if not request.user.is_super_admin() and not request.user.is_redacteur_principal():
            if request.user.is_admin_organisme() and request.user.id_organisme:
                if not site.corogsite_set.filter(uuid_og=request.user.id_organisme).exists():
                    return Response(
                        {'error': 'Vous n\'avez pas accès à ce site'},
                        status=status.HTTP_403_FORBIDDEN
                    )
            elif not request.user.can_manage_site(site):
                return Response(
                    {'error': 'Vous n\'avez pas accès à ce site'},
                    status=status.HTTP_403_FORBIDDEN
                )

        responsabilites = self.get_queryset().filter(id_site=site)

        return Response({
            'site_id': site_id,
            'site_nom': site.nom_site,
            'responsabilites': ResponsabiliteListSerializer(responsabilites, many=True).data,
            'total': responsabilites.count()
        })

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """
        Statistiques globales sur les responsabilités.

        GET /api/plans/responsabilites/stats/
        """
        queryset = self.get_queryset()

        # Compter par type
        par_type = {}
        for resp in queryset.values('id_type_responsabilite__label').annotate(
            count=models.Count('id_responsabilite')
        ):
            label = resp['id_type_responsabilite__label'] or 'Non défini'
            par_type[label] = resp['count']

        # Compter par niveau
        par_niveau = {}
        for resp in queryset.values('id_niveau_responsabilite__label').annotate(
            count=models.Count('id_responsabilite')
        ):
            label = resp['id_niveau_responsabilite__label'] or 'Non défini'
            par_niveau[label] = resp['count']

        return Response({
            'total': queryset.count(),
            'par_type': par_type,
            'par_niveau': par_niveau
        })


def _liste_d_entiers(valeur):
    """Vrai pour une liste d'identifiants (entiers, ou chaînes de chiffres)."""
    return isinstance(valeur, (list, tuple)) and all(
        isinstance(v, int) and not isinstance(v, bool) or (isinstance(v, str) and v.isdigit())
        for v in valeur)


class FacteurInfluenceViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Facteurs d'Influence.

    Endpoints:
    - GET /api/plans/facteurs-influence/ - Liste
    - GET /api/plans/facteurs-influence/{id}/ - Détail
    - POST /api/plans/facteurs-influence/ - Créer
    - PATCH /api/plans/facteurs-influence/{id}/ - Modifier
    - DELETE /api/plans/facteurs-influence/{id}/ - Supprimer
    - GET /api/plans/facteurs-influence/by-enjeu/{enjeu_id}/ - Par enjeu
    """

    queryset = FacteurInfluence.objects.select_related(
        'id_utilisateur_ajout', 'id_utilisateur_maj'
    ).prefetch_related(
        'enjeux',
        'pressions', 'pressions__id_utilisateur_ajout',
        'pressions__objectifs_operationnels', 'pressions__objectifs_operationnels__id_utilisateur_ajout',
        'pressions__objectifs_operationnels__resultats_attendus_partages',
        'pressions__objectifs_operationnels__resultats_attendus_partages__id_utilisateur_ajout',
        'pressions__objectifs_operationnels__resultats_attendus_partages__indicateurs',
        'pressions__objectifs_operationnels__resultats_attendus_partages__indicateurs__type_indicateur',
        'pressions__objectifs_operationnels__resultats_attendus_partages__indicateurs__metriques',
        'pressions__objectifs_operationnels__resultats_attendus_partages__indicateurs__metriques__type_metrique',
        'pressions__objectifs_operationnels__resultats_attendus_partages__indicateurs__id_utilisateur_ajout',
    )

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['libelle', 'description']
    ordering_fields = ['libelle', 'date_ajout', 'date_maj', 'id_facteur_influence']
    ordering = ['id_facteur_influence']

    def get_plan_for_payload(self, data):
        """#248 — check draft à la création via l'enjeu parent (#552 : enjeu_id)."""
        enjeu_id = data.get('enjeu_id') or data.get('id_enjeu')
        if not enjeu_id:
            return None
        try:
            return Enjeu.objects.only('id_pg').get(pk=enjeu_id).get_plan_de_gestion()
        except Enjeu.DoesNotExist:
            return None

    def get_serializer_class(self):
        if self.action == 'list':
            return FacteurInfluenceListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return FacteurInfluenceCreateSerializer
        return FacteurInfluenceSerializer

    #683 — lecture d'exploration (plans validés) sur ces seules actions.
    actions_exploration = ('retrieve', 'by_enjeu', 'by_plan')

    def get_queryset(self):
        return scope_by_plan(
            self.queryset, self.request.user, 'enjeux__id_pg',
            exploration=self.lecture_exploration(),
        )

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        # #953 — c'est le même facteur sous tous ses enjeux : ses autres lignes
        # (pressions propres à certains enjeux) prennent la modification.
        facteur_variantes.propager(serializer.save(id_utilisateur_maj=self.request.user))

    @extend_schema(parameters=[OpenApiParameter(
        'variantes', OpenApiTypes.BOOL, OpenApiParameter.QUERY,
        description="#953 — `1` : supprime le facteur sous tous ses enjeux, y compris "
                    "là où ses pressions diffèrent. Sans lui, seule cette ligne part.")])
    def destroy(self, request, *args, **kwargs):
        if request.query_params.get('variantes') not in ('1', 'true'):
            return super().destroy(request, *args, **kwargs)
        # Tout ou rien : un refus (suivi emporté, #829) annule le regroupement.
        with transaction.atomic():
            self.perform_destroy(facteur_variantes.regrouper(self.get_object()))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @staticmethod
    def _assert_draft_or_403(plan):
        """#248/#552 — lève une 403 si le plan n'est pas éditable (hors brouillon)."""
        if plan is None or plan.statut not in CanModifyOnlyDraftPlan.EDITABLE_STATUSES:
            return Response(
                {'detail': CanModifyOnlyDraftPlan.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        Réordonne les facteurs d'influence d'un enjeu (#249/#261).

        #552 — l'ordre est propre à l'enjeu (porté par CorFacteurEnjeu) : on
        écrit l'ordre sur la ligne de liaison, pas sur le facteur.

        Payload: { "parent_id": <id_enjeu>, "ordered_ids": [id1, id2, ...] }
        """
        def write_ordre(enjeu_id, facteur_id, pos):
            CorFacteurEnjeu.objects.filter(
                id_enjeu_id=enjeu_id, id_facteur_influence_id=facteur_id
            ).update(ordre=pos)

        return do_reorder(self, request, parent_filter='enjeux', ordre_writer=write_ordre)

    @action(detail=False, methods=['get'], url_path=r'by-enjeu/(?P<enjeu_id>\d+)')
    def by_enjeu(self, request, enjeu_id=None):
        """
        Récupérer les facteurs d'influence d'un enjeu (avec ordre propre à l'enjeu).

        GET /api/plans/facteurs-influence/by-enjeu/{enjeu_id}/
        """
        enjeu = get_object_or_404(Enjeu, id_enjeu=enjeu_id)
        self.ancrer(enjeu)
        # Ordonne via les lignes de liaison (ordre propre à l'enjeu) et injecte
        # l'ordre contextuel sur chaque facteur pour la sérialisation.
        accessible = set(self.get_queryset().values_list('pk', flat=True))
        cors = CorFacteurEnjeu.objects.filter(id_enjeu=enjeu).select_related(
            'id_facteur_influence'
        ).order_by('ordre', 'id')
        facteurs = []
        for cor in cors:
            if cor.id_facteur_influence_id not in accessible:
                continue
            fi = cor.id_facteur_influence
            fi._enjeu_ordre = cor.ordre
            facteurs.append(fi)
        return Response({
            'enjeu_id': int(enjeu_id),
            'enjeu_libelle': enjeu.libelle,
            'facteurs_influence': FacteurInfluenceSerializer(
                facteurs, many=True, context=self.get_serializer_context()
            ).data,
            'total': len(facteurs)
        })

    @action(detail=False, methods=['get'], url_path=r'by-plan/(?P<plan_id>\d+)')
    def by_plan(self, request, plan_id=None):
        """
        #552 — Facteurs candidats au « lier » : tous les facteurs du plan
        (avec leurs enjeu_ids), pour proposer d'en rattacher un à un autre enjeu.

        GET /api/plans/facteurs-influence/by-plan/{plan_id}/
        """
        self.ancrer(get_object_or_404(PlanGestion, pk=plan_id))
        facteurs = self.get_queryset().filter(enjeux__id_pg=plan_id).distinct()
        return Response({
            'plan_id': int(plan_id),
            'facteurs_influence': FacteurInfluenceListSerializer(
                facteurs, many=True, context=self.get_serializer_context()
            ).data,
            'total': facteurs.count(),
        })

    @action(detail=True, methods=['post'], url_path='link')
    def link(self, request, pk=None):
        """
        #552 — Rattache (partage) ce facteur à un enjeu supplémentaire.

        POST /api/plans/facteurs-influence/{id}/link/
        body: { "enjeu_id": <int>, "pression_ids": [<int>, ...] }
        `pression_ids` (#953, facultatif) : les pressions du facteur qui le
        suivent sous cet enjeu ; absent, toutes. Le facteur garde son intitulé
        sous chaque enjeu, seules ses pressions diffèrent.
        Contraintes : même plan que le facteur, plan en brouillon.
        """
        facteur = self.get_object()
        enjeu_id = request.data.get('enjeu_id')
        if not enjeu_id:
            return Response({'detail': "enjeu_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        enjeu = get_object_or_404(Enjeu, pk=enjeu_id)

        plan = facteur.get_plan_de_gestion()
        # Même plan uniquement.
        if plan is None or enjeu.id_pg_id != plan.pk:
            return Response(
                {'detail': "Un facteur ne peut être lié qu'à un enjeu du même plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        # #953 — `pression_ids` : les pressions du facteur qui le suivent sous
        # cet enjeu (absent : toutes).
        pression_ids = request.data.get('pression_ids')
        if pression_ids is not None and not _liste_d_entiers(pression_ids):
            return Response({'detail': "pression_ids : liste d'identifiants attendue."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            facteur = facteur_variantes.lier_a_un_enjeu(facteur, enjeu, request.user, pression_ids)
        except facteur_variantes.RepartitionRefusee as refus:
            return Response({'detail': str(refus)}, status=status.HTTP_400_BAD_REQUEST)
        facteur.id_utilisateur_maj = request.user
        facteur.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(
            FacteurInfluenceSerializer(
                self.get_queryset().get(pk=facteur.pk), context=self.get_serializer_context()).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(request=FacteurDetacherSerializer, responses=FacteurInfluenceSerializer)
    @action(detail=True, methods=['post'], url_path='detacher')
    def detacher(self, request, pk=None):
        """
        #953 — « Dupliquer pour cet enjeu » : sous `enjeu_id`, ce facteur devient
        un facteur à part, qui prend l'intitulé et la description reçus. Les
        autres enjeux gardent le facteur d'origine. Les pressions ne sont pas
        copiées : ce sont les mêmes, liées au facteur dupliqué.

        POST /api/plans/facteurs-influence/{id}/detacher/
        body: { "enjeu_id": <int>, "libelle": "...", "description": "..." }
        """
        facteur = self.get_object()
        blocked = self._assert_draft_or_403(facteur.get_plan_de_gestion())
        if blocked:
            return blocked
        donnees = FacteurDetacherSerializer(data=request.data)
        donnees.is_valid(raise_exception=True)
        champs = dict(donnees.validated_data)
        try:
            nouveau = facteur_variantes.detacher(
                facteur, champs.pop('enjeu_id'), request.user, **champs)
        except facteur_variantes.RepartitionRefusee as refus:
            return Response({'detail': str(refus)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(FacteurInfluenceSerializer(
            self.get_queryset().get(pk=nouveau.pk), context=self.get_serializer_context()).data)

    @action(detail=True, methods=['post'], url_path='copy')
    def copy(self, request, pk=None):
        """
        #552 — Copie ce facteur (et tout son sous-arbre) vers un enjeu.

        Contrairement à ``link`` (entité unique partagée), produit un duplicata
        INDÉPENDANT, modifiable sans impacter l'original.

        POST /api/plans/facteurs-influence/{id}/copy/  body: { "enjeu_id": <int> }
        Contraintes : même plan que le facteur, plan en brouillon.
        """
        from .element_copy import ElementCopyService

        facteur = self.get_object()
        enjeu_id = request.data.get('enjeu_id')
        if not enjeu_id:
            return Response({'detail': "enjeu_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        enjeu = get_object_or_404(Enjeu, pk=enjeu_id)

        plan = facteur.get_plan_de_gestion()
        if plan is None or enjeu.id_pg_id != plan.pk:
            return Response(
                {'detail': "Un facteur ne peut être copié que vers un enjeu du même plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        new_fi = ElementCopyService.copy_facteur(facteur, request.user, target_enjeu=enjeu)
        return Response(
            FacteurInfluenceSerializer(new_fi, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='unlink')
    def unlink(self, request, pk=None):
        """
        #552 — Détache ce facteur d'un enjeu. Si c'était le dernier enjeu lié,
        le facteur (et tout son sous-arbre) est supprimé.

        POST /api/plans/facteurs-influence/{id}/unlink/  body: { "enjeu_id": <int> }
        """
        facteur = self.get_object()
        enjeu_id = request.data.get('enjeu_id')
        if not enjeu_id:
            return Response({'detail': "enjeu_id requis."}, status=status.HTTP_400_BAD_REQUEST)

        plan = facteur.get_plan_de_gestion()
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        # #829 — le dernier lien retiré, le facteur est supprimé (par le
        # signal) : refusé s'il emporte du suivi, avant de toucher au lien.
        # #919 — confirmé (`?effacer_suivi=1`), il part avec son suivi, et les
        # actions qu'il laisserait sans rattachement avec lui (#885).
        with transaction.atomic():
            detachees = []
            if not CorFacteurEnjeu.objects.filter(
                id_facteur_influence=facteur
            ).exclude(id_enjeu_id=enjeu_id).exists():
                detachees = refuser_si_suivi(
                    facteur, confirme=confirmation_donnee(request), acteur=request.user) or []
            CorFacteurEnjeu.objects.filter(
                id_facteur_influence=facteur, id_enjeu_id=enjeu_id
            ).delete()
            # #730 — Relire en base, jamais `facteur.enjeux` : `get_object()`
            # l'a préchargé avant le retrait. Le dernier lien retiré, le signal
            # `delete_orphaned_facteur_influence` a déjà supprimé le facteur.
            if not CorFacteurEnjeu.objects.filter(id_facteur_influence=facteur).exists():
                FacteurInfluence.objects.filter(pk=facteur.pk).delete()
                for op in detachees:
                    op.delete()
                return Response(status=status.HTTP_204_NO_CONTENT)

            facteur.id_utilisateur_maj = request.user
            facteur.save(update_fields=['id_utilisateur_maj', 'date_maj'])

        facteur = self.get_queryset().get(pk=facteur.pk)
        return Response(
            FacteurInfluenceSerializer(facteur, context=self.get_serializer_context()).data,
            status=status.HTTP_200_OK,
        )


class PressionViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Pressions.

    Endpoints:
    - GET /api/plans/pressions/ - Liste
    - GET /api/plans/pressions/{id}/ - Détail
    - POST /api/plans/pressions/ - Créer
    - PATCH /api/plans/pressions/{id}/ - Modifier
    - DELETE /api/plans/pressions/{id}/ - Supprimer
    - GET /api/plans/pressions/by-facteur/{facteur_id}/ - Par facteur
    """

    queryset = Pression.objects.select_related(
        'id_facteur_influence', 'id_utilisateur_ajout', 'id_utilisateur_maj',
        'id_type_pression'
    ).prefetch_related(
        'types_pression_complementaires',
        'objectifs_operationnels', 'objectifs_operationnels__id_utilisateur_ajout',
        'objectifs_operationnels__pressions', 'objectifs_operationnels__pressions__id_facteur_influence',
        'objectifs_operationnels__pressions__cor_facteurs__id_facteur_influence',  # #932
        'objectifs_operationnels__resultats_attendus',
        'objectifs_operationnels__resultats_attendus__id_utilisateur_ajout',
        'objectifs_operationnels__resultats_attendus__indicateurs',
        'objectifs_operationnels__resultats_attendus__indicateurs__type_indicateur',
        'objectifs_operationnels__resultats_attendus__indicateurs__metriques',
        'objectifs_operationnels__resultats_attendus__indicateurs__metriques__type_metrique',
        'objectifs_operationnels__resultats_attendus__indicateurs__id_utilisateur_ajout',
    )

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['libelle', 'description']
    ordering_fields = ['libelle', 'date_ajout', 'date_maj', 'id_pression']
    ordering = ['id_pression']

    def get_plan_for_payload(self, data):
        """#248 — check draft à la création via le facteur d'influence parent."""
        fi_id = data.get('id_facteur_influence')
        if not fi_id:
            return None
        try:
            return FacteurInfluence.objects.get(pk=fi_id).get_plan_de_gestion()
        except FacteurInfluence.DoesNotExist:
            return None

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return PressionCreateSerializer
        return PressionSerializer

    actions_exploration = ('retrieve', 'by_facteur')

    def get_queryset(self):
        return scope_by_plan(
            self.queryset, self.request.user, 'id_facteur_influence__enjeux__id_pg',
            exploration=self.lecture_exploration(),
        )

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        Réordonne les pressions d'un facteur d'influence (#249/#261).

        Payload: { "parent_id": <id_facteur_influence>, "ordered_ids": [id1, id2, ...] }
        """
        # #932 — les pressions liées au facteur se réordonnent avec les siennes ;
        # leur ordre sous ce facteur est porté par le lien.
        def ordre_writer(parent_id, pk, pos):
            if not Pression.objects.filter(pk=pk, id_facteur_influence_id=parent_id).update(ordre=pos):
                CorPressionFacteur.objects.filter(
                    id_pression_id=pk, id_facteur_influence_id=parent_id).update(ordre=pos)

        return do_reorder(
            self, request,
            parent_filter=lambda pid, _r: (Q(id_facteur_influence_id=pid)
                                           | Q(cor_facteurs__id_facteur_influence_id=pid)),
            ordre_writer=ordre_writer,
        )

    @action(detail=True, methods=['post'], url_path='move')
    def move(self, request, pk=None):
        """
        Déplace une pression vers un autre facteur d'influence (#472).

        Payload : {"new_facteur_id": <int>, "position": <int>}

        Garde-fous :
        - Le facteur cible doit exister et être dans le même plan que l'ancien.
        - Le plan doit être en brouillon (verrou #248).
        - Renumérote les siblings dans le facteur cible.
        """
        pression = self.get_object()
        new_facteur_id = request.data.get('new_facteur_id')
        position = request.data.get('position', 0)

        if new_facteur_id is None:
            return Response(
                {"detail": "Payload invalide : 'new_facteur_id' requis."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            new_facteur_id = int(new_facteur_id)
            position = int(position)
        except (TypeError, ValueError):
            return Response(
                {"detail": "'new_facteur_id' et 'position' doivent être des entiers."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            new_facteur = FacteurInfluence.objects.get(pk=new_facteur_id)
        except FacteurInfluence.DoesNotExist:
            return Response(
                {"detail": "Facteur d'influence introuvable."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Garde : même plan que la source
        source_plan = pression.get_plan_de_gestion()
        target_plan = new_facteur.get_plan_de_gestion()
        # La cible doit être dans un plan où l'on écrit (cf. OperationViewSet.move).
        from .access import user_can_write_plan
        if target_plan is None or not user_can_write_plan(request.user, target_plan):
            return Response(
                {"detail": "Seuls les référents de ce plan et ses gestionnaires peuvent le modifier."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if source_plan and target_plan and source_plan.pk != target_plan.pk:
            return Response(
                {"detail": "Déplacement entre plans interdit."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Verrou #248 — plan doit être en statut éditable (draft uniquement)
        if target_plan and target_plan.statut not in CanModifyOnlyDraftPlan.EDITABLE_STATUSES:
            return Response(
                {"detail": "Modification interdite hors brouillon."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # #932 — déplacer une pression affichée sous un facteur auquel elle
        # n'est que liée déplace ce lien, pas son facteur d'origine.
        depuis = request.data.get('from_facteur_id')
        try:
            depuis = int(depuis) if depuis is not None else None
        except (TypeError, ValueError):
            depuis = None
        if depuis is not None and depuis != pression.id_facteur_influence_id:
            with transaction.atomic():
                CorPressionFacteur.objects.filter(
                    id_pression=pression, id_facteur_influence_id=depuis).delete()
                if new_facteur.pk != pression.id_facteur_influence_id:
                    CorPressionFacteur.objects.update_or_create(
                        id_pression=pression, id_facteur_influence=new_facteur,
                        defaults={'ordre': position},
                    )
            return Response(PressionSerializer(self.get_queryset().get(pk=pression.pk)).data)

        with transaction.atomic():
            # Déjà liée au facteur cible : il devient son facteur d'origine.
            CorPressionFacteur.objects.filter(
                id_pression=pression, id_facteur_influence=new_facteur).delete()
            pression.id_facteur_influence = new_facteur
            pression.ordre = position
            pression.id_utilisateur_maj = request.user
            pression.save()

            # Renumérotation des siblings dans le facteur cible
            siblings = (
                Pression.objects
                .filter(id_facteur_influence=new_facteur)
                .exclude(pk=pression.pk)
                .order_by('ordre', 'id_pression')
            )
            for idx, sib in enumerate(siblings):
                new_pos = idx if idx < position else idx + 1
                if sib.ordre != new_pos:
                    sib.ordre = new_pos
                    sib.save(update_fields=['ordre'])

        serializer = PressionSerializer(pression)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path=r'by-facteur/(?P<facteur_id>\d+)')
    def by_facteur(self, request, facteur_id=None):
        """
        Récupérer les pressions d'un facteur d'influence.

        GET /api/plans/pressions/by-facteur/{facteur_id}/
        """
        facteur = get_object_or_404(FacteurInfluence, id_facteur_influence=facteur_id)
        self.ancrer(facteur)
        # #932 — ses pressions et celles qui lui sont liées.
        visibles = set(self.get_queryset().values_list('pk', flat=True))
        pressions = [p for p in pressions_du_facteur(facteur) if p.pk in visibles]
        return Response({
            'facteur_id': int(facteur_id),
            'facteur_libelle': facteur.libelle,
            'pressions': PressionSerializer(pressions, many=True).data,
            'total': len(pressions)
        })

    # -------------------------------------------------------------- #932
    @staticmethod
    def _assert_draft_or_403(plan):
        """#248 — 403 si le plan n'est pas éditable (hors brouillon)."""
        if plan is None or plan.statut not in CanModifyOnlyDraftPlan.EDITABLE_STATUSES:
            return Response(
                {'detail': CanModifyOnlyDraftPlan.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def _facteur_cible(self, request, pression, verbe):
        """Facteur reçu (``facteur_id``) : du même plan que la pression, plan en
        brouillon. Renvoie ``(facteur, None)`` ou ``(None, réponse d'erreur)``."""
        facteur_id = request.data.get('facteur_id')
        if not facteur_id:
            return None, Response({'detail': "facteur_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        facteur = get_object_or_404(FacteurInfluence, pk=facteur_id)
        plan = pression.get_plan_de_gestion()
        if plan is None or facteur.get_plan_de_gestion() != plan:
            return None, Response(
                {'detail': f"Une pression ne peut être {verbe} qu'à un facteur d'influence du même plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return facteur, self._assert_draft_or_403(plan)

    def _rendu(self, pression, code=status.HTTP_200_OK):
        pression = self.get_queryset().prefetch_related('cor_facteurs').get(pk=pression.pk)
        return Response(PressionSerializer(pression, context=self.get_serializer_context()).data, status=code)

    @action(detail=True, methods=['post'], url_path='link')
    def link(self, request, pk=None):
        """
        #932 — Lie cette pression à un autre facteur d'influence du même plan :
        c'est la même pression (et le même sous-arbre) sous les deux facteurs.

        POST /api/plans/pressions/{id}/link/  body: { "facteur_id": <int> }
        """
        pression = self.get_object()
        facteur, refus = self._facteur_cible(request, pression, 'liée')
        if refus:
            return refus
        if facteur.pk != pression.id_facteur_influence_id:
            dernier = max(
                [p.ordre for p in pressions_du_facteur(facteur)], default=-1)
            CorPressionFacteur.objects.get_or_create(
                id_pression=pression, id_facteur_influence=facteur,
                defaults={'ordre': dernier + 1},
            )
            # #953 — liée à une autre ligne du même facteur, les deux lignes
            # peuvent porter les mêmes pressions : elles n'en font qu'une.
            facteur_variantes.fusionner(facteur.groupe)
        pression.id_utilisateur_maj = request.user
        pression.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return self._rendu(pression)

    @action(detail=True, methods=['post'], url_path='copy')
    def copy(self, request, pk=None):
        """
        #932 — Copie cette pression (et son sous-arbre) sous un autre facteur
        d'influence du même plan : la copie est indépendante.

        POST /api/plans/pressions/{id}/copy/  body: { "facteur_id": <int> }
        """
        from .element_copy import ElementCopyService

        pression = self.get_object()
        facteur, refus = self._facteur_cible(request, pression, 'copiée')
        if refus:
            return refus
        copie = ElementCopyService.copy_pression(pression, request.user, target_facteur=facteur)
        return self._rendu(copie, status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='unlink')
    def unlink(self, request, pk=None):
        """
        #932 — Retire cette pression d'un de ses facteurs. Elle reste sous les
        autres ; retirée de son dernier facteur, elle est supprimée.

        POST /api/plans/pressions/{id}/unlink/  body: { "facteur_id": <int> }
        """
        pression = self.get_object()
        facteur_id = request.data.get('facteur_id')
        try:
            facteur_id = int(facteur_id)
        except (TypeError, ValueError):
            return Response({'detail': "facteur_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        refus = self._assert_draft_or_403(pression.get_plan_de_gestion())
        if refus:
            return refus

        with transaction.atomic():
            if not facteur_variantes.retirer(pression, facteur_id):
                # Dernier facteur : la pression part, avec les mêmes
                # garde-fous qu'une suppression (#829, #919).
                return self.destroy(request, pk=pk)
            groupe = FacteurInfluence.objects.filter(pk=facteur_id).values_list('groupe', flat=True).first()
            if groupe is not None:
                facteur_variantes.fusionner(groupe)  # #953
            pression.id_utilisateur_maj = request.user
            pression.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return self._rendu(pression)

    @extend_schema(request=PressionRepartirSerializer, responses=PressionSerializer)
    @action(detail=True, methods=['post'], url_path='repartir')
    def repartir(self, request, pk=None):
        """
        #953 — Enjeux sous lesquels cette pression apparaît, parmi ceux du
        facteur `facteur_id`. C'est la même pression partout (mêmes objectifs
        opérationnels, mêmes actions) ; le facteur garde son intitulé sous
        chaque enjeu, seules ses pressions diffèrent.

        POST /api/plans/pressions/{id}/repartir/
        body: { "facteur_id": <int>, "enjeu_ids": [<int>, ...] }
        """
        pression = self.get_object()
        facteur, refus = self._facteur_cible(request, pression, 'répartie')
        if refus:
            return refus
        donnees = PressionRepartirSerializer(data=request.data)
        donnees.is_valid(raise_exception=True)
        try:
            facteur_variantes.repartir(
                pression, facteur, donnees.validated_data['enjeu_ids'], request.user)
        except facteur_variantes.RepartitionRefusee as refus:
            return Response({'detail': str(refus)}, status=status.HTTP_400_BAD_REQUEST)
        return self._rendu(pression)


class ObjectifLongTermeViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Objectifs à Long Terme.

    Endpoints:
    - GET /api/plans/objectifs-long-terme/ - Liste
    - GET /api/plans/objectifs-long-terme/{id}/ - Détail
    - POST /api/plans/objectifs-long-terme/ - Créer
    - PATCH /api/plans/objectifs-long-terme/{id}/ - Modifier
    - DELETE /api/plans/objectifs-long-terme/{id}/ - Supprimer
    - GET /api/plans/objectifs-long-terme/by-enjeu/{enjeu_id}/ - Par enjeu
    """

    queryset = ObjectifLongTerme.objects.select_related(
        'id_enjeu', 'id_utilisateur_ajout', 'id_utilisateur_maj'
    ).prefetch_related(
        # #963 — l'OLT affiche aussi les niveaux d'exigence partagés avec lui.
        'niveaux_exigence_partages', 'niveaux_exigence_partages__id_utilisateur_ajout',
        'niveaux_exigence_partages__objectifs_long_terme',
    )

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['libelle', 'description']
    ordering_fields = ['libelle', 'date_ajout', 'date_maj', 'id_olt']
    ordering = ['id_olt']

    def get_plan_for_payload(self, data):
        """#248 — check draft à la création via l'enjeu parent."""
        enjeu_id = data.get('id_enjeu')
        if not enjeu_id:
            return None
        try:
            return Enjeu.objects.only('id_pg').get(pk=enjeu_id).get_plan_de_gestion()
        except Enjeu.DoesNotExist:
            return None

    def get_serializer_class(self):
        if self.action == 'list':
            return ObjectifLongTermeListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return ObjectifLongTermeCreateSerializer
        return ObjectifLongTermeSerializer

    actions_exploration = ('retrieve', 'by_enjeu')

    def get_queryset(self):
        return scope_by_plan(
            self.queryset, self.request.user, 'id_enjeu__id_pg',
            exploration=self.lecture_exploration(),
        )

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        Réordonne les objectifs à long terme d'un enjeu (#249/#261).

        Payload: { "parent_id": <id_enjeu>, "ordered_ids": [id1, id2, ...] }
        """
        return do_reorder(self, request, parent_filter='id_enjeu')

    @action(detail=False, methods=['get'], url_path=r'by-enjeu/(?P<enjeu_id>\d+)')
    def by_enjeu(self, request, enjeu_id=None):
        """
        Récupérer les objectifs à long terme d'un enjeu.

        GET /api/plans/objectifs-long-terme/by-enjeu/{enjeu_id}/
        """
        enjeu = get_object_or_404(Enjeu, id_enjeu=enjeu_id)
        self.ancrer(enjeu)
        olts = self.get_queryset().filter(id_enjeu=enjeu)
        return Response({
            'enjeu_id': int(enjeu_id),
            'enjeu_libelle': enjeu.libelle,
            'objectifs_long_terme': ObjectifLongTermeSerializer(olts, many=True).data,
            'total': olts.count()
        })


class NiveauExigenceViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Niveaux d'Exigence.

    Endpoints:
    - GET /api/plans/niveaux-exigence/ - Liste
    - GET /api/plans/niveaux-exigence/{id}/ - Détail
    - POST /api/plans/niveaux-exigence/ - Créer
    - PATCH /api/plans/niveaux-exigence/{id}/ - Modifier
    - DELETE /api/plans/niveaux-exigence/{id}/ - Supprimer
    - GET /api/plans/niveaux-exigence/by-olt/{olt_id}/ - Par OLT
    """

    queryset = NiveauExigence.objects.select_related(
        'id_olt', 'id_utilisateur_ajout', 'id_utilisateur_maj'
    )

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['libelle', 'description']
    ordering_fields = ['libelle', 'date_ajout', 'date_maj', 'id_ne']
    ordering = ['id_ne']

    def get_plan_for_payload(self, data):
        """#248 — check draft à la création via l'OLT parent."""
        olt_id = data.get('id_olt')
        if not olt_id:
            return None
        try:
            return ObjectifLongTerme.objects.select_related('id_enjeu').get(pk=olt_id).get_plan_de_gestion()
        except ObjectifLongTerme.DoesNotExist:
            return None

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return NiveauExigenceCreateSerializer
        return NiveauExigenceSerializer

    actions_exploration = ('retrieve', 'by_olt')

    def get_queryset(self):
        return scope_by_plan(
            self.queryset, self.request.user, 'id_olt__id_enjeu__id_pg',
            exploration=self.lecture_exploration(),
        )

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        Réordonne les niveaux d'exigence d'un OLT (#249/#261).

        Payload: { "parent_id": <id_olt>, "ordered_ids": [id1, id2, ...] }
        """
        return do_reorder(self, request, parent_filter='id_olt')

    def _olt_du_meme_plan(self, request, ne, verbe):
        """#963 — OLT cible de `link` / `copy` : même plan, plan en brouillon.
        Rend ``(olt, None)`` ou ``(None, réponse d'erreur)``."""
        olt_id = request.data.get('olt_id')
        if not olt_id:
            return None, Response({'detail': "olt_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        olt = get_object_or_404(ObjectifLongTerme, pk=olt_id)
        plan = ne.get_plan_de_gestion()
        if plan is None or olt.get_plan_de_gestion() != plan:
            return None, Response(
                {'detail': f"Un niveau d'exigence ne peut être {verbe} qu'à un objectif "
                           "à long terme du même plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        blocked = ResultatAttenduViewSet._assert_draft_or_403(plan)
        if blocked:
            return None, blocked
        return olt, None

    @action(detail=True, methods=['post'], url_path='link')
    def link(self, request, pk=None):
        """
        #963 — Partage ce niveau d'exigence avec un objectif à long terme de plus.

        POST /api/plans/niveaux-exigence/{id}/link/  body: { "olt_id": <int> }

        C'est le MÊME niveau d'exigence, avec ses indicateurs, qui apparaît
        alors sous les deux objectifs. Contraintes : même plan, brouillon.
        """
        ne = self.get_object()
        olt, erreur = self._olt_du_meme_plan(request, ne, 'lié')
        if erreur:
            return erreur
        max_ordre = CorNeOlt.objects.filter(id_olt=olt).aggregate(m=Max('ordre'))['m']
        CorNeOlt.objects.get_or_create(
            id_ne=ne, id_olt=olt,
            defaults={'ordre': (max_ordre + 1) if max_ordre is not None else 0},
        )
        ne.id_utilisateur_maj = request.user
        ne.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(
            NiveauExigenceSerializer(ne, context=self.get_serializer_context()).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], url_path='copy')
    def copy(self, request, pk=None):
        """
        #963 — Copie ce niveau d'exigence (et ses indicateurs) vers un objectif.
        Duplicata INDÉPENDANT, à la différence de ``link``.

        POST /api/plans/niveaux-exigence/{id}/copy/  body: { "olt_id": <int> }
        """
        from .element_copy import ElementCopyService

        ne = self.get_object()
        olt, erreur = self._olt_du_meme_plan(request, ne, 'copié')
        if erreur:
            return erreur
        nouveau = ElementCopyService.copy_ne(ne, request.user, target_olt=olt)
        return Response(
            NiveauExigenceSerializer(nouveau, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='unlink')
    def unlink(self, request, pk=None):
        """
        #963 — Retire ce niveau d'exigence d'un objectif à long terme partagé.

        POST /api/plans/niveaux-exigence/{id}/unlink/  body: { "olt_id": <int> }

        L'objectif **porteur** ne peut pas être détaché (le NE n'aurait plus de
        parent de référence) : pour l'enlever de là, on le supprime.
        """
        ne = self.get_object()
        olt_id = request.data.get('olt_id')
        if not olt_id:
            return Response({'detail': "olt_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        blocked = ResultatAttenduViewSet._assert_draft_or_403(ne.get_plan_de_gestion())
        if blocked:
            return blocked
        if int(olt_id) == ne.id_olt_id:
            return Response(
                {'detail': "L'objectif à long terme porteur ne peut pas être détaché. "
                           "Supprimez le niveau d'exigence, ou détachez-le d'un "
                           "objectif avec lequel il est partagé."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        CorNeOlt.objects.filter(id_ne=ne, id_olt_id=olt_id).delete()
        ne.id_utilisateur_maj = request.user
        ne.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(
            NiveauExigenceSerializer(ne, context=self.get_serializer_context()).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=['get'], url_path=r'by-olt/(?P<olt_id>\d+)')
    def by_olt(self, request, olt_id=None):
        """
        Récupérer les niveaux d'exigence d'un objectif à long terme.

        GET /api/plans/niveaux-exigence/by-olt/{olt_id}/

        Inclut les niveaux d'exigence **partagés** avec cet objectif (#963),
        pas seulement ceux dont il est porteur.
        """
        olt = get_object_or_404(ObjectifLongTerme, id_olt=olt_id)
        self.ancrer(olt)
        niveaux = self.get_queryset().filter(objectifs_long_terme=olt).distinct()
        return Response({
            'olt_id': int(olt_id),
            'olt_libelle': olt.libelle,
            'niveaux_exigence': NiveauExigenceSerializer(niveaux, many=True).data,
            'total': niveaux.count()
        })


class ObjectifOperationnelViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Objectifs Opérationnels.

    Endpoints:
    - GET /api/plans/objectifs-operationnels/ - Liste
    - GET /api/plans/objectifs-operationnels/{id}/ - Détail
    - POST /api/plans/objectifs-operationnels/ - Créer
    - PATCH /api/plans/objectifs-operationnels/{id}/ - Modifier
    - DELETE /api/plans/objectifs-operationnels/{id}/ - Supprimer
    - GET /api/plans/objectifs-operationnels/by-pression/{pression_id}/ - Par pression
    """

    queryset = ObjectifOperationnel.objects.select_related(
        'id_utilisateur_ajout', 'id_utilisateur_maj', 'id_enjeu',
    ).prefetch_related(
        'pressions', 'pressions__id_facteur_influence',
        'pressions__id_facteur_influence__enjeux',
        'pressions__cor_facteurs__id_facteur_influence',  # #932
        'resultats_attendus', 'resultats_attendus__id_utilisateur_ajout',
        'resultats_attendus__indicateurs',
        'resultats_attendus__indicateurs__type_indicateur',
        'resultats_attendus__indicateurs__metriques',
        'resultats_attendus__indicateurs__metriques__type_metrique',
        'resultats_attendus__indicateurs__id_utilisateur_ajout',
    )

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['libelle', 'description']
    ordering_fields = ['libelle', 'date_ajout', 'date_maj', 'id_oo']
    ordering = ['id_oo']

    def get_plan_for_payload(self, data):
        """#248 — check draft via la première pression rattachée (M2M),
        ou via l'enjeu rattaché directement (#337, cas FCR sans pression)."""
        pression_ids = data.get('pression_ids') or []
        if pression_ids:
            try:
                return Pression.objects.select_related(
                    'id_facteur_influence'
                ).get(pk=pression_ids[0]).get_plan_de_gestion()
            except Pression.DoesNotExist:
                return None
        enjeu_id = data.get('id_enjeu')
        if enjeu_id:
            try:
                return Enjeu.objects.only('id_pg').get(pk=enjeu_id).get_plan_de_gestion()
            except Enjeu.DoesNotExist:
                return None
        return None

    def get_serializer_class(self):
        if self.action == 'list':
            return ObjectifOperationnelListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return ObjectifOperationnelCreateSerializer
        return ObjectifOperationnelSerializer

    actions_exploration = ('retrieve', 'by_pression', 'by_plan')

    def get_queryset(self):
        user = self.request.user
        queryset = self.queryset

        if user.is_super_admin():
            return queryset

        if user.is_redacteur_principal():
            return queryset

        # #337 — un OO est rattaché soit via ses pressions, soit directement à
        # l'enjeu (FCR). Les deux chemins sont pris en compte pour le scoping.
        return scope_by_plan(queryset, user, (
            'pressions__id_facteur_influence__enjeux__id_pg',
            'id_enjeu__id_pg',
        ), exploration=self.lecture_exploration())

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        Réordonne les objectifs opérationnels d'un enjeu (#249/#261).

        Les OO sont rattachés à un enjeu soit transitivement via leurs pressions
        (Enjeu → FacteurInfluence → Pression ↔ OO M2M), soit directement via
        ``id_enjeu`` (#337, cas FCR).

        #552 — Un OO peut être partagé entre plusieurs enjeux : son ordre est
        donc **propre à chaque enjeu** et porté par ``CorOoEnjeu`` (surcharge
        de l'ordre global). Le reorder upsert une ligne par OU réordonné, sans
        toucher les autres enjeux.

        Payload: { "parent_id": <id_enjeu>, "ordered_ids": [id1, id2, ...] }
        """
        def write_ordre(enjeu_id, oo_id, pos):
            CorOoEnjeu.objects.update_or_create(
                id_oo_id=oo_id, id_enjeu_id=enjeu_id,
                defaults={'ordre': pos},
            )

        return do_reorder(
            self,
            request,
            parent_filter=lambda pid, _req: (
                Q(pressions__id_facteur_influence__enjeux=pid) |
                Q(id_enjeu=pid)
            ),
            ordre_writer=write_ordre,
        )

    @action(detail=False, methods=['get'], url_path=r'by-pression/(?P<pression_id>\d+)')
    def by_pression(self, request, pression_id=None):
        """
        Récupérer les objectifs opérationnels d'une pression.

        GET /api/plans/objectifs-operationnels/by-pression/{pression_id}/
        """
        pression = get_object_or_404(Pression, id_pression=pression_id)
        self.ancrer(pression)
        oos = self.get_queryset().filter(pressions=pression)
        return Response({
            'pression_id': int(pression_id),
            'pression_libelle': pression.libelle,
            'objectifs_operationnels': ObjectifOperationnelSerializer(oos, many=True).data,
            'total': oos.count()
        })

    @staticmethod
    def _assert_draft_or_403(plan):
        """#248/#552 — 403 si le plan n'est pas éditable (hors brouillon)."""
        if plan is None or plan.statut not in CanModifyOnlyDraftPlan.EDITABLE_STATUSES:
            return Response(
                {'detail': CanModifyOnlyDraftPlan.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    @action(detail=False, methods=['get'], url_path=r'by-plan/(?P<plan_id>\d+)')
    def by_plan(self, request, plan_id=None):
        """
        #552 — OO candidats au « lier » : tous les OO du plan (avec leurs
        pressions et shared_enjeu_ids), pour en rattacher un à une pression
        d'un autre enjeu.

        GET /api/plans/objectifs-operationnels/by-plan/{plan_id}/
        """
        self.ancrer(get_object_or_404(PlanGestion, pk=plan_id))
        oos = self.get_queryset().filter(
            Q(pressions__id_facteur_influence__enjeux__id_pg=plan_id) |
            Q(id_enjeu__id_pg=plan_id)
        ).distinct()
        return Response({
            'plan_id': int(plan_id),
            'objectifs_operationnels': ObjectifOperationnelListSerializer(
                oos, many=True, context=self.get_serializer_context()
            ).data,
            'total': oos.count(),
        })

    @action(detail=True, methods=['post'], url_path='link')
    def link(self, request, pk=None):
        """
        #552 — Rattache (partage) cet OO à une pression d'un autre enjeu. Tout
        le sous-arbre de l'OO suit (résultats attendus, indicateurs, suivi…).

        POST /api/plans/objectifs-operationnels/{id}/link/  body: { "pression_id": <int> }
        Contraintes : même plan que l'OO, plan en brouillon.
        """
        oo = self.get_object()
        pression_id = request.data.get('pression_id')
        if not pression_id:
            return Response({'detail': "pression_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        pression = get_object_or_404(
            Pression.objects.select_related('id_facteur_influence'), pk=pression_id
        )

        oo_plan = oo.get_plan_de_gestion()
        pression_plan = pression.get_plan_de_gestion()
        if oo_plan is None or pression_plan is None or oo_plan.pk != pression_plan.pk:
            return Response(
                {'detail': "Un OO ne peut être lié qu'à une pression du même plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        blocked = self._assert_draft_or_403(oo_plan)
        if blocked:
            return blocked

        oo.pressions.add(pression)
        oo.id_utilisateur_maj = request.user
        oo.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(
            ObjectifOperationnelSerializer(
                self.get_queryset().get(pk=oo.pk), context=self.get_serializer_context()
            ).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], url_path='copy')
    def copy(self, request, pk=None):
        """
        #552 — Copie cet OO (et tout son sous-arbre) vers une pression (cas
        Enjeu) ou directement vers un enjeu/FCR. Duplicata INDÉPENDANT, à la
        différence de ``link`` (entité unique partagée).

        POST /api/plans/objectifs-operationnels/{id}/copy/
          body: { "pression_id": <int> }  OU  { "enjeu_id": <int> }
        Contraintes : cible du même plan, plan en brouillon.
        """
        from .element_copy import ElementCopyService

        oo = self.get_object()
        pression_id = request.data.get('pression_id')
        enjeu_id = request.data.get('enjeu_id')
        if bool(pression_id) == bool(enjeu_id):
            return Response(
                {'detail': "Fournir soit pression_id, soit enjeu_id (exclusif)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        oo_plan = oo.get_plan_de_gestion()
        target_pression = target_enjeu = None
        if pression_id:
            target_pression = get_object_or_404(
                Pression.objects.select_related('id_facteur_influence'), pk=pression_id
            )
            target_plan = target_pression.get_plan_de_gestion()
        else:
            target_enjeu = get_object_or_404(Enjeu, pk=enjeu_id)
            target_plan = target_enjeu.id_pg

        if oo_plan is None or target_plan is None or oo_plan.pk != target_plan.pk:
            return Response(
                {'detail': "Un OO ne peut être copié que vers une cible du même plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        blocked = self._assert_draft_or_403(oo_plan)
        if blocked:
            return blocked

        new_oo = ElementCopyService.copy_oo(
            oo, request.user,
            target_pression=target_pression, target_enjeu=target_enjeu,
        )
        return Response(
            ObjectifOperationnelSerializer(
                self.get_queryset().get(pk=new_oo.pk), context=self.get_serializer_context()
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='unlink')
    def unlink(self, request, pk=None):
        """
        #552 — Détache cet OO d'une pression. S'il ne reste plus aucune pression
        ni rattachement direct (FCR), l'OO est supprimé.

        POST /api/plans/objectifs-operationnels/{id}/unlink/  body: { "pression_id": <int> }
        """
        oo = self.get_object()
        pression_id = request.data.get('pression_id')
        if not pression_id:
            return Response({'detail': "pression_id requis."}, status=status.HTTP_400_BAD_REQUEST)

        plan = oo.get_plan_de_gestion()
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        with transaction.atomic():
            derniere = (not oo.id_enjeu_id
                        and not oo.pressions.exclude(pk=pression_id).exists())
            if derniere:
                # #829 — l'OO va être supprimé : refusé s'il emporte du suivi,
                # contrôlé AVANT le retrait du lien, qui le supprime (signal,
                # #832) ; #885 — les actions sans suivi qu'il laisserait
                # orphelines partent avec lui.
                supprimer_sans_orphelines(
                    oo, confirme=confirmation_donnee(request), acteur=request.user)
                return Response(status=status.HTTP_204_NO_CONTENT)
            oo.pressions.remove(pression_id)

        oo.id_utilisateur_maj = request.user
        oo.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(
            ObjectifOperationnelSerializer(
                self.get_queryset().get(pk=oo.pk), context=self.get_serializer_context()
            ).data,
            status=status.HTTP_200_OK,
        )


class ResultatAttenduViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Résultats Attendus.

    Endpoints:
    - GET /api/plans/resultats-attendus/ - Liste
    - GET /api/plans/resultats-attendus/{id}/ - Détail
    - POST /api/plans/resultats-attendus/ - Créer
    - PATCH /api/plans/resultats-attendus/{id}/ - Modifier
    - DELETE /api/plans/resultats-attendus/{id}/ - Supprimer
    - GET /api/plans/resultats-attendus/by-oo/{oo_id}/ - Par OO
    """

    queryset = ResultatAttendu.objects.select_related(
        'id_oo', 'id_utilisateur_ajout', 'id_utilisateur_maj'
    )

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['libelle', 'description']
    ordering_fields = ['libelle', 'date_ajout', 'date_maj', 'id_ra']
    ordering = ['id_ra']

    def get_plan_for_payload(self, data):
        """#248 — check draft via la première pression liée à l'OO parent."""
        oo_id = data.get('id_oo')
        if not oo_id:
            return None
        try:
            return ObjectifOperationnel.objects.get(pk=oo_id).get_plan_de_gestion()
        except ObjectifOperationnel.DoesNotExist:
            return None

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return ResultatAttenduCreateSerializer
        return ResultatAttenduSerializer

    actions_exploration = ('retrieve', 'by_oo')

    def get_queryset(self):
        # Comme pour l'OO (#337), les deux chemins de rattachement sont couverts.
        return scope_by_plan(self.queryset, self.request.user, (
            'id_oo__pressions__id_facteur_influence__enjeux__id_pg',
            'id_oo__id_enjeu__id_pg',
        ), exploration=self.lecture_exploration())

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        Réordonne les résultats attendus d'un OO (#249/#261).

        Payload: { "parent_id": <id_oo>, "ordered_ids": [id1, id2, ...] }
        """
        return do_reorder(self, request, parent_filter='id_oo')

    @staticmethod
    def _assert_draft_or_403(plan):
        """#248 — lève une 403 si le plan n'est pas éditable (hors brouillon)."""
        if plan is None or plan.statut not in CanModifyOnlyDraftPlan.EDITABLE_STATUSES:
            return Response(
                {'detail': CanModifyOnlyDraftPlan.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    @action(detail=True, methods=['post'], url_path='link')
    def link(self, request, pk=None):
        """
        #585 — Partage ce résultat attendu avec un objectif opérationnel de plus.

        POST /api/plans/resultats-attendus/{id}/link/  body: { "oo_id": <int> }

        C'est le MÊME résultat attendu, avec ses indicateurs, qui apparaît alors
        sous les deux objectifs : toute modification se répercute des deux côtés.
        Contraintes : même plan, plan en brouillon.
        """
        ra = self.get_object()
        oo_id = request.data.get('oo_id')
        if not oo_id:
            return Response({'detail': "oo_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        oo = get_object_or_404(ObjectifOperationnel, pk=oo_id)

        plan = ra.get_plan_de_gestion()
        if plan is None or oo.get_plan_de_gestion() != plan:
            return Response(
                {'detail': "Un résultat attendu ne peut être lié qu'à un objectif "
                           "opérationnel du même plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        max_ordre = CorRaOo.objects.filter(id_oo=oo).aggregate(m=Max('ordre'))['m']
        CorRaOo.objects.get_or_create(
            id_ra=ra, id_oo=oo,
            defaults={'ordre': (max_ordre + 1) if max_ordre is not None else 0},
        )
        ra.id_utilisateur_maj = request.user
        ra.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(
            ResultatAttenduSerializer(ra, context=self.get_serializer_context()).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], url_path='copy')
    def copy(self, request, pk=None):
        """
        #585 — Copie ce résultat attendu (et ses indicateurs) vers un objectif.

        Contrairement à ``link`` (entité unique partagée), produit un duplicata
        INDÉPENDANT, modifiable sans impacter l'original.

        POST /api/plans/resultats-attendus/{id}/copy/  body: { "oo_id": <int> }
        """
        from .element_copy import ElementCopyService

        ra = self.get_object()
        oo_id = request.data.get('oo_id')
        if not oo_id:
            return Response({'detail': "oo_id requis."}, status=status.HTTP_400_BAD_REQUEST)
        oo = get_object_or_404(ObjectifOperationnel, pk=oo_id)

        plan = ra.get_plan_de_gestion()
        if plan is None or oo.get_plan_de_gestion() != plan:
            return Response(
                {'detail': "Un résultat attendu ne peut être copié que vers un "
                           "objectif opérationnel du même plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        nouveau = ElementCopyService.copy_ra(ra, request.user, target_oo=oo)
        return Response(
            ResultatAttenduSerializer(nouveau, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='unlink')
    def unlink(self, request, pk=None):
        """
        #585 — Retire ce résultat attendu d'un objectif opérationnel partagé.

        POST /api/plans/resultats-attendus/{id}/unlink/  body: { "oo_id": <int> }

        L'objectif **porteur** ne peut pas être détaché : ce serait un
        déplacement, pas un départage, et le résultat attendu se retrouverait
        sans parent de référence. Pour supprimer le RA, on le supprime.
        """
        ra = self.get_object()
        oo_id = request.data.get('oo_id')
        if not oo_id:
            return Response({'detail': "oo_id requis."}, status=status.HTTP_400_BAD_REQUEST)

        plan = ra.get_plan_de_gestion()
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        if int(oo_id) == ra.id_oo_id:
            return Response(
                {'detail': "L'objectif opérationnel porteur ne peut pas être détaché. "
                           "Supprimez le résultat attendu, ou détachez-le d'un "
                           "objectif avec lequel il est partagé."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        CorRaOo.objects.filter(id_ra=ra, id_oo_id=oo_id).delete()
        ra.id_utilisateur_maj = request.user
        ra.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(
            ResultatAttenduSerializer(ra, context=self.get_serializer_context()).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=['get'], url_path=r'by-oo/(?P<oo_id>\d+)')
    def by_oo(self, request, oo_id=None):
        """
        Récupérer les résultats attendus d'un objectif opérationnel.

        GET /api/plans/resultats-attendus/by-oo/{oo_id}/

        Inclut les résultats attendus **partagés** avec cet objectif (#585), pas
        seulement ceux dont il est porteur.
        """
        oo = get_object_or_404(ObjectifOperationnel, id_oo=oo_id)
        self.ancrer(oo)
        resultats = self.get_queryset().filter(objectifs_operationnels=oo).distinct()
        return Response({
            'oo_id': int(oo_id),
            'oo_libelle': oo.libelle,
            'resultats_attendus': ResultatAttenduSerializer(resultats, many=True).data,
            'total': resultats.count()
        })


# Import models for stats action
from django.db import models


class CorEnjeuFichierViewSet(viewsets.ModelViewSet):
    """
    #237 — Documents (numériques + références papier) du patrimoine
    « Documents » d'un enjeu géologique.

    - Lecture (list/retrieve/download) : tout utilisateur authentifié, bornée
      par `get_queryset()` aux enjeux des plans accessibles.
    - Écriture (upload/papier/suppression) : référent du plan, sur brouillon
      uniquement (`CanModifyOnlyDraftPlan`).
    """

    queryset = CorEnjeuFichier.objects.all().select_related(
        'id_enjeu', 'id_enjeu__id_pg', 'id_utilisateur_upload'
    )
    serializer_class = CorEnjeuFichierSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = ['id_enjeu', 'support']
    ordering_fields = ['ordre_affichage', 'date_upload', 'nom_fichier']
    ordering = ['ordre_affichage', 'date_upload']

    def get_permissions(self):
        if self.action in ('list', 'retrieve', 'download'):
            return [permissions.IsAuthenticated()]
        return [permissions.IsAuthenticated(), IsReferent(), PeutEcrireLePlan(), CanModifyOnlyDraftPlan()]

    def _accessible_enjeu_ids(self):
        """IDs des enjeux accessibles via le scope de l'EnjeuViewSet."""
        enjeu_viewset = EnjeuViewSet()
        enjeu_viewset.request = self.request
        enjeu_viewset.kwargs = {}
        return enjeu_viewset.get_queryset().values_list('id_enjeu', flat=True)

    def get_queryset(self):
        user = self.request.user
        if user.is_super_admin() or user.is_redacteur_principal():
            return self.queryset
        return self.queryset.filter(id_enjeu__in=self._accessible_enjeu_ids())

    def get_plan_for_payload(self, data):
        """Check draft à la création : remonte le plan depuis l'enjeu."""
        enjeu_id = data.get('id_enjeu')
        if not enjeu_id:
            return None
        try:
            return Enjeu.objects.select_related('id_pg').get(pk=enjeu_id).get_plan_de_gestion()
        except Enjeu.DoesNotExist:
            return None

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_upload=self.request.user)

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        """Télécharger un document numérique : GET /api/plans/enjeux-fichiers/{id}/download/"""
        import os
        import mimetypes
        from django.conf import settings
        from django.http import HttpResponse

        fichier = self.get_object()
        # Scope d'accès (mêmes règles que get_queryset)
        if not self.get_queryset().filter(pk=fichier.pk).exists():
            return Response({'error': 'Permissions insuffisantes'}, status=status.HTTP_403_FORBIDDEN)

        if fichier.support != 'numerique' or not fichier.chemin_fichier:
            return HttpResponse('Document papier : aucun fichier à télécharger',
                                content_type='text/plain; charset=utf-8', status=404)

        chemin = fichier.chemin_fichier
        if not os.path.isabs(chemin):
            chemin = os.path.join(settings.MEDIA_ROOT, chemin)
        if not os.path.exists(chemin):
            return HttpResponse('Fichier non disponible sur le serveur',
                                content_type='text/plain; charset=utf-8', status=404)

        # En flux, en-tête construit par Django (cf. CorPgFichierViewSet.download).
        from apps.search.documents import servir
        return servir(fichier.nom_fichier, chemin, fichier.extension)
