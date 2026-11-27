"""
Vue de diagnostic des permissions de l'utilisateur connecté.
"""
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import api_view
from rest_framework.response import Response


@extend_schema(
    tags=['users'],
    summary="Permissions de l'utilisateur connecté",
    description=(
        "Vue de diagnostic : rôle, drapeaux de permission, groupes Django et sites "
        "dont l'utilisateur est référent validé. Utile pour comprendre ce qu'un compte "
        "peut faire sans parcourir les autres endpoints."
    ),
    responses={
        200: inline_serializer(
            name='PermissionsUtilisateur',
            fields={
                'user': inline_serializer(
                    name='PermissionsUtilisateurProfil',
                    fields={
                        'id': serializers.IntegerField(),
                        'email': serializers.EmailField(),
                        'nom_complet': serializers.CharField(),
                        'role_level': serializers.CharField(),
                        'organisme': serializers.CharField(allow_null=True, help_text="Nom de l'organisme de rattachement"),
                    },
                ),
                'permissions': inline_serializer(
                    name='PermissionsUtilisateurDrapeaux',
                    fields={
                        'is_super_admin': serializers.BooleanField(),
                        'is_admin_organisme': serializers.BooleanField(),
                        'is_referent': serializers.BooleanField(),
                        'is_staff': serializers.BooleanField(),
                        'is_superuser': serializers.BooleanField(),
                        'is_active': serializers.BooleanField(),
                    },
                ),
                'groups': serializers.ListField(child=serializers.CharField(), help_text="Noms des groupes Django"),
                'managed_sites': serializers.ListField(child=inline_serializer(
                    name='SiteGere',
                    fields={'id': serializers.IntegerField(), 'nom': serializers.CharField()},
                ), help_text="Sites dont l'utilisateur est référent validé"),
            },
        ),
        401: OpenApiResponse(description="Utilisateur non authentifié."),
    },
)
@api_view(['GET'])
def permissions_info_view(request):
    """
    Vue pour obtenir des informations sur les permissions de l'utilisateur.
    """
    user = request.user
    
    if not user.is_authenticated:
        return Response(
            {'error': 'Utilisateur non authentifié'}, 
            status=status.HTTP_401_UNAUTHORIZED
        )
    
    # Informations sur l'utilisateur
    user_info = {
        'id': user.id_role,
        'email': user.email,
        'nom_complet': user.get_full_name(),
        'role_level': user.role_level,
        'organisme': user.id_organisme.nom_organisme if user.id_organisme else None
    }
    
    # Permissions de l'utilisateur
    permissions = {
        'is_super_admin': user.is_super_admin(),
        'is_admin_organisme': user.is_admin_organisme(),
        'is_referent': user.is_referent(),
        'is_staff': user.is_staff,
        'is_superuser': user.is_superuser,
        'is_active': user.active
    }
    
    # Groupes de l'utilisateur
    groups = [group.name for group in user.groups.all()]
    
    # Sites gérés (si référent)
    managed_sites = []
    if user.is_referent():
        from .models import CorRoleSite
        cor_sites = CorRoleSite.objects.filter(
            id_role=user, 
            referent=True, 
            referent_valid=True
        ).select_related('id_site')
        managed_sites = [
            {
                'id': cor.id_site.id_site,
                'nom': cor.id_site.nom_site
            }
            for cor in cor_sites
        ]
    
    return Response({
        'user': user_info,
        'permissions': permissions,
        'groups': groups,
        'managed_sites': managed_sites
    })