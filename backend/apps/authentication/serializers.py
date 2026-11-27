"""
Serializers pour l'authentification.
"""
import logging

from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password
from django.contrib.auth.models import update_last_login

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework_simplejwt.settings import api_settings as jwt_api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from apps.users.models import Role

logger = logging.getLogger(__name__)


class CustomTokenObtainPairSerializer(serializers.Serializer):
    """
    Serializer personnalise pour l'obtention de tokens JWT.
    Accepte soit un email soit un identifiant (pseudo) pour la connexion.
    """

    username = serializers.CharField(
        write_only=True,
        help_text=_("Email ou identifiant de l'utilisateur")
    )
    password = serializers.CharField(
        write_only=True,
        style={'input_type': 'password'}
    )

    def validate(self, attrs):
        username = attrs.get('username')
        password = attrs.get('password')

        if not username or not password:
            raise serializers.ValidationError(
                _("L'identifiant et le mot de passe sont requis.")
            )

        # Rechercher l'utilisateur par email OU identifiant
        # L'e-mail d'abord : un identifiant choisi égal à l'e-mail d'un autre
        # compte ne doit jamais l'emporter sur ce compte.
        user = (Role.objects.filter(email__iexact=username).first()
                or Role.objects.filter(identifiant__iexact=username).first())

        if not user:
            # Verifier si c'est un utilisateur en attente d'inscription
            from apps.notifications.models import PendingUser
            pending = PendingUser.objects.filter(email__iexact=username).first()
            # L'état d'une demande (et l'organisme qui la valide) ne se dit qu'à
            # qui connaît son mot de passe : sinon la page de connexion apprend
            # à n'importe qui qui a demandé un compte, et où.
            if pending and pending.password_hash and check_password(password, pending.password_hash):
                # Determiner qui doit valider
                if pending.requested_organisme:
                    validator_info = f"un administrateur de {pending.requested_organisme.nom_organisme}"
                else:
                    validator_info = _("un administrateur")
                raise serializers.ValidationError(
                    _("Votre demande d'inscription est en attente de validation par %(validator)s. "
                      "Vous recevrez un email lorsque votre compte sera activé.") % {'validator': validator_info}
                )
            raise serializers.ValidationError(
                _("Identifiant ou mot de passe incorrect.")
            )

        # Verifier le mot de passe
        if not user.check_password(password):
            raise serializers.ValidationError(
                _("Identifiant ou mot de passe incorrect.")
            )

        # Verifier que l'utilisateur est actif
        if not user.active or not user.is_active:
            raise serializers.ValidationError(
                _("Ce compte est désactivé.")
            )

        # Verifier si l'utilisateur est en attente de validation
        if user.pending_validation:
            # Determiner qui doit valider
            if user.id_organisme:
                validator_info = f"un administrateur de {user.id_organisme.nom_organisme}"
            else:
                validator_info = _("un administrateur")
            raise serializers.ValidationError(
                _("Votre compte est en attente de validation par %(validator)s. "
                  "Vous recevrez un email lorsque votre compte sera activé.") % {'validator': validator_info}
            )

        # Stocker l'utilisateur pour l'utiliser dans la reponse
        self.user = user

        return reponse_connexion(user)


def reponse_connexion(user, claims=None):
    """
    Jetons JWT + profil renvoyés après une connexion réussie, quel que soit le
    mode (local, GeoNature #689) : le frontend enchaîne de la même façon.
    """
    from .sessions import ouvrir
    refresh = ouvrir(RefreshToken.for_user(user))
    # Claims propres au mode de connexion (session d'un fournisseur d'identité),
    # recopiés par la rotation et dans chaque jeton d'accès.
    for cle, valeur in (claims or {}).items():
        refresh[cle] = valeur
    premiere_connexion = user.last_login is None

    # Mettre a jour last_login (le custom serializer ne passe pas par
    # le flow standard simplejwt qui le fait automatiquement)
    if jwt_api_settings.UPDATE_LAST_LOGIN:
        update_last_login(None, user)

    # #706 — les admins de l'organisme sont prevenus de la premiere connexion.
    if premiere_connexion:
        from apps.notifications.services import NotificationService
        try:
            NotificationService.notify_first_login(user)
        except Exception:
            # Une notification ratee ne doit jamais empecher de se connecter.
            logger.exception("Notification de premiere connexion impossible (compte %s)", user.pk)

    return {
        'refresh': str(refresh),
        'access': str(refresh.access_token),
        'user': {
            'id': user.id_role,
            'email': user.email,
            'nom_role': user.nom_role,
            'prenom_role': user.prenom_role,
            'identifiant': user.identifiant,
            'niveau_role': user.role_level,
            'is_staff': user.is_staff,
            'is_active': user.active,
            'is_referent': user.is_referent(),
            # #746 — le frontend demande l'acceptation des CGU avant de continuer.
            'cgu_a_accepter': user.doit_accepter_cgu(),
            'organisme': {
                'id_organisme': user.id_organisme.id_organisme,
                'nom_organisme': user.id_organisme.nom_organisme,
            } if user.id_organisme else None
        }
    }


class PasswordResetRequestSerializer(serializers.Serializer):
    """
    Demande de réinitialisation de mot de passe (#329).
    L'utilisateur saisit l'email associé à son compte ; un lien lui est envoyé.
    """

    email = serializers.EmailField(help_text=_("Adresse email du compte"))


class PasswordResetConfirmSerializer(serializers.Serializer):
    """
    Confirmation de réinitialisation (#329) : applique le nouveau mot de passe
    après validation du jeton reçu par email.
    """

    uid = serializers.CharField(help_text=_("Identifiant encodé reçu dans le lien"))
    token = serializers.CharField(help_text=_("Jeton de réinitialisation reçu dans le lien"))
    new_password = serializers.CharField(
        write_only=True,
        min_length=10,
        style={'input_type': 'password'},
        help_text=_("Nouveau mot de passe (minimum 10 caractères)"),
    )

    def validate_new_password(self, value):
        """Applique les validateurs de mot de passe Django (si configurés)."""
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value


# ---------------------------------------------------------------------------
# Schémas de réponse (documentation OpenAPI uniquement — jamais instanciés pour
# sérialiser : les vues construisent ces dictionnaires à la main, cf.
# reponse_connexion() et les vues d'impersonation).
# ---------------------------------------------------------------------------

class OrganismeConnexionSchema(serializers.Serializer):
    """Organisme de rattachement, tel que renvoyé à la connexion."""
    id_organisme = serializers.IntegerField()
    nom_organisme = serializers.CharField()


class OrganismeProfilSchema(OrganismeConnexionSchema):
    """Organisme de rattachement sur le profil courant (/api/auth/me/)."""
    ville_organisme = serializers.CharField(allow_null=True)


class ProfilConnexionSchema(serializers.Serializer):
    """Profil de l'utilisateur renvoyé avec les jetons."""
    id = serializers.IntegerField()
    email = serializers.EmailField()
    nom_role = serializers.CharField(allow_null=True)
    prenom_role = serializers.CharField(allow_null=True)
    identifiant = serializers.CharField(allow_null=True)
    niveau_role = serializers.CharField(help_text="super_admin, redacteur_principal, admin_og, redacteur, utilisateur")
    is_staff = serializers.BooleanField()
    is_active = serializers.BooleanField()
    is_referent = serializers.BooleanField()
    cgu_a_accepter = serializers.BooleanField(
        required=False, help_text="#746 — Vrai si l'utilisateur doit accepter la version en vigueur des CGU")
    organisme = OrganismeConnexionSchema(allow_null=True)


class JetonsConnexionSchema(serializers.Serializer):
    """Réponse d'une connexion réussie : jetons JWT + profil."""
    refresh = serializers.CharField(help_text="Jeton de rafraîchissement (7 jours)")
    access = serializers.CharField(help_text="Jeton d'accès (60 min), à passer en `Authorization: Bearer …`")
    user = ProfilConnexionSchema()


class DetailSchema(serializers.Serializer):
    """Réponse ne portant qu'un message."""
    detail = serializers.CharField()


class UserInfoSerializer(serializers.ModelSerializer):
    """
    Serializer pour les informations utilisateur.
    """

    id = serializers.IntegerField(source='id_role', read_only=True)
    niveau_role = serializers.CharField(source='role_level', read_only=True)
    is_active = serializers.BooleanField(source='active', read_only=True)
    is_referent = serializers.SerializerMethodField()
    organisme = serializers.SerializerMethodField()
    cgu_a_accepter = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = [
            'id', 'email', 'nom_role', 'prenom_role', 'identifiant',
            'niveau_role', 'is_staff', 'is_active', 'is_referent', 'organisme',
            'date_insert', 'last_login', 'derniere_activite', 'cgu_a_accepter', 'cgu_acceptees_le'
        ]
        read_only_fields = ['id', 'date_insert', 'last_login', 'derniere_activite', 'cgu_acceptees_le']

    def get_is_referent(self, obj) -> bool:
        """Retourne True si l'utilisateur est referent d'au moins un site ou plan."""
        return obj.is_referent()

    def get_cgu_a_accepter(self, obj) -> bool:
        """#746 — Vrai tant que la version en vigueur des CGU n'est pas acceptée."""
        return obj.doit_accepter_cgu()

    @extend_schema_field(OrganismeProfilSchema(allow_null=True))
    def get_organisme(self, obj):
        """Retourne les informations de l'organisme."""
        if obj.id_organisme:
            return {
                'id_organisme': obj.id_organisme.id_organisme,
                'nom_organisme': obj.id_organisme.nom_organisme,
                'ville_organisme': obj.id_organisme.ville_organisme
            }
        return None
