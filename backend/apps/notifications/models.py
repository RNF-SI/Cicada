"""
Modeles pour les notifications et validations.
"""
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Notification(models.Model):
    """
    Modele pour les notifications in-app.
    Stocke les notifications envoyees aux utilisateurs.
    """

    NOTIFICATION_TYPES = [
        ('welcome', _('Bienvenue')),
        ('validation_request', _('Demande de validation')),
        ('validation_approved', _('Validation approuvée')),
        ('validation_rejected', _('Validation rejetée')),
        ('user_associated_site', _('Utilisateur associé à un site')),
        ('user_associated_plan', _('Utilisateur associé à un plan')),
        ('user_removed_site', _("Utilisateur retiré d'un site")),
        ('user_removed_plan', _("Utilisateur retiré d'un plan")),
        ('account_deactivated', _('Compte désactivé')),
        ('account_activated', _('Compte activé')),
        ('organisme_changed', _('Organisme modifié')),
        ('site_orphaned', _('Site sans utilisateurs')),
        ('site_deleted', _('Site supprimé')),
        ('plan_deleted', _('Plan de gestion supprimé')),
        ('plans_orphaned_summary', _("Récapitulatif des plans orphelins")),
        ('organisme_no_admin', _('Organisme sans administrateur')),
        ('plan_needs_reassignment', _('Plan à réassigner')),
        # #277 — Transitions du workflow CSRPN (avis demandé, avis rendu,
        # validation comité, arrêté préfectoral, validation finale).
        ('plan_csrpn_transition', _('Transition workflow CSRPN')),
        # #706 — Première connexion d'un utilisateur (admins de son organisme).
        ('user_first_login', _("Première connexion d'un utilisateur")),
        # #751 — passage de référentiel des types d'action
        ('referentiel_actions', _("Types d'action à actualiser")),
        ('referentiel_actions_suivi', _("Types d'action actualisés par d'autres")),
        # #920 — un passage de référentiel annulé : les référents en sont prévenus.
        ('referentiel_annule', _("Passage de référentiel annulé")),
        # #956 — une version de référentiel livrée attend la décision du super admin.
        ('referentiel_disponible', _("Nouvelle version de référentiel disponible")),
        # #957 — une version plus récente de CICADA est publiée.
        ('mise_a_jour_disponible', _("Nouvelle version de CICADA disponible")),
        ('system_alert', _('Alerte système')),
        ('info', _('Information')),
    ]

    PRIORITY_LEVELS = [
        ('low', _('Basse')),
        ('medium', _('Moyenne')),
        ('high', _('Haute')),
        ('critical', _('Critique')),
    ]

    id = models.AutoField(primary_key=True)

    # Destinataire de la notification
    recipient = models.ForeignKey(
        'users.Role',
        on_delete=models.CASCADE,
        related_name='notifications',
        verbose_name=_('Destinataire')
    )

    # Type et contenu
    notification_type = models.CharField(
        _('Type'),
        max_length=30,
        choices=NOTIFICATION_TYPES,
        db_index=True
    )
    title = models.CharField(_('Titre'), max_length=255)
    message = models.TextField(_('Message'))
    priority = models.CharField(
        _('Priorité'),
        max_length=10,
        choices=PRIORITY_LEVELS,
        default='medium'
    )

    # Objets lies (references polymorphes)
    related_user = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='related_notifications',
        verbose_name=_('Utilisateur lié')
    )
    related_site = models.ForeignKey(
        'users.Site',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('Site lié')
    )
    related_plan = models.ForeignKey(
        'plans.PlanGestion',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('Plan lié')
    )
    related_organisme = models.ForeignKey(
        'users.BibOrganismes',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('Organisme lié')
    )
    related_validation = models.ForeignKey(
        'ValidationRequest',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications',
        verbose_name=_('Demande liée')
    )

    # URL d'action pour le frontend
    action_url = models.CharField(
        _("URL d'action"),
        max_length=500,
        null=True,
        blank=True,
        help_text=_("URL vers laquelle rediriger l'utilisateur")
    )

    # #920 — événement à l'origine de la notification (« passage-referentiel:12 ») :
    # retrouver celles d'un même événement pour les retirer, sans toucher aux
    # autres du même type.
    reference = models.CharField(_("Référence"), max_length=100, blank=True, default='',
                                 db_index=True)

    # Statut de lecture
    read = models.BooleanField(_('Lu'), default=False)
    read_at = models.DateTimeField(_('Lu le'), null=True, blank=True)

    # Statut d'envoi email
    email_sent = models.BooleanField(_('Email envoyé'), default=False)
    email_sent_at = models.DateTimeField(_('Email envoyé le'), null=True, blank=True)

    # Metadata
    created_at = models.DateTimeField(_('Créé le'), auto_now_add=True)
    expires_at = models.DateTimeField(
        _('Expire le'),
        null=True,
        blank=True,
        help_text=_("Date d'expiration automatique")
    )

    class Meta:
        db_table = '"ccd_notifications"."t_notifications"'
        db_table_comment = 'Table des notifications utilisateurs'
        ordering = ['-created_at']
        verbose_name = _('Notification')
        verbose_name_plural = _('Notifications')
        indexes = [
            models.Index(fields=['recipient', 'read', '-created_at']),
            models.Index(fields=['notification_type', '-created_at']),
            models.Index(fields=['recipient', '-created_at']),
        ]

    def __str__(self):
        return f"{self.title} -> {self.recipient}"

    def mark_as_read(self):
        """Marque la notification comme lue."""
        if not self.read:
            self.read = True
            self.read_at = timezone.now()
            self.save(update_fields=['read', 'read_at'])

    def is_expired(self):
        """Verifie si la notification est expiree."""
        if self.expires_at:
            return timezone.now() > self.expires_at
        return False


class ValidationRequest(models.Model):
    """
    Modele pour les demandes de validation.
    Gere: inscription utilisateur, acces site, acces plan, desactivation admin.
    """

    REQUEST_TYPES = [
        ('user_registration', _('Inscription utilisateur')),
        ('site_creation', _('Création de site')),
        ('site_access', _('Accès à un site')),
        ('plan_access', _('Accès à un plan de gestion')),
        ('module_access', _('Accès à un module')),
        ('admin_deactivation', _('Désactivation admin_og')),
        ('admin_promotion', _('Promotion admin_og')),
        ('admin_demotion', _('Rétrogradation admin_og')),
        ('referent_validation', _('Validation référent site')),
        ('site_org_link', _('Lien site-organisme')),
        ('site_org_unlink', _('Retrait site-organisme')),
        ('invite_org_to_site', _('Invitation organisme vers site')),
        ('invite_user_to_site', _('Invitation utilisateur vers site')),
        ('plan_site_link', _('Lien plan-site')),
        ('organisme_creation', _("Création d'organisme")),
    ]

    STATUS_CHOICES = [
        ('pending', _('En attente')),
        ('approved', _('Approuvé')),
        ('rejected', _('Rejeté')),
        ('cancelled', _('Annulé')),
        ('expired', _('Expiré')),
    ]

    id = models.AutoField(primary_key=True)

    # Type et statut
    request_type = models.CharField(
        _('Type de demande'),
        max_length=30,
        choices=REQUEST_TYPES,
        db_index=True
    )
    status = models.CharField(
        _('Statut'),
        max_length=15,
        choices=STATUS_CHOICES,
        default='pending',
        db_index=True
    )

    # Demandeur (l'utilisateur qui fait la demande)
    # Nullable pour les inscriptions (PendingUser pas encore un Role)
    requester = models.ForeignKey(
        'users.Role',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='validation_requests_made',
        verbose_name=_('Demandeur')
    )

    # Cibles selon le type de demande
    target_site = models.ForeignKey(
        'users.Site',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name=_('Site cible')
    )
    target_plan = models.ForeignKey(
        'plans.PlanGestion',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name=_('Plan cible')
    )
    target_user = models.ForeignKey(
        'users.Role',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='deactivation_requests',
        verbose_name=_('Utilisateur cible')
    )

    # Pour les acces module (et optionnellement une ressource interne du module, ex: texte:1)
    target_module = models.CharField(
        _('Module cible'),
        max_length=50,
        null=True,
        blank=True,
        help_text=_('Code du module demandé (ex: zonages_reglementaires)')
    )
    target_resource = models.CharField(
        _('Ressource cible du module'),
        max_length=120,
        null=True,
        blank=True,
        help_text=_("Identifiant optionnel d'une ressource interne d'un module externe (ex: texte:1)")
    )

    # Pour les inscriptions
    requested_organisme = models.ForeignKey(
        'users.BibOrganismes',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('Organisme demandé')
    )
    requested_role_level = models.CharField(
        _('Niveau de rôle demandé'),
        max_length=20,
        null=True,
        blank=True
    )

    # Donnees proposees pour une demande de creation (ex: organisme_creation).
    # Stocke les champs du nouvel organisme avant validation par le super_admin.
    requested_data = models.JSONField(
        _('Données proposées'),
        default=dict,
        blank=True,
        help_text=_("Données soumises pour une demande de création (ex: organisme à créer)")
    )

    # Lien vers une demande connexe traitee ensemble.
    # Ex: la demande organisme_creation pointe vers la demande user_registration
    # afin de rattacher le nouvel organisme au compte en attente lors de l'approbation.
    related_request = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='linked_requests',
        verbose_name=_('Demande liée')
    )

    # Details de la demande
    justification = models.TextField(
        _('Justification'),
        null=True,
        blank=True,
        help_text=_('Motif de la demande')
    )

    # Pour les demandes d'accès site : demande comme référent ou simple membre
    request_as_referent = models.BooleanField(
        _('Demande comme référent'),
        default=False,
        help_text=_("Si vrai, l'utilisateur demande à être référent du site")
    )

    # Validation
    validator = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='validations_handled',
        verbose_name=_('Validateur')
    )
    validation_comment = models.TextField(
        _('Commentaire de validation'),
        null=True,
        blank=True
    )
    validated_at = models.DateTimeField(
        _('Validé le'),
        null=True,
        blank=True
    )

    # Metadata
    created_at = models.DateTimeField(_('Créé le'), auto_now_add=True)
    updated_at = models.DateTimeField(_('Mis à jour le'), auto_now=True)
    expires_at = models.DateTimeField(
        _('Expire le'),
        null=True,
        blank=True,
        help_text=_("Date d'expiration automatique de la demande")
    )

    class Meta:
        db_table = '"ccd_notifications"."t_validation_requests"'
        db_table_comment = 'Table des demandes de validation'
        ordering = ['-created_at']
        verbose_name = _('Demande de validation')
        verbose_name_plural = _('Demandes de validation')
        indexes = [
            models.Index(fields=['status', 'request_type', '-created_at']),
            models.Index(fields=['requester', 'status']),
            models.Index(fields=['status', '-created_at']),
        ]
        # #838 — une seule demande en attente par (demandeur, type, cible) :
        # deux envois simultanés ne font plus deux demandes identiques.
        constraints = [
            models.UniqueConstraint(
                fields=['requester', 'request_type', 'target_site', 'target_plan', 'target_user',
                        'target_module', 'target_resource', 'requested_organisme'],
                # Une inscription n'a pas de demandeur (compte en attente) :
                # hors contrainte, sinon deux inscrits d'un même organisme
                # entreraient en collision.
                condition=models.Q(status='pending', requester__isnull=False), nulls_distinct=False,
                name='demande_en_attente_unique'),
        ]

    def __str__(self):
        requester_str = str(self.requester) if self.requester else 'Inscription'
        return f"{self.get_request_type_display()} - {requester_str} ({self.get_status_display()})"

    def approve(self, validator, comment=None):
        """Approuve la demande."""
        self.status = 'approved'
        self.validator = validator
        self.validation_comment = comment
        self.validated_at = timezone.now()
        self.save()

    def reject(self, validator, comment=None):
        """Rejette la demande."""
        self.status = 'rejected'
        self.validator = validator
        self.validation_comment = comment
        self.validated_at = timezone.now()
        self.save()

    def cancel(self):
        """Annule la demande (par le demandeur)."""
        self.status = 'cancelled'
        self.save(update_fields=['status', 'updated_at'])

    def is_pending(self):
        """Verifie si la demande est en attente."""
        return self.status == 'pending'

    def pending_organisme_creation(self):
        """Demande de création d'organisme en attente liée à cette inscription (#679).

        Une inscription avec un nouvel organisme n'a pas encore d'organisme : il
        est porté par la demande `organisme_creation` liée, à approuver d'abord.
        """
        if self.request_type != 'user_registration' or self.requested_organisme_id:
            return None
        return self.linked_requests.filter(
            request_type='organisme_creation', status='pending'
        ).first()

    def can_be_validated_by(self, user):
        """
        Verifie si l'utilisateur peut valider cette demande.
        La logique exacte est implementee dans services.py
        """
        from .services import ValidationService
        return ValidationService.can_validate_request(user, self)


class PendingUser(models.Model):
    """
    Stockage temporaire pour les inscriptions en attente de validation.
    Les donnees sont transferees vers Role lors de l'approbation,
    puis le PendingUser est supprime.
    """

    id = models.AutoField(primary_key=True)

    # Informations de base
    email = models.EmailField(_('Email'), unique=True)
    identifiant = models.CharField(
        _('Identifiant'),
        max_length=100,
        null=True,
        blank=True,
        help_text=_("Identifiant de connexion alternatif (en plus de l'email)")
    )
    password_hash = models.CharField(
        _('Mot de passe (hash)'),
        max_length=255,
        help_text=_('Mot de passe hashé avec make_password')
    )
    nom_role = models.CharField(_('Nom'), max_length=50, null=True, blank=True)
    prenom_role = models.CharField(_('Prénom'), max_length=50, null=True, blank=True)

    # Affiliation demandee
    requested_organisme = models.ForeignKey(
        'users.BibOrganismes',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('Organisme demandé')
    )
    justification = models.TextField(
        _('Justification'),
        null=True,
        blank=True,
        help_text=_("Motif de l'inscription")
    )

    # Lien vers la demande de validation
    validation_request = models.OneToOneField(
        ValidationRequest,
        on_delete=models.CASCADE,
        related_name='pending_user',
        verbose_name=_('Demande de validation')
    )

    # Metadata de securite
    created_at = models.DateTimeField(_('Créé le'), auto_now_add=True)
    ip_address = models.GenericIPAddressField(
        _('Adresse IP'),
        null=True,
        blank=True
    )
    user_agent = models.CharField(
        _('User Agent'),
        max_length=500,
        null=True,
        blank=True
    )

    class Meta:
        db_table = '"ccd_notifications"."t_pending_users"'
        db_table_comment = 'Table des utilisateurs en attente de validation'
        verbose_name = _('Utilisateur en attente')
        verbose_name_plural = _('Utilisateurs en attente')

    def __str__(self):
        name = f"{self.prenom_role} {self.nom_role}".strip() if self.prenom_role or self.nom_role else self.email
        return f"{name} (en attente)"

    def get_full_name(self):
        """Retourne le nom complet."""
        if self.prenom_role and self.nom_role:
            return f"{self.prenom_role} {self.nom_role}"
        return self.email
