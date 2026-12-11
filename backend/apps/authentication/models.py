"""
Modeles pour l'authentification.
"""
import uuid

from django.db import models
from django.conf import settings


class ImpersonationLog(models.Model):
    """
    Journal d'audit des sessions d'impersonation.
    Enregistre toutes les actions d'impersonation pour la tracabilite.
    """

    impersonator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='impersonation_logs_as_admin',
        verbose_name="Super Admin",
        help_text="L'administrateur qui effectue l'impersonation"
    )

    impersonated_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='impersonation_logs_as_target',
        verbose_name="Utilisateur cible",
        help_text="L'utilisateur dont le compte est visualise"
    )

    started_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Debut de session"
    )

    ended_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Fin de session"
    )

    ip_address = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name="Adresse IP"
    )

    user_agent = models.TextField(
        blank=True,
        default='',
        verbose_name="User Agent"
    )

    reason = models.TextField(
        blank=True,
        default='',
        verbose_name="Motif",
        help_text="Raison optionnelle de l'impersonation"
    )

    class Meta:
        db_table = '"ccd_commons"."t_impersonation_log"'
        verbose_name = "Log d'impersonation"
        verbose_name_plural = "Logs d'impersonation"
        ordering = ['-started_at']
        indexes = [
            models.Index(fields=['impersonator', 'started_at']),
            models.Index(fields=['impersonated_user', 'started_at']),
        ]

    def __str__(self):
        return f"{self.impersonator.email} -> {self.impersonated_user.email} ({self.started_at})"

    @property
    def is_active(self):
        """Retourne True si la session d'impersonation est toujours active."""
        return self.ended_at is None

    @property
    def duration(self):
        """Retourne la duree de la session en secondes."""
        if self.ended_at:
            return (self.ended_at - self.started_at).total_seconds()
        return None


class ConnexionGeoNature(models.Model):
    """
    Connexion GeoNature / UsersHub réglée dans Administration > Paramètres (#769).

    **Singleton** (``pk=1``). Pendant de ``RaccordementHub`` (#695) : brancher
    une instance sur son UsersHub ne demande plus d'éditer le ``.env`` ni de
    relancer les conteneurs. Lu à chaque connexion (``apps.authentication.reglages``).

    Précédence : le **mode** choisi ici prime sur ``AUTH_PROVIDER`` (l'installeur
    écrit toujours cette variable, l'écran n'aurait sinon jamais d'effet) ; les
    **autres réglages** viennent du ``.env`` quand ils y sont renseignés (champ
    verrouillé à l'écran), d'ici sinon.

    Le mot de passe du compte de lecture est chiffré (clé dérivée de la
    ``SECRET_KEY``) et n'est jamais renvoyé par l'API.
    """

    MODE_CHOICES = [
        ('', "Selon la configuration du serveur"),
        ('local', "Comptes CICADA"),
        ('geonature', "Comptes GeoNature / UsersHub"),
    ]

    mode = models.CharField("Mode de connexion", max_length=20, blank=True, default='', choices=MODE_CHOICES)
    libelle = models.CharField("Libellé du bouton de connexion", max_length=100, blank=True, default='')
    organismes_exclus = models.CharField("id_organisme UsersHub ignorés", max_length=500, blank=True, default='')
    code_application = models.CharField("Code de l'application CICADA", max_length=100, blank=True, default='')
    db_host = models.CharField("Hôte de la base UsersHub", max_length=255, blank=True, default='')
    db_port = models.PositiveIntegerField("Port", null=True, blank=True)
    db_name = models.CharField("Base", max_length=100, blank=True, default='')
    db_user = models.CharField("Compte de lecture", max_length=100, blank=True, default='')
    db_password_chiffre = models.TextField("Mot de passe (chiffré)", blank=True, default='')
    db_sslmode = models.CharField("Chiffrement", max_length=20, blank=True, default='')
    # #690 — Formulaire identifiant / mot de passe de la page de connexion
    # (comptes CICADA, ou GeoNature selon le mode). Masquable quand un
    # fournisseur d'identité (Keycloak…) le remplace ; la commande
    # `connexion_locale` le rétablit en secours.
    formulaire_mot_de_passe = models.BooleanField(
        "Connexion par identifiant et mot de passe", default=True,
    )
    modifie_le = models.DateTimeField("Modifié le", auto_now=True)
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name="Modifié par",
    )

    class Meta:
        db_table = '"ccd_commons"."t_connexion_geonature"'
        verbose_name = "Connexion GeoNature"
        verbose_name_plural = "Connexion GeoNature"

    @classmethod
    def charger(cls):
        """La ligne unique, ou une instance vierge non enregistrée."""
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    def __str__(self):
        return f"Connexion GeoNature ({self.mode or 'selon le serveur'})"


class FournisseurIdentite(models.Model):
    """
    Fournisseur d'identité OpenID Connect (Keycloak, Microsoft Entra ID…) — #690.

    Réglé dans Administration > Paramètres > Connexion, sans redémarrage. Chaque
    fournisseur actif ajoute un bouton « Se connecter avec … » à la page de
    connexion. La personne s'authentifie chez lui, puis CICADA la rattache à
    un compte CICADA (`CompteFournisseur`) et ouvre une session CICADA
    ordinaire : ses rôles et ses droits restent ceux de CICADA. Deux choses
    seulement peuvent venir du fournisseur, s'il est réglé pour cela :
    l'organisme d'un compte qui n'en a pas (`reprendre_organisme`, règles :
    `providers.oidc_organismes`) et le rattachement aux sites qu'il transmet
    (`reprendre_sites`, règles : `providers.oidc_sites`).

    Le secret du client est chiffré (clé dérivée de la ``SECRET_KEY``) et n'est
    jamais renvoyé par l'API. Règles : ``apps.authentication.providers.oidc``.
    """

    NOUVEAUX_REFUSER = 'refuser'
    NOUVEAUX_CREER = 'creer'
    NOUVEAUX_CHOICES = [
        (NOUVEAUX_REFUSER, "Refuser : seules les personnes qui ont déjà un compte CICADA entrent"),
        (NOUVEAUX_CREER, "Créer leur compte (simple utilisateur, sans organisme)"),
    ]

    CHAMP_SITE_LOCAL = 'id_local'
    CHAMP_SITE_INPN = 'id_inpn'
    CHAMP_SITE_CHOICES = [
        (CHAMP_SITE_LOCAL, "Identifiant local du site"),
        (CHAMP_SITE_INPN, "Identifiant INPN du site"),
    ]

    code = models.SlugField("Code", max_length=50, unique=True,
                            help_text="Court et stable : il entre dans l'adresse de retour déclarée chez le fournisseur.")
    libelle = models.CharField("Libellé du bouton", max_length=100)
    issuer = models.URLField("Adresse du fournisseur (issuer)", max_length=500,
                             help_text="Keycloak : https://…/realms/<realm>")
    client_id = models.CharField("Identifiant du client", max_length=200)
    client_secret_chiffre = models.TextField("Secret du client (chiffré)", blank=True, default='')
    scopes = models.CharField("Portées demandées", max_length=200, default='openid email profile')
    role_requis = models.CharField(
        "Rôle ou groupe exigé", max_length=200, blank=True, default='',
        help_text="Vide : toute personne connue du fournisseur. Sinon, seules celles qui portent "
                  "ce rôle (de royaume ou du client) ou ce groupe entrent ; revérifié à chaque connexion.",
    )
    nouveaux_comptes = models.CharField(
        "Personne sans compte CICADA", max_length=20, choices=NOUVEAUX_CHOICES, default=NOUVEAUX_REFUSER,
    )
    reprendre_organisme = models.BooleanField(
        "Reprendre l'organisme transmis par le fournisseur", default=False,
        help_text="Un compte sans organisme reçoit, une seule fois, l'organisme que le fournisseur "
                  "transmet (revendications uuid_organisme, nom_organisme, id_organisme).",
    )
    creer_organismes = models.BooleanField(
        "Créer l'organisme inconnu de CICADA", default=False,
        help_text="Décochée, un organisme transmis que CICADA ne connaît pas laisse le compte sans organisme.",
    )
    reprendre_sites = models.BooleanField(
        "Reprendre les sites transmis par le fournisseur", default=False,
        help_text="Le compte est rattaché, une seule fois, aux sites que le fournisseur transmet : "
                  "ensuite, les rattachements se gèrent dans CICADA.",
    )
    revendication_sites = models.CharField(
        "Revendication qui liste les sites", max_length=100, blank=True, default='groups',
        help_text="Keycloak : « groups » (mappeur « Group Membership », chemin complet).",
    )
    modele_site = models.CharField(
        "Forme d'une valeur qui rattache à un site", max_length=200, blank=True, default='/reserves/{code}',
        help_text="{code} tient la place du code du site.",
    )
    modele_site_referent = models.CharField(
        "Forme d'une valeur qui nomme référent du site", max_length=200, blank=True,
        default='/reserves/{code}/referent',
        help_text="Vide : le fournisseur ne nomme aucun référent.",
    )
    champ_site = models.CharField(
        "Le code désigne", max_length=20, choices=CHAMP_SITE_CHOICES, default=CHAMP_SITE_LOCAL,
    )
    deconnexion_fournisseur = models.BooleanField(
        "Se déconnecter aussi du fournisseur", default=True,
        help_text="À la déconnexion de CICADA, fermer aussi la session chez le fournisseur.",
    )
    actif = models.BooleanField("Actif", default=False)
    ordre = models.PositiveIntegerField("Ordre", default=0)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)
    modifie_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name="Modifié par",
    )

    class Meta:
        db_table = '"ccd_commons"."t_fournisseurs_identite"'
        db_table_comment = "Fournisseurs d'identité OpenID Connect de l'instance (#690)"
        ordering = ['ordre', 'id']
        verbose_name = "Fournisseur d'identité"
        verbose_name_plural = "Fournisseurs d'identité"

    def __str__(self):
        return f"{self.libelle} ({self.code})"


class CompteFournisseur(models.Model):
    """
    Lien entre un compte CICADA et son identité chez un fournisseur (#690).

    Le rapprochement se fait d'abord par cet identifiant (`sujet` = claim
    ``sub``, stable chez le fournisseur), jamais seulement par l'email : un
    email peut changer de main, un ``sub`` non.
    """

    compte = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name='comptes_fournisseurs', verbose_name="Compte CICADA")
    fournisseur = models.ForeignKey(FournisseurIdentite, on_delete=models.CASCADE,
                                    related_name='comptes', verbose_name="Fournisseur")
    sujet = models.CharField("Identifiant chez le fournisseur (sub)", max_length=255)
    lie_le = models.DateTimeField(auto_now_add=True)
    derniere_connexion = models.DateTimeField(null=True, blank=True)
    #: L'organisme n'est repris du fournisseur qu'une fois : retiré ensuite
    #: dans CICADA, il ne revient pas à la connexion suivante.
    organisme_pose_le = models.DateTimeField(
        "Organisme repris du fournisseur le", null=True, blank=True,
    )
    #: Les sites ne sont repris du fournisseur qu'une fois : un rattachement
    #: retiré ensuite dans CICADA ne revient pas (`providers.oidc_sites`).
    sites_poses_le = models.DateTimeField(
        "Sites repris du fournisseur le", null=True, blank=True,
    )

    class Meta:
        db_table = '"ccd_commons"."cor_compte_fournisseur"'
        verbose_name = "Compte chez un fournisseur d'identité"
        verbose_name_plural = "Comptes chez un fournisseur d'identité"
        constraints = [
            models.UniqueConstraint(fields=['fournisseur', 'sujet'], name='uq_compte_fournisseur_sujet'),
            models.UniqueConstraint(fields=['fournisseur', 'compte'], name='uq_compte_fournisseur_compte'),
        ]

    def __str__(self):
        return f"{self.compte_id} @ {self.fournisseur_id}"


class SessionFournisseur(models.Model):
    """
    Session CICADA ouverte par un fournisseur d'identité, revérifiée chez lui.

    Le jeton de rafraîchissement du fournisseur reste **ici, chiffré** (Fernet,
    `SECRET_KEY`) : il ne passe ni par l'adresse ni par le navigateur. Le jeton
    CICADA ne porte que l'identifiant de cette ligne (claim
    ``session_fournisseur``). À chaque rafraîchissement CICADA, le serveur
    redemande un jeton au fournisseur (``oidc.reverifier()``) : rôle retiré,
    session close chez lui ou fournisseur désactivé ferment la session.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    compte = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name='sessions_fournisseur', verbose_name="Compte CICADA")
    fournisseur = models.ForeignKey(FournisseurIdentite, on_delete=models.CASCADE,
                                    related_name='sessions', verbose_name="Fournisseur")
    sujet = models.CharField("Identifiant chez le fournisseur (sub)", max_length=255)
    jeton_rafraichissement_chiffre = models.TextField(blank=True, default='')
    ouverte_le = models.DateTimeField(auto_now_add=True)
    verifiee_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = '"ccd_commons"."t_sessions_fournisseur"'
        verbose_name = "Session ouverte par un fournisseur d'identité"
        verbose_name_plural = "Sessions ouvertes par un fournisseur d'identité"

    def __str__(self):
        return f"{self.compte_id} @ {self.fournisseur_id} ({self.ouverte_le:%Y-%m-%d %H:%M})"
