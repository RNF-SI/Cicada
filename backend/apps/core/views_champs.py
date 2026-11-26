"""
Champs additionnels définis par l'instance (#126).

`/api/champs-additionnels/` :

- lecture — tout utilisateur connecté reçoit les champs **actifs** d'un
  formulaire (`?emplacement=plan`), pour les afficher ; le super administrateur
  les reçoit tous avec `?tous=true` (écran d'administration, `nb_valeurs`
  compris) ;
- écriture — super administrateur seulement. Un champ qui porte des valeurs ne
  se supprime pas (409 `porte_des_valeurs`) : il se désactive.
"""

from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from apps.users.permissions import IsSuperAdmin

from . import champs_additionnels as regles
from .models import ChampAdditionnel
from .serializers_champs import ChampAdditionnelSerializer


@extend_schema_view(
    list=extend_schema(
        summary="Champs additionnels d'un formulaire",
        parameters=[
            OpenApiParameter('emplacement', str, description="Formulaire concerné (`plan`)."),
            OpenApiParameter('tous', bool, description="Super administrateur : champs désactivés "
                                                       "compris, avec le nombre de valeurs portées."),
        ],
    ),
    create=extend_schema(summary="Créer un champ additionnel (super administrateur)"),
    partial_update=extend_schema(summary="Modifier un champ additionnel (super administrateur)"),
    destroy=extend_schema(
        summary="Supprimer un champ additionnel sans valeur (super administrateur)",
        description="Refusé (409 `porte_des_valeurs`) si des objets portent une valeur : "
                    "désactiver le champ à la place.",
    ),
)
class ChampAdditionnelViewSet(viewsets.ModelViewSet):
    serializer_class = ChampAdditionnelSerializer
    pagination_class = None
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [IsAuthenticated()]
        return [IsSuperAdmin()]

    def _tout_voir(self):
        utilisateur = self.request.user
        return (
            self.request.query_params.get('tous') in ('true', '1')
            and utilisateur.is_authenticated and utilisateur.is_super_admin()
        )

    def get_queryset(self):
        champs = ChampAdditionnel.objects.all()
        if self.request.method in SAFE_METHODS:
            if not self._tout_voir():
                champs = champs.filter(actif=True)
            emplacement = self.request.query_params.get('emplacement')
            if emplacement:
                champs = champs.filter(emplacement=emplacement)
        return champs

    def get_serializer_context(self):
        contexte = super().get_serializer_context()
        contexte['avec_valeurs'] = (
            self.request.method not in SAFE_METHODS or self._tout_voir()
        )
        return contexte

    def destroy(self, request, *args, **kwargs):
        champ = self.get_object()
        valeurs = regles.nombre_de_valeurs(champ)
        if valeurs:
            return Response(
                {
                    'erreur': 'porte_des_valeurs',
                    'detail': f"{valeurs} élément(s) portent une valeur pour ce champ : "
                              "désactivez-le plutôt que de le supprimer.",
                    'nb_valeurs': valeurs,
                },
                status=status.HTTP_409_CONFLICT,
            )
        champ.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
