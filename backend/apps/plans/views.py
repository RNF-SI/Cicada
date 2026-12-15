"""
Vues API REST pour les Plans de Gestion.
"""
import json as json_module
import logging
import os
from django.http import JsonResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.contrib.gis.geos import GEOSGeometry
from django.core.files.storage import default_storage
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page

from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.exceptions import PermissionDenied
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiResponse, inline_serializer
from drf_spectacular.types import OpenApiTypes
from rest_framework import serializers as drf_serializers

from config.spectacular import (
    ERREUR_SERIALIZER, FICHIER_XLSX_REQUEST, REPONSE_400, REPONSE_403, REPONSE_404,
    geojson_feature_collection_schema, geojson_feature_schema, reponse_docx, reponse_xlsx,
)

from django.db.models import Count, Exists, OuterRef, Prefetch, Q

from .models import PlanGestion, CorSitePg, CorPgFichier, CorRolePlan
from .serializers import (
    PlanGestionListSerializer, PlanGestionDetailSerializer,
    PlanGestionGeoJSONSerializer,
    PlanDuplicateOptionsSerializer,
    CorSitePgSerializer, CorPgFichierSerializer
)
from .services import PlanDuplicationService
from apps.core.services import ActivityService
from .services_import import (
    build_arborescence_workbook,
    build_example_workbook,
    parse_workbook,
    validate_import,
    execute_import,
    ArborescenceImportError,
    describe_schema,
    public_parsed,
    sanitize_parsed,
    read_any_workbook,
    count_existing_arborescence,
)
from .services_export_arbo import build_presentation_workbook
from .services_export_word import build_plan_docx
from .services_export_fiche_action import build_fiche_action_workbook
from .services_export_fiche_action_word import build_fiche_action_docx
from .services_export_grille import build_grille_workbook
from .services_export_budget_rh import (
    build_rh_previsionnel_workbook,
    build_rh_suivi_workbook,
    build_budget_previsionnel_workbook,
    build_budget_suivi_workbook,
)
from .services_import_actions import (
    build_actions_workbook,
    build_actions_example_workbook,
    parse_actions_workbook,
    validate_actions_import,
    execute_actions_import,
)
from urllib.parse import quote as _url_quote
from .filters import PlanGestionFilter, CorPgFichierFilter
from apps.users.permissions import (
    IsReferent, IsSuperAdmin, IsAdminOrganisme
)
from apps.users.pagination import StandardPagination
from .permissions import CanCreatePlan, CanModifyOnlyDraftPlan, PeutEcrireLePlan
from .access import (
    ids_indicateurs_reponse, plan_operation_ids, user_can_access_plan,
    user_can_manage_plan, user_can_write_plan,
)
from .exploration import LectureExplorationMixin


# Sentinel pour distinguer "step manquant" de "step=null" dans csrpn_step.
_MISSING = object()


# Schémas OpenAPI partagés par les endpoints GeoJSON des plans.
PLAN_GEOJSON_PROPERTIES = inline_serializer(
    name='PlanGeoJSONProperties',
    fields={
        'id_pg': drf_serializers.IntegerField(),
        'nom': drf_serializers.CharField(),
        'slug': drf_serializers.CharField(),
        'periode_gestion': drf_serializers.CharField(),
        'gestion_partagee': drf_serializers.BooleanField(),
        'statut': drf_serializers.CharField(),
        'statut_display': drf_serializers.CharField(),
        'nb_sites': drf_serializers.IntegerField(),
    },
)
PLAN_GEOJSON_FEATURE = geojson_feature_schema(PLAN_GEOJSON_PROPERTIES, name='PlanGeoJSONFeature')
PLAN_GEOJSON_FEATURE_COLLECTION = geojson_feature_collection_schema(
    PLAN_GEOJSON_PROPERTIES, name='PlanGeoJSONFeatureCollection')

# #770 — classeur d'actions + appariements du référentiel de la structure.
IMPORT_ACTIONS_REQUEST = {
    'multipart/form-data': inline_serializer(
        name='ImportActionsUpload',
        fields={
            'file': drf_serializers.FileField(help_text='Classeur .xlsx'),
            'appariements': drf_serializers.CharField(
                required=False,
                help_text="JSON {type du référentiel de la structure: id du type Gestref}, "
                          "choisis à l'étape « Correspondance avec Gestref » (#770). "
                          "Le rapport renvoie `appariements` et `organisme_appariement`."),
        },
    ),
}
RAPPORT_IMPORT_RESPONSE = OpenApiResponse(
    response=OpenApiTypes.OBJECT,
    description="Rapport de validation : anomalies par onglet / ligne et décompte de ce qui serait créé.",
)
IMPORT_CREE_RESPONSE = OpenApiResponse(
    response=inline_serializer(
        name='ImportCree',
        fields={
            'created': drf_serializers.DictField(child=drf_serializers.IntegerField(),
                                                 help_text="Nombre d'objets créés par type"),
            'total': drf_serializers.IntegerField(),
        },
    ),
    description='Import effectué',
)
IMPORT_ECHEC_RESPONSE = OpenApiResponse(
    response=OpenApiTypes.OBJECT, description='Rapport de validation en échec, ou `{"error": "..."}`')
IMPORT_SUIVI_RESPONSE = OpenApiResponse(
    response=OpenApiTypes.OBJECT,
    description="Mode `replace` refusé : le plan porte du suivi saisi, qui disparaîtrait avec "
                "l'arborescence. `{code: \"porte_du_suivi\", detail, elements: [{type, libelle, suivi, ou}]}`")
IMPORT_MODE_PARAM = OpenApiParameter(
    'mode', OpenApiTypes.STR, OpenApiParameter.QUERY, required=False, enum=['create', 'add', 'replace'],
    description="create (défaut, refuse si le plan a déjà une arborescence), add (ajout), "
                "replace (remplacement destructif). Accepté aussi dans le corps.",
)
DONNEES_ARBORESCENCE_REQUEST = inline_serializer(
    name='DonneesArborescence',
    fields={
        'data': drf_serializers.DictField(help_text='Onglets → lignes, au format décrit par import-arborescence-schema'),
        'mode': drf_serializers.ChoiceField(choices=['create', 'add', 'replace'], required=False),
    },
)

logger = logging.getLogger(__name__)

# #961 — même refus par les deux gestes de rattachement direct
SITE_ARCHIVE_NON_RATTACHABLE = "Ce site est archivé : il ne se rattache plus à un plan de gestion."


class PlanGestionViewSet(LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Plans de Gestion.

    Fonctionnalités:
    - CRUD complet avec permissions
    - Filtres avancés (statut, période, organisme, sites)
    - Recherche textuelle
    - Support GeoJSON
    - Gestion de fichiers
    - Assignation de sites et référents
    """

    def _can_manage_plan(self, user, plan):
        """Vérifie si l'utilisateur peut gérer ce plan (admin_og+ ou référent).

        #714 — l'appartenance à un organisme rédacteur ne suffit plus : le
        collègue d'un rédacteur externe n'a aucun droit sur le plan.
        """
        from .access import user_can_write_plan
        return user_can_write_plan(user, plan)

    @staticmethod
    def _lien_direct_refuse(user, site):
        """Lien plan ↔ site sans validation : seulement pour qui gère aussi le site.

        Règle du lien plan-site : super admin, rédacteur principal, ou
        gestionnaire du site (référent validé, admin de son organisme). Les
        autres passent par ``request_plan_site_link``, validée côté site.
        """
        from .access import has_global_plan_access
        if has_global_plan_access(user) or user.can_manage_site(site):
            return None
        return Response({
            'error': "Ce site n'est pas l'un de ceux que vous gérez : demandez le lien, "
                     "il sera validé par les gestionnaires du site.",
            'code': 'lien_a_demander',
        }, status=status.HTTP_403_FORBIDDEN)

    def _can_export_plan(self, user, plan):
        """Vérifie si l'utilisateur peut exporter ce plan.

        Les exports (documents rédigés, classeurs de présentation, budget, RH,
        arborescence) extraient l'intégralité du contenu du plan : ils sont
        réservés aux référents du plan et aux gestionnaires (admin organisme,
        rédacteur principal, super admin). Un utilisateur simplement lié au plan
        (membre `CorRolePlan`, utilisateur rattaché à un site du plan…) le
        consulte en lecture seule dans l'application mais ne peut pas en
        extraire les documents.

        Mêmes personnes que pour gérer le plan (`user_can_manage_plan`),
        exposé sur le plan (`peut_exporter`). Règle unique :
        :func:`apps.plans.access.user_can_export_plan` (aussi exposée sur le plan,
        `peut_exporter`).
        """
        from .access import user_can_export_plan
        return user_can_export_plan(user, plan)

    def _get_plan_for_export(self, suivi=False):
        """Retourne le plan courant après contrôle du droit d'export (403 sinon).

        ``suivi=True`` pour les exports qui contiennent le suivi (réalisé,
        planification ajustée) : il faut en plus le droit de lire le suivi —
        sans quoi le rédacteur externe, référent du plan, le lisait par l'export
        alors que l'application le lui cache (#700).
        """
        from .access import assert_suivi_access
        plan = self.get_object()
        if not self._can_export_plan(self.request.user, plan):
            raise PermissionDenied(
                "Vous devez être référent de ce plan pour exporter son contenu."
            )
        if suivi:
            assert_suivi_access(self.request.user, plan, lecture=True)
        return plan

    def _can_delete_plan(self, user, plan):
        """Suppression : qui gère le plan (`user_can_manage_plan`) — référents,
        admin d'un organisme gestionnaire, rédacteur principal, super admin.
        Une version validée ou terminée ne se supprime pas, sauf par le super
        admin (contrôlé par l'appelant).
        """
        from .access import user_can_manage_plan
        return user_can_manage_plan(user, plan)

    def destroy(self, request, *args, **kwargs):
        """Suppression d'un plan de gestion avec notifications.

        - Permissions : référent du plan, admin_og, super_admin
        - Capture les référents/membres/organismes rédacteurs avant la suppression
        - CASCADE Django sur CorSitePg, CorRolePlan, CorRedacteurPlan, CorPgFichier,
          Enjeu, Operation, SuiviInventaire — les sites/utilisateurs/organismes
          eux-mêmes ne sont pas supprimés, seules les liaisons le sont
        - Notifie les acteurs liés après suppression
        """
        from apps.notifications.services import NotificationService

        plan = self.get_object()

        if not self._can_delete_plan(request.user, plan):
            return Response(
                {'detail': "Vous n'avez pas les droits pour supprimer ce plan de gestion."},
                status=status.HTTP_403_FORBIDDEN,
            )

        plan_name = plan.nom
        plan_id = plan.id_pg
        deleted_by = request.user

        referent_ids = list(plan.referents.values_list('id_role', flat=True))
        member_ids = list(
            CorRolePlan.objects.filter(plan_de_gestion=plan)
            .values_list('id_role', flat=True)
        )
        org_ids = list(plan.organismes_redacteurs.values_list('uuid_og', flat=True))

        from django.db import transaction
        from .suivi_porte import confirmation_donnee, refuser_suppression_plan_si_suivi
        from .suivi_version import rendre_suivi
        with transaction.atomic():
            rendre_suivi(plan)  # #803 — le suivi du rang revient à la version précédente
            # #940 — le suivi que personne ne reprend ne part pas sans confirmation.
            refuser_suppression_plan_si_suivi(plan, confirme=confirmation_donnee(request))
            plan.delete()

        # #830 — le plan est supprimé : une notification en échec ne doit pas
        # faire croire le contraire (500).
        try:
            NotificationService.notify_plan_deleted(
                plan_name=plan_name,
                plan_id=plan_id,
                deleted_by=deleted_by,
                referent_ids=referent_ids,
                org_ids=org_ids,
                member_ids=member_ids,
            )
        except Exception:
            logger.exception("Plan %s supprimé, notification en échec", plan_id)

        return Response(status=status.HTTP_204_NO_CONTENT)

    queryset = PlanGestion.objects.all().select_related(
        'id_evaluation', 'id_redacteur_type',
        'id_utilisateur_ajout', 'id_utilisateur_maj',
        'plan_parent', 'id_type_document'
    ).prefetch_related('sites__site__id_type_site', 'fichiers', 'referents', 'children', 'membres__id_role')

    pagination_class = StandardPagination
    permission_classes = [permissions.IsAuthenticated, PeutEcrireLePlan, CanModifyOnlyDraftPlan]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]

    def get_permissions(self):
        """Permissions selon l'action."""
        if self.action == 'create':
            # La création d'un plan n'a pas de plan associé existant : pas
            # de check draft à appliquer. Un utilisateur rattaché à un site
            # peut créer un plan sur ce site (cf. CanCreatePlan).
            return [permissions.IsAuthenticated(), CanCreatePlan()]
        return super().get_permissions()
    filterset_class = PlanGestionFilter
    search_fields = [
        'nom', 'commentaire', 'redacteur_nom', 'id_cdr'
    ]
    ordering_fields = [
        'nom', 'annee_debut', 'annee_fin', 'statut', 'date_ajout', 'date_maj'
    ]
    ordering = ['-date_maj']
    
    def get_serializer_class(self):
        """Choisir le serializer selon l'action."""
        if self.action == 'list':
            return PlanGestionListSerializer
        return PlanGestionDetailSerializer
    
    #683 — lecture d'exploration : la fiche d'un plan validé, sa mind map et sa
    # géométrie s'ouvrent à tout utilisateur connecté (réponse élaguée des
    # personnes, fichiers et commentaires). Jamais la liste « mes plans ».
    actions_exploration = (
        'retrieve', 'by_slug', 'mindmap', 'mindmap_inverse', 'geojson',
    )

    def get_queryset(self):
        """Filtrer selon les permissions utilisateur.

        Logique :
        - Super admin : tous les plans
        - Admin organisme : plans des sites de son organisme
        - Référent / Utilisateur : plans de ses sites assignés
          + plans dont il est référent/membre + plans de son organisme

        Query params:
        - scope=mine : exclut les plans de l'organisme auxquels l'utilisateur
          n'a pas accès directement (utilisé par la page de duplication)
        """
        from django.db.models import Q

        user = self.request.user

        # Queryset léger pour la liste (pas de fichiers, évaluations, etc.)
        if getattr(self, 'action', None) == 'list':
            queryset = PlanGestion.objects.select_related(
                'plan_parent', 'id_type_document', 'next_rang_plan',
            ).prefetch_related(
                # #840 — type de site et rang suivant lus par ligne sinon ; le
                # contour des sites (MultiPolygon complet) n'est pas lu en liste.
                Prefetch('sites', queryset=CorSitePg.objects.select_related(
                    'site__id_type_site').defer('site__geom', 'site__geom_pt')),
                'referents', 'membres__id_role'
            ).annotate(
                children_count=Count('children', distinct=True),
                enjeux_count=Count('enjeux', distinct=True),
                # #840 — sinon `has_draft_child()` faisait une requête par plan.
                _a_brouillon_enfant=Exists(PlanGestion.objects.filter(
                    plan_parent=OuterRef('pk'), statut='draft')),
                # #939 — idem pour `est_remplacee()`.
                _remplacee=Exists(PlanGestion.objects.filter(
                    plan_parent=OuterRef('pk'), rang=OuterRef('rang'))),
            )
        else:
            queryset = self.queryset
        scope = self.request.query_params.get('scope')

        # Super admin / rédacteur principal : voir tous les plans. Le RP doit
        # sortir ici : son périmètre ``Q()`` (tout) disparaîtrait une fois OR-é
        # au périmètre d'exploration ci-dessous (``Q() | X`` vaut ``X``), et il
        # ne verrait plus que les plans validés — pas même ceux qu'il crée.
        if user.is_super_admin() or user.is_redacteur_principal():
            return queryset

        # #683 — lecture d'exploration : un plan validé est consultable par
        # tout utilisateur connecté, sur les seules actions de lecture listées.
        if self.lecture_exploration():
            queryset = queryset.filter(
                self._q_lecture(user, scope) | Q(statut__in=PlanGestion.VALIDATED_STATUSES)
            ).distinct()
            return queryset
        return queryset.filter(self._q_lecture(user, scope)).distinct()

    def _q_lecture(self, user, scope):
        """``Q`` du périmètre de lecture ordinaire (hors accès global :
        super admin et rédacteur principal sortent avant, cf. get_queryset)."""

        # Admin organisme : voir les plans des sites de son organisme
        # (#714 — être organisme rédacteur n'ouvre pas le plan).
        if user.is_admin_organisme() and user.id_organisme:
            return Q(sites__site__corogsite__uuid_og=user.id_organisme)

        # #700 — Rédacteur externe : seulement les plans auxquels il a été
        # rattaché (sur demande validée par l'OG) — jamais par son organisme.
        if user.is_redacteur():
            return Q(referents=user) | Q(membres__id_role=user)

        # Référent / Utilisateur : plans personnels + plans de l'organisme
        conditions = Q()

        # Plans des sites assignés à l'utilisateur
        conditions |= Q(sites__site__corrolesite__id_role=user)

        # Plans dont il est référent
        conditions |= Q(referents=user)

        # Plans dont il est membre direct (CorRolePlan)
        conditions |= Q(membres__id_role=user)

        # Plans de son organisme (pour pouvoir en demander l'accès)
        # Exclus si scope=mine (ex: page de duplication)
        if scope != 'mine' and user.id_organisme:
            conditions |= Q(sites__site__corogsite__uuid_og=user.id_organisme)

        return conditions
    
    def perform_create(self, serializer):
        """Définir l'utilisateur créateur et, le cas échéant, rattacher le plan
        au plan validé du rang précédent (conserve la chaîne de versions).

        Le frontend peut envoyer `plan_parent_id` lors de la création standard
        d'un PG (page « Créer un plan ») quand l'utilisateur confirme le
        rattachement au plan validé du rang précédent sur le même site. On
        valide ce parent côté serveur avant de poser le lien.

        Atomique : une erreur après l'insertion du plan (sites, référents…)
        ne doit pas laisser un plan à moitié créé.
        """
        from django.db import transaction

        with transaction.atomic():
            self._create_plan(serializer)

    def _create_plan(self, serializer):
        from .access import has_global_plan_access

        user = self.request.user
        plan = serializer.save(id_utilisateur_ajout=user, id_utilisateur_maj=user)

        # Le créateur devient référent de son plan. Sans cela, un non-admin
        # (référent/utilisateur) perd immédiatement l'accès en édition sur le
        # plan qu'il vient de créer : côté frontend `canEditPlan` /
        # `canManageLifecycle` exigent le statut de référent du plan pour les
        # non-admins. Idempotent vis-à-vis d'éventuels `referents_ids` envoyés.
        # #736 — sauf super admin et rédacteur principal : ils ont déjà tous
        # les droits sur le plan, la trace de création suffit.
        if not has_global_plan_access(user):
            plan.referents.add(user)

        parent_id = self.request.data.get('plan_parent_id')
        if parent_id and not plan.plan_parent_id:
            parent = PlanGestion.objects.filter(pk=parent_id).first()
            if parent and self._is_valid_rang_parent(parent, plan) \
                    and user_can_write_plan(user, parent):
                plan.plan_parent = parent
                plan.save(update_fields=['plan_parent'])

    @staticmethod
    def _is_valid_rang_parent(parent, plan):
        """Vrai si `parent` est un parent de rang valide pour `plan` lors d'une
        création standard : rang strictement inférieur et au moins un site en
        commun. Le statut du parent n'est PAS contraint — on autorise aussi le
        rattachement à un plan en **brouillon** (anti-prolifération : permet de
        chaîner un nouveau rang à un plan existant non encore validé)."""
        if parent.pk == plan.pk:
            return False
        if (parent.rang or 1) >= (plan.rang or 1):
            return False
        plan_sites = set(plan.sites.values_list('site_id', flat=True))
        parent_sites = set(parent.sites.values_list('site_id', flat=True))
        return bool(plan_sites & parent_sites)

    def perform_update(self, serializer):
        """Définir l'utilisateur modificateur et, le cas échéant, mettre à jour
        le rattachement au plan du rang précédent (chaîne de versions).

        Le formulaire de modification peut envoyer `plan_parent_id` pour
        **établir un lien entre les rangs de deux PG séparés** (#506) :
        - une valeur valide → pose/remplace le lien (après validation serveur) ;
        - `null` / `0` / chaîne vide → retire le lien (plan redevenu indépendant).
        Si la clé est absente du payload, le rattachement courant est inchangé.

        #954 — un changement de dates décale ou non la programmation des
        actions (`programmation_dates`) et efface, une fois confirmé, le suivi
        des années touchées (`dates_plan`) : contrôlé avant l'enregistrement,
        appliqué dans la même transaction.
        """
        from django.db import transaction

        from . import dates_plan

        with transaction.atomic():
            changement = dates_plan.preparer(serializer.instance, serializer.validated_data, self.request)
            plan = serializer.save(id_utilisateur_maj=self.request.user)
            if changement is not None:
                dates_plan.appliquer(changement, acteur=self.request.user)
            self._maj_plan_parent(plan)

    def _maj_plan_parent(self, plan):
        """#506 — rattachement au plan du rang précédent (voir `perform_update`)."""
        if 'plan_parent_id' not in self.request.data:
            return

        parent_id = self.request.data.get('plan_parent_id')
        if not parent_id:
            # Détacher explicitement le plan de sa chaîne de versions.
            if plan.plan_parent_id:
                plan.plan_parent = None
                plan.save(update_fields=['plan_parent'])
            return

        # Se rattacher à un plan, c'est agir sur lui (sa chaîne, son retour en
        # brouillon) : il faut le droit d'écrire dans ce plan aussi.
        parent = PlanGestion.objects.filter(pk=parent_id).first()
        if parent and self._is_valid_rang_parent(parent, plan) \
                and user_can_write_plan(self.request.user, parent) \
                and not self._would_create_cycle(parent, plan):
            if plan.plan_parent_id != parent.pk:
                plan.plan_parent = parent
                plan.save(update_fields=['plan_parent'])

    @staticmethod
    def _would_create_cycle(parent, plan):
        """Vrai si rattacher `plan` sous `parent` créerait un cycle, c.-à-d. si
        `parent` est lui-même un descendant de `plan` (remonte la chaîne des
        ancêtres de `parent` jusqu'à la racine)."""
        ancestor = parent
        seen = set()
        while ancestor is not None and ancestor.pk not in seen:
            if ancestor.pk == plan.pk:
                return True
            seen.add(ancestor.pk)
            ancestor = ancestor.plan_parent
        return False
    
    @action(detail=False, methods=['get'], url_path=r'by-slug/(?P<slug>[-\w]+)')
    def by_slug(self, request, slug=None):
        """
        Récupérer un plan par son slug.

        GET /api/plans/plans/by-slug/{slug}/
        """
        plan = get_object_or_404(PlanGestion, slug=slug)

        # Vérifier les permissions via le queryset filtré
        if not self.get_queryset().filter(pk=plan.pk).exists():
            return Response(
                {'error': 'Vous n\'avez pas accès à ce plan'},
                status=status.HTTP_403_FORBIDDEN
            )
        self.ancrer(plan)  # #683

        serializer = PlanGestionDetailSerializer(plan, context={'request': request})
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='for-sites')
    def for_sites(self, request):
        """
        Plans validés/archivés associés à un ou plusieurs sites, groupés par
        site et triés par rang.

        GET /api/plans/plans/for-sites/?site_ids=1,2

        Sert, lors de la création d'un plan, à :
        - alerter si un PG du même rang existe déjà sur le site ;
        - proposer de rattacher le nouveau plan au plan du rang précédent
          (conservation de la chaîne de versions) ;
        - afficher le détail des PG déjà rattachés au site.

        Tous les statuts sont renvoyés, **y compris les brouillons** (anti-
        prolifération : on veut voir tout plan déjà existant sur le site pour
        éviter d'en créer un doublon, et pouvoir s'y rattacher).
        Le scope respecte les permissions de l'utilisateur (get_queryset).
        """
        raw = request.query_params.get('site_ids', '')
        site_ids = [int(c) for c in (chunk.strip() for chunk in raw.split(',')) if c.isdigit()]
        if not site_ids:
            return Response({'sites': []})

        from apps.users.models import Site

        qs = (
            self.get_queryset()
            .filter(sites__site_id__in=site_ids)
            .distinct()
        )
        names = dict(
            Site.objects.filter(id_site__in=site_ids).values_list('id_site', 'nom_site')
        )

        sites_payload = []
        for sid in site_ids:
            plans = qs.filter(sites__site_id=sid).order_by('rang', 'version')
            sites_payload.append({
                'site_id': sid,
                'site_nom': names.get(sid),
                'plans': [
                    {
                        'id_pg': p.id_pg,
                        'nom': p.nom,
                        'slug': p.slug,
                        'statut': p.statut,
                        'statut_display': p.get_statut_display(),
                        'rang': p.rang,
                        'version': p.version,
                        'annee_debut': p.annee_debut,
                        'annee_fin': p.annee_fin,
                        'is_mi_parcours': bool(p.is_mi_parcours),
                    }
                    for p in plans
                ],
            })
        return Response({'sites': sites_payload})

    @action(detail=False, methods=['get'], url_path='recherche-acces')
    def recherche_acces(self, request):
        """
        #700 — Recherche d'un plan à rédiger, pour un rédacteur externe.

        GET /api/plans/plans/recherche-acces/?q=<3 caractères minimum>

        Un rédacteur externe ne voit aucun plan tant qu'il n'y a pas été
        rattaché : sans cette recherche, il ne pourrait pas en demander
        l'accès. Elle ne renvoie que de quoi identifier le plan (nom, période,
        statut, sites, organismes gestionnaires) — jamais son contenu — sur le
        nom du plan, le nom ou le code INPN d'un de ses sites. Les plans
        archivés sont exclus : on ne rédige pas un plan terminé.
        """
        if not request.user.is_redacteur():
            raise PermissionDenied("Recherche réservée aux rédacteurs externes.")

        terme = (request.query_params.get('q') or '').strip()
        if len(terme) < 3:
            return Response({'results': []})

        from apps.notifications.models import ValidationRequest

        plans = (
            PlanGestion.objects
            .exclude(statut='archive')
            .filter(
                Q(nom__icontains=terme) |
                Q(sites__site__nom_site__icontains=terme) |
                Q(sites__site__id_inpn__iexact=terme)
            )
            .prefetch_related('sites__site__corogsite_set__uuid_og', 'referents', 'membres')
            .distinct()
            .order_by('nom')[:20]
        )
        user = request.user
        en_attente = set(
            ValidationRequest.objects.filter(
                requester=user, request_type='plan_access', status='pending',
            ).values_list('target_plan_id', flat=True)
        )

        results = []
        for plan in plans:
            sites = [cor.site for cor in plan.sites.all()]
            organismes = sorted({
                cor_og.uuid_og.nom_organisme
                for site in sites for cor_og in site.corogsite_set.all()
                if cor_og.uuid_og.nom_organisme
            })
            results.append({
                'id_pg': plan.id_pg,
                'nom': plan.nom,
                'statut': plan.statut,
                'statut_display': plan.get_statut_display(),
                'annee_debut': plan.annee_debut,
                'annee_fin': plan.annee_fin,
                'sites': [site.nom_site for site in sites],
                'organismes_gestionnaires': organismes,
                'acces': (
                    any(r.pk == user.pk for r in plan.referents.all())
                    or any(m.id_role_id == user.pk for m in plan.membres.all())
                ),
                'demande_en_attente': plan.id_pg in en_attente,
            })
        return Response({'results': results})

    @extend_schema(summary='Plans au format GeoJSON (FeatureCollection)', description="Plans visibles par l'utilisateur qui ont une géométrie, avec les filtres de la liste. Géométries en EPSG:4326.", responses={200: PLAN_GEOJSON_FEATURE_COLLECTION})
    @action(detail=False, methods=['get'])
    def geojson_list(self, request):
        """
        Liste des plans au format GeoJSON FeatureCollection.

        GET /api/plans/geojson_list/
        """
        queryset = self.filter_queryset(self.get_queryset())
        queryset = queryset.filter(geometrie__isnull=False)
        
        features = []
        for plan in queryset:
            serializer = PlanGestionGeoJSONSerializer(plan)
            feature = {
                'type': 'Feature',
                'geometry': json_module.loads(plan.geometrie.json) if plan.geometrie else None,
                'properties': serializer.data
            }
            features.append(feature)
        
        geojson = {
            'type': 'FeatureCollection',
            'features': features
        }
        
        return Response(geojson)
    
    @extend_schema(summary='Un plan au format GeoJSON (Feature)', responses={200: PLAN_GEOJSON_FEATURE, 404: OpenApiResponse(response=ERREUR_SERIALIZER, description='Plan introuvable ou sans géométrie')})
    @action(detail=True, methods=['get'])
    def geojson(self, request, pk=None):
        """
        Plan individuel au format GeoJSON Feature.
        
        GET /api/plans/{id}/geojson/
        """
        plan = self.get_object()
        
        if not plan.geometrie:
            return Response({'error': 'Ce plan n\'a pas de géométrie'}, 
                          status=status.HTTP_404_NOT_FOUND)
        
        serializer = PlanGestionGeoJSONSerializer(plan)
        feature = {
            'type': 'Feature',
            'geometry': json_module.loads(plan.geometrie.json),
            'properties': serializer.data
        }

        return Response(feature)
    
    @action(detail=True, methods=['post'],
            permission_classes=[permissions.IsAuthenticated])
    def assign_site(self, request, pk=None):
        """
        Assigner un site à un plan.

        POST /api/plans/{id}/assign_site/
        Body: {"site_id": 123, "rang": 1, "commentaire": "Site principal"}
        """
        plan = self.get_object()

        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                          status=status.HTTP_403_FORBIDDEN)
        site_id = request.data.get('site_id')
        rang = request.data.get('rang')
        commentaire = request.data.get('commentaire', '')
        
        if not site_id:
            return Response({'error': 'site_id requis'}, 
                          status=status.HTTP_400_BAD_REQUEST)
        
        try:
            from apps.users.models import Site
            site = Site.objects.get(id_site=site_id)
            if not CorSitePg.objects.filter(plan_de_gestion=plan, site=site).exists():
                refus = self._lien_direct_refuse(request.user, site)
                if refus is not None:
                    return refus
                if site.est_archive:  # #961
                    return Response({'error': SITE_ARCHIVE_NON_RATTACHABLE, 'code': 'site_archive'},
                                    status=status.HTTP_400_BAD_REQUEST)

            # Créer ou mettre à jour la relation
            cor_site_pg, created = CorSitePg.objects.update_or_create(
                plan_de_gestion=plan,
                site=site,
                defaults={
                    'rang': rang,
                    'commentaire': commentaire
                }
            )

            serializer = CorSitePgSerializer(cor_site_pg)

            return Response({
                'message': 'Site assigné avec succès' if created else 'Relation mise à jour',
                'relation': serializer.data
            })

        except Site.DoesNotExist:
            return Response({'error': 'Site non trouvé'},
                          status=status.HTTP_404_NOT_FOUND)
    
    @action(detail=True, methods=['delete'],
            permission_classes=[permissions.IsAuthenticated])
    def remove_site(self, request, pk=None):
        """
        Retirer un site d'un plan.

        DELETE /api/plans/{id}/remove_site/?site_id=123
        """
        plan = self.get_object()

        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                          status=status.HTTP_403_FORBIDDEN)
        site_id = request.query_params.get('site_id')
        
        if not site_id:
            return Response({'error': 'site_id requis'}, 
                          status=status.HTTP_400_BAD_REQUEST)
        
        try:
            cor_site_pg = CorSitePg.objects.get(
                plan_de_gestion=plan,
                site__id_site=site_id
            )

            cor_site_pg.delete()

            return Response({'message': 'Site retiré du plan'})

        except CorSitePg.DoesNotExist:
            return Response({'error': 'Relation non trouvée'},
                          status=status.HTTP_404_NOT_FOUND)

    @action(detail=True, methods=['post'],
            permission_classes=[permissions.IsAuthenticated])
    def replace_site(self, request, pk=None):
        """
        Remplacer un site par un autre dans un plan.
        Utile pour réassigner un plan lié à un site rejeté/invalide.

        POST /api/plans/{id}/replace_site/
        Body: {"old_site_id": 123, "new_site_id": 456}
        """
        from apps.users.models import Site

        plan = self.get_object()

        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                          status=status.HTTP_403_FORBIDDEN)
        old_site_id = request.data.get('old_site_id')
        new_site_id = request.data.get('new_site_id')

        if not old_site_id or not new_site_id:
            return Response({'error': 'old_site_id et new_site_id sont requis'},
                          status=status.HTTP_400_BAD_REQUEST)

        # Vérifier que le nouveau site existe
        try:
            new_site = Site.objects.get(id_site=new_site_id)
        except Site.DoesNotExist:
            return Response({'error': 'Nouveau site non trouvé'},
                          status=status.HTTP_404_NOT_FOUND)
        refus = self._lien_direct_refuse(request.user, new_site)
        if refus is not None:
            return refus

        # Vérifier que l'ancien site est bien lié au plan
        try:
            old_cor = CorSitePg.objects.get(
                plan_de_gestion=plan,
                site__id_site=old_site_id
            )
        except CorSitePg.DoesNotExist:
            return Response({'error': 'Ancien site non lié à ce plan'},
                          status=status.HTTP_404_NOT_FOUND)

        # Vérifier que le nouveau site n'est pas déjà lié
        if CorSitePg.objects.filter(plan_de_gestion=plan, site=new_site).exists():
            # Le nouveau site est déjà lié, on supprime juste l'ancien
            old_cor.delete()
            return Response({
                'message': 'Ancien site retiré (le nouveau était déjà lié)',
                'plan_id': plan.id_pg
            })

        # Remplacer: mettre à jour l'association existante
        old_cor.site = new_site
        old_cor.save()

        # Mettre à jour le modificateur
        plan.id_utilisateur_maj = request.user
        plan.save(update_fields=['id_utilisateur_maj', 'date_maj'])

        return Response({
            'message': f'Site remplacé avec succès',
            'plan_id': plan.id_pg,
            'old_site_id': old_site_id,
            'new_site_id': new_site_id,
            'new_site_name': new_site.nom_site
        })

    @action(detail=True, methods=['post'],
            permission_classes=[permissions.IsAuthenticated])
    def assign_referent(self, request, pk=None):
        """
        Assigner un référent à un plan.

        POST /api/plans/{id}/assign_referent/
        Body: {"referent_id": 123}
        """
        plan = self.get_object()

        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                          status=status.HTTP_403_FORBIDDEN)
        referent_id = request.data.get('referent_id')

        if not referent_id:
            return Response({'error': 'referent_id requis'},
                          status=status.HTTP_400_BAD_REQUEST)

        try:
            from apps.users.models import Role
            referent = Role.objects.get(id_role=referent_id)

            plan.referents.add(referent)

            # Sync CorRolePlan
            CorRolePlan.objects.update_or_create(
                id_role=referent,
                plan_de_gestion=plan,
                defaults={'referent': True}
            )

            return Response({'message': f'Référent {referent} assigné au plan'})

        except Role.DoesNotExist:
            return Response({'error': 'Utilisateur non trouvé'},
                          status=status.HTTP_404_NOT_FOUND)

    @action(detail=True, methods=['post'], url_path='assign-redacteur-externe',
            permission_classes=[permissions.IsAuthenticated])
    def assign_redacteur_externe(self, request, pk=None):
        """
        #714 — Rattacher un utilisateur au plan en tant que rédacteur externe.

        POST /api/plans/plans/{id}/assign-redacteur-externe/
        Body: {"user_id": 123}

        Lui attribue le rôle de rédacteur externe (s'il est utilisateur simple)
        et le rend référent du plan ; son organisme devient organisme rédacteur
        (signal), sans ouvrir le plan à ses collègues. Le retrait passe par
        ``remove_member`` : il révoque l'accès au plan, pas le rôle.
        """
        from apps.users.models import Role

        plan = self.get_object()
        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                            status=status.HTTP_403_FORBIDDEN)
        user_id = request.data.get('user_id')
        if not user_id:
            return Response({'error': 'user_id requis'}, status=status.HTTP_400_BAD_REQUEST)
        target = Role.objects.filter(id_role=user_id).first()
        if target is None:
            return Response({'error': 'Utilisateur non trouvé'}, status=status.HTTP_404_NOT_FOUND)
        if target.is_superuser or target.role_level not in ('utilisateur', 'redacteur'):
            return Response(
                {'error': "Seul un utilisateur simple peut devenir rédacteur externe."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # Devenir rédacteur externe retire l'accès par ses sites et son
        # organisme : un référent ne l'impose pas à un compte qui en a.
        if target.role_level == 'utilisateur' and not request.user.is_super_admin():
            from apps.users.models import CorRoleSite
            attaches = (
                CorRoleSite.objects.filter(id_role=target).exists()
                or CorRolePlan.objects.filter(id_role=target).exclude(plan_de_gestion=plan).exists()
            )
            if attaches:
                return Response({
                    'error': "Cet utilisateur est rattaché à des sites ou à d'autres plans : "
                             "en faire un rédacteur externe lui retirerait ces accès. "
                             "Seul un super administrateur peut le faire.",
                    'code': 'utilisateur_rattache',
                }, status=status.HTTP_403_FORBIDDEN)

        from django.db import transaction

        with transaction.atomic():
            if target.role_level != 'redacteur':
                target.role_level = 'redacteur'
                target.save(update_fields=['role_level'])
                from apps.core.services import ActivityService
                ActivityService.log_activity(
                    actor=request.user,
                    action='status_change',
                    entity_type='user',
                    entity_id=target.pk,
                    entity_name=target.get_full_name(),
                    description=f'Passé Rédacteur externe (plan « {plan.nom} »)',
                    related_user=target,
                    related_plan=plan,
                )
            plan.referents.add(target)
            CorRolePlan.objects.update_or_create(
                id_role=target, plan_de_gestion=plan, defaults={'referent': True}
            )

        return Response({'message': f'Rédacteur externe {target} rattaché au plan'})

    @extend_schema(
        summary="Rédacteurs externes de l'instance",
        description=(
            "#737 — Comptes « Rédacteur externe » actifs de toute l'instance, quel que soit "
            "leur organisme, proposés dans « Gérer les utilisateurs du plan ». Réservé aux "
            "référents du plan et aux gestionnaires."
        ),
        responses={200: inline_serializer('RedacteurExterneDisponible', fields={
            'id_role': drf_serializers.IntegerField(),
            'email': drf_serializers.EmailField(),
            'nom_role': drf_serializers.CharField(allow_null=True),
            'prenom_role': drf_serializers.CharField(allow_null=True),
            'nom_organisme': drf_serializers.CharField(allow_null=True),
        }, many=True)},
    )
    @action(detail=True, methods=['get'], url_path='redacteurs-externes', pagination_class=None,
            permission_classes=[permissions.IsAuthenticated])
    def redacteurs_externes(self, request, pk=None):
        """
        #737 — Rédacteurs externes que l'on peut rattacher au plan.

        GET /api/plans/plans/{id}/redacteurs-externes/

        `/api/users/` borne un admin organisme à son organisme et un référent à
        son propre profil : un bureau d'étude n'y apparaît jamais. Le rédacteur
        externe étant par nature extérieur à l'organisme gestionnaire, on les
        expose ici, à qui gère le plan, avec le strict nécessaire pour les choisir.
        """
        from apps.users.models import Role

        plan = self.get_object()
        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                            status=status.HTTP_403_FORBIDDEN)
        redacteurs = (Role.objects.filter(role_level='redacteur', active=True)
                      .select_related('id_organisme').order_by('nom_role', 'prenom_role'))
        return Response([
            {
                'id_role': r.id_role,
                'email': r.email,
                'nom_role': r.nom_role,
                'prenom_role': r.prenom_role,
                'nom_organisme': r.id_organisme.nom_organisme if r.id_organisme_id else None,
            }
            for r in redacteurs
        ])

    @extend_schema(
        summary="Comptes des organismes gestionnaires du plan",
        description=(
            "#900 — Comptes actifs des organismes qui gèrent les sites du plan, proposés "
            "dans « Gérer les utilisateurs du plan ». Un référent qui n'est pas "
            "administrateur n'en voit aucun par `/api/users/`. Réservé aux référents du "
            "plan et aux gestionnaires."
        ),
        responses={200: inline_serializer('UtilisateurGestionnaireDisponible', fields={
            'id_role': drf_serializers.IntegerField(),
            'email': drf_serializers.EmailField(),
            'nom_role': drf_serializers.CharField(allow_null=True),
            'prenom_role': drf_serializers.CharField(allow_null=True),
            'nom_organisme': drf_serializers.CharField(allow_null=True),
            'role_level': drf_serializers.CharField(),
        }, many=True)},
    )
    @action(detail=True, methods=['get'], url_path='utilisateurs-gestionnaires', pagination_class=None,
            permission_classes=[permissions.IsAuthenticated])
    def utilisateurs_gestionnaires(self, request, pk=None):
        """
        #900 — Collègues que l'on peut ajouter au plan comme membre ou référent.

        GET /api/plans/plans/{id}/utilisateurs-gestionnaires/

        Périmètre du plan : les comptes actifs (ni en attente, ni anonymisés) des
        organismes qui gèrent l'un de ses sites — en gestion partagée, ceux de
        chaque organisme. Même forme que `redacteurs-externes` (#737).
        """
        from apps.users.models import CorOgSite, Role

        plan = self.get_object()
        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                            status=status.HTTP_403_FORBIDDEN)
        organismes = CorOgSite.objects.filter(
            id_site__in=CorSitePg.objects.filter(plan_de_gestion=plan).values('site_id'),
        ).values('uuid_og_id')
        comptes = (Role.objects.filter(id_organisme__in=organismes, active=True,
                                       pending_validation=False, is_anonymized=False)
                   .select_related('id_organisme').order_by('nom_role', 'prenom_role'))
        return Response([
            {
                'id_role': r.id_role,
                'email': r.email,
                'nom_role': r.nom_role,
                'prenom_role': r.prenom_role,
                'nom_organisme': r.id_organisme.nom_organisme if r.id_organisme_id else None,
                # Contexte affiché sous chaque proposition (organisme · rôle).
                'role_level': r.role_level,
            }
            for r in comptes
        ])

    @action(detail=True, methods=['delete'],
            permission_classes=[permissions.IsAuthenticated])
    def remove_referent(self, request, pk=None):
        """
        Retirer un référent d'un plan.

        DELETE /api/plans/{id}/remove_referent/?referent_id=123
        """
        plan = self.get_object()

        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                          status=status.HTTP_403_FORBIDDEN)
        referent_id = request.query_params.get('referent_id')

        if not referent_id:
            return Response({'error': 'referent_id requis'},
                          status=status.HTTP_400_BAD_REQUEST)

        try:
            from apps.users.models import Role
            referent = Role.objects.get(id_role=referent_id)

            if referent not in plan.referents.all():
                return Response({'error': 'Ce référent n\'est pas assigné à ce plan'},
                              status=status.HTTP_400_BAD_REQUEST)

            plan.referents.remove(referent)

            # Sync CorRolePlan: downgrade to member (keep association)
            CorRolePlan.objects.filter(
                id_role=referent,
                plan_de_gestion=plan
            ).update(referent=False)

            return Response({'message': f'Référent {referent} retiré du plan'})

        except Role.DoesNotExist:
            return Response({'error': 'Utilisateur non trouvé'},
                          status=status.HTTP_404_NOT_FOUND)

    @extend_schema(
        summary="Renseigner les champs additionnels d'un plan",
        description=(
            "Corps : `{\"valeurs\": {code: valeur}}`. Sur un brouillon, tous les champs "
            "actifs ; sur un plan validé, seuls ceux que l'instance a déclarés "
            "« modifiables sur un plan validé » (409 `plan_verrouille` s'il n'y en a "
            "aucun). Réservé à qui peut écrire dans ce plan. Rend les valeurs "
            "enregistrées et leur forme affichable."
        ),
        request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=['patch'], url_path='champs-additionnels',
            permission_classes=[permissions.IsAuthenticated])
    def champs_additionnels(self, request, pk=None):
        """
        #126 — Champs additionnels du plan, y compris après sa validation.

        Le verrou hors brouillon (#248) protège le contenu du plan. Certains
        champs additionnels n'en font pas partie : l'identifiant qu'un outil
        tiers attribue au document une fois celui-ci validé ne peut, par
        construction, se saisir qu'après. L'instance décide lesquels
        (`ChampAdditionnel.modifiable_plan_valide`).
        """
        from apps.core import champs_additionnels as regles

        plan = self.get_object()
        if not user_can_write_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                            status=status.HTTP_403_FORBIDDEN)
        valeurs = request.data.get('valeurs') if isinstance(request.data, dict) else None
        if not isinstance(valeurs, dict):
            return Response({'valeurs': "Un objet {code: valeur} est attendu."},
                            status=status.HTTP_400_BAD_REQUEST)

        seulement = None
        if plan.statut != 'draft':
            seulement = regles.modifiables_hors_brouillon('plan')
            if not seulement:
                return Response(
                    {'erreur': 'plan_verrouille',
                     'detail': "Aucun champ additionnel ne se modifie sur un plan validé."},
                    status=status.HTTP_409_CONFLICT,
                )
        try:
            plan.champs_additionnels = regles.valider(
                'plan', valeurs, plan.champs_additionnels, seulement=seulement)
        except regles.ErreursChamps as erreur:
            return Response({'champs_additionnels': erreur.erreurs},
                            status=status.HTTP_400_BAD_REQUEST)
        plan.id_utilisateur_maj = request.user
        plan.save(update_fields=['champs_additionnels', 'id_utilisateur_maj', 'date_maj'])
        return Response({
            'champs_additionnels': plan.champs_additionnels,
            'champs_additionnels_affiches': regles.presenter('plan', plan.champs_additionnels),
        })

    @action(detail=True, methods=['post'],
            permission_classes=[permissions.IsAuthenticated])
    def assign_member(self, request, pk=None):
        """
        Ajouter un membre (non-référent) à un plan.

        POST /api/plans/{id}/assign_member/
        Body: {"user_id": 123}
        """
        plan = self.get_object()

        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                          status=status.HTTP_403_FORBIDDEN)
        user_id = request.data.get('user_id')

        if not user_id:
            return Response({'error': 'user_id requis'},
                          status=status.HTTP_400_BAD_REQUEST)

        try:
            from apps.users.models import Role
            user = Role.objects.get(id_role=user_id)

            cor, created = CorRolePlan.objects.get_or_create(
                id_role=user,
                plan_de_gestion=plan,
                defaults={'referent': False}
            )
            if not created and cor.referent:
                return Response({'error': 'Cet utilisateur est déjà référent de ce plan'},
                              status=status.HTTP_400_BAD_REQUEST)
            if not created:
                return Response({'error': 'Cet utilisateur est déjà membre de ce plan'},
                              status=status.HTTP_400_BAD_REQUEST)

            return Response({'message': f'Membre {user} ajouté au plan'})

        except Role.DoesNotExist:
            return Response({'error': 'Utilisateur non trouvé'},
                          status=status.HTTP_404_NOT_FOUND)

    @action(detail=True, methods=['delete'],
            permission_classes=[permissions.IsAuthenticated])
    def remove_member(self, request, pk=None):
        """
        Retirer un membre d'un plan (supprime l'association complètement).

        DELETE /api/plans/{id}/remove_member/?user_id=123
        """
        plan = self.get_object()

        if not self._can_manage_plan(request.user, plan):
            return Response({'error': 'Vous devez être référent de ce plan ou administrateur.'},
                          status=status.HTTP_403_FORBIDDEN)
        user_id = request.query_params.get('user_id')

        if not user_id:
            return Response({'error': 'user_id requis'},
                          status=status.HTTP_400_BAD_REQUEST)

        try:
            from apps.users.models import Role
            user = Role.objects.get(id_role=user_id)

            cor = CorRolePlan.objects.filter(
                id_role=user,
                plan_de_gestion=plan
            ).first()
            est_referent = plan.referents.filter(pk=user.pk).exists()

            # #789 — un référent peut n'avoir aucune ligne CorRolePlan (données
            # antérieures) : on retire des deux, et on ne refuse que s'il n'est
            # dans aucune.
            if not cor and not est_referent:
                return Response({'error': 'Cet utilisateur n\'est pas membre de ce plan'},
                              status=status.HTTP_400_BAD_REQUEST)

            plan.referents.remove(user)
            if cor:
                cor.delete()

            return Response({'message': f'Membre {user} retiré du plan'})

        except Role.DoesNotExist:
            return Response({'error': 'Utilisateur non trouvé'},
                          status=status.HTTP_404_NOT_FOUND)

    @extend_schema(
        summary='Effet d\'un changement de dates sur les actions (#954)',
        description=(
            "Avant de changer les dates du plan : pour chaque choix (« decaler » la "
            "programmation, ou la « conserver » sur ses années), la programmation qui "
            "sera effacée et le suivi qui sera effacé. `choix_requis` : la première année "
            "change et une action porte de la programmation saisie ; sinon seul « conserver » "
            "est rendu. Le changement s'enregistre par la modification du plan, avec "
            "`programmation_dates` et, si du suivi est effacé, `?effacer_suivi=1`. Le suivi "
            "n'est détaillé qu'à qui peut le lire (`suivi_masque`)."),
        parameters=[
            OpenApiParameter('debut', OpenApiTypes.INT, OpenApiParameter.QUERY, required=True,
                             description='Nouvelle première année'),
            OpenApiParameter('fin', OpenApiTypes.INT, OpenApiParameter.QUERY, required=True,
                             description='Nouvelle dernière année'),
        ],
        responses={200: inline_serializer('ApercuDatesPlan', {
            'choix_requis': drf_serializers.BooleanField(),
            'modes': drf_serializers.DictField(child=inline_serializer('EffetDatesPlan', {
                'decalage': drf_serializers.IntegerField(),
                'programmation_perdue': drf_serializers.ListField(child=drf_serializers.DictField()),
                'suivi': drf_serializers.ListField(child=drf_serializers.DictField()),
                'suivi_masque': drf_serializers.BooleanField(),
                'porte_du_suivi': drf_serializers.BooleanField(),
            })),
        }), 400: OpenApiResponse(response=ERREUR_SERIALIZER, description='Années absentes ou invalides')},
    )
    @action(detail=True, methods=['get'], url_path='apercu-dates')
    def apercu_dates(self, request, pk=None):
        """#954 — GET /api/plans/plans/{id}/apercu-dates/?debut=&fin=

        Pas `annee_debut` / `annee_fin` : ce sont des filtres de la liste des
        plans, que `get_object()` appliquerait (404)."""
        from . import dates_plan

        plan = self.get_object()
        try:
            debut = int(request.query_params.get('debut', ''))
            fin = int(request.query_params.get('fin', ''))
        except ValueError:
            return Response({'detail': "debut et fin sont attendues (années)."},
                            status=status.HTTP_400_BAD_REQUEST)
        if fin < debut:
            return Response({'detail': "L'année de fin précède l'année de début."},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(dates_plan.apercu(plan, debut, fin, request.user))

    @action(detail=True, methods=['get'], url_path='mindmap')
    def mindmap(self, request, pk=None):
        """
        Arbre hiérarchique du plan pour la mind map.

        GET /api/plans/plans/{id}/mindmap/
        """
        plan = self.get_object()

        from .models_enjeux import (
            Enjeu, FacteurInfluence, Pression, pressions_du_facteur,
            ObjectifLongTerme, NiveauExigence,
            ObjectifOperationnel, ResultatAttendu
        )
        from .models_indicateurs import Indicateur, Metrique, Mesure
        from .models_operations import (
            Operation, OperationAnnee, FinanceOperation,
            SuiviInventaire, Protocole
        )

        def build_tree():
            root = {
                'name': plan.nom,
                'entityType': 'plan',
                'id': plan.id_pg,
                'children': []
            }

            # Fetch enjeux with deep prefetch
            enjeux = (
                Enjeu.objects
                .filter(id_pg=plan)
                .select_related('id_categorie')
                .prefetch_related(
                    'facteurs_influence__pressions',
                    'objectifs_long_terme__niveaux_exigence_partages__indicateurs__metriques__mesures',
                    'objectifs_long_terme__niveaux_exigence_partages__indicateurs__metriques__operations',
                    'objectifs_long_terme__niveaux_exigence_partages__indicateurs__operations',
                    'facteurs_influence__pressions__objectifs_operationnels__resultats_attendus__indicateurs__metriques__mesures',
                    'facteurs_influence__pressions__objectifs_operationnels__resultats_attendus__indicateurs__metriques__operations',
                    'facteurs_influence__pressions__objectifs_operationnels__resultats_attendus__indicateurs__operations',
                    # #932 — pressions liées au facteur.
                    'facteurs_influence__pressions__cor_facteurs',
                    'facteurs_influence__cor_pressions__id_pression__cor_facteurs',
                    'facteurs_influence__cor_pressions__id_pression__objectifs_operationnels__resultats_attendus__indicateurs__metriques__mesures',
                    'facteurs_influence__cor_pressions__id_pression__objectifs_operationnels__resultats_attendus__indicateurs__metriques__operations',
                    'facteurs_influence__cor_pressions__id_pression__objectifs_operationnels__resultats_attendus__indicateurs__operations',
                    # #337 / #931 — OO rattachés directement à l'enjeu / FCR, sans pression.
                    'objectifs_operationnels_directs__resultats_attendus__indicateurs__metriques__mesures',
                    'objectifs_operationnels_directs__resultats_attendus__indicateurs__metriques__operations',
                    'objectifs_operationnels_directs__resultats_attendus__indicateurs__operations',
                )
                .order_by('id_enjeu')
            )

            # #416 — afficher d'abord les enjeux, puis les FCR (dans chaque
            # groupe, on conserve l'ordre par id_enjeu).
            enjeux = sorted(
                enjeux,
                key=lambda e: (
                    1 if (e.id_categorie and e.id_categorie.mnemonique == 'FCR') else 0,
                    e.id_enjeu,
                ),
            )

            # Un indicateur de réponse appartient à son action : rangé sous le
            # même niveau d'exigence ou résultat attendu pour le contexte, il
            # n'est ni un indicateur d'état ni un indicateur de pression et ne
            # prend pas place dans leurs colonnes (même règle que l'arborescence
            # de l'enjeu, #477).
            ids_reponse = ids_indicateurs_reponse(plan)

            def build_indicateur_node(ind, branche):
                """Build an indicateur node with metriques and their operations nested.

                `branche` (#591) distingue la branche « état actuel → OLT → NE »
                (`etat`, indicateurs d'état) de la branche « facteur → pression
                → OO → RA » (`pression`, indicateurs de pression) : les deux
                portent des indicateurs et des métriques, mais forment des
                colonnes distinctes (couleur et libellé) dans le tableau
                d'arborescence.
                """
                ind_node = {
                    'name': ind.nom_indicateur,
                    'entityType': 'indicateur',
                    'branche': branche,
                    'id': ind.id_indicateur,
                    'children': []
                }
                sous_metrique = set()
                for met in ind.metriques.all():
                    met_node = {
                        'name': met.nom_metrique,
                        'entityType': 'metrique',
                        'branche': branche,
                        'id': met.id_metrique,
                        'children': [],
                    }
                    for op in met.operations.all():
                        sous_metrique.add(op.id_operation)
                        met_node['children'].append({
                            'name': op.libelle,
                            'entityType': 'operation',
                            'id': op.id_operation,
                        })
                    ind_node['children'].append(met_node)
                # #567 — actions rattachées directement à l'indicateur (#367),
                # sans passer par une métrique : les afficher aussi dans l'arbre.
                # #936 — le formulaire rattache aussi à l'indicateur une action
                # qui passe par une de ses métriques (#367/#398) : elle est déjà
                # affichée sous la métrique, ne pas la répéter (même règle que
                # l'export de l'arborescence).
                for op in ind.operations.all():
                    if op.id_operation in sous_metrique:
                        continue
                    ind_node['children'].append({
                        'name': op.libelle,
                        'entityType': 'operation',
                        'id': op.id_operation,
                    })
                return ind_node

            def build_oo_node(oo):
                """OO → RA → indicateurs de pression (→ métriques → actions)."""
                oo_node = {
                    'name': oo.libelle,
                    'entityType': 'oo',
                    'id': oo.id_oo,
                    'children': []
                }
                for ra in oo.resultats_attendus.all():
                    ra_node = {
                        'name': ra.libelle,
                        'entityType': 'resultat_attendu',
                        'id': ra.id_ra,
                        'children': []
                    }
                    for ind in ra.indicateurs.all():
                        if ind.pk in ids_reponse:
                            continue
                        ra_node['children'].append(build_indicateur_node(ind, 'pression'))
                    oo_node['children'].append(ra_node)
                return oo_node

            for enjeu in enjeux:
                is_fcr = enjeu.id_categorie and enjeu.id_categorie.mnemonique == 'FCR'
                enjeu_node = {
                    'name': enjeu.intitule_court or enjeu.libelle,
                    'entityType': 'fcr' if is_fcr else 'enjeu',
                    'id': enjeu.id_enjeu,
                    'slug': enjeu.slug,
                    'children': []
                }

                # Facteurs d'influence + pressions + OO
                # #416 — on construit d'abord les facteurs dans une liste, mais
                # on les rattache APRÈS l'état de l'enjeu (état actuel en premier).
                facteur_nodes = []
                oo_ranges = set()

                # #948 — un OO rattaché à plusieurs couples facteur / pression
                # de cet enjeu n'est pas répété (avec tout son sous-arbre) sous
                # chacun : il forme un nœud `liens_oo` qui porte ses couples,
                # affichés à sa gauche, puis l'OO une seule fois.
                couples = []  # (facteur, pression) dans l'ordre d'affichage
                for facteur in enjeu.facteurs_influence.all():
                    # #932 — et les pressions liées à ce facteur.
                    pressions = list(pressions_du_facteur(facteur))
                    couples.append((facteur, pressions))
                liens_par_oo, oos = {}, {}
                for facteur, pressions in couples:
                    for pression in pressions:
                        for oo in pression.objectifs_operationnels.all():
                            oos.setdefault(oo.id_oo, oo)
                            liens_par_oo.setdefault(oo.id_oo, []).append((facteur, pression))
                partages = {i for i, liens in liens_par_oo.items() if len(liens) > 1}

                def noeud_simple(type_, objet, nom):
                    return {'name': nom, 'entityType': type_, 'id': objet, 'children': []}

                for facteur, pressions in couples:
                    facteur_node = noeud_simple('facteur', facteur.id_facteur_influence, facteur.libelle)
                    for pression in pressions:
                        pression_node = noeud_simple('pression', pression.id_pression, pression.libelle)
                        oos_pression = list(pression.objectifs_operationnels.all())
                        # OO branch (nested under pression)
                        for oo in oos_pression:
                            oo_ranges.add(oo.id_oo)
                            if oo.id_oo not in partages:
                                pression_node['children'].append(build_oo_node(oo))
                        # Pression dont tous les OO sont partagés : elle figure
                        # dans leurs groupes, pas une fois de plus vide ici.
                        if oos_pression and not pression_node['children']:
                            continue
                        facteur_node['children'].append(pression_node)
                    if pressions and not facteur_node['children']:
                        continue
                    facteur_nodes.append(facteur_node)

                for id_oo in liens_par_oo:  # ordre de première apparition
                    if id_oo not in partages:
                        continue
                    facteur_nodes.append({
                        'name': oos[id_oo].libelle,
                        'entityType': 'liens_oo',
                        'id': id_oo,
                        'liens': [
                            {
                                'facteur': noeud_simple('facteur', f.id_facteur_influence, f.libelle),
                                'pression': noeud_simple('pression', p.id_pression, p.libelle),
                            }
                            for f, p in liens_par_oo[id_oo]
                        ],
                        'children': [build_oo_node(oos[id_oo])],
                    })

                # #931 — OO rattachés directement à l'enjeu / FCR (#337) : un FCR
                # se saisit sans facteur d'influence ni pression. Enfants directs
                # de l'enjeu, après les facteurs ; l'écran les aligne sur la
                # colonne des OO. Un OO déjà rangé sous une pression de cet
                # enjeu n'est pas répété (même règle que l'export).
                oo_directs_nodes = [
                    build_oo_node(oo)
                    for oo in sorted(
                        enjeu.objectifs_operationnels_directs.all(),
                        key=lambda o: (o.ordre, o.id_oo),
                    )
                    if oo.id_oo not in oo_ranges
                ]

                # État de l'enjeu -> OLT branch
                # Build a virtual "état de l'enjeu" node from the etat_enjeu text field
                etat_node = {
                    'name': enjeu.etat_enjeu or 'État de l\'enjeu',
                    'entityType': 'etat_enjeu',
                    'id': enjeu.id_enjeu,
                    'children': []
                }
                for olt in enjeu.objectifs_long_terme.all():
                    olt_node = {
                        'name': olt.libelle,
                        'entityType': 'olt',
                        'id': olt.id_olt,
                        'children': []
                    }

                    # Niveaux d'exigence -> Indicateurs -> Metriques/Mesures + Operations
                    for ne in olt.niveaux_exigence_partages.all():  # #963 — NE partagés compris
                        ne_node = {
                            'name': ne.libelle,
                            'entityType': 'niveau_exigence',
                            'id': ne.id_ne,
                            'children': []
                        }
                        for ind in ne.indicateurs.all():
                            if ind.pk in ids_reponse:
                                continue
                            ne_node['children'].append(build_indicateur_node(ind, 'etat'))
                        olt_node['children'].append(ne_node)

                    etat_node['children'].append(olt_node)
                # #416 — état actuel d'abord, puis les facteurs d'influence
                enjeu_node['children'].append(etat_node)
                enjeu_node['children'].extend(facteur_nodes)
                enjeu_node['children'].extend(oo_directs_nodes)

                root['children'].append(enjeu_node)

            # Suivis / Inventaires linked to the plan
            suivis = (
                SuiviInventaire.objects
                .filter(id_pg=plan)
                .prefetch_related('protocoles')
            )
            if suivis.exists():
                suivis_group = {
                    'name': 'Suivis / Inventaires',
                    'entityType': 'suivi',
                    'children': []
                }
                for s in suivis:
                    s_node = {
                        'name': s.intitule or f"Suivi #{s.id_suivi_inventaire}",
                        'entityType': 'suivi',
                        'id': s.id_suivi_inventaire,
                        'children': []
                    }
                    for proto in s.protocoles.all():
                        s_node['children'].append({
                            'name': proto.protocole_campanule_nom or proto.nom_protocole or f"Protocole #{proto.id_protocole}",
                            'entityType': 'protocole',
                            'id': proto.id_protocole
                        })
                    suivis_group['children'].append(s_node)
                root['children'].append(suivis_group)

            return root

        tree = build_tree()
        return Response(tree)

    @action(detail=True, methods=['get'], url_path='mindmap-inverse')
    def mindmap_inverse(self, request, pk=None):
        """
        GET /api/plans/plans/{id}/mindmap-inverse/
        Returns an inverted tree: Operations → Métrique → Indicateur → ... → Enjeu
        """
        plan = self.get_object()
        from .models_enjeux import (
            Enjeu, FacteurInfluence, Pression,
            ObjectifLongTerme, NiveauExigence,
            ObjectifOperationnel, ResultatAttendu,
        )
        from django.db.models import Prefetch
        from .models_indicateurs import Indicateur, Metrique
        from .models_operations import Operation

        # Actions du plan par tous les chemins de l'arborescence — OO rattaché
        # directement à un FCR compris (#931) : même règle que les exports.
        operations = (
            Operation.objects
            .filter(pk__in=plan_operation_ids(plan))
            .select_related(
                'id_indicateur',
                'id_indicateur__id_ne',
                'id_indicateur__id_ne__id_olt',
                'id_indicateur__id_ne__id_olt__id_enjeu',
                'id_indicateur__id_ne__id_olt__id_enjeu__id_categorie',
                'id_indicateur__id_resultat_attendu',
                'id_indicateur__id_resultat_attendu__id_oo',
                'id_indicateur__id_resultat_attendu__id_oo__id_enjeu__id_categorie',
            )
            .prefetch_related(
                'id_indicateur__id_resultat_attendu__id_oo__pressions__id_facteur_influence__enjeux',
                Prefetch('metriques', queryset=Metrique.objects.select_related(
                    'id_indicateur',
                    'id_indicateur__id_ne',
                    'id_indicateur__id_ne__id_olt',
                    'id_indicateur__id_ne__id_olt__id_enjeu',
                    'id_indicateur__id_ne__id_olt__id_enjeu__id_categorie',
                    'id_indicateur__id_resultat_attendu',
                    'id_indicateur__id_resultat_attendu__id_oo',
                    'id_indicateur__id_resultat_attendu__id_oo__id_enjeu__id_categorie',
                ).prefetch_related(
                    'id_indicateur__id_resultat_attendu__id_oo__pressions__id_facteur_influence__enjeux',
                ))
            )
        )

        root = {
            'name': plan.nom,
            'entityType': 'plan',
            'id': plan.id_pg,
            'children': []
        }

        def build_ind_olt_ancestry(ind):
            """Ascendance au niveau indicateur : Indicateur → NE → OLT → État de l'enjeu → Enjeu"""
            ne = ind.id_ne
            olt = ne.id_olt
            enjeu = olt.id_enjeu
            is_fcr = enjeu.id_categorie and enjeu.id_categorie.mnemonique == 'FCR'

            return {
                'name': ind.nom_indicateur,
                'entityType': 'indicateur',
                'branche': 'etat',
                'id': ind.id_indicateur,
                'children': [{
                    'name': ne.libelle,
                    'entityType': 'niveau_exigence',
                    'id': ne.id_ne,
                    'children': [{
                        'name': olt.libelle,
                        'entityType': 'olt',
                        'id': olt.id_olt,
                        'children': [{
                            'name': enjeu.etat_enjeu or 'État de l\'enjeu',
                            'entityType': 'etat_enjeu',
                            'id': enjeu.id_enjeu,
                            'children': [{
                                'name': enjeu.intitule_court or enjeu.libelle,
                                'entityType': 'fcr' if is_fcr else 'enjeu',
                                'id': enjeu.id_enjeu,
                            }]
                        }]
                    }]
                }]
            }

        def build_olt_ancestry(met):
            """Build inverted path: Métrique → Indicateur → NE → OLT → État de l'enjeu → Enjeu"""
            return {
                'name': met.nom_metrique,
                'entityType': 'metrique',
                'branche': 'etat',
                'id': met.id_metrique,
                'children': [build_ind_olt_ancestry(met.id_indicateur)]
            }

        def build_ind_oo_ancestry(ind):
            """Ascendance au niveau indicateur : Indicateur → RA → OO → Pression → Facteur → Enjeu
            Note: OO is M2M with Pression, we pick the first pression for the ancestry path."""
            ra = ind.id_resultat_attendu
            oo = ra.id_oo
            # M2M: pick first pression (prefetched)
            oo_pressions = list(oo.pressions.all())
            pression = oo_pressions[0] if oo_pressions else None
            if pression:
                facteur = pression.id_facteur_influence
                # #552 — facteur partagé entre plusieurs enjeux (M2M) : on retient le
                # premier lié, comme pour la pression ci-dessus (chemin d'ascendance).
                enjeu = facteur.enjeux.first()
            else:
                # #337 / #931 — OO rattaché directement à l'enjeu / FCR : le
                # chemin remonte de l'OO à l'enjeu, sans facteur ni pression.
                facteur = None
                enjeu = oo.id_enjeu
            if not enjeu:
                return None
            is_fcr = enjeu.id_categorie and enjeu.id_categorie.mnemonique == 'FCR'
            enjeu_node = {
                'name': enjeu.intitule_court or enjeu.libelle,
                'entityType': 'fcr' if is_fcr else 'enjeu',
                'id': enjeu.id_enjeu,
            }
            if pression:
                parents_oo = [{
                    'name': pression.libelle,
                    'entityType': 'pression',
                    'id': pression.id_pression,
                    'children': [{
                        'name': facteur.libelle,
                        'entityType': 'facteur',
                        'id': facteur.id_facteur_influence,
                        'children': [enjeu_node],
                    }]
                }]
            else:
                parents_oo = [enjeu_node]

            return {
                'name': ind.nom_indicateur,
                'entityType': 'indicateur',
                'branche': 'pression',
                'id': ind.id_indicateur,
                'children': [{
                    'name': ra.libelle,
                    'entityType': 'resultat_attendu',
                    'id': ra.id_ra,
                    'children': [{
                        'name': oo.libelle,
                        'entityType': 'oo',
                        'id': oo.id_oo,
                        'children': parents_oo,
                    }]
                }]
            }

        def build_oo_ancestry(met):
            """Build inverted path: Métrique → Indicateur → RA → OO → Pression → Facteur → Enjeu"""
            node = build_ind_oo_ancestry(met.id_indicateur)
            if node is None:
                return None
            return {
                'name': met.nom_metrique,
                'entityType': 'metrique',
                'branche': 'pression',
                'id': met.id_metrique,
                'children': [node]
            }

        def build_ancestry_from_indicateur(ind):
            """#567 — ascendance d'une action rattachée directement à un indicateur."""
            if ind.id_ne:
                return build_ind_olt_ancestry(ind)
            if ind.id_resultat_attendu:
                return build_ind_oo_ancestry(ind)
            return None

        # Les indicateurs de réponse mesurent l'action : ils ne la rattachent
        # pas à l'arborescence (voir `mindmap`).
        ids_reponse = ids_indicateurs_reponse(plan)

        # Build operation nodes — group all métriques under each operation
        for op in operations:
            ancestry_children = []
            indicateurs_par_metrique = set()
            for met in op.metriques.all():
                ind = met.id_indicateur
                if not ind or ind.pk in ids_reponse:
                    continue
                indicateurs_par_metrique.add(ind.pk)
                if ind.id_ne:
                    ancestry_children.append(build_olt_ancestry(met))
                elif ind.id_resultat_attendu:
                    node = build_oo_ancestry(met)
                    if node:
                        ancestry_children.append(node)
            # #567 — action rattachée directement à un indicateur (#367), sans
            # métrique : son ascendance part du nœud indicateur. #936 — pas si
            # une métrique de ce même indicateur porte déjà l'action.
            if (
                op.id_indicateur
                and op.id_indicateur_id not in ids_reponse
                and op.id_indicateur_id not in indicateurs_par_metrique
            ):
                node = build_ancestry_from_indicateur(op.id_indicateur)
                if node:
                    ancestry_children.append(node)
            if ancestry_children:
                op_node = {
                    'name': op.libelle,
                    'entityType': 'operation',
                    'id': op.id_operation,
                    'children': ancestry_children
                }
                root['children'].append(op_node)

        return Response(root)

    @action(detail=True, methods=['post'], url_path='duplicate')
    def duplicate(self, request, pk=None):
        """
        Dupliquer un plan de gestion pour en créer une nouvelle version
        (brouillon enfant, même rang). Sert au workflow « créer une nouvelle
        modification » à partir d'un plan validé.

        POST /api/plans/plans/{id}/duplicate/
        Body: {
            "copy_sites": true,
            "copy_referents": true,
            "copy_fichiers": false,
            "copy_enjeux": true,
            "copy_sub_elements": true
        }

        Conditions :
        - Source dans DRAFTABLE_PARENT_STATUSES (valide / modifie / archive).
        - Pas de brouillon enfant déjà présent (règle « un brouillon max
          par parent en même temps »).
        """
        plan = self.get_object()

        if plan.statut not in PlanGestion.DRAFTABLE_PARENT_STATUSES:
            return Response(
                {'error': "Seuls les plans validés (validé, modifié ou archivé) peuvent servir de base pour créer un nouveau plan."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if plan.has_draft_child():
            return Response(
                {'error': "Un brouillon est déjà en cours sur ce plan. Validez ou supprimez le brouillon existant avant d'en créer un nouveau."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if plan.est_remplacee():  # #939
            return Response(
                {'error': PlanGestion.MESSAGE_VERSION_REMPLACEE},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PlanDuplicateOptionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_plan = PlanDuplicationService.duplicate_plan(
            source_plan=plan,
            user=request.user,
            **serializer.validated_data,
        )

        result_serializer = PlanGestionDetailSerializer(new_plan)
        return Response(result_serializer.data, status=status.HTTP_201_CREATED)

    @extend_schema(summary="Exemple de classeur d'arborescence", description="Classeur pédagogique fictif, indépendant de tout plan, illustrant tous les onglets du format d'import d'arborescence. Ouvert à tout utilisateur authentifié.", responses={200: reponse_xlsx('Classeur exemple')})
    @action(detail=False, methods=['get'], url_path='example-arborescence-xlsx',
            permission_classes=[permissions.IsAuthenticated])
    def example_arborescence_xlsx(self, request):
        """
        Télécharger un exemple complet d'arborescence (indépendant d'un plan).

        GET /api/plans/plans/example-arborescence-xlsx/

        Classeur pédagogique fictif, entièrement rempli, illustrant tous les
        onglets et les liens entre eux. Sert de référence aux utilisateurs pour
        comprendre le format avant de remplir le leur.
        """
        content = build_example_workbook()
        filename = 'exemple-arborescence-plan-de-gestion.xlsx'
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        )
        return response

    @extend_schema(summary="Exporter l'arborescence (format d'import)", description="Classeur multi-onglets au format d'import V1, pré-rempli avec l'arborescence du plan. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).", parameters=[OpenApiParameter('empty', OpenApiTypes.BOOL, OpenApiParameter.QUERY, required=False, description='1 = modèle vierge, sans le contenu du plan')], responses={200: reponse_xlsx('Arborescence du plan'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-arborescence-xlsx')
    def export_arborescence_xlsx(self, request, pk=None):
        """
        Exporter l'arborescence d'un plan au format Excel (modèle d'import).

        GET /api/plans/plans/{id}/export-arborescence-xlsx/
        Query params:
            - empty=1 : produire un modèle vierge (ne pas pré-remplir avec le
              contenu du plan).

        Le classeur suit le format multi-onglets d'import (V1). Pré-rempli avec
        l'arborescence du plan par défaut ; sert aussi d'export / sauvegarde et
        de point de départ pour dériver un autre plan.
        """
        plan = self._get_plan_for_export()
        empty = request.query_params.get('empty') in ('1', 'true', 'True')

        content = build_arborescence_workbook(plan=None if empty else plan)

        suffix = 'modele' if empty else (plan.slug or f'plan-{plan.pk}')
        filename = f'arborescence-{suffix}.xlsx'
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        )
        return response

    @extend_schema(summary="Exporter l'arborescence (présentation)", description="Classeur lisible / imprimable : un onglet par enjeu et par FCR avec la grille OLT → niveau d'exigence → indicateurs → actions. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).", responses={200: reponse_xlsx('Arborescence mise en forme'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-arborescence-presentation-xlsx')
    def export_arborescence_presentation_xlsx(self, request, pk=None):
        """
        Exporter l'arborescence au format « présentation » (modèle CICADA).

        GET /api/plans/plans/{id}/export-arborescence-presentation-xlsx/

        Classeur lisible / imprimable : un onglet par enjeu et par FCR, avec la
        grille OLT → niveau d'exigence → indicateurs → actions et la grille de
        lecture des métriques (scores 1..5). Distinct du format d'import
        round-trip (« export-arborescence-xlsx »).
        """
        plan = self._get_plan_for_export()
        content = build_presentation_workbook(plan)

        suffix = plan.slug or f'plan-{plan.pk}'
        filename = f'arborescence-presentation-{suffix}.xlsx'
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        )
        return response

    @extend_schema(summary='Exporter les fiches action', description='Un onglet par opération (cadre, détails, volet financier). Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).', responses={200: reponse_xlsx('Fiches action du plan'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-fiches-actions-xlsx')
    def export_fiches_actions_xlsx(self, request, pk=None):
        """
        Exporter les fiches action du plan au format Excel (modèle CICADA).

        GET /api/plans/plans/{id}/export-fiches-actions-xlsx/

        Un onglet par opération : variante « Action CS » (catégorie Connaissance
        et suivi) ou « Action hors CS » selon la catégorie de l'action. Chaque
        fiche comprend le cadre (indicateur / niveau d'exigence ou résultat
        attendu / OLT ou OO / enjeu), les détails, et le volet financier
        (programmation, budgets par organisme, financeurs, indicateurs de réponse).
        """
        plan = self._get_plan_for_export()
        content = build_fiche_action_workbook(plan)

        suffix = plan.slug or f'plan-{plan.pk}'
        filename = f'fiches-actions-{suffix}.xlsx'
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        )
        return response

    @extend_schema(
        summary='Exporter les fiches de suivi des actions (année)',
        description="#727 — une fiche par action dont le suivi est saisi l'année choisie : "
                    "prévu / réalisé (niveau, mois, opérateurs, financeurs, temps de travail, "
                    "budget, indicateurs de réponse, emprise, commentaires). Paramètre `annee` "
                    "obligatoire. Réservé aux référents du plan et aux gestionnaires.",
        parameters=[OpenApiParameter('annee', int, required=True, description="Année du suivi")],
        responses={200: reponse_xlsx('Fiches de suivi des actions'), 400: REPONSE_400,
                   403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-fiches-suivi-xlsx')
    def export_fiches_suivi_xlsx(self, request, pk=None):
        """
        #727 — Fiches de suivi des actions d'une année (Excel).

        GET /api/plans/plans/{id}/export-fiches-suivi-xlsx/?annee=2026
        """
        from .services_export_fiche_suivi import build_fiche_suivi_workbook

        plan = self._get_plan_for_export(suivi=True)
        annee = request.query_params.get('annee')
        if not (annee or '').isdigit():
            return Response({'annee': ["Indiquez l'année du suivi à exporter."]},
                            status=status.HTTP_400_BAD_REQUEST)
        content = build_fiche_suivi_workbook(plan, int(annee))
        filename = f"fiches-suivi-{plan.slug or f'plan-{plan.pk}'}-{annee}.xlsx"
        response = HttpResponse(
            content,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        return response

    @extend_schema(
        summary="Exporter la planification annuelle d'une année (Excel) (#794)",
        description=(
            "Pour l'année choisie, chaque action : budget et temps de travail du plan de "
            "gestion, de la planification ajustée et l'écart (onglets Budget, par "
            "organisme, RH), montants par financeur et calendrier des mois. Réservé aux "
            "référents du plan et aux gestionnaires."),
        parameters=[OpenApiParameter('annee', int, required=True, description="Année du plan")],
        responses={200: reponse_xlsx('Planification annuelle'), 400: REPONSE_400,
                   403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-planification-annuelle-xlsx')
    def export_planification_annuelle_xlsx(self, request, pk=None):
        """
        #794 — Planification annuelle ajustée d'une année (Excel).

        GET /api/plans/plans/{id}/export-planification-annuelle-xlsx/?annee=2026
        """
        from .services_export_planification_annuelle import build_planification_annuelle_workbook

        plan = self._get_plan_for_export(suivi=True)
        annee = request.query_params.get('annee')
        if not (annee or '').isdigit() or int(annee) not in plan.annees_plan():
            return Response({'annee': ["Indiquez une année du plan de gestion."]},
                            status=status.HTTP_400_BAD_REQUEST)
        content = build_planification_annuelle_workbook(plan, int(annee))
        filename = f"planification-annuelle-{plan.slug or f'plan-{plan.pk}'}-{annee}.xlsx"
        response = HttpResponse(
            content,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        return response

    @extend_schema(summary='Exporter les fiches action (Word)', description="Document Word des fiches action, une par page : même contenu que l'export Excel (cadre, détails, volet financier prévisionnel, indicateurs de réponse). Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).", responses={200: reponse_docx('Fiches action du plan'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-fiches-actions-docx')
    def export_fiches_actions_docx(self, request, pk=None):
        """
        #662 — Exporter les fiches action du plan au format Word.

        GET /api/plans/plans/{id}/export-fiches-actions-docx/
        """
        plan = self._get_plan_for_export()
        content = build_fiche_action_docx(plan)
        suffix = plan.slug or f'plan-{plan.pk}'
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(f'fiches-actions-{suffix}.docx')}"
        )
        return response

    def _xlsx_response(self, content, filename):
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        )
        return response

    @extend_schema(summary='Exporter les RH prévisionnelles', description='Jours prévisionnels par organisme et par année. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).', responses={200: reponse_xlsx('RH prévisionnelles'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-rh-previsionnel-xlsx')
    def export_rh_previsionnel_xlsx(self, request, pk=None):
        """Exporter les RH prévisionnelles (jours) par organisme. Modèle CICADA."""
        plan = self._get_plan_for_export()
        suffix = plan.slug or f'plan-{plan.pk}'
        return self._xlsx_response(
            build_rh_previsionnel_workbook(plan), f'rh-previsionnel-{suffix}.xlsx')

    @extend_schema(summary='Mettre en forme le tableau de bord des indicateurs', description="Le client envoie les lignes du tableau de bord telles qu'il les affiche (filtres et scores calculés côté client) ; le serveur ne fait que la mise en forme Excel. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).", request=OpenApiTypes.OBJECT, responses={200: reponse_xlsx('Tableau de bord mis en forme'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['post'], url_path='export-tableau-de-bord-xlsx')
    def export_tableau_de_bord_xlsx(self, request, pk=None):
        """
        Exporter le tableau de bord des indicateurs en Excel mis en forme (#638).

        POST /api/plans/plans/{id}/export-tableau-de-bord-xlsx/

        En POST, et non en GET, parce que le tableau de bord est filtré et
        calculé côté client : c'est lui qui envoie les lignes telles qu'il les
        affiche, et le serveur ne fait que la mise en forme. On garantit ainsi
        que l'export est exactement le tableau vu à l'écran, au lieu de rejouer
        filtres et calcul de score une seconde fois côté serveur.
        """
        plan = self._get_plan_for_export(suivi=True)
        payload = request.data if isinstance(request.data, dict) else {}
        suffix = plan.slug or f'plan-{plan.pk}'
        return self._xlsx_response(
            build_grille_workbook(payload), f'tableau-de-bord-{suffix}.xlsx')

    @extend_schema(summary='Mettre en forme le tableau de suivi des actions', description="Même contrat que le tableau de bord : le client envoie l'onglet affiché (Réalisation, Budget, RH, Planification), filtres compris ; le serveur ne fait que la mise en forme Excel. Une cellule `{t, a}` (statut annuel d'une action : planned, planned-realized, planned-partial, planned-not-realized, realized-unplanned, partial-unplanned) est rendue par son pictogramme, et `legende` (`[{a, t}]`) est écrite avant le tableau (#726). Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).", request=OpenApiTypes.OBJECT, responses={200: reponse_xlsx('Suivi des actions mis en forme'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['post'], url_path='export-suivi-actions-xlsx')
    def export_suivi_actions_xlsx(self, request, pk=None):
        """
        Exporter le tableau de suivi des actions en Excel mis en forme (#637).

        POST /api/plans/plans/{id}/export-suivi-actions-xlsx/

        Même contrat que l'export du tableau de bord : le client envoie l'onglet
        qu'il affiche (Réalisation, Budget, RH, Planification), filtres compris,
        et le serveur ne fait que la mise en forme.
        """
        plan = self._get_plan_for_export(suivi=True)
        payload = request.data if isinstance(request.data, dict) else {}
        suffix = plan.slug or f'plan-{plan.pk}'
        return self._xlsx_response(
            build_grille_workbook(payload), f'suivi-actions-{suffix}.xlsx')

    @extend_schema(summary='Exporter le suivi RH', description='Jours prévus / réalisés par organisme et par année. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).', responses={200: reponse_xlsx('Suivi RH'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-rh-suivi-xlsx')
    def export_rh_suivi_xlsx(self, request, pk=None):
        """Exporter le suivi RH (jours prévus / réalisés) par organisme."""
        plan = self._get_plan_for_export(suivi=True)
        suffix = plan.slug or f'plan-{plan.pk}'
        return self._xlsx_response(
            build_rh_suivi_workbook(plan), f'rh-suivi-{suffix}.xlsx')

    @extend_schema(summary='Exporter le budget prévisionnel', description='Fonctionnement / investissement par organisme et par année. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).', responses={200: reponse_xlsx('Budget prévisionnel'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-budget-previsionnel-xlsx')
    def export_budget_previsionnel_xlsx(self, request, pk=None):
        """Exporter le budget prévisionnel (fonctionnement / investissement) par organisme."""
        plan = self._get_plan_for_export()
        suffix = plan.slug or f'plan-{plan.pk}'
        return self._xlsx_response(
            build_budget_previsionnel_workbook(plan), f'budget-previsionnel-{suffix}.xlsx')

    @extend_schema(summary='Exporter le suivi budgétaire', description='Prévu / réalisé par organisme et par année. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).', responses={200: reponse_xlsx('Suivi budgétaire'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-budget-suivi-xlsx')
    def export_budget_suivi_xlsx(self, request, pk=None):
        """Exporter le suivi budgétaire (prévu / réalisé) par organisme."""
        plan = self._get_plan_for_export(suivi=True)
        suffix = plan.slug or f'plan-{plan.pk}'
        return self._xlsx_response(
            build_budget_suivi_workbook(plan), f'budget-suivi-{suffix}.xlsx')

    @extend_schema(summary='Exporter le plan de gestion en Word', description="Document rédigé (modèle CICADA) : enjeux écologiques puis socio-économiques, OLT, niveaux d'exigence, facteurs d'influence, pressions, FCR. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).", responses={200: reponse_docx('Plan de gestion rédigé'), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-plan-docx')
    def export_plan_docx(self, request, pk=None):
        """
        Exporter la fiche « plan de gestion » (enjeux + FCR) au format Word.

        GET /api/plans/plans/{id}/export-plan-docx/

        Document rédigé (modèle CICADA) : enjeux écologiques puis socio-économiques,
        chaque enjeu avec son état, le tableau espèces/habitats/patrimoine
        géologique, ses OLT → niveaux d'exigence et ses facteurs d'influence →
        pressions ; enfin les facteurs clés de réussite.
        """
        plan = self._get_plan_for_export()
        content = build_plan_docx(plan)

        suffix = plan.slug or f'plan-{plan.pk}'
        filename = f'plan-de-gestion-{suffix}.docx'
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        )
        return response

    @extend_schema(summary="Valider un classeur d'arborescence (sans écrire)", description="Analyse le classeur .xlsx et renvoie le rapport de validation ainsi que les données parsées (clé `data`) pour la correction interactive. N'écrit rien en base.", request=FICHIER_XLSX_REQUEST, parameters=[IMPORT_MODE_PARAM], responses={200: RAPPORT_IMPORT_RESPONSE, 400: REPONSE_400, 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['post'], url_path='import-arborescence/validate',
            parser_classes=[MultiPartParser, FormParser])
    def import_arborescence_validate(self, request, pk=None):
        """
        Valider (sans écrire) un fichier d'import d'arborescence.

        POST /api/plans/plans/{id}/import-arborescence/validate/
        multipart/form-data : champ « file » = classeur .xlsx.

        Renvoie le rapport de validation (anomalies par onglet/ligne + décompte
        de ce qui serait créé). N'écrit rien en base.
        """
        return self._run_import(request, execute=False)

    @extend_schema(summary="Importer un classeur d'arborescence", description="Crée l'arborescence du plan dans une transaction. Refuse (400, rapport joint) si la validation échoue ou si le plan contient déjà une arborescence en mode `create`, et (409) le mode `replace` sur un plan qui porte du suivi saisi. Plan en brouillon uniquement.", request=FICHIER_XLSX_REQUEST, parameters=[IMPORT_MODE_PARAM], responses={201: IMPORT_CREE_RESPONSE, 400: IMPORT_ECHEC_RESPONSE, 403: REPONSE_403, 404: REPONSE_404, 409: IMPORT_SUIVI_RESPONSE})
    @action(detail=True, methods=['post'], url_path='import-arborescence',
            parser_classes=[MultiPartParser, FormParser])
    def import_arborescence(self, request, pk=None):
        """
        Importer l'arborescence dans le plan (création seule, transaction).

        POST /api/plans/plans/{id}/import-arborescence/
        multipart/form-data : champ « file » = classeur .xlsx.

        Refuse si le plan contient déjà une arborescence ou si la validation
        échoue (le rapport est renvoyé en 400).
        """
        return self._run_import(request, execute=True)

    def _run_import(self, request, execute):
        plan = self.get_object()
        # Mode : create (défaut), add (ajout), replace (remplacement destructif).
        mode = request.data.get('mode') or request.query_params.get('mode') or 'create'

        uploaded = request.FILES.get('file')
        if uploaded is None:
            return Response(
                {'error': "Aucun fichier reçu (champ « file » attendu)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            parsed = parse_workbook(uploaded)
        except ArborescenceImportError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if not execute:
            report = validate_import(plan, parsed, mode=mode)
            payload = report.as_dict()
            # Données parsées renvoyées pour la correction interactive (#9).
            payload['data'] = public_parsed(parsed)
            return Response(payload, status=status.HTTP_200_OK)

        try:
            counts = execute_import(plan, parsed, request.user, mode=mode)
        except ValueError as exc:
            # Validation échouée : le rapport est joint à l'exception.
            report = exc.args[0] if exc.args else None
            payload = report.as_dict() if hasattr(report, 'as_dict') else {'error': str(exc)}
            return Response(payload, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {'created': counts, 'total': sum(counts.values())},
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(summary="Décrire le format d'arborescence", description="Onglets et colonnes attendus par l'import (pilote la grille de correction et les cibles du mapping).", responses={200: inline_serializer(name='SchemaArborescence', fields={'sheets': drf_serializers.ListField(child=drf_serializers.DictField())})})
    @action(detail=False, methods=['get'], url_path='import-arborescence-schema',
            permission_classes=[permissions.IsAuthenticated])
    def import_arborescence_schema(self, request):
        """
        Décrit les onglets/colonnes du format d'arborescence.

        GET /api/plans/plans/import-arborescence-schema/
        Sert à piloter la grille de correction (#9) et les cibles du mapping (#10).
        """
        return Response({'sheets': describe_schema()}, status=status.HTTP_200_OK)

    @extend_schema(summary="Valider des données d'arborescence (JSON)", description='Variante sans fichier : les données éditées dans la grille de correction sont renvoyées en JSON.', request=DONNEES_ARBORESCENCE_REQUEST, responses={200: RAPPORT_IMPORT_RESPONSE, 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['post'], url_path='import-arborescence/validate-data')
    def import_arborescence_validate_data(self, request, pk=None):
        """
        Valider des données d'arborescence éditées (JSON), sans fichier (#9).

        POST /api/plans/plans/{id}/import-arborescence/validate-data/
        Body : { "data": { "enjeux": [...], ... } }.
        """
        plan = self.get_object()
        mode = (request.data or {}).get('mode') or 'create'
        parsed = sanitize_parsed((request.data or {}).get('data') or {})
        report = validate_import(plan, parsed, mode=mode)
        payload = report.as_dict()
        payload['data'] = public_parsed(parsed)
        return Response(payload, status=status.HTTP_200_OK)

    @extend_schema(summary="Résumé de l'arborescence existante", description="Décompte du contenu déjà présent dans le plan, pour la confirmation d'un remplacement.", responses={200: OpenApiResponse(response=OpenApiTypes.OBJECT, description="Compteurs par type d'objet")})
    @action(detail=True, methods=['get'], url_path='import-arborescence/existing-summary')
    def import_arborescence_existing_summary(self, request, pk=None):
        """
        Résumé du contenu existant du plan (pour la confirmation de remplacement).

        GET /api/plans/plans/{id}/import-arborescence/existing-summary/
        """
        plan = self.get_object()
        return Response(count_existing_arborescence(plan), status=status.HTTP_200_OK)

    @extend_schema(summary="Importer des données d'arborescence (JSON)", description="Variante sans fichier de l'import d'arborescence, mêmes refus (409 en mode `replace` sur un plan qui porte du suivi saisi). Plan en brouillon uniquement.", request=DONNEES_ARBORESCENCE_REQUEST, responses={201: IMPORT_CREE_RESPONSE, 400: IMPORT_ECHEC_RESPONSE, 403: REPONSE_403, 404: REPONSE_404, 409: IMPORT_SUIVI_RESPONSE})
    @action(detail=True, methods=['post'], url_path='import-arborescence/import-data')
    def import_arborescence_import_data(self, request, pk=None):
        """
        Importer des données d'arborescence éditées (JSON), sans fichier (#9/#10).

        POST /api/plans/plans/{id}/import-arborescence/import-data/
        Body : { "data": { ... }, "mode": "create|add|replace" }.
        """
        plan = self.get_object()
        mode = (request.data or {}).get('mode') or 'create'
        parsed = sanitize_parsed((request.data or {}).get('data') or {})
        try:
            counts = execute_import(plan, parsed, request.user, mode=mode)
        except ValueError as exc:
            report = exc.args[0] if exc.args else None
            payload = (
                report.as_dict() if hasattr(report, 'as_dict') else {'error': str(exc)}
            )
            return Response(payload, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {'created': counts, 'total': sum(counts.values())},
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(summary='Lire un classeur Excel quelconque', description="Renvoie les onglets, en-têtes et lignes bruts d'un classeur, pour le mapping de colonnes.", request=FICHIER_XLSX_REQUEST, responses={200: inline_serializer(name='ClasseurLu', fields={'sheets': drf_serializers.ListField(child=inline_serializer(name='OngletLu', fields={'name': drf_serializers.CharField(), 'headers': drf_serializers.ListField(child=drf_serializers.CharField()), 'rows': drf_serializers.ListField(child=drf_serializers.ListField())}))}), 400: REPONSE_400})
    @action(detail=False, methods=['post'], url_path='read-xlsx',
            parser_classes=[MultiPartParser, FormParser],
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def read_xlsx(self, request):
        """
        Lire un classeur Excel quelconque (mapping #10).

        POST /api/plans/plans/read-xlsx/ — multipart, champ « file ».
        Renvoie { "sheets": [ { "name", "headers", "rows" } ] }.
        """
        uploaded = request.FILES.get('file')
        if uploaded is None:
            return Response(
                {'error': "Aucun fichier reçu (champ « file » attendu)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            sheets = read_any_workbook(uploaded)
        except ArborescenceImportError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'sheets': sheets}, status=status.HTTP_200_OK)

    @extend_schema(summary="Exemple de classeur d'actions", description='Classeur pédagogique fictif, indépendant de tout plan. Ouvert à tout utilisateur authentifié.', responses={200: reponse_xlsx('Classeur exemple')})
    @action(detail=False, methods=['get'], url_path='example-actions-xlsx',
            permission_classes=[permissions.IsAuthenticated])
    def example_actions_xlsx(self, request):
        """
        Télécharger un exemple complet de classeur d'actions (indépendant).

        GET /api/plans/plans/example-actions-xlsx/

        Classeur pédagogique fictif : actions rattachées à des indicateurs de
        référence, avec budgets et RH renseignés, illustrant les liens entre
        onglets. À consulter (pas à importer tel quel).
        """
        content = build_actions_example_workbook()
        filename = 'exemple-actions-plan-de-gestion.xlsx'
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        )
        return response

    @extend_schema(summary="Exporter le classeur d'import des actions", description="Onglet « Indicateurs » pré-rempli avec les indicateurs du plan, onglet « Actions » vierge ou pré-rempli. Réservé aux référents du plan et aux gestionnaires (admin organisme, rédacteur principal, super admin).", responses={200: reponse_xlsx("Classeur d'actions"), 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['get'], url_path='export-actions-xlsx')
    def export_actions_xlsx(self, request, pk=None):
        """
        Exporter le classeur d'import des actions d'un plan (module 2).

        GET /api/plans/plans/{id}/export-actions-xlsx/

        L'onglet « Indicateurs » est pré-rempli avec les indicateurs existants du
        plan (référence de rattachement) ; l'onglet « Actions » est vierge (ou
        pré-rempli si des actions existent déjà).
        """
        plan = self._get_plan_for_export()
        content = build_actions_workbook(plan=plan)
        filename = f'actions-{plan.slug or f"plan-{plan.pk}"}.xlsx'
        response = HttpResponse(
            content,
            content_type=(
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            ),
        )
        response['Content-Disposition'] = (
            f"attachment; filename*=UTF-8''{_url_quote(filename)}"
        )
        return response

    @extend_schema(summary="Valider un classeur d'actions (sans écrire)", request=IMPORT_ACTIONS_REQUEST, responses={200: RAPPORT_IMPORT_RESPONSE, 400: REPONSE_400, 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['post'], url_path='import-actions/validate',
            parser_classes=[MultiPartParser, FormParser])
    def import_actions_validate(self, request, pk=None):
        """
        Valider (sans écrire) un fichier d'import d'actions.
        POST /api/plans/plans/{id}/import-actions/validate/ — champ « file ».
        """
        return self._run_actions_import(request, execute=False)

    @extend_schema(summary="Importer un classeur d'actions", description='Crée les actions du plan dans une transaction (création seule). Plan en brouillon uniquement. Les appariements utilisés sont gardés pour l\'organisme gestionnaire du plan (#770).', request=IMPORT_ACTIONS_REQUEST, responses={201: IMPORT_CREE_RESPONSE, 400: IMPORT_ECHEC_RESPONSE, 403: REPONSE_403, 404: REPONSE_404})
    @action(detail=True, methods=['post'], url_path='import-actions',
            parser_classes=[MultiPartParser, FormParser])
    def import_actions(self, request, pk=None):
        """
        Importer les actions dans le plan (création seule, transaction).
        POST /api/plans/plans/{id}/import-actions/ — champ « file ».
        """
        return self._run_actions_import(request, execute=True)

    def _run_actions_import(self, request, execute):
        plan = self.get_object()
        uploaded = request.FILES.get('file')
        if uploaded is None:
            return Response(
                {'error': "Aucun fichier reçu (champ « file » attendu)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            parsed = parse_actions_workbook(uploaded)
        except ArborescenceImportError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        # #770 — appariements choisis à l'étape « Correspondance avec Gestref » :
        # champ « appariements », JSON {type de la structure: id du type Gestref}.
        appariements = request.data.get('appariements') or None
        if isinstance(appariements, str):
            try:
                appariements = json_module.loads(appariements)
            except ValueError:
                return Response({'error': "Champ « appariements » : JSON attendu."},
                                status=status.HTTP_400_BAD_REQUEST)
        if appariements is not None and not isinstance(appariements, dict):
            return Response({'error': "Champ « appariements » : objet {valeur: id} attendu."},
                            status=status.HTTP_400_BAD_REQUEST)

        if not execute:
            report = validate_actions_import(plan, parsed, appariements, request.user)
            return Response(report.as_dict(), status=status.HTTP_200_OK)

        try:
            counts = execute_actions_import(plan, parsed, request.user, appariements)
        except ValueError as exc:
            report = exc.args[0] if exc.args else None
            payload = report.as_dict() if hasattr(report, 'as_dict') else {'error': str(exc)}
            return Response(payload, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {'created': counts, 'total': counts.get('actions', 0)},
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='change-status',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def change_status(self, request, pk=None):
        """
        Changer le statut d'un plan de gestion.

        POST /api/plans/plans/{id}/change-status/
        Body: {"new_status": "valide", "is_mi_parcours": false}

        Statuts gérés (depuis #277 refactor) : draft, valide, modifie, archive.
        Le workflow CSRPN (avis_csrpn → comite_consultatif → arrete_pref) est
        désormais un attribut orthogonal `validation_step` exposé via l'action
        `csrpn-step`.

        Transitions autorisées (référent du plan, admin_og+) :
        - draft → valide / modifie (selon plan_parent et is_mi_parcours)
        - valide / modifie → draft (seulement sur feuille de chaîne)
        - valide / modifie → archive
        - archive → valide

        Note : si le plan est dans le workflow CSRPN (validation_step non NULL)
        et que la cible est `valide`/`modifie`, on remet validation_step à NULL.
        """
        plan = self.get_object()

        # Vérifier que l'utilisateur est référent de CE plan (ou admin_og+ hors rédacteur principal)
        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': 'Vous devez être référent de ce plan pour modifier son statut.'},
                status=status.HTTP_403_FORBIDDEN
            )

        new_status = request.data.get('new_status')
        is_mi_parcours = bool(request.data.get('is_mi_parcours', False))

        if not new_status:
            return Response({'error': 'new_status requis'},
                          status=status.HTTP_400_BAD_REQUEST)

        valid_statuses = dict(PlanGestion.STATUT_CHOICES).keys()
        if new_status not in valid_statuses:
            return Response({'error': f'Statut invalide. Choix: {", ".join(valid_statuses)}'},
                          status=status.HTTP_400_BAD_REQUEST)

        current = plan.statut
        # Transitions simplifiées : 4 statuts uniquement. Les étapes CSRPN sont
        # gérées par l'action `csrpn-step` (attribut validation_step orthogonal).
        validated_set = ['archive', 'draft']
        allowed_transitions = {
            'draft': ['valide'],
            'valide': validated_set,
            'modifie': validated_set,
            'archive': ['valide'],
        }

        if new_status not in allowed_transitions.get(current, []):
            return Response(
                {'error': f'Transition {current} → {new_status} non autorisée'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Règle « toDraft uniquement sur la feuille de chaîne » : un plan
        # validé/modifié ne peut être repassé en brouillon que s'il n'a
        # AUCUN descendant direct. Sinon on créerait une chaîne incohérente
        # où un brouillon a des descendants validés/archivés.
        if new_status == 'draft' and current in ('valide', 'modifie') and plan.children.exists():
            return Response(
                {'error': (
                    "Impossible de repasser ce plan en brouillon : il a déjà "
                    "des versions ultérieures. Pour modifier ce plan, "
                    "créez une nouvelle version (brouillon enfant) à la place."
                )},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Un plan ne se valide pas tant qu'un plan plus ancien de sa chaîne est
        # en brouillon : on refuse, au lieu de valider ce brouillon en cascade.
        # La cascade validait le plan de quelqu'un d'autre (rattaché par
        # `plan_parent_id`), sans son circuit CSRPN et sans droit sur lui.
        if new_status == 'valide' and current == 'draft':
            ancetre, vus = plan.plan_parent, set()
            while ancetre is not None and ancetre.pk not in vus:
                vus.add(ancetre.pk)
                if ancetre.statut == 'draft':
                    return Response(
                        {'error': (
                            f"Le plan « {ancetre.nom} », plus ancien dans la chaîne de versions, "
                            "est encore en brouillon : validez-le d'abord, ou détachez ce plan de sa chaîne."
                        ) if user_can_access_plan(request.user, ancetre) else (
                            "Un plan plus ancien de la chaîne de versions est encore en brouillon : "
                            "il doit être validé d'abord, ou ce plan détaché de sa chaîne."
                        )},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                ancetre = ancetre.plan_parent

        # #275 / #276 — Routage du `valide` cible selon la position dans la
        # chaîne plan_parent et le flag `is_mi_parcours`. Depuis #276 (refonte) :
        # `mi_parcours` n'est plus un statut, c'est un attribut bool
        # `is_mi_parcours` qui s'ajoute à `statut='modifie'`.
        set_mi_parcours_flag = False
        if new_status == 'valide' and current == 'draft' and plan.is_modification():
            if is_mi_parcours:
                if plan.chain_has_mi_parcours():
                    return Response(
                        {'error': "Une évaluation mi-parcours existe déjà dans la chaîne du plan."},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                set_mi_parcours_flag = True
            new_status = 'modifie'
        elif is_mi_parcours:
            # Le flag n'a de sens que sur la validation d'un brouillon issu
            # d'une modification.
            return Response(
                {'error': "Le flag is_mi_parcours n'est applicable qu'à la validation d'un brouillon enfant d'un plan validé."},
                status=status.HTTP_400_BAD_REQUEST
            )

        old_status = plan.statut
        plan.statut = new_status
        plan.id_utilisateur_maj = request.user

        update_fields = ['statut', 'id_utilisateur_maj', 'date_maj']

        # #276 — Poser le drapeau is_mi_parcours si demandé à la validation.
        if set_mi_parcours_flag:
            plan.is_mi_parcours = True
            update_fields.append('is_mi_parcours')

        # #347 — Les validations administratives (validation_step + dates CSRPN)
        # sont désormais ORTHOGONALES au statut plateforme : on ne les efface plus
        # à la validation. La validation plateforme et les validations
        # administratives coexistent en parallèle.

        # #347 — Retour en brouillon : on NE touche PAS aux validations
        # administratives (dates CSRPN/comité/arrêté). Elles sont orthogonales au
        # statut plateforme et conservées telles quelles.

        from django.db import transaction
        from .suivi_version import transferer_suivi
        with transaction.atomic():
            if set_mi_parcours_flag:
                # #838 — un seul mi-parcours par chaîne : contrôle refait sous
                # verrou de la tête de chaîne (deux validations simultanées).
                racine = plan
                while racine.plan_parent_id:
                    racine = racine.plan_parent
                PlanGestion.objects.select_for_update().filter(pk=racine.pk).exists()
                if plan.chain_has_mi_parcours():
                    return Response(
                        {'error': "Une évaluation mi-parcours existe déjà dans la chaîne du plan."},
                        status=status.HTTP_400_BAD_REQUEST)
            plan.save(update_fields=update_fields)
            # #803 — Un seul suivi par rang : à la validation d'une nouvelle
            # version, le suivi des versions antérieures du même rang y passe.
            suivi_repris = {}
            if old_status == 'draft' and new_status in ('valide', 'modifie'):
                suivi_repris = transferer_suivi(plan)

        # Le changement de statut est journalisé par le signal post_save
        # (`log_plan_activity_on_save`, #837).

        serializer = PlanGestionDetailSerializer(plan)
        # #803 — ce qui a été repris des versions antérieures (actions, années…).
        return Response({**serializer.data, 'suivi_repris': suivi_repris})

    @action(detail=True, methods=['post'], url_path='csrpn-step',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def csrpn_step(self, request, pk=None):
        """
        Gérer le workflow CSRPN d'un plan (attribut orthogonal `validation_step`).

        POST /api/plans/plans/{id}/csrpn-step/
        Body: {
            "step": "avis_csrpn" | "comite_consultatif" | "arrete_pref" | null,
            "date_avis_csrpn"?: "YYYY-MM-DD",
            "date_validation_comite"?: "YYYY-MM-DD",
            "date_arrete_pref"?: "YYYY-MM-DD",
            "numero_arrete_pref"?: string
        }

        Séquence métier (draft uniquement) :
        - null → avis_csrpn         : lancer le workflow
        - avis_csrpn → comite_consultatif
        - comite_consultatif → arrete_pref  (RNN uniquement)
        - * → null                  : annuler le workflow (retour au brouillon simple)

        La validation finale (transition vers `valide`/`modifie`) reste sur
        l'action `change-status` ; elle remet automatiquement `validation_step`
        à NULL.
        """
        plan = self.get_object()

        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': "Vous devez être référent de ce plan pour gérer le workflow CSRPN."},
                status=status.HTTP_403_FORBIDDEN
            )

        # #347 — Les validations administratives sont orthogonales au statut
        # plateforme : on peut les enregistrer quel que soit le statut du plan
        # (brouillon comme validé), en parallèle de la validation plateforme.

        # `step` peut être None (annulation du workflow).
        new_step = request.data.get('step') if 'step' in request.data else _MISSING
        if new_step is _MISSING:
            return Response({'error': 'step requis'},
                            status=status.HTTP_400_BAD_REQUEST)

        valid_steps = dict(PlanGestion.VALIDATION_STEP_CHOICES).keys()
        if new_step is not None and new_step not in valid_steps:
            return Response(
                {'error': f"Étape invalide. Choix: {', '.join(valid_steps)} ou null"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # #406 — le workflow de validation administrative (CSRPN) est réservé
        # aux réserves naturelles (RNN/RNR/RNC). L'annulation (step=None) reste
        # toujours permise pour pouvoir sortir d'un état incohérent.
        if new_step is not None and not plan.is_reserve_naturelle():
            return Response(
                {'error': "La validation administrative est réservée aux réserves naturelles (RNN, RNR, RNC)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        current_step = plan.validation_step
        # Transitions autorisées du workflow CSRPN. None = pas dans le workflow.
        # #347 — auto-transitions autorisées (step == current) : permet de
        # (re)enregistrer la date d'une étape terminale sans la quitter (l'étape
        # finale n'enchaîne plus sur la validation plateforme, désormais séparée).
        allowed_step_transitions = {
            None: ['avis_csrpn'],
            'avis_csrpn': [None, 'avis_csrpn', 'comite_consultatif'],
            'comite_consultatif': [None, 'comite_consultatif', 'arrete_pref'],
            'arrete_pref': [None, 'arrete_pref'],
        }

        if new_step not in allowed_step_transitions.get(current_step, []):
            return Response(
                {'error': f"Transition CSRPN {current_step} → {new_step} non autorisée"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # `comite_consultatif → arrete_pref` réservé aux RNN.
        if current_step == 'comite_consultatif' and new_step == 'arrete_pref' and not plan.is_rnn():
            return Response(
                {'error': "L'étape arrêté préfectoral est réservée aux RNN."},
                status=status.HTTP_400_BAD_REQUEST
            )

        old_step = plan.validation_step
        plan.validation_step = new_step
        plan.id_utilisateur_maj = request.user

        update_fields = ['validation_step', 'id_utilisateur_maj', 'date_maj']

        # Persister les métadonnées CSRPN éventuellement transmises.
        for field, payload_key in (
            ('date_avis_csrpn', 'date_avis_csrpn'),
            ('date_validation_comite', 'date_validation_comite'),
            ('date_arrete_pref', 'date_arrete_pref'),
            ('numero_arrete_pref', 'numero_arrete_pref'),
        ):
            if payload_key in request.data:
                value = request.data.get(payload_key) or None
                setattr(plan, field, value)
                update_fields.append(field)

        plan.save(update_fields=update_fields)

        # Log activity
        try:
            ActivityService.log_plan_activity(
                plan=plan, action='status_change', actor=request.user,
                description=f"Étape CSRPN changée de {old_step or 'aucune'} à {new_step or 'aucune'}",
            )
        except Exception:
            # #837 — le geste a réussi ; l'historique manquant se journalise.
            logger.exception("Historique du plan %s non écrit", plan.pk)

        # Notifier les référents de la transition CSRPN (entrée / changement /
        # sortie du workflow). Notification high priority avec email auto.
        try:
            from apps.notifications.services import NotificationService
            NotificationService.notify_csrpn_transition(
                plan=plan,
                old_status=old_step,
                new_status=new_step,
                triggered_by=request.user,
            )
        except Exception:
            # #837 — jamais avalé sans trace.
            logger.exception("Étape annexe en échec")

        serializer = PlanGestionDetailSerializer(plan)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='admin-validation',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def admin_validation(self, request, pk=None):
        """
        Enregistrer/éditer/effacer une validation administrative INDÉPENDANTE (#347).

        POST /api/plans/plans/{id}/admin-validation/
        Body: {
            "key": "avis_csrpn" | "comite_consultatif" | "arrete_pref",
            "date": "YYYY-MM-DD" | null,     # null => efface la validation
            "numero_arrete_pref"?: string     # uniquement pour arrete_pref
        }

        Contrairement à `csrpn-step` (workflow ordonné, déprécié #347), chaque
        validation administrative est enregistrée séparément, dans n'importe quel
        ordre, quel que soit le statut plateforme du plan. L'état « validé » d'un
        élément est porté par sa date (renseignée = validé).

        - `arrete_pref` est réservé aux RNN/RNR (rejet sinon).
        - `validation_step` est maintenu (compat) sur l'étape la plus avancée
          renseignée, mais ne pilote plus l'UI.
        """
        plan = self.get_object()

        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': "Vous devez être référent de ce plan pour gérer les validations administratives."},
                status=status.HTTP_403_FORBIDDEN
            )

        key = request.data.get('key')
        key_to_date_field = {
            'avis_csrpn': 'date_avis_csrpn',
            'comite_consultatif': 'date_validation_comite',
            'arrete_pref': 'date_arrete_pref',
        }
        if key not in key_to_date_field:
            return Response(
                {'error': f"Clé invalide. Choix : {', '.join(key_to_date_field)}"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # #406 — la validation administrative est réservée aux réserves
        # naturelles (RNN/RNR/RNC). L'effacement (date=null) reste autorisé.
        if (request.data.get('date') or None) and not plan.is_reserve_naturelle():
            return Response(
                {'error': "La validation administrative est réservée aux réserves naturelles (RNN, RNR, RNC)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if key == 'arrete_pref' and not plan.is_rnn():
            return Response(
                {'error': "L'arrêté préfectoral est réservé aux RNN/RNR."},
                status=status.HTTP_400_BAD_REQUEST
            )

        date_value = request.data.get('date') or None
        date_field = key_to_date_field[key]
        setattr(plan, date_field, date_value)
        update_fields = [date_field, 'id_utilisateur_maj', 'date_maj']

        if key == 'arrete_pref':
            # Le n° d'arrêté suit la date : effacé si la date est effacée.
            plan.numero_arrete_pref = (request.data.get('numero_arrete_pref') or None) if date_value else None
            update_fields.append('numero_arrete_pref')

        # Maintenir `validation_step` (compat) sur l'étape la plus avancée renseignée.
        if plan.date_arrete_pref:
            plan.validation_step = 'arrete_pref'
        elif plan.date_validation_comite:
            plan.validation_step = 'comite_consultatif'
        elif plan.date_avis_csrpn:
            plan.validation_step = 'avis_csrpn'
        else:
            plan.validation_step = None
        update_fields.append('validation_step')

        plan.id_utilisateur_maj = request.user
        plan.save(update_fields=update_fields)

        try:
            verb = 'enregistrée' if date_value else 'effacée'
            ActivityService.log_plan_activity(
                plan=plan, action='status_change', actor=request.user,
                description=f"Validation administrative « {key} » {verb}",
            )
        except Exception:
            # #837 — le geste a réussi ; l'historique manquant se journalise.
            logger.exception("Historique du plan %s non écrit", plan.pk)

        serializer = PlanGestionDetailSerializer(plan)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='extend-duration',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def extend_duration(self, request, pk=None):
        """
        Prolonger un plan de gestion (#250 — refonte).

        POST /api/plans/plans/{id}/extend-duration/
        Body: {"years": 1}  ou  {"years": 2}

        Crée un **brouillon de nouvelle version étendue** : copie de toutes les
        métadonnées et de tout le contenu (enjeux, hiérarchie, suivis,
        opérations) du plan source, avec `annees_extension` cumulé (max 2 ans).
        Le gestionnaire complète ce brouillon (actions / suivi des années
        ajoutées) puis le valide ; le plan d'origine peut alors être archivé
        (pop-up #246). Une première prolongation de 1 an peut être reconduite
        d'une année supplémentaire (cumul max 2 ans) en repartant de la version
        étendue validée.

        Conditions :
        - Référent du plan, admin_og ou super_admin.
        - Plan source validé (`valide`, `modifie`), sans brouillon enfant en
          cours.
        - `annee_fin` renseignée, date courante dans la fenêtre de déclenchement
          autour de l'échéance effective (`annee_fin + annees_extension`).
        - `years` ∈ {1, 2}, cumul d'extension ≤ 2 ans.
        """
        from datetime import date

        plan = self.get_object()

        # Vérifier les droits (référent du plan, admin_og+).
        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': 'Vous devez être référent de ce plan pour le prolonger.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # Statut compatible : plan validé (validé / modifié).
        if plan.statut not in PlanGestion.EXTENDABLE_STATUSES:
            return Response(
                {'error': "Seul un plan validé (validé ou modifié) peut être prolongé."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Un seul brouillon enfant à la fois.
        if plan.has_draft_child():
            return Response(
                {'error': "Un brouillon est déjà en cours sur ce plan. Validez ou supprimez le brouillon existant avant de prolonger."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if plan.est_remplacee():  # #939
            return Response(
                {'error': PlanGestion.MESSAGE_VERSION_REMPLACEE},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Année de fin renseignée.
        if not plan.annee_fin:
            return Response(
                {'error': "L'année de fin du plan doit être renseignée pour le prolonger."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Cumul d'extension ≤ 2 ans.
        current_ext = plan.annees_extension or 0
        remaining = 2 - current_ext
        if remaining <= 0:
            return Response(
                {'error': "Ce plan est déjà prolongé au maximum (2 ans cumulés)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Fenêtre de déclenchement autour de l'échéance effective.
        effective_end = plan.annee_fin + current_ext
        current_year = date.today().year
        if not (effective_end - 1 <= current_year <= effective_end + 2):
            return Response(
                {'error': (
                    f"Le plan ne peut être prolongé qu'entre {effective_end - 1} "
                    f"et {effective_end + 2} (année actuelle : {current_year})."
                )},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Valeur d'extension : 1 ou 2, dans la limite du cumul restant.
        try:
            years = int(request.data.get('years'))
        except (TypeError, ValueError):
            years = None

        if years not in (1, 2) or years > remaining:
            choices = "1 ou 2" if remaining >= 2 else "1"
            return Response(
                {'error': f"Le paramètre 'years' doit valoir {choices} (cumul max 2 ans)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        new_extension = current_ext + years

        # Créer le brouillon de version étendue (copie métadonnées + contenu),
        # même rang que le plan source — il sera validé en `modifie` puis le
        # plan d'origine archivé (pop-up #246). #377 — copie complète.
        # #830 — sites, référents, membres et contenu : tout ou rien.
        new_plan = PlanDuplicationService.creer_version(
            plan, request.user,
            nom=f"Plan de gestion étendu - {plan.nom}",
            version=plan.get_next_version(),
            annees_extension=new_extension,
            # #837 — journalisé une fois, avec le plan d'origine.
            description=(
                f"Brouillon de version étendue (+{years} an{'s' if years > 1 else ''}, "
                f"cumul {new_extension} an{'s' if new_extension > 1 else ''}) "
                f"créé depuis '{plan.nom}'"
                ),
        )

        serializer = PlanGestionDetailSerializer(new_plan)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='remove-extension',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def remove_extension(self, request, pk=None):
        """
        Retirer l'extension de durée d'un plan (#250).

        POST /api/plans/plans/{id}/remove-extension/

        Repasse `annees_extension` à 0 sans toucher au statut. Réservé aux
        référents du plan, admin_og et super_admin.
        """
        plan = self.get_object()

        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': 'Vous devez être référent de ce plan pour retirer son extension.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if not plan.is_extended():
            return Response(
                {'error': "Ce plan n'est pas prolongé."},
                status=status.HTTP_400_BAD_REQUEST
            )

        old_years = plan.annees_extension
        plan.annees_extension = 0
        plan.id_utilisateur_maj = request.user
        plan.save(update_fields=['annees_extension', 'id_utilisateur_maj', 'date_maj'])

        try:
            ActivityService.log_plan_activity(
                plan=plan, action='update', actor=request.user,
                description=f"Extension de {old_years} an(s) retirée",
            )
        except Exception:
            # #837 — le geste a réussi ; l'historique manquant se journalise.
            logger.exception("Historique du plan %s non écrit", plan.pk)

        serializer = PlanGestionDetailSerializer(plan)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='start-revision',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def start_revision(self, request, pk=None):
        """
        Marquer un plan validé comme « en cours de révision » (#278).

        POST /api/plans/plans/{id}/start-revision/
        Body (optionnel): {"next_rang_plan_id": <id>}

        Met `en_revision` à True et lie éventuellement le plan du rang suivant.
        Ne modifie pas le statut : le plan reste validé fonctionnellement.
        La révision peut être lancée avant ou après le dépassement de
        `annee_fin` — pas de contrainte de fenêtre temporelle.
        """
        plan = self.get_object()

        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': 'Vous devez être référent de ce plan pour lancer sa révision.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if plan.statut not in PlanGestion.EXTENDABLE_STATUSES:
            return Response(
                {'error': "Seul un plan validé (validé, modifié ou mi-parcours) peut entrer en révision."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if plan.en_revision:
            return Response(
                {'error': "Ce plan est déjà en cours de révision."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Lien éventuel vers le brouillon du rang suivant
        next_rang_plan_id = request.data.get('next_rang_plan_id')
        next_rang_plan = None
        if next_rang_plan_id is not None:
            try:
                next_rang_plan = PlanGestion.objects.get(pk=next_rang_plan_id)
            except PlanGestion.DoesNotExist:
                return Response(
                    {'error': f"Plan id={next_rang_plan_id} introuvable."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if next_rang_plan.pk == plan.pk:
                return Response(
                    {'error': "Un plan ne peut pas être son propre rang suivant."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            # Le rang suivant est un plan que l'on rédige : pas celui d'un autre.
            from .access import user_can_write_plan
            if not user_can_write_plan(request.user, next_rang_plan):
                return Response(
                    {'error': "Vous ne pouvez désigner comme rang suivant qu'un plan que vous rédigez."},
                    status=status.HTTP_403_FORBIDDEN
                )

        plan.en_revision = True
        if next_rang_plan is not None:
            plan.next_rang_plan = next_rang_plan
        plan.id_utilisateur_maj = request.user
        plan.save(update_fields=['en_revision', 'next_rang_plan', 'id_utilisateur_maj', 'date_maj'])

        try:
            link_info = f" (rang suivant : {next_rang_plan.nom})" if next_rang_plan else ""
            ActivityService.log_plan_activity(
                plan=plan, action='update', actor=request.user,
                description=f"Plan placé en cours de révision{link_info}",
            )
        except Exception:
            # #837 — le geste a réussi ; l'historique manquant se journalise.
            logger.exception("Historique du plan %s non écrit", plan.pk)

        serializer = PlanGestionDetailSerializer(plan)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='end-revision',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def end_revision(self, request, pk=None):
        """
        Arrêter la révision d'un plan (#278).

        POST /api/plans/plans/{id}/end-revision/

        Repasse `en_revision` à False et retire le lien `next_rang_plan`.
        Le statut du plan n'est pas modifié.
        """
        plan = self.get_object()

        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': 'Vous devez être référent de ce plan pour arrêter sa révision.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if not plan.en_revision:
            return Response(
                {'error': "Ce plan n'est pas en cours de révision."},
                status=status.HTTP_400_BAD_REQUEST
            )

        plan.en_revision = False
        plan.next_rang_plan = None
        plan.id_utilisateur_maj = request.user
        plan.save(update_fields=['en_revision', 'next_rang_plan', 'id_utilisateur_maj', 'date_maj'])

        try:
            ActivityService.log_plan_activity(
                plan=plan, action='update', actor=request.user,
                description="Révision arrêtée",
            )
        except Exception:
            # #837 — le geste a réussi ; l'historique manquant se journalise.
            logger.exception("Historique du plan %s non écrit", plan.pk)

        serializer = PlanGestionDetailSerializer(plan)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='delete-version',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def delete_version(self, request, pk=None):
        """
        Supprime définitivement une version (plan) d'une chaîne de versions (#348).

        POST /api/plans/plans/{id}/delete-version/

        Utilisé par la page « Paramètres du plan de gestion » pour supprimer une
        version quelconque de la chaîne — y compris l'évaluation mi-parcours.

        - Réservé au référent du plan, admin_og, super_admin (`_can_delete_plan`).
        - Supprime le plan et, par CASCADE Django, ses liens (sites, membres,
          référents, organismes rédacteurs, fichiers, enjeux, opérations,
          suivis). Les sites / utilisateurs / organismes eux-mêmes ne sont pas
          supprimés, seules les liaisons le sont.
        - Répare la chaîne : les enfants directs sont re-rattachés au parent du
          plan supprimé (la chaîne reste connectée), puis les versions du/des
          rang(s) impacté(s) sont renumérotées de façon contiguë (1..N).
        - Notifie les acteurs liés.

        Renvoie l'identifiant supprimé et la chaîne de versions restante.
        """
        from django.db import transaction
        from apps.notifications.services import NotificationService

        plan = self.get_object()

        if not self._can_delete_plan(request.user, plan):
            return Response(
                {'detail': "Vous n'avez pas les droits pour supprimer cette version."},
                status=status.HTTP_403_FORBIDDEN,
            )
        # Une version validée ou archivée est l'historique du plan (arrêté,
        # suivis saisis) : elle s'archive, elle ne se supprime pas. Seul un
        # super administrateur garde la main, pour réparer une erreur.
        if plan.statut != 'draft' and not request.user.is_super_admin():
            return Response(
                {'detail': "Seule une version en brouillon peut être supprimée. "
                           "Une version validée ou archivée s'archive.",
                 'code': 'version_non_brouillon'},
                status=status.HTTP_409_CONFLICT,
            )

        # Capturer la chaîne et les acteurs AVANT la suppression.
        chain_ids = [item['id_pg'] for item in plan.get_version_chain()]
        parent = plan.plan_parent
        plan_name = plan.nom
        plan_id = plan.id_pg
        deleted_by = request.user
        referent_ids = list(plan.referents.values_list('id_role', flat=True))
        member_ids = list(
            CorRolePlan.objects.filter(plan_de_gestion=plan).values_list('id_role', flat=True)
        )
        org_ids = list(plan.organismes_redacteurs.values_list('uuid_og', flat=True))

        with transaction.atomic():
            # Re-rattacher les enfants au parent du plan supprimé pour garder la
            # chaîne connectée (plan_parent est SET_NULL : sans cela les enfants
            # deviendraient des racines orphelines).
            # #803 — La version qui porte le suivi du rang le rend à la
            # précédente au lieu de l'emporter dans la cascade.
            from .suivi_porte import confirmation_donnee, refuser_suppression_plan_si_suivi
            from .suivi_version import rendre_suivi
            rendre_suivi(plan)
            # #940 — le suivi que personne ne reprend ne part pas sans confirmation.
            refuser_suppression_plan_si_suivi(plan, confirme=confirmation_donnee(request))
            plan.children.update(plan_parent=parent)
            plan.delete()
            # Renuméroter les versions restantes de la chaîne, par rang.
            survivors = list(
                PlanGestion.objects.filter(id_pg__in=chain_ids).exclude(pk=plan_id)
            )
            PlanGestion.renumber_versions_per_rang(survivors)

        try:
            NotificationService.notify_plan_deleted(
                plan_name=plan_name,
                plan_id=plan_id,
                deleted_by=deleted_by,
                referent_ids=referent_ids,
                org_ids=org_ids,
                member_ids=member_ids,
            )
        except Exception:
            # #837 — jamais avalé sans trace.
            logger.exception("Étape annexe en échec")

        # Construire la chaîne restante pour le frontend.
        anchor = None
        if parent is not None:
            parent.refresh_from_db()
            anchor = parent
        else:
            anchor = PlanGestion.objects.filter(id_pg__in=chain_ids).exclude(pk=plan_id).first()
        remaining = anchor.get_version_chain() if anchor is not None else []

        return Response({'deleted_id': plan_id, 'version_chain': remaining},
                        status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='create-next-rang',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def create_next_rang(self, request, pk=None):
        """
        Créer un brouillon du rang suivant à partir d'un plan validé (#278).

        POST /api/plans/plans/{id}/create-next-rang/
        Body (optionnel) : {
            "nom": str,           # défaut: "Plan de gestion - rang N+1 - <source>"
            "annee_debut": int,   # défaut: plan.annee_fin + 1
            "annee_fin": int,     # défaut: plan.annee_fin + 10
        }

        Le plan source doit être validé (`valide`/`modifie`/`mi_parcours`).
        Accessible aux référents du plan, admin_og+.

        Crée un nouveau plan enfant avec :
        - `plan_parent` = plan source
        - `rang` = plan.rang + 1
        - `id_type_document` = PLAN_REVISE
        - `statut` = draft
        - Copie des sites et référents

        Utilisé notamment lors du lancement d'une révision (#278) pour
        matérialiser le brouillon du rang suivant.
        """
        plan = self.get_object()

        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': 'Vous devez être référent de ce plan pour créer son rang suivant.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if plan.statut not in PlanGestion.DRAFTABLE_PARENT_STATUSES:
            return Response(
                {'error': "Le rang suivant ne peut être créé que depuis un plan validé (validé, modifié ou archivé)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if plan.has_draft_child():
            return Response(
                {'error': "Un brouillon est déjà en cours sur ce plan. Validez ou supprimez le brouillon existant avant d'en créer un nouveau."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if plan.est_remplacee():  # #939
            return Response(
                {'error': PlanGestion.MESSAGE_VERSION_REMPLACEE},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.core.models import Nomenclature
        try:
            revise_type = Nomenclature.objects.get(mnemonique='PLAN_REVISE')
        except Nomenclature.DoesNotExist:
            return Response(
                {'error': "Nomenclature PLAN_REVISE non trouvée. Lancez 'python manage.py import_nomenclatures --force'."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        # Paramètres avec valeurs par défaut dérivées du plan source
        annee_debut_source = plan.annee_fin + 1 if plan.annee_fin else None
        annee_fin_source = plan.annee_fin + 10 if plan.annee_fin else None
        new_rang = (plan.rang or 1) + 1

        nom = request.data.get('nom') or f"Plan de gestion rang {new_rang} - {plan.nom}"
        try:
            annee_debut = request.data.get('annee_debut')
            annee_debut = int(annee_debut) if annee_debut is not None else annee_debut_source
        except (TypeError, ValueError):
            annee_debut = annee_debut_source
        try:
            annee_fin = request.data.get('annee_fin')
            annee_fin = int(annee_fin) if annee_fin is not None else annee_fin_source
        except (TypeError, ValueError):
            annee_fin = annee_fin_source

        # Nouveau rang → nouvelle numérotation (v1). Un changement de rang
        # correspond à un NOUVEAU plan de gestion, pas à une nouvelle version.
        # #377 — copie de toutes les métadonnées du plan source (sauf statut).
        # #377 — contenu copié (enjeux, hiérarchie, suivis, opérations) pour que
        # le rang suivant soit éditable sans impacter la version source.
        # #830 — tout ou rien.
        new_plan = PlanDuplicationService.creer_version(
            plan, request.user,
            nom=nom,
            id_type_document=revise_type,
            version=plan.get_first_version_for_next_rang(),
            annee_debut=annee_debut,
            annee_fin=annee_fin,
            rang=new_rang,
            # #837 — journalisé une fois, avec le plan d'origine.
            description=f"Brouillon du rang {new_rang} créé depuis '{plan.nom}'",
        )

        serializer = PlanGestionDetailSerializer(new_plan)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='create-evaluation',
            permission_classes=[permissions.IsAuthenticated, IsReferent])
    def create_evaluation(self, request, pk=None):
        """
        Créer une évaluation mi-parcours à partir d'un plan validé.

        POST /api/plans/plans/{id}/create-evaluation/

        Le plan source doit être au statut 'valide'.
        Accessible aux référents du plan, admin_og+.
        Crée un nouveau plan enfant avec:
        - plan_parent = plan source
        - id_type_document = EVAL_MI_PARCOURS
        - statut = draft
        - version = plan.get_next_version()
        - Copie des sites et référents
        """
        plan = self.get_object()

        # Vérifier que l'utilisateur est référent de CE plan (ou admin_og+ hors rédacteur principal)
        user = request.user
        if not user_can_manage_plan(user, plan):
            return Response(
                {'error': 'Vous devez être référent de ce plan pour créer une évaluation.'},
                status=status.HTTP_403_FORBIDDEN
            )

        if plan.statut not in PlanGestion.DRAFTABLE_PARENT_STATUSES:
            return Response(
                {'error': "Seul un plan validé (validé, modifié ou archivé) peut donner lieu à une évaluation."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if plan.has_draft_child():
            return Response(
                {'error': "Un brouillon est déjà en cours sur ce plan. Validez ou supprimez le brouillon existant avant d'en créer un nouveau."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if plan.est_remplacee():  # #939
            return Response(
                {'error': PlanGestion.MESSAGE_VERSION_REMPLACEE},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Récupérer la nomenclature EVAL_MI_PARCOURS
        from apps.core.models import Nomenclature
        try:
            eval_type = Nomenclature.objects.get(mnemonique='EVAL_MI_PARCOURS')
        except Nomenclature.DoesNotExist:
            return Response(
                {'error': "Nomenclature EVAL_MI_PARCOURS non trouvée. Lancez 'python manage.py import_nomenclatures --force'."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        # Créer le nouveau plan.
        # #377 — copie de toutes les métadonnées du plan source (sauf statut).
        # #377 — contenu copié pour que l'évaluation soit éditable sans impacter
        # la version source. #830 — tout ou rien.
        # #349 — marquée mi-parcours DÈS le brouillon (et non seulement à sa
        # validation), si aucune mi-parcours n'existe déjà dans la chaîne
        # (unicité). Le drapeau est préservé à la validation.
        new_plan = PlanDuplicationService.creer_version(
            plan, request.user,
            nom=f"Évaluation mi-parcours - {plan.nom}",
            id_type_document=eval_type,
            version=plan.get_next_version(),
            is_mi_parcours=not plan.chain_has_mi_parcours(),
            # #837 — journalisé une fois, avec le plan d'origine.
            description=f"Évaluation mi-parcours créée depuis le plan '{plan.nom}'",
        )

        serializer = PlanGestionDetailSerializer(new_plan)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'], url_path='operation-codes')
    def operation_codes(self, request, pk=None):
        """
        Renvoie le dict {id_operation: code_affichage} pour un plan.

        GET /api/plans/plans/{id}/operation-codes/

        Endpoint léger appelé après un DnD pour rafraîchir uniquement les
        codes (préfixe + rang) sans recharger la totalité de l'arbre du
        plan via `enjeux/by-plan/`. Le calcul lui-même est ~14 requêtes
        SQL grâce au prefetch (#228).
        """
        plan = self.get_object()
        from .serializers_operations import compute_operation_codes_for_plan
        codes = compute_operation_codes_for_plan(plan.pk)
        return Response(codes)

    @action(detail=True, methods=['get'], url_path='operation-code-preview')
    def operation_code_preview(self, request, pk=None):
        """
        #486 — Code d'affichage qu'aurait une action AVANT son enregistrement.

        GET /api/plans/plans/{id}/operation-code-preview/
            ?operation_id=      (édition : action déjà en base, repositionnée)
            &type_action_id=    (nomenclature type d'action)
            &categorie_action_reserve_id=  (nomenclature CT88, prioritaire)
            &numero_manuel=     (numéro fixé, vide = numérotation auto)
            &metrique_id=       (création : métrique parente)
            &indicateur_id=     (création : indicateur parent, sans métrique)

        Le code complet (`préfixe` + `rang calculé sur tout le plan`) ne peut
        pas être déduit côté client : il dépend du parcours de l'arbre entier
        et des numéros réservés manuellement (#485). Cet endpoint rejoue donc
        `compute_operation_codes_for_plan` en simulant les valeurs du
        formulaire, sans rien persister.

        Réponse : {"code": "CS3", "prefix": "CS"}.
        """
        plan = self.get_object()
        from .models_operations import compute_code_prefix
        from .serializers_operations import (
            compute_operation_codes_for_plan, PENDING_OPERATION_KEY,
        )
        from apps.core.models import Nomenclature

        def get_int(name):
            raw = (request.query_params.get(name) or '').strip()
            if not raw:
                return None
            try:
                value = int(raw)
            except (TypeError, ValueError):
                return None
            return value

        def get_nomenclature(name):
            value = get_int(name)
            if value is None:
                return None
            return Nomenclature.objects.filter(pk=value).first()

        prefix = compute_code_prefix(
            get_nomenclature('categorie_action_reserve_id'),
            get_nomenclature('type_action_id'),
        )
        numero_manuel = get_int('numero_manuel')
        # 0 ou négatif = retour à la numérotation automatique (cf. buildPayload).
        if numero_manuel is not None and numero_manuel <= 0:
            numero_manuel = None

        operation_id = get_int('operation_id')
        if operation_id is not None:
            # Édition : l'action est déjà dans l'arbre, on ne fait que
            # substituer les valeurs en cours de saisie à celles en base.
            codes = compute_operation_codes_for_plan(
                plan.pk,
                overrides={operation_id: {
                    'code_prefix': prefix,
                    'numero_manuel': numero_manuel,
                }},
            )
            code = codes.get(operation_id)
        else:
            # Création : l'action est insérée en fin de liste de son parent.
            codes = compute_operation_codes_for_plan(
                plan.pk,
                pending={
                    'code_prefix': prefix,
                    'numero_manuel': numero_manuel,
                    'id_metrique': get_int('metrique_id'),
                    'id_indicateur': get_int('indicateur_id'),
                },
            )
            code = codes.get(PENDING_OPERATION_KEY)

        return Response({'code': code, 'prefix': prefix})

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """
        Statistiques des Plans de Gestion — applique les mêmes filtres que la liste.

        GET /api/plans/plans/stats/?organisme=&statut=&search=…

        #184 : avant ce fix, l'endpoint utilisait `get_queryset()` sans
        passer par `filter_queryset()`, donc les vignettes côté admin
        ignoraient le filtre organisme/statut. Le cache 15 min a aussi été
        retiré (les compteurs doivent refléter immédiatement le choix de
        l'utilisateur).
        """
        queryset = self.filter_queryset(self.get_queryset())
        
        stats = {
            'total': queryset.count(),
            'par_statut': {},
            'par_periode': {},
            'gestion_partagee': queryset.filter(gestion_partagee=True).count(),
            'avec_geometrie': queryset.filter(geometrie__isnull=False).count(),
            'ct88': queryset.filter(ct88=True).count(),
            'risque_incendie': queryset.filter(risque_incendie=True).count(),
        }
        
        # Statistiques par statut
        for statut, _ in PlanGestion.STATUT_CHOICES:
            stats['par_statut'][statut] = queryset.filter(statut=statut).count()
        
        # Statistiques par période (dernières années)
        from datetime import datetime
        current_year = datetime.now().year
        for year in range(current_year - 5, current_year + 5):
            count = queryset.filter(PlanGestion.actif_en_q(year)).count()  # #675
            if count > 0:
                stats['par_periode'][year] = count
        
        return Response(stats)


class CorPgFichierViewSet(viewsets.ModelViewSet):
    """
    ViewSet pour les fichiers de Plans de Gestion.
    
    Fonctionnalités:
    - Upload de fichiers
    - Téléchargement sécurisé
    - Filtres par type de fichier
    - Permissions selon le plan
    """
    
    queryset = CorPgFichier.objects.all().select_related(
        'plan_de_gestion', 'id_utilisateur_upload'
    )
    serializer_class = CorPgFichierSerializer
    # #713 — Pas de `CanModifyOnlyDraftPlan` : les documents du plan (arrêté,
    # avis CSRPN, version signée…) arrivent le plus souvent après la
    # validation. Le verrou brouillon (#248) protège le contenu rédigé, pas
    # les pièces jointes.
    permission_classes = [permissions.IsAuthenticated, IsReferent]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = CorPgFichierFilter
    search_fields = ['nom_fichier', 'titre', 'description', 'auteur']
    ordering_fields = ['nom_fichier', 'type_fichier', 'ordre_affichage', 'date_upload']
    ordering = ['ordre_affichage', 'nom_fichier']
    
    def get_permissions(self):
        """
        #372 — Lecture (list/retrieve/download) accessible à tout utilisateur
        authentifié : l'accès réel est déjà borné par ``get_queryset()`` (plans
        accessibles) et par la vérification du plan dans l'action ``download``.
        Exiger ``IsReferent`` au niveau vue bloquait à tort le téléchargement
        pour les non-référents légitimes (admin d'organisme, membre du plan).
        Les écritures (upload/suppression) restent réservées aux référents,
        quel que soit le statut du plan (#713).
        """
        if self.action in ('list', 'retrieve', 'download'):
            return [permissions.IsAuthenticated()]
        # Référent de CE plan ou gestionnaire : être référent d'autre chose
        # ouvrait le dépôt dans n'importe quel plan.
        return [permissions.IsAuthenticated(), IsReferent(), PeutEcrireLePlan()]

    def get_queryset(self):
        """Filtrer les fichiers selon les permissions sur les plans."""
        user = self.request.user

        if user.is_super_admin() or user.is_redacteur_principal():
            return self.queryset

        # Filtrer selon les plans accessibles à l'utilisateur
        plan_viewset = PlanGestionViewSet()
        plan_viewset.request = self.request
        plan_viewset.kwargs = {}
        plan_ids = plan_viewset.get_queryset().values_list('id_pg', flat=True)
        return self.queryset.filter(plan_de_gestion__id_pg__in=plan_ids)
    
    def perform_create(self, serializer):
        """Définir l'utilisateur qui upload le fichier."""
        serializer.save(id_utilisateur_upload=self.request.user)
    
    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        """
        Télécharger un fichier.
        
        GET /api/plans/fichiers/{id}/download/
        """
        fichier = self.get_object()
        
        # Vérifier si le fichier est public ou si l'utilisateur a les permissions
        if not fichier.public:
            plan_viewset = PlanGestionViewSet()
            plan_viewset.request = request
            plan_viewset.kwargs = {}
            plan_queryset = plan_viewset.get_queryset()

            if not plan_queryset.filter(id_pg=fichier.plan_de_gestion.id_pg).exists():
                return Response({'error': 'Permissions insuffisantes'},
                              status=status.HTTP_403_FORBIDDEN)

        # Résoudre le chemin absolu du fichier
        from django.conf import settings
        from .fichiers_documents import chemin_absolu
        chemin = chemin_absolu(fichier.chemin_fichier or '')

        # Vérifier que le fichier existe (#833 : un chemin vide désignait
        # MEDIA_ROOT lui-même, un dossier → 500)
        if not chemin or not os.path.isfile(chemin):
            return HttpResponse(
                b'Fichier non disponible sur le serveur',
                content_type='text/plain',
                status=404
            )

        # Servi en flux (un document peut peser 1 Go), en-tête Content-Disposition
        # construit par Django (un « " » ou un « — » dans le nom le cassaient),
        # type et ouverture déduits de l'extension enregistrée au dépôt.
        from apps.search.documents import servir
        return servir(fichier.nom_fichier, chemin, fichier.extension)


# Vues fonctionnelles pour actions spécifiques

@extend_schema(
    summary='Assigner des sites à plusieurs plans',
    description=(
        "Crée la relation plan ↔ site pour chaque couple (relations déjà existantes ignorées). "
        "Réservé aux administrateurs d'organisme ; l'utilisateur doit pouvoir gérer chacun des sites."
    ),
    request=inline_serializer(
        name='BulkAssignSitesRequest',
        fields={
            'plan_ids': drf_serializers.ListField(child=drf_serializers.IntegerField()),
            'site_ids': drf_serializers.ListField(child=drf_serializers.IntegerField()),
            'commentaire': drf_serializers.CharField(required=False, default='Assignation en masse'),
        },
    ),
    responses={
        200: inline_serializer(
            name='BulkAssignSitesResponse',
            fields={
                'message': drf_serializers.CharField(),
                'relations': drf_serializers.ListField(
                    child=drf_serializers.CharField(), help_text='Libellés « plan ↔ site » créés'),
            },
        ),
        400: REPONSE_400,
        403: OpenApiResponse(response=ERREUR_SERIALIZER, description='Permissions insuffisantes sur un site'),
    },
)
@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, IsAdminOrganisme])
def bulk_assign_sites(request):
    """
    Assigner plusieurs sites à plusieurs plans.
    
    POST /api/plans/bulk_assign_sites/
    Body: {
        "plan_ids": [1, 2, 3],
        "site_ids": [4, 5, 6],
        "commentaire": "Assignation en masse"
    }
    """
    plan_ids = request.data.get('plan_ids', [])
    site_ids = request.data.get('site_ids', [])
    commentaire = request.data.get('commentaire', 'Assignation en masse')
    
    if not plan_ids or not site_ids:
        return Response({'error': 'plan_ids et site_ids requis'}, 
                       status=status.HTTP_400_BAD_REQUEST)
    
    try:
        from apps.users.models import Site
        plans = PlanGestion.objects.filter(id_pg__in=plan_ids)
        sites = Site.objects.filter(id_site__in=site_ids)
        
        # #961 — un site archivé ne se rattache plus à un plan
        if any(site.est_archive for site in sites):
            return Response({'error': SITE_ARCHIVE_NON_RATTACHABLE, 'code': 'site_archive'},
                            status=status.HTTP_400_BAD_REQUEST)
        # Vérifier les permissions sur tous les sites
        for site in sites:
            if not request.user.can_manage_site(site):
                return Response({'error': f'Permissions insuffisantes pour le site {site.nom_site}'}, 
                              status=status.HTTP_403_FORBIDDEN)
        # … et sur chaque plan : un plan d'un autre organisme ne reçoit pas de site.
        from .access import user_can_write_plan
        for plan in plans:
            if not user_can_write_plan(request.user, plan):
                return Response({'error': f'Permissions insuffisantes pour le plan {plan.nom}'},
                                status=status.HTTP_403_FORBIDDEN)
        
        created_relations = []
        for plan in plans:
            for i, site in enumerate(sites, 1):
                cor_site_pg, created = CorSitePg.objects.get_or_create(
                    plan_de_gestion=plan,
                    site=site,
                    defaults={
                        'rang': i,
                        'commentaire': commentaire
                    }
                )
                if created:
                    created_relations.append(f'{plan.nom} ↔ {site.nom_site}')
        
        return Response({
            'message': f'{len(created_relations)} relations créées',
            'relations': created_relations
        })
        
    except Exception as e:
        return Response({'error': str(e)}, 
                       status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    summary='Export GeoJSON complet des plans',
    description=(
        "FeatureCollection des plans visibles par l'utilisateur qui ont une géométrie (EPSG:4326). "
        "Réponse mise en cache 30 minutes."
    ),
    responses={200: geojson_feature_collection_schema(
        inline_serializer(
            name='PlanExportGeoJSONProperties',
            fields={
                'id_pg': drf_serializers.IntegerField(),
                'nom': drf_serializers.CharField(),
                'periode': drf_serializers.CharField(),
                'statut': drf_serializers.CharField(),
                'gestion_partagee': drf_serializers.BooleanField(),
                'nb_sites': drf_serializers.IntegerField(),
                'organismes': drf_serializers.ListField(child=drf_serializers.CharField()),
            },
        ),
        crs=True,
        name='PlanExportGeoJSON',
    )},
)
@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
@method_decorator(cache_page(60 * 30))
def export_geojson(request):
    """
    Export GeoJSON complet des plans avec géométries.
    
    GET /api/plans/export_geojson/
    """
    # Utiliser le même filtrage que le ViewSet
    viewset = PlanGestionViewSet()
    viewset.request = request
    queryset = viewset.get_queryset().filter(geometrie__isnull=False)
    
    features = []
    for plan in queryset:
        properties = {
            'id_pg': plan.id_pg,
            'nom': plan.nom,
            'periode': plan.get_periode_gestion(),
            'statut': plan.statut,
            'gestion_partagee': plan.gestion_partagee,
            'nb_sites': plan.sites.count(),
            'organismes': plan.get_organismes_gestionnaires(),
        }
        
        feature = {
            'type': 'Feature',
            'geometry': plan.geometrie.__geo_interface__,
            'properties': properties
        }
        features.append(feature)
    
    geojson = {
        'type': 'FeatureCollection',
        'crs': {
            'type': 'name',
            'properties': {'name': 'EPSG:4326'}
        },
        'features': features
    }
    
    return JsonResponse(geojson, json_dumps_params={'ensure_ascii': False})