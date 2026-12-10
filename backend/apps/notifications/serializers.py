"""
Serializers pour les notifications et validations.
"""
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from drf_spectacular.types import OpenApiTypes
from django.utils.translation import gettext_lazy as _

from apps.users.serializers import RoleBasicSerializer, SiteBasicSerializer

from .models import Notification, ValidationRequest, PendingUser


class OrganismeBasicSerializer(serializers.Serializer):
    """Serializer basique pour les organismes (inline)."""
    id = serializers.IntegerField(source='id_organisme')
    nom_organisme = serializers.CharField()


class PlanGestionBasicSerializer(serializers.Serializer):
    """Serializer basique pour les plans de gestion (inline)."""
    id = serializers.IntegerField(source='id_pg')
    nom = serializers.CharField()


class NotificationSerializer(serializers.ModelSerializer):
    """Serializer pour les notifications."""

    related_user = RoleBasicSerializer(read_only=True)
    related_site = SiteBasicSerializer(read_only=True)
    related_plan = PlanGestionBasicSerializer(read_only=True)
    related_organisme = OrganismeBasicSerializer(read_only=True)
    notification_type_display = serializers.CharField(
        source='get_notification_type_display',
        read_only=True
    )
    priority_display = serializers.CharField(
        source='get_priority_display',
        read_only=True
    )

    class Meta:
        model = Notification
        fields = [
            'id',
            'notification_type',
            'notification_type_display',
            'title',
            'message',
            'priority',
            'priority_display',
            'related_user',
            'related_site',
            'related_plan',
            'related_organisme',
            'related_validation',
            'action_url',
            'read',
            'read_at',
            'created_at',
        ]
        read_only_fields = [
            'id',
            'notification_type',
            'title',
            'message',
            'priority',
            'related_user',
            'related_site',
            'related_plan',
            'related_organisme',
            'related_validation',
            'action_url',
            'created_at',
        ]


class NotificationListSerializer(serializers.ModelSerializer):
    """Serializer simplifie pour les listes de notifications."""

    notification_type_display = serializers.CharField(
        source='get_notification_type_display',
        read_only=True
    )

    class Meta:
        model = Notification
        fields = [
            'id',
            'notification_type',
            'notification_type_display',
            'title',
            'message',
            'priority',
            'action_url',
            'read',
            'created_at',
        ]


class PendingUserInfoSerializer(serializers.Serializer):
    """Schéma documentaire de `pending_user_info` (demande `user_registration`)."""
    email = serializers.EmailField()
    nom_role = serializers.CharField(allow_null=True)
    prenom_role = serializers.CharField(allow_null=True)
    nom_complet = serializers.CharField()
    justification = serializers.CharField(allow_null=True)
    created_at = serializers.DateTimeField(allow_null=True)


class OrganismeAdminItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nom_complet = serializers.CharField()
    email = serializers.EmailField()


class OrganismeAdminsSerializer(serializers.Serializer):
    """Schéma documentaire de `organisme_admins`."""
    organisme = serializers.CharField(allow_null=True, help_text="Nom de l'organisme demandé")
    is_new_organisme = serializers.BooleanField(help_text="L'organisme n'existe pas encore")
    count = serializers.IntegerField()
    admins = OrganismeAdminItemSerializer(many=True)


class ValidationRequestSerializer(serializers.ModelSerializer):
    """Serializer complet pour les demandes de validation."""

    requester = RoleBasicSerializer(read_only=True)
    target_site = SiteBasicSerializer(read_only=True)
    target_plan = PlanGestionBasicSerializer(read_only=True)
    target_user = RoleBasicSerializer(read_only=True)
    requested_organisme = OrganismeBasicSerializer(read_only=True)
    validator = RoleBasicSerializer(read_only=True)
    request_type_display = serializers.CharField(
        source='get_request_type_display',
        read_only=True
    )
    status_display = serializers.CharField(
        source='get_status_display',
        read_only=True
    )
    pending_user_info = serializers.SerializerMethodField()
    can_validate = serializers.SerializerMethodField()
    blocked_by_org_link = serializers.SerializerMethodField()
    blocked_by_organisme_creation = serializers.SerializerMethodField()
    organisme_admins = serializers.SerializerMethodField()

    class Meta:
        model = ValidationRequest
        fields = [
            'id',
            'request_type',
            'request_type_display',
            'status',
            'status_display',
            'requester',
            'target_site',
            'target_plan',
            'target_user',
            'requested_organisme',
            'requested_role_level',
            'requested_data',
            'related_request',
            'justification',
            'validator',
            'validation_comment',
            'validated_at',
            'pending_user_info',
            'can_validate',
            'blocked_by_org_link',
            'blocked_by_organisme_creation',
            'organisme_admins',
            'request_as_referent',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    @extend_schema_field(PendingUserInfoSerializer(allow_null=True))
    def get_pending_user_info(self, obj):
        """Retourne les infos du PendingUser pour les inscriptions."""
        if obj.request_type == 'user_registration':
            # Pour les inscriptions en attente ou rejetees, PendingUser existe
            if hasattr(obj, 'pending_user'):
                pending = obj.pending_user
                return {
                    'email': pending.email,
                    'nom_role': pending.nom_role,
                    'prenom_role': pending.prenom_role,
                    'nom_complet': pending.get_full_name(),
                    'justification': pending.justification,
                    'created_at': pending.created_at.isoformat() if pending.created_at else None,
                }
            # Pour les inscriptions approuvees, PendingUser est supprime
            # mais on peut recuperer les infos via requester (le Role cree)
            elif obj.requester:
                return {
                    'email': obj.requester.email,
                    'nom_role': obj.requester.nom_role,
                    'prenom_role': obj.requester.prenom_role,
                    'nom_complet': str(obj.requester),
                    'justification': obj.justification,
                    'created_at': obj.created_at.isoformat() if obj.created_at else None,
                }
        return None

    @extend_schema_field(OrganismeAdminsSerializer(allow_null=True))
    def get_organisme_admins(self, obj):
        """Contexte « administrateurs de l'organisme » pour une inscription (#653).

        Un validateur (souvent le super admin) doit savoir, au moment d'accepter
        un compte, si l'organisme demandé a déjà un administrateur : sans cette
        information il ne peut pas décider s'il faut promouvoir ce compte en
        `admin_og`. Retourne ``None`` pour les types de demandes où la question
        ne se pose pas.

        - ``is_new_organisme`` : l'organisme n'existe pas encore (demande de
          création liée, ou demande ``organisme_creation``) — il n'aura donc
          aucun administrateur tant qu'un compte n'aura pas été promu.
        """
        if obj.request_type not in ('user_registration', 'organisme_creation'):
            return None

        organisme = obj.requested_organisme
        if organisme is None and obj.request_type == 'user_registration':
            # Inscription avec création d'organisme : l'organisme est porté par
            # la demande liée tant qu'elle n'est pas approuvée.
            org_request = obj.linked_requests.filter(
                request_type='organisme_creation'
            ).first()
            if org_request is None:
                return None
            return {
                'organisme': (org_request.requested_data or {}).get('nom_organisme'),
                'is_new_organisme': True,
                'count': 0,
                'admins': [],
            }

        if organisme is None:
            # Demande organisme_creation : l'organisme reste à créer.
            requested = obj.requested_data or {}
            return {
                'organisme': requested.get('nom_organisme'),
                'is_new_organisme': True,
                'count': 0,
                'admins': [],
            }

        from apps.users.models import Role as RoleModel

        admins = RoleModel.objects.filter(
            id_organisme=organisme,
            role_level='admin_og',
            active=True,
        ).order_by('nom_role', 'prenom_role')

        return {
            'organisme': organisme.nom_organisme,
            'is_new_organisme': False,
            'count': admins.count(),
            'admins': [
                {
                    'id': a.id_role,
                    'nom_complet': f"{a.prenom_role or ''} {a.nom_role or ''}".strip() or a.email,
                    'email': a.email,
                }
                for a in admins
            ],
        }

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_can_validate(self, obj):
        """Indique si l'utilisateur courant peut valider cette demande."""
        request = self.context.get('request')
        if request and request.user and request.user.is_authenticated:
            return obj.can_be_validated_by(request.user)
        return False

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_blocked_by_organisme_creation(self, obj):
        """Nom de l'organisme à créer qui bloque cette inscription, sinon None (#679)."""
        if obj.status != 'pending':
            return None
        org_request = obj.pending_organisme_creation()
        if org_request is None:
            return None
        return (org_request.requested_data or {}).get('nom_organisme') or str(_("organisme à créer"))

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_blocked_by_org_link(self, obj):
        """Indique si cette demande site_access est bloquee par un site_org_link en attente."""
        if obj.request_type != 'site_access' or obj.status != 'pending':
            return False
        return ValidationRequest.objects.filter(
            requester=obj.requester,
            target_site=obj.target_site,
            request_type='site_org_link',
            status='pending'
        ).exists()


class ValidationRequestListSerializer(serializers.ModelSerializer):
    """Serializer simplifie pour les listes."""

    requester_id = serializers.IntegerField(source='requester.id_role', read_only=True, allow_null=True)
    requester_name = serializers.SerializerMethodField()
    target_name = serializers.SerializerMethodField()
    target_site_id = serializers.IntegerField(source='target_site.id_site', read_only=True, allow_null=True)
    target_site_name = serializers.CharField(source='target_site.nom_site', read_only=True, allow_null=True)
    target_plan_id = serializers.IntegerField(source='target_plan.id_pg', read_only=True, allow_null=True)
    target_plan_name = serializers.CharField(source='target_plan.nom', read_only=True, allow_null=True)
    validator_name = serializers.SerializerMethodField()
    validator_comment = serializers.CharField(source='validation_comment', read_only=True)
    request_type_display = serializers.CharField(
        source='get_request_type_display',
        read_only=True
    )
    status_display = serializers.CharField(
        source='get_status_display',
        read_only=True
    )

    blocked_by_org_link = serializers.SerializerMethodField()
    blocked_by_organisme_creation = serializers.SerializerMethodField()

    class Meta:
        model = ValidationRequest
        fields = [
            'id',
            'request_type',
            'request_type_display',
            'status',
            'status_display',
            'requester_id',
            'requester_name',
            'target_name',
            'target_module',
            'target_resource',
            'target_site_id',
            'target_site_name',
            'target_plan_id',
            'target_plan_name',
            'justification',
            'validator_name',
            'validator_comment',
            'validated_at',
            'created_at',
            'request_as_referent',
            'blocked_by_org_link',
            'blocked_by_organisme_creation',
        ]

    @extend_schema_field(OpenApiTypes.STR)
    def get_requester_name(self, obj):
        """Nom du demandeur."""
        # Pour les demandes avec un requester (y compris inscriptions approuvees)
        if obj.requester:
            return str(obj.requester)
        # Pour les inscriptions en attente ou rejetees, le PendingUser est conserve
        if obj.request_type == 'user_registration' and hasattr(obj, 'pending_user'):
            return obj.pending_user.get_full_name()
        return "Inconnu"

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_target_name(self, obj):
        """Nom de la cible (site, plan, utilisateur, module)."""
        if obj.target_site:
            return f"Site: {obj.target_site.nom_site}"
        if obj.target_plan:
            return f"Plan: {obj.target_plan.nom}"
        if obj.target_user:
            return f"Utilisateur: {obj.target_user}"
        if obj.target_module:
            # Recuperer le nom du module depuis la base de donnees
            from apps.core.models import Module
            try:
                module = Module.objects.get(code=obj.target_module)
                nom_module = module.name
            except Module.DoesNotExist:
                nom_module = obj.target_module
            resource_label = (obj.requested_data or {}).get('resource_label')
            if resource_label:
                return f"{nom_module} — {resource_label}"
            if obj.target_resource:
                return f"{nom_module} ({obj.target_resource})"
            return nom_module
        if obj.requested_organisme:
            return f"Organisme: {obj.requested_organisme.nom_organisme}"
        pending_org = obj.pending_organisme_creation()
        if pending_org is not None:
            # Inscription avec un nouvel organisme (#679) : on nomme l'organisme
            # porté par la demande de création liée.
            nom = (pending_org.requested_data or {}).get('nom_organisme')
            return f"Organisme à créer: {nom}" if nom else "Organisme à créer"
        if obj.request_type == 'organisme_creation':
            nom = (obj.requested_data or {}).get('nom_organisme')
            return f"Organisme à créer: {nom}" if nom else "Organisme à créer"
        return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_validator_name(self, obj):
        """Nom du validateur (si traite)."""
        if obj.validator:
            return str(obj.validator)
        return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_blocked_by_organisme_creation(self, obj):
        """Nom de l'organisme à créer qui bloque cette inscription, sinon None (#679)."""
        if obj.status != 'pending':
            return None
        org_request = obj.pending_organisme_creation()
        if org_request is None:
            return None
        return (org_request.requested_data or {}).get('nom_organisme') or str(_("organisme à créer"))

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_blocked_by_org_link(self, obj):
        """Indique si cette demande site_access est bloquee par un site_org_link en attente."""
        if obj.request_type != 'site_access' or obj.status != 'pending':
            return False
        return ValidationRequest.objects.filter(
            requester=obj.requester,
            target_site=obj.target_site,
            request_type='site_org_link',
            status='pending'
        ).exists()


class ValidationApproveSerializer(serializers.Serializer):
    """Serializer pour l'approbation d'une demande."""

    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=1000,
        help_text=_("Commentaire optionnel")
    )
    approve_as_referent = serializers.BooleanField(
        required=False,
        default=None,
        allow_null=True,
        help_text=_("Si defini, surcharge le choix du demandeur pour le statut referent")
    )
    organisme_id_override = serializers.IntegerField(
        required=False,
        default=None,
        allow_null=True,
        help_text=_("Pour user_registration : organisme à attribuer si la demande "
                    "n'en a pas (ex. l'organisme initial a été supprimé)")
    )


class ValidationRejectSerializer(serializers.Serializer):
    """Serializer pour le rejet d'une demande."""

    comment = serializers.CharField(
        required=True,
        max_length=1000,
        help_text=_("Motif du rejet (obligatoire)")
    )


class NewOrganismeSerializer(serializers.Serializer):
    """
    Données d'un organisme à créer, soumises lors d'une inscription quand
    l'organisme du demandeur n'existe pas encore. Reflète les champs du
    formulaire de création d'organisme de l'administration.
    """

    nom_organisme = serializers.CharField(max_length=255)
    parent_id = serializers.IntegerField(required=False, allow_null=True)
    adresse_organisme = serializers.CharField(max_length=255, required=False, allow_blank=True)
    cp_organisme = serializers.CharField(max_length=10, required=False, allow_blank=True)
    ville_organisme = serializers.CharField(max_length=100, required=False, allow_blank=True)
    tel_organisme = serializers.CharField(max_length=20, required=False, allow_blank=True)
    email_organisme = serializers.EmailField(required=False, allow_blank=True)
    url_organisme = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate_parent_id(self, value):
        """Vérifie que l'organisme parent existe s'il est fourni."""
        if value is None:
            return value
        from apps.users.models import BibOrganismes
        if not BibOrganismes.objects.filter(id_organisme=value).exists():
            raise serializers.ValidationError(_("Organisme parent introuvable."))
        return value


class PublicRegistrationSerializer(serializers.Serializer):
    """Serializer pour l'inscription publique."""

    email = serializers.EmailField(
        help_text=_("Adresse email (sera utilisée pour la connexion)")
    )
    identifiant = serializers.CharField(
        max_length=100,
        required=True,
        allow_blank=False,
        help_text=_("Identifiant de connexion (obligatoire)")
    )
    password = serializers.CharField(
        write_only=True,
        min_length=10,
        help_text=_("Mot de passe (minimum 10 caractères)")
    )
    password_confirm = serializers.CharField(
        write_only=True,
        help_text=_("Confirmation du mot de passe")
    )
    nom_role = serializers.CharField(
        max_length=50,
        required=False,
        allow_blank=True,
        help_text=_("Nom de famille")
    )
    prenom_role = serializers.CharField(
        max_length=50,
        required=False,
        allow_blank=True,
        help_text=_("Prénom")
    )
    requested_organisme_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text=_("ID de l'organisme demandé (ou new_organisme si l'organisme n'existe pas)")
    )
    new_organisme = NewOrganismeSerializer(
        required=False,
        help_text=_("Données d'un nouvel organisme à créer si l'organisme n'existe pas")
    )
    justification = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=2000,
        help_text=_("Motif de la demande d'inscription")
    )

    def validate_email(self, value):
        """Verifie que l'email n'est pas deja utilise."""
        from apps.users.models import Role

        email_lower = value.lower()

        # Verifier dans Role
        if Role.objects.filter(email__iexact=email_lower).exists():
            raise serializers.ValidationError(
                _("Cette adresse email est déjà utilisée.")
            )

        # Verifier dans PendingUser
        if PendingUser.objects.filter(email__iexact=email_lower).exists():
            raise serializers.ValidationError(
                _("Une demande d'inscription avec cette adresse est déjà en attente.")
            )

        return email_lower

    def validate_identifiant(self, value):
        """Verifie que l'identifiant est fourni et n'est pas deja utilise."""
        from apps.users.models import Role

        identifiant = (value or '').strip()
        if not identifiant:
            raise serializers.ValidationError(
                _("L'identifiant est obligatoire.")
            )

        from apps.users.serializers import refuser_identifiant_email
        refuser_identifiant_email(identifiant, self.initial_data.get('email'))

        if Role.objects.filter(identifiant__iexact=identifiant).exists():
            raise serializers.ValidationError(
                _("Cet identifiant est déjà utilisé.")
            )

        if PendingUser.objects.filter(identifiant__iexact=identifiant).exists():
            raise serializers.ValidationError(
                _("Une demande d'inscription avec cet identifiant est déjà en attente.")
            )

        return identifiant

    def validate(self, data):
        """Validation globale."""
        if data['password'] != data['password_confirm']:
            raise serializers.ValidationError({
                'password_confirm': _("Les mots de passe ne correspondent pas.")
            })
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.users.models import Role
        # #902 — compte provisoire (rien n'est enregistré) : la ressemblance avec
        # l'identifiant, le nom ou l'e-mail saisis est contrôlée.
        provisoire = Role(email=data.get('email'), identifiant=data.get('identifiant'),
                          nom_role=data.get('nom_role'), prenom_role=data.get('prenom_role'))
        try:
            validate_password(data['password'], provisoire)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': list(exc.messages)})

        # L'utilisateur doit soit choisir un organisme existant, soit en demander
        # la création (new_organisme). Les deux sont exclusifs.
        organisme_id = data.get('requested_organisme_id')
        new_organisme = data.get('new_organisme')

        if not organisme_id and not new_organisme:
            raise serializers.ValidationError({
                'requested_organisme_id': _(
                    "Sélectionnez un organisme ou renseignez un organisme à créer."
                )
            })

        if organisme_id and new_organisme:
            raise serializers.ValidationError({
                'new_organisme': _(
                    "Choisissez un organisme existant OU demandez-en la création, pas les deux."
                )
            })

        # Verifier que l'organisme existe quand un id est fourni
        if organisme_id:
            from apps.users.models import BibOrganismes
            if not BibOrganismes.objects.filter(id_organisme=organisme_id).exists():
                raise serializers.ValidationError({
                    'requested_organisme_id': _("Organisme non trouvé.")
                })

        return data

    def create(self, validated_data):
        """
        Cree PendingUser et ValidationRequest(s).

        - Organisme existant : une seule demande `user_registration`.
        - Nouvel organisme : deux demandes liées — `user_registration` (compte,
          sans organisme pour l'instant) et `organisme_creation` (à valider par
          le super_admin, qui rattachera ensuite l'organisme au compte).
        """
        from django.contrib.auth.hashers import make_password
        from apps.users.models import BibOrganismes

        new_organisme = validated_data.get('new_organisme')

        # Recuperer l'organisme existant si fourni
        organisme = None
        if validated_data.get('requested_organisme_id'):
            organisme = BibOrganismes.objects.get(
                id_organisme=validated_data['requested_organisme_id']
            )

        # Creer la ValidationRequest d'inscription
        validation_request = ValidationRequest.objects.create(
            request_type='user_registration',
            status='pending',
            requester=None,  # Pas encore de compte
            requested_organisme=organisme,
            justification=validated_data.get('justification', ''),
        )

        # Creer le PendingUser
        pending_user = PendingUser.objects.create(
            email=validated_data['email'],
            identifiant=validated_data.get('identifiant') or None,
            password_hash=make_password(validated_data['password']),
            nom_role=validated_data.get('nom_role', ''),
            prenom_role=validated_data.get('prenom_role', ''),
            requested_organisme=organisme,
            justification=validated_data.get('justification', ''),
            validation_request=validation_request,
            ip_address=self.context.get('ip_address'),
            user_agent=self.context.get('user_agent'),
        )

        from .services import NotificationService

        # Si demande de création d'organisme : 2e demande liée pour le super_admin
        if new_organisme:
            organisme_request = ValidationRequest.objects.create(
                request_type='organisme_creation',
                status='pending',
                requester=None,
                requested_data=dict(new_organisme),
                related_request=validation_request,
                justification=validated_data.get('justification', ''),
            )
            NotificationService.notify_validators(organisme_request)

        # Notifier les validateurs de l'inscription
        NotificationService.notify_validators(validation_request)

        # Envoyer un email de confirmation au demandeur — #831 : après le
        # commit de l'inscription.
        from .tasks import mettre_en_file_apres_commit, send_registration_pending_email
        # Aucun texte saisi dans ce courriel : l'adresse est libre et non
        # vérifiée, le nom aussi — sinon l'inscription servait à écrire
        # n'importe quoi, au nom de l'instance, à n'importe qui.
        mettre_en_file_apres_commit(send_registration_pending_email, pending_user.email)

        return pending_user


class SiteAccessRequestSerializer(serializers.Serializer):
    """Serializer pour demander l'acces a un site."""

    justification = serializers.CharField(
        required=True,
        allow_blank=False,
        max_length=2000,
        help_text=_("Motif de la demande (obligatoire, #908)")
    )


class PlanAccessRequestSerializer(serializers.Serializer):
    """Serializer pour demander l'acces a un plan."""

    justification = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=2000,
        help_text=_("Motif de la demande")
    )
    resource_id = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=120,
        help_text=_("Identifiant optionnel d'une ressource interne du module (ex: texte:1)")
    )
    resource_label = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
        help_text=_("Libellé lisible de la ressource demandée dans le module")
    )


class AdminDeactivationRequestSerializer(serializers.Serializer):
    """Serializer pour demander la desactivation d'un admin_og."""

    justification = serializers.CharField(
        required=True,
        max_length=2000,
        help_text=_("Motif de la demande (obligatoire)")
    )


class AdminRoleChangeRequestSerializer(serializers.Serializer):
    """Base des demandes de changement de rôle admin_og.

    La justification est destinée au super administrateur qui validera la
    demande. Quand c'est le super administrateur lui-même qui agit (#655), il
    n'a personne à convaincre : le champ devient facultatif. Le contexte
    ``is_super_admin`` est posé par la vue.
    """

    justification = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=2000,
        help_text=_("Motif de la demande (obligatoire, sauf action directe d'un super administrateur)")
    )

    def validate(self, data):
        if not self.context.get('is_super_admin') and not (data.get('justification') or '').strip():
            raise serializers.ValidationError(
                {'justification': _("Ce champ est obligatoire.")}
            )
        return data


class AdminPromotionRequestSerializer(AdminRoleChangeRequestSerializer):
    """Serializer pour demander la promotion d'un utilisateur en admin_og."""


class AdminDemotionRequestSerializer(AdminRoleChangeRequestSerializer):
    """Serializer pour demander la retrogradation d'un admin_og en utilisateur."""


class ModuleAccessRequestSerializer(serializers.Serializer):
    """Serializer pour demander l'acces a un module."""

    module_code = serializers.CharField(
        required=True,
        max_length=50,
        help_text=_("Code du module (ex: zonages)")
    )
    justification = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=2000,
        help_text=_("Motif de la demande")
    )
    resource_id = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=120,
        help_text=_("Identifiant optionnel d'une ressource interne du module (ex: texte:1)")
    )
    resource_label = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
        help_text=_("Libellé lisible de la ressource demandée dans le module")
    )

    def validate_module_code(self, value):
        """Verifie que le code module existe et necessite un acces."""
        from apps.core.models import Module

        try:
            module = Module.objects.get(code=value, is_active=True)
        except Module.DoesNotExist:
            # Liste des modules valides pour le message d'erreur
            valid_codes = list(Module.objects.filter(
                is_active=True, requires_access=True
            ).values_list('code', flat=True))
            raise serializers.ValidationError(
                _("Code module invalide. Modules disponibles: %(modules)s") % {
                    'modules': ', '.join(valid_codes) if valid_codes else 'aucun'
                }
            )

        if not module.requires_access:
            raise serializers.ValidationError(
                _("Ce module ne necessite pas de demande d'acces.")
            )

        return value

    def validate_resource_id(self, value):
        """Valide le format strict de `resource_id` (anti-traversée / injection)."""
        val = (value or '').strip()
        if not val:
            return ''
        from apps.core.views_modules_docker import (
            ModuleResourceVerificationError,
            valider_format_resource_id,
        )
        try:
            return valider_format_resource_id(val)
        except ModuleResourceVerificationError as exc:
            raise serializers.ValidationError(exc.message) from exc


class GrantModuleAccessSerializer(serializers.Serializer):
    """Serializer pour octroyer l'acces a un module (admin)."""

    user_id = serializers.IntegerField(
        required=True,
        help_text=_("ID de l'utilisateur")
    )
    module_code = serializers.CharField(
        required=True,
        max_length=50,
        help_text=_("Code du module")
    )

    def validate_module_code(self, value):
        """Verifie que le code module existe et necessite un acces."""
        from apps.core.models import Module

        try:
            module = Module.objects.get(code=value, is_active=True)
        except Module.DoesNotExist:
            raise serializers.ValidationError(_("Code module invalide."))

        if not module.requires_access:
            raise serializers.ValidationError(
                _("Ce module ne necessite pas de gestion d'acces.")
            )

        return value

    def validate_user_id(self, value):
        """Verifie que l'utilisateur existe."""
        from apps.users.models import Role
        try:
            Role.objects.get(id_role=value)
        except Role.DoesNotExist:
            raise serializers.ValidationError(_("Utilisateur non trouve."))
        return value
