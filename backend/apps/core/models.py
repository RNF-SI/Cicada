"""
Modèles de base partagés par toute l'application.
"""
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.cgu import cgu_par_defaut


class Nomenclature(models.Model):
    """
    Modele pour les nomenclatures et referentiels.
    Table t_nomenclatures dans le schema referentiels.
    Structure adaptee aux donnees ODASE.

    - cd_nomenclature: Code technique unique (ex: 'RNN', 'RNR', 'PNR')
    - mnemonique: Mnemonique metier pour retrouver facilement les elements
    - label: Label affiche a l'utilisateur
    """

    id_nomenclature = models.AutoField(primary_key=True)
    id_type = models.ForeignKey(
        'TypeNomenclature',
        on_delete=models.CASCADE,
        verbose_name=_("Type de nomenclature"),
        null=True,
        blank=True,
        db_column='id_type'
    )
    cd_nomenclature = models.CharField(
        _("Code nomenclature"),
        max_length=50,
        null=True,
        blank=True,
        db_index=True,
        help_text=_("Code technique unique de la nomenclature (ex: RNN, RNR, PNR)")
    )
    mnemonique = models.CharField(
        _("Mnémonique"),
        max_length=255,
        null=True,
        blank=True,
        help_text=_("Mnémonique métier pour retrouver facilement les éléments")
    )
    label = models.CharField(_("Label"), max_length=255, null=True, blank=True)
    definition = models.TextField(_("Définition"), null=True, blank=True)
    source = models.CharField(_("Source"), max_length=255, null=True, blank=True)
    statut = models.CharField(_("Statut"), max_length=50, null=True, blank=True)
    hierarchy = models.CharField(_("Hiérarchie"), max_length=255, null=True, blank=True)
    date_ajout = models.DateTimeField(_("Date d'ajout"), null=True, blank=True)
    date_maj = models.DateTimeField(_("Date de mise à jour"), null=True, blank=True)
    actif = models.BooleanField(_("Actif"), default=True)

    class Meta:
        db_table = '"ref_nomenclatures"."t_nomenclatures"'
        verbose_name = _("Nomenclature")
        verbose_name_plural = _("Nomenclatures")
        managed = True

    def __str__(self):
        return self.label or self.mnemonique or f"Nomenclature {self.id_nomenclature}"


class TypeNomenclature(models.Model):
    """
    Types de nomenclatures.
    Table bib_nomenclatures_types dans le schéma referentiels.
    Structure adaptée aux données ODASE.
    """

    id_type = models.AutoField(primary_key=True)
    mnemonique = models.CharField(_("Mnémonique"), max_length=255, null=True, blank=True)
    label = models.CharField(_("Label"), max_length=255, null=True, blank=True)
    definition = models.TextField(_("Définition"), null=True, blank=True)
    source = models.CharField(_("Source"), max_length=255, null=True, blank=True)
    statut = models.CharField(_("Statut"), max_length=50, null=True, blank=True)
    date_ajout = models.DateTimeField(_("Date d'ajout"), null=True, blank=True)
    date_maj = models.DateTimeField(_("Date de mise à jour"), null=True, blank=True)

    class Meta:
        db_table = '"ref_nomenclatures"."bib_nomenclatures_types"'
        verbose_name = _("Type de nomenclature")
        verbose_name_plural = _("Types de nomenclatures")
        managed = True

    def __str__(self):
        return self.label or self.mnemonique or f"Type {self.id_type}"


class ErrorLog(models.Model):
    """
    Modele pour stocker les logs d'erreurs applicatifs.
    Permet aux super admins de consulter et acquitter les erreurs via l'interface.
    Table t_error_logs dans le schema ccd_commons.
    """

    LEVEL_CHOICES = [
        ('WARNING', _('Avertissement')),
        ('ERROR', _('Erreur')),
        ('CRITICAL', _('Critique')),
    ]

    id = models.AutoField(primary_key=True)
    level = models.CharField(
        _('Niveau'),
        max_length=10,
        choices=LEVEL_CHOICES,
        db_index=True
    )
    message = models.TextField(_('Message'))
    logger_name = models.CharField(
        _('Logger'),
        max_length=255,
        null=True,
        blank=True
    )
    correlation_id = models.CharField(
        _('ID de correlation'),
        max_length=36,
        null=True,
        blank=True,
        db_index=True,
        help_text=_('UUID de correlation pour tracer les requetes')
    )

    # Contexte de la requete HTTP
    user = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('Utilisateur'),
        related_name='error_logs'
    )
    path = models.CharField(
        _('URL'),
        max_length=500,
        null=True,
        blank=True
    )
    method = models.CharField(
        _('Methode HTTP'),
        max_length=10,
        null=True,
        blank=True
    )

    # Information sur l'exception
    exception_type = models.CharField(
        _("Type d'exception"),
        max_length=255,
        null=True,
        blank=True,
        db_index=True
    )
    stack_trace = models.TextField(
        _('Stack trace'),
        null=True,
        blank=True
    )
    context = models.JSONField(
        _('Contexte additionnel'),
        default=dict,
        blank=True
    )

    # Acquittement
    acknowledged = models.BooleanField(
        _('Acquitte'),
        default=False,
        db_index=True
    )
    acknowledged_by = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('Acquitte par'),
        related_name='acknowledged_error_logs'
    )
    acknowledged_at = models.DateTimeField(
        _('Acquitte le'),
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        _('Date de creation'),
        auto_now_add=True,
        db_index=True
    )

    class Meta:
        db_table = '"ccd_commons"."t_error_logs"'
        verbose_name = _("Log d'erreur")
        verbose_name_plural = _("Logs d'erreurs")
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.level}] {self.message[:50]}..."

    def acknowledge(self, user):
        """Acquitte cette erreur par l'utilisateur specifie."""
        from django.utils import timezone
        self.acknowledged = True
        self.acknowledged_by = user
        self.acknowledged_at = timezone.now()
        self.save(update_fields=['acknowledged', 'acknowledged_by', 'acknowledged_at'])


class Module(models.Model):
    """
    Modele pour les modules applicatifs.
    Definit les modules disponibles dans l'application et leurs caracteristiques.
    Certains modules necessitent une demande d'acces (requires_access=True).
    """

    TILE_COLORS = [
        ('primary', _('Primaire (bleu-vert)')),
        ('salmon', _('Saumon')),
        ('terra-cotta', _('Terra cotta')),
        ('yellow', _('Jaune')),
        ('pale-green', _('Vert pâle')),
    ]

    MODULE_TYPE_BUILTIN = 'builtin'
    MODULE_TYPE_DOCKER = 'docker'
    MODULE_TYPES = [
        (MODULE_TYPE_BUILTIN, _('Intégré')),
        (MODULE_TYPE_DOCKER, _('Image Docker')),
    ]

    IMAGE_SOURCE_LOCAL = 'local'
    IMAGE_SOURCE_URL = 'url'
    IMAGE_SOURCE_GHCR = 'ghcr'
    IMAGE_SOURCES = [
        (IMAGE_SOURCE_LOCAL, _('Image locale Docker')),
        (IMAGE_SOURCE_URL, _('URL / Registre privé')),
        (IMAGE_SOURCE_GHCR, _('GHCR (GitHub Container Registry)')),
    ]

    CONTAINER_STATUS_NONE = 'none'
    CONTAINER_STATUS_INSTALLED = 'installed'
    CONTAINER_STATUS_RUNNING = 'running'
    CONTAINER_STATUS_STOPPED = 'stopped'
    CONTAINER_STATUS_ERROR = 'error'
    CONTAINER_STATUSES = [
        (CONTAINER_STATUS_NONE, _('Natif')),
        (CONTAINER_STATUS_INSTALLED, _('Installé')),
        (CONTAINER_STATUS_RUNNING, _('En cours d\'exécution')),
        (CONTAINER_STATUS_STOPPED, _('Arrêté')),
        (CONTAINER_STATUS_ERROR, _('Erreur')),
    ]

    ACCESS_MODE_MODULE = 'module'
    ACCESS_MODE_RESOURCE = 'resource'
    ACCESS_MODES = [
        (ACCESS_MODE_MODULE, _('Accès global au module (bloqué par le proxy)')),
        (ACCESS_MODE_RESOURCE, _('Accès granulaire par ressource (géré dans le module)')),
    ]

    id = models.AutoField(primary_key=True)

    # Identification
    code = models.CharField(
        _('Code'),
        max_length=50,
        unique=True,
        db_index=True,
        help_text=_('Code technique unique du module (ex: plans, sites, zonages)')
    )
    name = models.CharField(
        _('Nom'),
        max_length=100,
        help_text=_('Nom affiche du module')
    )
    description = models.TextField(
        _('Description'),
        null=True,
        blank=True,
        help_text=_('Description du module')
    )

    # Affichage
    icon = models.CharField(
        _('Icône'),
        max_length=100,
        default='fi-rr-apps',
        help_text=_('Classe CSS de l\'icone Flaticon (ex: fi-rr-document)')
    )
    color = models.CharField(
        _('Couleur'),
        max_length=20,
        choices=TILE_COLORS,
        default='primary',
        help_text=_('Couleur de la tuile sur la page d\'accueil')
    )
    route = models.CharField(
        _('Route'),
        max_length=100,
        help_text=_('Route Angular du module (ex: /plans)')
    )

    # Configuration d'acces
    requires_access = models.BooleanField(
        _('Nécessite un accès'),
        default=False,
        help_text=_('Si True, l\'utilisateur doit demander l\'acces a ce module')
    )
    access_mode = models.CharField(
        _('Mode de contrôle d\'accès'),
        max_length=20,
        choices=ACCESS_MODES,
        default=ACCESS_MODE_MODULE,
        help_text=_(
            '« module » : le proxy CICADA bloque le conteneur tant que l\'accès global n\'est pas validé ; '
            '« resource » : le conteneur s\'ouvre et filtre par ressource via /api/modules/bridge/access/.'
        ),
    )
    is_active = models.BooleanField(
        _('Actif'),
        default=True,
        help_text=_('Module visible et accessible')
    )

    # Ordre d'affichage
    display_order = models.PositiveIntegerField(
        _('Ordre d\'affichage'),
        default=0,
        help_text=_('Ordre d\'affichage sur la page d\'accueil (0 = premier)')
    )

    # Modules Docker (extensibilité par conteneur)
    module_type = models.CharField(
        _('Type de module'),
        max_length=20,
        choices=MODULE_TYPES,
        default=MODULE_TYPE_BUILTIN,
        help_text=_('Module intégré à CICADA ou module externe exécuté en conteneur Docker')
    )
    image_source = models.CharField(
        _('Source de l\'image'),
        max_length=20,
        choices=IMAGE_SOURCES,
        blank=True,
        default='',
        help_text=_('Provenance de l\'image Docker (image locale, URL/registre, GHCR)')
    )
    image_ref = models.CharField(
        _('Référence de l\'image Docker'),
        max_length=255,
        blank=True,
        default='',
        help_text=_('Nom et tag de l\'image Docker (ex: cicada-module-zonages:latest)')
    )
    container_name = models.CharField(
        _('Nom du conteneur'),
        max_length=128,
        blank=True,
        default='',
        help_text=_('Nom du conteneur Docker géré par CICADA (ex: cicada_mod_zonages)')
    )
    container_port = models.PositiveIntegerField(
        _('Port interne du conteneur'),
        default=8080,
        validators=[MinValueValidator(1), MaxValueValidator(65535)],
        help_text=_('Port HTTP exposé par le service à l\'intérieur du conteneur')
    )
    container_status = models.CharField(
        _('Statut du conteneur'),
        max_length=20,
        choices=CONTAINER_STATUSES,
        default=CONTAINER_STATUS_NONE,
        help_text=_('État connu du conteneur Docker associé au module')
    )
    module_version = models.CharField(
        _('Version du module'),
        max_length=50,
        blank=True,
        default='',
        help_text=_('Version déclarée par les métadonnées OCI de l\'image')
    )
    last_error = models.TextField(
        _('Dernière erreur'),
        blank=True,
        default='',
        help_text=_('Dernier message d\'erreur remonté lors du pilotage du conteneur')
    )

    # Metadata
    created_at = models.DateTimeField(_('Créé le'), auto_now_add=True)
    updated_at = models.DateTimeField(_('Mis à jour le'), auto_now=True)

    class Meta:
        db_table = '"ccd_commons"."t_modules"'
        db_table_comment = 'Table des modules applicatifs'
        ordering = ['display_order', 'name']
        verbose_name = _('Module')
        verbose_name_plural = _('Modules')

    def __str__(self):
        return self.name


class SiteConfiguration(models.Model):
    """
    Configuration globale du site (singleton).
    Permet de personnaliser certains aspects de l'application comme l'image de la page d'accueil.
    Table t_site_configuration dans le schéma ccd_commons.
    """

    IMAGE_POSITION_CHOICES = [
        ('top', _('Haut')),
        ('center', _('Centre')),
        ('bottom', _('Bas')),
    ]

    id = models.AutoField(primary_key=True)
    homepage_image = models.ImageField(
        _('Image page d\'accueil'),
        upload_to='settings/homepage/',
        null=True,
        blank=True,
        help_text=_('Image affichée sur la page d\'accueil pour les visiteurs non connectés')
    )
    homepage_image_position = models.CharField(
        _('Position de l\'image'),
        max_length=10,
        choices=IMAGE_POSITION_CHOICES,
        default='top',
        help_text=_('Position verticale du point focal de l\'image (haut, centre, bas)')
    )
    # #448 — Personnalisation de l'instance (couleur du bandeau + logo structure)
    header_color = models.CharField(
        _('Couleur du bandeau'),
        max_length=7,
        # #448 — Par défaut le bandeau est blanc (comportement historique avant
        # l'ajout de la personnalisation). L'admin peut ensuite choisir une
        # couleur. Le frontend adapte automatiquement la couleur du texte et de
        # la cloche pour rester lisible quelle que soit la couleur choisie.
        default='#FFFFFF',
        validators=[RegexValidator(
            regex=r'^#[0-9A-Fa-f]{6}$',
            message=_('La couleur doit être au format hexadécimal (ex. #025359).')
        )],
        help_text=_('Couleur de fond du bandeau (header), au format hexadécimal #RRGGBB')
    )
    structure_logo = models.ImageField(
        _('Logo de la structure'),
        upload_to='settings/logo/',
        null=True,
        blank=True,
        help_text=_('Logo de la structure affiché en haut à gauche du bandeau')
    )
    # #710 — Textes de la page d'accueil (visiteur non connecté), propres à
    # l'instance. Vides par défaut : le frontend affiche alors les textes
    # CICADA (fr.json), si bien qu'une mise à jour des textes par défaut
    # profite à toute instance qui ne les a pas personnalisés.
    accueil_titre = models.CharField(
        _("Titre de la page d'accueil"),
        max_length=300,
        blank=True,
        default='',
        help_text=_("Titre affiché aux visiteurs non connectés. Vide = texte CICADA par défaut.")
    )
    accueil_sous_titre = models.CharField(
        _("Sous-titre de la page d'accueil"),
        max_length=500,
        blank=True,
        default='',
        help_text=_("Sous-titre affiché aux visiteurs non connectés. Vide = texte CICADA par défaut.")
    )
    # #601 — Les classeurs et documents exportés portent les couleurs de CICADA.
    # Chaque structure qui déploie son instance doit pouvoir y mettre les
    # siennes. Une seule couleur suffit : c'est celle des bandeaux, des titres
    # et des en-têtes, les seules qui relèvent de l'identité visuelle. Les
    # couleurs de score (rouge → cyan) ne sont PAS paramétrables : elles font
    # partie de la légende, un lecteur doit les reconnaître d'un plan à l'autre.
    export_color = models.CharField(
        _("Couleur des exports"),
        max_length=7,
        default='#025359',
        validators=[RegexValidator(
            regex=r'^#[0-9A-Fa-f]{6}$',
            message=_('La couleur doit être au format hexadécimal (ex. #025359).')
        )],
        help_text=_(
            "Couleur des bandeaux, titres et en-têtes des exports Excel et Word, "
            "au format hexadécimal #RRGGBB. Par défaut la couleur de CICADA."
        )
    )
    # #636 — Participation à l'exploration fédérée.
    #
    # Ce que le partage fait sortir de l'instance : la **structure** des plans
    # validés — enjeux, pressions, objectifs, indicateurs, actions avec leur
    # période et leur suivi. Ce qu'il ne fait PAS sortir, et la liste est
    # exhaustive et verrouillée par `TestFichePubliqueCloisonnement` : budget et
    # financement, ressources humaines, mesures et réalisations, traçabilité
    # interne (auteurs, dates de modification).
    #
    # Par défaut **désactivé**. Publier le contenu de ses plans est un
    # engagement de la structure, pas un réglage technique : une mise à jour ne
    # doit jamais le prendre à sa place. Une instance qui met à jour CICADA
    # continue donc de ne rien publier tant que personne n'a choisi.
    federation_partage = models.BooleanField(
        _("Partage des plans avec l'exploration nationale"),
        default=False,
        help_text=_(
            "Publie la structure des plans de gestion validés (enjeux, "
            "objectifs, indicateurs, actions) vers l'exploration nationale, et "
            "donne en retour accès aux plans des autres structures. Les données "
            "de budget, de ressources humaines et de suivi ne sont jamais "
            "transmises. Sans partage, l'exploration ne porte que sur les plans "
            "de cette instance."
        )
    )
    # #645 — API ouverte des métadonnées des plans, pour une application tierce
    # de gestion documentaire (DOCenCEN côté CEN).
    #
    # Par défaut **coupée**, comme `federation_partage` : ouvrir un endpoint
    # sans authentification est une décision de la structure qui déploie
    # l'instance, pas un effet de bord d'une mise à jour. Les métadonnées
    # exposées (nom, période, rédacteurs, dates de validation) ne sont pas
    # sensibles, mais leur publication reste un choix.
    api_publique_plans = models.BooleanField(
        _("API publique des métadonnées des plans"),
        default=False,
        help_text=_(
            "Ouvre une API en lecture seule et sans authentification exposant "
            "les métadonnées des plans de gestion (hors brouillons) : nom, "
            "période, rang, rédacteurs, dates de validation, sites. Le contenu "
            "des plans n'est jamais exposé. Destinée aux applications tierces "
            "de gestion documentaire."
        )
    )
    # #670 — Mesure d'audience Matomo, propre à chaque instance.
    #
    # Désactivée par défaut et réglée depuis /administration/parametres (pas
    # de variable d'environnement) : chaque structure qui déploie choisit son
    # serveur Matomo et son identifiant de site. Le traceur tourne sans cookie
    # (exemption de consentement CNIL) et ne transmet aucun identifiant
    # utilisateur.
    matomo_enabled = models.BooleanField(
        _("Mesure d'audience Matomo"),
        default=False,
        help_text=_(
            "Active la mesure d'audience Matomo (pages consultées et actions "
            "principales), sans cookie et sans identifiant utilisateur."
        )
    )
    matomo_url = models.URLField(
        _("URL du serveur Matomo"),
        blank=True,
        default='',
        help_text=_("Adresse du serveur Matomo, ex. https://matomo.example.org")
    )
    matomo_site_id = models.CharField(
        _("Identifiant du site Matomo"),
        max_length=10,
        blank=True,
        default='',
        validators=[RegexValidator(
            regex=r'^[0-9]+$',
            message=_("L'identifiant du site Matomo est un nombre entier.")
        )],
        help_text=_("Identifiant numérique du site dans Matomo (idSite)")
    )
    # #724 — Inscription confiée à une plateforme externe (annuaire, portail…).
    # Renseignée, elle remplace l'inscription locale : les boutons « Créer un
    # compte » y mènent et le formulaire local est refusé par le serveur.
    inscription_url_externe = models.URLField(
        _("URL d'inscription externe"),
        blank=True,
        default='',
        help_text=_(
            "Adresse de la plateforme où créer un compte. Vide = inscription "
            "dans CICADA (formulaire de demande de compte)."
        )
    )
    # #746 — Conditions générales d'utilisation propres à l'instance (Markdown).
    # Toute modification du texte publie une nouvelle version (`cgu_version`) :
    # un utilisateur qui n'a pas accepté la version en vigueur doit le faire
    # avant de continuer (`Role.doit_accepter_cgu()`).
    cgu_texte = models.TextField(
        _("Conditions générales d'utilisation"),
        default=cgu_par_defaut,
        help_text=_("Texte des CGU, au format Markdown, que chaque utilisateur doit accepter.")
    )
    cgu_version = models.DateTimeField(
        _("Version des CGU"),
        default=timezone.now,
        help_text=_("Date de publication de la version en vigueur des CGU.")
    )
    # #745 — Taille maximale d'un document déposé dans un plan (documents du
    # plan et d'un enjeu), réglée par l'administrateur de l'instance selon la
    # place dont il dispose. Plafonnée à 1 Go : au-delà, le proxy Apache
    # (LimitRequestBody par défaut) refuserait la requête avant Django.
    TAILLE_MAX_DOCUMENT_PLAFOND_MO = 1024
    taille_max_document_mo = models.PositiveIntegerField(
        _("Taille maximale d'un document (Mo)"),
        default=20,
        validators=[MinValueValidator(1), MaxValueValidator(TAILLE_MAX_DOCUMENT_PLAFOND_MO)],
        help_text=_(
            "Taille maximale, en mégaoctets, d'un fichier déposé dans un plan "
            "de gestion (documents du plan et des enjeux)."
        )
    )
    # #938 — Annonce d'une mise à jour à tous les utilisateurs (bandeau sur
    # toutes les pages, notification). Vide = pas d'annonce. Elle s'efface
    # d'elle-même quand la durée prévue est écoulée ou quand une autre version
    # que `maintenance_version` (celle en service à l'annonce) a démarré.
    MAINTENANCE_DUREE_MAX_MINUTES = 240
    maintenance_debut = models.DateTimeField(
        _("Début de la mise à jour annoncée"), null=True, blank=True)
    maintenance_duree_minutes = models.PositiveIntegerField(
        _("Durée prévue (minutes)"), default=15,
        validators=[MinValueValidator(1), MaxValueValidator(MAINTENANCE_DUREE_MAX_MINUTES)])
    maintenance_message = models.TextField(
        _("Message de l'annonce"), blank=True, default='')
    maintenance_version = models.CharField(
        _("Version en service à l'annonce"), max_length=32, blank=True, default='')
    maintenance_notifiee = models.BooleanField(
        _("Annonce notifiée aux utilisateurs"), default=False)
    # #957 — dernière version de CICADA annoncée aux super admins (notification
    # « nouvelle version disponible ») : une seule annonce par version. État
    # interne, jamais exposé par les serializers.
    version_maj_annoncee = models.CharField(
        _("Dernière version annoncée aux super admins"), max_length=32, blank=True, default='')

    # Préfixes d'organisations / registres Docker supplémentaires autorisés par
    # le super administrateur depuis l'interface (ex. ["ghcr.io/reseau-cen/"]).
    # S'ajoutent à CICADA_ALLOWED_MODULE_REGISTRIES (sauf si verrouillé par
    # CICADA_LOCK_MODULE_REGISTRIES=true). Jamais exposé publiquement.
    extra_module_registries = models.JSONField(
        _("Organisations / registres Docker supplémentaires autorisés"),
        default=list,
        blank=True,
    )

    updated_at = models.DateTimeField(
        _('Mis à jour le'),
        auto_now=True
    )
    updated_by = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_('Mis à jour par'),
        related_name='site_config_updates'
    )

    class Meta:
        db_table = '"ccd_commons"."t_site_configuration"'
        verbose_name = _('Configuration du site')
        verbose_name_plural = _('Configuration du site')

    def __str__(self):
        return 'Configuration du site'

    @classmethod
    def get_instance(cls):
        """Retourne l'instance unique de configuration (singleton pattern)."""
        instance, _ = cls.objects.get_or_create(pk=1)
        return instance

    def save(self, *args, **kwargs):
        """Force l'utilisation de l'ID 1 pour le pattern singleton."""
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def verifier_taille_document(cls, fichier):
        """#745 — Refuse un document plus lourd que la limite de l'instance."""
        from rest_framework import serializers

        limite_mo = cls.get_instance().taille_max_document_mo
        if fichier is not None and fichier.size > limite_mo * 1024 * 1024:
            raise serializers.ValidationError(_(
                "Le fichier dépasse la taille maximale autorisée (%(limite)s Mo)."
            ) % {'limite': limite_mo})
        return fichier


class ActivityLog(models.Model):
    """
    Modele pour l'historique d'activite.
    Trace toutes les actions sur les entites du systeme (sites, plans, users, organismes).
    Separe des Notifications : l'activite est permanente (audit), les notifications sont temporaires.
    Table t_activity_logs dans le schema ccd_commons.
    """

    ENTITY_TYPES = [
        ('site', _('Site')),
        ('plan', _('Plan de gestion')),
        ('user', _('Utilisateur')),
        ('organisme', _('Organisme')),
        ('validation', _('Demande de validation')),
        ('instance', _('Instance')),
    ]

    ACTION_TYPES = [
        ('create', _('Création')),
        ('update', _('Modification')),
        ('delete', _('Suppression')),
        ('add_member', _('Ajout membre')),
        ('remove_member', _('Retrait membre')),
        ('add_referent', _('Ajout référent')),
        ('remove_referent', _('Retrait référent')),
        ('status_change', _('Changement statut')),
        ('activate', _('Activation')),
        ('deactivate', _('Désactivation')),
        ('rgpd_request', _('Demande RGPD')),
        ('rgpd_cancelled', _('Annulation RGPD')),
        ('rgpd_anonymized', _('Anonymisation RGPD')),
        ('access_granted', _('Accès accordé')),
        ('access_revoked', _('Accès révoqué')),
        ('validation_approved', _('Validation approuvée')),
        ('validation_rejected', _('Validation rejetée')),
        ('file_upload', _('Téléversement fichier')),
        ('file_delete', _('Suppression fichier')),
    ]

    VISIBILITY_LEVELS = [
        ('public', _('Public')),  # Visible a tous les concernes
        ('admin', _('Admin')),    # Visible aux admins de l'organisme
        ('system', _('Système')), # Visible super_admin uniquement
    ]

    id = models.AutoField(primary_key=True)

    # Type d'entite concernee
    entity_type = models.CharField(
        _("Type d'entité"),
        max_length=20,
        choices=ENTITY_TYPES,
        db_index=True
    )
    entity_id = models.IntegerField(
        _("ID de l'entité"),
        db_index=True
    )
    entity_name = models.CharField(
        _("Nom de l'entité"),
        max_length=255,
        help_text=_("Denormalise pour affichage meme apres suppression de l'entite")
    )

    # Acteur (qui a effectue l'action)
    actor = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activities_performed',
        verbose_name=_('Acteur')
    )
    actor_name = models.CharField(
        _("Nom de l'acteur"),
        max_length=255,
        help_text=_("Denormalise pour affichage meme apres suppression de l'acteur")
    )

    # Action effectuee
    action = models.CharField(
        _('Action'),
        max_length=30,
        choices=ACTION_TYPES,
        db_index=True
    )
    description = models.TextField(
        _('Description'),
        help_text=_("Description lisible de l'action")
    )

    # Relations optionnelles pour faciliter le filtrage
    related_site = models.ForeignKey(
        'users.Site',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
        verbose_name=_('Site lié')
    )
    related_plan = models.ForeignKey(
        'plans.PlanGestion',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
        verbose_name=_('Plan lié')
    )
    related_organisme = models.ForeignKey(
        'users.BibOrganismes',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
        verbose_name=_('Organisme lié')
    )
    related_user = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs_about_me',
        verbose_name=_('Utilisateur lié')
    )

    # Details des changements
    changes = models.JSONField(
        _('Changements'),
        default=dict,
        blank=True,
        help_text=_("Détail des modifications: {field: {old: value, new: value}}")
    )
    metadata = models.JSONField(
        _('Métadonnées'),
        default=dict,
        blank=True,
        help_text=_("Contexte additionnel")
    )

    # Visibilite
    visibility = models.CharField(
        _('Visibilité'),
        max_length=10,
        choices=VISIBILITY_LEVELS,
        default='public',
        db_index=True
    )

    # Timestamps
    created_at = models.DateTimeField(
        _('Date'),
        auto_now_add=True,
        db_index=True
    )

    class Meta:
        db_table = '"ccd_commons"."t_activity_logs"'
        db_table_comment = "Table de l'historique d'activité"
        ordering = ['-created_at']
        verbose_name = _("Log d'activité")
        verbose_name_plural = _("Logs d'activité")
        indexes = [
            models.Index(fields=['entity_type', 'entity_id', '-created_at']),
            models.Index(fields=['actor', '-created_at']),
            models.Index(fields=['related_site', '-created_at']),
            models.Index(fields=['related_plan', '-created_at']),
            models.Index(fields=['related_organisme', '-created_at']),
            models.Index(fields=['action', '-created_at']),
            models.Index(fields=['visibility', '-created_at']),
        ]

    def __str__(self):
        return f"[{self.action}] {self.entity_type}:{self.entity_name} par {self.actor_name}"

class ChampAdditionnel(models.Model):
    """
    Champ qu'une instance ajoute elle-même à un formulaire (#126).

    Certaines informations n'ont de sens que pour une structure — l'identifiant
    d'un plan dans la gestion documentaire de la FCEN, par exemple. Plutôt
    qu'un champ en dur par besoin, le super administrateur de l'instance
    définit ses champs ici ; les **valeurs** sont gardées sur l'objet
    (`champs_additionnels`, JSON indexé par `code`).

    Trois règles tirées des limites du mécanisme équivalent de GeoNature :

    - `code` est **unique et ne change plus** : c'est la clé des valeurs
      enregistrées, le renommer les rendrait orphelines ;
    - le type ne change plus non plus, pour la même raison ;
    - un champ qui porte des valeurs se **désactive**, il ne se supprime pas.

    Toute lecture et tout contrôle passent par `apps.core.champs_additionnels`.
    """

    EMPLACEMENT_PLAN = 'plan'
    #: Formulaires qui accueillent des champs additionnels. Prévu pour
    #: s'étendre (documents joints d'un plan) : l'emplacement entre dans la
    #: clé d'unicité.
    EMPLACEMENTS = [
        (EMPLACEMENT_PLAN, _("Plan de gestion")),
    ]

    TYPE_TEXTE = 'texte'
    TYPE_TEXTE_LONG = 'texte_long'
    TYPE_NOMBRE = 'nombre'
    TYPE_DATE = 'date'
    TYPE_BOOLEEN = 'booleen'
    TYPE_LISTE = 'liste'
    TYPE_LIEN = 'lien'
    TYPES = [
        (TYPE_TEXTE, _("Texte")),
        (TYPE_TEXTE_LONG, _("Texte long")),
        (TYPE_NOMBRE, _("Nombre")),
        (TYPE_DATE, _("Date")),
        (TYPE_BOOLEEN, _("Oui / non")),
        (TYPE_LISTE, _("Liste de choix")),
        (TYPE_LIEN, _("Lien")),
    ]

    code = models.CharField(
        _("Nom technique"), max_length=50,
        validators=[RegexValidator(
            r'^[a-z][a-z0-9_]{0,49}$',
            _("Lettres minuscules sans accent, chiffres et tirets bas ; commence par une lettre."),
        )],
        help_text=_("Clé des valeurs enregistrées et de l'API : ne change plus après la création."),
    )
    emplacement = models.CharField(
        _("Formulaire"), max_length=20, choices=EMPLACEMENTS, default=EMPLACEMENT_PLAN,
    )
    libelle = models.CharField(_("Libellé"), max_length=100)
    aide = models.CharField(_("Texte d'aide"), max_length=500, blank=True, default='')
    type_champ = models.CharField(_("Type"), max_length=20, choices=TYPES, default=TYPE_TEXTE)
    choix = models.JSONField(
        _("Choix proposés"), default=list, blank=True,
        help_text=_("Pour une liste : [{\"code\": \"…\", \"libelle\": \"…\"}]. Le code est enregistré, le libellé affiché."),
    )
    obligatoire = models.BooleanField(_("Obligatoire"), default=False)
    ordre = models.PositiveIntegerField(_("Ordre d'affichage"), default=0)
    actif = models.BooleanField(
        _("Actif"), default=True,
        help_text=_("Désactivé, le champ disparaît des formulaires ; ses valeurs sont conservées."),
    )
    repris_nouvelle_version = models.BooleanField(
        _("Repris dans une nouvelle version"), default=True,
        help_text=_("Décoché, la valeur n'est pas recopiée quand une nouvelle version du plan est créée "
                    "(identifiant propre à chaque document, par exemple)."),
    )
    api_publique = models.BooleanField(
        _("Servi par l'API publique des plans"), default=False,
    )
    modifiable_plan_valide = models.BooleanField(
        _("Modifiable sur un plan validé"), default=False,
        help_text=_("Coché, le champ se renseigne aussi une fois le plan validé "
                    "(identifiant attribué après coup par un outil tiers, par exemple)."),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '"ccd_commons"."t_champs_additionnels"'
        db_table_comment = "Champs additionnels définis par l'instance (#126)"
        ordering = ['emplacement', 'ordre', 'id']
        verbose_name = _("Champ additionnel")
        verbose_name_plural = _("Champs additionnels")
        constraints = [
            models.UniqueConstraint(
                fields=['emplacement', 'code'], name='uq_champ_additionnel_code',
            ),
        ]

    def __str__(self):
        return f"{self.libelle} ({self.emplacement}:{self.code})"
