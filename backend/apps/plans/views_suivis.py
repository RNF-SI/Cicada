"""
Vues API REST pour les Suivis/Inventaires (standalone).
"""
from django.db.models import Q

from django.http import HttpResponse
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter

from .models_operations import SuiviInventaire
from .models import PlanGestion
from apps.users.permissions import IsReferent
from apps.users.pagination import UsersPagination
from .permissions import CanModifyOnlyDraftPlan, PeutEcrireLePlan
from .access import scope_by_plan
from .exploration import LectureExplorationMixin
from .serializers_suivis import (
    SuiviInventaireListSerializer,
    SuiviInventaireDetailSerializer,
    SuiviInventaireCreateSerializer,
)
from .filters_suivis import SuiviInventaireFilter


class SuiviInventaireViewSet(LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Suivis/Inventaires (standalone).

    Endpoints:
    - GET /api/inventaires/suivis/ - Liste
    - GET /api/inventaires/suivis/{id}/ - Détail
    - POST /api/inventaires/suivis/ - Créer
    - PATCH /api/inventaires/suivis/{id}/ - Modifier
    - DELETE /api/inventaires/suivis/{id}/ - Supprimer
    """

    queryset = SuiviInventaire.objects.select_related(
        'id_statut', 'id_type_action',
        'id_pg', 'id_utilisateur_ajout', 'id_utilisateur_maj'
    ).prefetch_related('operations', 'protocoles')

    permission_classes = [permissions.IsAuthenticated, PeutEcrireLePlan, CanModifyOnlyDraftPlan]
    pagination_class = UsersPagination

    def get_plan_for_payload(self, data):
        """Pour le check draft à la création."""
        plan_id = data.get('id_pg')
        if not plan_id:
            return None
        try:
            return PlanGestion.objects.only('statut').get(pk=plan_id)
        except PlanGestion.DoesNotExist:
            return None
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = SuiviInventaireFilter
    search_fields = ['intitule', 'commentaires']
    ordering_fields = ['intitule', 'date_lancement_suivi', 'date_ajout']
    ordering = ['-date_ajout']

    def get_serializer_class(self):
        if self.action == 'list':
            return SuiviInventaireListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return SuiviInventaireCreateSerializer
        return SuiviInventaireDetailSerializer

    def get_queryset(self):
        user = self.request.user
        extra = Q(id_utilisateur_ajout=user)
        if user.is_admin_organisme() and user.id_organisme_id:
            # L'admin d'organisme voit aussi les suivis créés par les membres
            # de son organisme, même sans plan rattaché.
            extra |= Q(id_utilisateur_ajout__id_organisme=user.id_organisme)
        return scope_by_plan(
            self.queryset, user, 'id_pg', extra=extra,
            exploration=self.lecture_exploration(),  # #683, `retrieve` seul
        )

    @extend_schema(
        summary="Exporter la liste des inventaires et suivis (Excel)",
        description=(
            "#828 — Bouton « Générer » de la page Inventaires et suivis : une ligne par "
            "inventaire ou suivi de la liste, mêmes filtres et même recherche que "
            "`GET /api/inventaires/suivis/`, sans pagination. Nomenclatures en libellés."
        ),
        responses={(200, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'):
                   OpenApiResponse(description="Classeur Excel")},
    )
    @action(detail=False, methods=['get'], url_path='export', pagination_class=None)
    def export(self, request):
        """
        #828 — Export Excel de la liste, telle que l'écran la montre.

        GET /api/inventaires/suivis/export/?<filtres de la liste>
        """
        from django.utils import timezone
        from .services_export_inventaires import construire_export_inventaires

        suivis = (self.filter_queryset(self.get_queryset())
                  .prefetch_related('operations__sites')
                  .order_by('intitule'))
        contenu = construire_export_inventaires(suivis)
        nom = f"inventaires-suivis-{timezone.localdate():%Y-%m-%d}.xlsx"
        reponse = HttpResponse(
            contenu, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        reponse['Content-Disposition'] = f'attachment; filename="{nom}"'
        return reponse

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)
