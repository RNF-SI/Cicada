"""
Serializers pour les API Organismes et Sites avec support GeoJSON.
"""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from django.utils.translation import gettext_lazy as _
try:
    from rest_framework_gis.serializers import GeoFeatureModelSerializer
    HAS_GIS_SUPPORT = True
except ImportError:
    # Fallback si rest_framework_gis n'est pas disponible
    GeoFeatureModelSerializer = serializers.ModelSerializer
    HAS_GIS_SUPPORT = False

from django.contrib.gis.geos import Point, MultiPolygon
from django.db import transaction

from .models import BibOrganismes, Site, CorRoleSite, CorOgSite, Role
from apps.core.models import Nomenclature
from apps.plans.models import CorSitePg


# ---------------------------------------------------------------------------
# Schémas des champs calculés (documentation OpenAPI uniquement) : les
# SerializerMethodField ci-dessous construisent des dictionnaires à la main,
# ces classes en décrivent la forme pour drf-spectacular.
# ---------------------------------------------------------------------------

class SiteGereSchema(serializers.Serializer):
    id_site = serializers.IntegerField()
    nom_site = serializers.CharField()
    surf_off = serializers.FloatField(allow_null=True)
    active = serializers.BooleanField()


class SiteGereEnvelopeSchema(serializers.Serializer):
    site = SiteGereSchema()


class UtilisateurOrganismeSchema(serializers.Serializer):
    id_role = serializers.IntegerField()
    nom_complet = serializers.CharField()
    email = serializers.EmailField()
    role_level = serializers.CharField()


class StatistiquesOrganismeSchema(serializers.Serializer):
    total_users = serializers.IntegerField()
    active_users = serializers.IntegerField()
    total_sites = serializers.IntegerField()


class OrganismeSiteListeSchema(serializers.Serializer):
    id_organisme = serializers.IntegerField()
    nom_organisme = serializers.CharField()
    principal = serializers.BooleanField()
    type_organisme_code = serializers.CharField(allow_null=True)


class OrganismeSiteGeoSchema(serializers.Serializer):
    id_organisme = serializers.IntegerField()
    nom_organisme = serializers.CharField()
    principal = serializers.BooleanField()


class OrganismeSiteDetailSchema(OrganismeSiteGeoSchema):
    ville_organisme = serializers.CharField(allow_null=True)


class UtilisateurSiteListeSchema(serializers.Serializer):
    id_role = serializers.IntegerField()
    email = serializers.EmailField()
    nom_role = serializers.CharField(allow_null=True)
    prenom_role = serializers.CharField(allow_null=True)
    referent = serializers.BooleanField()


class UtilisateurSiteGeoSchema(serializers.Serializer):
    id_role = serializers.IntegerField()
    nom_complet = serializers.CharField()
    email = serializers.EmailField()
    referent = serializers.BooleanField()


class UtilisateurSiteDetailSchema(serializers.Serializer):
    user = serializers.DictField(help_text="id_role, nom_complet, email, role_level, organisme (nom)")
    referent = serializers.BooleanField()
    referent_valid = serializers.BooleanField()
    conservateur = serializers.BooleanField()


class AccesSiteListeSchema(serializers.Serializer):
    has_access = serializers.BooleanField()
    access_type = serializers.ChoiceField(choices=[
        'referent', 'conservateur', 'membre', 'super_admin', 'redacteur_principal',
        'admin_og', 'organisme', 'plan',
    ])
    role_label = serializers.CharField()


class AccesSiteDetailSchema(serializers.Serializer):
    has_access = serializers.BooleanField()
    is_referent = serializers.BooleanField()
    is_conservateur = serializers.BooleanField()
    role_label = serializers.CharField()


class TypeSiteSchema(serializers.Serializer):
    id_nomenclature = serializers.IntegerField()
    label = serializers.CharField()
    cd_nomenclature = serializers.CharField()


class OrganismeListSerializer(serializers.ModelSerializer):
    """Serializer pour la liste des organismes."""

    sites_count = serializers.SerializerMethodField()
    users_count = serializers.SerializerMethodField()
    parent_organisme = serializers.CharField(source='id_parent.nom_organisme', read_only=True)

    class Meta:
        model = BibOrganismes
        fields = [
            'id_organisme', 'uuid_organisme', 'nom_organisme',
            'adresse_organisme', 'cp_organisme', 'ville_organisme',
            'tel_organisme', 'email_organisme', 'url_organisme',
            'parent_organisme', 'id_parent',
            'sites_count', 'users_count'
        ]
    
    def get_sites_count(self, obj) -> int:
        """Nombre de sites gérés par l'organisme."""
        return CorOgSite.objects.filter(uuid_og=obj).count()
    
    def get_users_count(self, obj) -> int:
        """Nombre d'utilisateurs dans l'organisme."""
        return Role.objects.filter(id_organisme=obj, active=True).count()


class OrganismeDetailSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour un organisme."""
    
    parent_organisme = OrganismeListSerializer(source='id_parent', read_only=True)
    enfants_organismes = OrganismeListSerializer(source='children', many=True, read_only=True)
    sites_geres = serializers.SerializerMethodField()
    users = serializers.SerializerMethodField()
    statistiques = serializers.SerializerMethodField()
    
    class Meta:
        model = BibOrganismes
        fields = [
            'id_organisme', 'uuid_organisme', 'nom_organisme',
            'adresse_organisme', 'cp_organisme', 'ville_organisme',
            'tel_organisme', 'fax_organisme', 'email_organisme',
            'url_organisme', 'url_logo', 'parent_organisme',
            'enfants_organismes', 'sites_geres', 'users',
            'statistiques'
        ]
    
    @extend_schema_field(SiteGereEnvelopeSchema(many=True))
    def get_sites_geres(self, obj):
        """Sites gérés par l'organisme."""
        cor_sites = CorOgSite.objects.filter(uuid_og=obj).select_related('id_site')
        return [{
            'site': {
                'id_site': cor.id_site.id_site,
                'nom_site': cor.id_site.nom_site,
                'surf_off': cor.id_site.surf_off,
                'active': cor.id_site.active
            }
        } for cor in cor_sites]
    
    @extend_schema_field(UtilisateurOrganismeSchema(many=True))
    def get_users(self, obj):
        """Utilisateurs de l'organisme — pour qui administre cet organisme.

        ``?for_invite=true`` ouvre la fiche de tout organisme à un référent (pour
        inviter un organisme sur un site) : le nom suffit à ce geste, la liste des
        comptes (e-mails et rôles) n'en fait pas partie.
        """
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if not (user and user.is_authenticated):
            return []
        # (Role.id_organisme pointe sur uuid_organisme : comparer les objets.)
        mien = user.id_organisme if user.id_organisme_id else None
        if not (user.is_super_admin() or user.is_redacteur_principal() or (
                user.is_admin_organisme() and mien is not None
                and (mien.pk == obj.pk or obj.id_parent_id == mien.pk))):
            return []
        users = Role.objects.filter(id_organisme=obj, active=True)
        return [{
            'id_role': user.id_role,
            'nom_complet': f"{user.prenom_role} {user.nom_role}".strip(),
            'email': user.email,
            'role_level': user.role_level
        } for user in users]
    
    @extend_schema_field(StatistiquesOrganismeSchema)
    def get_statistiques(self, obj):
        """Statistiques de l'organisme."""
        total_users = Role.objects.filter(id_organisme=obj).count()
        active_users = Role.objects.filter(id_organisme=obj, active=True).count()
        total_sites = CorOgSite.objects.filter(uuid_og=obj).count()
        
        return {
            'total_users': total_users,
            'active_users': active_users,
            'total_sites': total_sites
        }


class OrganismeCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer pour créer/modifier un organisme."""
    
    parent_id = serializers.IntegerField(source='id_parent.id_organisme', required=False, allow_null=True)
    
    class Meta:
        model = BibOrganismes
        fields = [
            'id_organisme', 'nom_organisme', 'adresse_organisme', 'cp_organisme',
            'ville_organisme', 'tel_organisme', 'fax_organisme',
            'email_organisme', 'url_organisme', 'url_logo',
            'parent_id'
        ]
        read_only_fields = ['id_organisme']
    
    def validate_parent_id(self, value):
        """Valide l'organisme parent."""
        if value is not None:
            try:
                BibOrganismes.objects.get(id_organisme=value)
            except BibOrganismes.DoesNotExist:
                raise serializers.ValidationError(_("Organisme parent introuvable."))
        return value

    def validate_nom_organisme(self, value):
        """Valide le nom de l'organisme."""
        if not value or len(value.strip()) < 3:
            raise serializers.ValidationError(_("Le nom doit contenir au moins 3 caractères."))
        return value.strip()
    
    def create(self, validated_data):
        """Crée un nouvel organisme."""
        parent_data = validated_data.pop('id_parent', None)

        organisme = BibOrganismes.objects.create(**validated_data)

        if parent_data:
            # parent_data can be a BibOrganismes instance or a dict
            if isinstance(parent_data, BibOrganismes):
                organisme.id_parent = parent_data
            elif isinstance(parent_data, dict) and parent_data.get('id_organisme'):
                parent = BibOrganismes.objects.get(id_organisme=parent_data['id_organisme'])
                organisme.id_parent = parent
            organisme.save()

        return organisme

    def update(self, instance, validated_data):
        """Met à jour un organisme."""
        parent_data = validated_data.pop('id_parent', None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if parent_data is not None:
            # parent_data can be a BibOrganismes instance or a dict
            if isinstance(parent_data, BibOrganismes):
                instance.id_parent = parent_data
            elif isinstance(parent_data, dict) and parent_data.get('id_organisme'):
                parent = BibOrganismes.objects.get(id_organisme=parent_data['id_organisme'])
                instance.id_parent = parent
            else:
                instance.id_parent = None

        instance.save()
        return instance


class SiteArchivageSerializer(serializers.Serializer):
    """#961 — saisie du geste « Archiver le site »."""

    date_fin = serializers.DateField(help_text="Date à laquelle le site a cessé d'exister.")
    motif = serializers.CharField(required=False, allow_blank=True, max_length=1000, trim_whitespace=True)

    def validate_date_fin(self, value):
        from django.utils import timezone
        if value > timezone.localdate():
            raise serializers.ValidationError(
                "La date de fin ne peut pas être dans le futur : archivez le site le moment venu.")
        return value


class SiteListSerializer(serializers.ModelSerializer):
    """Serializer pour la liste des sites."""

    archive = serializers.BooleanField(source='est_archive', read_only=True)

    type_site = serializers.CharField(source='id_type_site.label', read_only=True)
    type_site_label = serializers.CharField(source='id_type_site.label', read_only=True)
    organismes_count = serializers.SerializerMethodField()
    users_count = serializers.SerializerMethodField()
    plans_count = serializers.SerializerMethodField()
    organismes = serializers.SerializerMethodField()
    users = serializers.SerializerMethodField()
    current_user_access = serializers.SerializerMethodField()

    # Point de référence en GeoJSON simple
    geom_pt_geojson = serializers.SerializerMethodField()

    class Meta:
        model = Site
        fields = [
            'id_site', 'slug', 'id_local', 'id_inpn', 'nom_site',
            'surf_off', 'type_site', 'type_site_label', 'type_site_precision', 'date_crea', 'marin',
            'outre_mer', 'active', 'archive', 'date_fin', 'geom_pt_geojson',
            'organismes_count', 'users_count', 'plans_count', 'organismes', 'users',
            'current_user_access'
        ]
        read_only_fields = ['date_fin']

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_geom_pt_geojson(self, obj):
        """Point de référence en GeoJSON."""
        if obj.geom_pt:
            return {
                'type': 'Point',
                'coordinates': [obj.geom_pt.x, obj.geom_pt.y]
            }
        return None

    # #840 — en liste, organismes, utilisateurs et nombre de plans sont
    # préchargés par la vue (`_prechargement_liste`) : plus de requête par site.
    @staticmethod
    def _liens_organismes(obj):
        liens = getattr(obj, '_liens_organismes', None)
        if liens is None:
            liens = list(CorOgSite.objects.filter(id_site=obj)
                         .select_related('uuid_og', 'uuid_og__id_type_organisme'))
        return liens

    @staticmethod
    def _liens_utilisateurs(obj):
        liens = getattr(obj, '_liens_utilisateurs', None)
        if liens is None:
            liens = list(CorRoleSite.objects.filter(id_site=obj).select_related('id_role'))
        return liens

    def get_organismes_count(self, obj) -> int:
        """Nombre d'organismes gestionnaires."""
        return len(self._liens_organismes(obj))

    def get_users_count(self, obj) -> int:
        """Nombre d'utilisateurs assignés."""
        return len(self._liens_utilisateurs(obj))

    def get_plans_count(self, obj) -> int:
        """Nombre de plans de gestion associés au site."""
        nombre = getattr(obj, '_nb_plans', None)
        return nombre if nombre is not None else CorSitePg.objects.filter(site=obj).count()

    @extend_schema_field(OrganismeSiteListeSchema(many=True))
    def get_organismes(self, obj):
        """Organismes gestionnaires du site."""
        cor_orgs = self._liens_organismes(obj)
        return [{
            'id_organisme': cor.uuid_og.id_organisme,
            'nom_organisme': cor.uuid_og.nom_organisme,
            'principal': cor.principal,
            'type_organisme_code': cor.uuid_og.id_type_organisme.cd_nomenclature if cor.uuid_og.id_type_organisme else None,
        } for cor in cor_orgs]

    @extend_schema_field(UtilisateurSiteListeSchema(many=True))
    def get_users(self, obj):
        """Utilisateurs assignés au site."""
        cor_users = self._liens_utilisateurs(obj)
        return [{
            'id_role': cor.id_role.id_role,
            'email': cor.id_role.email,
            'nom_role': cor.id_role.nom_role,
            'prenom_role': cor.id_role.prenom_role,
            'referent': cor.referent
        } for cor in cor_users]

    def _acces_par_plan(self, user):
        """{id_site: référent ?} des sites liés aux plans dont l'utilisateur
        est membre — une fois par liste."""
        cache = self.context.setdefault('_acces_par_plan', {})
        if user.pk not in cache:
            from apps.plans.models import CorRolePlan, CorSitePg
            referent_par_plan = {}
            for plan_id, referent in CorRolePlan.objects.filter(id_role=user).values_list(
                    'plan_de_gestion_id', 'referent'):
                referent_par_plan[plan_id] = referent_par_plan.get(plan_id, False) or bool(referent)
            acces = {}
            for site_id, plan_id in CorSitePg.objects.filter(
                    plan_de_gestion_id__in=list(referent_par_plan)).values_list('site_id', 'plan_de_gestion_id'):
                acces[site_id] = acces.get(site_id, False) or referent_par_plan[plan_id]
            cache[user.pk] = acces
        return cache[user.pk]

    @extend_schema_field(AccesSiteListeSchema(allow_null=True))
    def get_current_user_access(self, obj):
        """Retourne le type d'accès de l'utilisateur courant au site."""
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return None

        user = request.user

        is_super = user.is_superuser or user.role_level == 'super_admin'

        liens_org = self._liens_organismes(obj)
        org_user = user.id_organisme.uuid_organisme if user.id_organisme_id else None
        du_meme_organisme = bool(org_user) and any(c.uuid_og_id == org_user for c in liens_org)

        # Relation directe utilisateur-site (prioritaire même pour super_admin)
        try:
            cor_role_site = next(c for c in self._liens_utilisateurs(obj) if c.id_role_id == user.pk)
            is_referent = cor_role_site.referent and cor_role_site.referent_valid
            if is_referent:
                return {
                    'has_access': True,
                    'access_type': 'referent',
                    'role_label': 'Référent'
                }
            if cor_role_site.conservateur:
                return {
                    'has_access': True,
                    'access_type': 'conservateur',
                    'role_label': 'Conservateur'
                }
            return {
                'has_access': True,
                'access_type': 'membre',
                'role_label': 'Membre'
            }
        except StopIteration:
            pass

        # Super admin ou rédacteur principal sans relation directe
        is_redacteur_principal = user.is_redacteur_principal() if hasattr(user, 'is_redacteur_principal') else False
        if is_super or is_redacteur_principal:
            # Vérifier si le site appartient à l'organisme de l'utilisateur
            if user.id_organisme:
                if du_meme_organisme:
                    return {
                        'has_access': True,
                        'access_type': 'admin_og',
                        'role_label': user.id_organisme.nom_organisme
                    }
            # Sinon afficher l'organisme gestionnaire principal
            principal_org = next((c for c in liens_org if c.principal), None)
            org_label = principal_org.uuid_og.nom_organisme if principal_org else 'Tous les sites'
            access_type = 'super_admin' if is_super else 'redacteur_principal'
            return {
                'has_access': True,
                'access_type': access_type,
                'role_label': org_label
            }

        # Admin organisme gestionnaire du site
        if user.role_level == 'admin_og' and user.id_organisme:
            if du_meme_organisme:
                return {
                    'has_access': True,
                    'access_type': 'admin_og',
                    'role_label': 'Admin organisme'
                }

        # Utilisateur via organisme (pas de relation directe)
        if user.id_organisme:
            if du_meme_organisme:
                return {
                    'has_access': True,
                    'access_type': 'organisme',
                    'role_label': user.id_organisme.nom_organisme
                }

        # Accès transitif via un plan dont l'utilisateur est membre/référent
        # #840 — les sites atteints par les plans de l'utilisateur sont
        # calculés une fois pour toute la liste (contexte du serializer).
        acces_plans = self._acces_par_plan(user)
        referent_du_plan = acces_plans.get(obj.pk)
        if referent_du_plan is not None:
            role_label = 'Référent d\'un plan lié' if referent_du_plan else 'Membre d\'un plan lié'
            return {
                'has_access': True,
                'access_type': 'plan',
                'role_label': role_label
            }

        return None


class SiteGeoJSONSerializer(serializers.ModelSerializer):
    """
    Serializer GeoJSON complet pour un site avec géométries.
    Construit manuellement le format GeoJSON Feature car GeoFeatureModelSerializer
    ne convertit pas correctement la géométrie en GeoJSON.
    """

    type_site = serializers.SerializerMethodField()
    type_site_label = serializers.SerializerMethodField()
    organismes = serializers.SerializerMethodField()
    users_assignes = serializers.SerializerMethodField()
    archive = serializers.BooleanField(source='est_archive', read_only=True)

    class Meta:
        model = Site
        fields = [
            'id_site', 'slug', 'id_local', 'id_inpn', 'nom_site',
            'surf_off', 'type_site', 'type_site_label', 'type_site_precision', 'date_crea', 'marin',
            'outre_mer', 'active', 'archive', 'date_fin', 'organismes',
            'users_assignes', 'modif_adm', 'modif_geo'
        ]

    def get_type_site(self, obj) -> int | None:
        """Type de site ID."""
        return obj.id_type_site.id_nomenclature if obj.id_type_site else None

    def get_type_site_label(self, obj) -> str | None:
        """Type de site label."""
        return obj.id_type_site.label if obj.id_type_site else None

    @extend_schema_field(OrganismeSiteGeoSchema(many=True))
    def get_organismes(self, obj):
        """Organismes gestionnaires du site."""
        cor_orgs = CorOgSite.objects.filter(id_site=obj).select_related('uuid_og')
        return [{
            'id_organisme': cor.uuid_og.id_organisme,
            'nom_organisme': cor.uuid_og.nom_organisme,
            'principal': cor.principal
        } for cor in cor_orgs]

    @extend_schema_field(UtilisateurSiteGeoSchema(many=True))
    def get_users_assignes(self, obj):
        """Utilisateurs assignés au site."""
        cor_users = CorRoleSite.objects.filter(id_site=obj).select_related('id_role')
        return [{
            'id_role': cor.id_role.id_role,
            'nom_complet': f"{cor.id_role.prenom_role} {cor.id_role.nom_role}".strip(),
            'email': cor.id_role.email,
            'referent': cor.referent
        } for cor in cor_users]

    def to_representation(self, instance):
        """
        Convertit le site en GeoJSON Feature format.
        """
        import json

        # Obtenir les propriétés standard
        properties = super().to_representation(instance)

        # Construire la géométrie GeoJSON
        geometry = None
        if instance.geom:
            geometry = json.loads(instance.geom.geojson)

        # Retourner au format GeoJSON Feature
        return {
            'type': 'Feature',
            'id': instance.id_site,
            'geometry': geometry,
            'properties': properties
        }


class SiteDetailSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour un site sans GeoJSON complet."""

    type_site = serializers.SerializerMethodField()
    type_site_label = serializers.SerializerMethodField()
    organismes = serializers.SerializerMethodField()
    users_assignes = serializers.SerializerMethodField()

    # Géométries en format GeoJSON
    geom_geojson = serializers.SerializerMethodField()
    geom_pt_geojson = serializers.SerializerMethodField()

    # Informations sur l'acces de l'utilisateur courant
    current_user_is_referent = serializers.SerializerMethodField()
    current_user_access = serializers.SerializerMethodField()
    # #961 — site archivé : lecture seule ici, l'état change par `archiver` / `desarchiver`
    archive = serializers.BooleanField(source='est_archive', read_only=True)

    class Meta:
        model = Site
        fields = [
            'id_site', 'slug', 'id_local', 'id_inpn', 'nom_site',
            'jonction_nom', 'surf_off', 'type_site', 'type_site_label', 'type_site_precision', 'date_crea',
            'marin', 'outre_mer', 'active', 'archive', 'date_fin', 'motif_fin', 'modif_adm', 'modif_geo',
            'geom_geojson', 'geom_pt_geojson', 'organismes',
            'users_assignes', 'current_user_is_referent', 'current_user_access'
        ]
        # #961 — l'archivage ne s'écrit que par `archiver` / `desarchiver`
        read_only_fields = ['date_fin', 'motif_fin']
    
    @extend_schema_field(TypeSiteSchema(allow_null=True))
    def get_type_site(self, obj):
        """Type de site avec détails."""
        if obj.id_type_site:
            return {
                'id_nomenclature': obj.id_type_site.id_nomenclature,
                'label': obj.id_type_site.label,
                'cd_nomenclature': obj.id_type_site.cd_nomenclature
            }
        return None

    def get_type_site_label(self, obj) -> str | None:
        """Label du type de site."""
        return obj.id_type_site.label if obj.id_type_site else None

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_geom_geojson(self, obj):
        """Géométrie principale en GeoJSON."""
        import json
        if obj.geom:
            return json.loads(obj.geom.geojson)
        return None

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_geom_pt_geojson(self, obj):
        """Point de référence en GeoJSON."""
        import json
        if obj.geom_pt:
            return json.loads(obj.geom_pt.geojson)
        return None
    
    @extend_schema_field(OrganismeSiteDetailSchema(many=True))
    def get_organismes(self, obj):
        """Organismes gestionnaires du site (structure plate pour le frontend)."""
        cor_orgs = CorOgSite.objects.filter(id_site=obj).select_related('uuid_og')
        return [{
            'id_organisme': cor.uuid_og.id_organisme,
            'nom_organisme': cor.uuid_og.nom_organisme,
            'ville_organisme': cor.uuid_og.ville_organisme,
            'principal': cor.principal
        } for cor in cor_orgs]
    
    @extend_schema_field(UtilisateurSiteDetailSchema(many=True))
    def get_users_assignes(self, obj):
        """Utilisateurs assignés au site avec détails."""
        cor_users = CorRoleSite.objects.filter(id_site=obj).select_related('id_role')
        return [{
            'user': {
                'id_role': cor.id_role.id_role,
                'nom_complet': f"{cor.id_role.prenom_role} {cor.id_role.nom_role}".strip(),
                'email': cor.id_role.email,
                'role_level': cor.id_role.role_level,
                'organisme': cor.id_role.id_organisme.nom_organisme if cor.id_role.id_organisme else None
            },
            'referent': cor.referent,
            'referent_valid': cor.referent_valid,
            'conservateur': cor.conservateur
        } for cor in cor_users]

    def get_current_user_is_referent(self, obj) -> bool:
        """Indique si l'utilisateur courant est référent du site."""
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return False

        user = request.user
        # Super admin est considere comme referent de tous les sites
        if user.is_superuser or user.role_level == 'super_admin':
            return True

        # Verifier si l'utilisateur est referent du site
        try:
            cor_role_site = CorRoleSite.objects.get(id_role=user, id_site=obj)
            return cor_role_site.referent and cor_role_site.referent_valid
        except CorRoleSite.DoesNotExist:
            pass

        # Admin organisme gestionnaire du site
        if user.role_level == 'admin_og' and user.id_organisme:
            is_org_gestionnaire = CorOgSite.objects.filter(
                id_site=obj,
                uuid_og=user.id_organisme
            ).exists()
            return is_org_gestionnaire

        return False

    @extend_schema_field(AccesSiteDetailSchema(allow_null=True))
    def get_current_user_access(self, obj):
        """Retourne les informations d'acces de l'utilisateur courant au site."""
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return None

        user = request.user

        # Super admin a tous les droits
        if user.is_superuser or user.role_level == 'super_admin':
            return {
                'has_access': True,
                'is_referent': True,
                'is_conservateur': False,
                'role_label': 'Super Administrateur'
            }

        # Verifier la relation utilisateur-site
        try:
            cor_role_site = CorRoleSite.objects.get(id_role=user, id_site=obj)
            is_referent = cor_role_site.referent and cor_role_site.referent_valid
            role_label = 'Referent du site' if is_referent else 'Utilisateur du site'
            if cor_role_site.conservateur:
                role_label = 'Conservateur'
            return {
                'has_access': True,
                'is_referent': is_referent,
                'is_conservateur': cor_role_site.conservateur,
                'role_label': role_label
            }
        except CorRoleSite.DoesNotExist:
            pass

        # Admin organisme gestionnaire
        if user.role_level == 'admin_og' and user.id_organisme:
            is_org_gestionnaire = CorOgSite.objects.filter(
                id_site=obj,
                uuid_og=user.id_organisme
            ).exists()
            if is_org_gestionnaire:
                return {
                    'has_access': True,
                    'is_referent': True,
                    'is_conservateur': False,
                    'role_label': 'Administrateur Organisme'
                }

        # Accès transitif via un plan dont l'utilisateur est membre/référent
        from apps.plans.models import CorSitePg, CorRolePlan
        plan_ids_with_site = CorSitePg.objects.filter(
            site=obj
        ).values_list('plan_de_gestion_id', flat=True)
        if plan_ids_with_site:
            user_plan_link = CorRolePlan.objects.filter(
                id_role=user,
                plan_de_gestion_id__in=plan_ids_with_site
            ).first()
            if user_plan_link:
                role_label = 'Référent d\'un plan lié' if user_plan_link.referent else 'Membre d\'un plan lié'
                return {
                    'has_access': True,
                    'is_referent': False,
                    'is_conservateur': False,
                    'role_label': role_label
                }

        return None


class SiteCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer pour créer/modifier un site avec support GeoJSON."""

    type_site_id = serializers.IntegerField(source='id_type_site.id_nomenclature', required=False, allow_null=True)

    # Support des géométries en GeoJSON ou WKT
    geom_geojson = serializers.JSONField(write_only=True, required=False, allow_null=True)
    geom_pt_geojson = serializers.JSONField(write_only=True, required=False, allow_null=True)

    class Meta:
        model = Site
        fields = [
            'id_site', 'slug', 'id_local', 'id_inpn', 'nom_site', 'jonction_nom',
            'surf_off', 'type_site_id', 'type_site_precision', 'date_crea', 'marin',
            'outre_mer', 'active', 'geom_geojson', 'geom_pt_geojson'
        ]
        read_only_fields = ['id_site', 'slug']
    
    def validate_type_site_id(self, value):
        """Valide le type de site."""
        if value is not None:
            try:
                Nomenclature.objects.get(id_nomenclature=value)
            except Nomenclature.DoesNotExist:
                raise serializers.ValidationError(_("Type de site introuvable."))
        return value

    def validate_nom_site(self, value):
        """Valide le nom du site."""
        if not value or len(value.strip()) < 3:
            raise serializers.ValidationError(_("Le nom doit contenir au moins 3 caractères."))
        return value.strip()

    def validate_surf_off(self, value):
        """Valide la surface officielle."""
        if value is not None and value < 0:
            raise serializers.ValidationError(_("La surface ne peut pas être négative."))
        return value

    def validate_id_inpn(self, value):
        """Valide l'unicité du code INPN. Les valeurs vides sont converties en None."""
        if value:
            value = value.strip()
            # Convertir les valeurs non significatives en None
            if value.lower() in ('', 'aucun', 'none', '-', 'n/a'):
                return None
            existing = Site.objects.filter(id_inpn=value)
            if self.instance:
                existing = existing.exclude(id_site=self.instance.id_site)
            if existing.exists():
                site = existing.first()
                raise serializers.ValidationError(
                    _("Ce code INPN est déjà utilisé par le site \"%(site)s\".") % {'site': site.nom_site}
                )
        return value if value else None

    def validate_geom_geojson(self, value):
        """Valide et normalise la géométrie GeoJSON.

        Répare les défauts courants (anneaux non fermés, auto-intersections,
        trous, SRID manquant) et convertit en MultiPolygon EPSG:4326.
        """
        if value is None:
            return value
        from .geo_utils import normalize_to_multipolygon, GeometryError
        try:
            return normalize_to_multipolygon(value)
        except GeometryError as e:
            raise serializers.ValidationError(str(e))

    def validate_geom_pt_geojson(self, value):
        """Valide le point de référence GeoJSON."""
        if value is not None:
            from .geo_utils import GeometryError, verifier_wgs84
            try:
                from django.contrib.gis.geos import GEOSGeometry
                geom = GEOSGeometry(str(value))
            except Exception as e:
                raise serializers.ValidationError(_("Point GeoJSON invalide: %(error)s") % {'error': str(e)})
            if not isinstance(geom, Point):
                raise serializers.ValidationError(_("Le point de référence doit être un Point."))
            try:
                verifier_wgs84(geom)  # #687
            except GeometryError as e:
                raise serializers.ValidationError(str(e))
            return geom
        return value

    def validate(self, attrs):
        """Validation croisée des champs."""
        type_site_data = attrs.get('id_type_site')
        type_site_precision = attrs.get('type_site_precision')

        # Si le type de site est "Autre", la précision est requise
        if type_site_data and type_site_data.get('id_nomenclature'):
            try:
                nomenclature = Nomenclature.objects.get(id_nomenclature=type_site_data['id_nomenclature'])
                if nomenclature.mnemonique == 'AUTRE' and not type_site_precision:
                    raise serializers.ValidationError({
                        'type_site_precision': _("La précision du type est requise quand le type est 'Autre'.")
                    })
                # Si le type n'est pas "Autre", on efface la précision
                if nomenclature.mnemonique != 'AUTRE':
                    attrs['type_site_precision'] = None
            except Nomenclature.DoesNotExist:
                pass

        return attrs

    def create(self, validated_data):
        """Crée un nouveau site."""
        type_site_data = validated_data.pop('id_type_site', None)
        geom_geojson = validated_data.pop('geom_geojson', None)
        geom_pt_geojson = validated_data.pop('geom_pt_geojson', None)
        
        with transaction.atomic():
            site = Site.objects.create(**validated_data)
            
            # Assigner le type de site
            if type_site_data and type_site_data.get('id_nomenclature'):
                type_site = Nomenclature.objects.get(id_nomenclature=type_site_data['id_nomenclature'])
                site.id_type_site = type_site
            
            # Assigner les géométries
            if geom_geojson:
                site.geom = geom_geojson
            if geom_pt_geojson:
                site.geom_pt = geom_pt_geojson
            
            site.save()
        
        return site
    
    def update(self, instance, validated_data):
        """Met à jour un site."""
        type_site_data = validated_data.pop('id_type_site', None)
        geom_geojson = validated_data.pop('geom_geojson', None)
        geom_pt_geojson = validated_data.pop('geom_pt_geojson', None)
        
        with transaction.atomic():
            # Mettre à jour les champs standard
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            
            # Mettre à jour le type de site
            if type_site_data is not None:
                if type_site_data.get('id_nomenclature'):
                    type_site = Nomenclature.objects.get(id_nomenclature=type_site_data['id_nomenclature'])
                    instance.id_type_site = type_site
                else:
                    instance.id_type_site = None
            
            # Mettre à jour les géométries
            if geom_geojson is not None:
                instance.geom = geom_geojson
            if geom_pt_geojson is not None:
                instance.geom_pt = geom_pt_geojson
            
            instance.save()
        
        return instance


# Serializers pour les relations

class OrganismeSiteAssignmentSerializer(serializers.Serializer):
    """Serializer pour assigner un site à un organisme."""

    site_id = serializers.IntegerField()
    principal = serializers.BooleanField(default=False, required=False)

    def validate_site_id(self, value):
        """Valide l'existence du site."""
        try:
            Site.objects.get(id_site=value)
        except Site.DoesNotExist:
            raise serializers.ValidationError(_("Site introuvable."))
        return value


class BulkSiteAssignmentSerializer(serializers.Serializer):
    """Serializer pour assignation en masse de sites."""

    site_ids = serializers.ListField(child=serializers.IntegerField())

    def validate_site_ids(self, value):
        """Valide l'existence de tous les sites."""
        if not value:
            raise serializers.ValidationError(_("Au moins un site doit être spécifié."))

        existing_sites = Site.objects.filter(id_site__in=value).values_list('id_site', flat=True)
        missing_sites = set(value) - set(existing_sites)

        if missing_sites:
            raise serializers.ValidationError(_("Sites introuvables: %(sites)s") % {'sites': list(missing_sites)})

        return value