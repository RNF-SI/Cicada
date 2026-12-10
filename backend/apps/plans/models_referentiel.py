"""
Versions du référentiel des types d'action et passages de l'une à l'autre (#751).

Le référentiel des types d'action (nomenclatures TYPE_ACTION et
CATEGORIE_ACTION_RESERVE) change de version : codification Eden 62, puis
Gestref V1, puis les versions suivantes de Gestref. Un **passage** applique une
table de correspondance aux actions et aux suivis déjà saisis :

- correspondance sûre ou probable → l'objet prend le nouveau type ;
- correspondance à arbitrer → son type est vidé, l'objet est « à actualiser »
  et les référents du plan sont prévenus ;
- chaque objet touché est consigné (`PassageReferentielObjet`), ce qui permet
  d'annuler le passage et de suivre qui a actualisé quoi.

Règles et traitements : `apps/plans/referentiel_actions.py` (types d'action)
et `apps/plans/referentiels/` (moteur commun à PressRef, TaxRef, HabRef — #779).
Les noms de modèles gardent « Actions » (premier référentiel versionné) mais
chaque version porte son `referentiel`.
"""
from django.db import models
from django.utils.translation import gettext_lazy as _


# Référentiels versionnés (#779). Les types d'action sont le premier (#751).
REFERENTIEL_TYPES_ACTION = 'TYPE_ACTION'
REFERENTIEL_PRESSREF = 'PRESSREF'
REFERENTIEL_TAXREF = 'TAXREF'
REFERENTIEL_HABREF = 'HABREF'
REFERENTIELS = [
    (REFERENTIEL_TYPES_ACTION, _("Types d'action (Gestref)")),
    (REFERENTIEL_PRESSREF, _("Types de pression (PressRef)")),
    (REFERENTIEL_TAXREF, _("Taxons (TaxRef)")),
    (REFERENTIEL_HABREF, _("Habitats (HabRef)")),
]


class VersionReferentielActions(models.Model):
    """Une version du référentiel : les lignes de nomenclature qui la composent.

    `lignes` garde, pour chaque nomenclature de la version, son état propre
    (libellé, hiérarchie, définition) : une catégorie partagée par deux
    versions (CS, IP, SP) change de libellé de l'une à l'autre, et l'import
    des nomenclatures (`import_nomenclatures --force`) ne doit pas remettre
    celui d'une version qui n'est plus la courante.
    """

    id_version = models.AutoField(primary_key=True)
    referentiel = models.CharField(_("Référentiel"), max_length=20, choices=REFERENTIELS,
                                   default=REFERENTIEL_TYPES_ACTION)
    code = models.CharField(_("Code"), max_length=50, unique=True)
    libelle = models.CharField(_("Libellé"), max_length=255)
    # [{"id": 900, "nomenclature": "TYPE_ACTION" | "CATEGORIE_ACTION_RESERVE",
    #   "code": "IP1", "libelle": "…", "hierarchy": "…", "definition": "…"}]
    lignes = models.JSONField(_("Lignes"), default=list)
    courante = models.BooleanField(_("Version courante"), default=False)
    # #921 — tables de correspondance qui mènent à cette version, gardées au
    # passage : seul le dossier de la dernière version est livré (#791), et
    # une version suivante en a besoin pour enchaîner (éléments encore en
    # attente, types d'une version plus ancienne).
    # {"<version de départ>": {"<ancien code>": [nouveau, confiance, note, [options]]}}
    tables = models.JSONField(_("Tables de correspondance"), default=dict, blank=True)
    date_creation = models.DateTimeField(_("Date de création"), auto_now_add=True)

    class Meta:
        db_table = '"general"."t_referentiel_action_versions"'
        db_table_comment = "Versions du référentiel des types d'action (#751)"
        verbose_name = _("Version du référentiel des types d'action")
        verbose_name_plural = _("Versions du référentiel des types d'action")

    def __str__(self):
        return self.libelle or self.code


class PassageReferentielActions(models.Model):
    """Application d'une table de correspondance entre deux versions."""

    STATUT_APPLIQUE = 'applique'
    STATUT_ANNULE = 'annule'
    STATUTS = [
        (STATUT_APPLIQUE, _("Appliqué")),
        (STATUT_ANNULE, _("Annulé")),
    ]

    id_passage = models.AutoField(primary_key=True)
    source = models.ForeignKey(
        VersionReferentielActions, on_delete=models.PROTECT,
        related_name='passages_depart', verbose_name=_("Version de départ"),
    )
    cible = models.ForeignKey(
        VersionReferentielActions, on_delete=models.PROTECT,
        related_name='passages_arrivee', verbose_name=_("Version d'arrivée"),
    )
    statut = models.CharField(_("Statut"), max_length=20, choices=STATUTS,
                              default=STATUT_APPLIQUE)
    date_application = models.DateTimeField(_("Appliqué le"), auto_now_add=True)
    date_annulation = models.DateTimeField(_("Annulé le"), null=True, blank=True)
    resume = models.JSONField(_("Résumé"), default=dict)

    class Meta:
        db_table = '"general"."t_referentiel_action_passages"'
        db_table_comment = "Passages d'une version du référentiel des types d'action à une autre (#751)"
        ordering = ['-date_application']
        verbose_name = _("Passage de référentiel des types d'action")
        verbose_name_plural = _("Passages de référentiel des types d'action")

    def __str__(self):
        return f"{self.source.code} → {self.cible.code}"


class AnnonceVersionReferentiel(models.Model):
    """#956 — version livrée déjà annoncée aux super admins : une seule
    notification par version, même après la purge des notifications lues ou
    l'annulation d'un passage (`referentiels/livraison.py`)."""

    referentiel = models.CharField(_("Référentiel"), max_length=20, choices=REFERENTIELS)
    code = models.CharField(_("Code de la version"), max_length=50)
    date_annonce = models.DateTimeField(_("Annoncée le"), auto_now_add=True)

    class Meta:
        db_table = '"general"."t_referentiel_annonces"'
        db_table_comment = "Versions de référentiel livrées et annoncées aux super admins (#956)"
        constraints = [models.UniqueConstraint(fields=['referentiel', 'code'],
                                               name='annonce_version_referentiel_unique')]
        verbose_name = _("Annonce de version de référentiel")
        verbose_name_plural = _("Annonces de versions de référentiel")

    def __str__(self):
        return f"{self.referentiel} {self.code}"


class PassageReferentielObjet(models.Model):
    """Une action ou un suivi touché par un passage, et ce qu'il en est advenu."""

    CONFIANCE_SURE = 'sure'
    CONFIANCE_PROBABLE = 'probable'
    CONFIANCE_A_ARBITRER = 'a_arbitrer'
    CONFIANCES = [
        (CONFIANCE_SURE, _("Sûre")),
        (CONFIANCE_PROBABLE, _("Probable")),
        (CONFIANCE_A_ARBITRER, _("À arbitrer")),
    ]

    # applique : nouveau type posé par le passage (informatif, modifiable) ;
    # a_actualiser : ancien type conservé (cohabitation, #776), en attente d'un choix ;
    # actualise : type choisi ou corrigé depuis, par `actualise_par`.
    STATUT_APPLIQUE = 'applique'
    STATUT_A_ACTUALISER = 'a_actualiser'
    STATUT_ACTUALISE = 'actualise'
    # #835 — l'élément (taxon, habitat, pression…) a été retiré depuis le
    # passage : plus rien à actualiser, la ligne sort du bandeau et des listes.
    STATUT_RETIRE = 'retire'
    # #921 — l'élément attendait encore un choix quand une version suivante
    # est arrivée : l'attente continue dans le passage suivant (entrée qui
    # désigne celle-ci par `precedent`). Annuler ce passage la remet
    # « à actualiser ».
    STATUT_REPORTE = 'reporte'
    STATUTS = [
        (STATUT_APPLIQUE, _("Changé automatiquement")),
        (STATUT_A_ACTUALISER, _("À actualiser")),
        (STATUT_ACTUALISE, _("Actualisé")),
        (STATUT_RETIRE, _("Élément retiré")),
        (STATUT_REPORTE, _("Reporté au passage suivant")),
    ]

    id_passage_objet = models.AutoField(primary_key=True)
    passage = models.ForeignKey(PassageReferentielActions, on_delete=models.CASCADE,
                                related_name='objets')
    # #779 — objet touché hors types d'action : `cible` nomme sa table (cf.
    # `apps/plans/referentiels/cibles.py`), `objet_id` sa clé ; `nouveau_code` /
    # `nouveau_libelle` la valeur posée (les types d'action passent par les FK).
    cible = models.CharField(_("Cible"), max_length=40, blank=True, default='')
    objet_id = models.IntegerField(_("Objet"), null=True, blank=True)
    nouveau_code = models.CharField(_("Nouveau code"), max_length=50, blank=True, default='')
    nouveau_libelle = models.CharField(_("Nouveau libellé"), max_length=500, blank=True, default='')
    operation = models.ForeignKey('plans.Operation', on_delete=models.CASCADE,
                                  null=True, blank=True, related_name='passages_referentiel')
    suivi = models.ForeignKey('plans.SuiviInventaire', on_delete=models.CASCADE,
                              null=True, blank=True, related_name='passages_referentiel')
    # Plan de l'objet au moment du passage (destinataires, liste « à actualiser »).
    plan = models.ForeignKey('plans.PlanGestion', on_delete=models.SET_NULL,
                             null=True, blank=True, related_name='+')
    ancien_type = models.ForeignKey('core.Nomenclature', on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='+')
    ancien_code = models.CharField(_("Ancien code"), max_length=50, blank=True, default='')
    ancien_libelle = models.CharField(_("Ancien libellé"), max_length=500, blank=True, default='')
    ancienne_categorie = models.ForeignKey('core.Nomenclature', on_delete=models.SET_NULL,
                                           null=True, blank=True, related_name='+')
    nouveau_type = models.ForeignKey('core.Nomenclature', on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name='+')
    nouvelle_categorie = models.ForeignKey('core.Nomenclature', on_delete=models.SET_NULL,
                                           null=True, blank=True, related_name='+')
    # Code proposé par la table, posé (sûre / probable) ou seulement suggéré.
    suggestion_code = models.CharField(_("Code proposé"), max_length=50, blank=True, default='')
    # #776 — équivalents possibles quand l'ancienne ligne en a plusieurs : le
    # référent choisit parmi eux (ou cherche ailleurs dans le référentiel).
    options = models.JSONField(_("Équivalents possibles"), default=list, blank=True)
    confiance = models.CharField(_("Confiance"), max_length=20, choices=CONFIANCES)
    note = models.TextField(_("Note"), blank=True, default='')
    statut = models.CharField(_("Statut"), max_length=20, choices=STATUTS)
    actualise_par = models.ForeignKey('users.Role', on_delete=models.SET_NULL,
                                      null=True, blank=True, related_name='+')
    actualise_le = models.DateTimeField(_("Actualisé le"), null=True, blank=True)
    type_choisi = models.ForeignKey('core.Nomenclature', on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='+')
    # #920 — entrée d'un passage annulé dont celle-ci reprend le choix ;
    # #921 — ou entrée « reportée » du passage précédent dont celle-ci
    # poursuit l'attente.
    precedent = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='+', verbose_name=_("Entrée reprise"))

    class Meta:
        db_table = '"general"."t_referentiel_action_passage_objets"'
        db_table_comment = "Actions et suivis touchés par un passage de référentiel (#751)"
        indexes = [
            models.Index(fields=['operation', 'statut']),
            models.Index(fields=['passage', 'statut']),
            models.Index(fields=['cible', 'objet_id']),
        ]
        verbose_name = _("Objet d'un passage de référentiel")
        verbose_name_plural = _("Objets d'un passage de référentiel")


class AppariementTypeAction(models.Model):
    """#770 — correspondance entre un type d'action du référentiel propre à une
    structure (colonne « type d'action (référentiel de la structure) » du
    classeur d'import des actions) et un type Gestref.

    Saisie à l'import, gardée **par organisme** (l'organisme gestionnaire du
    plan importé) et proposée aux imports suivants de cet organisme.
    """

    id = models.AutoField(primary_key=True)
    organisme = models.ForeignKey(
        'users.BibOrganismes', on_delete=models.CASCADE, db_column='id_organisme',
        related_name='appariements_types_action', verbose_name=_("Organisme"))
    valeur = models.CharField(_("Type dans le référentiel de la structure"), max_length=255)
    cle = models.CharField(_("Clé de comparaison"), max_length=255,
                           help_text=_("Valeur normalisée (casse, accents, espaces)."))
    id_type_action = models.ForeignKey(
        'core.Nomenclature', on_delete=models.CASCADE, db_column='id_type_action',
        related_name='+', verbose_name=_("Type d'action Gestref"),
        limit_choices_to={'id_type__mnemonique': 'TYPE_ACTION'})
    date_maj = models.DateTimeField(_("Dernière modification"), auto_now=True)
    id_utilisateur_maj = models.ForeignKey(
        'users.Role', on_delete=models.SET_NULL, null=True, blank=True,
        db_column='id_utilisateur_maj', related_name='+',
        verbose_name=_("Modifié par"))

    class Meta:
        db_table = '"general"."t_appariements_types_action"'
        db_table_comment = "Appariement d'un référentiel de structure vers Gestref (#770)"
        unique_together = ['organisme', 'cle']
        ordering = ['organisme', 'valeur']
        verbose_name = _("Appariement de type d'action")
        verbose_name_plural = _("Appariements de types d'action")

    def __str__(self):
        return f"{self.valeur} → {self.id_type_action}"
