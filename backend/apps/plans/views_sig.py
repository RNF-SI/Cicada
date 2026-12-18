"""
API des couches SIG (extension QGIS « CICADA ») — voir `apps.plans.sig`.

- `GET /api/sig/` — version du contrat et identité de l'instance ;
- `GET /api/sig/sites/` — sites visibles (GeoJSON) ;
- `GET /api/sig/plans/?site=<id_site>` — plans visibles (liste, sans géométrie) ;
- `GET /api/sig/plans/<id_pg>/` — couches d'un plan.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import sig
from .models import PlanGestion

TAG = 'sig'


class SigAccueilView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='sig_accueil', tags=[TAG],
        summary="Contrat de l'API SIG",
        description="Version du contrat (`version`), identité de l'instance et couches qu'un plan peut porter.",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        from apps.search.serializers import identite_locale

        identite = identite_locale()
        return Response({
            'version': sig.VERSION_CONTRAT,
            'instance': identite.get('instance_libelle'),
            'url_instance': identite.get('url_instance'),
            'couches': [{'id': cle, 'titre': titre} for cle, titre in sig.COUCHES],
        })


class SigSitesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='sig_sites', tags=[TAG],
        summary="Sites visibles (GeoJSON)",
        description=(
            "Une entité par site que l'utilisateur voit dans l'application : contour, à défaut point "
            "de référence, `geometry: null` sinon. EPSG:4326."
        ),
        responses={(200, 'application/geo+json'): OpenApiTypes.OBJECT},
    )
    def get(self, request):
        return Response(sig.sites_geojson(sig.sites_visibles(request.user)))


class SigPlansView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='sig_plans', tags=[TAG],
        summary="Plans de gestion visibles",
        description="Plans que l'utilisateur voit dans l'application (#610), sans géométrie. `site` : ceux d'un site.",
        parameters=[OpenApiParameter('site', OpenApiTypes.INT, required=False)],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        site = request.query_params.get('site')
        if site not in (None, ''):
            try:
                site = int(site)
            except ValueError:
                raise ValidationError({'site': "Identifiant de site invalide."})
        else:
            site = None
        return Response([sig.resume_plan(p) for p in sig.plans_visibles(request.user, site)])


class SigPlanView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='sig_plan', tags=[TAG],
        summary="Couches d'un plan de gestion",
        description=(
            "`plan` (résumé) et `couches` : liste de `{id, titre, entites}` où `entites` est une "
            "FeatureCollection EPSG:4326. Une couche d'action peut mêler points, lignes et polygones. "
            "`realisations` n'est présente que pour qui peut lire les suivis du plan (#740). "
            "404 pour un plan hors du périmètre de l'utilisateur."
        ),
        responses={200: OpenApiTypes.OBJECT, 404: OpenApiResponse(description="Plan inconnu ou hors périmètre.")},
    )
    def get(self, request, id_pg):
        plan = get_object_or_404(PlanGestion, pk=id_pg)
        if not sig.peut_lire_plan(request.user, plan):
            raise NotFound()
        return Response({'plan': sig.resume_plan(plan), 'couches': sig.couches_plan(request.user, plan)})
