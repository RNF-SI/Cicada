"""
Serializers pour les modeles du core.
"""
from urllib.parse import quote

from django.core.validators import URLValidator
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from .models import Module, ErrorLog, ActivityLog, Nomenclature, SiteConfiguration


# =============================================================================
# Nomenclature Serializers
# =============================================================================

class NomenclatureSerializer(serializers.ModelSerializer):
    """Serializer pour les nomenclatures."""

    class Meta:
        model = Nomenclature
        fields = ['id_nomenclature', 'cd_nomenclature', 'mnemonique', 'label', 'definition', 'hierarchy']


# =============================================================================
# SiteConfiguration Serializers
# =============================================================================

class SiteConfigurationSerializer(serializers.ModelSerializer):
    """
    Serializer pour la lecture de la configuration du site.
    Retourne des URLs relatives pour compatibilite avec le proxy frontend.
    """

    # Override homepage_image to return relative path instead of full URL
    homepage_image = serializers.SerializerMethodField()
    homepage_image_url = serializers.SerializerMethodField()
    structure_logo = serializers.SerializerMethodField()
    structure_logo_url = serializers.SerializerMethodField()
    updated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SiteConfiguration
        fields = [
            'homepage_image',
            'homepage_image_url',
            'homepage_image_position',
            'header_color',
            'export_color',
            'structure_logo',
            'structure_logo_url',
            # #710 — Textes de la page d'accueil (vides = textes par défaut).
            'accueil_titre',
            'accueil_sous_titre',
            # #636 — Participation à l'exploration fédérée.
            'federation_partage',
            # #645 — API ouverte des métadonnées des plans.
            'api_publique_plans',
            # #670 — Mesure d'audience Matomo (lue par le frontend, public).
            'matomo_enabled',
            'matomo_url',
            'matomo_site_id',
            'inscription_url_externe',
            # #745 — Taille max d'un document déposé dans un plan (public : la
            # modale de dépôt prévient avant d'envoyer).
            'taille_max_document_mo',
            # #746 — CGU (publiques : page /cgu et modale d'acceptation).
            'cgu_texte',
            'cgu_version',
            'updated_at',
            'updated_by',
            'updated_by_name',
        ]
        read_only_fields = fields

    def get_structure_logo(self, obj) -> str | None:
        """Chemin relatif du logo de la structure (#448)."""
        return obj.structure_logo.name if obj.structure_logo else None

    @staticmethod
    def _api_image_url(field, endpoint) -> str | None:
        """#660 — URL de l'image, servie sous /api/ et non /media/.

        En production, /media/ n'est routé vers Django par aucun proxy : seul
        /api/ l'est. Le nom du fichier sert de version, pour qu'une nouvelle
        image ne soit pas masquée par le cache du navigateur.
        """
        if not field:
            return None
        return f"/api/settings/{endpoint}/?v={quote(field.name, safe='')}"

    def get_structure_logo_url(self, obj) -> str | None:
        """URL relative du logo de la structure (#448, #660)."""
        return self._api_image_url(obj.structure_logo, 'structure-logo')

    def get_homepage_image(self, obj) -> str | None:
        """Retourne le chemin relatif de l'image (sans le domaine)."""
        if obj.homepage_image:
            return obj.homepage_image.name
        return None

    def get_homepage_image_url(self, obj) -> str | None:
        """Retourne l'URL relative de l'image (compatible avec le proxy frontend)."""
        return self._api_image_url(obj.homepage_image, 'homepage-image')

    def get_updated_by_name(self, obj) -> str | None:
        """Nom du dernier super administrateur à avoir modifié les paramètres.

        Réservé aux super administrateurs (seuls à voir l'écran qui l'affiche) :
        la réponse est publique et nommait sinon un compte d'administration.
        """
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated or not user.is_super_admin():
            return None
        if obj.updated_by:
            return obj.updated_by.get_full_name() or obj.updated_by.email
        return None


class SiteConfigurationUpdateSerializer(serializers.ModelSerializer):
    """
    Serializer pour la mise a jour de la configuration du site.
    Accepte l'upload d'image et la position.
    """

    class Meta:
        model = SiteConfiguration
        fields = [
            'homepage_image',
            'homepage_image_position',
            'header_color',
            # #601 — couleur des exports, propre à la structure qui déploie.
            'export_color',
            'structure_logo',
            # #710 — Textes de la page d'accueil.
            'accueil_titre',
            'accueil_sous_titre',
            # #636 — Engagement de partage de la structure, pas réglage technique.
            'federation_partage',
            # #645 — Ouverture de l'API publique des métadonnées des plans.
            'api_publique_plans',
            # #670 — Mesure d'audience Matomo.
            'matomo_enabled',
            'matomo_url',
            'matomo_site_id',
            'inscription_url_externe',
            'taille_max_document_mo',
            'cgu_texte',
        ]
        extra_kwargs = {
            'matomo_url': {'validators': [URLValidator(schemes=['http', 'https'])]},
            'inscription_url_externe': {'validators': [URLValidator(schemes=['http', 'https'])]},
        }

    def validate_cgu_texte(self, value: str) -> str:
        """#746 — Des CGU vides ne pourraient pas être acceptées."""
        if not value.strip():
            raise serializers.ValidationError(_("Le texte des CGU ne peut pas être vide."))
        return value

    def update(self, instance, validated_data):
        """#746 — Modifier le texte des CGU en publie une nouvelle version."""
        texte = validated_data.get('cgu_texte')
        if texte is not None and texte.strip() != instance.cgu_texte.strip():
            validated_data['cgu_version'] = timezone.now()
        return super().update(instance, validated_data)

    def validate_matomo_url(self, value: str) -> str:
        """Sans « / » final : le frontend compose <url>/matomo.js."""
        return value.rstrip('/')

    def validate(self, attrs):
        """#670 — Activer Matomo sans serveur ni site chargerait un traceur muet."""
        instance = self.instance
        enabled = attrs.get('matomo_enabled', instance.matomo_enabled if instance else False)
        if enabled:
            url = attrs.get('matomo_url', instance.matomo_url if instance else '')
            site_id = attrs.get('matomo_site_id', instance.matomo_site_id if instance else '')
            if not url or not site_id:
                raise serializers.ValidationError({
                    'matomo_enabled': _(
                        "Renseignez l'URL du serveur et l'identifiant du site "
                        "Matomo avant d'activer la mesure d'audience."
                    )
                })
        return attrs


class ModuleSerializer(serializers.ModelSerializer):
    """
    Serializer complet pour le modele Module.
    """

    color_display = serializers.CharField(
        source='get_color_display',
        read_only=True
    )
    module_type_display = serializers.CharField(
        source='get_module_type_display',
        read_only=True
    )
    image_source_display = serializers.CharField(
        source='get_image_source_display',
        read_only=True
    )
    container_status_display = serializers.CharField(
        source='get_container_status_display',
        read_only=True
    )
    access_mode_display = serializers.CharField(
        source='get_access_mode_display',
        read_only=True
    )

    class Meta:
        model = Module
        fields = [
            'id',
            'code',
            'name',
            'description',
            'icon',
            'color',
            'color_display',
            'route',
            'requires_access',
            'access_mode',
            'access_mode_display',
            'is_active',
            'display_order',
            'module_type',
            'module_type_display',
            'image_source',
            'image_source_display',
            'image_ref',
            'container_name',
            'container_port',
            'container_status',
            'container_status_display',
            'module_version',
            'last_error',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id', 'container_name', 'container_status', 'last_error', 'created_at', 'updated_at',
        ]


class ModuleListSerializer(serializers.ModelSerializer):
    """
    Serializer simplifie pour les listes de modules.
    Utilise par le frontend pour afficher les tuiles.
    """

    class Meta:
        model = Module
        fields = [
            'id',
            'code',
            'name',
            'description',
            'icon',
            'color',
            'route',
            'requires_access',
            'access_mode',
            'display_order',
            'module_type',
            'container_status',
            'module_version',
        ]


class ModuleCreateUpdateSerializer(serializers.ModelSerializer):
    """
    Serializer pour la creation et mise a jour des modules.
    """

    class Meta:
        model = Module
        fields = [
            'code',
            'name',
            'description',
            'icon',
            'color',
            'route',
            'requires_access',
            'access_mode',
            'is_active',
            'display_order',
        ]

    def validate_code(self, value):
        """Valide que le code est en minuscules et sans espaces."""
        code = value.lower().strip().replace(' ', '_')
        return code

    def validate_route(self, value):
        """Valide que la route commence par /."""
        if not value.startswith('/'):
            value = '/' + value
        return value


class DockerStatusSerializer(serializers.Serializer):
    """État de disponibilité du démon Docker pour les modules externes."""

    available = serializers.BooleanField()
    docker_version = serializers.CharField(allow_blank=True)
    api_version = serializers.CharField(allow_blank=True)
    allowed_registries = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        default=list,
    )
    message = serializers.CharField()


class DockerLocalImageSerializer(serializers.Serializer):
    """Métadonnées extraites d'une image Docker locale portant des labels CICADA."""

    image_ref = serializers.CharField()
    has_cicada_labels = serializers.BooleanField()
    code = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    version = serializers.CharField(allow_blank=True)
    icon = serializers.CharField()
    color = serializers.CharField()
    port = serializers.IntegerField()
    requires_access = serializers.BooleanField()
    access_mode = serializers.CharField(required=False, default=Module.ACCESS_MODE_MODULE)
    database = serializers.CharField(required=False, allow_blank=True)
    storage = serializers.CharField(required=False, allow_blank=True)
    memory_mb = serializers.IntegerField(required=False)
    cpus = serializers.FloatField(required=False)
    size_mb = serializers.FloatField(required=False)
    image_id = serializers.CharField(required=False, allow_blank=True)
    in_use = serializers.BooleanField(required=False, default=False)
    installed_module_id = serializers.IntegerField(required=False, allow_null=True)
    installed_module_name = serializers.CharField(required=False, allow_blank=True, default='')


class DockerInspectRequestSerializer(serializers.Serializer):
    """Demande d'inspection d'une image Docker (locale ou téléchargée depuis un registre autorisé)."""

    image_ref = serializers.CharField(max_length=255)
    pull = serializers.BooleanField(required=False, default=False)


class DockerInstallModuleSerializer(serializers.Serializer):
    """
    Installation d'un module externe à partir d'une image Docker (locale ou GHCR).
    En mode GHCR (installation en un clic depuis le catalogue), les métadonnées
    peuvent être omises et sont déduites des labels OCI de l'image téléchargée.
    """

    image_source = serializers.ChoiceField(
        choices=Module.IMAGE_SOURCES,
        default=Module.IMAGE_SOURCE_LOCAL,
    )
    image_ref = serializers.CharField(max_length=255)
    code = serializers.RegexField(
        regex=r'^[a-z][a-z0-9_-]{1,49}$',
        max_length=50,
        required=False,
        error_messages={
            'invalid': _(
                "Le code doit commencer par une lettre minuscule et ne contenir que "
                "des lettres minuscules, chiffres, tirets ou tirets bas (2 à 50 caractères)."
            )
        },
    )
    name = serializers.CharField(max_length=100, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    icon = serializers.RegexField(
        regex=r'^fi-rr-[a-z0-9-]+$',
        max_length=100,
        required=False,
    )
    color = serializers.ChoiceField(
        choices=[('primary', 'primary'), ('salmon', 'salmon'), ('terra-cotta', 'terra-cotta'), ('yellow', 'yellow')],
        required=False,
    )
    container_port = serializers.IntegerField(min_value=1, max_value=65535, required=False)
    module_version = serializers.CharField(max_length=50, required=False, allow_blank=True)
    requires_access = serializers.BooleanField(required=False)
    access_mode = serializers.ChoiceField(
        choices=Module.ACCESS_MODES,
        required=False,
    )
    auto_start = serializers.BooleanField(default=True)

    def validate_image_source(self, value):
        if value not in (Module.IMAGE_SOURCE_LOCAL, Module.IMAGE_SOURCE_GHCR, Module.IMAGE_SOURCE_URL):
            raise serializers.ValidationError(
                _("Source d'image Docker non reconnue.")
            )
        return value

    def validate_code(self, value):
        if value and Module.objects.filter(code=value).exists():
            raise serializers.ValidationError(
                _("Un module portant le code « %(code)s » existe déjà.") % {'code': value}
            )
        return value

    def validate(self, attrs):
        source = attrs.get('image_source', Module.IMAGE_SOURCE_LOCAL)
        if source == Module.IMAGE_SOURCE_LOCAL:
            erreurs = {}
            if not attrs.get('code'):
                erreurs['code'] = _("Ce champ est obligatoire pour une image locale.")
            if not attrs.get('name'):
                erreurs['name'] = _("Ce champ est obligatoire pour une image locale.")
            if erreurs:
                raise serializers.ValidationError(erreurs)
        return attrs


class DockerCatalogCategorySerializer(serializers.Serializer):
    id = serializers.CharField()
    label = serializers.CharField()


class DockerCatalogArchiveSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    url = serializers.CharField()
    sha256_url = serializers.CharField(allow_blank=True, required=False)
    size_bytes = serializers.IntegerField(allow_null=True, required=False)


class DockerCatalogReleaseSerializer(serializers.Serializer):
    version = serializers.CharField()
    tag = serializers.CharField(allow_blank=True, required=False)
    published_at = serializers.CharField(allow_null=True, required=False)
    image_ref = serializers.CharField()
    release_url = serializers.CharField(allow_blank=True, required=False)
    archive_url = serializers.CharField(allow_blank=True, required=False)
    archive_name = serializers.CharField(allow_blank=True, required=False)
    archive_sha256_url = serializers.CharField(allow_blank=True, required=False)
    archive_size_bytes = serializers.IntegerField(allow_null=True, required=False)


class DockerCatalogModuleSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    version = serializers.CharField()
    published_at = serializers.CharField(allow_null=True, required=False)
    official = serializers.BooleanField()
    category = serializers.CharField()
    category_label = serializers.CharField(allow_blank=True)
    maintainer = serializers.CharField(allow_blank=True)
    license = serializers.CharField(allow_blank=True)
    min_cicada_version = serializers.CharField(allow_blank=True)
    highlights = serializers.ListField(child=serializers.CharField(), required=False)
    repository_url = serializers.CharField(allow_blank=True)
    release_url = serializers.CharField(allow_blank=True)
    image_ref = serializers.CharField()
    registry_prefix = serializers.CharField()
    registry_trusted = serializers.BooleanField()
    archive = DockerCatalogArchiveSerializer(allow_null=True, required=False)
    releases = DockerCatalogReleaseSerializer(many=True, required=False)
    icon = serializers.CharField()
    color = serializers.CharField()
    port = serializers.IntegerField()
    requires_access = serializers.BooleanField()
    access_mode = serializers.CharField()
    database = serializers.CharField(allow_blank=True)
    storage = serializers.CharField(allow_blank=True)
    memory = serializers.CharField(allow_blank=True)
    cpus = serializers.CharField(allow_blank=True)
    installed = serializers.BooleanField()
    installed_module_id = serializers.IntegerField(allow_null=True)
    installed_version = serializers.CharField(allow_blank=True)
    installed_image_ref = serializers.CharField(allow_blank=True)
    update_available = serializers.BooleanField()


class DockerCatalogResponseSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    catalog_url = serializers.CharField(allow_blank=True)
    generated_at = serializers.CharField(allow_null=True, required=False)
    registries_locked = serializers.BooleanField()
    categories = DockerCatalogCategorySerializer(many=True)
    modules = DockerCatalogModuleSerializer(many=True)


class DockerAllowedRegistriesSerializer(serializers.Serializer):
    locked = serializers.BooleanField()
    system_registries = serializers.ListField(child=serializers.CharField())
    extra_registries = serializers.ListField(child=serializers.CharField())
    effective_registries = serializers.ListField(child=serializers.CharField())


class DockerAllowedRegistryMutationSerializer(serializers.Serializer):
    registry = serializers.CharField(max_length=200)


class DockerUpdateModuleSerializer(serializers.Serializer):
    """Mise à jour d'un module Docker existant sans perte de données PostgreSQL."""

    image_ref = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    pull = serializers.BooleanField(default=False)


class DockerLogsResponseSerializer(serializers.Serializer):
    """Journaux récents du conteneur d'un module Docker."""

    container_name = serializers.CharField()
    logs = serializers.CharField(allow_blank=True)


class DockerStorageUsageSerializer(serializers.Serializer):
    """Empreinte disque (PostgreSQL + volume Docker) d'un module externe."""

    code = serializers.CharField()
    db_size_bytes = serializers.IntegerField()
    db_size_mb = serializers.FloatField()
    volume_size_bytes = serializers.IntegerField(allow_null=True)
    volume_size_mb = serializers.FloatField(allow_null=True)
    total_size_bytes = serializers.IntegerField()
    total_size_mb = serializers.FloatField()
    warn_mb = serializers.IntegerField()
    quota_mb = serializers.IntegerField()
    warn_exceeded = serializers.BooleanField()
    quota_exceeded = serializers.BooleanField()


class ModuleLaunchSessionResponseSerializer(serializers.Serializer):
    """Session de proxy inverse ouverte pour afficher un module Docker."""

    proxy_url = serializers.CharField()
    module_code = serializers.CharField()
    expires_in = serializers.IntegerField()
    module_origin = serializers.CharField(required=False, allow_blank=True, default='')
    bootstrap_url = serializers.CharField(required=False, allow_blank=True, default='')
    bootstrap_ticket = serializers.CharField(required=False, allow_blank=True, default='')


# =============================================================================
# ErrorLog Serializers
# =============================================================================

class ErrorLogListSerializer(serializers.ModelSerializer):
    """
    Serializer pour la liste des logs d'erreur.
    Version simplifiee pour le tableau.
    """

    user_name = serializers.SerializerMethodField()
    acknowledged_by_name = serializers.SerializerMethodField()
    level_display = serializers.CharField(source='get_level_display', read_only=True)

    class Meta:
        model = ErrorLog
        fields = [
            'id',
            'level',
            'level_display',
            'message',
            'logger_name',
            'correlation_id',
            'user',
            'user_name',
            'path',
            'method',
            'exception_type',
            'acknowledged',
            'acknowledged_by',
            'acknowledged_by_name',
            'acknowledged_at',
            'created_at',
        ]
        read_only_fields = fields

    def get_user_name(self, obj) -> str | None:
        if obj.user:
            return f"{obj.user.prenom_role or ''} {obj.user.nom_role or ''}".strip() or obj.user.email
        return None

    def get_acknowledged_by_name(self, obj) -> str | None:
        if obj.acknowledged_by:
            return f"{obj.acknowledged_by.prenom_role or ''} {obj.acknowledged_by.nom_role or ''}".strip() or obj.acknowledged_by.email
        return None


class ErrorLogDetailSerializer(serializers.ModelSerializer):
    """
    Serializer complet pour le detail d'un log d'erreur.
    Inclut le stack trace et le contexte.
    """

    user_name = serializers.SerializerMethodField()
    user_email = serializers.SerializerMethodField()
    acknowledged_by_name = serializers.SerializerMethodField()
    level_display = serializers.CharField(source='get_level_display', read_only=True)

    class Meta:
        model = ErrorLog
        fields = [
            'id',
            'level',
            'level_display',
            'message',
            'logger_name',
            'correlation_id',
            'user',
            'user_name',
            'user_email',
            'path',
            'method',
            'exception_type',
            'stack_trace',
            'context',
            'acknowledged',
            'acknowledged_by',
            'acknowledged_by_name',
            'acknowledged_at',
            'created_at',
        ]
        read_only_fields = fields

    def get_user_name(self, obj) -> str | None:
        if obj.user:
            return f"{obj.user.prenom_role or ''} {obj.user.nom_role or ''}".strip() or obj.user.email
        return None

    def get_user_email(self, obj) -> str | None:
        if obj.user:
            return obj.user.email
        return None

    def get_acknowledged_by_name(self, obj) -> str | None:
        if obj.acknowledged_by:
            return f"{obj.acknowledged_by.prenom_role or ''} {obj.acknowledged_by.nom_role or ''}".strip() or obj.acknowledged_by.email
        return None


class ErrorLogStatsSerializer(serializers.Serializer):
    """Serializer pour les statistiques des logs d'erreur."""

    total = serializers.IntegerField()
    unacknowledged = serializers.IntegerField()
    by_level = serializers.DictField(child=serializers.IntegerField())
    by_day = serializers.ListField(child=serializers.DictField())


# =============================================================================
# ActivityLog Serializers
# =============================================================================

class ActivityLogListSerializer(serializers.ModelSerializer):
    """
    Serializer pour la liste des logs d'activite.
    Optimise pour la timeline avec informations essentielles.
    """

    entity_type_display = serializers.CharField(
        source='get_entity_type_display',
        read_only=True
    )
    action_display = serializers.CharField(
        source='get_action_display',
        read_only=True
    )

    # Relations simplifiees
    related_site_name = serializers.SerializerMethodField()
    related_site_slug = serializers.SerializerMethodField()
    related_plan_name = serializers.SerializerMethodField()
    related_organisme_name = serializers.SerializerMethodField()
    related_user_name = serializers.SerializerMethodField()

    class Meta:
        model = ActivityLog
        fields = [
            'id',
            'entity_type',
            'entity_type_display',
            'entity_id',
            'entity_name',
            'actor_name',
            'action',
            'action_display',
            'description',
            'related_site',
            'related_site_name',
            'related_site_slug',
            'related_plan',
            'related_plan_name',
            'related_organisme',
            'related_organisme_name',
            'related_user',
            'related_user_name',
            'visibility',
            'created_at',
        ]
        read_only_fields = fields

    def get_related_site_name(self, obj) -> str | None:
        if obj.related_site:
            return obj.related_site.nom_site
        return None

    def get_related_site_slug(self, obj) -> str | None:
        if obj.related_site:
            return obj.related_site.slug
        return None

    def get_related_plan_name(self, obj) -> str | None:
        if obj.related_plan:
            return obj.related_plan.nom
        return None

    def get_related_organisme_name(self, obj) -> str | None:
        if obj.related_organisme:
            return obj.related_organisme.nom_organisme
        return None

    def get_related_user_name(self, obj) -> str | None:
        if obj.related_user:
            return obj.related_user.get_full_name() or obj.related_user.email
        return None


class ActivityLogDetailSerializer(serializers.ModelSerializer):
    """
    Serializer complet pour le detail d'une activite.
    Inclut les changements et metadonnees.
    """

    entity_type_display = serializers.CharField(
        source='get_entity_type_display',
        read_only=True
    )
    action_display = serializers.CharField(
        source='get_action_display',
        read_only=True
    )
    visibility_display = serializers.CharField(
        source='get_visibility_display',
        read_only=True
    )

    # Relations simplifiees
    related_site_name = serializers.SerializerMethodField()
    related_site_slug = serializers.SerializerMethodField()
    related_plan_name = serializers.SerializerMethodField()
    related_organisme_name = serializers.SerializerMethodField()
    related_user_name = serializers.SerializerMethodField()
    actor_email = serializers.SerializerMethodField()

    class Meta:
        model = ActivityLog
        fields = [
            'id',
            'entity_type',
            'entity_type_display',
            'entity_id',
            'entity_name',
            'actor',
            'actor_name',
            'actor_email',
            'action',
            'action_display',
            'description',
            'related_site',
            'related_site_name',
            'related_site_slug',
            'related_plan',
            'related_plan_name',
            'related_organisme',
            'related_organisme_name',
            'related_user',
            'related_user_name',
            'changes',
            'metadata',
            'visibility',
            'visibility_display',
            'created_at',
        ]
        read_only_fields = fields

    def get_related_site_name(self, obj) -> str | None:
        if obj.related_site:
            return obj.related_site.nom_site
        return None

    def get_related_site_slug(self, obj) -> str | None:
        if obj.related_site:
            return obj.related_site.slug
        return None

    def get_related_plan_name(self, obj) -> str | None:
        if obj.related_plan:
            return obj.related_plan.nom
        return None

    def get_related_organisme_name(self, obj) -> str | None:
        if obj.related_organisme:
            return obj.related_organisme.nom_organisme
        return None

    def get_related_user_name(self, obj) -> str | None:
        if obj.related_user:
            return obj.related_user.get_full_name() or obj.related_user.email
        return None

    def get_actor_email(self, obj) -> str | None:
        if obj.actor:
            return obj.actor.email
        return None


class ActivityLogStatsSerializer(serializers.Serializer):
    """Serializer pour les statistiques des logs d'activite."""

    total = serializers.IntegerField()
    by_type = serializers.DictField(child=serializers.IntegerField())
    by_action = serializers.DictField(child=serializers.IntegerField())
    by_day = serializers.ListField(child=serializers.DictField())
