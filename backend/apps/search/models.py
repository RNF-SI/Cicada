"""
Index de recherche du contenu des plans de gestion.

Une ligne par objet explorable (enjeu, facteur d'influence, pression, objectif
à long terme, objectif opérationnel, indicateur, action), dénormalisée pour que
l'exploration des données réponde en une seule requête, filtres et compteurs
d'onglets compris.

**Un seul index pour tous les types** : l'onglet « Tout » et le tri par
pertinence transverse imposent de classer pressions, actions et enjeux dans une
même liste, ce que des index séparés aux scores non comparables ne permettent
pas.

**Périmètre** : seuls les plans validés, modifiés ou archivés sont indexés — un
brouillon n'est pas explorable. L'indexation est donc un traitement par lot
déclenché au changement de statut (cf. ``apps/search/signals.py``), et non une
synchronisation champ par champ : le contenu d'un plan validé est verrouillé en
lecture seule (#248) et ne bouge plus.

Les deux vecteurs de recherche sont des **colonnes générées** par PostgreSQL :
elles ne peuvent pas diverger du texte indexé, et aucune étape Python ne peut
être oubliée.

- ``search_titre`` : libellés (poids A) **et objets rattachés** (poids B) —
  mode « rechercher dans les titres uniquement », activé par défaut. Depuis
  #634, chercher une espèce, un habitat, un protocole standardisé, un élément
  géologique ou une référence PressRef doit remonter les objets qui les portent
  sans avoir à élargir la recherche : ce sont des rattachements explicites, pas
  du texte de contexte.
- ``search_description``, ``search_contexte`` (libellés des ancêtres) et
  ``search_enfants`` (libellés des descendants) : un vecteur par **axe de
  portée** (#681). L'utilisateur coche « aussi dans les descriptions », « dans
  les éléments parents », « dans les éléments enfants » indépendamment ;
- ``search_full`` : la réunion de tous — c'est lui qui porte l'index GIN
  servant toute portée élargie, les axes étant ensuite revérifiés exactement.

La frontière de base n'est donc pas « titre / reste » mais « ce que l'objet
**est et porte** » d'un côté, « ce que ses parents ou ses enfants disent » de
l'autre. Le chemin d'ascendance (``chemin``) permet d'afficher l'arborescence
qui mène à l'objet retrouvé et de surligner le maillon qui a répondu (#682).
"""

from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models
from django.utils.translation import gettext_lazy as _

#: Configuration de recherche plein texte : radicalisation française + suppression
#: des accents (créée par la migration initiale de l'app).
SEARCH_CONFIG = 'public.french_unaccent'


class ContenuIndexe(models.Model):
    """Un objet du contenu d'un plan de gestion, prêt à être recherché."""

    TYPE_ENJEU = 'enjeu'
    TYPE_FACTEUR = 'facteur'
    TYPE_PRESSION = 'pression'
    TYPE_OBJECTIF_LT = 'objectif_lt'
    TYPE_OBJECTIF_OP = 'objectif_op'
    TYPE_INDICATEUR = 'indicateur'
    TYPE_ACTION = 'action'

    TYPE_CHOICES = [
        (TYPE_ENJEU, _("Enjeu")),
        (TYPE_FACTEUR, _("Facteur d'influence")),
        (TYPE_PRESSION, _("Pression")),
        (TYPE_OBJECTIF_LT, _("Objectif à long terme")),
        (TYPE_OBJECTIF_OP, _("Objectif opérationnel")),
        (TYPE_INDICATEUR, _("Indicateur")),
        (TYPE_ACTION, _("Action")),
    ]

    id = models.BigAutoField(primary_key=True)

    # ------------------------------------------------------------------ #
    # Identité de l'objet indexé
    # ------------------------------------------------------------------ #
    instance_id = models.CharField(
        _("Instance d'origine"),
        max_length=64,
        default='local',
        db_index=True,
        help_text=_(
            "Déploiement CICADA dont provient le document (#636). Vaut "
            "`settings.CICADA_INSTANCE_ID` pour les documents produits ici, et "
            "l'identifiant de l'émetteur pour un document reçu d'une autre "
            "instance. C'est la seule chose qui rende `id_objet` non ambigu : "
            "toutes les clés primaires de l'application sont des séquences "
            "locales."
        ),
    )
    type_contenu = models.CharField(
        _("Type de contenu"), max_length=20, choices=TYPE_CHOICES
    )
    id_objet = models.IntegerField(
        _("Identifiant de l'objet"),
        help_text=_("Clé primaire dans la table métier correspondante."),
    )
    id_pg = models.ForeignKey(
        'plans.PlanGestion',
        on_delete=models.CASCADE,
        db_column='id_pg',
        related_name='contenus_indexes',
        verbose_name=_("Plan de gestion"),
        null=True, blank=True,
        help_text=_(
            "NULL pour un document reçu d'une autre instance : le plan n'existe "
            "pas dans cette base. Le bandeau à afficher est alors dans "
            "`plan_denorm`."
        ),
    )
    plan_denorm = models.JSONField(
        _("Bandeau du plan (documents distants)"),
        default=dict, blank=True,
        help_text=_(
            "Snapshot du bandeau « plan / gestionnaire / période » d'une tuile, "
            "capturé au moment de la publication. Renseigné uniquement pour les "
            "documents distants : pour les documents locaux, ces libellés "
            "restent joints à la volée et ne peuvent donc pas devenir obsolètes."
        ),
    )
    index_version = models.PositiveSmallIntegerField(
        _("Version des extracteurs"),
        default=0,
        db_index=True,
        help_text=_(
            "Version d'`apps.search.indexing` qui a produit la ligne (#634). "
            "Une ligne écrite par une version antérieure est périmée : le "
            "contenu du plan n'ayant plus le droit de bouger une fois validé, "
            "rien ne la réécrirait autrement, et une recherche ajoutée depuis "
            "ne trouverait jamais rien. 0 = index antérieur au suivi de version."
        ),
    )

    # ------------------------------------------------------------------ #
    # Texte recherché
    # ------------------------------------------------------------------ #
    titre = models.CharField(_("Libellé"), max_length=500)
    description = models.TextField(_("Description"), blank=True, default='')
    rattachements = models.TextField(
        _("Objets rattachés"),
        blank=True,
        default='',
        help_text=_(
            "Espèces (noms scientifiques ET vernaculaires), habitats, éléments "
            "géologiques, protocoles standardisés, références PressRef et "
            "catégories d'action rattachés à l'objet ou à son enjeu. "
            "Interrogé dans les DEUX modes (#634)."
        ),
    )
    contexte = models.TextField(
        _("Contexte"),
        blank=True,
        default='',
        help_text=_(
            "Libellés des objets ancêtres. Interrogé seulement si la portée "
            "« éléments parents » est cochée."
        ),
    )
    enfants = models.TextField(
        _("Descendance"),
        blank=True,
        default='',
        help_text=_(
            "Libellés des objets descendants (#682) : un enjeu porte ici ses "
            "objectifs, indicateurs, métriques et actions. Interrogé seulement "
            "si la portée « éléments enfants » est cochée — c'est ce qui fait "
            "ressortir un enjeu quand c'est l'un de ses objectifs qui porte le "
            "mot cherché."
        ),
    )

    # ------------------------------------------------------------------ #
    # Affichage de la tuile de résultat
    # ------------------------------------------------------------------ #
    parent_type = models.CharField(
        _("Type du parent"), max_length=20, null=True, blank=True,
        help_text=_(
            "Code du type de l'objet parent. Volontairement libre : le parent "
            "d'une action peut être un suivi/inventaire, qui n'est pas lui-même "
            "un type explorable."
        ),
    )
    parent_libelle = models.CharField(
        _("Libellé du parent"), max_length=500, null=True, blank=True,
    )
    chemin = models.JSONField(
        _("Ascendance"),
        default=list, blank=True,
        help_text=_(
            "Ancêtres de l'objet, de l'enjeu jusqu'au parent direct, sous la "
            "forme [{type, id, libelle}] (#682). C'est ce qui permet à une tuile "
            "de résultat de montrer l'arborescence qui mène à l'objet retrouvé — "
            "et, en mode élargi, de désigner l'ancêtre dont le libellé a "
            "répondu. `parent_type` / `parent_libelle` en sont le dernier "
            "maillon, conservés pour les lecteurs qui ne connaissent pas cette "
            "colonne."
        ),
    )
    enjeu_slug = models.CharField(
        _("Slug de l'enjeu de la branche"), max_length=255, null=True, blank=True,
        help_text=_(
            "Slug de l'enjeu dont l'objet descend (le sien pour un enjeu). Sert "
            "à ouvrir l'arborescence réelle du plan sur la bonne branche (#683)."
        ),
    )
    sous_type = models.CharField(
        _("Sous-type"), max_length=50, null=True, blank=True,
        help_text=_(
            "Code de la facette propre au type : `ecologique`/`socioeco` pour "
            "un enjeu, `ETAT`/`PRESSION`/`REPONSE` pour un indicateur, code de "
            "catégorie d'action (`SP`, `CS`…) pour une action."
        ),
    )
    sous_type_libelle = models.CharField(
        _("Libellé du sous-type"), max_length=255, null=True, blank=True,
    )
    # #780 — codes de référentiel portés par l'objet, préfixés du référentiel :
    # `TYPE_ACTION:CS.1.1`, `PRESSREF:1.1`, `TAXREF:4001`, `HABREF:123`. Avec
    # les correspondances entre versions (`apps/search/equivalences.py`), un
    # filtre retrouve un objet publié sous un ancien code équivalent.
    codes_referentiel = ArrayField(
        models.CharField(max_length=64),
        verbose_name=_("Codes de référentiel"), default=list, blank=True,
    )

    # ------------------------------------------------------------------ #
    # Facettes héritées du plan (dénormalisées pour le filtrage et les
    # compteurs : une jointure de moins par facette et par requête)
    # ------------------------------------------------------------------ #
    statut_pg = models.CharField(_("Statut du plan"), max_length=20)
    annee_debut = models.IntegerField(_("Année de début"), null=True, blank=True)
    annee_fin = models.IntegerField(_("Année de fin"), null=True, blank=True)
    # #676 — prolongation du plan (#250) : il reste « en cours » jusqu'à
    # annee_fin + annees_extension. Même nom que sur `PlanGestion`, pour que
    # `q_statuts()` s'applique indifféremment au plan et à l'index.
    annees_extension = models.PositiveSmallIntegerField(
        _("Années d'extension"), default=0,
    )
    site_ids = ArrayField(
        models.IntegerField(), verbose_name=_("Sites"), default=list, blank=True,
    )
    organisme_ids = ArrayField(
        models.IntegerField(),
        verbose_name=_("Organismes gestionnaires"),
        default=list, blank=True,
    )
    type_site_codes = ArrayField(
        models.CharField(max_length=25),
        verbose_name=_("Types d'aires protégées"),
        default=list, blank=True,
    )
    area_ids = ArrayField(
        models.IntegerField(),
        verbose_name=_("Zones géographiques"),
        default=list, blank=True,
        help_text=_("Identifiants ref_geo des départements ET des régions."),
    )

    # ------------------------------------------------------------------ #
    # Vecteurs de recherche (colonnes générées par PostgreSQL)
    # ------------------------------------------------------------------ #
    search_titre = models.GeneratedField(
        expression=(
            SearchVector('titre', weight='A', config=SEARCH_CONFIG)
            + SearchVector('rattachements', weight='B', config=SEARCH_CONFIG)
        ),
        output_field=SearchVectorField(),
        db_persist=True,
        verbose_name=_("Vecteur — libellé et objets rattachés"),
    )
    # Un vecteur par axe de portée (#681). Ils ne portent pas d'index GIN :
    # une portée intermédiaire (« aussi dans les descriptions », sans les
    # parents) est servie par l'index de `search_full`, qui en est un
    # sur-ensemble, puis revérifiée exactement sur ces colonnes — cf.
    # `filters.vecteur_de_portee`.
    search_description = models.GeneratedField(
        expression=SearchVector('description', weight='B', config=SEARCH_CONFIG),
        output_field=SearchVectorField(),
        db_persist=True,
        verbose_name=_("Vecteur — description"),
    )
    search_contexte = models.GeneratedField(
        expression=SearchVector('contexte', weight='C', config=SEARCH_CONFIG),
        output_field=SearchVectorField(),
        db_persist=True,
        verbose_name=_("Vecteur — éléments parents"),
    )
    search_enfants = models.GeneratedField(
        expression=SearchVector('enfants', weight='C', config=SEARCH_CONFIG),
        output_field=SearchVectorField(),
        db_persist=True,
        verbose_name=_("Vecteur — éléments enfants"),
    )
    search_full = models.GeneratedField(
        expression=(
            SearchVector('titre', weight='A', config=SEARCH_CONFIG)
            + SearchVector('rattachements', weight='B', config=SEARCH_CONFIG)
            + SearchVector('description', weight='B', config=SEARCH_CONFIG)
            + SearchVector('contexte', weight='C', config=SEARCH_CONFIG)
            + SearchVector('enfants', weight='C', config=SEARCH_CONFIG)
        ),
        output_field=SearchVectorField(),
        db_persist=True,
        verbose_name=_("Vecteur — texte complet"),
    )

    date_indexation = models.DateTimeField(_("Indexé le"), auto_now=True)

    class Meta:
        db_table = '"ccd_search"."t_recherche_contenu"'
        verbose_name = _("Contenu indexé")
        verbose_name_plural = _("Contenus indexés")
        constraints = [
            # L'instance fait partie de la clé : deux déploiements peuvent
            # légitimement avoir un enjeu n° 42 (#636).
            models.UniqueConstraint(
                fields=['instance_id', 'type_contenu', 'id_objet'],
                name='uq_recherche_contenu_objet',
            ),
        ]
        indexes = [
            GinIndex(fields=['search_titre'], name='idx_recherche_titre_gin'),
            GinIndex(fields=['search_full'], name='idx_recherche_full_gin'),
            # Tolérance aux fautes de frappe sur les libellés…
            GinIndex(
                fields=['titre'], name='idx_recherche_titre_trgm',
                opclasses=['gin_trgm_ops'],
            ),
            # …et sur les objets rattachés (#634) : un nom d'habitat, d'espèce
            # ou de protocole est long, latin et rarement tapé sans faute — la
            # radicalisation ne pardonne rien, seule la similarité rattrape.
            GinIndex(
                fields=['rattachements'], name='idx_recherche_ratt_trgm',
                opclasses=['gin_trgm_ops'],
            ),
            GinIndex(fields=['site_ids'], name='idx_recherche_sites'),
            GinIndex(fields=['organisme_ids'], name='idx_recherche_organismes'),
            GinIndex(fields=['type_site_codes'], name='idx_recherche_types_site'),
            GinIndex(fields=['area_ids'], name='idx_recherche_areas'),
            models.Index(fields=['type_contenu'], name='idx_recherche_type'),
            models.Index(fields=['statut_pg'], name='idx_recherche_statut'),
        ]

    def __str__(self):
        return f"[{self.type_contenu}] {self.titre}"


class RaccordementHub(models.Model):
    """
    Raccordement de cette instance au hub d'exploration, obtenu par adhésion
    (#696) ou saisi dans Administration > Paramètres (#695).

    **Singleton** (une seule ligne, `pk=1`) : une instance a un seul hub, celui
    de RNF. Une instance raccordée par ses variables d'environnement n'en a pas
    besoin.

    ## Pourquoi les jetons sont tirés ici

    Le jeton du hub **ne voyage jamais** : l'instance tire elle-même ses deux
    jetons, n'en transmet que les empreintes SHA-256 (via l'API de suivi), et
    le hub n'enregistre que ces empreintes. Ni RNF, ni le suivi, ni le réseau ne
    voient passer un secret utilisable. La contrepartie est qu'ils doivent être
    conservés ici, d'où le chiffrement (cf. `apps.search.raccordement`) : une
    copie de la base ne suffit pas à publier au nom de la structure, il faut
    aussi la `SECRET_KEY`.
    """

    STATUT_AUCUNE = ''
    #: #923 — demande envoyée, réponse du suivi non reçue (délai dépassé,
    #: coupure) : les jetons sont gardés jusqu'à ce que la relecture dise si
    #: la demande est arrivée.
    STATUT_ENVOI_INCERTAIN = 'envoi_incertain'
    STATUT_EN_ATTENTE = 'en_attente'
    #: RNF a envoyé par e-mail un code de confirmation à l'administrateur.
    STATUT_CODE_ENVOYE = 'code_envoye'
    STATUT_ACCEPTEE = 'acceptee'
    STATUT_REFUSEE = 'refusee'
    STATUT_CHOICES = [
        (STATUT_AUCUNE, _("Aucune demande")),
        (STATUT_ENVOI_INCERTAIN, _("Demande envoyée, réponse non reçue")),
        (STATUT_EN_ATTENTE, _("En attente")),
        (STATUT_CODE_ENVOYE, _("Code de confirmation envoyé")),
        (STATUT_ACCEPTEE, _("Acceptée")),
        (STATUT_REFUSEE, _("Refusée")),
    ]

    # Identité de l'instance saisie dans Administration > Paramètres, pour une
    # instance dont le `.env` ne la porte pas (installée sans la case
    # « exploration fédérée »). Le `.env` prime s'il est renseigné ; toute
    # lecture passe par `apps.search.identite`.
    instance_id = models.CharField(
        _("Identifiant de l'instance"), max_length=50, blank=True, default='',
    )
    instance_libelle = models.CharField(
        _("Nom de la structure"), max_length=200, blank=True, default='',
    )
    url_publique = models.CharField(
        _("Adresse publique de l'instance"), max_length=500, blank=True, default='',
    )

    jeton_depot_chiffre = models.TextField(_("Jeton de dépôt (chiffré)"), blank=True, default='')
    jeton_lecture_chiffre = models.TextField(_("Jeton de lecture (chiffré)"), blank=True, default='')

    adhesion_statut = models.CharField(
        _("Statut de l'adhésion"), max_length=20, blank=True, default='',
        choices=STATUT_CHOICES,
    )
    adhesion_instance_id = models.CharField(
        _("Identifiant proposé"), max_length=50, blank=True, default='',
    )
    adhesion_demandee_le = models.DateTimeField(_("Demandée le"), null=True, blank=True)
    adhesion_actualisee_le = models.DateTimeField(_("Actualisée le"), null=True, blank=True)
    adhesion_motif = models.TextField(_("Motif du refus"), blank=True, default='')
    # Contact déclaré dans la demande : RNF l'appelle, puis lui envoie le code
    # de confirmation. Le code lui-même n'est **jamais** conservé ici — il ne
    # fait que transiter de l'administrateur vers le suivi.
    adhesion_contact_nom = models.CharField(
        _("Contact (nom)"), max_length=200, blank=True, default='',
    )
    adhesion_contact_email = models.EmailField(
        _("Contact (e-mail)"), blank=True, default='',
    )
    adhesion_code_expire_le = models.DateTimeField(
        _("Code de confirmation valable jusqu'au"), null=True, blank=True,
    )
    hub_url = models.CharField(
        _("URL du hub"), max_length=500, blank=True, default='',
        help_text=_("Reçue du suivi à l'acceptation de l'adhésion."),
    )
    # Jetons saisis à la main par un super admin (#695) — délivrés par
    # `enroler_instance` côté hub, hors adhésion. Ils sont effectifs sans
    # attendre d'acceptation : RNF les a déjà enrôlés.
    jetons_saisis = models.BooleanField(
        _("Jetons saisis manuellement"), default=False,
    )
    EXPLORATION_CHOICES = [
        ('', _("Selon la configuration du serveur")),
        ('local', _("Index local")),
        ('hub', _("Hub d'exploration")),
    ]
    # Relais de l'exploration réglé dans l'interface (#695). Vide = la valeur
    # de `CICADA_EXPLORATION_SOURCE`. Contrairement à l'URL et aux jetons, le
    # réglage en base **prime** sur l'environnement : l'installeur écrit
    # toujours cette variable, l'interface n'aurait sinon jamais d'effet.
    exploration_source = models.CharField(
        _("Source de l'exploration"), max_length=10, blank=True, default='',
        choices=EXPLORATION_CHOICES,
    )
    # L'adhésion vient d'être acceptée sans que personne ait choisi la source
    # de l'exploration : elle passera au hub à la première publication réussie.
    # Pas avant — le hub ne sert pas une instance qui n'a encore rien déposé,
    # l'exploration afficherait son refus.
    relais_a_ouvrir = models.BooleanField(
        _("Exploration nationale à ouvrir après la première publication"), default=False,
    )
    # Le consentement au partage a été retiré, mais le hub n'a pas encore
    # purgé les plans de l'instance (injoignable au moment du décochage). Le
    # retrait est relancé chaque heure tant que ce drapeau est levé : un
    # consentement retiré doit être honoré même si le réseau ne suit pas.
    retrait_en_attente = models.BooleanField(
        _("Retrait du hub en attente"), default=False,
        help_text=_(
            "Le partage a été désactivé mais le hub n'a pas pu être joint : le "
            "retrait des plans publiés est relancé automatiquement."
        ),
    )

    class Meta:
        db_table = '"ccd_search"."t_raccordement_hub"'
        verbose_name = _("Raccordement au hub")
        verbose_name_plural = _("Raccordement au hub")

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def charger(cls):
        """La ligne unique, ou une instance vierge non enregistrée."""
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    def __str__(self):
        return f"Raccordement au hub ({self.adhesion_statut or 'aucune demande'})"


class PublicationHub(models.Model):
    """
    Historique des publications vers le hub (#698).

    La publication de nuit tourne sans témoin : sans trace consultable, une
    instance peut cesser de publier pendant des semaines sans que personne ne
    s'en aperçoive — et ses plans vieillir sur le hub. On ne garde que les
    dernières (`CONSERVATION`) : c'est un tableau de bord, pas un journal d'audit.
    """

    CONSERVATION = 50

    ORIGINE_NUIT = 'nuit'
    ORIGINE_MANUELLE = 'manuelle'
    #: Retrait relancé par la tâche horaire après un hub injoignable.
    ORIGINE_RELANCE = 'relance'
    ORIGINE_CHOICES = [
        (ORIGINE_NUIT, _("Publication de nuit")),
        (ORIGINE_MANUELLE, _("Publication manuelle")),
        (ORIGINE_RELANCE, _("Relance automatique")),
    ]

    RESULTAT_REUSSIE = 'reussie'
    RESULTAT_ECHEC = 'echec'
    RESULTAT_IGNOREE = 'ignoree'
    #: Les plans de l'instance ont été retirés du hub (partage désactivé ou
    #: `retrait_federation`) : `depublies` en porte le nombre.
    RESULTAT_RETRAIT = 'retrait'
    RESULTAT_CHOICES = [
        (RESULTAT_REUSSIE, _("Réussie")),
        (RESULTAT_ECHEC, _("Échec")),
        (RESULTAT_IGNOREE, _("Ignorée")),
        (RESULTAT_RETRAIT, _("Retrait")),
    ]

    date = models.DateTimeField(_("Date"), auto_now_add=True, db_index=True)
    origine = models.CharField(_("Origine"), max_length=10, choices=ORIGINE_CHOICES)
    resultat = models.CharField(_("Résultat"), max_length=10, choices=RESULTAT_CHOICES)
    plans = models.PositiveIntegerField(_("Plans publiés"), default=0)
    documents = models.PositiveIntegerField(_("Documents publiés"), default=0)
    depublies = models.PositiveIntegerField(_("Plans dépubliés"), default=0)
    message = models.CharField(_("Message"), max_length=500, blank=True, default='')

    class Meta:
        db_table = '"ccd_search"."t_publication_hub"'
        verbose_name = _("Publication vers le hub")
        verbose_name_plural = _("Publications vers le hub")
        ordering = ['-date', '-id']

    @classmethod
    def enregistrer(cls, origine, resultat, plans=0, documents=0, depublies=0, message=''):
        """Ajoute une entrée et purge au-delà des `CONSERVATION` dernières."""
        entree = cls.objects.create(
            origine=origine, resultat=resultat, plans=plans or 0,
            documents=documents or 0, depublies=depublies or 0,
            message=(message or '')[:500],
        )
        anciennes = cls.objects.order_by('-date', '-id').values_list('pk', flat=True)[cls.CONSERVATION:]
        cls.objects.filter(pk__in=list(anciennes)).delete()
        return entree

    def __str__(self):
        return f"{self.date:%Y-%m-%d %H:%M} {self.origine} {self.resultat}"
