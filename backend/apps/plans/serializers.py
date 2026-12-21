"""
Serializers pour l'API REST Plans de Gestion.
"""
from django.db import transaction
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from drf_spectacular.types import OpenApiTypes
from django.contrib.gis.serializers.geojson import Serializer as GeoJSONSerializer
from django.core.files.uploadedfile import InMemoryUploadedFile, TemporaryUploadedFile
from django.utils.translation import gettext_lazy as _

from apps.core.models import SiteConfiguration
from .models import PlanGestion, CorSitePg, CorPgFichier, CorRolePlan
from apps.users.serializers import RoleBasicSerializer, SiteBasicSerializer


class CorSitePgSerializer(serializers.ModelSerializer):
    """Serializer pour les relations Site-Plan de Gestion."""

    site = SiteBasicSerializer(read_only=True)
    site_id = serializers.IntegerField(write_only=True, source='site.id_site')

    class Meta:
        model = CorSitePg
        fields = [
            'id', 'site', 'site_id', 'rang', 'commentaire',
            'date_association'
        ]
        read_only_fields = ['id', 'date_association']


# ---------------------------------------------------------------------------
# Schémas documentaires (OpenAPI) des SerializerMethodField composites
# ---------------------------------------------------------------------------

class PersonneResumeSerializer(serializers.Serializer):
    """Référent ou membre d'un plan (forme réduite)."""
    id_role = serializers.IntegerField()
    email = serializers.EmailField()
    nom_role = serializers.CharField(allow_null=True)
    prenom_role = serializers.CharField(allow_null=True)
    nom_complet = serializers.CharField()


class MembreResumeSerializer(PersonneResumeSerializer):
    referent = serializers.BooleanField()


class OrganismeResumeSerializer(serializers.Serializer):
    id_organisme = serializers.IntegerField()
    nom_organisme = serializers.CharField()


class OrganismeGestionnaireSerializer(OrganismeResumeSerializer):
    type_organisme_code = serializers.CharField(allow_null=True)


class OrganismeSiteSerializer(OrganismeGestionnaireSerializer):
    principal = serializers.BooleanField()


class PlanSiteResumeSerializer(serializers.Serializer):
    id_site = serializers.IntegerField()
    nom_site = serializers.CharField()


class VersionChainItemSerializer(serializers.Serializer):
    """Maillon de la chaîne de versions (`PlanGestion.get_version_chain()`)."""
    id_pg = serializers.IntegerField()
    nom = serializers.CharField()
    slug = serializers.CharField()
    version = serializers.CharField()
    statut = serializers.CharField()
    rang = serializers.IntegerField(allow_null=True)
    annee_debut = serializers.IntegerField(allow_null=True)
    annee_fin = serializers.IntegerField(allow_null=True)
    annees_extension = serializers.IntegerField()
    en_revision = serializers.BooleanField()
    is_mi_parcours = serializers.BooleanField()
    next_rang_plan_id = serializers.IntegerField(allow_null=True)
    type_document = serializers.CharField(allow_null=True)
    type_document_mnemonique = serializers.CharField(allow_null=True)
    is_current = serializers.BooleanField()
    type_site_mnemonique = serializers.CharField(allow_null=True, required=False)


class CorPgFichierSerializer(serializers.ModelSerializer):
    """Serializer pour les fichiers de Plans de Gestion."""

    fichier = serializers.FileField(write_only=True, required=False)
    file_size_human = serializers.SerializerMethodField()
    is_image = serializers.SerializerMethodField()
    is_document = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()

    class Meta:
        model = CorPgFichier
        fields = [
            'id', 'uuid_public', 'plan_de_gestion', 'nom_fichier', 'chemin_fichier', 'fichier', 'url',
            'type_fichier', 'titre', 'description', 'auteur', 'public',
            'ordre_affichage', 'taille_fichier', 'file_size_human', 'extension',
            'is_image', 'is_document', 'date_upload', 'date_document'
        ]
        read_only_fields = [
            'id', 'chemin_fichier', 'taille_fichier', 'extension',
            'date_upload'
        ]

    def validate_nom_fichier(self, value):
        """Un nom, jamais un chemin : ni séparateur, ni caractère de contrôle
        (il sert aussi à nommer la copie du fichier à la duplication)."""
        import os
        import re
        nom = os.path.basename((value or '').replace('\\', '/'))
        nom = re.sub(r'[\x00-\x1f\x7f]', '', nom).strip()
        if value and not nom or nom in ('.', '..'):
            raise serializers.ValidationError(_("Nom de fichier invalide."))
        return nom[:255]

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_file_size_human(self, obj):
        """Retourne la taille du fichier en format lisible."""
        if obj.taille_fichier:
            size = obj.taille_fichier
            for unit in ['B', 'KB', 'MB', 'GB']:
                if size < 1024:
                    return f"{size:.1f} {unit}"
                size /= 1024
            return f"{size:.1f} TB"
        return None

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_image(self, obj):
        """Vérifie si le fichier est une image."""
        if obj.extension:
            ext = obj.extension.lower().lstrip('.')
            return ext in ['jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp', 'svg']
        return False

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_document(self, obj):
        """Vérifie si le fichier est un document."""
        if obj.extension:
            ext = obj.extension.lower().lstrip('.')
            return ext in ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods']
        return False
    
    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_url(self, obj):
        """URL de téléchargement du fichier."""
        if obj.chemin_fichier:
            return f"/media/plans/{obj.plan_de_gestion.id_pg}/{obj.nom_fichier}"
        return None
    
    def validate_fichier(self, value):
        """#745 — Taille maximale réglée par l'administrateur de l'instance."""
        return SiteConfiguration.verifier_taille_document(value)

    @transaction.atomic
    def create(self, validated_data):
        """Créer un fichier avec upload."""
        fichier = validated_data.pop('fichier', None)
        instance = super().create(validated_data)
        
        if fichier:
            instance.handle_file_upload(fichier)
        
        return instance


def refuser_sites_archives(sites_ids, plan=None):
    """#961 — un site archivé ne reçoit plus de plan.

    Un plan qui le porte déjà le garde (ses plans restent modifiables comme
    avant) : seuls les sites **ajoutés** sont contrôlés.
    """
    from apps.users.models import Site
    deja = set()
    if plan is not None:
        deja = set(CorSitePg.objects.filter(plan_de_gestion=plan).values_list('site_id', flat=True))
    archives = list(
        Site.objects.filter(id_site__in=set(sites_ids) - deja, date_fin__isnull=False)
        .order_by('nom_site').values_list('nom_site', flat=True))
    if archives:
        raise serializers.ValidationError({'sites_ids': [_(
            "Site archivé : %(noms)s. Un site archivé ne se rattache plus à un plan de gestion."
        ) % {'noms': ', '.join(archives)}]})


class PlanSiteListSerializer(serializers.ModelSerializer):
    """Serializer simplifié pour les sites dans la liste des plans."""
    id_site = serializers.IntegerField(source='site.id_site')
    nom_site = serializers.CharField(source='site.nom_site')
    slug = serializers.SlugField(source='site.slug', read_only=True)
    type_site_label = serializers.SerializerMethodField()
    type_site_mnemonique = serializers.SerializerMethodField()
    current_user_has_access = serializers.SerializerMethodField()
    organismes = serializers.SerializerMethodField()
    # #961 — date de fin d'un site archivé, vide pour un site en cours
    archive_depuis = serializers.DateField(source='site.date_fin', read_only=True, allow_null=True)

    class Meta:
        model = CorSitePg
        fields = ['id_site', 'nom_site', 'slug', 'type_site_label', 'type_site_mnemonique',
                  'rang', 'current_user_has_access', 'organismes', 'archive_depuis']

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_type_site_label(self, obj):
        """Récupérer le label du type de site depuis la nomenclature."""
        if obj.site and obj.site.id_type_site:
            return obj.site.id_type_site.label
        return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_type_site_mnemonique(self, obj):
        """Mnémonique du type de site (#281, pour contextualiser le badge d'extension)."""
        if obj.site and obj.site.id_type_site:
            return obj.site.id_type_site.mnemonique
        return None

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_current_user_has_access(self, obj):
        """Vérifie si l'utilisateur courant a accès au site.

        Retourne True uniquement pour l'accès direct (CorRoleSite),
        via organisme (CorOgSite), ou global (super_admin /
        rédacteur principal). L'appartenance à un plan de gestion
        qui couvre le site ne donne pas accès au site : dans ce cas
        le front affiche le site verrouillé avec un bouton
        « Se lier au site ».
        """
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return False
        return request.user.has_access_to_site(obj.site)

    @extend_schema_field(OrganismeSiteSerializer(many=True))
    def get_organismes(self, obj):
        """Retourne les organismes liés au site via CorOgSite."""
        from apps.users.models import CorOgSite
        return [
            {
                'id_organisme': cor.uuid_og.id_organisme,
                'nom_organisme': cor.uuid_og.nom_organisme if cor.uuid_og else '',
                'principal': cor.principal,
                'type_organisme_code': cor.uuid_og.id_type_organisme.cd_nomenclature if cor.uuid_og and cor.uuid_og.id_type_organisme else None,
            }
            for cor in CorOgSite.objects.filter(id_site=obj.site).select_related('uuid_og', 'uuid_og__id_type_organisme')
        ]


class PlanReferentListSerializer(serializers.ModelSerializer):
    """Serializer simplifié pour les référents dans la liste des plans."""
    nom_complet = serializers.CharField(source='get_full_name', read_only=True)

    class Meta:
        model = None  # Will be set to Role
        fields = ['id_role', 'email', 'nom_role', 'prenom_role', 'nom_complet']


# Set the model after import to avoid circular imports
from apps.users.models import Role
PlanReferentListSerializer.Meta.model = Role


class CorRolePlanSerializer(serializers.ModelSerializer):
    """Serializer pour les relations Utilisateur-Plan de Gestion (membres et référents)."""

    id_role = serializers.IntegerField(source='id_role.id_role', read_only=True)
    email = serializers.EmailField(source='id_role.email', read_only=True)
    nom_role = serializers.CharField(source='id_role.nom_role', read_only=True)
    prenom_role = serializers.CharField(source='id_role.prenom_role', read_only=True)
    nom_complet = serializers.CharField(source='id_role.get_full_name', read_only=True)
    # #714 — marqué « Rédacteur externe » dans la liste des utilisateurs du plan.
    is_redacteur_externe = serializers.BooleanField(source='id_role.is_redacteur', read_only=True)

    class Meta:
        model = CorRolePlan
        fields = [
            'id_role', 'email', 'nom_role', 'prenom_role', 'nom_complet',
            'referent', 'is_redacteur_externe', 'date_association', 'commentaire'
        ]


class PlanSiteMinimalSerializer(serializers.ModelSerializer):
    """Serializer minimal pour les sites dans la liste des plans (pas d'organismes ni access check)."""
    id_site = serializers.IntegerField(source='site.id_site')
    nom_site = serializers.CharField(source='site.nom_site')
    type_site_mnemonique = serializers.CharField(
        source='site.id_type_site.mnemonique', read_only=True, allow_null=True
    )
    archive_depuis = serializers.DateField(source='site.date_fin', read_only=True, allow_null=True)

    class Meta:
        model = CorSitePg
        fields = ['id_site', 'nom_site', 'type_site_mnemonique', 'archive_depuis']


class PlanGestionListSerializer(serializers.ModelSerializer):
    """Serializer léger pour la liste des Plans de Gestion.

    Optimisé pour le chargement rapide : pas d'organismes imbriqués,
    pas de vérification d'accès par site, juste les IDs nécessaires
    au filtrage côté frontend.
    """

    statut_display = serializers.CharField(source='get_statut_display', read_only=True)
    validation_step_display = serializers.CharField(source='get_validation_step_display', read_only=True, allow_null=True)
    is_in_csrpn_workflow = serializers.SerializerMethodField()
    is_extended = serializers.SerializerMethodField()
    is_in_revision = serializers.SerializerMethodField()
    is_mid_term = serializers.SerializerMethodField()
    has_draft_child = serializers.SerializerMethodField()
    can_create_modification = serializers.SerializerMethodField()

    # Version chain fields
    plan_parent_id = serializers.IntegerField(source='plan_parent.id_pg', read_only=True, allow_null=True)
    type_document_display = serializers.CharField(source='id_type_document.label', read_only=True, allow_null=True)
    children_count = serializers.IntegerField(read_only=True)
    next_rang_plan_id = serializers.IntegerField(source='next_rang_plan.id_pg', read_only=True, allow_null=True)
    next_rang_plan_slug = serializers.SlugField(source='next_rang_plan.slug', read_only=True, allow_null=True)
    enjeux_count = serializers.IntegerField(read_only=True)

    # Nested — minimal
    sites = PlanSiteMinimalSerializer(many=True, read_only=True)
    referents = serializers.SerializerMethodField()
    membres = serializers.SerializerMethodField()

    class Meta:
        model = PlanGestion
        fields = [
            'id_pg', 'nom', 'slug', 'statut', 'statut_display', 'rang', 'version',
            'validation_step', 'validation_step_display', 'is_in_csrpn_workflow',
            'annee_debut', 'annee_fin', 'annees_extension', 'is_extended',
            'en_revision', 'is_in_revision',
            'is_mi_parcours', 'is_mid_term',
            'has_draft_child', 'can_create_modification',
            'next_rang_plan_id', 'next_rang_plan_slug',
            'plan_parent_id', 'type_document_display', 'children_count', 'enjeux_count',
            'sites', 'referents', 'membres',
        ]

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_extended(self, obj):
        return obj.is_extended()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_in_revision(self, obj):
        return obj.is_in_revision()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_mid_term(self, obj):
        return obj.is_mid_term()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_in_csrpn_workflow(self, obj):
        return obj.is_in_csrpn_workflow()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_has_draft_child(self, obj):
        return obj.has_draft_child()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_can_create_modification(self, obj):
        return obj.can_have_new_draft_child()

    @extend_schema_field(PersonneResumeSerializer(many=True))
    def get_referents(self, obj):
        return [
            {
                'id_role': r.id_role,
                'email': r.email,
                'nom_role': r.nom_role,
                'prenom_role': r.prenom_role,
                'nom_complet': r.get_full_name(),
            }
            for r in obj.referents.all()
        ]

    @extend_schema_field(MembreResumeSerializer(many=True))
    def get_membres(self, obj):
        return [
            {
                'id_role': m.id_role.id_role,
                'email': m.id_role.email,
                'nom_role': m.id_role.nom_role,
                'prenom_role': m.id_role.prenom_role,
                'nom_complet': m.id_role.get_full_name(),
                'referent': m.referent,
                'is_redacteur_externe': m.id_role.is_redacteur(),
            }
            for m in obj.membres.all()
        ]


def valider_champs_additionnels(serializer, data):
    """
    Contrôle les champs additionnels d'un plan (#126) et range dans `data` le
    JSON complet à enregistrer.

    À la création, ils sont toujours contrôlés (un champ obligatoire l'est même
    si le client n'envoie rien). En modification, seulement s'ils sont
    envoyés : un PATCH d'un autre champ ne doit pas échouer sur un champ
    obligatoire ajouté depuis.
    """
    from apps.core import champs_additionnels as regles

    plan = serializer.instance
    if plan is not None and 'champs_additionnels' not in data:
        return data
    try:
        data['champs_additionnels'] = regles.valider(
            'plan', data.get('champs_additionnels'),
            plan.champs_additionnels if plan is not None else None,
        )
    except regles.ErreursChamps as erreur:
        raise serializers.ValidationError({'champs_additionnels': erreur.erreurs})
    return data


class PlanGestionDetailSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour les Plans de Gestion."""

    # #645 — Référence transmise aux applications tierces (GED). Calculée,
    # donc déclarée explicitement : ce n'est pas un champ du modèle.
    reference = serializers.CharField(read_only=True)

    # #126 — Valeurs des champs additionnels définis par l'instance, contrôlées
    # par `valider_champs_additionnels`, et les mêmes prêtes à afficher
    # (libellé du champ, libellé du choix d'une liste, date en clair).
    champs_additionnels = serializers.JSONField(required=False)
    champs_additionnels_affiches = serializers.SerializerMethodField()

    # Relations - use simplified serializers for frontend compatibility
    sites = PlanSiteListSerializer(many=True, read_only=True)
    fichiers = CorPgFichierSerializer(many=True, read_only=True)
    referents = PlanReferentListSerializer(many=True, read_only=True)
    membres = CorRolePlanSerializer(many=True, read_only=True)

    # Champs calculés
    periode_gestion = serializers.CharField(source='get_periode_gestion', read_only=True)
    is_multi_sites = serializers.BooleanField(read_only=True)
    organismes_gestionnaires = serializers.SerializerMethodField()
    sites_list = serializers.SerializerMethodField()

    # #250 : éligibilité à l'extension de durée. Vrai si :
    #   - statut ∈ EXTENDABLE_STATUSES (valide / modifie / mi_parcours)
    #   - annees_extension == 0 (pas déjà étendu)
    #   - annee_fin renseignée
    #   - année courante ∈ [annee_fin - 1, annee_fin + 2]
    peut_etre_etendu = serializers.SerializerMethodField()
    annee_fin_effective = serializers.SerializerMethodField()
    is_extended = serializers.SerializerMethodField()
    is_in_revision = serializers.SerializerMethodField()
    is_mid_term = serializers.SerializerMethodField()
    is_in_csrpn_workflow = serializers.SerializerMethodField()
    has_draft_child = serializers.SerializerMethodField()
    can_create_modification = serializers.SerializerMethodField()
    # #740 — volet Suivis : lecture (utilisateurs liés au plan) / saisie (référents, gestionnaires)
    peut_voir_suivis = serializers.SerializerMethodField()
    peut_saisir_suivis = serializers.SerializerMethodField()
    peut_exporter = serializers.SerializerMethodField()
    peut_gerer = serializers.SerializerMethodField()
    # #803 — version du même rang qui porte désormais le suivi de ce plan
    suivi_poursuivi_dans = serializers.SerializerMethodField()
    # Brouillon d'une nouvelle version : la version en vigueur qui porte le
    # suivi jusqu'à la validation (ses pages de suivi y renvoient).
    suivi_en_vigueur_dans = serializers.SerializerMethodField()
    next_rang_plan_id = serializers.IntegerField(source='next_rang_plan.id_pg', read_only=True, allow_null=True)
    next_rang_plan_nom = serializers.CharField(source='next_rang_plan.nom', read_only=True, allow_null=True)
    next_rang_plan_slug = serializers.SlugField(source='next_rang_plan.slug', read_only=True, allow_null=True)

    # Champs display
    statut_display = serializers.CharField(source='get_statut_display', read_only=True)
    validation_step_display = serializers.CharField(source='get_validation_step_display', read_only=True, allow_null=True)
    evaluation_display = serializers.CharField(source='id_evaluation.label', read_only=True)
    redacteur_type_display = serializers.CharField(source='id_redacteur_type.label', read_only=True)

    # Version chain fields
    plan_parent_id = serializers.IntegerField(source='plan_parent.id_pg', read_only=True, allow_null=True)
    plan_parent_nom = serializers.CharField(source='plan_parent.nom', read_only=True, allow_null=True)
    plan_parent_slug = serializers.SlugField(source='plan_parent.slug', read_only=True, allow_null=True)
    plan_parent_rang = serializers.IntegerField(source='plan_parent.rang', read_only=True, allow_null=True)
    plan_parent_version = serializers.CharField(source='plan_parent.version', read_only=True, allow_null=True)
    type_document_display = serializers.CharField(source='id_type_document.label', read_only=True, allow_null=True)
    children_count = serializers.IntegerField(source='children.count', read_only=True)
    version_chain = serializers.SerializerMethodField()

    # Utilisateurs
    utilisateur_ajout = RoleBasicSerializer(source='id_utilisateur_ajout', read_only=True)
    utilisateur_maj = RoleBasicSerializer(source='id_utilisateur_maj', read_only=True)

    # IDs pour création/modification
    sites_ids = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)
    referents_ids = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)
    organismes_redacteurs_ids = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)
    # #739 — rédacteur principal parmi `organismes_redacteurs_ids` (null = aucun).
    # Absent : le premier de la liste.
    organisme_redacteur_principal_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)
    organismes_redacteurs_list = serializers.SerializerMethodField(read_only=True)

    def _suivi_access(self, obj, lecture):
        from .access import user_can_access_suivi
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated:
            return False
        return user_can_access_suivi(user, obj, lecture=lecture)

    @extend_schema_field(OpenApiTypes.BOOL)
    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_champs_additionnels_affiches(self, obj):
        from apps.core import champs_additionnels as regles
        return regles.presenter('plan', obj.champs_additionnels)

    def get_peut_voir_suivis(self, obj):
        """#740 — l'utilisateur consulte le volet Suivis (bilan, suivi des actions, tableau de bord)."""
        return self._suivi_access(obj, lecture=True)

    @extend_schema_field({
        'type': 'object', 'nullable': True,
        'properties': {
            'id_pg': {'type': 'integer'}, 'slug': {'type': 'string'},
            'nom': {'type': 'string'}, 'version': {'type': 'string'},
            'statut': {'type': 'string'},
        },
    })
    def get_suivi_poursuivi_dans(self, obj):
        """#803 — un seul suivi par rang : la version qui le porte, si ce n'est
        pas celle-ci (ses pages de suivi y renvoient, sa saisie est fermée)."""
        return self._version_resumee(obj.suivi_poursuivi_dans)

    @staticmethod
    def _version_resumee(version):
        if version is None:
            return None
        return {'id_pg': version.id_pg, 'slug': version.slug, 'nom': version.nom,
                'version': str(version.version), 'statut': version.statut}

    @extend_schema_field({
        'type': 'object', 'nullable': True,
        'properties': {
            'id_pg': {'type': 'integer'}, 'slug': {'type': 'string'},
            'nom': {'type': 'string'}, 'version': {'type': 'string'},
            'statut': {'type': 'string'},
        },
    })
    def get_suivi_en_vigueur_dans(self, obj):
        """Brouillon d'une nouvelle version au même rang : la version en vigueur
        qui porte le suivi jusqu'à la validation (#803). ``None`` sinon."""
        from .suivi_version import porteur_pendant_le_brouillon
        return self._version_resumee(porteur_pendant_le_brouillon(obj))

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_peut_saisir_suivis(self, obj):
        """#740 — l'utilisateur saisit les suivis (sinon : lecture seule)."""
        return self._suivi_access(obj, lecture=False)

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_peut_gerer(self, obj):
        """Gérer le plan (cycle de vie, documents, suppression) : `user_can_manage_plan`.
        L'interface s'y fie au lieu de déduire le droit du rôle."""
        from .access import user_can_manage_plan
        user = getattr(self.context.get('request'), 'user', None)
        return bool(user and user.is_authenticated and user_can_manage_plan(user, obj))

    def get_peut_exporter(self, obj):
        """Exports du plan (dont ceux du volet Suivis) : référents et gestionnaires."""
        from .access import user_can_export_plan
        user = getattr(self.context.get('request'), 'user', None)
        return bool(user and user.is_authenticated and user_can_export_plan(user, obj))

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_peut_etre_etendu(self, obj):
        """Indique si le plan peut donner lieu à une prolongation (#250 — refonte).

        Une prolongation crée un brouillon de version étendue. Elle est ouverte
        aux plans validés (valide / modifie) qui n'ont pas encore atteint le
        cumul maximum de 2 ans d'extension et qui n'ont pas déjà un brouillon
        enfant en cours. Couvre aussi la reconduction (+1 an) depuis une version
        étendue de 1 an déjà validée.
        """
        from datetime import date
        if obj.statut not in PlanGestion.EXTENDABLE_STATUSES:
            return False
        if (obj.annees_extension or 0) >= 2:
            return False
        if obj.has_draft_child() or obj.est_remplacee():  # #939
            return False
        if not obj.annee_fin:
            return False
        effective_end = obj.annee_fin + (obj.annees_extension or 0)
        current_year = date.today().year
        return effective_end - 1 <= current_year <= effective_end + 2

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_annee_fin_effective(self, obj):
        """Année de fin effective (annee_fin + annees_extension si étendu)."""
        return obj.annee_fin_effective

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_extended(self, obj):
        """#250 — Vrai si le plan a été prolongé (annees_extension > 0)."""
        return obj.is_extended()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_in_revision(self, obj):
        """#278 — Vrai si le plan est en cours de révision."""
        return obj.is_in_revision()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_mid_term(self, obj):
        """#276 — Vrai si cette version est l'évaluation mi-parcours du plan."""
        return obj.is_mid_term()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_in_csrpn_workflow(self, obj):
        """#277 — Vrai si le plan est dans le workflow CSRPN (validation_step renseigné)."""
        return obj.is_in_csrpn_workflow()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_has_draft_child(self, obj):
        """Vrai si le plan a déjà au moins un brouillon enfant.

        Utilisé côté frontend pour griser les actions « créer un nouveau
        brouillon » (duplicate, create-evaluation, create-next-rang).
        """
        return obj.has_draft_child()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_can_create_modification(self, obj):
        """Vrai si on peut créer une nouvelle version (brouillon) de ce plan.

        Combine : statut validé/modifié/archivé ET pas de brouillon enfant.
        """
        return obj.can_have_new_draft_child()

    @extend_schema_field(OrganismeGestionnaireSerializer(many=True))
    def get_organismes_gestionnaires(self, obj):
        """Retourne la liste des noms des organismes gestionnaires."""
        organismes = []
        for site in obj.get_sites():
            for cor_og_site in site.corogsite_set.select_related('uuid_og', 'uuid_og__id_type_organisme'):
                if cor_og_site.uuid_og:
                    org = cor_og_site.uuid_og
                    organismes.append({
                        'id_organisme': org.id_organisme,
                        'nom_organisme': org.nom_organisme,
                        'type_organisme_code': org.id_type_organisme.cd_nomenclature if org.id_type_organisme else None
                    })
        # Remove duplicates by id
        seen = set()
        unique = []
        for org in organismes:
            if org['id_organisme'] not in seen:
                seen.add(org['id_organisme'])
                unique.append(org)
        return unique

    @extend_schema_field(PlanSiteResumeSerializer(many=True))
    def get_sites_list(self, obj):
        """Retourne la liste simplifiée des sites."""
        return [
            {'id_site': site.id_site, 'nom_site': site.nom_site}
            for site in obj.get_sites()
        ]

    @extend_schema_field(VersionChainItemSerializer(many=True))
    def get_version_chain(self, obj):
        """Retourne la chaîne complète de versions."""
        return obj.get_version_chain()

    @extend_schema_field(OrganismeResumeSerializer(many=True))
    def get_organismes_redacteurs_list(self, obj):
        """Organismes rédacteurs du plan, le principal en tête (#739).

        ``externe`` : organisme d'un rédacteur externe rattaché au plan (#714).
        """
        from apps.plans.models import CorRedacteurPlan
        from .redacteurs import organismes_redacteurs_externes
        externes = set(organismes_redacteurs_externes(obj).values_list('pk', flat=True))
        return [
            {
                'id_organisme': cor.uuid_og.id_organisme,
                'nom_organisme': cor.uuid_og.nom_organisme,
                'principal': cor.principal,
                'externe': cor.uuid_og.id_organisme in externes,
            }
            for cor in CorRedacteurPlan.objects.filter(
                plan_de_gestion=obj
            ).select_related('uuid_og')
        ]

    class Meta:
        model = PlanGestion
        fields = [
            'id_pg', 'nom', 'slug', 'id_cdr', 'rang',
            # #645 — Identifiant stable du plan et sa référence
            # « cicada:<instance>:<uuid> », pour rapprochement avec une GED tierce.
            'uuid_plan', 'reference',
            'annee_debut', 'annee_fin', 'periode_gestion',
            'annees_extension', 'peut_etre_etendu', 'annee_fin_effective', 'is_extended',
            'en_revision', 'is_in_revision',
            'is_mi_parcours', 'is_mid_term',
            'validation_step', 'validation_step_display', 'is_in_csrpn_workflow',
            'date_validation_comite', 'date_arrete_pref', 'numero_arrete_pref',
            'has_draft_child', 'can_create_modification',
            'peut_voir_suivis', 'peut_saisir_suivis', 'peut_exporter', 'peut_gerer', 'suivi_poursuivi_dans',
            'suivi_en_vigueur_dans',
            'next_rang_plan_id', 'next_rang_plan_nom', 'next_rang_plan_slug',
            'surface', 'gestion_partagee', 'ct88', 'risque_incendie',
            'date_avis_csrpn', 'champs_additionnels', 'champs_additionnels_affiches',
            'id_evaluation', 'evaluation_display', 'id_redacteur_type', 'redacteur_type_display',
            'redacteur_nom', 'redacteurs', 'relecteurs', 'autres_contributeurs',
            'commentaire', 'statut', 'statut_display', 'version',
            'plan_parent_id', 'plan_parent_nom', 'plan_parent_slug',
            'plan_parent_rang', 'plan_parent_version',
            'type_document_display', 'children_count', 'version_chain',
            'geometrie', 'is_multi_sites', 'organismes_gestionnaires', 'sites_list',
            'organismes_redacteurs_list', 'organismes_redacteurs_ids', 'organisme_redacteur_principal_id',
            'sites', 'fichiers', 'referents', 'membres', 'sites_ids', 'referents_ids',
            'utilisateur_ajout', 'utilisateur_maj',
            'date_ajout', 'date_maj'
        ]
        read_only_fields = [
            'id_pg', 'slug', 'uuid_plan', 'reference', 'date_ajout', 'date_maj',
            'peut_etre_etendu', 'annee_fin_effective', 'is_extended',
            'is_in_revision', 'is_mid_term',
            'has_draft_child', 'can_create_modification',
            'next_rang_plan_id', 'next_rang_plan_nom', 'next_rang_plan_slug',
            # Cycle de vie : il ne change que par ses actions dédiées
            # (change-status, csrpn-step, extend-duration, start-revision…), qui
            # en vérifient les règles et les droits. Un PATCH du plan validait
            # sinon un brouillon sans circuit de validation.
            'statut', 'validation_step', 'is_mi_parcours', 'en_revision',
            'annees_extension', 'version',
        ]
    
    def validate(self, data):
        """Validation spécifique à la création (sites obligatoires)."""
        if not self.instance and not data.get('sites_ids'):
            raise serializers.ValidationError({'sites_ids': _("Au moins un site est requis.")})
        return valider_champs_additionnels(self, data)

    def validate_sites_ids(self, value):
        """Rejette un site inconnu en 400 (sinon ``Site.objects.get`` lève une 500)."""
        from apps.users.models import Site
        connus = set(Site.objects.filter(id_site__in=value).values_list('id_site', flat=True))
        inconnus = sorted(set(value) - connus)
        if inconnus:
            raise serializers.ValidationError(
                _("Site(s) introuvable(s) : %(ids)s") % {'ids': ', '.join(map(str, inconnus))}
            )
        return value

    def validate_organismes_redacteurs_ids(self, value):
        """Rejette un organisme inconnu en 400 (même raison que les sites)."""
        from apps.users.models import BibOrganismes
        connus = set(BibOrganismes.objects.filter(id_organisme__in=value).values_list('id_organisme', flat=True))
        inconnus = sorted(set(value) - connus)
        if inconnus:
            raise serializers.ValidationError(
                _("Organisme(s) introuvable(s) : %(ids)s") % {'ids': ', '.join(map(str, inconnus))}
            )
        return value

    @transaction.atomic
    def create(self, validated_data):
        """Créer un plan avec ses relations."""
        sites_ids = validated_data.pop('sites_ids', [])
        referents_ids = validated_data.pop('referents_ids', [])
        organismes_redacteurs_ids = validated_data.pop('organismes_redacteurs_ids', [])
        principal_fourni = 'organisme_redacteur_principal_id' in validated_data
        principal_id = validated_data.pop('organisme_redacteur_principal_id', None)

        refuser_sites_archives(sites_ids)
        plan = super().create(validated_data)

        # Ajouter les sites
        if sites_ids:
            from apps.users.models import Site
            for i, site_id in enumerate(sites_ids, 1):
                site = Site.objects.get(id_site=site_id)
                CorSitePg.objects.create(
                    plan_de_gestion=plan,
                    site=site,
                    rang=i
                )

        # Ajouter les référents
        if referents_ids:
            from apps.users.models import Role
            referents = Role.objects.filter(id_role__in=referents_ids)
            plan.referents.set(referents)

        # Ajouter les organismes rédacteurs
        if organismes_redacteurs_ids or principal_fourni:
            from .redacteurs import enregistrer_organismes_redacteurs
            enregistrer_organismes_redacteurs(plan, organismes_redacteurs_ids, principal_id, principal_fourni)

        return plan

    def _verifier_nouveaux_sites(self, plan, sites_ids):
        """Un site ajouté au plan doit être l'un des siens, comme à la création.

        Même règle que ``CanCreatePlan`` : admin d'organisme et au-dessus, tout
        site ; sinon, les sites auxquels on est rattaché. Rattacher un site fait
        entrer ses responsabilités dans le périmètre du plan, et l'ajout direct
        court-circuitait la demande de lien plan-site.
        """
        from apps.users.models import CorRoleSite

        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated or user.is_admin_organisme():
            return
        actuels = set(plan.sites.values_list('site_id', flat=True))
        nouveaux = set(sites_ids) - actuels
        if not nouveaux:
            return
        siens = set(CorRoleSite.objects.filter(
            id_role=user, id_site__in=nouveaux).values_list('id_site', flat=True))
        if user.is_redacteur() or nouveaux - siens:
            raise serializers.ValidationError({'sites_ids': [_(
                "Vous ne pouvez ajouter au plan qu'un site auquel vous êtes rattaché. "
                "Pour un autre site, demandez le lien depuis la page du plan.")]})

    @transaction.atomic
    def update(self, instance, validated_data):
        """Mettre à jour un plan avec ses relations."""
        sites_ids = validated_data.pop('sites_ids', None)
        referents_ids = validated_data.pop('referents_ids', None)
        organismes_redacteurs_ids = validated_data.pop('organismes_redacteurs_ids', None)
        principal_fourni = 'organisme_redacteur_principal_id' in validated_data
        principal_id = validated_data.pop('organisme_redacteur_principal_id', None)

        if sites_ids is not None:
            self._verifier_nouveaux_sites(instance, sites_ids)
            refuser_sites_archives(sites_ids, plan=instance)

        plan = super().update(instance, validated_data)

        # Mettre à jour les sites si fournis
        if sites_ids is not None:
            from apps.users.models import Site
            # Supprimer les anciennes associations
            CorSitePg.objects.filter(plan_de_gestion=plan).delete()
            # Créer les nouvelles associations
            for i, site_id in enumerate(sites_ids, 1):
                site = Site.objects.get(id_site=site_id)
                CorSitePg.objects.create(
                    plan_de_gestion=plan,
                    site=site,
                    rang=i
                )

        # Mettre à jour les référents si fournis
        if referents_ids is not None:
            from apps.users.models import Role
            referents = Role.objects.filter(id_role__in=referents_ids)
            plan.referents.set(referents)

        # Mettre à jour les organismes rédacteurs si fournis. #739 — le
        # formulaire fait foi, y compris pour l'organisme d'un rédacteur externe
        # (avant : réinscrit d'office, donc impossible à modifier).
        if organismes_redacteurs_ids is not None or principal_fourni:
            from .redacteurs import enregistrer_organismes_redacteurs
            enregistrer_organismes_redacteurs(
                plan, organismes_redacteurs_ids or [], principal_id, principal_fourni)

        return plan


class PlanDuplicateOptionsSerializer(serializers.Serializer):
    """Serializer pour les options de duplication d'un plan."""

    copy_sites = serializers.BooleanField(default=True)
    copy_referents = serializers.BooleanField(default=True)
    copy_fichiers = serializers.BooleanField(default=False)
    copy_enjeux = serializers.BooleanField(default=True)
    copy_sub_elements = serializers.BooleanField(default=True)


class PlanGestionGeoJSONSerializer(serializers.ModelSerializer):
    """Serializer GeoJSON pour les Plans de Gestion."""
    
    periode_gestion = serializers.CharField(source='get_periode_gestion', read_only=True)
    nb_sites = serializers.IntegerField(source='sites.count', read_only=True)
    statut_display = serializers.CharField(source='get_statut_display', read_only=True)
    
    class Meta:
        model = PlanGestion
        geo_field = 'geometrie'
        fields = [
            'id_pg', 'nom', 'slug', 'periode_gestion', 'gestion_partagee',
            'statut', 'statut_display', 'nb_sites'
        ]


class PlanGestionCreateSerializer(serializers.ModelSerializer):
    """Serializer pour la création simplifiée de Plans de Gestion."""

    champs_additionnels = serializers.JSONField(required=False)
    sites_ids = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=True, min_length=1)
    referents_ids = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)
    organismes_redacteurs_ids = serializers.ListField(child=serializers.IntegerField(), write_only=True, required=False)
    organisme_redacteur_principal_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)

    class Meta:
        model = PlanGestion
        fields = [
            'id_pg', 'nom', 'slug', 'id_cdr', 'rang', 'annee_debut', 'annee_fin',
            'surface', 'gestion_partagee', 'ct88', 'risque_incendie',
            'date_avis_csrpn', 'champs_additionnels',
            'id_evaluation', 'id_redacteur_type', 'redacteur_nom',
            'redacteurs', 'relecteurs', 'autres_contributeurs',
            'commentaire', 'statut', 'version', 'geometrie',
            'sites_ids', 'referents_ids', 'organismes_redacteurs_ids', 'organisme_redacteur_principal_id'
        ]
        read_only_fields = ['id_pg', 'slug']
        extra_kwargs = {
            'nom': {'required': True},
            'rang': {'required': True},
            'annee_debut': {'required': True},
            'annee_fin': {'required': True},
        }

    def validate(self, data):
        return valider_champs_additionnels(self, data)

    @transaction.atomic
    def create(self, validated_data):
        """Créer un plan avec sites, référents et organisme rédacteur."""
        sites_ids = validated_data.pop('sites_ids', [])
        referents_ids = validated_data.pop('referents_ids', [])
        organismes_redacteurs_ids = validated_data.pop('organismes_redacteurs_ids', [])
        principal_fourni = 'organisme_redacteur_principal_id' in validated_data
        principal_id = validated_data.pop('organisme_redacteur_principal_id', None)

        refuser_sites_archives(sites_ids)
        # Créer le plan
        plan = super().create(validated_data)

        # Associer les sites
        if sites_ids:
            from apps.users.models import Site
            for i, site_id in enumerate(sites_ids, 1):
                site = Site.objects.get(id_site=site_id)
                CorSitePg.objects.create(
                    plan_de_gestion=plan,
                    site=site,
                    rang=i
                )

        # Associer les référents
        if referents_ids:
            from apps.users.models import Role
            referents = Role.objects.filter(id_role__in=referents_ids)
            plan.referents.set(referents)

        # Associer l'organisme rédacteur (le premier est le principal, #739)
        if organismes_redacteurs_ids or principal_fourni:
            from .redacteurs import enregistrer_organismes_redacteurs
            enregistrer_organismes_redacteurs(plan, organismes_redacteurs_ids, principal_id, principal_fourni)

        return plan