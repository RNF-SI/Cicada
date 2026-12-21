"""
Views pour les notifications et validations.
"""
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from drf_spectacular.utils import (
    extend_schema, extend_schema_view, inline_serializer, OpenApiParameter, OpenApiResponse,
)
from drf_spectacular.types import OpenApiTypes
from rest_framework import serializers as drf_serializers

from config.spectacular import ERREUR_SERIALIZER

logger = logging.getLogger(__name__)

from apps.users.permissions import IsSuperAdmin, IsAdminOrganisme, IsReferent

from .models import Notification, ValidationRequest, PendingUser
from .serializers import (
    NotificationSerializer,
    NotificationListSerializer,
    ValidationRequestSerializer,
    ValidationRequestListSerializer,
    ValidationApproveSerializer,
    ValidationRejectSerializer,
    PublicRegistrationSerializer,
    SiteAccessRequestSerializer,
    PlanAccessRequestSerializer,
    AdminDeactivationRequestSerializer,
    AdminPromotionRequestSerializer,
    AdminDemotionRequestSerializer,
    ModuleAccessRequestSerializer,
    GrantModuleAccessSerializer,
)
from .services import NotificationService, ValidationService


class NotificationViewSet(viewsets.ModelViewSet):
    """
    ViewSet pour la gestion des notifications.

    Endpoints:
    - GET /api/notifications/ - Liste des notifications de l'utilisateur
    - GET /api/notifications/{id}/ - Detail d'une notification
    - DELETE /api/notifications/{id}/ - Supprimer une notification
    - GET /api/notifications/unread/ - Notifications non lues
    - GET /api/notifications/count/ - Compteur non lues
    - POST /api/notifications/{id}/mark_read/ - Marquer comme lue
    - POST /api/notifications/mark_all_read/ - Tout marquer comme lu
    - GET /api/notifications/poll/ - Endpoint de polling
    """

    # Pour le schéma OpenAPI (type du paramètre {id}) ; le vrai périmètre est get_queryset().
    queryset = Notification.objects.none()
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'delete', 'post']

    def create(self, request, *args, **kwargs):
        """Les notifications sont créées par l'application, jamais par l'API
        (le POST ne sert qu'aux actions ``mark_read`` / ``mark_all_read``)."""
        from rest_framework.exceptions import MethodNotAllowed, APIException
        raise MethodNotAllowed('POST')

    def get_serializer_class(self):
        if self.action == 'list':
            return NotificationListSerializer
        return NotificationSerializer

    def get_queryset(self):
        """Retourne uniquement les notifications de l'utilisateur connecte."""
        return Notification.objects.filter(
            recipient=self.request.user
        ).select_related(
            'related_user',
            'related_site',
            'related_plan',
            'related_organisme',
            'related_validation'
        )

    @action(detail=False, methods=['get'])
    def unread(self, request):
        """Liste des notifications non lues."""
        queryset = self.get_queryset().filter(read=False)
        serializer = NotificationListSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def count(self, request):
        """Compteur de notifications non lues."""
        count = self.get_queryset().filter(read=False).count()
        return Response({'unread_count': count})

    @action(detail=True, methods=['post'])
    def mark_read(self, request, pk=None):
        """Marque une notification comme lue."""
        notification = self.get_object()
        notification.mark_as_read()
        # Retourner le compteur reel pour synchronisation frontend
        unread_count = self.get_queryset().filter(read=False).count()
        return Response({'status': 'ok', 'unread_count': unread_count})

    @action(detail=False, methods=['post'])
    def mark_all_read(self, request):
        """Marque toutes les notifications comme lues."""
        updated_count = self.get_queryset().filter(read=False).update(
            read=True,
            read_at=timezone.now()
        )
        # Retourner le compteur reel apres mise a jour (devrait etre 0)
        unread_count = self.get_queryset().filter(read=False).count()
        return Response({
            'status': 'ok',
            'updated_count': updated_count,
            'unread_count': unread_count
        })

    @action(detail=False, methods=['get'])
    def poll(self, request):
        """
        Endpoint de polling pour les mises a jour.
        Utiliser ?since=<timestamp> pour detecter les nouvelles notifications.
        Retourne toujours les 10 dernieres notifications (non filtrees par since).
        """
        since_param = request.query_params.get('since')
        base_queryset = self.get_queryset()

        # Calculer has_updates base sur since
        has_updates = True
        if since_param:
            try:
                since = timezone.datetime.fromisoformat(since_param)
                has_updates = base_queryset.filter(created_at__gt=since).exists()
            except ValueError:
                pass

        unread_count = base_queryset.filter(read=False).count()

        # Compteur de validations en attente
        pending_validations = 0
        if request.user.is_referent():
            pending_validations = ValidationService.get_pending_requests_for_user(
                request.user
            ).count()

        # Toujours retourner les 10 dernieres notifications (pas filtrees par since)
        notifications = NotificationListSerializer(
            base_queryset[:10],
            many=True
        ).data

        return Response({
            'notifications': notifications,
            'unread_count': unread_count,
            'pending_validations': pending_validations,
            'has_updates': has_updates,
            'timestamp': timezone.now().isoformat(),
        })


class ValidationRequestViewSet(viewsets.ModelViewSet):
    """
    ViewSet pour la gestion des demandes de validation.

    Endpoints:
    - GET /api/validations/ - Liste des demandes
    - GET /api/validations/{id}/ - Detail d'une demande
    - GET /api/validations/pending_count/ - Compteur en attente
    - GET /api/validations/my_requests/ - Mes demandes
    - POST /api/validations/{id}/approve/ - Approuver
    - POST /api/validations/{id}/reject/ - Rejeter
    - POST /api/validations/{id}/cancel/ - Annuler
    """

    # Pour le schéma OpenAPI (type du paramètre {id}) ; le vrai périmètre est get_queryset().
    queryset = ValidationRequest.objects.none()
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post']

    def create(self, request, *args, **kwargs):
        """Une demande se crée par sa route dédiée (``request_plan_access``…),
        qui en vérifie le sens ; une demande « nue » créée ici était vide mais
        approuvable."""
        from rest_framework.exceptions import MethodNotAllowed, APIException
        raise MethodNotAllowed('POST')

    def get_serializer_class(self):
        if self.action == 'list':
            return ValidationRequestListSerializer
        if self.action == 'approve':
            return ValidationApproveSerializer
        if self.action == 'reject':
            return ValidationRejectSerializer
        return ValidationRequestSerializer

    def get_queryset(self):
        """Filtre les demandes selon le role de l'utilisateur."""
        user = self.request.user

        # Debug logging
        logger.debug(f"[VALIDATIONS] get_queryset for user: {user.email} (role_level={user.role_level}, is_super_admin={user.is_super_admin()})")

        # Utiliser la nouvelle methode qui retourne toutes les demandes visibles
        # (en attente + traitees par l'utilisateur + liees a son organisme)
        queryset = ValidationService.get_all_requests_for_user(user)

        # Ajouter les demandes faites par l'utilisateur lui-meme
        user_requests = ValidationRequest.objects.filter(requester=user)
        combined_ids = set(queryset.values_list('id', flat=True)) | set(user_requests.values_list('id', flat=True))

        logger.debug(f"[VALIDATIONS] Returning {len(combined_ids)} requests for user {user.email}")

        return ValidationRequest.objects.filter(id__in=combined_ids).select_related(
            'requester',
            'target_site',
            'target_plan',
            'target_user',
            'requested_organisme',
            'validator'
        ).order_by('-created_at')

    def get_permissions(self):
        """Permissions selon l'action."""
        if self.action in ['approve', 'reject']:
            return [IsReferent()]
        return [IsAuthenticated()]

    def list(self, request, *args, **kwargs):
        """Liste avec filtres."""
        queryset = self.get_queryset()

        # Filtre par statut
        status_filter = request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)

        # Filtre par type
        type_filter = request.query_params.get('request_type')
        if type_filter:
            queryset = queryset.filter(request_type=type_filter)

        # Pagination
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def pending_count(self, request):
        """Compteur de demandes en attente pour l'utilisateur."""
        count = ValidationService.get_pending_requests_for_user(
            request.user
        ).count()
        return Response({'pending_count': count})

    @action(detail=False, methods=['get'])
    def my_requests(self, request):
        """Liste des demandes faites par l'utilisateur."""
        queryset = ValidationRequest.objects.filter(
            requester=request.user
        ).order_by('-created_at')

        serializer = ValidationRequestListSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def validators(self, request, pk=None):
        """Liste des validateurs (nom + rôle) pouvant traiter cette demande.

        Permet au demandeur de savoir à qui sa demande a été transmise.
        Le demandeur lui-même est exclu de la liste.
        """
        validation_request = self.get_object()
        validator_set = ValidationService.get_validators_for_request(validation_request)
        is_self_validator = any(
            v.id_role == request.user.id_role for v in validator_set
        )
        return Response({
            'validators': ValidationService.serialize_validators(
                validator_set, exclude=validation_request.requester
            ),
            'is_self_validator': is_self_validator,
        })

    @action(detail=False, methods=['get'])
    def types(self, request):
        """
        Retourne la liste des types de demandes et des statuts disponibles.

        Permet au frontend de rester synchronisé avec le backend sans hardcoder les valeurs.

        Response:
            {
                "request_types": [
                    {"value": "user_registration", "label": "Inscription utilisateur"},
                    ...
                ],
                "statuses": [
                    {"value": "pending", "label": "En attente"},
                    ...
                ]
            }
        """
        request_types = [
            {'value': value, 'label': str(label)}
            for value, label in ValidationRequest.REQUEST_TYPES
        ]
        statuses = [
            {'value': value, 'label': str(label)}
            for value, label in ValidationRequest.STATUS_CHOICES
        ]
        return Response({
            'request_types': request_types,
            'statuses': statuses
        })

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        """Approuve une demande de validation."""
        # Utiliser une transaction avec select_for_update pour eviter les race conditions
        try:
            with transaction.atomic():
                # Verrouiller la ligne pour eviter les approbations concurrentes
                validation_request = ValidationRequest.objects.select_for_update().get(pk=pk)

                # Verifier que l'utilisateur peut valider
                if not validation_request.can_be_validated_by(request.user):
                    return Response(
                        {'error': 'Vous n\'avez pas les droits pour valider cette demande.'},
                        status=status.HTTP_403_FORBIDDEN
                    )

                # Verifier que la demande est en attente (apres le verrou)
                if not validation_request.is_pending():
                    # Retourner un message plus informatif
                    validator_name = ""
                    if validation_request.validator:
                        v = validation_request.validator
                        validator_name = f"{v.prenom_role or ''} {v.nom_role or ''}".strip() or v.email
                    return Response(
                        {'error': f'Cette demande a déjà été traitée par {validator_name}.'},
                        status=status.HTTP_409_CONFLICT
                    )

                # Bloquer site_access si site_org_link en attente
                if validation_request.request_type == 'site_access':
                    pending_org_link = ValidationRequest.objects.filter(
                        requester=validation_request.requester,
                        target_site=validation_request.target_site,
                        request_type='site_org_link',
                        status='pending'
                    ).exists()
                    if pending_org_link:
                        return Response(
                            {'error': "Une demande de lien organisme-site est en attente pour ce site. "
                                      "Veuillez l'approuver en premier."},
                            status=status.HTTP_409_CONFLICT
                        )

                serializer = ValidationApproveSerializer(data=request.data)
                serializer.is_valid(raise_exception=True)
                comment = serializer.validated_data.get('comment')
                approve_as_referent = serializer.validated_data.get('approve_as_referent')
                organisme_id_override = serializer.validated_data.get('organisme_id_override')

                # Traiter selon le type
                if validation_request.request_type == 'user_registration':
                    organisme_override = None
                    if organisme_id_override:
                        from apps.users.models import BibOrganismes
                        try:
                            organisme_override = BibOrganismes.objects.get(
                                id_organisme=organisme_id_override
                            )
                        except BibOrganismes.DoesNotExist:
                            return Response(
                                {'error': "Organisme d'override introuvable."},
                                status=status.HTTP_400_BAD_REQUEST
                            )
                    ValidationService.approve_registration(
                        validation_request,
                        request.user,
                        comment,
                        organisme_override=organisme_override,
                    )
                elif validation_request.request_type == 'site_access':
                    ValidationService.approve_site_access(
                        validation_request,
                        request.user,
                        comment,
                        override_referent=approve_as_referent
                    )
                elif validation_request.request_type == 'plan_access':
                    # « Référent du plan » = droit d'écrire dans ce plan : seul
                    # qui l'a déjà peut l'accorder (un référent de site valide
                    # l'accès en lecture, pas en saisie).
                    from apps.plans.access import user_can_write_plan
                    en_saisie = (approve_as_referent if approve_as_referent is not None
                                 else validation_request.request_as_referent)
                    if en_saisie and not user_can_write_plan(request.user, validation_request.target_plan):
                        return Response(
                            {'error': "Seuls les référents de ce plan et ses gestionnaires peuvent "
                                      "accorder l'accès en saisie. Vous pouvez approuver l'accès en lecture."},
                            status=status.HTTP_403_FORBIDDEN
                        )
                    ValidationService.approve_plan_access(
                        validation_request,
                        request.user,
                        comment,
                        override_referent=approve_as_referent
                    )
                elif validation_request.request_type == 'site_org_link':
                    ValidationService.approve_site_org_link(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'site_org_unlink':
                    ValidationService.approve_site_org_unlink(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'referent_validation':
                    ValidationService.approve_referent_validation(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'invite_org_to_site':
                    ValidationService.approve_invite_org_to_site(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'invite_user_to_site':
                    ValidationService.approve_invite_user_to_site(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'site_creation':
                    ValidationService.approve_site_creation(
                        validation_request,
                        request.user,
                        comment,
                        override_referent=approve_as_referent
                    )
                elif validation_request.request_type == 'plan_site_link':
                    ValidationService.approve_plan_site_link(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'admin_deactivation':
                    ValidationService.approve_admin_deactivation(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'admin_promotion':
                    ValidationService.approve_admin_promotion(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'admin_demotion':
                    ValidationService.approve_admin_demotion(
                        validation_request,
                        request.user,
                        comment
                    )
                elif validation_request.request_type == 'organisme_creation':
                    ValidationService.approve_organisme_creation(
                        validation_request,
                        request.user,
                        comment
                    )
                else:
                    # Approbation generique
                    validation_request.approve(request.user, comment)
                    NotificationService.notify_validation_result(validation_request, approved=True)

        except ValidationRequest.DoesNotExist:
            return Response(
                {'error': 'Demande de validation non trouvee.'},
                status=status.HTTP_404_NOT_FOUND
            )
        except APIException:
            # #837 — erreurs de saisie (commentaire manquant…) : format DRF.
            raise
        except (ValueError, DjangoValidationError) as e:
            # Refus métier explicite des services de validation.
            return Response(
                {'error': str(e.message if hasattr(e, 'message') else e)},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception:
            # #837 — une erreur de code n'est pas un refus : journalisée avec
            # sa trace, puis 500 (gestionnaire global, avec correlation_id).
            logger.exception("Traitement de la demande de validation %s en échec", pk)
            raise

        return Response({
            'status': 'approved',
            'message': 'La demande a été approuvée.'
        })

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        """Rejette une demande de validation."""
        # Utiliser une transaction avec select_for_update pour eviter les race conditions
        try:
            with transaction.atomic():
                # Verrouiller la ligne pour eviter les traitements concurrents
                validation_request = ValidationRequest.objects.select_for_update().get(pk=pk)

                # Verifier que l'utilisateur peut valider
                if not validation_request.can_be_validated_by(request.user):
                    return Response(
                        {'error': 'Vous n\'avez pas les droits pour rejeter cette demande.'},
                        status=status.HTTP_403_FORBIDDEN
                    )

                # Verifier que la demande est en attente (apres le verrou)
                if not validation_request.is_pending():
                    # Retourner un message plus informatif
                    validator_name = ""
                    if validation_request.validator:
                        v = validation_request.validator
                        validator_name = f"{v.prenom_role or ''} {v.nom_role or ''}".strip() or v.email
                    return Response(
                        {'error': f'Cette demande a déjà été traitée par {validator_name}.'},
                        status=status.HTTP_409_CONFLICT
                    )

                serializer = ValidationRejectSerializer(data=request.data)
                serializer.is_valid(raise_exception=True)
                comment = serializer.validated_data['comment']

                ValidationService.reject_request(validation_request, request.user, comment)

        except ValidationRequest.DoesNotExist:
            return Response(
                {'error': 'Demande de validation non trouvee.'},
                status=status.HTTP_404_NOT_FOUND
            )
        except APIException:
            # #837 — erreurs de saisie (commentaire manquant…) : format DRF.
            raise
        except (ValueError, DjangoValidationError) as e:
            # Refus métier explicite des services de validation.
            return Response(
                {'error': str(e.message if hasattr(e, 'message') else e)},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception:
            # #837 — une erreur de code n'est pas un refus : journalisée avec
            # sa trace, puis 500 (gestionnaire global, avec correlation_id).
            logger.exception("Traitement de la demande de validation %s en échec", pk)
            raise

        return Response({
            'status': 'rejected',
            'message': 'La demande a été rejetée.'
        })

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Annule une demande (par le demandeur)."""
        validation_request = self.get_object()

        # Verifier que c'est le demandeur
        if validation_request.requester != request.user:
            return Response(
                {'error': 'Vous ne pouvez annuler que vos propres demandes.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # #838 — même verrou qu'`approve` / `reject` : relue sous verrou, une
        # demande approuvée entre-temps n'est pas marquée « annulée » (et, pour
        # une création de site, le site tout juste validé n'est pas supprimé).
        with transaction.atomic():
            validation_request = ValidationRequest.objects.select_for_update().get(pk=validation_request.pk)
            return self._annuler(validation_request)

    def _annuler(self, validation_request):
        # Verifier que la demande est en attente
        if not validation_request.is_pending():
            return Response(
                {'error': 'Cette demande a déjà été traitée.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # #467 — Annuler une création de site supprime le site orphelin.
        # Le site a été créé inactif en attendant la validation ; s'il n'a
        # jamais été validé (toujours inactif), on le supprime pour ne pas
        # laisser un site orphelin en base. La demande de validation est
        # supprimée en cascade (target_site → on_delete=CASCADE).
        site = validation_request.target_site
        if (
            validation_request.request_type == 'site_creation'
            and site is not None
            and not site.active
        ):
            with transaction.atomic():
                validation_request.cancel()
                site.delete()
            return Response({
                'status': 'cancelled',
                'message': 'La création du site a été annulée et le site a été supprimé.'
            })

        validation_request.cancel()

        return Response({
            'status': 'cancelled',
            'message': 'La demande a ete annulee.'
        })

    @action(detail=False, methods=['post'])
    def request_plan_access(self, request):
        """
        POST /api/validations/request_plan_access/
        Demande l'acces a un plan de gestion.
        """
        serializer = PlanAccessRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        plan_id = request.data.get('plan_id')
        justification = serializer.validated_data.get('justification', '')

        # Verifier que plan_id est fourni
        if not plan_id:
            return Response(
                {'error': 'L\'identifiant du plan est requis.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        from apps.plans.models import PlanGestion

        # Recuperer le plan
        try:
            plan = PlanGestion.objects.get(id_pg=plan_id)
        except PlanGestion.DoesNotExist:
            return Response(
                {'error': 'Plan de gestion introuvable.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # #657 — Un gestionnaire (super admin, redacteur principal, admin d'un
        # organisme du plan) a deja la main sur ce plan : la demande d'acces
        # n'aurait aucun destinataire, et l'acces est deja acquis.
        from apps.plans.access import user_manages_plan
        if user_manages_plan(request.user, plan):
            return Response(
                {'error': "Vous gérez déjà ce plan de gestion : aucune demande d'accès n'est nécessaire."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verifier que l'utilisateur n'est pas deja referent
        if plan.referents.filter(id_role=request.user.id_role).exists():
            return Response(
                {'error': 'Vous avez déjà accès à ce plan de gestion.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verifier que l'utilisateur n'est pas deja membre direct (CorRolePlan).
        # #711 — Un membre en consultation peut demander a devenir referent :
        # c'est l'objet de la banniere « Vous n'etes pas referent » du plan.
        from apps.plans.models import CorRolePlan
        request_as_referent = str(
            request.data.get('request_as_referent', False)
        ).lower() in ('true', '1')
        membership = CorRolePlan.objects.filter(
            id_role=request.user, plan_de_gestion=plan
        ).first()
        if membership and (membership.referent or not request_as_referent):
            return Response(
                {'error': 'Vous avez déjà accès à ce plan de gestion.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verifier qu'une demande n'existe pas deja
        existing = ValidationRequest.objects.filter(
            requester=request.user,
            request_type='plan_access',
            target_plan=plan,
            status='pending'
        ).exists()

        if existing:
            return Response(
                {'error': "Une demande d'accès à ce plan est déjà en attente."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Creer la demande
        validation_request = ValidationRequest.objects.create(
            request_type='plan_access',
            status='pending',
            requester=request.user,
            target_plan=plan,
            justification=justification,
            request_as_referent=request_as_referent,
        )

        # Notifier les validateurs (referents du plan + admin_og des sites)
        NotificationService.notify_validators(validation_request)

        return Response({
            'id': validation_request.id,
            'message': 'Votre demande d\'acces au plan de gestion a ete soumise.',
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def request_plan_site_link(self, request):
        """
        POST /api/validations/request_plan_site_link/
        Demande a lier un site a un plan de gestion.
        """
        serializer = PlanAccessRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        plan_id = request.data.get('plan_id')
        site_id = request.data.get('site_id')
        justification = serializer.validated_data.get('justification', '')

        if not plan_id or not site_id:
            return Response(
                {'error': 'plan_id et site_id sont requis.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        from apps.plans.models import PlanGestion, CorSitePg
        from apps.users.models import Site

        try:
            plan = PlanGestion.objects.get(id_pg=plan_id)
        except PlanGestion.DoesNotExist:
            return Response(
                {'error': 'Plan de gestion introuvable.'},
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            site = Site.objects.get(id_site=site_id)
        except Site.DoesNotExist:
            return Response(
                {'error': 'Site introuvable.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # #961 — un site archivé ne se rattache plus à un plan
        if site.est_archive:
            return Response(
                {'error': "Ce site est archivé : il ne se rattache plus à un plan de gestion.",
                 'code': 'site_archive'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verifier que le site n'est pas deja lie
        if CorSitePg.objects.filter(plan_de_gestion=plan, site=site).exists():
            return Response(
                {'error': 'Ce site est deja lie a ce plan.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verifier qu'une demande n'existe pas deja
        existing = ValidationRequest.objects.filter(
            request_type='plan_site_link',
            target_plan=plan,
            target_site=site,
            status='pending'
        ).exists()
        if existing:
            return Response(
                {'error': 'Une demande de lien est deja en attente pour ce site.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verifier que l'utilisateur a un lien avec le plan ou le site
        user = request.user
        from apps.plans.models import CorRolePlan
        from apps.users.models import CorRoleSite
        is_plan_referent = plan.referents.filter(pk=user.pk).exists()
        is_plan_member = CorRolePlan.objects.filter(id_role=user, plan_de_gestion=plan).exists()
        is_site_referent = user.can_manage_site(site)
        is_site_member = CorRoleSite.objects.filter(id_role=user, id_site=site).exists()

        if not (user.is_admin_organisme() or is_plan_referent or is_plan_member or is_site_referent or is_site_member):
            return Response(
                {'error': "Vous n'avez pas les droits pour effectuer cette action."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Cas particulier conserve : referent du plan ET du site -> auto-approve
        # (le ValidationService.try_auto_approve ne couvre pas ce cas car ce n'est
        # pas un role privilegie au sens strict mais une combinaison de referents)
        is_referent_referent = is_plan_referent and is_site_referent

        # Creer la demande de validation (status pending par defaut)
        validation_request = ValidationRequest.objects.create(
            request_type='plan_site_link',
            status='pending',
            requester=request.user,
            target_plan=plan,
            target_site=site,
            justification=justification,
        )

        # Auto-approbation si le demandeur a les droits (super_admin, RP, admin_og dans scope)
        # OU s'il est referent du plan et du site
        auto_approved = ValidationService.try_auto_approve(validation_request, user)
        if not auto_approved and is_referent_referent:
            ValidationService.approve_plan_site_link(validation_request, user)
            auto_approved = True

        if not auto_approved:
            NotificationService.notify_validators(validation_request)

        return Response({
            'id': validation_request.id,
            'message': (
                'Site lie au plan avec succes.' if auto_approved
                else 'Votre demande de lien plan-site a ete soumise et est en attente de validation.'
            ),
            'auto_approved': auto_approved,
            # Backward compat : champ "direct" conservé
            'direct': auto_approved,
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def request_admin_deactivation(self, request):
        """
        POST /api/validations/request_admin_deactivation/
        Demande la desactivation d'un admin_og par un autre admin_og.
        Seuls les super_admin peuvent valider cette demande.
        """
        serializer = AdminDeactivationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        target_user_id = request.data.get('target_user_id')
        justification = serializer.validated_data['justification']

        # Verifier que target_user_id est fourni
        if not target_user_id:
            return Response(
                {'error': 'L\'identifiant de l\'utilisateur cible est requis.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        from apps.users.models import Role

        # Recuperer l'utilisateur cible
        try:
            target_user = Role.objects.get(id_role=target_user_id)
        except Role.DoesNotExist:
            return Response(
                {'error': 'Utilisateur cible introuvable.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Verifier que le demandeur est admin_og ou super_admin
        if not (request.user.is_super_admin() or request.user.role_level == 'admin_og'):
            return Response(
                {'error': 'Seuls les administrateurs peuvent demander la désactivation d\'un autre administrateur.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # Verifier que la cible est admin_og
        if target_user.role_level != 'admin_og':
            return Response(
                {'error': 'Seule la désactivation d\'un admin_og peut être demandée via ce processus.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Pour admin_og, verifier que la cible est du meme organisme
        if request.user.role_level == 'admin_og':
            if target_user.id_organisme != request.user.id_organisme:
                return Response(
                    {'error': 'Vous ne pouvez demander la désactivation que d\'un administrateur de votre organisme.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        # Verifier qu'une demande n'existe pas deja
        existing = ValidationRequest.objects.filter(
            request_type='admin_deactivation',
            target_user=target_user,
            status='pending'
        ).exists()

        if existing:
            return Response(
                {'error': 'Une demande de désactivation pour cet administrateur est déjà en attente.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Creer la demande
        validation_request = ValidationRequest.objects.create(
            request_type='admin_deactivation',
            status='pending',
            requester=request.user,
            target_user=target_user,
            requested_organisme=target_user.id_organisme,
            justification=justification,
        )

        # Notifier les super_admins
        NotificationService.notify_validators(validation_request)

        return Response({
            'id': validation_request.id,
            'message': 'Votre demande de désactivation a été soumise aux super administrateurs.',
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def request_admin_promotion(self, request):
        """
        POST /api/validations/request_admin_promotion/
        Demande la promotion d'un utilisateur en admin_og.
        Seuls les super_admin peuvent valider cette demande.
        """
        serializer = AdminPromotionRequestSerializer(
            data=request.data,
            context={'is_super_admin': request.user.is_super_admin()},
        )
        serializer.is_valid(raise_exception=True)

        target_user_id = request.data.get('target_user_id')
        justification = serializer.validated_data.get('justification', '')

        if not target_user_id:
            return Response(
                {'error': 'L\'identifiant de l\'utilisateur cible est requis.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        from apps.users.models import Role

        try:
            target_user = Role.objects.get(id_role=target_user_id)
        except Role.DoesNotExist:
            return Response(
                {'error': 'Utilisateur cible introuvable.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Verifier que le demandeur est admin_og ou super_admin
        if not (request.user.is_super_admin() or request.user.role_level == 'admin_og'):
            return Response(
                {'error': 'Seuls les administrateurs peuvent demander la promotion d\'un utilisateur.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # Verifier que la cible est un utilisateur simple (pas deja admin)
        if target_user.role_level != 'utilisateur':
            return Response(
                {'error': 'Seul un utilisateur simple peut etre promu admin_og.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Pour admin_og, verifier que la cible est du meme organisme
        if request.user.role_level == 'admin_og':
            if target_user.id_organisme != request.user.id_organisme:
                return Response(
                    {'error': 'Vous ne pouvez promouvoir que des utilisateurs de votre organisme.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        # Verifier qu'une demande n'existe pas deja
        existing = ValidationRequest.objects.filter(
            request_type='admin_promotion',
            target_user=target_user,
            status='pending'
        ).exists()

        if existing:
            return Response(
                {'error': 'Une demande de promotion pour cet utilisateur est deja en attente.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # #655 — Un super admin est le validateur final de ce type de demande :
        # il promeut directement, sans passer par une demande qu'il approuverait
        # lui-meme. La trace reste une ValidationRequest deja approuvee.
        if request.user.is_super_admin():
            validation_request = ValidationService.apply_admin_role_change(
                target_user, request.user, promote=True, comment=justification
            )
            return Response({
                'id': validation_request.id,
                'applied': True,
                'message': f'{target_user} est maintenant administrateur d\'organisme.',
            }, status=status.HTTP_201_CREATED)

        # Creer la demande
        validation_request = ValidationRequest.objects.create(
            request_type='admin_promotion',
            status='pending',
            requester=request.user,
            target_user=target_user,
            requested_organisme=target_user.id_organisme,
            justification=justification,
        )

        # Notifier les super_admins
        NotificationService.notify_validators(validation_request)

        return Response({
            'id': validation_request.id,
            'applied': False,
            'message': 'Votre demande de promotion a ete soumise aux super administrateurs.',
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def request_admin_demotion(self, request):
        """
        POST /api/validations/request_admin_demotion/
        Demande la retrogradation d'un admin_og en utilisateur simple.
        Seuls les super_admin peuvent valider cette demande.
        """
        serializer = AdminDemotionRequestSerializer(
            data=request.data,
            context={'is_super_admin': request.user.is_super_admin()},
        )
        serializer.is_valid(raise_exception=True)

        target_user_id = request.data.get('target_user_id')
        justification = serializer.validated_data.get('justification', '')

        if not target_user_id:
            return Response(
                {'error': 'L\'identifiant de l\'utilisateur cible est requis.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        from apps.users.models import Role

        try:
            target_user = Role.objects.get(id_role=target_user_id)
        except Role.DoesNotExist:
            return Response(
                {'error': 'Utilisateur cible introuvable.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Verifier que le demandeur est admin_og ou super_admin
        if not (request.user.is_super_admin() or request.user.role_level == 'admin_og'):
            return Response(
                {'error': 'Seuls les administrateurs peuvent demander la retrogradation d\'un admin_og.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # Verifier que la cible est admin_og
        if target_user.role_level != 'admin_og':
            return Response(
                {'error': 'Seule la retrogradation d\'un admin_og peut etre demandee.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Pour admin_og, verifier que la cible est du meme organisme
        if request.user.role_level == 'admin_og':
            if target_user.id_organisme != request.user.id_organisme:
                return Response(
                    {'error': 'Vous ne pouvez demander la retrogradation que d\'un administrateur de votre organisme.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        # Verifier qu'une demande n'existe pas deja
        existing = ValidationRequest.objects.filter(
            request_type='admin_demotion',
            target_user=target_user,
            status='pending'
        ).exists()

        if existing:
            return Response(
                {'error': 'Une demande de retrogradation pour cet administrateur est deja en attente.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # #655 — Symetrique de la promotion : un super admin retrograde directement.
        if request.user.is_super_admin():
            validation_request = ValidationService.apply_admin_role_change(
                target_user, request.user, promote=False, comment=justification
            )
            return Response({
                'id': validation_request.id,
                'applied': True,
                'message': f'{target_user} n\'est plus administrateur d\'organisme.',
            }, status=status.HTTP_201_CREATED)

        # Creer la demande
        validation_request = ValidationRequest.objects.create(
            request_type='admin_demotion',
            status='pending',
            requester=request.user,
            target_user=target_user,
            requested_organisme=target_user.id_organisme,
            justification=justification,
        )

        # Notifier les super_admins
        NotificationService.notify_validators(validation_request)

        return Response({
            'id': validation_request.id,
            'applied': False,
            'message': 'Votre demande de retrogradation a ete soumise aux super administrateurs.',
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def request_module_access(self, request):
        """
        POST /api/validations/request_module_access/
        Demande l'acces a un module (ou a une ressource certifiee d'un module Docker).
        """
        serializer = ModuleAccessRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        module_code = serializer.validated_data['module_code']
        justification = serializer.validated_data.get('justification', '')
        resource_id = (serializer.validated_data.get('resource_id') or '').strip() or None
        resource_label = (serializer.validated_data.get('resource_label') or '').strip()

        from apps.core.models import Module
        from apps.core.views_modules_docker import (
            MAX_PENDING_MODULE_RESOURCE_REQUESTS,
            ModuleResourceVerificationError,
            verifier_ressource_module,
        )

        module = Module.objects.get(code=module_code, is_active=True)

        if module.module_type == Module.MODULE_TYPE_DOCKER and module.access_mode == Module.ACCESS_MODE_RESOURCE:
            if not resource_id:
                return Response(
                    {
                        'error': (
                            "Pour un module externe en mode granulaire, vous devez demander l'accès "
                            "à une ressource précise depuis l'interface du module."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            pending_count = ValidationRequest.objects.filter(
                requester=request.user,
                request_type='module_access',
                target_module=module_code,
                status='pending',
            ).count()
            if pending_count >= MAX_PENDING_MODULE_RESOURCE_REQUESTS:
                return Response(
                    {
                        'error': (
                            f"Vous avez atteint le nombre maximal de demandes en attente "
                            f"({MAX_PENDING_MODULE_RESOURCE_REQUESTS}) pour ce module."
                        )
                    },
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )

            try:
                certified = verifier_ressource_module(module, resource_id, request.user)
            except ModuleResourceVerificationError as exc:
                return Response({'error': exc.message}, status=exc.status_code)

            resource_id = certified['resource_id']
            resource_label = certified['label']
        elif resource_id is not None:
            return Response(
                {
                    'error': (
                        "Ce module fonctionne en contrôle d'accès global : demandez l'accès au module "
                        "sans identifiant de ressource."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Verifier qu'une demande n'existe pas deja pour ce module / cette ressource
        existing = ValidationRequest.objects.filter(
            requester=request.user,
            request_type='module_access',
            target_module=module_code,
            target_resource=resource_id,
            status='pending'
        ).exists()

        if existing:
            return Response(
                {'error': 'Une demande pour ce module est deja en attente.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verifier que l'utilisateur n'a pas deja acces (global au module ou sur cette ressource)
        already_approved_qs = ValidationRequest.objects.filter(
            requester=request.user,
            request_type='module_access',
            target_module=module_code,
            status='approved'
        )
        if resource_id is not None:
            already_approved = already_approved_qs.filter(
                Q(target_resource__isnull=True) | Q(target_resource=resource_id)
            ).exists()
        else:
            already_approved = already_approved_qs.filter(target_resource__isnull=True).exists()

        if already_approved:
            return Response(
                {'error': 'Vous avez deja acces a ce module.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        requested_data = {'resource_label': resource_label} if resource_label else {}

        # Creer la demande
        validation_request = ValidationRequest.objects.create(
            request_type='module_access',
            status='pending',
            requester=request.user,
            target_module=module_code,
            target_resource=resource_id,
            requested_data=requested_data,
            justification=justification,
        )

        # Notifier les super_admins
        NotificationService.notify_validators(validation_request)

        return Response({
            'id': validation_request.id,
            'message': 'Votre demande d\'acces au module a ete soumise.',
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def grant_module_access(self, request):
        """
        POST /api/validations/grant_module_access/
        Octroie l'acces a un module directement (super_admin uniquement).
        """
        # Verifier que c'est un super_admin
        if not request.user.is_super_admin():
            return Response(
                {'error': 'Seul un super administrateur peut octroyer des acces.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = GrantModuleAccessSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_id = serializer.validated_data['user_id']
        module_code = serializer.validated_data['module_code']

        from apps.users.models import Role
        target_user = Role.objects.get(id_role=user_id)

        # Verifier que l'utilisateur n'a pas deja acces
        already_approved = ValidationRequest.objects.filter(
            requester=target_user,
            request_type='module_access',
            target_module=module_code,
            status='approved'
        ).exists()

        if already_approved:
            return Response(
                {'error': 'Cet utilisateur a deja acces a ce module.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Annuler toute demande en attente pour ce module/utilisateur
        ValidationRequest.objects.filter(
            requester=target_user,
            request_type='module_access',
            target_module=module_code,
            status='pending'
        ).update(status='cancelled')

        # Creer une demande directement approuvee
        validation_request = ValidationRequest.objects.create(
            request_type='module_access',
            status='approved',
            requester=target_user,
            target_module=module_code,
            justification='Acces octroye par administrateur',
            validator=request.user,
            validated_at=timezone.now(),
        )

        # Notifier l'utilisateur
        NotificationService.create_notification(
            recipient=target_user,
            notification_type='validation_approved',
            title='Acces module accorde',
            message=f'Vous avez obtenu l\'acces au module {module_code}.',
            related_validation=validation_request,
        )

        return Response({
            'status': 'granted',
            'message': f'Acces au module {module_code} octroye.',
        })

    @action(detail=False, methods=['post'])
    def revoke_module_access(self, request):
        """
        POST /api/validations/revoke_module_access/
        Revoque l'acces a un module (super_admin uniquement).
        """
        # Verifier que c'est un super_admin
        if not request.user.is_super_admin():
            return Response(
                {'error': 'Seul un super administrateur peut revoquer des acces.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = GrantModuleAccessSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_id = serializer.validated_data['user_id']
        module_code = serializer.validated_data['module_code']
        raw_resource_id = (request.data.get('resource_id') or '').strip()
        resource_id = None
        if raw_resource_id:
            from apps.core.views_modules_docker import (
                ModuleResourceVerificationError,
                valider_format_resource_id,
            )
            try:
                resource_id = valider_format_resource_id(raw_resource_id)
            except ModuleResourceVerificationError as exc:
                return Response({'error': exc.message}, status=exc.status_code)

        from apps.users.models import Role
        target_user = Role.objects.get(id_role=user_id)

        # Trouver et rejeter la demande approuvee (globale ou pour une ressource precise)
        approved_requests = ValidationRequest.objects.filter(
            requester=target_user,
            request_type='module_access',
            target_module=module_code,
            status='approved'
        )
        if resource_id is not None:
            approved_requests = approved_requests.filter(target_resource=resource_id)

        if not approved_requests.exists():
            return Response(
                {'error': 'Cet utilisateur n\'a pas acces a ce module.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Mettre a jour le statut en "rejected" pour indiquer la revocation
        approved_requests.update(
            status='rejected',
            validator=request.user,
            validation_comment='Acces revoque par administrateur',
            validated_at=timezone.now()
        )

        # Invalider le micro-cache /api/modules/bridge/access/ (.update() ne déclenche pas post_save)
        from apps.core.views_modules_docker import invalider_cache_bridge_access
        invalider_cache_bridge_access(target_user.pk, module_code)

        # Notifier l'utilisateur
        NotificationService.create_notification(
            recipient=target_user,
            notification_type='validation_rejected',
            title='Acces module revoque',
            message=f'Votre acces au module {module_code} a ete revoque.',
        )

        return Response({
            'status': 'revoked',
            'message': f'Acces au module {module_code} revoque.',
        })

    @action(detail=False, methods=['get'])
    def my_module_access(self, request):
        """
        GET /api/validations/my_module_access/
        Retourne la liste des modules auxquels l'utilisateur a acces.
        """
        approved_modules = ValidationRequest.objects.filter(
            requester=request.user,
            request_type='module_access',
            status='approved'
        ).values_list('target_module', flat=True)

        return Response({
            'modules': list(approved_modules)
        })


class PublicRegistrationView:
    """
    Vue pour l'inscription publique.
    Cette vue est separee car elle n'est pas dans un ViewSet standard.
    Elle sera ajoutee aux URLs de l'app authentication.
    """

    @staticmethod
    def register(request):
        """
        POST /api/auth/register/
        Inscription publique d'un nouvel utilisateur.
        """
        from rest_framework.decorators import api_view, permission_classes
        from rest_framework.permissions import AllowAny

        serializer = PublicRegistrationSerializer(
            data=request.data,
            context={
                'ip_address': request.META.get('REMOTE_ADDR'),
                'user_agent': request.META.get('HTTP_USER_AGENT', '')[:500],
            }
        )
        serializer.is_valid(raise_exception=True)
        pending_user = serializer.save()

        return Response({
            'message': 'Votre demande d\'inscription a ete soumise. '
                      'Vous recevrez un email lorsqu\'elle sera validee.',
            'validation_request_id': pending_user.validation_request.id,
        }, status=status.HTTP_201_CREATED)


# Vue fonction pour l'inscription publique
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from apps.authentication.throttles import AuthRateThrottle
from apps.authentication.providers import InscriptionLocaleOuverte, ConnexionLocaleActive


@extend_schema(
    tags=['auth'],
    summary='Inscription publique',
    description=(
        "Crée une demande d'inscription (`PendingUser`) soumise à validation par un administrateur. "
        "Sans authentification ; refusée (403) si l'instance n'utilise pas les comptes CICADA locaux "
        "(connexion GeoNature, #689). Limitée en fréquence."
    ),
    auth=[],
    request=PublicRegistrationSerializer,
    responses={
        201: inline_serializer(
            name='InscriptionSoumise',
            fields={
                'message': drf_serializers.CharField(),
                'validation_request_id': drf_serializers.IntegerField(),
            },
        ),
        400: OpenApiResponse(description='Données invalides (email déjà utilisé, mot de passe faible…)'),
        403: OpenApiResponse(description="Inscription locale désactivée sur cette instance, ou confiée à une plateforme externe (#724 : la réponse porte `inscription_url_externe`)"),
        429: OpenApiResponse(description='Trop de tentatives'),
    },
)
@api_view(['POST'])
@permission_classes([ConnexionLocaleActive, InscriptionLocaleOuverte])
@throttle_classes([AuthRateThrottle])
def public_registration_view(request):
    """Endpoint d'inscription publique."""
    serializer = PublicRegistrationSerializer(
        data=request.data,
        context={
            'ip_address': request.META.get('REMOTE_ADDR'),
            'user_agent': request.META.get('HTTP_USER_AGENT', '')[:500],
        }
    )
    serializer.is_valid(raise_exception=True)
    pending_user = serializer.save()

    return Response({
        'message': 'Votre demande d\'inscription a ete soumise. '
                  'Vous recevrez un email lorsqu\'elle sera validee.',
        'validation_request_id': pending_user.validation_request.id,
    }, status=status.HTTP_201_CREATED)


@extend_schema(
    tags=['auth'],
    summary="Statut d'une demande d'inscription",
    description="Sans authentification. `pending` : demande en attente ; `registered` : le compte existe "
                "déjà ; `not_found` : aucune demande pour cet email.",
    auth=[],
    parameters=[OpenApiParameter('email', OpenApiTypes.STR, OpenApiParameter.QUERY, required=True)],
    responses={
        200: inline_serializer(
            name='StatutInscription',
            fields={
                'status': drf_serializers.ChoiceField(choices=['unknown']),
                'message': drf_serializers.CharField(),
            },
        ),
        400: OpenApiResponse(response=ERREUR_SERIALIZER, description='Email manquant'),
    },
)
@api_view(['GET'])
@permission_classes([AllowAny])
# Sans connexion, elle dit si une adresse a un compte : même limite que la
# connexion, pour qu'elle ne serve pas à dresser la liste des comptes.
@throttle_classes([AuthRateThrottle])
def check_registration_status_view(request):
    """
    GET /api/auth/registration-status/?email=xxx
    Verifie le statut d'une inscription en attente.
    """
    email = request.query_params.get('email')
    if not email:
        return Response(
            {'error': 'Email requis'},
            status=status.HTTP_400_BAD_REQUEST
        )

    # Même réponse quelle que soit l'adresse : cette route publique disait
    # sinon à n'importe qui si une adresse avait un compte ou une demande en
    # cours. L'état d'une demande se donne par courriel (validation, refus).
    return Response({
        'status': 'unknown',
        'message': "Si une demande existe pour cette adresse, vous recevrez un courriel "
                   "dès qu'elle aura été traitée.",
    })
