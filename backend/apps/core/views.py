"""
Views pour les modeles du core.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from django.utils.translation import gettext as _
from django_filters import rest_framework as filters
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from drf_spectacular.utils import (
    extend_schema, extend_schema_view, inline_serializer, OpenApiParameter, OpenApiResponse,
)
from drf_spectacular.types import OpenApiTypes
from rest_framework import serializers as drf_serializers

from config.spectacular import ERREUR_SERIALIZER, REPONSE_403, REPONSE_404

from apps.users.permissions import IsSuperAdmin, IsAdminOrganisme
from apps.notifications.models import ValidationRequest, Notification
from apps.users.models import CorRoleSite, CorOgSite

from .models import Module, ErrorLog, ActivityLog, Nomenclature, SiteConfiguration
from .docker_modules import (
    DockerModuleError,
    RE_CODE_MODULE,
    ajouter_registre_supplementaire,
    arreter_conteneur,
    demarrer_conteneur,
    desactiver_role_module_pg,
    docker_disponible,
    etat_registres_autorises,
    inspecter_image_locale,
    lire_journaux_conteneur,
    lister_images_locales,
    mesurer_stockage_module,
    mettre_a_jour_conteneur,
    nom_conteneur_pour,
    recuperer_catalogue_modules,
    registres_autorises,
    registres_verrouilles,
    retirer_registre_supplementaire,
    supprimer_conteneur,
    supprimer_image_locale,
    supprimer_schema_module_pg,
    telecharger_image,
    version_est_plus_recente,
)
from .parametres import entier_borne
from .serializers import (
    ModuleSerializer,
    ModuleListSerializer,
    ModuleCreateUpdateSerializer,
    DockerStatusSerializer,
    DockerLocalImageSerializer,
    DockerInspectRequestSerializer,
    DockerInstallModuleSerializer,
    DockerCatalogResponseSerializer,
    DockerAllowedRegistriesSerializer,
    DockerAllowedRegistryMutationSerializer,
    DockerUpdateModuleSerializer,
    DockerLogsResponseSerializer,
    DockerStorageUsageSerializer,
    ModuleLaunchSessionResponseSerializer,
    ErrorLogListSerializer,
    ErrorLogDetailSerializer,
    ErrorLogStatsSerializer,
    ActivityLogListSerializer,
    ActivityLogDetailSerializer,
    ActivityLogStatsSerializer,
    NomenclatureSerializer,
    SiteConfigurationSerializer,
    SiteConfigurationUpdateSerializer,
)
from .services import ActivityService
from .views_modules_docker import (
    BOOTSTRAP_SUBPATH,
    DUREE_SESSION_MODULE_S,
    ModuleOriginConfigError,
    emettre_ticket_bootstrap_module,
    normaliser_origine,
    poser_cookie_session_module,
    rafraichir_statut_docker,
    rafraichir_statuts_docker,
    resoudre_origine_modules,
    utilisateur_a_acces_module,
)

# Mapping des types frontend -> mnémonique backend TypeNomenclature
NOMENCLATURE_TYPE_MAPPING = {
    'TYPE_SITE': 'Espace naturel',
    'TYPE_EVALUATION': 'Evaluation PG',
    'TYPE_REDACTEUR': 'Rédacteur type',
    'TYPE_DOCUMENT_PLAN': 'Type document plan',
}


# =============================================================================
# Nomenclature ViewSet
# =============================================================================

@extend_schema_view(
    list=extend_schema(
        summary='Lister les nomenclatures actives',
        parameters=[
            OpenApiParameter('type', OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
                             description='Type de nomenclature : alias frontend (TYPE_SITE, TYPE_EVALUATION, '
                                         'TYPE_REDACTEUR, TYPE_DOCUMENT_PLAN) ou mnémonique du type. '
                                         'TYPE_ACTION et TYPE_PRESSION ajoutent `group_label` à chaque élément.'),
            OpenApiParameter('prefix', OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
                             description='Ne garde que les codes `cd_nomenclature` commençant par ce préfixe'),
        ],
    ),
    retrieve=extend_schema(
        summary='Détail d\'une nomenclature',
        parameters=[OpenApiParameter('id', OpenApiTypes.INT, OpenApiParameter.PATH,
                                     description='Identifiant `id_nomenclature`')],
    ),
)
class NomenclatureViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API en lecture seule pour les nomenclatures.
    Filtrage par type via ?type=TYPE_SITE, ?type=TYPE_EVALUATION, etc.
    Paramètres optionnels :
    - ?prefix=CS  →  filtre les nomenclatures dont cd_nomenclature commence par le préfixe
    """
    serializer_class = NomenclatureSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        qs = Nomenclature.objects.filter(actif=True).select_related('id_type')
        type_param = self.request.query_params.get('type')
        if type_param:
            mnemonique = NOMENCLATURE_TYPE_MAPPING.get(type_param, type_param)
            qs = qs.filter(id_type__mnemonique=mnemonique)
        # Filtre optionnel par préfixe de code
        prefix = self.request.query_params.get('prefix')
        if prefix:
            qs = qs.filter(cd_nomenclature__startswith=prefix)
        return qs.order_by('hierarchy', 'label')

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        type_param = request.query_params.get('type')
        if type_param == 'TYPE_ACTION':
            from apps.plans.referentiel_actions import libelles_groupes
            from .action_type_groups import get_action_group
            # #788 — titres de groupe lus dans la version du référentiel, pas
            # dans les catégories d'action réserve (CT88).
            categories = libelles_groupes()
            for item in response.data:
                item['group_label'] = get_action_group(
                    item.get('cd_nomenclature', ''), categories
                )
        elif type_param == 'TYPE_PRESSION':
            from .pressure_type_groups import get_pressure_group
            for item in response.data:
                item['group_label'] = get_pressure_group(
                    item.get('cd_nomenclature', '')
                )
        return response


# =============================================================================
# SiteConfiguration View
# =============================================================================

@extend_schema_view(
    get=extend_schema(
        tags=['settings'],
        summary="Configuration de l'instance",
        description="Paramètres publics de l'instance (image d'accueil, logo, couleurs, options). "
                    "Sans authentification.",
        auth=[],
        responses={200: SiteConfigurationSerializer},
    ),
    patch=extend_schema(
        tags=['settings'],
        summary="Mettre à jour la configuration de l'instance",
        description=(
            "Super admin uniquement. Mise à jour partielle ; accepte `multipart/form-data` pour "
            "téléverser `homepage_image` / `structure_logo`. Envoyer `homepage_image=''` ou "
            "`reset_image=true` supprime l'image d'accueil ; `structure_logo=''` ou `reset_logo=true` "
            "supprime le logo. Modifier `federation_partage` retire les plans du hub ou les republie (#636)."
        ),
        request={
            'multipart/form-data': SiteConfigurationUpdateSerializer,
            'application/json': SiteConfigurationUpdateSerializer,
        },
        responses={200: SiteConfigurationSerializer, 400: OpenApiResponse(description='Données invalides'),
                   403: REPONSE_403},
    ),
)
class SiteConfigurationView(APIView):
    """
    Vue pour la configuration globale du site.

    Endpoints:
    - GET /api/settings/ - Retourne la configuration (public, pas d'auth)
    - PATCH /api/settings/ - Met a jour l'image (super_admin uniquement)
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        """
        GET: Pas d'authentification requise
        PATCH/PUT: Super admin uniquement
        """
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsSuperAdmin()]

    def get(self, request):
        """
        GET /api/settings/
        Retourne la configuration du site (public).
        """
        config = SiteConfiguration.get_instance()
        serializer = SiteConfigurationSerializer(config, context={'request': request})
        return Response(serializer.data)

    def patch(self, request):
        """
        PATCH /api/settings/
        Met a jour la configuration (super_admin only).
        Supporte l'upload d'image via multipart/form-data.
        """
        config = SiteConfiguration.get_instance()

        # Gestion de la suppression d'image (reset to default)
        if request.data.get('homepage_image') == '' or request.data.get('reset_image') == 'true':
            # Supprimer l'image actuelle si elle existe
            if config.homepage_image:
                config.homepage_image.delete(save=False)
            config.homepage_image = None
            config.updated_by = request.user
            config.save()
            serializer = SiteConfigurationSerializer(config, context={'request': request})
            return Response(serializer.data)

        # #448 — Suppression du logo de la structure (reset)
        if request.data.get('structure_logo') == '' or request.data.get('reset_logo') == 'true':
            if config.structure_logo:
                config.structure_logo.delete(save=False)
            config.structure_logo = None
            config.updated_by = request.user
            config.save()
            serializer = SiteConfigurationSerializer(config, context={'request': request})
            return Response(serializer.data)

        # Use update serializer for write operations
        update_serializer = SiteConfigurationUpdateSerializer(
            config,
            data=request.data,
            partial=True,
            context={'request': request}
        )
        update_serializer.is_valid(raise_exception=True)
        partage_avant = config.federation_partage
        config = update_serializer.save(updated_by=request.user)

        # #636 — Le consentement au partage n'est pas un simple booléen : le
        # retirer retire les plans du hub (et donc l'accès à l'exploration
        # nationale, que le hub réserve à qui publie) ; le redonner republie.
        if partage_avant != config.federation_partage:
            from apps.search.raccordement import consentement_modifie

            consentement_modifie(partage_avant, config.federation_partage)

        # Return data with read serializer (relative URLs)
        return Response(SiteConfigurationSerializer(config, context={'request': request}).data)


@extend_schema_view(
    get=extend_schema(
        tags=['settings'],
        summary="Image de personnalisation de l'instance",
        description="Sert le logo de la structure (`/settings/structure-logo/`) ou l'image d'accueil "
                    "(`/settings/homepage-image/`). Public, mis en cache 24 h (`?v=` dans l'URL pour invalider).",
        auth=[],
        responses={
            200: OpenApiResponse(response=OpenApiTypes.BINARY, description='Fichier image (content-type du fichier)'),
            404: OpenApiResponse(description='Aucune image configurée'),
        },
    ),
)
class SiteConfigurationImageView(APIView):
    """
    #660 — Sert le logo de la structure ou l'image d'accueil.

    GET /api/settings/homepage-image/ et /api/settings/structure-logo/ (public).
    En production (DEBUG=False), Django ne sert pas /media/ et aucun proxy ne
    l'y route : l'image doit passer par /api/, seul préfixe dirigé vers le
    backend dans toutes les topologies (Apache du frontend, vhost, Traefik).
    Seules ces deux images sont exposées — pas le reste de /media/, où vivent
    les pièces jointes des plans.
    """

    permission_classes = [AllowAny]
    field_name = None

    def get(self, request):
        from django.http import FileResponse, Http404

        image = getattr(SiteConfiguration.get_instance(), self.field_name)
        if not image:
            raise Http404
        try:
            handle = image.open('rb')
        except FileNotFoundError:
            raise Http404
        response = FileResponse(handle)
        # L'URL change avec le fichier (?v=), elle peut donc être mise en cache.
        response['Cache-Control'] = 'public, max-age=86400'
        return response


class ModuleViewSet(viewsets.ModelViewSet):
    """
    ViewSet pour la gestion des modules applicatifs.

    Endpoints:
    - GET /api/modules/ - Liste des modules actifs (public pour utilisateurs connectes)
    - GET /api/modules/{id}/ - Detail d'un module
    - POST /api/modules/ - Creer un module (super_admin)
    - PUT /api/modules/{id}/ - Modifier un module (super_admin)
    - DELETE /api/modules/{id}/ - Supprimer un module (super_admin)
    - GET /api/modules/all/ - Tous les modules y compris inactifs (super_admin)
    - GET /api/modules/requiring_access/ - Modules necessitant un acces
    - GET /api/modules/my_accessible/ - Modules accessibles par l'utilisateur connecte
    """

    queryset = Module.objects.all()
    permission_classes = [IsAuthenticated]

    SUPER_ADMIN_ACTIONS = frozenset({
        'create', 'update', 'partial_update', 'destroy', 'all',
        'docker_status', 'local_images', 'catalog', 'allowed_registries',
        'inspect_image', 'install_docker',
        'start', 'stop', 'uninstall', 'logs', 'storage', 'update_docker',
    })

    def get_serializer_class(self):
        if self.action == 'list':
            return ModuleListSerializer
        if self.action in ['create', 'update', 'partial_update']:
            return ModuleCreateUpdateSerializer
        return ModuleSerializer

    def get_queryset(self):
        """
        Par defaut, retourne uniquement les modules actifs.
        Les actions d'administration voient tous les modules y compris inactifs.
        """
        if self.action in self.SUPER_ADMIN_ACTIONS:
            return Module.objects.all()
        return Module.objects.filter(is_active=True)

    def get_permissions(self):
        """
        Permissions selon l'action:
        - list, retrieve, requiring_access, my_accessible, access_status,
          by_code, launch_session: IsAuthenticated (+ contrôle d'accès dans la vue)
        - administration & pilotage Docker: IsSuperAdmin
        """
        if self.action in self.SUPER_ADMIN_ACTIONS:
            return [IsSuperAdmin()]
        return [IsAuthenticated()]

    def perform_update(self, serializer):
        avant_requires_access = serializer.instance.requires_access
        module = serializer.save()
        if module.requires_access != avant_requires_access:
            mode = "accès sur demande" if module.requires_access else "ouvert à tous"
            ActivityService.log_activity(
                entity_type='instance',
                entity_id=module.id,
                entity_name=module.name,
                action='update',
                actor=self.request.user,
                description=f"Mode d'accès du module « {module.name} » passé en {mode}",
                metadata={
                    'module_code': module.code,
                    'requires_access': module.requires_access,
                },
                visibility='system',
            )

    @staticmethod
    def _demande_suppression_bdd(request) -> bool:
        val = request.query_params.get('drop_database')
        if val is None and isinstance(getattr(request, 'data', None), dict):
            val = request.data.get('drop_database')
        if isinstance(val, bool):
            return val
        return str(val or '').strip().lower() in ('1', 'true', 'yes', 'oui')

    def destroy(self, request, *args, **kwargs):
        """
        DELETE /api/modules/{id}/ — Empêche de laisser un conteneur ou un rôle
        PostgreSQL orphelin si la suppression est appelée directement sur un module Docker.
        """
        module = self.get_object()
        if module.module_type == Module.MODULE_TYPE_DOCKER:
            drop_db = self._demande_suppression_bdd(request)
            try:
                supprimer_conteneur(module.container_name)
                if drop_db:
                    supprimer_schema_module_pg(module.code)
                else:
                    desactiver_role_module_pg(module.code)
            except DockerModuleError as exc:
                return Response({'detail': exc.message}, status=exc.status_code)
            nom = module.name
            code = module.code
            mod_id = module.id
            module.delete()
            detail_bdd = 'base PostgreSQL supprimée' if drop_db else 'base PostgreSQL conservée'
            ActivityService.log_activity(
                entity_type='instance',
                entity_id=mod_id,
                entity_name=nom,
                action='delete',
                actor=request.user,
                description=f"Module Docker désinstallé ({detail_bdd}) : {nom} ({code})",
                metadata={'module_code': code, 'drop_database': drop_db},
                visibility='system',
            )
            return Response(status=status.HTTP_204_NO_CONTENT)
        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=['get'])
    def all(self, request):
        """
        GET /api/modules/all/
        Retourne tous les modules y compris inactifs (super_admin only).
        Rafraîchit au vol en un seul appel batch l'état des conteneurs Docker.
        """
        modules = list(Module.objects.all())
        rafraichir_statuts_docker(modules, sauvegarder=True)
        serializer = ModuleSerializer(modules, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def requiring_access(self, request):
        """
        GET /api/modules/requiring_access/
        Retourne les modules qui necessitent une demande d'acces.
        """
        queryset = self.get_queryset().filter(requires_access=True)
        serializer = ModuleListSerializer(queryset, many=True)
        return Response(serializer.data)

    def _build_module_access_status(self, user, module: Module) -> dict:
        """Construit le statut d'accès détaillé d'un utilisateur pour un module."""
        if not module.requires_access:
            return {
                'module_code': module.code,
                'requires_access': False,
                'has_access': True,
                'status': 'granted',
                'message': "Ce module ne necessite pas d'acces specifique.",
            }

        if user.is_super_admin():
            return {
                'module_code': module.code,
                'requires_access': True,
                'has_access': True,
                'status': 'granted',
                'message': 'Vous avez acces a ce module.',
            }

        access_request = ValidationRequest.objects.filter(
            requester=user,
            request_type='module_access',
            target_module=module.code,
            target_resource__isnull=True,
        ).order_by('-created_at').first()

        if not access_request:
            return {
                'module_code': module.code,
                'requires_access': True,
                'has_access': False,
                'status': 'none',
                'message': "Vous n'avez pas encore demande l'acces a ce module.",
            }

        status_messages = {
            'pending': 'Votre demande est en attente de validation.',
            'approved': 'Vous avez acces a ce module.',
            'rejected': 'Votre demande a ete rejetee.',
            'cancelled': 'Votre demande a ete annulee.',
            'expired': 'Votre demande a expire.',
        }

        return {
            'module_code': module.code,
            'requires_access': True,
            'has_access': access_request.status == 'approved',
            'status': access_request.status,
            'request_id': access_request.id,
            'message': status_messages.get(access_request.status, ''),
            'comment': access_request.validation_comment or '',
            'created_at': access_request.created_at.isoformat(),
            'validated_at': access_request.validated_at.isoformat() if access_request.validated_at else None,
        }

    @action(detail=False, methods=['get'])
    def my_accessible(self, request):
        """
        GET /api/modules/my_accessible/
        Retourne les modules a afficher sur l'accueil pour l'utilisateur connecte.
        Inclut:
        - Tous les modules qui ne necessitent pas d'acces
        - Tous les modules externes Docker actifs (tuile visible pour tous ; la demande
          d'acces s'effectue dans la page du module lorsque requires_access=True)
        - Les modules avec acces approuve pour l'utilisateur (ou tous pour super_admin)
        """
        user = request.user

        if user.is_super_admin():
            all_accessible = self.get_queryset().order_by('display_order', 'name')
            serializer = ModuleListSerializer(all_accessible, many=True)
            return Response(serializer.data)

        # Modules ne necessitant pas d'acces
        public_modules = self.get_queryset().filter(requires_access=False)

        # Modules externes Docker en mode granulaire par ressource : tuile visible
        # pour tous afin de demander l'accès objet par objet dans le module.
        # En mode global (`access_mode='module'`), ils suivent le même filtrage que
        # les modules natifs (visibles seulement si ouverts ou approuvés).
        docker_resource_modules = self.get_queryset().filter(
            module_type=Module.MODULE_TYPE_DOCKER,
            access_mode=Module.ACCESS_MODE_RESOURCE,
        )

        # Codes des modules avec acces global approuve
        approved_module_codes = ValidationRequest.objects.filter(
            requester=user,
            request_type='module_access',
            target_resource__isnull=True,
            status='approved'
        ).values_list('target_module', flat=True)

        # Modules avec acces approuve
        approved_modules = self.get_queryset().filter(
            requires_access=True,
            code__in=approved_module_codes
        )

        # Combiner les querysets
        all_accessible = (public_modules | docker_resource_modules | approved_modules).distinct().order_by('display_order', 'name')

        serializer = ModuleListSerializer(all_accessible, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def access_status(self, request, pk=None):
        """
        GET /api/modules/{id}/access_status/
        Retourne le statut d'acces de l'utilisateur pour ce module.
        """
        module = self.get_object()
        return Response(self._build_module_access_status(request.user, module))

    # ------------------------------------------------------------------
    # Modules Docker
    # ------------------------------------------------------------------

    @extend_schema(
        tags=['modules'],
        summary='État du démon Docker pour les modules externes',
        responses={200: DockerStatusSerializer, 403: REPONSE_403},
    )
    @action(detail=False, methods=['get'], url_path='docker-status')
    def docker_status(self, request):
        """GET /api/modules/docker-status/ — Vérifie la disponibilité du démon Docker."""
        return Response(DockerStatusSerializer(docker_disponible()).data)

    @extend_schema(
        methods=['GET'],
        tags=['modules'],
        summary='Images Docker locales déclarées comme modules CICADA',
        responses={200: DockerLocalImageSerializer(many=True), 403: REPONSE_403},
    )
    @extend_schema(
        methods=['DELETE'],
        tags=['modules'],
        summary='Supprimer une image Docker locale de module CICADA non utilisée',
        parameters=[
            OpenApiParameter(
                name='image_ref',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Référence de l'image Docker à supprimer (ex. ghcr.io/rnf-si/mod:0.3.0).",
            ),
        ],
        responses={
            204: OpenApiResponse(description='Image locale supprimée'),
            400: ERREUR_SERIALIZER,
            403: REPONSE_403,
            404: REPONSE_404,
            409: ERREUR_SERIALIZER,
        },
    )
    @action(detail=False, methods=['get', 'delete'], url_path='local-images')
    def local_images(self, request):
        """GET/DELETE /api/modules/local-images/ — Liste ou supprime les images locales de modules CICADA."""
        if request.method == 'DELETE':
            cible = (
                request.query_params.get('image_ref')
                or (request.data.get('image_ref') if isinstance(request.data, dict) else '')
                or ''
            ).strip()
            if not cible:
                return Response(
                    {'detail': _("Veuillez préciser l'image Docker à supprimer (paramètre « image_ref »).")},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            mod_actif = Module.objects.filter(
                module_type=Module.MODULE_TYPE_DOCKER,
                image_ref=cible,
            ).first()
            if mod_actif is not None:
                return Response(
                    {
                        'detail': _(
                            "L'image « %(ref)s » est actuellement utilisée par le module « %(name)s ». "
                            "Mettez à jour ou désinstallez le module avant de la supprimer."
                        ) % {'ref': cible, 'name': mod_actif.name},
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            try:
                supprimer_image_locale(cible)
            except DockerModuleError as exc:
                return Response({'detail': exc.message}, status=exc.status_code)

            ActivityService.log_activity(
                entity_type='instance',
                entity_id=1,
                entity_name='Modules Docker',
                action='delete',
                actor=request.user,
                description=f"Image Docker locale supprimée : {cible}",
                metadata={'image_ref': cible},
                visibility='system',
            )
            return Response(status=status.HTTP_204_NO_CONTENT)

        try:
            images = lister_images_locales()
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)

        docker_mods_by_ref = {
            m.image_ref: m
            for m in Module.objects.filter(module_type=Module.MODULE_TYPE_DOCKER)
            if m.image_ref
        }
        for img in images:
            mod_using = docker_mods_by_ref.get(img['image_ref'])
            img['in_use'] = mod_using is not None
            img['installed_module_id'] = mod_using.id if mod_using else None
            img['installed_module_name'] = mod_using.name if mod_using else ''

        return Response(DockerLocalImageSerializer(images, many=True).data)

    @extend_schema(
        tags=['modules'],
        summary='Catalogue officiel des modules externes CICADA disponibles sur GHCR',
        parameters=[
            OpenApiParameter(
                name='refresh',
                type=OpenApiTypes.BOOL,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Force le rafraîchissement du cache du catalogue distant.',
            ),
        ],
        responses={200: DockerCatalogResponseSerializer, 403: REPONSE_403},
    )
    @action(detail=False, methods=['get'], url_path='catalog')
    def catalog(self, request):
        """GET /api/modules/catalog/ — Retourne le catalogue distant filtré + état d'installation local."""
        force_refresh = str(request.query_params.get('refresh', '')).strip().lower() in ('1', 'true', 'yes')
        try:
            brut = recuperer_catalogue_modules(force_refresh=force_refresh)
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)

        installes = {m.code: m for m in Module.objects.all()}
        prefixes_actifs = registres_autorises()
        verrouille = registres_verrouilles()
        enrichis = []
        for item in brut.get('modules') or []:
            est_autorise = any(item['image_ref'].startswith(p) for p in prefixes_actifs)
            # Si le serveur verrouille strictement les registres, on ne montre que ceux autorisés
            if verrouille and not est_autorise:
                continue
            mod_db = installes.get(item['code'])
            est_docker_installe = bool(mod_db and mod_db.module_type == Module.MODULE_TYPE_DOCKER)
            ver_installee = (mod_db.module_version or '') if mod_db else ''
            enrichis.append({
                **item,
                'registry_trusted': est_autorise,
                'installed': mod_db is not None,
                'installed_module_id': mod_db.id if est_docker_installe else None,
                'installed_version': ver_installee,
                'installed_image_ref': (mod_db.image_ref or '') if est_docker_installe else '',
                'update_available': bool(
                    est_docker_installe
                    and version_est_plus_recente(item['version'], ver_installee)
                ),
            })

        payload = {
            **brut,
            'registries_locked': verrouille,
            'modules': enrichis,
        }
        return Response(DockerCatalogResponseSerializer(payload).data)

    @extend_schema(
        methods=['GET'],
        tags=['modules'],
        summary='Lister les organisations et registres Docker autorisés sur cette instance',
        responses={200: DockerAllowedRegistriesSerializer, 403: REPONSE_403},
    )
    @extend_schema(
        methods=['POST'],
        tags=['modules'],
        summary='Autoriser une nouvelle organisation ou un registre Docker sur cette instance',
        request=DockerAllowedRegistryMutationSerializer,
        responses={200: DockerAllowedRegistriesSerializer, 400: ERREUR_SERIALIZER, 403: REPONSE_403},
    )
    @extend_schema(
        methods=['DELETE'],
        tags=['modules'],
        summary='Retirer une organisation supplémentaire de la liste des registres autorisés',
        parameters=[
            OpenApiParameter(
                name='registry',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Préfixe de l'organisation à retirer (ex. ghcr.io/reseau-cen/).",
            ),
        ],
        responses={200: DockerAllowedRegistriesSerializer, 400: ERREUR_SERIALIZER, 403: REPONSE_403},
    )
    @action(detail=False, methods=['get', 'post', 'delete'], url_path='allowed-registries')
    def allowed_registries(self, request):
        """GET/POST/DELETE /api/modules/allowed-registries/ — Gère les organisations Docker de confiance."""
        if request.method == 'GET':
            return Response(DockerAllowedRegistriesSerializer(etat_registres_autorises()).data)

        if request.method == 'POST':
            ser = DockerAllowedRegistryMutationSerializer(data=request.data)
            ser.is_valid(raise_exception=True)
            try:
                prefix, etat = ajouter_registre_supplementaire(
                    ser.validated_data['registry'],
                    user=request.user,
                )
            except DockerModuleError as exc:
                return Response({'detail': exc.message}, status=exc.status_code)

            ActivityService.log_activity(
                entity_type='instance',
                entity_id=1,
                entity_name='Modules Docker',
                action='update',
                actor=request.user,
                description=f"Organisation / registre de modules autorisé : {prefix}",
                metadata={'registry': prefix},
                visibility='system',
            )
            return Response(DockerAllowedRegistriesSerializer(etat).data)

        cible = (
            request.query_params.get('registry')
            or (request.data.get('registry') if isinstance(request.data, dict) else '')
            or ''
        ).strip()
        if not cible:
            return Response(
                {'detail': _("Veuillez préciser l'organisation à retirer (paramètre « registry »).")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            prefix, etat = retirer_registre_supplementaire(cible, user=request.user)
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)

        ActivityService.log_activity(
            entity_type='instance',
            entity_id=1,
            entity_name='Modules Docker',
            action='update',
            actor=request.user,
            description=f"Organisation / registre de modules retiré : {prefix}",
            metadata={'registry': prefix},
            visibility='system',
        )
        return Response(DockerAllowedRegistriesSerializer(etat).data)

    @extend_schema(
        tags=['modules'],
        summary='Inspecter une image Docker (locale ou téléchargée depuis GHCR)',
        request=DockerInspectRequestSerializer,
        responses={200: DockerLocalImageSerializer, 400: ERREUR_SERIALIZER, 404: REPONSE_404},
    )
    @action(detail=False, methods=['post'], url_path='inspect-image')
    def inspect_image(self, request):
        """POST /api/modules/inspect-image/ — Lit les labels OCI d'une image (locale ou GHCR si pull=true)."""
        ser = DockerInspectRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            if ser.validated_data.get('pull'):
                meta = telecharger_image(ser.validated_data['image_ref'])
            else:
                meta = inspecter_image_locale(ser.validated_data['image_ref'])
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)
        return Response(DockerLocalImageSerializer(meta).data)

    @extend_schema(
        tags=['modules'],
        summary='Installer un module externe depuis une image Docker (locale ou GHCR)',
        request=DockerInstallModuleSerializer,
        responses={201: ModuleSerializer, 400: ERREUR_SERIALIZER, 403: REPONSE_403},
    )
    @action(detail=False, methods=['post'], url_path='install-docker')
    def install_docker(self, request):
        """POST /api/modules/install-docker/ — Enregistre et démarre un module Docker."""
        ser = DockerInstallModuleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        donnees = ser.validated_data

        # Télécharge depuis un registre distant (GHCR ou registre personnalisé soumis à liste blanche)
        # ou vérifie l'image locale avant toute écriture en base
        est_distant = donnees['image_source'] in (Module.IMAGE_SOURCE_GHCR, Module.IMAGE_SOURCE_URL)
        try:
            if est_distant:
                meta = telecharger_image(donnees['image_ref'])
            else:
                meta = inspecter_image_locale(donnees['image_ref'])
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)

        if est_distant and not donnees.get('code') and not meta.get('has_cicada_labels'):
            return Response(
                {'detail': _("Cette image ne déclare pas le label OCI obligatoire « org.cicada.module.code ».")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        image_ref_resolue = meta.get('image_ref') or donnees['image_ref']

        code = (donnees.get('code') or meta.get('code') or '').strip().lower()
        if not RE_CODE_MODULE.match(code):
            return Response(
                {'detail': _("Code technique de module invalide (« %(code)s »).") % {'code': code}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if Module.objects.filter(code=code).exists():
            msg_dup = _("Un module portant le code « %(code)s » existe déjà.") % {'code': code}
            return Response({'code': [msg_dup], 'detail': msg_dup}, status=status.HTTP_400_BAD_REQUEST)

        nom_resolu = (donnees.get('name') or meta.get('name') or code).strip()[:100]
        desc_fournie = donnees.get('description')
        desc_resolue = desc_fournie if desc_fournie is not None and desc_fournie != '' else meta.get('description', '')
        icone_resolue = donnees.get('icon') or meta.get('icon') or 'fi-rr-box'
        couleur_resolue = donnees.get('color') or meta.get('color') or 'primary'
        port_resolu = donnees.get('container_port') or meta.get('port') or 8080
        requires_access_resolu = (
            donnees['requires_access']
            if 'requires_access' in donnees
            else bool(meta.get('requires_access', False))
        )
        access_mode_resolu = donnees.get('access_mode') or meta.get('access_mode') or Module.ACCESS_MODE_MODULE
        version_resolue = donnees.get('module_version') or meta.get('version', '0.1.0')

        container_name = nom_conteneur_pour(code)
        prochain_ordre = (Module.objects.count() or 0) + 10

        with transaction.atomic():
            module = Module.objects.create(
                code=code,
                name=nom_resolu,
                description=desc_resolue,
                icon=icone_resolue,
                color=couleur_resolue,
                route=f'/modules/{code}',
                requires_access=requires_access_resolu,
                access_mode=access_mode_resolu,
                is_active=True,
                display_order=prochain_ordre,
                module_type=Module.MODULE_TYPE_DOCKER,
                image_source=donnees['image_source'],
                image_ref=image_ref_resolue,
                container_name=container_name,
                container_port=port_resolu,
                container_status=Module.CONTAINER_STATUS_INSTALLED,
                module_version=version_resolue,
                last_error='',
            )

        if donnees.get('auto_start', True):
            try:
                container_name, etat = demarrer_conteneur(
                    code=module.code,
                    image_ref=module.image_ref,
                    port=module.container_port,
                )
                module.container_name = container_name
                module.container_status = etat
                module.last_error = ''
                module.save(update_fields=['container_name', 'container_status', 'last_error', 'updated_at'])
            except DockerModuleError as exc:
                module.container_status = Module.CONTAINER_STATUS_ERROR
                module.last_error = exc.message
                module.save(update_fields=['container_status', 'last_error', 'updated_at'])

        ActivityService.log_activity(
            entity_type='instance',
            entity_id=module.id,
            entity_name=module.name,
            action='create',
            actor=request.user,
            description=f"Module Docker installé : {module.name} ({module.image_ref})",
            metadata={'module_code': module.code, 'image_ref': module.image_ref},
            visibility='system',
        )

        return Response(ModuleSerializer(module).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        tags=['modules'],
        summary='Démarrer le conteneur d\'un module Docker',
        request=None,
        responses={200: ModuleSerializer, 400: ERREUR_SERIALIZER, 403: REPONSE_403},
    )
    @action(detail=True, methods=['post'])
    def start(self, request, pk=None):
        """POST /api/modules/{id}/start/ — Démarre le conteneur du module."""
        module = self.get_object()
        if module.module_type != Module.MODULE_TYPE_DOCKER:
            return Response(
                {'detail': _("Ce module est intégré à CICADA et ne repose pas sur un conteneur Docker.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            container_name, etat = demarrer_conteneur(
                code=module.code,
                image_ref=module.image_ref,
                port=module.container_port,
            )
            module.container_name = container_name
            module.container_status = etat
            module.last_error = ''
            module.save(update_fields=['container_name', 'container_status', 'last_error', 'updated_at'])
        except DockerModuleError as exc:
            module.container_status = Module.CONTAINER_STATUS_ERROR
            module.last_error = exc.message
            module.save(update_fields=['container_status', 'last_error', 'updated_at'])
            return Response({'detail': exc.message}, status=exc.status_code)

        ActivityService.log_activity(
            entity_type='instance',
            entity_id=module.id,
            entity_name=module.name,
            action='activate',
            actor=request.user,
            description=f"Conteneur du module démarré : {module.name}",
            metadata={'module_code': module.code},
            visibility='system',
        )
        return Response(ModuleSerializer(module).data)

    @extend_schema(
        tags=['modules'],
        summary='Arrêter le conteneur d\'un module Docker',
        request=None,
        responses={200: ModuleSerializer, 400: ERREUR_SERIALIZER, 403: REPONSE_403},
    )
    @action(detail=True, methods=['post'])
    def stop(self, request, pk=None):
        """POST /api/modules/{id}/stop/ — Arrête le conteneur du module."""
        module = self.get_object()
        if module.module_type != Module.MODULE_TYPE_DOCKER:
            return Response(
                {'detail': _("Ce module est intégré à CICADA et ne repose pas sur un conteneur Docker.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            etat = arreter_conteneur(module.container_name)
            module.container_status = etat
            module.last_error = ''
            module.save(update_fields=['container_status', 'last_error', 'updated_at'])
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)

        ActivityService.log_activity(
            entity_type='instance',
            entity_id=module.id,
            entity_name=module.name,
            action='deactivate',
            actor=request.user,
            description=f"Conteneur du module arrêté : {module.name}",
            metadata={'module_code': module.code},
            visibility='system',
        )
        return Response(ModuleSerializer(module).data)

    @extend_schema(
        tags=['modules'],
        summary="Mettre à jour l'image et recréer le conteneur d'un module Docker (données conservées)",
        request=DockerUpdateModuleSerializer,
        responses={200: ModuleSerializer, 400: ERREUR_SERIALIZER, 403: REPONSE_403},
    )
    @action(detail=True, methods=['post'], url_path='update-docker')
    def update_docker(self, request, pk=None):
        """POST /api/modules/{id}/update-docker/ — Met à jour l'image et recrée le conteneur."""
        module = self.get_object()
        if module.module_type != Module.MODULE_TYPE_DOCKER:
            return Response(
                {'detail': _("Ce module est intégré à CICADA et ne repose pas sur un conteneur Docker.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ser = DockerUpdateModuleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        nouvelle_ref = (ser.validated_data.get('image_ref') or '').strip() or module.image_ref
        do_pull = bool(ser.validated_data.get('pull')) or (
            module.image_source in (Module.IMAGE_SOURCE_GHCR, Module.IMAGE_SOURCE_URL)
        )

        try:
            container_name, etat, meta = mettre_a_jour_conteneur(
                code=module.code,
                image_ref=nouvelle_ref,
                port=module.container_port,
                pull=do_pull,
            )
            module.image_ref = nouvelle_ref
            module.container_name = container_name
            module.container_port = int(meta.get('port') or module.container_port)
            module.container_status = etat
            if meta.get('version'):
                module.module_version = meta['version']
            module.last_error = ''
            module.save(update_fields=[
                'image_ref', 'container_name', 'container_port',
                'container_status', 'module_version', 'last_error', 'updated_at',
            ])
        except DockerModuleError as exc:
            module.container_status = Module.CONTAINER_STATUS_ERROR
            module.last_error = exc.message
            module.save(update_fields=['container_status', 'last_error', 'updated_at'])
            return Response({'detail': exc.message}, status=exc.status_code)

        ActivityService.log_activity(
            entity_type='instance',
            entity_id=module.id,
            entity_name=module.name,
            action='update',
            actor=request.user,
            description=f"Module Docker mis à jour : {module.name} ({module.image_ref})",
            metadata={'module_code': module.code, 'image_ref': module.image_ref, 'version': module.module_version},
            visibility='system',
        )
        return Response(ModuleSerializer(module).data)

    @extend_schema(
        tags=['modules'],
        summary='Désinstaller un module Docker (arrête et supprime son conteneur)',
        parameters=[
            OpenApiParameter(
                name='drop_database',
                type=OpenApiTypes.BOOL,
                location=OpenApiParameter.QUERY,
                required=False,
                description='Si true, supprime définitivement le schéma PostgreSQL mod_<code> et le rôle associé.',
            ),
        ],
        responses={204: OpenApiResponse(description='Module désinstallé'), 400: ERREUR_SERIALIZER},
    )
    @action(detail=True, methods=['delete'])
    def uninstall(self, request, pk=None):
        """DELETE /api/modules/{id}/uninstall/ — Supprime le conteneur puis le module (et sa BDD si demandé)."""
        module = self.get_object()
        if module.module_type != Module.MODULE_TYPE_DOCKER:
            return Response(
                {'detail': _("Impossible de désinstaller un module intégré à CICADA.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        drop_db = self._demande_suppression_bdd(request)
        try:
            supprimer_conteneur(module.container_name)
            if drop_db:
                supprimer_schema_module_pg(module.code)
            else:
                desactiver_role_module_pg(module.code)
        except DockerModuleError as exc:
            # Si Docker ou PostgreSQL échoue, on conserve l'entrée pour permettre de réessayer
            return Response({'detail': exc.message}, status=exc.status_code)

        nom = module.name
        code = module.code
        mod_id = module.id
        module.delete()

        detail_bdd = 'base PostgreSQL supprimée' if drop_db else 'base PostgreSQL conservée'
        ActivityService.log_activity(
            entity_type='instance',
            entity_id=mod_id,
            entity_name=nom,
            action='delete',
            actor=request.user,
            description=f"Module Docker désinstallé ({detail_bdd}) : {nom} ({code})",
            metadata={'module_code': code, 'drop_database': drop_db},
            visibility='system',
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        tags=['modules'],
        summary='Lire les journaux récents du conteneur d\'un module Docker',
        parameters=[
            OpenApiParameter('lines', OpenApiTypes.INT, OpenApiParameter.QUERY, required=False,
                             description='Nombre de lignes à retourner (1 à 500, défaut 80)'),
        ],
        responses={200: DockerLogsResponseSerializer, 400: ERREUR_SERIALIZER},
    )
    @action(detail=True, methods=['get'])
    def logs(self, request, pk=None):
        """GET /api/modules/{id}/logs/ — Retourne les derniers journaux du conteneur."""
        module = self.get_object()
        if module.module_type != Module.MODULE_TYPE_DOCKER:
            return Response(
                {'detail': _("Ce module ne repose pas sur un conteneur Docker.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        lignes = entier_borne(request.query_params, 'lines', defaut=80, mini=1, maxi=500)
        try:
            contenu = lire_journaux_conteneur(module.container_name, lignes=lignes)
        except DockerModuleError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)
        return Response(DockerLogsResponseSerializer({
            'container_name': module.container_name,
            'logs': contenu,
        }).data)

    @extend_schema(
        tags=['modules'],
        summary='Mesurer l\'empreinte disque (PostgreSQL + volume Docker) d\'un module',
        responses={200: DockerStorageUsageSerializer, 400: ERREUR_SERIALIZER, 403: REPONSE_403},
    )
    @action(detail=True, methods=['get'])
    def storage(self, request, pk=None):
        """GET /api/modules/{id}/storage/ — Mesure la taille du schéma PG et du volume Docker."""
        module = self.get_object()
        if module.module_type != Module.MODULE_TYPE_DOCKER:
            return Response(
                {'detail': _("Ce module ne repose pas sur un conteneur Docker.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        from django.core.cache import cache
        stats = mesurer_stockage_module(module.code)
        cache.set(
            f'cicada_mod_quota_exceeded:{module.code}',
            bool(stats['quota_exceeded']),
            timeout=4500,
        )
        return Response(DockerStorageUsageSerializer(stats).data)

    @extend_schema(
        tags=['modules'],
        summary='Consulter un module actif par son code (métadonnées et statut d\'accès)',
        parameters=[OpenApiParameter('code', OpenApiTypes.STR, OpenApiParameter.PATH)],
        responses={200: ModuleSerializer, 404: REPONSE_404},
    )
    @action(detail=False, methods=['get'], url_path=r'by-code/(?P<code>[^/.]+)')
    def by_code(self, request, code=None):
        """
        GET /api/modules/by-code/{code}/ — Retourne les métadonnées d'un module actif
        et le statut d'accès de l'utilisateur courant. L'ouverture de session proxy
        (`launch-session`) et le proxy inverse restent strictement réservés aux
        utilisateurs autorisés (`403`).
        """
        module = Module.objects.filter(code=code, is_active=True).first()
        if not module:
            return Response(
                {'detail': _("Module introuvable ou inactif.")},
                status=status.HTTP_404_NOT_FOUND,
            )
        access_info = self._build_module_access_status(request.user, module)
        can_open = utilisateur_a_acces_module(request.user, module)
        if can_open and module.module_type == Module.MODULE_TYPE_DOCKER:
            rafraichir_statut_docker(module, sauvegarder=True)
        data = ModuleSerializer(module).data
        data['has_access'] = can_open
        data['access_status'] = access_info
        return Response(data)

    @extend_schema(
        tags=['modules'],
        summary='Ouvrir une session proxy authentifiée pour afficher un module Docker',
        request=None,
        responses={200: ModuleLaunchSessionResponseSerializer, 403: REPONSE_403, 503: ERREUR_SERIALIZER},
    )
    @action(detail=True, methods=['post'], url_path='launch-session')
    def launch_session(self, request, pk=None):
        """POST /api/modules/{id}/launch-session/ — Pose le cookie HttpOnly du proxy inverse."""
        module = self.get_object()
        if module.module_type != Module.MODULE_TYPE_DOCKER:
            return Response(
                {'detail': _("Ce module n'est pas un module Docker.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not utilisateur_a_acces_module(request.user, module):
            return Response(
                {'detail': _("Vous n'avez pas accès à ce module.")},
                status=status.HTTP_403_FORBIDDEN,
            )
        etat = rafraichir_statut_docker(module, sauvegarder=True)
        if etat != Module.CONTAINER_STATUS_RUNNING:
            return Response(
                {'detail': _("Ce module est actuellement arrêté. Demandez à un administrateur de le démarrer.")},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        try:
            module_origin = resoudre_origine_modules(request, module_code=module.code)
        except ModuleOriginConfigError as exc:
            return Response({'detail': exc.message}, status=exc.status_code)

        from django.conf import settings as dj_settings
        chemin_proxy = f'/api/modules/proxy/{module.code}/'
        proxy_url = f'{module_origin}{chemin_proxy}' if module_origin else chemin_proxy
        bootstrap_url = f'{proxy_url}{BOOTSTRAP_SUBPATH}/' if module_origin else ''
        caller_origin = normaliser_origine(request.headers.get('Origin')) or normaliser_origine(
            getattr(dj_settings, 'SITE_URL', '')
        )
        bootstrap_ticket = (
            emettre_ticket_bootstrap_module(request.user.pk, module.code, host_origin=caller_origin)
            if module_origin
            else ''
        )

        reponse = Response(ModuleLaunchSessionResponseSerializer({
            'proxy_url': proxy_url,
            'module_code': module.code,
            'expires_in': DUREE_SESSION_MODULE_S,
            'module_origin': module_origin,
            'bootstrap_url': bootstrap_url,
            'bootstrap_ticket': bootstrap_ticket,
        }).data)
        if not module_origin:
            poser_cookie_session_module(reponse, request.user, module, host_origin=caller_origin)
        return reponse


# =============================================================================
# ErrorLog ViewSet
# =============================================================================

class ErrorLogFilter(filters.FilterSet):
    """Filtres pour les logs d'erreur."""

    level = filters.ChoiceFilter(choices=ErrorLog.LEVEL_CHOICES)
    acknowledged = filters.BooleanFilter()
    date_from = filters.DateTimeFilter(field_name='created_at', lookup_expr='gte')
    date_to = filters.DateTimeFilter(field_name='created_at', lookup_expr='lte')
    exception_type = filters.CharFilter(lookup_expr='icontains')
    search = filters.CharFilter(method='filter_search')

    class Meta:
        model = ErrorLog
        fields = ['level', 'acknowledged', 'exception_type']

    def filter_search(self, queryset, name, value):
        """Recherche dans le message et le correlation_id."""
        from django.db.models import Q
        return queryset.filter(
            Q(message__icontains=value) |
            Q(correlation_id__icontains=value) |
            Q(path__icontains=value)
        )


class ErrorLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet pour la consultation des logs d'erreur.

    Accessible uniquement aux super_admin.

    Endpoints:
    - GET /api/admin/error-logs/ - Liste paginee avec filtres
    - GET /api/admin/error-logs/{id}/ - Detail d'un log
    - POST /api/admin/error-logs/{id}/acknowledge/ - Acquitter un log
    - POST /api/admin/error-logs/acknowledge_all/ - Acquitter tous les logs visibles
    - GET /api/admin/error-logs/stats/ - Statistiques
    - GET /api/admin/error-logs/unacknowledged_count/ - Nombre de logs non acquittes
    """

    queryset = ErrorLog.objects.all()
    permission_classes = [IsSuperAdmin]
    filterset_class = ErrorLogFilter
    search_fields = ['message', 'correlation_id', 'path']
    ordering_fields = ['created_at', 'level', 'acknowledged']
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ErrorLogDetailSerializer
        return ErrorLogListSerializer

    def get_queryset(self):
        """Optimise les requetes avec select_related."""
        return ErrorLog.objects.select_related('user', 'acknowledged_by')

    @action(detail=True, methods=['post'])
    def acknowledge(self, request, pk=None):
        """
        POST /api/admin/error-logs/{id}/acknowledge/
        Acquitte un log d'erreur.
        """
        error_log = self.get_object()

        if error_log.acknowledged:
            return Response(
                {'detail': 'Ce log a deja ete acquitte.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        error_log.acknowledge(request.user)

        return Response({
            'id': error_log.id,
            'acknowledged': True,
            'acknowledged_by': request.user.id_role,
            'acknowledged_at': error_log.acknowledged_at.isoformat(),
        })

    @action(detail=False, methods=['post'])
    def acknowledge_all(self, request):
        """
        POST /api/admin/error-logs/acknowledge_all/
        Acquitte tous les logs non acquittes correspondant aux filtres actuels.
        """
        # Appliquer les filtres
        queryset = self.filter_queryset(self.get_queryset())
        queryset = queryset.filter(acknowledged=False)

        count = queryset.count()

        # Mise a jour en masse
        now = timezone.now()
        queryset.update(
            acknowledged=True,
            acknowledged_by=request.user,
            acknowledged_at=now
        )

        return Response({
            'acknowledged_count': count,
            'acknowledged_by': request.user.id_role,
            'acknowledged_at': now.isoformat(),
        })

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """
        GET /api/admin/error-logs/stats/
        Retourne des statistiques sur les logs d'erreur.
        """
        # Statistiques globales
        total = ErrorLog.objects.count()
        unacknowledged = ErrorLog.objects.filter(acknowledged=False).count()

        # Par niveau
        by_level = dict(
            ErrorLog.objects
            .values('level')
            .annotate(count=Count('id'))
            .values_list('level', 'count')
        )

        # Par jour (7 derniers jours)
        seven_days_ago = timezone.now() - timedelta(days=7)
        by_day = list(
            ErrorLog.objects
            .filter(created_at__gte=seven_days_ago)
            .annotate(date=TruncDate('created_at'))
            .values('date')
            .annotate(count=Count('id'))
            .order_by('date')
            .values('date', 'count')
        )

        # Convertir les dates en string
        for item in by_day:
            item['date'] = item['date'].isoformat()

        return Response({
            'total': total,
            'unacknowledged': unacknowledged,
            'by_level': by_level,
            'by_day': by_day,
        })

    @action(detail=False, methods=['get'])
    def unacknowledged_count(self, request):
        """
        GET /api/admin/error-logs/unacknowledged_count/
        Retourne le nombre de logs non acquittes (pour le badge).
        """
        count = ErrorLog.objects.filter(acknowledged=False).count()
        return Response({'count': count})


# =============================================================================
# ActivityLog ViewSet
# =============================================================================

class ActivityLogFilter(filters.FilterSet):
    """Filtres pour les logs d'activite."""

    entity_type = filters.ChoiceFilter(choices=ActivityLog.ENTITY_TYPES)
    action = filters.ChoiceFilter(choices=ActivityLog.ACTION_TYPES)
    visibility = filters.ChoiceFilter(choices=ActivityLog.VISIBILITY_LEVELS)
    site_id = filters.NumberFilter(field_name='related_site__id_site')
    plan_id = filters.NumberFilter(field_name='related_plan__id_pg')
    organisme_id = filters.NumberFilter(field_name='related_organisme__id_organisme')
    user_id = filters.NumberFilter(field_name='related_user__id_role')
    actor_id = filters.NumberFilter(field_name='actor__id_role')
    date_from = filters.DateTimeFilter(field_name='created_at', lookup_expr='gte')
    date_to = filters.DateTimeFilter(field_name='created_at', lookup_expr='lte')
    search = filters.CharFilter(method='filter_search')

    class Meta:
        model = ActivityLog
        fields = ['entity_type', 'action', 'visibility']

    def filter_search(self, queryset, name, value):
        """Recherche dans la description et le nom de l'entite."""
        return queryset.filter(
            Q(description__icontains=value) |
            Q(entity_name__icontains=value) |
            Q(actor_name__icontains=value)
        )


class ActivityLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet pour la consultation de l'historique d'activite.

    Filtrage automatique selon le role de l'utilisateur:
    - super_admin: Tout (y compris system et rgpd)
    - admin_og: Activite de son organisme (public + admin)
    - referent: Activite de ses sites/plans (public uniquement)
    - utilisateur: Ses notifications uniquement

    Endpoints:
    - GET /api/activity/ - Liste paginee avec filtres (filtree par role)
    - GET /api/activity/{id}/ - Detail d'une activite
    - GET /api/activity/my_sites/ - Activite sur mes sites
    - GET /api/activity/my_plans/ - Activite sur mes plans
    - GET /api/activity/stats/ - Statistiques
    - GET /api/activity/tabs_counts/ - Compteurs pour les onglets
    """

    queryset = ActivityLog.objects.all()
    permission_classes = [IsAuthenticated]
    filterset_class = ActivityLogFilter
    ordering_fields = ['created_at', 'entity_type', 'action']
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ActivityLogDetailSerializer
        return ActivityLogListSerializer

    def get_queryset(self):
        """
        Filtre les activites selon le role de l'utilisateur.
        """
        user = self.request.user
        queryset = ActivityLog.objects.select_related(
            'actor', 'related_site', 'related_plan', 'related_organisme', 'related_user'
        )

        # Super admin voit tout
        if user.is_super_admin():
            return queryset

        # Journaux système et RGPD : super admin seulement (les routes dédiées
        # le disaient déjà ; la liste filtrée les rendait au RP).
        queryset = queryset.exclude(visibility='system').exclude(action__startswith='rgpd')

        # Rédacteur principal : tout le reste
        if user.is_redacteur_principal():
            return queryset

        # Admin organisme : public et admin, **dans son organisme** (ses sites,
        # leurs plans, ses comptes). « Public » ne veut pas dire « toute
        # l'instance » : noms de personnes, validations et brouillons des
        # autres organismes n'en font pas partie.
        if user.is_admin_organisme() and user.id_organisme:
            from apps.plans.access import accessible_plan_ids
            org = user.id_organisme
            sites_org = CorOgSite.objects.filter(uuid_og=org).values('id_site_id')
            perimetre = (
                Q(related_organisme=org)
                | Q(related_site_id__in=sites_org)
                | Q(related_plan_id__in=accessible_plan_ids(user))
                | Q(related_user__id_organisme=org)
                | Q(related_user=user)
                | Q(actor=user)
            )
            return queryset.filter(visibility__in=('public', 'admin')).filter(perimetre)

        # Utilisateur standard : seulement les activites publiques liees a ses sites/plans
        user_site_ids = CorRoleSite.objects.filter(
            id_role=user
        ).values_list('id_site_id', flat=True)

        user_plan_ids = user.plans_referents.values_list('id_pg', flat=True)

        return queryset.filter(
            visibility='public'
        ).filter(
            Q(related_site_id__in=user_site_ids) |
            Q(related_plan_id__in=user_plan_ids) |
            Q(related_user=user) |
            Q(actor=user)
        )

    @action(detail=False, methods=['get'])
    def my_sites(self, request):
        """
        GET /api/activity/my_sites/
        Activite sur les sites de l'utilisateur.
        """
        user = request.user

        # Recuperer les sites de l'utilisateur
        if user.is_super_admin() or user.is_redacteur_principal():
            queryset = self.get_queryset().filter(entity_type='site')
        elif user.is_admin_organisme() and user.id_organisme:
            # Sites de l'organisme
            org_site_ids = CorOgSite.objects.filter(
                uuid_og=user.id_organisme
            ).values_list('id_site_id', flat=True)
            queryset = self.get_queryset().filter(
                entity_type='site',
                related_site_id__in=org_site_ids
            )
        else:
            user_site_ids = CorRoleSite.objects.filter(
                id_role=user
            ).values_list('id_site_id', flat=True)
            queryset = self.get_queryset().filter(
                entity_type='site',
                related_site_id__in=user_site_ids
            )

        # Appliquer les filtres
        queryset = self.filter_queryset(queryset)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def my_plans(self, request):
        """
        GET /api/activity/my_plans/
        Activite sur les plans de l'utilisateur.
        """
        user = request.user

        if user.is_super_admin() or user.is_redacteur_principal():
            queryset = self.get_queryset().filter(entity_type='plan')
        elif user.is_admin_organisme() and user.id_organisme:
            # Plans lies aux sites de l'organisme
            org_site_ids = CorOgSite.objects.filter(
                uuid_og=user.id_organisme
            ).values_list('id_site_id', flat=True)
            from apps.plans.models import CorSitePg
            org_plan_ids = CorSitePg.objects.filter(
                site_id__in=org_site_ids
            ).values_list('plan_de_gestion_id', flat=True)
            queryset = self.get_queryset().filter(
                entity_type='plan',
                related_plan_id__in=org_plan_ids
            )
        else:
            user_plan_ids = user.plans_referents.values_list('id_pg', flat=True)
            queryset = self.get_queryset().filter(
                entity_type='plan',
                related_plan_id__in=user_plan_ids
            )

        queryset = self.filter_queryset(queryset)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def my_rights(self, request):
        """
        GET /api/activity/my_rights/
        Activites ou l'utilisateur est le sujet (ses droits ont change).
        """
        user = request.user

        rights_actions = [
            'add_member', 'remove_member', 'add_referent', 'remove_referent',
            'activate', 'deactivate', 'access_granted', 'access_revoked',
            'validation_approved', 'validation_rejected',
        ]

        queryset = ActivityLog.objects.filter(
            related_user=user,
            action__in=rights_actions
        ).select_related(
            'actor', 'related_site', 'related_plan', 'related_organisme'
        ).order_by('-created_at')

        queryset = self.filter_queryset(queryset)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        return Response(self.get_serializer(queryset, many=True).data)

    @action(detail=False, methods=['get'])
    def rgpd(self, request):
        """
        GET /api/activity/rgpd/
        Activite RGPD (super_admin only).
        """
        if not request.user.is_super_admin():
            return Response(
                {'detail': 'Acces reserve aux super administrateurs.'},
                status=status.HTTP_403_FORBIDDEN
            )

        queryset = ActivityLog.objects.filter(
            action__in=['rgpd_request', 'rgpd_cancelled', 'rgpd_anonymized']
        ).select_related('actor', 'related_user')

        queryset = self.filter_queryset(queryset)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def system(self, request):
        """
        GET /api/activity/system/
        Activite systeme (super_admin only).
        """
        if not request.user.is_super_admin():
            return Response(
                {'detail': 'Acces reserve aux super administrateurs.'},
                status=status.HTTP_403_FORBIDDEN
            )

        queryset = ActivityLog.objects.filter(
            visibility='system'
        ).select_related('actor', 'related_site', 'related_plan', 'related_organisme')

        queryset = self.filter_queryset(queryset)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def validations(self, request):
        """
        GET /api/activity/validations/
        Activite liee aux validations (admin_og+).
        """
        user = request.user
        if not user.is_admin_organisme():
            return Response(
                {'detail': 'Acces reserve aux administrateurs.'},
                status=status.HTTP_403_FORBIDDEN
            )

        queryset = self.get_queryset().filter(
            entity_type='validation'
        )

        queryset = self.filter_queryset(queryset)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """
        GET /api/activity/stats/
        Statistiques sur l'activite visible par l'utilisateur.
        """
        queryset = self.get_queryset()

        # Par type d'entite
        by_type = dict(
            queryset
            .values('entity_type')
            .annotate(count=Count('id'))
            .values_list('entity_type', 'count')
        )

        # Par action
        by_action = dict(
            queryset
            .values('action')
            .annotate(count=Count('id'))
            .values_list('action', 'count')
        )

        # Par jour (30 derniers jours)
        thirty_days_ago = timezone.now() - timedelta(days=30)
        by_day = list(
            queryset
            .filter(created_at__gte=thirty_days_ago)
            .annotate(date=TruncDate('created_at'))
            .values('date')
            .annotate(count=Count('id'))
            .order_by('date')
            .values('date', 'count')
        )

        for item in by_day:
            item['date'] = item['date'].isoformat()

        return Response({
            'total': queryset.count(),
            'by_type': by_type,
            'by_action': by_action,
            'by_day': by_day,
        })

    @action(detail=False, methods=['get'])
    def tabs_counts(self, request):
        """
        GET /api/activity/tabs_counts/
        Compteurs pour les onglets de la page activite.
        """
        user = request.user
        base_queryset = self.get_queryset()

        # Compteur general
        all_count = base_queryset.count()

        # Sites
        if user.is_super_admin() or user.is_redacteur_principal():
            sites_count = base_queryset.filter(entity_type='site').count()
            plans_count = base_queryset.filter(entity_type='plan').count()
        elif user.is_admin_organisme() and user.id_organisme:
            org_site_ids = CorOgSite.objects.filter(
                uuid_og=user.id_organisme
            ).values_list('id_site_id', flat=True)
            sites_count = base_queryset.filter(
                entity_type='site',
                related_site_id__in=org_site_ids
            ).count()
            from apps.plans.models import CorSitePg
            org_plan_ids = CorSitePg.objects.filter(
                site_id__in=org_site_ids
            ).values_list('plan_de_gestion_id', flat=True)
            plans_count = base_queryset.filter(
                entity_type='plan',
                related_plan_id__in=org_plan_ids
            ).count()
        else:
            user_site_ids = CorRoleSite.objects.filter(
                id_role=user
            ).values_list('id_site_id', flat=True)
            sites_count = base_queryset.filter(
                entity_type='site',
                related_site_id__in=user_site_ids
            ).count()
            user_plan_ids = user.plans_referents.values_list('id_pg', flat=True)
            plans_count = base_queryset.filter(
                entity_type='plan',
                related_plan_id__in=user_plan_ids
            ).count()

        # Notifications (non lues)
        notifications_count = Notification.objects.filter(
            recipient=user,
            read=False
        ).count()

        # Mes droits (activites concernant les droits de l'utilisateur)
        rights_actions = [
            'add_member', 'remove_member', 'add_referent', 'remove_referent',
            'activate', 'deactivate', 'access_granted', 'access_revoked',
            'validation_approved', 'validation_rejected',
        ]
        my_rights_count = ActivityLog.objects.filter(
            related_user=user,
            action__in=rights_actions
        ).count()

        result = {
            'all': all_count,
            'my_sites': sites_count,
            'my_plans': plans_count,
            'my_rights': my_rights_count,
            'notifications': notifications_count,
        }

        # Validations (admin_og+)
        if user.is_admin_organisme():
            validations_count = base_queryset.filter(entity_type='validation').count()
            result['validations'] = validations_count

        # System et RGPD (super_admin)
        if user.is_super_admin():
            system_count = ActivityLog.objects.filter(visibility='system').count()
            rgpd_count = ActivityLog.objects.filter(
                action__in=['rgpd_request', 'rgpd_cancelled', 'rgpd_anonymized']
            ).count()
            result['system'] = system_count
            result['rgpd'] = rgpd_count

        return Response(result)


def _orphans_has_global_access(user):
    """Acces global (tous organismes) aux orphelins : super_admin ou redacteur principal."""
    return user.is_super_admin() or user.is_redacteur_principal()


def _orphaned_sites_queryset(user):
    """
    Sites actifs sans aucun utilisateur associe.
    Scope : acces global -> tous ; admin_og -> sites de son organisme.
    """
    from apps.users.models import Site, CorRoleSite, CorOgSite

    sites_with_users = CorRoleSite.objects.values_list('id_site', flat=True)
    qs = (
        Site.objects.filter(active=True)
        .exclude(id_site__in=sites_with_users)
        .order_by('nom_site')
    )

    if _orphans_has_global_access(user):
        return qs

    # admin_og : restreint a son organisme
    if user.id_organisme_id:
        site_ids = CorOgSite.objects.filter(
            uuid_og=user.id_organisme
        ).values_list('id_site', flat=True)
        return qs.filter(id_site__in=site_ids)

    return qs.none()


def _orphaned_plans_queryset(user):
    """
    Plans de gestion sans aucun site associe.
    Un plan orphelin n'ayant plus de site n'est rattachable a aucun organisme :
    reserve a l'acces global (super_admin / redacteur principal).
    """
    from apps.plans.models import PlanGestion, CorSitePg

    if not _orphans_has_global_access(user):
        return PlanGestion.objects.none()

    # Sur CorSitePg, la FK vers le plan est `plan_de_gestion` (col. plan_de_gestion_id).
    plans_with_sites = CorSitePg.objects.values_list('plan_de_gestion', flat=True)
    return (
        PlanGestion.objects.exclude(id_pg__in=plans_with_sites)
        .order_by('nom')
    )


ORPHANS_RESPONSE = inline_serializer(
    name='AdminOrphans',
    fields={
        'sites': drf_serializers.ListField(child=inline_serializer(
            name='AdminOrphanSite',
            fields={
                'id_site': drf_serializers.IntegerField(),
                'nom_site': drf_serializers.CharField(),
                'slug': drf_serializers.CharField(),
                'organismes': drf_serializers.ListField(child=drf_serializers.CharField(),
                                                        help_text='Noms des organismes gestionnaires'),
            },
        )),
        'plans': drf_serializers.ListField(child=inline_serializer(
            name='AdminOrphanPlan',
            fields={
                'id_pg': drf_serializers.IntegerField(),
                'nom': drf_serializers.CharField(),
                'slug': drf_serializers.CharField(),
            },
        )),
        'sites_count': drf_serializers.IntegerField(),
        'plans_count': drf_serializers.IntegerField(),
    },
)


@extend_schema_view(
    get=extend_schema(
        tags=['admin'],
        summary='Sites sans utilisateur et plans sans site',
        description="Admin organisme et plus. Super admin / rédacteur principal : tous les sites et plans "
                    "orphelins ; admin organisme : les sites orphelins de son organisme uniquement "
                    "(`plans` vide).",
        responses={200: ORPHANS_RESPONSE, 403: REPONSE_403},
    ),
)
class AdminOrphansView(APIView):
    """
    Sites et plans orphelins (etat persistant, consultable a la demande).

    Remplace l'ancien audit hebdomadaire par email : l'etat orphelin n'est pas un
    evenement recurrent mais un etat que les admins consultent quand ils le souhaitent.

    GET /api/admin/orphans/ ->
        {
          "sites": [{ "id_site", "nom_site", "slug", "organismes": [...] }],
          "plans": [{ "id_pg", "nom", "slug" }],
          "sites_count": int,
          "plans_count": int
        }

    Scope par role :
    - super_admin / redacteur principal : tous les sites + tous les plans orphelins
    - admin_og : sites orphelins de son organisme uniquement (pas de plans orphelins)
    """
    permission_classes = [IsAdminOrganisme]

    def get(self, request):
        from apps.users.models import CorOgSite

        user = request.user

        sites = list(_orphaned_sites_queryset(user))
        plans = list(_orphaned_plans_queryset(user))

        # Organismes gestionnaires par site (pour affichage)
        site_ids = [s.id_site for s in sites]
        orgs_by_site = {}
        if site_ids:
            for cor in CorOgSite.objects.filter(
                id_site__in=site_ids
            ).select_related('uuid_og'):
                orgs_by_site.setdefault(cor.id_site_id, []).append(
                    cor.uuid_og.nom_organisme
                )

        sites_data = [
            {
                'id_site': s.id_site,
                'nom_site': s.nom_site,
                'slug': s.slug,
                'organismes': orgs_by_site.get(s.id_site, []),
            }
            for s in sites
        ]
        plans_data = [
            {
                'id_pg': p.id_pg,
                'nom': p.nom,
                'slug': p.slug,
            }
            for p in plans
        ]

        return Response({
            'sites': sites_data,
            'plans': plans_data,
            'sites_count': len(sites_data),
            'plans_count': len(plans_data),
        })


@extend_schema_view(
    get=extend_schema(
        tags=['admin'],
        summary='Compteurs des orphelins',
        description='Version légère pour le badge de navigation (admin organisme et plus).',
        responses={
            200: inline_serializer(
                name='AdminOrphansCounts',
                fields={
                    'sites_count': drf_serializers.IntegerField(),
                    'plans_count': drf_serializers.IntegerField(),
                    'total': drf_serializers.IntegerField(),
                },
            ),
            403: REPONSE_403,
        },
    ),
)
class AdminOrphansCountsView(APIView):
    """
    Compteurs legers des orphelins (pour le badge de navigation admin).

    GET /api/admin/orphans/counts/ -> { "sites_count", "plans_count", "total" }
    """
    permission_classes = [IsAdminOrganisme]

    def get(self, request):
        user = request.user
        sites_count = _orphaned_sites_queryset(user).count()
        plans_count = _orphaned_plans_queryset(user).count()
        return Response({
            'sites_count': sites_count,
            'plans_count': plans_count,
            'total': sites_count + plans_count,
        })


# =============================================================================
# Logs applicatifs (#456) — consultation par le super_admin
# =============================================================================

# Fichiers de logs autorisés à la consultation (cf. config LOGGING).
_ALLOWED_LOG_FILES = {'django.log', 'error.log', 'audit.log'}
_MAX_LOG_LINES = 1000


def _resolve_log_file(filename):
    """Résout un nom de fichier de log de façon sûre (anti-traversée de chemin).

    N'autorise que les fichiers connus (et leurs variantes de rotation
    `name.log.N`), situés directement dans LOG_DIR.
    Retourne le chemin absolu ou None si invalide/inexistant.
    """
    import os
    from django.conf import settings
    if not filename or '/' in filename or '\\' in filename or filename.startswith('.'):
        return None
    base = filename.split('.log')[0] + '.log'
    if base not in _ALLOWED_LOG_FILES:
        return None
    log_dir = os.path.realpath(settings.LOG_DIR)
    path = os.path.realpath(os.path.join(log_dir, filename))
    # Le chemin résolu doit rester dans LOG_DIR et le fichier doit exister.
    if os.path.commonpath([log_dir, path]) != log_dir or not os.path.isfile(path):
        return None
    return path


@extend_schema_view(
    get=extend_schema(
        tags=['admin'],
        summary='Consulter les logs applicatifs',
        description=(
            "Super admin uniquement. Sans `file` : liste des fichiers disponibles (django.log, error.log, "
            "audit.log et leurs rotations `.N`). Avec `file` : les N dernières lignes, filtrables par niveau. "
            "Avec `file` et `download=1` : le fichier brut en pièce jointe."
        ),
        parameters=[
            OpenApiParameter('file', OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
                             description='Nom du fichier (ex. `error.log`, `django.log.1`)'),
            OpenApiParameter('lines', OpenApiTypes.INT, OpenApiParameter.QUERY, required=False,
                             description='Nombre de lignes renvoyées (défaut 300, max 1000)'),
            OpenApiParameter('level', OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
                             description='Ne garde que les lignes contenant ce niveau (ERROR, WARNING…)'),
            OpenApiParameter('download', OpenApiTypes.BOOL, OpenApiParameter.QUERY, required=False,
                             description='1 = télécharger le fichier brut'),
        ],
        responses={
            200: OpenApiResponse(
                response={
                    'oneOf': [
                        {
                            'type': 'object', 'title': 'Liste des fichiers',
                            'properties': {
                                'log_dir': {'type': 'string'},
                                'files': {'type': 'array', 'items': {
                                    'type': 'object',
                                    'properties': {'name': {'type': 'string'}, 'size': {'type': 'integer'}},
                                }},
                            },
                        },
                        {
                            'type': 'object', 'title': 'Dernières lignes',
                            'properties': {
                                'file': {'type': 'string'},
                                'lines': {'type': 'array', 'items': {'type': 'string'}},
                                'returned': {'type': 'integer'},
                                'total': {'type': 'integer', 'description': 'Lignes après filtre de niveau'},
                                'truncated': {'type': 'boolean'},
                            },
                        },
                        {'type': 'string', 'format': 'binary', 'title': 'Fichier brut (download=1)'},
                    ],
                },
                description='Liste des fichiers, dernières lignes, ou fichier brut selon les paramètres',
            ),
            403: REPONSE_403,
            404: OpenApiResponse(response=ERREUR_SERIALIZER, description='Fichier introuvable ou non autorisé'),
            500: OpenApiResponse(response=ERREUR_SERIALIZER, description='Fichier illisible'),
        },
    ),
)
class AdminLogsView(APIView):
    """
    Consultation des fichiers de logs applicatifs (super_admin uniquement).

    - GET /api/admin/logs/                         → liste des fichiers disponibles
    - GET /api/admin/logs/?file=error.log&lines=300&level=ERROR
                                                   → N dernières lignes (filtre niveau optionnel)
    - GET /api/admin/logs/?file=error.log&download=1 → téléchargement du fichier
    """

    permission_classes = [IsSuperAdmin]

    def get(self, request):
        import os
        from django.conf import settings
        from django.http import FileResponse

        filename = request.query_params.get('file')

        # Sans `file` : lister les fichiers de logs disponibles.
        if not filename:
            log_dir = settings.LOG_DIR
            files = []
            try:
                for name in sorted(os.listdir(log_dir)):
                    base = name.split('.log')[0] + '.log'
                    if base in _ALLOWED_LOG_FILES and os.path.isfile(os.path.join(log_dir, name)):
                        size = os.path.getsize(os.path.join(log_dir, name))
                        files.append({'name': name, 'size': size})
            except FileNotFoundError:
                pass
            return Response({'log_dir': log_dir, 'files': files})

        path = _resolve_log_file(filename)
        if not path:
            return Response({'error': 'Fichier de log introuvable ou non autorisé.'},
                            status=status.HTTP_404_NOT_FOUND)

        # Téléchargement du fichier brut.
        if request.query_params.get('download') in ('1', 'true', 'yes'):
            return FileResponse(open(path, 'rb'), as_attachment=True, filename=os.path.basename(path))

        # Lecture des N dernières lignes (+ filtre par niveau optionnel).
        try:
            lines_param = int(request.query_params.get('lines', 300))
        except (TypeError, ValueError):
            lines_param = 300
        n = max(1, min(lines_param, _MAX_LOG_LINES))

        level = (request.query_params.get('level') or '').strip().upper()
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                all_lines = f.read().splitlines()
        except OSError:
            return Response({'error': "Impossible de lire le fichier de log."},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        if level:
            all_lines = [ln for ln in all_lines if level in ln.upper()]

        tail = all_lines[-n:]
        return Response({
            'file': os.path.basename(path),
            'lines': tail,
            'returned': len(tail),
            'total': len(all_lines),
            'truncated': len(all_lines) > len(tail),
        })
