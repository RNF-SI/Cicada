"""
Modèles pour les Opérations (Actions).
Hiérarchie : Métrique → Opération(s) (FK simple, une opération = une métrique)
"""
import uuid

from django.contrib.gis.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _


class Protocole(models.Model):
    """
    Protocole associé à un suivi/inventaire.
    Contient les informations du protocole (Campanule) et les détails associés.
    """

    id_protocole = models.AutoField(primary_key=True)

    # Champs extraits de SuiviInventaire
    protocole_dans_campanule = models.BooleanField(
        _("Protocole répertorié dans Campanule"),
        null=True,
        blank=True,
        help_text=_("Le protocole est-il répertorié dans Campanule ?")
    )
    protocole_campanule_nom = models.CharField(
        _("Protocole (Campanule)"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Nom du protocole dans Campanule")
    )
    cd_protocole_campanule = models.IntegerField(
        _("Code protocole Campanule"),
        null=True,
        blank=True,
        help_text=_("Code du protocole dans le référentiel CAMPanule")
    )
    nb_etp_cycle = models.DecimalField(
        _("Nombre d'ETP par cycle"),
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_("Nombre d'ETP nécessaire par cycle de collecte")
    )
    respect_protocole = models.BooleanField(
        _("Respect strict du protocole"),
        null=True,
        blank=True,
        help_text=_("Respectez-vous strictement le protocole ?")
    )
    justification_non_respect = models.TextField(
        _("Justification non-respect"),
        blank=True,
        default='',
        help_text=_("Pourquoi ne respectez-vous pas le protocole ?")
    )
    differences_protocole = models.TextField(
        _("Différences avec le protocole"),
        blank=True,
        default='',
        help_text=_("Quelques différences avec le protocole ?")
    )

    nom_protocole = models.CharField(
        _("Nom du protocole"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Nom du protocole (si non Campanule)")
    )
    mode_validation = models.CharField(
        _("Mode et champ de validation"),
        max_length=500,
        blank=True,
        default='',
        help_text=_("Mode et champ de validation du protocole")
    )

    # Nouveaux champs (Figma)
    description_protocole = models.TextField(
        _("Description du protocole"),
        blank=True,
        default='',
        help_text=_("Description du protocole (depuis Campanule)")
    )
    objectif_protocole = models.TextField(
        _("Objectif du protocole"),
        blank=True,
        default='',
        help_text=_("Détails de l'objectif du protocole")
    )
    periode_echantillonnage = models.CharField(
        _("Période d'échantillonnage"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Période d'échantillonnage du protocole")
    )

    # Champs ajoutés (Figma v2)
    periode_suivi = models.CharField(
        _("Période de suivi"),
        max_length=200,
        blank=True,
        default='',
        help_text=_("Mois de suivi (mnémoniques nomenclature PERIODE_SUIVI séparés par virgule, ex: 'JANVIER,FEVRIER,MARS')")
    )
    documentation_disponible = models.BooleanField(
        _("Documentation disponible"),
        null=True,
        blank=True,
        help_text=_("Une documentation décrivant le protocole est-elle disponible ?")
    )
    url_documentation = models.CharField(
        _("URL de la documentation"),
        max_length=500,
        blank=True,
        default='',
        help_text=_("URL de la documentation du protocole")
    )

    # Audit
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)
    id_utilisateur_ajout = models.ForeignKey(
        'users.Role',
        on_delete=models.PROTECT,
        related_name='+',
        db_column='id_utilisateur_ajout',
        verbose_name=_("Créateur")
    )
    id_utilisateur_maj = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_column='id_utilisateur_maj',
        verbose_name=_("Dernier modificateur")
    )

    class Meta:
        db_table = '"general"."t_protocoles"'
        db_table_comment = "Protocoles associés aux suivis/inventaires"
        # #715 — ordre de saisie : les protocoles sont recréés dans l'ordre de
        # la liste à chaque enregistrement (`sync_suivi_protocoles`). Sans ordre,
        # « le premier », que la fiche action édite, changeait d'une lecture à
        # l'autre.
        ordering = ['id_protocole']
        verbose_name = _("Protocole")
        verbose_name_plural = _("Protocoles")

    def __str__(self):
        return self.protocole_campanule_nom or f"Protocole #{self.id_protocole}"


class SuiviInventaire(models.Model):
    """
    Suivi ou inventaire associé à une opération.
    Contient les détails de la bancarisation et du suivi.
    Le protocole est dans une table dédiée (Protocole).
    """

    id_suivi_inventaire = models.AutoField(primary_key=True)
    # Référence du suivi hors de l'instance (`instance:uuid`), le jour où les
    # suivis seront recherchés au hub (docs/fonctionnalites/21-federation.md
    # § Évolutions prévues). Une copie en tire une autre (`_dup`).
    uuid_suivi = models.UUIDField(
        _("Identifiant public"), default=uuid.uuid4, unique=True, editable=False)

    # Champs standalone
    intitule = models.CharField(
        _("Intitulé"),
        max_length=500,
        blank=True,
        default='',
        help_text=_("Nom affiché dans la liste des suivis/inventaires")
    )
    prix_indicatif = models.DecimalField(
        _("Prix indicatif (€/an)"),
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_("Prix indicatif en euros par an")
    )
    id_type_action = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='suivis_type_action',
        db_column='id_type_action',
        verbose_name=_("Type d'action"),
        help_text=_("Code d'action CS associé (ex: CS8 = Inventaire de la faune)"),
        limit_choices_to={'id_type__mnemonique': 'TYPE_ACTION'}
    )
    integre_plan_gestion = models.BooleanField(
        _("Intégré dans un plan de gestion"),
        null=True,
        blank=True,
        help_text=_("Ce suivi est-il intégré dans un plan de gestion ?")
    )
    id_pg = models.ForeignKey(
        'plans.PlanGestion',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='suivis_inventaires',
        db_column='id_pg',
        verbose_name=_("Plan de gestion lié"),
        help_text=_("Plan de gestion associé (optionnel)")
    )
    suit_indicateur = models.BooleanField(
        _("Suit un indicateur"),
        null=True,
        blank=True,
        help_text=_("Le suivi/inventaire permet-il de suivre un indicateur ?")
    )
    type_indicateur = models.CharField(
        _("Type d'indicateur"),
        max_length=50,
        blank=True,
        default='',
        help_text=_("Type d'indicateur (mnémonique nomenclature TYPE_INDICATEUR : ETAT, PRESSION, REPONSE)")
    )
    cible_secondaire = models.CharField(
        _("Cible secondaire"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Cible secondaire du suivi/inventaire")
    )
    # Texte sans limite : la liste grandit avec les habitats cités.
    habitat_ref = models.TextField(
        _("Référentiel habitat"),
        blank=True,
        default='',
        help_text=_("Référentiel habitat associé (noms, conservé pour l'affichage hérité)")
    )
    # Habitats structurés : liste de {cd_hab, lb_hab_fr}. Permet d'afficher les
    # correspondances EUNIS/Corine/Cahiers (qui nécessitent le cd_hab) — le champ
    # texte `habitat_ref` ci-dessus ne stockait que les noms.
    habitats = models.JSONField(
        _("Habitats (structurés)"),
        default=list,
        blank=True,
        help_text=_("Liste d'habitats HabRef : [{cd_hab, lb_hab_fr}, ...]")
    )
    id_statut = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='suivis_statut',
        db_column='id_statut',
        verbose_name=_("Statut"),
        help_text=_("Statut du suivi (En cours, Terminé, A venir)"),
        limit_choices_to={'id_type__mnemonique': 'STATUT_SUIVI'}
    )
    actif = models.BooleanField(
        _("Actif"),
        default=True,
        help_text=_("Suivi actif ou inactif")
    )
    annee_fin_suivi = models.IntegerField(
        _("Année de fin du suivi"),
        null=True,
        blank=True,
        help_text=_("Année de fin du suivi")
    )
    frequence_nombre = models.IntegerField(
        _("Fréquence (nombre)"),
        null=True,
        blank=True,
        help_text=_("Nombre de répétitions")
    )
    frequence_unite = models.CharField(
        _("Fréquence (unité)"),
        max_length=50,
        blank=True,
        null=True,
        help_text=_("Unité de fréquence (jour, semaine, mois, an)")
    )
    frequence_unite_precision = models.CharField(
        _("Précision fréquence (autre)"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Précision si fréquence 'Autre'")
    )
    commentaires = models.TextField(
        _("Commentaires"),
        blank=True,
        default='',
        help_text=_("Détails et commentaires")
    )

    # Détails de l'inventaire ou du suivi
    objectif_principal = models.CharField(
        _("Objectif principal"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Objectif principal de la collecte de données (mnémonique nomenclature OBJECTIF_SUIVI)")
    )
    objectif_secondaire = models.CharField(
        _("Objectif secondaire"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Objectif secondaire optionnel (mnémonique nomenclature OBJECTIF_SUIVI)")
    )
    cibles_principales = models.CharField(
        _("Cible principale"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Cible principale (mnémonique nomenclature CIBLE_SUIVI)")
    )
    # JSON [{cd_nom, nom_complet}…] (#563) : texte sans limite, 255 caractères
    # ne tenaient pas quatre taxons.
    taxon_taxref = models.TextField(
        _("Taxon - Taxref"),
        blank=True,
        default='',
        help_text=_("Référence taxon dans Taxref")
    )
    date_lancement_suivi = models.DateField(
        _("Date de lancement du suivi"),
        null=True,
        blank=True,
        help_text=_("Date de lancement du suivi")
    )

    # Protocoles (N-N vers table dédiée) — #252
    protocoles = models.ManyToManyField(
        Protocole,
        related_name='suivis',
        db_table='"general"."cor_suivi_protocole"',
        blank=True,
        verbose_name=_("Protocoles"),
        help_text=_("Protocoles associés au suivi/inventaire")
    )

    # Bancarisation et stockage
    outil_bancarisation = models.CharField(
        _("Outil de bancarisation"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Outil de bancarisation utilisé")
    )
    outil_saisie = models.CharField(
        _("Outil de saisie"),
        max_length=255,
        blank=True,
        default='',
        help_text=_("Existe t-il un outil de saisie ?")
    )
    transmission_donnee = models.BooleanField(
        _("Transmission de la donnée"),
        null=True,
        blank=True,
        help_text=_("Transmission de la donnée à l'organisme porteur ?")
    )

    # Audit
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)
    id_utilisateur_ajout = models.ForeignKey(
        'users.Role',
        on_delete=models.PROTECT,
        related_name='+',
        db_column='id_utilisateur_ajout',
        verbose_name=_("Créateur")
    )
    id_utilisateur_maj = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_column='id_utilisateur_maj',
        verbose_name=_("Dernier modificateur")
    )

    class Meta:
        db_table = '"general"."t_suivi_inventaires"'
        db_table_comment = "Suivis et inventaires associés aux opérations"
        verbose_name = _("Suivi / Inventaire")
        verbose_name_plural = _("Suivis / Inventaires")

    def __str__(self):
        return self.intitule or f"Suivi #{self.id_suivi_inventaire}"

    def get_plan_de_gestion(self):
        """Implémente l'interface utilisée par CanModifyOnlyDraftPlan (#248)."""
        return self.id_pg


def compute_code_prefix(categorie_action_reserve, type_action):
    """
    Préfixe 2 lettres utilisé pour calculer le code d'affichage d'une action.

    Priorité : `categorie_action_reserve.cd_nomenclature` (CT88, code 2 lettres
    comme SP/CS/IP/...). À défaut, on extrait les lettres de tête de
    `type_action.cd_nomenclature` (CS1.2 → 'CS', IP1 → 'IP'). Si aucun type
    n'est défini, retourne 'AC' (action) par sécurité.

    Fonction module (et non simple propriété) pour être appelable sur des
    valeurs non persistées : la prévisualisation du code avant enregistrement
    (#486) doit appliquer exactement la même règle que `Operation.code_prefix`.
    """
    if categorie_action_reserve is not None:
        code = (getattr(categorie_action_reserve, 'cd_nomenclature', '') or '').strip()
        if code:
            return code[:2].upper()
    if type_action is not None:
        code = (getattr(type_action, 'cd_nomenclature', '') or '').strip()
        if code:
            # Extraire les lettres de tête (CS1 → CS, IP1.1 → IP, SE → SE)
            letters = ''
            for ch in code:
                if ch.isalpha():
                    letters += ch
                else:
                    break
            if letters:
                return letters[:2].upper()
    return 'AC'


class Operation(models.Model):
    """
    Opération (action) rattachée à une métrique (FK simple).
    L'indicateur est déduit via metrique.id_indicateur.
    """

    id_operation = models.AutoField(primary_key=True)
    # #803 — Objet dont celui-ci est la copie dans la version précédente du
    # plan (posé par PlanDuplicationService) : c'est ce lien qui fait suivre le
    # suivi saisi d'une version à l'autre au même rang (apps/plans/suivi_version.py).
    origine = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='copies',
        db_column='id_operation_origine', verbose_name=_("Copié de"))
    libelle = models.CharField(
        _("Libellé"),
        max_length=500,
        help_text=_("Intitulé de l'opération")
    )
    id_priorite = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='operations_priorite',
        db_column='id_priorite',
        verbose_name=_("Priorité"),
        help_text=_("Niveau de priorité de l'opération"),
        limit_choices_to={'id_type__mnemonique': 'PRIORITE_OPERATION'}
    )
    id_type_action = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='operations_type_action',
        db_column='id_type_action',
        verbose_name=_("Type d'action"),
        help_text=_("Type d'action (IP1, CS2, CI2, SP1, etc.). On utilise le référentiel d'Eden 62 en attendant l'élaboration du nouveau référentiel Gestref."),
        limit_choices_to={'id_type__mnemonique': 'TYPE_ACTION'}
    )
    # #228 / 2026-05-12 — Catégorie d'action réserve (CT88). Optionnel.
    # Si rempli, son préfixe (2 lettres) prend le pas sur celui de type_action
    # pour le calcul du code d'affichage (CS1, SP1, ...).
    id_categorie_action_reserve = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='operations_categorie_reserve',
        db_column='id_categorie_action_reserve',
        verbose_name=_("Catégorie d'action réserve"),
        help_text=_("DOMAINES D'ACTIVITÉ réserve CT88"),
        limit_choices_to={'id_type__mnemonique': 'CATEGORIE_ACTION_RESERVE'},
    )
    # #792 — types d'action complémentaires (Q1 → b) : le type principal
    # (`id_type_action`) reste celui du Bilan, des totaux, du code d'affichage
    # et des exports par catégorie ; les complémentaires s'affichent sur la
    # fiche, dans les exports et sont trouvés par l'exploration. Un seul d'entre
    # eux de type CS suffit à faire porter un suivi à l'action (Q3 → a).
    types_action_complementaires = models.ManyToManyField(
        'core.Nomenclature',
        through='CorOperationTypeAction',
        through_fields=('id_operation', 'id_type_action'),
        related_name='operations_type_complementaire',
        blank=True,
        verbose_name=_("Types d'action complémentaires"),
    )
    id_referentiel_operations = models.CharField(
        _("Référentiel opérations"),
        max_length=100,
        blank=True,
        null=True,
        help_text=_("Identifiant dans le référentiel d'opérations")
    )
    code_operation = models.CharField(
        _("Code opération"),
        max_length=100,
        blank=True,
        null=True,
        help_text=_("Code de l'opération")
    )
    # #485 / #526 / #442 — Numéro fixé manuellement dans le code d'affichage
    # (le chiffre de « CS1 », « SP2 »…). NULL = numérotation automatique par
    # ordre de parcours du plan. Quand renseigné, ce numéro est réservé POUR SON
    # PRÉFIXE (ex. CS) : l'action le conserve quel que soit l'ordre (drag & drop),
    # et l'auto-numérotation des autres actions du même préfixe saute cet indice.
    numero_manuel = models.PositiveIntegerField(
        _("Numéro fixé manuellement"),
        null=True,
        blank=True,
        help_text=_("Numéro fixé manuellement dans le code (laisser vide pour la numérotation automatique)")
    )
    description = models.TextField(
        _("Description"),
        blank=True,
        null=True,
        help_text=_("Description détaillée de l'opération")
    )
    # #663 — Action de restauration selon la perception du gestionnaire.
    # NULL = non renseigné (actions antérieures, brouillons) ; le formulaire
    # l'exige à la validation, sans valeur précochée.
    action_restauration = models.BooleanField(
        _("Action de restauration"),
        null=True,
        blank=True,
        help_text=_("Le gestionnaire considère-t-il cette action comme de nature restaurative ?")
    )
    annee_min = models.IntegerField(
        _("Année min"),
        null=True,
        blank=True,
        help_text=_("Année de début de l'opération")
    )
    annee_max = models.IntegerField(
        _("Année max"),
        null=True,
        blank=True,
        help_text=_("Année de fin de l'opération")
    )

    # Lien vers un suivi/inventaire existant
    est_suivi_existant = models.BooleanField(
        _("Inventaire ou suivi existant"),
        default=False,
        help_text=_("Inventaire ou suivi déjà saisi dans le module Mes inventaires et suivis ?")
    )
    id_suivi = models.ForeignKey(
        SuiviInventaire,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='operations',
        db_column='id_suivi',
        verbose_name=_("Suivi / Inventaire lié"),
        help_text=_("Suivi ou inventaire associé à cette opération")
    )

    # Fréquence de l'action
    frequence_nombre = models.IntegerField(
        _("Fréquence (nombre)"),
        null=True,
        blank=True,
        help_text=_("Nombre de répétitions")
    )
    frequence_unite = models.CharField(
        _("Fréquence (unité)"),
        max_length=50,
        blank=True,
        null=True,
        help_text=_("Unité de fréquence (jour, semaine, mois, an)")
    )

    # Acteurs
    operateurs = models.TextField(
        _("Opérateurs"),
        blank=True,
        null=True,
        help_text=_("Opérateurs de l'action")
    )
    partenaires = models.TextField(
        _("Partenaires"),
        blank=True,
        null=True,
        help_text=_("Partenaires de l'action")
    )
    financeurs = models.TextField(
        _("Financeurs"),
        blank=True,
        null=True,
        help_text=_("Financeurs de l'action")
    )

    # Programmation (JSON) - legacy
    programmation_annuelle = models.JSONField(
        _("Programmation annuelle"),
        default=dict,
        blank=True,
        help_text=_('Format: {"2024": true, "2025": false, ...}')
    )
    programmation_mensuelle = models.JSONField(
        _("Programmation mensuelle"),
        default=dict,
        blank=True,
        help_text=_('Format: {"2024": {"1": true, "2": false, ...}}')
    )

    # Template mensuel appliqué identiquement à toutes les années
    programmation_mensuelle_defaut = models.JSONField(
        _("Programmation mensuelle par défaut"),
        default=dict,
        blank=True,
        help_text=_('Template mensuel appliqué à toutes les années en mode récurrent. '
                     'Format: {"1": true, "2": false, ..., "12": true}')
    )

    # Mode de ventilation du budget
    VENTILATION_CHOICES = [
        ('none', _("Aucune")),
        ('by_org', _("Par organisme")),
        ('by_type', _("Par type de budget")),
        ('by_org_type', _("Par organisme et type de budget")),
        # #600 — modes « + type de poste » : même budget, mais le temps de
        # travail se décline par poste (remplace la case « Déclinaison par poste »).
        ('by_type_poste', _("Par type de budget et type de poste")),
        ('by_org_type_poste', _("Par organisme, type de budget et type de poste")),
    ]
    # Modes qui déclinent le temps de travail par poste (#600).
    VENTILATION_POSTE_MODES = ('by_type_poste', 'by_org_type_poste')

    ventilation_mode = models.CharField(
        _("Mode de ventilation"),
        max_length=30,
        choices=VENTILATION_CHOICES,
        default='none',
        help_text=_("Mode de ventilation du budget (aucune, par organisme, par type, les deux)")
    )
    declinaison_par_poste = models.BooleanField(
        _("Déclinaison par poste"),
        default=False,
        help_text=_("Détaille le temps de travail poste par poste (#560). Sinon "
                    "le temps est saisi par organisme quand le budget est "
                    "ventilé par organisme, et reste facultatif autrement.")
    )
    # #600 (retour 08/2026) — deux réglages du tableau de programmation, valables
    # dès que le mode de ventilation intègre le type de budget.
    declinaison_par_type_cout = models.BooleanField(
        _("Déclinaison par type de coût"),
        default=True,
        help_text=_("Détaille le budget en coût salarial / stage / prestataire / "
                    "autres coûts. Décochée, seules les enveloppes "
                    "fonctionnement et investissement sont saisies à la main.")
    )
    cout_salarial_auto = models.BooleanField(
        _("Coût salarial calculé automatiquement"),
        default=True,
        help_text=_("Calcule le coût salarial depuis les jours saisis × le coût "
                    "jour des postes. Décochée, le coût salarial est saisi à la main.")
    )
    # #735 — programmation GLOBALE : budget et temps de travail saisis une fois
    # pour toute la période de l'action (ligne `OperationAnnee` sans année,
    # cf. `annee_globale`), au lieu d'année par année. Les années programmées
    # (périodicité, mois) restent annuelles, le réalisé aussi.
    programmation_globale = models.BooleanField(
        _("Programmation globale sur la période"),
        default=False,
        help_text=_("Budget et temps de travail saisis globalement sur la période "
                    "de l'action plutôt que par année.")
    )

    # Emprise spatiale (PostGIS)
    geom = models.GeometryField(
        _("Emprise spatiale"),
        srid=4326,
        null=True,
        blank=True,
        help_text=_("Emprise géographique de l'opération")
    )
    # #733 — l'emprise reprend celle du/des site(s) de l'action (#410) : mémorisé
    # pour que la case reste cochée à la réouverture. `geom` porte toujours
    # l'union des sites calculée à l'enregistrement.
    emprise_suit_sites = models.BooleanField(
        _("Emprise identique à celle du/des site(s)"),
        default=False,
        help_text=_("L'emprise de l'action reprend celle du ou des sites sélectionnés.")
    )

    # #367 / #227 — Rattachement direct à un indicateur (état ou pression).
    # Permet de créer une action « dans l'indicateur » sans métrique préalable.
    # Le lien vers une/des métrique(s) (M2M ci-dessous) devient alors optionnel.
    id_indicateur = models.ForeignKey(
        'plans.Indicateur',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='operations',
        db_column='id_indicateur',
        verbose_name=_("Indicateur"),
        help_text=_("Indicateur (état ou pression) auquel l'action est rattachée, sans passer par une métrique")
    )

    # M2M vers Métriques (une opération peut être liée à plusieurs métriques)
    metriques = models.ManyToManyField(
        'plans.Metrique',
        through='CorOperationMetrique',
        related_name='operations',
        blank=True,
        verbose_name=_("Métriques"),
        help_text=_("Métriques associées à cette opération")
    )

    # M2M vers Site (zones d'application)
    sites = models.ManyToManyField(
        'users.Site',
        through='CorOperationSite',
        related_name='operations',
        blank=True
    )

    # #249 / #261 — Ordre d'affichage parmi les opérations d'une métrique.
    # Mis à jour côté frontend via drag-and-drop. 0 = en tête.
    ordre = models.PositiveIntegerField(
        _("Ordre"),
        default=0,
        db_index=True,
        help_text=_("Ordre d'affichage parmi les opérations d'une métrique (0 = haut)")
    )

    # #251 — Statut éditorial : 'draft' tant que l'action n'a pas été validée
    # explicitement (tous les champs requis remplis via le bouton "Valider").
    # Permet d'afficher une chip "Brouillon" dans les listes.
    #
    # Default = 'valide' : c'est la valeur conservatrice (compatible avec le
    # comportement historique d'avant #251 et avec les opérations créées via
    # l'admin ou les seeders qui sont par construction "complètes"). Seul le
    # frontend (saveDraft) positionne explicitement 'draft'.
    STATUT_DRAFT = 'draft'
    STATUT_VALIDE = 'valide'
    STATUT_CHOICES = [
        (STATUT_DRAFT, _("Brouillon")),
        (STATUT_VALIDE, _("Validé")),
    ]
    statut = models.CharField(
        _("Statut"),
        max_length=10,
        choices=STATUT_CHOICES,
        default=STATUT_VALIDE,
        db_index=True,
        help_text=_("Brouillon tant que l'action n'a pas été validée explicitement")
    )

    # Audit
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)
    # #930 — dernière fois que la programmation de l'action (mode de
    # ventilation, cases du tableau, années) a été enregistrée par le
    # formulaire ou un import. `date_maj`, lui, bouge aussi quand on lie
    # l'action à un indicateur : il ne dit pas quel paramétrage reprendre pour
    # une nouvelle action (`ventilation-defaults`). Vide avant #930.
    date_maj_programmation = models.DateTimeField(
        _("Programmation enregistrée le"), null=True, blank=True, editable=False,
    )
    id_utilisateur_ajout = models.ForeignKey(
        'users.Role',
        on_delete=models.PROTECT,
        related_name='+',
        db_column='id_utilisateur_ajout',
        verbose_name=_("Créateur")
    )
    id_utilisateur_maj = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_column='id_utilisateur_maj',
        verbose_name=_("Dernier modificateur")
    )

    class Meta:
        db_table = '"general"."t_operations"'
        db_table_comment = "Opérations (actions) des plans de gestion"
        verbose_name = _("Opération")
        verbose_name_plural = _("Opérations")
        ordering = ['ordre', 'id_operation']

    def __str__(self):
        return self.libelle

    def get_plan_de_gestion(self):
        """
        Implémente l'interface utilisée par CanModifyOnlyDraftPlan (#248).
        Une opération est rattachée au plan via :
          - son suivi/inventaire (id_suivi → SuiviInventaire.id_pg) en priorité,
          - sinon une de ses métriques (M2M via CorOperationMetrique),
          - sinon son indicateur direct (id_indicateur, #367).
        Note : un suivi peut être orphelin (id_pg=None), auquel cas on
        retombe sur les métriques puis l'indicateur.
        """
        if self.id_suivi_id:
            try:
                plan = self.id_suivi.id_pg
                if plan is not None:
                    return plan
            except Exception:
                pass
        first_metrique = self.metriques.first() if hasattr(self, "metriques") else None
        if first_metrique is not None:
            return first_metrique.get_plan_de_gestion()
        # #367 — action rattachée directement à un indicateur (sans métrique)
        if self.id_indicateur_id:
            try:
                return self.id_indicateur.get_plan_de_gestion()
            except Exception:
                pass
        return None

    def complementaires(self):
        """#792 — types complémentaires, dans l'ordre de saisie."""
        return [c.id_type_action for c in sorted(
            self.types_complementaires_lignes.all(), key=lambda c: (c.ordre, c.pk))]

    def type_de_suivi(self):
        """#792 (Q3 → a) — type CS qui fait porter un suivi à l'action : le
        principal s'il est CS, sinon le premier complémentaire CS ; None si
        aucun de ses types n'est CS."""
        from .referentiel_actions import est_cs
        for t in [self.id_type_action, *(self.complementaires() if self.pk else [])]:
            if est_cs(t):
                return t
        return None

    @property
    def code_prefix(self):
        """
        Préfixe 2 lettres utilisé pour calculer le code d'affichage.

        Délègue à `compute_code_prefix()` (#486 : la prévisualisation avant
        enregistrement doit appliquer exactement la même règle sur des valeurs
        de formulaire non encore persistées).
        """
        categorie = None
        if self.id_categorie_action_reserve_id:
            try:
                categorie = self.id_categorie_action_reserve
            except Exception:
                categorie = None
        type_action = None
        if self.id_type_action_id:
            try:
                type_action = self.id_type_action
            except Exception:
                type_action = None
        return compute_code_prefix(categorie, type_action)

    # #355 — Réalisation GLOBALE (sur toute la période du PG).
    # Libellés des niveaux (alignés sur la nomenclature NIVEAU_REALISATION) pour
    # exposer un libellé sans requête supplémentaire lors de la sérialisation.
    NIVEAU_REALISATION_LABELS = {
        'NON_DEMARRE': 'Non démarré',
        'EN_COURS': 'En cours',
        'PARTIEL': 'Partiel',
        'TERMINE': 'Terminé',
        'ABANDONNE': 'Abandonné',
        'REPORTE': 'Reporté',
        'NON_REALISE': 'Non réalisée',  # #379
    }

    def compute_niveau_realisation_global(self, annees=None, ajustements=None):
        """
        #355 — Calcule le niveau de réalisation GLOBAL d'une action sur la période,
        à partir des réalisations annuelles de ses années *programmées*.

        `annees` restreint le calcul à un sous-ensemble d'OperationAnnee (portée
        « Mi-parcours » du Bilan) ; par défaut, toutes les années de l'action.

        Années programmées = OperationAnnee avec periodicite=True (à défaut, toutes
        les années de l'opération). Règle :
          - aucune année programmée                       → None
          - aucune réalisation saisie                     → NON_DEMARRE
          - toutes les années programmées TERMINE         → TERMINE
          - uniquement ABANDONNE / uniquement REPORTE      → ABANDONNE / REPORTE
          - au moins une TERMINE/EN_COURS (mais pas toutes)→ EN_COURS
          - uniquement des PARTIEL                          → PARTIEL
          - sinon                                          → NON_DEMARRE

        Renvoie le mnémonique (str) ou None. Mapping volontairement conservateur :
        une action récurrente réalisée 1 an sur 10 reste « En cours », pas « Terminé ».

        #794 — « programmée » se lit sur la planification annuelle ajustée
        (``ajustements`` : {(id_operation, année): AjustementAnnuel}, lus sur
        l'action à défaut) : une année reportée ne compte plus, une année
        planifiée par l'ajustement compte — sur toute la période, même sans
        ligne au plan (rien de réalisé).
        """
        from .planification_annuelle import PLANIFIEE, est_planifiee

        sur_la_periode = annees is None
        annees = list(self.operation_annees.all() if annees is None else annees)
        if ajustements is None:
            ajustements = {(self.pk, aj.annee): aj for aj in self.ajustements_annuels.all()}
        programmed = [oa for oa in annees if est_planifiee(oa, ajustements)]
        vues = {oa.annee for oa in annees}
        sans_ligne = [] if not sur_la_periode else [
            annee for (op_id, annee), aj in ajustements.items()
            if op_id == self.pk and annee not in vues and aj.statut == PLANIFIEE]
        if not programmed and not sans_ligne:
            programmed = annees
        if not programmed and not sans_ligne:
            return None

        mnems = []
        for oa in programmed:
            real = getattr(oa, 'realisation', None)
            if real is not None and real.id_niveau_realisation_id:
                mnems.append(real.id_niveau_realisation.mnemonique)
            else:
                mnems.append(None)
        mnems.extend(None for _ in sans_ligne)

        filled = [m for m in mnems if m]
        if not filled:
            return 'NON_DEMARRE'

        unique = set(filled)
        if filled and all(m == 'TERMINE' for m in mnems):
            return 'TERMINE'
        if unique == {'ABANDONNE'}:
            return 'ABANDONNE'
        if unique == {'REPORTE'}:
            return 'REPORTE'
        if unique == {'NON_REALISE'}:
            return 'NON_REALISE'  # #379 — toutes les années programmées non réalisées
        if unique <= {'NON_DEMARRE', 'NON_REALISE'}:
            # Ni progression ni terminaison : non réalisé si au moins une année
            # explicitement « non réalisée », sinon simplement non démarré.
            return 'NON_REALISE' if 'NON_REALISE' in unique else 'NON_DEMARRE'
        if 'TERMINE' in unique or 'EN_COURS' in unique:
            return 'EN_COURS'
        if 'PARTIEL' in unique:
            return 'PARTIEL'
        return 'NON_DEMARRE'

    @property
    def annee_globale(self):
        """#735 — ligne de programmation globale (sans année), ou None."""
        cache = getattr(self, '_prefetched_annee_globale', None)
        if cache is not None:
            return cache[0] if cache else None
        return OperationAnnee.tous.filter(id_operation=self, annee__isnull=True).first()

    @property
    def realisation_globale_override(self):
        """Objet OperationRealisationGlobale (surcharge manuelle) ou None."""
        return getattr(self, 'realisation_globale', None)

    def get_niveau_realisation_global(self):
        """
        Mnémonique effectif du niveau global : la surcharge manuelle si elle existe,
        sinon le calcul automatique (#355, statut hybride).
        """
        ov = self.realisation_globale_override
        if ov is not None and ov.id_niveau_realisation_id:
            return ov.id_niveau_realisation.mnemonique
        return self.compute_niveau_realisation_global()

    def get_niveau_realisation_global_label(self):
        """Libellé lisible du niveau global effectif (ou None)."""
        mnem = self.get_niveau_realisation_global()
        return self.NIVEAU_REALISATION_LABELS.get(mnem) if mnem else None

    def is_niveau_realisation_global_manuel(self):
        """True si le niveau global est issu d'une surcharge manuelle."""
        ov = self.realisation_globale_override
        return bool(ov is not None and ov.id_niveau_realisation_id)

    def get_declinaison_par_type_cout_realise(self):
        """
        #741 — réalisé détaillé par type de coût : toujours si la programmation
        l'est (on ne peut pas suivre moins finement qu'on n'a prévu), sinon au
        choix du suivi.
        """
        if self.declinaison_par_type_cout:
            return True
        ov = self.realisation_globale_override
        return bool(ov is not None and ov.declinaison_par_type_cout_realise)

    def temps_par_poste(self):
        """Temps de travail PROGRAMMÉ décliné par poste (#600) : modes « + type
        de poste », ou case « Déclinaison par type de poste » de la fiche action.
        Les coûts détaillés ne l'imposent plus (retour 28/10, sur #735)."""
        return (self.ventilation_mode in self.VENTILATION_POSTE_MODES
                or bool(self.declinaison_par_poste))

    def get_declinaison_par_poste_realise(self):
        """
        #760 — temps réalisé saisi par poste : toujours si la programmation l'est
        (on ne suit pas moins finement qu'on n'a prévu), sinon au choix du suivi
        (décoché par défaut, « aucune ventilation » comprise).
        """
        if self.temps_par_poste():
            return True
        ov = self.realisation_globale_override
        return bool(ov is not None and ov.declinaison_par_poste_realise)

    def reglages_suivi_definis(self):
        """#761 — les déclinaisons du suivi (#741 / #760) ont-elles été posées
        pour cette action ? Sinon, le suivi propose celles du 1er suivi du plan."""
        ov = self.realisation_globale_override
        return bool(ov is not None and (
            ov.declinaison_par_type_cout_realise is not None
            or ov.declinaison_par_poste_realise is not None))

    def get_cout_salarial_auto_realise(self):
        """#741 — coût salarial réalisé calculé (jours × coût jour) ou saisi au suivi."""
        ov = self.realisation_globale_override
        if ov is not None and ov.cout_salarial_auto_realise is not None:
            return ov.cout_salarial_auto_realise
        # #735 — programmation sans temps par poste : sa case est sans objet, et
        # le temps n'y a pas de coût jour. Le réalisé détaillé au seul suivi part
        # donc en coût salarial saisi, sauf choix contraire au suivi.
        if not self.temps_par_poste():
            return False
        return self.cout_salarial_auto

    def get_niveau_realisation_global_commentaire(self):
        """Commentaire global de l'action (page globale) ou None (#356)."""
        ov = self.realisation_globale_override
        return ov.commentaire_override if ov else None


class CorOperationTypeAction(models.Model):
    """#792 — type d'action complémentaire d'une action (Gestref).

    ``type_avant_passage`` / ``passage`` : type remplacé par un passage de
    référentiel (correspondance sûre ou probable), pour pouvoir l'annuler. Une
    correspondance à arbitrer garde l'ancien type, que le gestionnaire remplace
    dans la fiche action.
    """

    id = models.AutoField(primary_key=True)
    id_operation = models.ForeignKey(
        Operation, on_delete=models.CASCADE, db_column='id_operation',
        related_name='types_complementaires_lignes', verbose_name=_("Opération"))
    id_type_action = models.ForeignKey(
        'core.Nomenclature', on_delete=models.CASCADE, db_column='id_type_action',
        related_name='+', verbose_name=_("Type d'action"),
        limit_choices_to={'id_type__mnemonique': 'TYPE_ACTION'})
    ordre = models.PositiveSmallIntegerField(_("Ordre"), default=0)
    type_avant_passage = models.ForeignKey(
        'core.Nomenclature', on_delete=models.SET_NULL, null=True, blank=True,
        db_column='id_type_avant_passage', related_name='+',
        verbose_name=_("Type avant le passage de référentiel"))
    passage = models.ForeignKey(
        'plans.PassageReferentielActions', on_delete=models.SET_NULL, null=True, blank=True,
        db_column='id_passage', related_name='types_complementaires',
        verbose_name=_("Passage de référentiel"))

    @classmethod
    def copier(cls, ancienne, nouvelle):
        """Copie d'une action (nouvelle version du plan, copie d'élément)."""
        cls.objects.bulk_create([
            cls(id_operation=nouvelle, id_type_action_id=l.id_type_action_id, ordre=l.ordre)
            for l in cls.objects.filter(id_operation=ancienne)])

    class Meta:
        db_table = '"general"."cor_operation_type_action"'
        db_table_comment = "Types d'action complémentaires d'une opération (#792)"
        verbose_name = _("Type d'action complémentaire")
        verbose_name_plural = _("Types d'action complémentaires")
        unique_together = ['id_operation', 'id_type_action']
        ordering = ['ordre', 'id']


class CorOperationSite(models.Model):
    """
    Table de liaison entre Opérations et Sites (zones d'application).
    """

    id = models.AutoField(primary_key=True)
    id_operation = models.ForeignKey(
        Operation,
        on_delete=models.CASCADE,
        db_column='id_operation',
        verbose_name=_("Opération")
    )
    id_site = models.ForeignKey(
        'users.Site',
        on_delete=models.CASCADE,
        db_column='id_site',
        verbose_name=_("Site")
    )

    class Meta:
        db_table = '"general"."cor_operation_site"'
        db_table_comment = "Liaison opérations - sites"
        verbose_name = _("Opération - Site")
        verbose_name_plural = _("Opérations - Sites")
        unique_together = ['id_operation', 'id_site']

    def __str__(self):
        return f"Opération {self.id_operation_id} - Site {self.id_site_id}"


class CorOperationMetrique(models.Model):
    """
    Table de liaison entre Opérations et Métriques.
    """

    id = models.AutoField(primary_key=True)
    id_operation = models.ForeignKey(
        Operation,
        on_delete=models.CASCADE,
        db_column='id_operation',
        verbose_name=_("Opération")
    )
    id_metrique = models.ForeignKey(
        'plans.Metrique',
        on_delete=models.CASCADE,
        db_column='id_metrique',
        verbose_name=_("Métrique")
    )

    class Meta:
        db_table = '"general"."cor_operation_metrique"'
        db_table_comment = "Liaison opérations - métriques"
        verbose_name = _("Opération - Métrique")
        verbose_name_plural = _("Opérations - Métriques")
        unique_together = ['id_operation', 'id_metrique']

    def __str__(self):
        return f"Opération {self.id_operation_id} - Métrique {self.id_metrique_id}"


class OperationAnneeManager(models.Manager):
    """
    #735 — n'expose que les lignes ANNUELLES : la ligne globale (sans année)
    d'une action programmée globalement ne doit apparaître dans aucune lecture
    « par année » (exports, bilan, statuts, suivi). Comme gestionnaire par
    défaut, il filtre aussi `operation.operation_annees` et ses prefetch. La
    ligne globale se lit par `OperationAnnee.tous` / `Operation.annee_globale`.
    """

    def get_queryset(self):
        return super().get_queryset().filter(annee__isnull=False)


class OperationAnnee(models.Model):
    """
    Programmation annuelle d'une opération.
    Une ligne par année entre annee_min et annee_max de l'opération.

    #735 — une ligne SANS année porte le budget et le temps de travail d'une
    action programmée globalement (`Operation.programmation_globale`).
    """

    objects = OperationAnneeManager()
    tous = models.Manager()

    id_operation_annee = models.AutoField(primary_key=True)
    id_operation = models.ForeignKey(
        Operation,
        on_delete=models.CASCADE,
        related_name='operation_annees',
        db_column='id_operation',
        verbose_name=_("Opération")
    )
    annee = models.IntegerField(_("Année"), null=True, blank=True)
    periodicite = models.BooleanField(_("Périodicité"), default=False)
    budget = models.DecimalField(
        _("Budget prévisionnel (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    etp = models.DecimalField(
        _("Travail prévisionnel (jours)"),
        max_digits=8, decimal_places=2,
        null=True, blank=True
    )
    budget_fonctionnement = models.DecimalField(
        _("Budget fonctionnement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True,
        help_text=_("Utilisé en mode ventilation par type de budget (sans organismes)")
    )
    budget_investissement = models.DecimalField(
        _("Budget investissement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True,
        help_text=_("Utilisé en mode ventilation par type de budget (sans organismes)")
    )
    # #624 — détail des coûts au niveau de l'année, miroir exact de
    # `OperationAnneeOrganisme` : le mode « par type de budget + type de poste »
    # affiche la même décomposition que la ventilation maximale, simplement
    # sans déclinaison par organisme gestionnaire. Le coût salarial n'est pas
    # stocké : il se calcule (jours des postes × coût jour).
    # #600 (retour 08/2026) — coût salarial SAISI, utilisé quand l'action est en
    # « saisie manuelle du coût salarial » (`Operation.cout_salarial_auto=False`).
    # En saisie automatique il reste calculé (jours × coût jour) et non stocké.
    cout_salarial = models.DecimalField(
        _("Coût salarial saisi — fonctionnement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    cout_salarial_invest = models.DecimalField(
        _("Coût salarial saisi — investissement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    cout_stage = models.DecimalField(
        _("Coût stage (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True,
        help_text=_("Utilisé en mode ventilation 'by_type_poste' (sans organismes)")
    )
    cout_prestataire = models.DecimalField(
        _("Coût prestataire — fonctionnement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    autre_cout = models.DecimalField(
        _("Autre coût — fonctionnement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    autre_cout_commentaire = models.CharField(
        _("Commentaire autre coût — fonctionnement"),
        max_length=255, blank=True, default=''
    )
    cout_prestataire_invest = models.DecimalField(
        _("Coût prestataire — investissement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    autre_cout_invest = models.DecimalField(
        _("Autre coût — investissement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    autre_cout_invest_commentaire = models.CharField(
        _("Commentaire autre coût — investissement"),
        max_length=255, blank=True, default=''
    )
    periodicite_mensuelle = models.JSONField(
        _("Périodicité mensuelle"),
        default=dict, blank=True,
        help_text=_('Format: {"1": true, "2": false, ..., "12": true}')
    )
    geom = models.GeometryField(
        _("Emprise spatiale"),
        srid=4326, null=True, blank=True
    )

    class Meta:
        db_table = '"general"."t_operation_annees"'
        db_table_comment = "Programmation annuelle des opérations"
        verbose_name = _("Année d'opération")
        verbose_name_plural = _("Années d'opération")
        unique_together = ['id_operation', 'annee']
        ordering = ['annee']
        base_manager_name = 'tous'
        constraints = [
            # Une seule ligne globale par action (#735).
            models.UniqueConstraint(
                fields=['id_operation'],
                condition=models.Q(annee__isnull=True),
                name='uniq_operation_annee_globale',
            ),
        ]

    def __str__(self):
        return f"Opération {self.id_operation_id} - {self.annee or 'global'}"

    def get_plan_de_gestion(self):
        """Plan de rattachement (contrôle du droit d'écrire, apps/plans/ecriture.py)."""
        return self.id_operation.get_plan_de_gestion() if self.id_operation_id else None


class OperationAnneeOrganisme(models.Model):
    """
    Ventilation budget/travail par organisme pour une année d'opération.
    """

    id_operation_annee_organisme = models.AutoField(primary_key=True)
    id_operation_annee = models.ForeignKey(
        OperationAnnee,
        on_delete=models.CASCADE,
        related_name='organismes',
        db_column='id_operation_annee',
        verbose_name=_("Année d'opération")
    )
    id_organisme = models.ForeignKey(
        'users.BibOrganismes',
        on_delete=models.PROTECT,  # supprimer l'organisme effacerait sa ventilation (budget, réalisé)
        db_column='id_organisme',
        verbose_name=_("Organisme")
    )
    budget_fonctionnement = models.DecimalField(
        _("Budget fonctionnement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    budget_investissement = models.DecimalField(
        _("Budget investissement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    # #600 — coûts additionnels par organisme/année. Le coût salarial n'est pas
    # stocké tant qu'il est calculé (jours des postes × coût jour) ; il l'est
    # quand l'action passe en saisie manuelle (`cout_salarial_auto=False`).
    cout_salarial = models.DecimalField(
        _("Coût salarial saisi — fonctionnement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    cout_salarial_invest = models.DecimalField(
        _("Coût salarial saisi — investissement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    cout_stage = models.DecimalField(
        _("Coût stage (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    # #602 — coûts de FONCTIONNEMENT (variante historique conservée telle quelle).
    cout_prestataire = models.DecimalField(
        _("Coût prestataire — fonctionnement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    autre_cout = models.DecimalField(
        _("Autre coût — fonctionnement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    autre_cout_commentaire = models.CharField(
        _("Commentaire autre coût — fonctionnement"),
        max_length=255, blank=True, default=''
    )
    # #602 — variantes INVESTISSEMENT (mode « par organisme + type de budget +
    # type de poste » : détail des coûts séparé fonctionnement / investissement).
    cout_prestataire_invest = models.DecimalField(
        _("Coût prestataire — investissement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    autre_cout_invest = models.DecimalField(
        _("Autre coût — investissement (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    autre_cout_invest_commentaire = models.CharField(
        _("Commentaire autre coût — investissement"),
        max_length=255, blank=True, default=''
    )
    etp = models.DecimalField(
        _("Travail prévisionnel (jours)"),
        max_digits=8, decimal_places=2,
        null=True, blank=True
    )

    class Meta:
        db_table = '"general"."t_operation_annee_organismes"'
        db_table_comment = "Ventilation budget/travail par organisme et par année"
        verbose_name = _("Organisme - Année d'opération")
        verbose_name_plural = _("Organismes - Années d'opération")
        unique_together = ['id_operation_annee', 'id_organisme']
        ordering = ['id_organisme__nom_organisme']

    def __str__(self):
        return f"OpAnnée {self.id_operation_annee_id} - Org {self.id_organisme_id}"

    def get_plan_de_gestion(self):
        """Plan de rattachement (contrôle du droit d'écrire, apps/plans/ecriture.py)."""
        return self.id_operation_annee.get_plan_de_gestion() if self.id_operation_annee_id else None


class Financeur(models.Model):
    """
    #790 — Financeur d'un plan de gestion (« Postes / RH / Financeurs »).

    Un nom et une catégorie — de la liste ``CATEGORIE_FINANCE`` ou, à défaut,
    une catégorie libre propre à ce plan (``categorie_libre``, jamais ajoutée à
    la liste commune). Même nom + même catégorie = un seul financeur. Les
    actions y renvoient par ``FinanceOperation.id_financeur`` (montant prévu
    global, facultatif) ; le suivi par ``RealisationFinanceur`` (montant
    annuel). Le financement ne sort jamais de l'instance (fiche publique).
    """

    id_financeur = models.AutoField(primary_key=True)
    id_pg = models.ForeignKey(
        'plans.PlanGestion', on_delete=models.CASCADE, related_name='financeurs',
        db_column='id_pg', verbose_name=_("Plan de gestion"),
    )
    nom = models.CharField(_("Nom"), max_length=255)
    id_categorie = models.ForeignKey(
        'core.Nomenclature', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='financeurs_categorie', db_column='id_categorie',
        verbose_name=_("Catégorie"),
        limit_choices_to={'id_type__mnemonique': 'CATEGORIE_FINANCE'},
    )
    categorie_libre = models.CharField(
        _("Autre catégorie"), max_length=255, blank=True, default='',
        help_text=_("Catégorie hors liste, propre à ce plan."),
    )
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)

    class Meta:
        db_table = '"general"."t_financeurs"'
        db_table_comment = "Financeurs d'un plan de gestion (#790)"
        verbose_name = _("Financeur")
        verbose_name_plural = _("Financeurs")
        ordering = ['nom', 'id_financeur']
        # #838 — un financeur par (plan, nom, catégorie), casse comprise, comme
        # `pour()` : deux créations simultanées ne font plus de doublon.
        constraints = [
            models.UniqueConstraint(
                models.F('id_pg'), Lower('nom'), models.F('id_categorie'), Lower('categorie_libre'),
                name='financeur_unique_plan_nom_categorie', nulls_distinct=False),
        ]

    def __str__(self):
        return self.nom

    @property
    def categorie_affichage(self) -> str:
        if self.id_categorie_id:
            return self.id_categorie.label
        return self.categorie_libre or ''

    @classmethod
    def pour(cls, plan, nom, id_categorie=None, categorie_libre=''):
        """Financeur du plan de ce nom et de cette catégorie (créé au besoin)."""
        nom = (nom or '').strip()
        cat_id = getattr(id_categorie, 'pk', id_categorie)
        libre = '' if cat_id else (categorie_libre or '').strip()
        existant = cls.objects.filter(
            id_pg=plan, nom__iexact=nom, id_categorie_id=cat_id,
            categorie_libre__iexact=libre,
        ).first()
        return existant or cls.objects.create(
            id_pg=plan, nom=nom, id_categorie_id=cat_id, categorie_libre=libre)

    def get_plan_de_gestion(self):
        """Plan de rattachement (contrôle du droit d'écrire, apps/plans/ecriture.py)."""
        return self.id_pg


class FinanceOperation(models.Model):
    """
    Source de financement d'une opération.

    #790 — rattachée au financeur du plan (``id_financeur``), avec un montant
    prévu **global sur l'action** (facultatif). ``libelle`` / ``id_categorie``
    restent la copie du financeur, lue par les exports et l'exploration.
    """

    id_finance_operation = models.AutoField(primary_key=True)
    id_operation = models.ForeignKey(
        Operation,
        on_delete=models.CASCADE,
        related_name='finances',
        db_column='id_operation',
        verbose_name=_("Opération")
    )
    id_financeur = models.ForeignKey(
        Financeur, on_delete=models.CASCADE, null=True, blank=True,
        related_name='financements', db_column='id_financeur',
        verbose_name=_("Financeur"),
    )
    montant = models.DecimalField(
        _("Montant prévu (€)"), max_digits=12, decimal_places=2, null=True, blank=True,
        help_text=_("Montant global sur l'action (facultatif, #790)."),
    )
    libelle = models.CharField(_("Libellé"), max_length=255)
    id_categorie = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='finances_categorie',
        db_column='id_categorie',
        verbose_name=_("Catégorie de financement"),
        limit_choices_to={'id_type__mnemonique': 'CATEGORIE_FINANCE'}
    )

    class Meta:
        db_table = '"general"."t_finances_operations"'
        db_table_comment = "Sources de financement des opérations"
        verbose_name = _("Financement d'opération")
        verbose_name_plural = _("Financements d'opération")
        ordering = ['libelle']

    def __str__(self):
        return f"{self.libelle} (Opération {self.id_operation_id})"

    def get_plan_de_gestion(self):
        """Plan de rattachement (contrôle du droit d'écrire, apps/plans/ecriture.py)."""
        return self.id_operation.get_plan_de_gestion() if self.id_operation_id else None


class RealisationOperationAnnee(models.Model):
    """
    Suivi annuel de la réalisation d'une opération (1-1 avec OperationAnnee).
    Contient les valeurs réalisées au niveau de l'année :
      - niveau de réalisation, périodicité réalisée,
      - budget et travail réalisés quand la ventilation ne porte pas sur les organismes,
      - commentaires et emprise spatiale réalisée.
    Les valeurs ventilées par organisme sont stockées dans RealisationOperationAnneeOrganisme.
    """

    id_realisation_operation_annee = models.AutoField(primary_key=True)
    id_operation_annee = models.OneToOneField(
        OperationAnnee,
        on_delete=models.CASCADE,
        related_name='realisation',
        db_column='id_operation_annee',
        verbose_name=_("Année d'opération")
    )
    id_niveau_realisation = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='realisations_niveau',
        db_column='id_niveau_realisation',
        verbose_name=_("Niveau de réalisation"),
        limit_choices_to={'id_type__mnemonique': 'NIVEAU_REALISATION'}
    )
    periodicite_realisee = models.BooleanField(
        _("Périodicité réalisée"),
        default=False
    )
    periodicite_mensuelle_realisee = models.JSONField(
        _("Périodicité mensuelle réalisée"),
        default=dict,
        blank=True,
        help_text=_('Format: {"1": true, "2": false, ..., "12": true}')
    )
    commentaires = models.TextField(
        _("Détails / commentaires"),
        blank=True,
        null=True
    )
    geom_realisee = models.GeometryField(
        _("Emprise spatiale réalisée"),
        srid=4326,
        null=True,
        blank=True
    )
    budget_realise = models.DecimalField(
        _("Budget réalisé (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True,
        help_text=_("Utilisé quand ventilation_mode = 'none'")
    )
    budget_fonctionnement_realise = models.DecimalField(
        _("Budget fonctionnement réalisé (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True,
        help_text=_("Utilisé quand ventilation_mode = 'by_type' (sans organisme)")
    )
    budget_investissement_realise = models.DecimalField(
        _("Budget investissement réalisé (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True,
        help_text=_("Utilisé quand ventilation_mode = 'by_type' (sans organisme)")
    )
    etp_realise = models.DecimalField(
        _("Travail réalisé (jours)"),
        max_digits=8, decimal_places=2,
        null=True, blank=True,
        help_text=_("Utilisé quand ventilation_mode ne porte pas sur les organismes")
    )
    # #624 — détail des coûts RÉALISÉS au niveau de l'année, miroir du
    # prévisionnel porté par `OperationAnnee` (mode « par type de budget +
    # type de poste »). Le coût salarial réalisé se calcule (jours × coût jour)
    # sauf en saisie manuelle (#722, champs ci-dessous).
    # #722 — coût salarial RÉALISÉ saisi, quand l'action est en « saisie
    # manuelle du coût salarial » (`Operation.cout_salarial_auto=False`, ou
    # mode par type de budget sans poste). En saisie automatique il reste
    # calculé (jours réalisés × coût jour) et n'est pas stocké.
    cout_salarial_realise = models.DecimalField(
        _("Coût salarial réalisé saisi — fonctionnement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    cout_salarial_invest_realise = models.DecimalField(
        _("Coût salarial réalisé saisi — investissement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    cout_stage_realise = models.DecimalField(
        _("Coût stage réalisé (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    cout_prestataire_realise = models.DecimalField(
        _("Coût prestataire réalisé — fonctionnement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    autre_cout_realise = models.DecimalField(
        _("Autre coût réalisé — fonctionnement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    autre_cout_commentaire_realise = models.CharField(
        _("Commentaire autre coût réalisé — fonctionnement"),
        max_length=255, blank=True, default=''
    )
    cout_prestataire_invest_realise = models.DecimalField(
        _("Coût prestataire réalisé — investissement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    autre_cout_invest_realise = models.DecimalField(
        _("Autre coût réalisé — investissement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    autre_cout_invest_commentaire_realise = models.CharField(
        _("Commentaire autre coût réalisé — investissement"),
        max_length=255, blank=True, default=''
    )
    # #541 — Opérateur(s) et financeur(s) RÉALISÉS pour l'année, distincts des
    # valeurs prévues portées par l'Operation. Saisis dans le suivi (par année).
    operateurs_realises = models.TextField(
        _("Opérateur(s) réalisé(s)"),
        blank=True,
        default='',
        help_text=_("Opérateur(s) ayant réellement conduit l'action cette année")
    )
    financeurs_realises = models.TextField(
        _("Financeur(s) réalisé(s)"),
        blank=True,
        default='',
        help_text=_("Financeur(s) et type de financement réellement mobilisés cette année")
    )
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)
    id_utilisateur_maj = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_column='id_utilisateur_maj',
        verbose_name=_("Dernier modificateur")
    )

    class Meta:
        db_table = '"general"."t_realisation_operation_annees"'
        db_table_comment = "Suivi de réalisation annuel d'une opération"
        verbose_name = _("Réalisation annuelle d'opération")
        verbose_name_plural = _("Réalisations annuelles d'opération")
        ordering = ['id_operation_annee__annee']

    def __str__(self):
        return f"Réalisation OpAnnée {self.id_operation_annee_id}"

    def get_plan_de_gestion(self):
        """Permet le scoping par plan via OperationAnnee → Operation."""
        try:
            return self.id_operation_annee.id_operation.get_plan_de_gestion()
        except Exception:
            return None


class RealisationFinanceur(models.Model):
    """
    #790 — Montant réalisé d'un financeur sur une année du suivi. Un financeur
    non prévu par l'action peut y figurer. Le réalisé est annuel, le prévu
    global : on compare le total réalisé au prévu (comme #735).
    """

    id_realisation_financeur = models.AutoField(primary_key=True)
    id_realisation_operation_annee = models.ForeignKey(
        RealisationOperationAnnee, on_delete=models.CASCADE,
        related_name='financeurs', db_column='id_realisation_operation_annee',
    )
    id_financeur = models.ForeignKey(
        Financeur, on_delete=models.CASCADE, related_name='realisations',
        db_column='id_financeur',
    )
    montant = models.DecimalField(
        _("Montant réalisé (€)"), max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        db_table = '"general"."t_realisations_financeurs"'
        db_table_comment = "Montants réalisés par financeur et par année (#790)"
        constraints = [models.UniqueConstraint(
            fields=['id_realisation_operation_annee', 'id_financeur'],
            name='uniq_realisation_financeur')]
        ordering = ['id_realisation_financeur']

    def get_plan_de_gestion(self):
        """Plan de rattachement (contrôle du droit d'écrire, apps/plans/ecriture.py)."""
        return self.id_financeur.id_pg if self.id_financeur_id else None


class RealisationOperationAnneeOrganisme(models.Model):
    """
    Ventilation par organisme des valeurs réalisées (1-1 avec OperationAnneeOrganisme).
    Utilisée quand ventilation_mode est 'by_org' ou 'by_org_type'.
    """

    id_realisation_op_annee_organisme = models.AutoField(primary_key=True)
    id_operation_annee_organisme = models.OneToOneField(
        OperationAnneeOrganisme,
        on_delete=models.CASCADE,
        related_name='realisation',
        db_column='id_operation_annee_organisme',
        verbose_name=_("Organisme - Année d'opération")
    )
    budget_fonctionnement_realise = models.DecimalField(
        _("Budget fonctionnement réalisé (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    budget_investissement_realise = models.DecimalField(
        _("Budget investissement réalisé (€)"),
        max_digits=12, decimal_places=2,
        null=True, blank=True
    )
    etp_realise = models.DecimalField(
        _("Travail réalisé (jours)"),
        max_digits=8, decimal_places=2,
        null=True, blank=True
    )
    # #608 — détail des coûts RÉALISÉS quand la ventilation est maximale
    # (« par organisme + type de budget + type de poste »). Le coût salarial
    # réalisé n'est pas stocké : il se calcule (jours réalisés × coût jour).
    # #722 — coût salarial RÉALISÉ saisi, quand l'action est en « saisie
    # manuelle du coût salarial » (`Operation.cout_salarial_auto=False`, ou
    # mode par type de budget sans poste). En saisie automatique il reste
    # calculé (jours réalisés × coût jour) et n'est pas stocké.
    cout_salarial_realise = models.DecimalField(
        _("Coût salarial réalisé saisi — fonctionnement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    cout_salarial_invest_realise = models.DecimalField(
        _("Coût salarial réalisé saisi — investissement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    # #600 (Q2b) — coût stage réalisé (fonctionnement), miroir du prévisionnel.
    cout_stage_realise = models.DecimalField(
        _("Coût stage réalisé (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    cout_prestataire_realise = models.DecimalField(
        _("Coût prestataire réalisé — fonctionnement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    autre_cout_realise = models.DecimalField(
        _("Autre coût réalisé — fonctionnement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    autre_cout_commentaire_realise = models.CharField(
        _("Commentaire autre coût réalisé — fonctionnement"),
        max_length=255, blank=True, default=''
    )
    cout_prestataire_invest_realise = models.DecimalField(
        _("Coût prestataire réalisé — investissement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    autre_cout_invest_realise = models.DecimalField(
        _("Autre coût réalisé — investissement (€)"),
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    autre_cout_invest_commentaire_realise = models.CharField(
        _("Commentaire autre coût réalisé — investissement"),
        max_length=255, blank=True, default=''
    )
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)

    class Meta:
        db_table = '"general"."t_realisation_operation_annee_organismes"'
        db_table_comment = "Ventilation par organisme du suivi de réalisation annuel"
        verbose_name = _("Réalisation par organisme - Année d'opération")
        verbose_name_plural = _("Réalisations par organisme - Années d'opération")

    def __str__(self):
        return f"Réalisation OrgAnnée {self.id_operation_annee_organisme_id}"

    def get_plan_de_gestion(self):
        """Permet le scoping par plan via OperationAnneeOrganisme."""
        try:
            return (
                self.id_operation_annee_organisme
                .id_operation_annee
                .id_operation
                .get_plan_de_gestion()
            )
        except Exception:
            return None


class OperationRealisationGlobale(models.Model):
    """
    #355 — Surcharge MANUELLE du niveau de réalisation global d'une action
    (sur toute la période du PG). 1-1 avec Operation.

    En l'absence de cette ligne, le niveau global est calculé automatiquement
    (Operation.compute_niveau_realisation_global). Quand un gestionnaire force
    un statut (action faite en avance/retard, ou « terminée » malgré une session
    manquante), on enregistre la surcharge ici. C'est de la donnée de SUIVI :
    elle reste éditable après validation du plan (pas de verrou brouillon),
    comme RealisationOperationAnnee.
    """

    id_operation_realisation_globale = models.AutoField(primary_key=True)
    id_operation = models.OneToOneField(
        Operation,
        on_delete=models.CASCADE,
        related_name='realisation_globale',
        db_column='id_operation',
        verbose_name=_("Opération")
    )
    id_niveau_realisation = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='realisations_globales_niveau',
        db_column='id_niveau_realisation',
        verbose_name=_("Niveau de réalisation global (surcharge)"),
        limit_choices_to={'id_type__mnemonique': 'NIVEAU_REALISATION'}
    )
    commentaire_override = models.TextField(
        _("Commentaire de surcharge"),
        blank=True,
        null=True
    )
    # #741 — réglages du tableau budgétaire propres au SUIVI. `None` : ceux de
    # la programmation (cf. Operation.get_*_realise()).
    declinaison_par_type_cout_realise = models.BooleanField(
        _("Réalisé décliné par type de coût"),
        null=True, blank=True,
        help_text=_("Détaille le réalisé par type de coût même si la programmation "
                    "ne l'est pas. Sans effet si la programmation est détaillée.")
    )
    cout_salarial_auto_realise = models.BooleanField(
        _("Coût salarial réalisé calculé automatiquement"),
        null=True, blank=True,
        help_text=_("Jours réalisés × coût jour des postes, ou coût salarial saisi au "
                    "suivi. Vide : même réglage qu'à la programmation.")
    )
    # #760 — temps de travail réalisé décliné par poste.
    declinaison_par_poste_realise = models.BooleanField(
        _("Réalisé décliné par type de poste"),
        null=True, blank=True,
        help_text=_("Saisit le temps réalisé poste par poste même si la programmation "
                    "ne l'est pas. Sans effet si la programmation est déclinée par poste.")
    )
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)
    id_utilisateur_maj = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        db_column='id_utilisateur_maj',
        verbose_name=_("Dernier modificateur")
    )

    class Meta:
        db_table = '"general"."t_operation_realisation_globale"'
        db_table_comment = "Surcharge manuelle du niveau de réalisation global d'une action (#355)"
        verbose_name = _("Réalisation globale d'opération")
        verbose_name_plural = _("Réalisations globales d'opération")

    def __str__(self):
        return f"Réalisation globale Opération {self.id_operation_id}"

    def get_plan_de_gestion(self):
        """Permet le scoping par plan via Operation."""
        try:
            return self.id_operation.get_plan_de_gestion()
        except Exception:
            return None


# ---------------------------------------------------------------------------
# Ressources humaines (#560) — postes/fonctions, personnes du PG et saisie du
# temps de travail par poste/personne avec distinction financé / non financé.
# Remplace la saisie plate « Travail prévisionnel (jours) » (OperationAnnee.etp)
# par des lignes RH détaillées, au prévisionnel comme au réel (suivi).
# ---------------------------------------------------------------------------


class Fonction(models.Model):
    """
    Fonction / poste type d'une réserve (conservateur, garde, animateur,
    écovolontaire, bénévole…), seedée depuis un socle et complétable à la
    volée (#560).

    Deux portées (#631) :

    - `id_pg` **NULL** → fonction du **socle**, partagée par tous les plans ;
    - `id_pg` renseigné → fonction **propre à ce plan de gestion**, invisible
      des autres. C'est la portée de tout ajout à la volée : compléter sa
      liste ne doit pas polluer le référentiel de tout le monde.

    Le caractère financé / non financé par défaut est porté par la fonction,
    mais reste surchargeable à chaque saisie de temps (cf. OperationAnneeRH).
    """

    # Type de poste porté par la fonction (#596) : conditionne la saisie du
    # coût jour dans la fiche action / le dialog poste. C'est un vocabulaire
    # contrôlé, fini et stable : il vit dans les nomenclatures (#633, type
    # TYPE_POSTE). Les constantes ci-dessous sont les mnémoniques, en
    # minuscules — la forme exposée par l'API et attendue du frontend.
    TYPE_POSTE_NOMENCLATURE = 'TYPE_POSTE'
    TYPE_SALARIE = 'salarie'
    TYPE_STAGIAIRE = 'stagiaire'
    TYPE_PRESTATAIRE = 'prestataire'
    TYPE_BENEVOLE = 'benevole'
    TYPE_PARTENAIRE = 'partenaire'
    TYPES_POSTE = (
        TYPE_SALARIE, TYPE_STAGIAIRE, TYPE_PRESTATAIRE,
        TYPE_BENEVOLE, TYPE_PARTENAIRE,
    )
    # Types dont l'organisme se saisit librement (hors référentiel) : pas de
    # coût jour non plus (coût forfaitaire / hors salaire).
    TYPES_ORGANISME_LIBRE = (TYPE_PRESTATAIRE, TYPE_PARTENAIRE)
    # Types « regroupés » : une seule carte/ligne pour N exemplaires (bénévoles,
    # partenaires), au lieu d'un enregistrement par personne (#605/#606).
    TYPES_GROUPES = (TYPE_BENEVOLE, TYPE_PARTENAIRE)

    id_fonction = models.AutoField(primary_key=True)
    libelle = models.CharField(_("Libellé"), max_length=150)
    id_pg = models.ForeignKey(
        'plans.PlanGestion',
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name='fonctions',
        db_column='id_pg',
        verbose_name=_("Plan de gestion"),
        help_text=_("Plan auquel la fonction est propre (#631). Vide pour une "
                    "fonction du socle, partagée par tous les plans.")
    )
    id_type_poste = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name='fonctions',
        db_column='id_type_poste',
        verbose_name=_("Type de poste"),
        limit_choices_to={'id_type__mnemonique': TYPE_POSTE_NOMENCLATURE},
        help_text=_("Catégorie de la fonction (nomenclature TYPE_POSTE, #633). "
                    "Conditionne la saisie du coût jour : pas de coût jour pour "
                    "un prestataire, 0 par défaut pour un bénévole.")
    )
    finance_par_defaut = models.BooleanField(
        _("Financé par défaut"),
        default=True,
        help_text=_("Valeur par défaut du caractère financé pour cette fonction "
                    "(surchargeable à chaque saisie de temps)")
    )
    is_socle = models.BooleanField(
        _("Fonction du socle"),
        default=False,
        help_text=_("Fonction issue du socle de référence (protégée en suppression)")
    )
    actif = models.BooleanField(_("Active"), default=True)
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)

    class Meta:
        db_table = '"general"."t_fonctions"'
        db_table_comment = (
            "Fonctions/postes : socle global (id_pg NULL) + fonctions propres "
            "à un plan de gestion (#560, #631)"
        )
        verbose_name = _("Fonction")
        verbose_name_plural = _("Fonctions")
        ordering = ['libelle']
        constraints = [
            # NULL n'entrant pas dans une contrainte d'unicité en PostgreSQL,
            # les deux portées se contraignent séparément.
            models.UniqueConstraint(
                fields=['libelle'],
                condition=models.Q(id_pg__isnull=True),
                name='uniq_fonction_socle_libelle',
            ),
            models.UniqueConstraint(
                fields=['libelle', 'id_pg'],
                name='uniq_fonction_plan_libelle',
            ),
        ]

    def __str__(self):
        return self.libelle

    def is_globale(self):
        """Vrai pour une fonction du socle, partagée par tous les plans (#631)."""
        return self.id_pg_id is None

    @property
    def libelle_affiche(self):
        """
        Libellé à montrer (#973) : inclusif pour une fonction du socle
        (« Conservateur·rice »), tel que saisi pour une fonction propre à un
        plan. Le libellé enregistré, lui, ne change pas.
        """
        from .fonctions_inclusives import libelle_affiche
        return libelle_affiche(self.libelle, socle=self.is_globale())

    @staticmethod
    def nomenclature_type_poste(code):
        """
        Nomenclature TYPE_POSTE correspondant à un code (#633).

        Accepte indifféremment le mnémonique (« salarie », insensible à la
        casse) ou une nomenclature déjà résolue. Retourne None si le code est
        vide ou inconnu.
        """
        from apps.core.models import Nomenclature

        if not code:
            return None
        if isinstance(code, Nomenclature):
            return code
        return Nomenclature.objects.filter(
            id_type__mnemonique=Fonction.TYPE_POSTE_NOMENCLATURE,
            mnemonique__iexact=str(code),
        ).first()

    @property
    def type_poste(self):
        """
        Code du type de poste (« salarie », « benevole »…), ou chaîne vide.

        Le type est stocké en nomenclature (#633) mais reste manipulé partout —
        API comprise — sous cette forme courte : c'est le contrat historique du
        frontend, et il évite de charger la nomenclature pour un simple test.
        """
        nomenclature = self.id_type_poste
        return (nomenclature.mnemonique or '').lower() if nomenclature else ''

    @type_poste.setter
    def type_poste(self, value):
        self.id_type_poste = self.nomenclature_type_poste(value)

    @property
    def type_poste_display(self):
        """Libellé lisible du type de poste, porté par la nomenclature."""
        return self.id_type_poste.label if self.id_type_poste else ''

    def demande_cout_jour(self):
        """Un prestataire / partenaire ne se saisit pas au coût jour (forfait)."""
        return self.type_poste not in self.TYPES_ORGANISME_LIBRE

    def cout_jour_defaut(self):
        """Coût jour proposé par défaut : 0 pour un bénévole, sinon rien."""
        return 0 if self.type_poste == self.TYPE_BENEVOLE else None

    def get_plan_de_gestion(self):
        """Plan de rattachement (contrôle du droit d'écrire, apps/plans/ecriture.py)."""
        return self.id_pg  # None pour une fonction du socle


class Poste(models.Model):
    """
    Poste d'un plan de gestion (#560).

    **Aucune donnée nominative** (RGPD) : on décrit des postes, pas des
    personnes. Un poste représente un type d'emploi du PG, en `nombre`
    exemplaires (ex. 3 stagiaires) pour une enveloppe de `etp` ETP au total,
    rattaché à un organisme.

    Le poste porte une ou plusieurs fonctions (cf. PosteFonction) :

    - **sans quotité** → poste combiné : un « garde animateur » à 1 ETP cumule
      les deux casquettes sur l'ensemble de son temps ;
    - **avec quotités** → répartition explicite du temps (50 % garde /
      50 % animateur), dont la somme doit faire 100 %.
    """

    id_poste = models.AutoField(primary_key=True)
    # #803 — Objet dont celui-ci est la copie dans la version précédente du
    # plan (posé par PlanDuplicationService) : c'est ce lien qui fait suivre le
    # suivi saisi d'une version à l'autre au même rang (apps/plans/suivi_version.py).
    origine = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='copies',
        db_column='id_poste_origine', verbose_name=_("Copié de"))
    id_pg = models.ForeignKey(
        'plans.PlanGestion',
        on_delete=models.CASCADE,
        related_name='postes',
        db_column='id_pg',
        verbose_name=_("Plan de gestion")
    )
    id_organisme = models.ForeignKey(
        'users.BibOrganismes',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='postes',
        db_column='id_organisme',
        verbose_name=_("Organisme"),
        help_text=_("Organisme employeur / porteur du poste")
    )
    organisme_libre = models.CharField(
        _("Organisme (saisi)"),
        max_length=150,
        blank=True,
        default='',
        help_text=_("Nom d'organisme saisi librement, hors référentiel — "
                    "notamment pour un prestataire (ex. « presta1 »). Facultatif.")
    )
    nom_local = models.CharField(
        _("Nom local"),
        max_length=150,
        blank=True,
        default='',
        help_text=_("Nom donné au poste dans la réserve (#632). S'il est saisi, "
                    "c'est lui qui s'affiche partout — fiches actions et suivis "
                    "compris — à la place du libellé dérivé des fonctions. "
                    "Jamais un nom de personne (RGPD).")
    )
    commentaire = models.TextField(
        _("Commentaire"),
        blank=True,
        default='',
        help_text=_("Précisions libres sur le poste (#632). Aucune donnée "
                    "nominative : ni nom ni prénom (RGPD).")
    )
    nombre = models.PositiveSmallIntegerField(
        _("Nombre de postes"),
        default=1,
        help_text=_("Combien de postes de ce type (ex. 3 stagiaires)")
    )
    etp = models.DecimalField(
        _("ETP total"),
        max_digits=6, decimal_places=2,
        null=True, blank=True,
        help_text=_("Nombre d'ETP pour ce poste, TOTAL sur les `nombre` postes")
    )
    cout_jour = models.DecimalField(
        _("Coût jour (€)"),
        max_digits=10, decimal_places=2,
        null=True, blank=True,
        help_text=_("Coût journalier du poste (€), utilisé pour le calcul du "
                    "coût salarial. Vide pour un prestataire (coût forfaitaire), "
                    "0 pour un bénévole.")
    )
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)

    class Meta:
        db_table = '"general"."t_postes"'
        db_table_comment = "Postes d'un plan de gestion, sans nominatif (#560)"
        verbose_name = _("Poste du plan")
        verbose_name_plural = _("Postes du plan")
        ordering = ['id_poste']

    def __str__(self):
        return self.libelle or f"Poste {self.pk}"

    @property
    def libelle(self):
        """
        Nom d'affichage du poste : le **nom local** s'il est saisi (#632),
        sinon le libellé dérivé des fonctions.

        Tout ce qui nomme un poste passe par ici — tuiles RH, listes de choix
        du temps de travail des fiches actions, saisie de suivi, exports.
        """
        return self.nom_local.strip() or self.libelle_fonctions

    @property
    def libelle_fonctions(self):
        """
        Libellé dérivé des fonctions : « Garde · Animateur » (poste combiné)
        ou « Garde 50 % · Animateur 50 % » (quotités explicites).
        """
        parts = []
        for pf in self.fonctions.all():
            libelle = pf.id_fonction.libelle_affiche
            if pf.pourcentage is None:
                parts.append(libelle)
            else:
                pct = pf.pourcentage.normalize()
                parts.append(f"{libelle} {pct:f} %")
        return ' · '.join(parts)

    def is_finance_par_defaut(self):
        """
        Un poste est financé par défaut sauf si TOUTES ses fonctions sont non
        financées (bénévole, écovolontaire…). Sert de valeur initiale aux
        lignes RH, qui restent surchargeables.
        """
        fonctions = [pf.id_fonction for pf in self.fonctions.all()]
        if not fonctions:
            return True
        return any(f.finance_par_defaut for f in fonctions)

    def is_prestataire(self):
        """Vrai si au moins une fonction du poste est de type prestataire (#599)."""
        return any(
            pf.id_fonction.type_poste == Fonction.TYPE_PRESTATAIRE
            for pf in self.fonctions.all()
        )

    def is_organisme_libre(self):
        """Vrai si l'organisme du poste se saisit librement (prestataire ou
        partenaire, #605)."""
        return any(
            pf.id_fonction.type_poste in Fonction.TYPES_ORGANISME_LIBRE
            for pf in self.fonctions.all()
        )

    @property
    def organisme_affichage(self):
        """Organisme à afficher : le référentiel s'il existe, sinon la saisie libre."""
        if self.id_organisme_id:
            return self.id_organisme.nom_organisme
        return self.organisme_libre or None

    def get_plan_de_gestion(self):
        """Permet le scoping par plan (#248)."""
        try:
            return self.id_pg
        except Exception:
            return None


class PosteFonction(models.Model):
    """
    Fonction portée par un poste, avec une quotité facultative (#560).

    Quotité NULL = la fonction s'applique à tout le temps du poste (cumul de
    casquettes). Quotité renseignée = part explicite du temps ; la somme des
    quotités d'un poste doit alors valoir 100 %.
    """

    id_poste_fonction = models.AutoField(primary_key=True)
    id_poste = models.ForeignKey(
        Poste,
        on_delete=models.CASCADE,
        related_name='fonctions',
        db_column='id_poste',
        verbose_name=_("Poste")
    )
    id_fonction = models.ForeignKey(
        Fonction,
        # RESTRICT, pas PROTECT : une fonction portée par un poste ne se
        # supprime pas seule, mais part avec son plan quand le poste part dans
        # la même cascade (#836 — PROTECT rendait le plan impossible à supprimer).
        on_delete=models.RESTRICT,
        related_name='postes',
        db_column='id_fonction',
        verbose_name=_("Fonction")
    )
    pourcentage = models.DecimalField(
        _("Quotité (%)"),
        max_digits=5, decimal_places=2,
        null=True, blank=True,
        help_text=_("Part de temps sur cette fonction (0 à 100). Laisser vide "
                    "pour un poste qui cumule les fonctions sur tout son temps.")
    )

    class Meta:
        db_table = '"general"."cor_poste_fonction"'
        db_table_comment = "Fonctions portées par un poste du PG (#560)"
        verbose_name = _("Fonction d'un poste")
        verbose_name_plural = _("Fonctions d'un poste")
        unique_together = ['id_poste', 'id_fonction']
        ordering = ['id_fonction__libelle']

    def __str__(self):
        return f"{self.id_poste_id} - {self.id_fonction_id}"

    def get_plan_de_gestion(self):
        try:
            return self.id_poste.get_plan_de_gestion()
        except Exception:
            return None


class CategorieDepense:
    """
    Catégorie de dépense d'une ligne de temps de travail (#597).

    Remplace, côté saisie, le booléen « Financé » : « Bénévolat partenariat »
    correspond au temps non financé, le reste au temps financé. Le booléen
    `finance` est conservé (dérivé) pour toute la logique d'agrégation existante.
    """
    FONCTIONNEMENT = 'fonctionnement'
    INVESTISSEMENT = 'investissement'
    BENEVOLAT_PARTENARIAT = 'benevolat_partenariat'
    CHOICES = [
        (FONCTIONNEMENT, _("Fonctionnement")),
        (INVESTISSEMENT, _("Investissement")),
        (BENEVOLAT_PARTENARIAT, _("Bénévolat partenariat")),
    ]

    @classmethod
    def resolve(cls, categorie, finance):
        """
        Réconcilie (categorie_depense, finance). La catégorie prime ; à défaut
        (écritures legacy / import qui ne posent que `finance`), elle est
        dérivée du booléen. Retourne le couple (categorie, finance) cohérent.
        """
        if categorie:
            return categorie, categorie != cls.BENEVOLAT_PARTENARIAT
        finance = True if finance is None else bool(finance)
        return (cls.FONCTIONNEMENT if finance else cls.BENEVOLAT_PARTENARIAT), finance


class _RhLigneBase(models.Model):
    """
    Base abstraite des lignes RH (prév. / réel) : porte la catégorie de
    dépense (#597) et garantit sa cohérence avec le booléen `finance` (défini
    par les modèles concrets) à chaque `save()`.
    """
    categorie_depense = models.CharField(
        _("Catégorie de dépense"),
        max_length=30,
        choices=CategorieDepense.CHOICES,
        blank=True, default='',
        help_text=_("Catégorie budgétaire de la ligne. « Bénévolat partenariat » "
                    "correspond au temps non financé.")
    )

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.categorie_depense, self.finance = CategorieDepense.resolve(
            self.categorie_depense, self.finance
        )
        super().save(*args, **kwargs)


class OperationAnneeRH(_RhLigneBase):
    """
    Ligne de temps de travail **prévisionnel** d'une année d'opération (#560).

    La cible dépend du mode d'affichage de l'action :

    - **déclinaison par poste** (`Operation.declinaison_par_poste`) → une ligne
      par poste du PG (`id_poste`) ;
    - **ventilation budgétaire par organisme** → une ligne par organisme
      (`id_organisme`) ;
    - sinon → ligne sans cible (temps global, saisie facultative).

    Le caractère financé / non financé est initialisé depuis les fonctions du
    poste mais reste surchargeable ici. Remplace le champ plat
    OperationAnnee.etp.
    """

    id_operation_annee_rh = models.AutoField(primary_key=True)
    id_operation_annee = models.ForeignKey(
        OperationAnnee,
        on_delete=models.CASCADE,
        related_name='rh_lignes',
        db_column='id_operation_annee',
        verbose_name=_("Année d'opération")
    )
    id_poste = models.ForeignKey(
        Poste,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='rh_lignes_prev',
        db_column='id_poste',
        verbose_name=_("Poste")
    )
    id_organisme = models.ForeignKey(
        'users.BibOrganismes',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='rh_lignes_prev',
        db_column='id_organisme',
        verbose_name=_("Organisme")
    )
    jours = models.DecimalField(
        _("Nombre de jours"),
        max_digits=8, decimal_places=2,
        null=True, blank=True
    )
    finance = models.BooleanField(_("Financé"), default=True)

    class Meta:
        db_table = '"general"."t_operation_annee_rh"'
        db_table_comment = "Lignes RH prévisionnelles par année d'opération (#560)"
        verbose_name = _("Ligne RH prévisionnelle")
        verbose_name_plural = _("Lignes RH prévisionnelles")
        ordering = ['id_operation_annee_rh']

    def __str__(self):
        return f"RH prév OpAnnée {self.id_operation_annee_id} ({self.jours} j)"

    def get_plan_de_gestion(self):
        """Permet le scoping par plan via OperationAnnee → Operation (#248)."""
        try:
            return self.id_operation_annee.id_operation.get_plan_de_gestion()
        except Exception:
            return None


class RealisationOperationAnneeRH(_RhLigneBase):
    """
    Ligne de temps de travail **réalisé** d'une année d'opération (#560),
    saisie au moment du suivi. Miroir de OperationAnneeRH côté réel : permet
    de préciser quel poste (ou quel organisme) a réellement conduit l'action
    et pour quel temps effectif, financé ou non.
    """

    id_realisation_operation_annee_rh = models.AutoField(primary_key=True)
    id_realisation_operation_annee = models.ForeignKey(
        RealisationOperationAnnee,
        on_delete=models.CASCADE,
        related_name='rh_lignes',
        db_column='id_realisation_operation_annee',
        verbose_name=_("Réalisation annuelle d'opération")
    )
    id_operation_annee_rh = models.ForeignKey(
        OperationAnneeRH,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='realisations',
        db_column='id_operation_annee_rh',
        verbose_name=_("Ligne prévisionnelle réalisée"),
        help_text=_(
            "Ligne RH prévisionnelle que cette saisie réalise. Conserve le lien "
            "prévu ↔ réel même quand le poste (ou l'organisme) ayant réellement "
            "conduit l'action diffère de celui prévu. NULL pour un temps réalisé "
            "qui n'était pas prévu."
        )
    )
    id_poste = models.ForeignKey(
        Poste,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='rh_lignes_reel',
        db_column='id_poste',
        verbose_name=_("Poste")
    )
    id_organisme = models.ForeignKey(
        'users.BibOrganismes',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='rh_lignes_reel',
        db_column='id_organisme',
        verbose_name=_("Organisme")
    )
    jours = models.DecimalField(
        _("Nombre de jours réalisés"),
        max_digits=8, decimal_places=2,
        null=True, blank=True
    )
    finance = models.BooleanField(_("Financé"), default=True)

    class Meta:
        db_table = '"general"."t_realisation_operation_annee_rh"'
        db_table_comment = "Lignes RH réalisées par année d'opération (#560)"
        verbose_name = _("Ligne RH réalisée")
        verbose_name_plural = _("Lignes RH réalisées")
        ordering = ['id_realisation_operation_annee_rh']

    def __str__(self):
        return f"RH réel RéalOpAnnée {self.id_realisation_operation_annee_id} ({self.jours} j)"

    def get_plan_de_gestion(self):
        """Permet le scoping par plan via RealisationOperationAnnee (#248)."""
        try:
            return self.id_realisation_operation_annee.get_plan_de_gestion()
        except Exception:
            return None
