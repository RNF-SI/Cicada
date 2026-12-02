"""
Modèles pour les Indicateurs, Métriques et Mesures.
Hiérarchie : NiveauExigence → Indicateur(s) → Métrique(s) → Mesure(s)
             ResultatAttendu → Indicateur(s) → Métrique(s) → Mesure(s)
"""
import uuid

from django.contrib.gis.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils.translation import gettext_lazy as _


#: Les trois sortes d'indicateurs, avec le libellé de la nomenclature
#: `TYPE_INDICATEUR`.
SORTES_INDICATEUR = {'ETAT': 'État', 'PRESSION': 'Pression', 'REPONSE': 'Réponse'}


def sorte_indicateur(ind):
    """ETAT, PRESSION ou REPONSE — la sorte d'un indicateur, ou ``None``.

    Seule règle à suivre pour nommer un indicateur :

    - le **type saisi** fait foi. Un indicateur de réponse porte toujours le
      sien (`REPONSE`, posé à sa création dans l'action) : rangé sous le niveau
      d'exigence ou le résultat attendu de son action, il n'est pas pour autant
      un indicateur d'état ou de pression ;
    - **sans type saisi** — le cas de tout indicateur créé à l'écran —, la place
      qualifie : sous un niveau d'exigence, indicateur d'état ; sous un résultat
      attendu, indicateur de pression.

    Lire le seul type fait passer un indicateur d'état pour « sans sorte » ; lire
    la seule place fait passer un indicateur de réponse pour un indicateur d'état.
    """
    type_saisi = getattr(ind, 'type_indicateur', None)
    mnemonique = (getattr(type_saisi, 'mnemonique', '') or '').upper()
    if mnemonique:
        return mnemonique
    if getattr(ind, 'id_ne_id', None):
        return 'ETAT'
    if getattr(ind, 'id_resultat_attendu_id', None):
        return 'PRESSION'
    return None


def libelle_sorte_indicateur(ind):
    """Libellé de la sorte d'un indicateur (« État », « Pression », « Réponse »)."""
    type_saisi = getattr(ind, 'type_indicateur', None)
    libelle = getattr(type_saisi, 'label', None)
    return libelle or SORTES_INDICATEUR.get(sorte_indicateur(ind))


class Indicateur(models.Model):
    """
    Indicateur rattaché à un niveau d'exigence (OLT) ou un résultat attendu (OO).
    Types : état, pression, réponse.
    Peut avoir des liens taxonomiques (taxon, habitat, géologie).
    Exactement un des deux parents (id_ne ou id_resultat_attendu) doit être défini.
    """

    id_indicateur = models.AutoField(primary_key=True)
    # #803 — Objet dont celui-ci est la copie dans la version précédente du
    # plan (posé par PlanDuplicationService) : c'est ce lien qui fait suivre le
    # suivi saisi d'une version à l'autre au même rang (apps/plans/suivi_version.py).
    origine = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='copies',
        db_column='id_indicateur_origine', verbose_name=_("Copié de"))
    # Série : le même indicateur suivi dans le temps et d'un plan à l'autre.
    # Tirée à la création, reprise par chaque copie de version ou de rang
    # (`PlanDuplicationService._dup`), jamais par une copie dans le plan.
    # Aucun code ne la lit encore : elle prépare les indicateurs partagés entre
    # plans (#432, #491) et sert d'identifiant hors de l'instance
    # (docs/fonctionnalites/18-suivi.md § Évolutions prévues).
    uuid_serie = models.UUIDField(
        _("Série"), default=uuid.uuid4, editable=False, db_index=True,
        help_text=_("Commun à un indicateur et à ses copies dans les versions "
                    "et rangs suivants."))
    # #585 — Un indicateur peut être PARTAGÉ entre plusieurs parents de MÊME
    # nature : un indicateur d'état entre plusieurs niveaux d'exigence, un
    # indicateur de pression entre plusieurs résultats attendus. C'est le même
    # indicateur (et tout son sous-arbre métriques → actions) qui apparaît sous
    # chacun, et toute modification se répercute partout.
    #
    # `id_ne` / `id_resultat_attendu` restent le parent **porteur** : celui sous
    # lequel l'indicateur a été créé. Il continue de définir le rattachement de
    # référence — remontée au plan (`apps.plans.access`), exports, duplication
    # d'un plan, index de recherche — là où il faut un parent et un seul. Les
    # liens supplémentaires vivent dans `CorIndicateurNe` / `CorIndicateurRa`.
    # Même compromis que pour les résultats attendus (#585, cf. `CorRaOo`).
    id_ne = models.ForeignKey(
        'plans.NiveauExigence',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='indicateurs',
        db_column='id_ne',
        verbose_name=_("Niveau d'exigence porteur")
    )
    id_resultat_attendu = models.ForeignKey(
        'plans.ResultatAttendu',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='indicateurs',
        db_column='id_resultat_attendu',
        verbose_name=_("Résultat attendu porteur")
    )
    niveaux_exigence = models.ManyToManyField(
        'plans.NiveauExigence',
        through='CorIndicateurNe',
        related_name='indicateurs_partages',
        verbose_name=_("Niveaux d'exigence"),
        help_text=_(
            "Niveaux d'exigence sous lesquels cet indicateur d'état apparaît "
            "(partagé, #585). Contient toujours le niveau porteur `id_ne`."
        ),
    )
    resultats_attendus = models.ManyToManyField(
        'plans.ResultatAttendu',
        through='CorIndicateurRa',
        related_name='indicateurs_partages',
        verbose_name=_("Résultats attendus"),
        help_text=_(
            "Résultats attendus sous lesquels cet indicateur de pression "
            "apparaît (partagé, #585). Contient toujours le résultat attendu "
            "porteur `id_resultat_attendu`."
        ),
    )
    nom_indicateur = models.CharField(
        _("Nom de l'indicateur"),
        max_length=500,
        help_text=_("Intitulé de l'indicateur")
    )
    description = models.TextField(
        _("Description"),
        blank=True,
        null=True,
        help_text=_("Description détaillée de l'indicateur")
    )
    type_indicateur = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='indicateurs_type',
        db_column='type_indicateur',
        verbose_name=_("Type d'indicateur"),
        help_text=_("État, Pression ou Réponse"),
        limit_choices_to={'id_type__mnemonique': 'TYPE_INDICATEUR'}
    )
    est_standardise = models.BooleanField(
        _("Indicateur standardisé"),
        default=False,
        help_text=_("L'indicateur est-il standardisé ?")
    )

    # #249 / #261 — Ordre d'affichage parmi les pairs (même parent NE ou RA).
    # Mis à jour côté frontend via drag-and-drop. 0 = en tête.
    ordre = models.PositiveIntegerField(
        _("Ordre"),
        default=0,
        db_index=True,
        help_text=_("Ordre d'affichage parmi les éléments d'un même parent (0 = haut)")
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
        db_table = '"general"."t_indicateurs"'
        db_table_comment = "Indicateurs des niveaux d'exigence et résultats attendus"
        verbose_name = _("Indicateur")
        verbose_name_plural = _("Indicateurs")
        ordering = ['ordre', 'id_indicateur']

    def clean(self):
        """Valider qu'au moins un parent est défini."""
        if not self.id_ne and not self.id_resultat_attendu:
            raise ValidationError(
                _("Un indicateur doit être rattaché à un niveau d'exigence ou un résultat attendu.")
            )
        if self.id_ne and self.id_resultat_attendu:
            raise ValidationError(
                _("Un indicateur ne peut être rattaché qu'à un seul parent (niveau d'exigence OU résultat attendu).")
            )

    def __str__(self):
        parent = self.id_ne or self.id_resultat_attendu
        return f"{self.nom_indicateur} ({parent})"

    def get_plan_de_gestion(self):
        """Implémente l'interface utilisée par CanModifyOnlyDraftPlan (#248).

        Passe par le parent **porteur** : les partages (#585) sont tous dans le
        même plan, n'importe lequel donnerait la même réponse.
        """
        parent = self.id_ne or self.id_resultat_attendu
        return parent.get_plan_de_gestion() if parent else None

    def save(self, *args, **kwargs):
        """Maintient l'invariant #585 : le parent porteur a toujours son lien.

        Sans ça, un indicateur créé par un chemin qui ignore le partage (import,
        seed, duplication d'un plan) n'apparaîtrait pas dans les listes
        construites à partir des tables de liaison.
        """
        super().save(*args, **kwargs)
        if self.id_ne_id:
            CorIndicateurNe.objects.get_or_create(
                id_indicateur=self, id_ne_id=self.id_ne_id,
                defaults={'ordre': self.ordre},
            )
        if self.id_resultat_attendu_id:
            CorIndicateurRa.objects.get_or_create(
                id_indicateur=self, id_resultat_attendu_id=self.id_resultat_attendu_id,
                defaults={'ordre': self.ordre},
            )

    def get_evaluation_globale(self):
        """Objet IndicateurRealisationGlobale (surcharge manuelle) ou None."""
        return getattr(self, 'realisation_globale', None)

    def get_evaluation_globale_override(self):
        """
        Score d'interprétation forcé (1..5) ou None si aucune surcharge.

        #356 — L'utilisateur peut attribuer une icône d'évaluation
        (++ / + / neutre / − / −−, soit score 5..1) qui prime sur le calcul
        automatique pour l'affichage. Le score calculé reste inchangé.
        """
        override = self.get_evaluation_globale()
        return override.score_override if override else None

    def get_commentaire_global(self):
        """Commentaire global de l'indicateur (page globale) ou None."""
        override = self.get_evaluation_globale()
        return override.commentaire_override if override else None


class CorIndicateurNe(models.Model):
    """
    Table de liaison M2M entre Indicateur (d'état) et NiveauExigence (#585).

    Un indicateur d'état peut être PARTAGÉ entre plusieurs niveaux d'exigence
    d'un même plan : c'est le même indicateur, avec tout son sous-arbre
    (métriques → actions), qui apparaît sous chacun. L'``ordre`` d'affichage est
    propre à chaque niveau, il est donc porté ici (et non sur l'indicateur).

    Invariant : le niveau **porteur** (``Indicateur.id_ne``) a toujours sa ligne
    ici. Les autres lignes sont les partages ajoutés ensuite. C'est ce qui
    permet aux traitements qui ont besoin d'un parent unique — remontée au plan,
    exports, duplication, indexation — de continuer à s'appuyer sur ``id_ne``.
    """

    id = models.AutoField(primary_key=True)
    id_indicateur = models.ForeignKey(
        Indicateur,
        on_delete=models.CASCADE,
        db_column='id_indicateur',
        related_name='cor_niveaux_exigence',
        verbose_name=_("Indicateur")
    )
    id_ne = models.ForeignKey(
        'plans.NiveauExigence',
        on_delete=models.CASCADE,
        db_column='id_ne',
        related_name='cor_indicateurs',
        verbose_name=_("Niveau d'exigence")
    )
    ordre = models.PositiveIntegerField(
        _("Ordre"),
        default=0,
        db_index=True,
        help_text=_("Ordre d'affichage de l'indicateur parmi ceux de ce niveau (0 = haut)")
    )

    class Meta:
        db_table = '"general"."cor_indicateur_ne"'
        db_table_comment = "Liaison partagée indicateurs d'état ↔ niveaux d'exigence (#585)"
        unique_together = [('id_indicateur', 'id_ne')]
        ordering = ['ordre', 'id']
        verbose_name = _("Lien Indicateur-Niveau d'exigence")
        verbose_name_plural = _("Liens Indicateur-Niveau d'exigence")

    def __str__(self):
        return f"Indicateur {self.id_indicateur_id} ↔ NE {self.id_ne_id}"


class CorIndicateurRa(models.Model):
    """
    Table de liaison M2M entre Indicateur (de pression) et ResultatAttendu (#585).

    Pendant de :class:`CorIndicateurNe` pour l'autre branche de l'arborescence :
    un indicateur de pression peut être partagé entre plusieurs résultats
    attendus d'un même plan. Mêmes règles, même invariant sur le porteur
    (``Indicateur.id_resultat_attendu``).
    """

    id = models.AutoField(primary_key=True)
    id_indicateur = models.ForeignKey(
        Indicateur,
        on_delete=models.CASCADE,
        db_column='id_indicateur',
        related_name='cor_resultats_attendus',
        verbose_name=_("Indicateur")
    )
    id_resultat_attendu = models.ForeignKey(
        'plans.ResultatAttendu',
        on_delete=models.CASCADE,
        db_column='id_resultat_attendu',
        related_name='cor_indicateurs',
        verbose_name=_("Résultat attendu")
    )
    ordre = models.PositiveIntegerField(
        _("Ordre"),
        default=0,
        db_index=True,
        help_text=_("Ordre d'affichage de l'indicateur parmi ceux de ce résultat attendu (0 = haut)")
    )

    class Meta:
        db_table = '"general"."cor_indicateur_ra"'
        db_table_comment = "Liaison partagée indicateurs de pression ↔ résultats attendus (#585)"
        unique_together = [('id_indicateur', 'id_resultat_attendu')]
        ordering = ['ordre', 'id']
        verbose_name = _("Lien Indicateur-Résultat attendu")
        verbose_name_plural = _("Liens Indicateur-Résultat attendu")

    def __str__(self):
        return f"Indicateur {self.id_indicateur_id} ↔ RA {self.id_resultat_attendu_id}"


class CorIndicateurGeologie(models.Model):
    """
    Liaison entre un indicateur et des éléments géologiques (référentiel INPG).
    """

    id = models.AutoField(primary_key=True)
    id_indicateur = models.ForeignKey(
        Indicateur,
        on_delete=models.CASCADE,
        related_name='geologies',
        db_column='id_indicateur',
        verbose_name=_("Indicateur")
    )
    id_inpg = models.CharField(
        _("id_inpg"),
        max_length=50,
        help_text=_("Identifiant INPG de l'élément géologique")
    )
    nom = models.CharField(
        _("Nom"),
        max_length=255,
        blank=True,
        null=True
    )

    class Meta:
        db_table = '"general"."cor_indicateur_geologie"'
        db_table_comment = 'Liaison indicateurs - géologie'
        verbose_name = _("Indicateur - Géologie")
        verbose_name_plural = _("Indicateurs - Géologie")
        unique_together = ['id_indicateur', 'id_inpg']

    def __str__(self):
        return f"Indicateur {self.id_indicateur_id} - Géologie {self.id_inpg}"


class Metrique(models.Model):
    """
    Métrique rattachée à un indicateur.
    Contient des seuils de scores (5 niveaux) et des labels qualitatifs.
    """

    id_metrique = models.AutoField(primary_key=True)
    # #803 — Objet dont celui-ci est la copie dans la version précédente du
    # plan (posé par PlanDuplicationService) : c'est ce lien qui fait suivre le
    # suivi saisi d'une version à l'autre au même rang (apps/plans/suivi_version.py).
    origine = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='copies',
        db_column='id_metrique_origine', verbose_name=_("Copié de"))
    # Série de la métrique, mêmes règles que `Indicateur.uuid_serie` : c'est
    # elle qui portera des mesures communes à plusieurs plans.
    uuid_serie = models.UUIDField(
        _("Série"), default=uuid.uuid4, editable=False, db_index=True,
        help_text=_("Commun à une métrique et à ses copies dans les versions "
                    "et rangs suivants."))
    id_indicateur = models.ForeignKey(
        Indicateur,
        on_delete=models.CASCADE,
        related_name='metriques',
        db_column='id_indicateur',
        verbose_name=_("Indicateur")
    )
    nom_metrique = models.CharField(
        _("Nom de la métrique"),
        max_length=500,
        help_text=_("Intitulé de la métrique")
    )
    description = models.TextField(
        _("Description"),
        blank=True,
        null=True,
        help_text=_("Description détaillée de la métrique")
    )
    # #4 — Ordre d'affichage parmi les métriques d'un indicateur. Plus bas = en tête.
    # Mis à jour côté frontend via drag-and-drop.
    ordre = models.PositiveIntegerField(
        _("Ordre"),
        default=0,
        help_text=_("Ordre d'affichage parmi les métriques d'un indicateur (0 = haut)")
    )
    type_metrique = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='metriques_type',
        db_column='type_metrique',
        verbose_name=_("Type de métrique"),
        help_text=_("Numérique, Qualitatif ou Booléen"),
        limit_choices_to={'id_type__mnemonique': 'TYPE_METRIQUE'}
    )
    # #452 — format de présentation de la métrique (surtout pour les indicateurs
    # de réponse) : SIMPLE = saisie d'une valeur libre ; GRILLE = grille 5 niveaux
    # avec scoring, comme les indicateurs état/pression. NULL = traité comme SIMPLE.
    format_metrique = models.ForeignKey(
        'core.Nomenclature',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='metriques_format',
        db_column='format_metrique',
        verbose_name=_("Format de métrique"),
        help_text=_("Simple ou Grille"),
        limit_choices_to={'id_type__mnemonique': 'FORMAT_METRIQUE'}
    )
    unite = models.CharField(
        _("Unité"),
        max_length=100,
        blank=True,
        null=True,
        help_text=_("Unité de mesure (ex: %, m², individus)")
    )
    bloc_intitule = models.CharField(
        _("Intitulé du bloc principal"),
        max_length=500,
        blank=True,
        null=True,
        help_text=_("Intitulé du bloc principal quand la métrique combine plusieurs blocs (ex: hauteur)")
    )
    ponderation = models.DecimalField(
        _("Pondération"),
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_("Pondération de la métrique dans l'indicateur")
    )
    etat_reference = models.TextField(
        _("État de référence"),
        blank=True,
        null=True,
        help_text=_("Description de l'état de référence")
    )

    # Seuils de scores (5 niveaux, bornes inf et sup)
    score_1_inf = models.DecimalField(
        _("Score 1 - Borne inférieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_1_sup = models.DecimalField(
        _("Score 1 - Borne supérieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_2_inf = models.DecimalField(
        _("Score 2 - Borne inférieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_2_sup = models.DecimalField(
        _("Score 2 - Borne supérieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_3_inf = models.DecimalField(
        _("Score 3 - Borne inférieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_3_sup = models.DecimalField(
        _("Score 3 - Borne supérieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_4_inf = models.DecimalField(
        _("Score 4 - Borne inférieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_4_sup = models.DecimalField(
        _("Score 4 - Borne supérieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_5_inf = models.DecimalField(
        _("Score 5 - Borne inférieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_5_sup = models.DecimalField(
        _("Score 5 - Borne supérieure"),
        max_digits=12, decimal_places=4, null=True, blank=True
    )

    # Valeurs simples (type CHIFFRE)
    score_1_val = models.DecimalField(
        _("Score 1 - Valeur"), max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_2_val = models.DecimalField(
        _("Score 2 - Valeur"), max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_3_val = models.DecimalField(
        _("Score 3 - Valeur"), max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_4_val = models.DecimalField(
        _("Score 4 - Valeur"), max_digits=12, decimal_places=4, null=True, blank=True
    )
    score_5_val = models.DecimalField(
        _("Score 5 - Valeur"), max_digits=12, decimal_places=4, null=True, blank=True
    )

    # Labels qualitatifs pour chaque niveau de score
    score_1_label = models.CharField(
        _("Label score 1"), max_length=255, blank=True, null=True,
        help_text=_("Label qualitatif pour le score 1 (Très mauvais)")
    )
    score_2_label = models.CharField(
        _("Label score 2"), max_length=255, blank=True, null=True,
        help_text=_("Label qualitatif pour le score 2 (Mauvais)")
    )
    score_3_label = models.CharField(
        _("Label score 3"), max_length=255, blank=True, null=True,
        help_text=_("Label qualitatif pour le score 3 (Moyen)")
    )
    score_4_label = models.CharField(
        _("Label score 4"), max_length=255, blank=True, null=True,
        help_text=_("Label qualitatif pour le score 4 (Bon)")
    )
    score_5_label = models.CharField(
        _("Label score 5"), max_length=255, blank=True, null=True,
        help_text=_("Label qualitatif pour le score 5 (Très bon)")
    )

    # Direction des intervalles
    sens_variation = models.CharField(
        _("Sens de variation"),
        max_length=20,
        choices=[('CROISSANT', _('Croissant')), ('DECROISSANT', _('Décroissant'))],
        default='CROISSANT',
        help_text=_("Croissant = plus c'est haut mieux c'est, Décroissant = plus c'est bas mieux c'est")
    )

    # Inclusivité des bornes entre niveaux. Il y a 4 frontières pour 5 niveaux,
    # mais les colonnes utilisées diffèrent selon le sens : croissant → sup des
    # niveaux 1..4 ; décroissant → sup des niveaux 2..5. On garde donc 5 flags
    # (un inutilisé selon le sens) — #545/#554 : sans score_5_sup_inclusive, la
    # frontière « très bon » du sens décroissant n'était pas persistée.
    score_1_sup_inclusive = models.BooleanField(
        _("Borne sup score 1 inclusive"), default=True,
        help_text=_("True: score 1 ≤ seuil, score 2 > seuil. False: score 1 < seuil, score 2 ≥ seuil")
    )
    score_2_sup_inclusive = models.BooleanField(
        _("Borne sup score 2 inclusive"), default=True
    )
    score_3_sup_inclusive = models.BooleanField(
        _("Borne sup score 3 inclusive"), default=True
    )
    score_4_sup_inclusive = models.BooleanField(
        _("Borne sup score 4 inclusive"), default=True
    )
    score_5_sup_inclusive = models.BooleanField(
        _("Borne sup score 5 inclusive"), default=True,
        help_text=_("Utilisé en sens décroissant (frontière très bon / bon).")
    )

    # Bornes extrêmes optionnelles (persiste l'état des checkboxes)
    has_borne_score1 = models.BooleanField(
        _("Borne extrême score 1 active"), default=False,
        help_text=_("Croissant: borne inf score 1 active. Décroissant: borne sup score 1 active.")
    )
    has_borne_score5 = models.BooleanField(
        _("Borne extrême score 5 active"), default=False,
        help_text=_("Croissant: borne sup score 5 active. Décroissant: borne inf score 5 active.")
    )

    # Niveaux désactivés (cases « non utilisé » de la cartouche). Liste d'entiers
    # 1..5 ; un niveau inactif ne contribue pas au scoring et s'affiche comme
    # « —. » dans la cartouche du formulaire. Persistance ajoutée pour que la
    # case « inactif » soit restituée à la réouverture du formulaire.
    inactive_levels = models.JSONField(
        _("Niveaux inactifs"),
        default=list,
        blank=True,
        help_text=_("Liste d'entiers 1..5 marquant les paliers non utilisés."),
    )

    # Parenthésage du bloc principal (#247). Le bloc principal peut faire
    # partie d'un groupe au même titre qu'un complémentaire (ex.
    # « (Principal OU B1) ET B2 » → group_open=1 sur le principal,
    # group_close=1 sur B1). Pas de logical_op car le principal est toujours
    # en tête (rien à combiner devant).
    group_open = models.PositiveSmallIntegerField(
        _("Parenthèses ouvrantes"),
        default=0,
        help_text=_("Nombre de '(' à ouvrir avant le bloc principal."),
    )
    group_close = models.PositiveSmallIntegerField(
        _("Parenthèses fermantes"),
        default=0,
        help_text=_("Nombre de ')' à fermer après le bloc principal."),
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
        db_table = '"general"."t_metriques"'
        db_table_comment = "Métriques des indicateurs"
        verbose_name = _("Métrique")
        verbose_name_plural = _("Métriques")
        ordering = ['ordre', 'id_metrique']

    def __str__(self):
        return f"{self.nom_metrique} ({self.id_indicateur})"

    def get_plan_de_gestion(self):
        """Implémente l'interface utilisée par CanModifyOnlyDraftPlan (#248)."""
        return self.id_indicateur.get_plan_de_gestion() if self.id_indicateur else None


class MetriqueScoreBlock(models.Model):
    """
    Bloc de scoring complémentaire pour une métrique numérique (#247).

    Une métrique conserve toujours son bloc principal sur :class:`Metrique`
    lui-même (champs `score_N_inf/sup/_inclusive`, `sens_variation`,
    `has_borne_score1/5`). Pour exprimer un scoring en plusieurs blocs
    combinés en ET/OU (ex. deux courbes croissantes/décroissantes alternatives,
    ou des intervalles disjoints), on ajoute des blocs additionnels ici.

    Chaque bloc a la même structure qu'un bloc principal : 5 paliers, sens de
    variation, inclusivités, bornes extrêmes optionnelles. Les blocs sont
    combinés au principal (et entre eux) via `logical_op`.

    L'UI doit présenter principal et complémentaires de manière strictement
    symétrique — d'où le nom volontairement neutre « score block ».
    """

    LOGICAL_OP_CHOICES = [
        ('OR', _('OU')),
        ('AND', _('ET')),
    ]

    id_score_block = models.AutoField(primary_key=True)
    id_metrique = models.ForeignKey(
        Metrique,
        on_delete=models.CASCADE,
        related_name='score_blocks',
        db_column='id_metrique',
        verbose_name=_("Métrique")
    )
    position = models.PositiveSmallIntegerField(
        _("Position"),
        default=1,
        help_text=_("Ordre du bloc complémentaire (1=premier après le principal)"),
    )
    intitule = models.CharField(
        _("Intitulé"),
        max_length=500,
        blank=True,
        null=True,
        help_text=_("Intitulé du bloc (ex: recouvrement)"),
    )
    unite = models.CharField(
        _("Unité"),
        max_length=100,
        blank=True,
        null=True,
        help_text=_("Unité de mesure du bloc (optionnelle, ex: %, m)"),
    )
    logical_op = models.CharField(
        _("Opérateur logique"),
        max_length=4,
        choices=LOGICAL_OP_CHOICES,
        default='OR',
        help_text=_("Comment combiner ce bloc avec le bloc qui précède (principal ou complémentaire précédent)"),
    )

    # Parenthésage explicite pour gérer la précédence ET/OU sur 3+ blocs (#247).
    # group_open : nombre de « ( » que ce bloc OUVRE (juste avant lui).
    # group_close : nombre de « ) » que ce bloc FERME (juste après lui).
    # Exemple : (Bloc1 OR Bloc2) AND (Bloc3 OR Bloc4) se code
    #   - Bloc1 : group_open=1, group_close=0
    #   - Bloc2 : group_open=0, group_close=1
    #   - Bloc3 : group_open=1, group_close=0, logical_op=AND
    #   - Bloc4 : group_open=0, group_close=1, logical_op=OR
    group_open = models.PositiveSmallIntegerField(
        _("Parenthèses ouvrantes"),
        default=0,
        help_text=_("Nombre de '(' à ouvrir avant ce bloc (gestion de la précédence ET/OU)"),
    )
    group_close = models.PositiveSmallIntegerField(
        _("Parenthèses fermantes"),
        default=0,
        help_text=_("Nombre de ')' à fermer après ce bloc"),
    )

    sens_variation = models.CharField(
        _("Sens de variation"),
        max_length=20,
        choices=[('CROISSANT', _('Croissant')), ('DECROISSANT', _('Décroissant'))],
        default='CROISSANT',
    )

    # 5 paliers — bornes des intervalles
    score_1_inf = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_1_sup = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_2_inf = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_2_sup = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_3_inf = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_3_sup = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_4_inf = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_4_sup = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_5_inf = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    score_5_sup = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)

    # Inclusivité des frontières entre paliers. 5 flags (un inutilisé selon le
    # sens) : décroissant utilise le sup des niveaux 2..5, d'où score_5 (#545/#554).
    score_1_sup_inclusive = models.BooleanField(default=True)
    score_2_sup_inclusive = models.BooleanField(default=True)
    score_3_sup_inclusive = models.BooleanField(default=True)
    score_4_sup_inclusive = models.BooleanField(default=True)
    score_5_sup_inclusive = models.BooleanField(default=True)

    # Bornes extrêmes optionnelles
    has_borne_score1 = models.BooleanField(default=False)
    has_borne_score5 = models.BooleanField(default=False)

    # Niveaux désactivés (cases « non utilisé » de la cartouche du bloc).
    inactive_levels = models.JSONField(
        _("Niveaux inactifs"),
        default=list,
        blank=True,
        help_text=_("Liste d'entiers 1..5 marquant les paliers non utilisés."),
    )

    class Meta:
        db_table = '"general"."t_metrique_score_blocks"'
        db_table_comment = "Blocs de scoring complémentaires des métriques numériques (#247)"
        verbose_name = _("Bloc de scoring complémentaire")
        verbose_name_plural = _("Blocs de scoring complémentaires")
        ordering = ['id_metrique', 'position']
        constraints = [
            models.UniqueConstraint(
                fields=['id_metrique', 'position'],
                name='uniq_metrique_score_block_position',
            ),
        ]

    def __str__(self):
        op = self.get_logical_op_display()
        return f"{op} bloc#{self.position} (m{self.id_metrique_id})"

    def get_plan_de_gestion(self):
        """Implémente l'interface utilisée par CanModifyOnlyDraftPlan (#248)."""
        return self.id_metrique.get_plan_de_gestion() if self.id_metrique else None


class Mesure(models.Model):
    """
    Mesure datée rattachée à une métrique.
    La valeur est stockée en varchar pour flexibilité (numérique ou qualitatif).
    """

    id_mesure = models.AutoField(primary_key=True)
    id_metrique = models.ForeignKey(
        Metrique,
        on_delete=models.CASCADE,
        related_name='mesures',
        db_column='id_metrique',
        verbose_name=_("Métrique")
    )
    valeur = models.CharField(
        _("Valeur"),
        max_length=500,
        help_text=_("Valeur de la mesure (numérique ou qualitative). "
                    "Pour une métrique multi-blocs, valeur du bloc principal.")
    )
    # #453 — Niveau de la grille explicitement choisi par l'utilisateur, pour les
    # grilles discrètes (TEXTE / CHIFFRE) saisies via une liste déroulante.
    #
    # `valeur` seule ne suffit pas quand un même libellé (ou un même chiffre) est
    # défini sur plusieurs niveaux : « test » peut désigner le niveau 1 comme le
    # niveau 2, et le score ne peut pas être déduit après coup. On mémorise donc
    # le palier retenu au moment du choix.
    #
    # NULL = comportement historique (score déduit de `valeur`) : les mesures
    # déjà enregistrées et les grilles NUMERIQUE ne sont pas concernées.
    niveau = models.PositiveSmallIntegerField(
        _("Niveau de grille choisi"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text=_("Palier 1-5 explicitement sélectionné dans une grille Texte/Chiffre. "
                    "Vide = le score est déduit de la valeur.")
    )
    # #247 — Valeurs des blocs de scoring COMPLÉMENTAIRES d'une métrique NUMERIQUE
    # multi-blocs, indexées par `position` de bloc (str) : { "1": "12.5", "2": "5" }.
    # `valeur` reste la valeur du bloc principal. Le score combiné évalue la formule
    # ET/OU (parenthèses) sur les scores de chaque bloc.
    valeurs_blocs = models.JSONField(
        _("Valeurs par bloc"),
        default=dict,
        blank=True,
        help_text=_("Valeurs des blocs complémentaires, indexées par position de bloc.")
    )
    date_mesure = models.DateField(
        _("Date de mesure"),
        null=True,
        blank=True,
        help_text=_("Date à laquelle la mesure a été effectuée")
    )
    commentaire = models.TextField(
        _("Commentaire"),
        blank=True,
        null=True,
        help_text=_("Commentaire sur la mesure")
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
        db_table = '"general"."t_mesures"'
        # #859 — une seule mesure par métrique et par date : la saisie du suivi
        # (datée au 31/12 de l'année) rejouée après un échec partiel mettait
        # des mesures en double. Plusieurs dates dans l'année restent possibles.
        constraints = [
            models.UniqueConstraint(fields=['id_metrique', 'date_mesure'],
                                    name='mesure_unique_metrique_date'),
        ]
        db_table_comment = "Mesures des métriques"
        verbose_name = _("Mesure")
        verbose_name_plural = _("Mesures")
        ordering = ['-date_mesure', '-date_ajout']

    def __str__(self):
        date_str = self.date_mesure.isoformat() if self.date_mesure else "?"
        return f"{self.valeur} ({date_str}) - {self.id_metrique}"

    def get_plan_de_gestion(self):
        """Implémente l'interface utilisée par CanModifyOnlyDraftPlan (#248)."""
        return self.id_metrique.get_plan_de_gestion() if self.id_metrique else None


class IndicateurMesure(models.Model):
    """
    Saisie au niveau Indicateur (vs Mesure qui est au niveau Métrique).

    Le score d'un indicateur peut être :
      - calculé automatiquement à partir des scores de ses métriques
        (moyenne pondérée via les seuils score_X_inf/sup), ou
      - saisi manuellement par l'utilisateur (override) avec un commentaire
        justifiant ce choix.

    Cette table conserve uniquement les overrides : si aucune entrée n'existe
    pour un (indicateur, année), le score est purement calculé.

    Unique par (indicateur, année).
    """

    id_indicateur_mesure = models.AutoField(primary_key=True)
    id_indicateur = models.ForeignKey(
        Indicateur,
        on_delete=models.CASCADE,
        related_name='annual_mesures',
        db_column='id_indicateur',
        verbose_name=_("Indicateur"),
    )
    annee = models.IntegerField(_("Année"))
    score_override = models.IntegerField(
        _("Score saisi manuellement"),
        null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(5)],
        help_text=_(
            "Score saisi manuellement, écrase le calcul automatique : 1-5, "
            "ou 0 pour forcer l'état « indéterminé » (sans donnée). #519"
        ),
    )
    commentaire_override = models.TextField(
        _("Raisons de la saisie manuelle"),
        blank=True, null=True,
    )
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)
    id_utilisateur_maj = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
        db_column='id_utilisateur_maj',
        verbose_name=_("Dernier modificateur"),
    )

    class Meta:
        db_table = '"general"."t_indicateur_mesures"'
        db_table_comment = "Saisie annuelle au niveau indicateur (override manuel du score)"
        verbose_name = _("Mesure d'indicateur")
        verbose_name_plural = _("Mesures d'indicateurs")
        unique_together = ['id_indicateur', 'annee']
        ordering = ['-annee']

    def __str__(self):
        return f"IndicMesure {self.id_indicateur_id} - {self.annee} (score={self.score_override})"

    def get_plan_de_gestion(self):
        """Permet le scoping par plan via Indicateur → NE/RA → … → plan."""
        try:
            return self.id_indicateur.get_plan_de_gestion() if self.id_indicateur else None
        except Exception:
            return None


class IndicateurRealisationGlobale(models.Model):
    """
    #356 — Surcharge MANUELLE de l'évaluation globale d'un indicateur (sur toute
    la période du PG). 1-1 avec Indicateur.

    L'état courant d'un indicateur est calculé automatiquement (moyenne des scores
    annuels). Ce score calculé NE CHANGE PAS ; mais l'interprétation qu'on en fait
    peut différer : un gestionnaire peut attribuer une icône d'évaluation
    (++ / + / neutre / − / −−, soit `score_override` 5..1) qui prime sur le calcul
    pour l'affichage de la page globale et du tableau de bord.

    Le commentaire est INDÉPENDANT du forçage : on peut enregistrer un commentaire
    seul (sans score_override) pour documenter l'interprétation.

    C'est de la donnée de SUIVI : éditable après validation du plan (pas de verrou
    brouillon), comme IndicateurMesure / OperationRealisationGlobale.
    """

    id_indicateur_realisation_globale = models.AutoField(primary_key=True)
    id_indicateur = models.OneToOneField(
        Indicateur,
        on_delete=models.CASCADE,
        related_name='realisation_globale',
        db_column='id_indicateur',
        verbose_name=_("Indicateur"),
    )
    score_override = models.IntegerField(
        _("Évaluation forcée (score 1-5)"),
        null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text=_("Icône d'évaluation attribuée manuellement (5=++, 1=−−), "
                    "prime sur le calcul automatique pour l'affichage."),
    )
    commentaire_override = models.TextField(
        _("Commentaire global"),
        blank=True, null=True,
    )
    date_ajout = models.DateTimeField(_("Date d'ajout"), auto_now_add=True)
    date_maj = models.DateTimeField(_("Date de modification"), auto_now=True)
    id_utilisateur_maj = models.ForeignKey(
        'users.Role',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='+',
        db_column='id_utilisateur_maj',
        verbose_name=_("Dernier modificateur"),
    )

    class Meta:
        db_table = '"general"."t_indicateur_realisation_globale"'
        db_table_comment = "Surcharge manuelle de l'évaluation globale d'un indicateur (#356)"
        verbose_name = _("Évaluation globale d'indicateur")
        verbose_name_plural = _("Évaluations globales d'indicateur")

    def __str__(self):
        return f"Évaluation globale Indicateur {self.id_indicateur_id}"

    def get_plan_de_gestion(self):
        """Permet le scoping par plan via Indicateur."""
        try:
            return self.id_indicateur.get_plan_de_gestion()
        except Exception:
            return None
