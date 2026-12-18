"""
Serializers pour l'API REST Opérations (Actions).
"""
from django.db import transaction

from apps.core.serializer_mixins import SansValeurParDefautEnMiseAJourMixin
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from drf_spectacular.types import OpenApiTypes

from config.spectacular import geojson_geometry_schema

from .fonctions_inclusives import libelle_enregistre
from .rh_total import est_temps_total_unique, fusionner_annee, fusionner_temps_total
from .models_indicateurs import sorte_indicateur
from .models_operations import (
    Protocole, SuiviInventaire,
    Operation, CorOperationSite, CorOperationMetrique,
    OperationAnnee, OperationAnneeOrganisme, FinanceOperation, Financeur,
    RealisationFinanceur,
    RealisationOperationAnnee, RealisationOperationAnneeOrganisme,
    Fonction, Poste, PosteFonction,
    OperationAnneeRH, RealisationOperationAnneeRH,
    CategorieDepense,
)


# =============================================================================
# Helpers — code d'affichage des opérations (#228 / 2026-05-12)
# =============================================================================

# #486 — Clé sous laquelle le code d'une action *pas encore enregistrée* est
# renvoyé par `compute_operation_codes_for_plan(..., pending=...)`. Volontairement
# non entière pour ne jamais entrer en collision avec un `id_operation`.
PENDING_OPERATION_KEY = '__pending__'


def compute_operation_codes_for_plan(plan_id, overrides=None, pending=None):
    """
    Calcule pour chaque Operation rattachée au plan son code d'affichage
    `<prefix><rang>` (ex: 'CS1', 'SP2'), basé sur l'ordre de lecture naturel
    du plan (#228, version du 2026-05-12) :

      Enjeu → OLT → NE → Indicateur → Métrique → Action
              (puis branche OO/RA en parallèle)
              Facteur → Pression → OO → RA → Indicateur → Métrique → Action
              (puis les OO rattachés directement à l'enjeu / FCR, #337)

    À chaque niveau, le tri se fait par `(ordre, id)`. Une Operation
    rattachée à plusieurs métriques (M2M) est comptée **une seule fois**
    selon sa PREMIÈRE occurrence dans le parcours. Le DnD intra-métrique
    décale donc le rang d'une action localement (typiquement de ±1) et
    n'affecte pas les actions des autres branches/métriques.

    #486 — Prévisualisation avant enregistrement. Deux paramètres optionnels
    permettent de simuler l'état du formulaire sans rien persister :

      - `overrides` : {id_operation: {'code_prefix': 'CS', 'numero_manuel': 3}}
        remplace, pour l'action en cours d'édition, les valeurs en base. Une
        clé présente à None est honorée (retour à la numérotation auto).
      - `pending` : {'code_prefix': 'CS', 'numero_manuel': None,
        'id_metrique': X} ou {'…', 'id_indicateur': Y} — action pas encore
        créée, insérée en FIN de la liste d'actions de son parent (c'est la
        position que lui donnera la création). Son code est renvoyé sous la
        clé `PENDING_OPERATION_KEY`.

    Retour : dict {id_operation: 'CS1', ...}.
    """
    overrides = overrides or {}
    # Import local pour éviter les cycles d'import.
    from django.db.models import Prefetch
    from .models import PlanGestion
    from .models_enjeux import (
        Enjeu, CorFacteurEnjeu, CorPressionFacteur, Pression, pressions_du_facteur,
        ObjectifLongTerme, NiveauExigence,
        ObjectifOperationnel, ResultatAttendu,
    )
    from .models_indicateurs import Indicateur, Metrique

    plan = PlanGestion.objects.filter(pk=plan_id).first()
    if plan is None:
        return {}

    # Tout le sous-arbre est précháargé en quelques requêtes via Prefetch
    # (au lieu d'une cascade de queries lazy par niveau). Chaque niveau
    # impose son tri pour qu'on puisse parcourir sans re-requêter.
    operations_qs = (
        Operation.objects
        .select_related('id_type_action', 'id_categorie_action_reserve')
        .order_by('ordre', 'id_operation')
    )
    metriques_qs = (
        Metrique.objects
        .order_by('ordre', 'id_metrique')
        .prefetch_related(Prefetch('operations', queryset=operations_qs))
    )
    indicateurs_qs = (
        Indicateur.objects
        .order_by('ordre', 'id_indicateur')
        .prefetch_related(
            Prefetch('metriques', queryset=metriques_qs),
            # #367 — actions rattachées directement à l'indicateur (sans métrique)
            Prefetch('operations', queryset=operations_qs),
        )
    )
    ne_qs = (
        NiveauExigence.objects
        .order_by('ordre', 'id_ne')
        .prefetch_related(Prefetch('indicateurs', queryset=indicateurs_qs))
    )
    olt_qs = (
        ObjectifLongTerme.objects
        .order_by('ordre', 'id_olt')
        .prefetch_related(Prefetch('niveaux_exigence', queryset=ne_qs))
    )
    ra_qs = (
        ResultatAttendu.objects
        .order_by('ordre', 'id_ra')
        .prefetch_related(Prefetch('indicateurs', queryset=indicateurs_qs))
    )
    oo_qs = (
        ObjectifOperationnel.objects
        .order_by('ordre', 'id_oo')
        .prefetch_related(Prefetch('resultats_attendus', queryset=ra_qs))
    )
    pression_qs = (
        Pression.objects
        .order_by('ordre', 'id_pression')
        .prefetch_related(Prefetch('objectifs_operationnels', queryset=oo_qs))
    )
    # #552 — Un facteur peut être partagé entre plusieurs enjeux : son ordre
    # d'affichage est propre à chaque enjeu et porté par la table de liaison
    # CorFacteurEnjeu (et non plus par le facteur). On parcourt donc les liens
    # triés par `ordre`, en préchargeant le facteur et ses pressions.
    cor_facteur_qs = (
        CorFacteurEnjeu.objects
        .order_by('ordre', 'id')
        .select_related('id_facteur_influence')
        .prefetch_related(
            Prefetch('id_facteur_influence__pressions', queryset=pression_qs),
            # #932 — pressions liées au facteur.
            Prefetch('id_facteur_influence__cor_pressions', queryset=CorPressionFacteur.objects
                     .select_related('id_pression')
                     .prefetch_related(Prefetch('id_pression__objectifs_operationnels', queryset=oo_qs))),
        )
    )
    enjeux = (
        Enjeu.objects
        .filter(id_pg=plan)
        .order_by('ordre', 'id_enjeu')
        .prefetch_related(
            Prefetch('objectifs_long_terme', queryset=olt_qs),
            Prefetch('cor_facteurs', queryset=cor_facteur_qs),
            # #337 / #931 — OO rattachés directement à l'enjeu / FCR, sans pression.
            Prefetch('objectifs_operationnels_directs', queryset=oo_qs),
        )
    )

    seen_op_ids = []
    operations_by_id = {}
    seen_oos = set()

    # #486 — parent de l'action en cours de création (non enregistrée).
    pending_metrique_id = (pending or {}).get('id_metrique')
    pending_indicateur_id = (pending or {}).get('id_indicateur')

    def append_pending_if_parent(kind, parent_id):
        """Insère l'action pending en fin de liste de son parent (#486)."""
        if pending is None or PENDING_OPERATION_KEY in operations_by_id:
            return
        expected = pending_metrique_id if kind == 'metrique' else pending_indicateur_id
        if expected is not None and expected == parent_id:
            operations_by_id[PENDING_OPERATION_KEY] = None
            seen_op_ids.append(PENDING_OPERATION_KEY)

    def visit_indicateur_metriques(indicateur):
        # `metriques.all()` et `operations.all()` puisent dans le prefetch
        # (déjà trié au niveau de la queryset) — aucune nouvelle requête.
        for metrique in indicateur.metriques.all():
            for op in metrique.operations.all():
                if op.pk in operations_by_id:
                    continue
                operations_by_id[op.pk] = op
                seen_op_ids.append(op.pk)
            append_pending_if_parent('metrique', metrique.pk)
        # #367 — actions rattachées directement à l'indicateur (sans métrique)
        for op in indicateur.operations.all():
            if op.pk in operations_by_id:
                continue
            operations_by_id[op.pk] = op
            seen_op_ids.append(op.pk)
        append_pending_if_parent('indicateur', indicateur.pk)

    def visit_oo(oo):
        if oo.pk in seen_oos:
            return
        seen_oos.add(oo.pk)
        for ra in oo.resultats_attendus.all():
            for indicateur in ra.indicateurs.all():
                visit_indicateur_metriques(indicateur)

    for enjeu in enjeux:
        # Branche NE : Enjeu → OLT → NE → Indicateur → Métrique → Action
        for olt in enjeu.objectifs_long_terme.all():
            for ne in olt.niveaux_exigence.all():
                for indicateur in ne.indicateurs.all():
                    visit_indicateur_metriques(indicateur)

        # Branche OO/RA : Enjeu → Facteur → Pression → OO → RA → Indic → Met → Action
        # (#552 — via CorFacteurEnjeu, trié par l'ordre propre à cet enjeu)
        for cor_facteur in enjeu.cor_facteurs.all():
            facteur = cor_facteur.id_facteur_influence
            for pression in pressions_du_facteur(facteur):  # #932
                for oo in pression.objectifs_operationnels.all():
                    visit_oo(oo)
        # OO rattachés directement à l'enjeu / FCR (#337), après ses facteurs :
        # sans ce passage, leurs actions n'avaient pas de numéro (#931).
        for oo in enjeu.objectifs_operationnels_directs.all():
            visit_oo(oo)

    # #486 — L'action en création dont le parent n'a pas été atteint (métrique
    # orpheline, indicateur hors arbre…) est tout de même numérotée, en fin de
    # parcours, pour ne jamais laisser le formulaire sans aperçu.
    if pending is not None and PENDING_OPERATION_KEY not in operations_by_id:
        operations_by_id[PENDING_OPERATION_KEY] = None
        seen_op_ids.append(PENDING_OPERATION_KEY)

    def resolve(op_id):
        """(prefix, numero_manuel) effectifs, overrides #486 appliqués."""
        if op_id == PENDING_OPERATION_KEY:
            return pending.get('code_prefix') or 'AC', pending.get('numero_manuel')
        op = operations_by_id[op_id]
        override = overrides.get(op_id)
        if override is None:
            return op.code_prefix, op.numero_manuel
        prefix = override['code_prefix'] if 'code_prefix' in override else op.code_prefix
        numero = override['numero_manuel'] if 'numero_manuel' in override else op.numero_manuel
        return prefix or 'AC', numero

    # Calcul des rangs par préfixe dans l'ordre rencontré.
    # #485 — Un numéro fixé manuellement (`numero_manuel`) est réservé pour son
    # préfixe : l'action garde ce numéro quel que soit l'ordre (drag & drop),
    # et l'auto-numérotation des autres actions du même préfixe saute cet indice.
    reserved = {}
    for op_id in seen_op_ids:
        prefix, numero_manuel = resolve(op_id)
        if numero_manuel:
            reserved.setdefault(prefix, set()).add(numero_manuel)

    counters = {}
    codes = {}
    for op_id in seen_op_ids:
        prefix, numero_manuel = resolve(op_id)
        if numero_manuel:
            codes[op_id] = f"{prefix}{numero_manuel}"
            continue
        # Prochain indice automatique libre (non réservé) pour ce préfixe.
        n = counters.get(prefix, 0) + 1
        while n in reserved.get(prefix, ()):
            n += 1
        counters[prefix] = n
        codes[op_id] = f"{prefix}{n}"
    return codes


def _compute_operation_code_affichage(op):
    """Fallback : calcule le code pour UNE operation (potentiellement coûteux)."""
    plan = op.get_plan_de_gestion()
    if not plan:
        return f"{op.code_prefix}?"
    codes = compute_operation_codes_for_plan(plan.pk)
    return codes.get(op.id_operation, f"{op.code_prefix}?")


def _response_metrique_grid(m):
    """#452 — Format + grille de scoring d'une métrique d'indicateur de réponse.

    Exposé à part (uniquement pour les métriques REPONSE) pour permettre une
    saisie/visu *type-aware* : select des libellés pour TEXTE (#464), valeurs
    numériques pour CHIFFRE (#465), seuils + score auto pour NUMERIQUE.
    """
    grid = {
        'format_metrique_id': m.format_metrique_id,
        'format_metrique_mnemonique': getattr(m.format_metrique, 'mnemonique', None) if m.format_metrique_id else None,
        'type_metrique_mnemonique': getattr(m.type_metrique, 'mnemonique', None) if m.type_metrique_id else None,
        # #452 — unité et pondération de la métrique de réponse (éditées dans la
        # grille) : exposées pour que le formulaire les ré-affiche et que la
        # sauvegarde ne les perde pas.
        'unite': m.unite or '',
        'ponderation': m.ponderation,
        'sens_variation': m.sens_variation,
        'has_borne_score1': m.has_borne_score1,
        'has_borne_score5': m.has_borne_score5,
        'inactive_levels': m.inactive_levels or [],
        # #247/#452 — bloc principal (intitulé + parenthésage) et blocs de scoring
        # complémentaires (ET/OU) exposés pour que la fiche d'action affiche la
        # grille multi-blocs des indicateurs de réponse NUMERIQUE, à l'identique de
        # l'arborescence des enjeux (MetriqueGridDisplayComponent lit `score_blocks`).
        'bloc_intitule': m.bloc_intitule or '',
        'group_open': m.group_open,
        'group_close': m.group_close,
        'score_blocks': [_score_block_grid(b) for b in m.score_blocks.all()],
    }
    for i in range(1, 6):
        grid[f'score_{i}_inf'] = getattr(m, f'score_{i}_inf')
        grid[f'score_{i}_sup'] = getattr(m, f'score_{i}_sup')
        grid[f'score_{i}_val'] = getattr(m, f'score_{i}_val')
        grid[f'score_{i}_label'] = getattr(m, f'score_{i}_label')
    for i in range(1, 5):
        grid[f'score_{i}_sup_inclusive'] = getattr(m, f'score_{i}_sup_inclusive')
    return grid


def _score_block_grid(b):
    """#247 — Bloc de scoring complémentaire (ET/OU) d'une métrique numérique,
    sérialisé pour la grille (mêmes champs que MetriqueScoreBlockSerializer,
    construits inline pour éviter un import croisé serializers_indicateurs)."""
    block = {
        'id_score_block': b.id_score_block,
        'position': b.position,
        'intitule': b.intitule,
        'unite': b.unite,
        'logical_op': b.logical_op,
        'group_open': b.group_open,
        'group_close': b.group_close,
        'sens_variation': b.sens_variation,
        'has_borne_score1': b.has_borne_score1,
        'has_borne_score5': b.has_borne_score5,
        'inactive_levels': b.inactive_levels or [],
    }
    for i in range(1, 6):
        block[f'score_{i}_inf'] = getattr(b, f'score_{i}_inf')
        block[f'score_{i}_sup'] = getattr(b, f'score_{i}_sup')
    for i in range(1, 5):
        block[f'score_{i}_sup_inclusive'] = getattr(b, f'score_{i}_sup_inclusive')
    return block


# =============================================================================
# Serializers pour les entités nested
# =============================================================================

class RealisationOperationAnneeOrganismeSerializer(serializers.ModelSerializer):
    """Réalisation ventilée par organisme (1-1 avec OperationAnneeOrganisme)."""
    # #794 — la saisie retrouve par son organisme une ligne créée à la volée.
    id_organisme = serializers.IntegerField(
        source='id_operation_annee_organisme.id_organisme_id', read_only=True)

    class Meta:
        model = RealisationOperationAnneeOrganisme
        fields = [
            'id_realisation_op_annee_organisme',
            'id_operation_annee_organisme',
            'id_organisme',
            'budget_fonctionnement_realise',
            'budget_investissement_realise',
            'etp_realise',
            # #600 (Q2b) — coût stage réalisé (miroir du prévisionnel).
            'cout_stage_realise',
            # #722 — coût salarial réalisé saisi (coût salarial non calculé).
            'cout_salarial_realise', 'cout_salarial_invest_realise',
            # #608 — détail des coûts réalisés (ventilation maximale).
            'cout_prestataire_realise', 'autre_cout_realise', 'autre_cout_commentaire_realise',
            'cout_prestataire_invest_realise', 'autre_cout_invest_realise',
            'autre_cout_invest_commentaire_realise',
            'date_ajout', 'date_maj',
        ]
        read_only_fields = ['id_realisation_op_annee_organisme', 'date_ajout', 'date_maj']


# =============================================================================
# Ressources humaines (#560) — fonctions, postes du PG, lignes RH
# =============================================================================

class FonctionSerializer(serializers.ModelSerializer):
    """
    Fonction / poste (#560, #596).

    `id_pg` porte la portée (#631) : vide pour une fonction du socle partagée
    par tous les plans, renseigné pour une fonction propre à un plan.
    """
    # #633 — le type de poste est une nomenclature ; l'API continue d'échanger
    # son mnémonique en minuscules (« salarie »), via la propriété du modèle.
    type_poste = serializers.CharField(
        required=False, allow_blank=True, default=Fonction.TYPE_SALARIE
    )
    type_poste_display = serializers.CharField(read_only=True)

    class Meta:
        model = Fonction
        fields = [
            'id_fonction', 'libelle', 'id_pg', 'type_poste', 'type_poste_display',
            'finance_par_defaut', 'is_socle', 'actif',
        ]
        read_only_fields = ['id_fonction', 'is_socle', 'type_poste_display']
        extra_kwargs = {'id_pg': {'required': False, 'allow_null': True}}

    def validate_libelle(self, value):
        """
        Une forme inclusive saisie (« Conservateur·rice ») est ramenée à la
        forme enregistrée (#973) : l'écriture inclusive n'est qu'un affichage.
        """
        return libelle_enregistre(value)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['libelle'] = instance.libelle_affiche
        return data

    def validate_type_poste(self, value):
        """Refuse un type inconnu plutôt que de l'enregistrer vide."""
        if value and Fonction.nomenclature_type_poste(value) is None:
            raise serializers.ValidationError(
                _("Type de poste inconnu : %(valeur)s.") % {'valeur': value}
            )
        return value


class PosteFonctionSerializer(serializers.ModelSerializer):
    """Fonction portée par un poste (lecture)."""
    # Forme affichée, inclusive pour une fonction du socle (#973).
    fonction_libelle = serializers.CharField(source='id_fonction.libelle_affiche', read_only=True)
    finance_par_defaut = serializers.BooleanField(
        source='id_fonction.finance_par_defaut', read_only=True
    )
    type_poste = serializers.CharField(source='id_fonction.type_poste', read_only=True)

    class Meta:
        model = PosteFonction
        fields = [
            'id_poste_fonction', 'id_fonction', 'fonction_libelle',
            'finance_par_defaut', 'type_poste', 'pourcentage',
        ]
        read_only_fields = ['id_poste_fonction']


class PosteFonctionWriteSerializer(serializers.Serializer):
    """Fonction portée par un poste (écriture imbriquée)."""
    id_fonction = serializers.IntegerField()
    pourcentage = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True
    )


class PosteSerializer(serializers.ModelSerializer):
    """Poste d'un plan de gestion (lecture). Aucun nominatif (RGPD)."""
    fonctions = PosteFonctionSerializer(many=True, read_only=True)
    organisme_nom = serializers.CharField(source='id_organisme.nom_organisme', read_only=True)
    organisme_affichage = serializers.CharField(read_only=True)
    # Nom d'affichage : nom local s'il est saisi, sinon dérivé des fonctions (#632).
    libelle = serializers.CharField(read_only=True)
    libelle_fonctions = serializers.CharField(read_only=True)
    finance_par_defaut = serializers.SerializerMethodField()

    class Meta:
        model = Poste
        fields = [
            'id_poste', 'id_pg', 'libelle', 'libelle_fonctions',
            'nom_local', 'commentaire',
            'id_organisme', 'organisme_nom', 'organisme_libre', 'organisme_affichage',
            'nombre', 'etp', 'cout_jour', 'fonctions', 'finance_par_defaut',
            'date_ajout', 'date_maj',
        ]
        read_only_fields = [
            'id_poste', 'libelle', 'libelle_fonctions', 'organisme_affichage',
            'date_ajout', 'date_maj',
        ]

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_finance_par_defaut(self, obj):
        return obj.is_finance_par_defaut()


class PosteWriteSerializer(SansValeurParDefautEnMiseAJourMixin, serializers.ModelSerializer):
    """Poste d'un plan de gestion (écriture, fonctions imbriquées)."""
    fonctions = PosteFonctionWriteSerializer(many=True, required=False, default=[])

    class Meta:
        model = Poste
        fields = [
            'id_poste', 'id_pg', 'id_organisme', 'organisme_libre',
            'nom_local', 'commentaire',
            'nombre', 'etp', 'cout_jour', 'fonctions',
        ]
        read_only_fields = ['id_poste']
        extra_kwargs = {'id_organisme': {'required': False, 'allow_null': True}}

    def validate_fonctions(self, value):
        """
        Un poste se décrit de deux façons, pas d'un mélange des deux :

        - toutes les quotités vides → poste combiné (« garde animateur ») :
          chaque fonction s'applique à l'ensemble du temps ;
        - toutes renseignées → répartition explicite, dont la somme fait 100 %.
        """
        if not value:
            raise serializers.ValidationError(
                _("Un poste doit porter au moins une fonction.")
            )
        renseignees = [f for f in value if f.get('pourcentage') is not None]
        if not renseignees:
            return value
        if len(renseignees) != len(value):
            raise serializers.ValidationError(
                _("Renseignez la quotité de toutes les fonctions, ou d'aucune "
                  "(poste cumulant les fonctions sur tout son temps).")
            )
        total = sum(f['pourcentage'] for f in renseignees)
        if total != 100:
            raise serializers.ValidationError(
                _("La somme des quotités doit faire 100 %% (actuellement %(total)s %%).")
                % {'total': total}
            )
        return value

    def to_representation(self, instance):
        return PosteSerializer(instance, context=self.context).data

    def _set_fonctions(self, poste, fonctions_data):
        PosteFonction.objects.filter(id_poste=poste).delete()
        PosteFonction.objects.bulk_create([
            PosteFonction(
                id_poste=poste,
                id_fonction_id=f['id_fonction'],
                pourcentage=f.get('pourcentage'),
            )
            for f in fonctions_data
        ])

    @transaction.atomic
    def create(self, validated_data):
        fonctions_data = validated_data.pop('fonctions', [])
        poste = Poste.objects.create(**validated_data)
        self._set_fonctions(poste, fonctions_data)
        return poste

    @transaction.atomic
    def update(self, instance, validated_data):
        fonctions_data = validated_data.pop('fonctions', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if fonctions_data is not None:
            self._set_fonctions(instance, fonctions_data)
        return instance


_CHAMPS_ORGANISME = (
    'budget_fonctionnement', 'budget_investissement', 'cout_salarial', 'cout_salarial_invest',
    'cout_stage', 'cout_prestataire', 'autre_cout', 'cout_prestataire_invest',
    'autre_cout_invest', 'etp',
)


def _valeurs_organisme(org):
    """Valeurs prévues d'un organisme pour une année ; un champ absent vaut vide."""
    valeurs = {champ: org.get(champ) for champ in _CHAMPS_ORGANISME}
    valeurs['autre_cout_commentaire'] = org.get('autre_cout_commentaire', '') or ''
    valeurs['autre_cout_invest_commentaire'] = org.get('autre_cout_invest_commentaire', '') or ''
    return valeurs


def _valeurs_rh(rh):
    """Jours et catégorie d'une ligne de temps prévue (bulk_create contourne save(), #597)."""
    categorie, finance = CategorieDepense.resolve(rh.get('categorie_depense'), rh.get('finance'))
    return {'jours': rh.get('jours'), 'categorie_depense': categorie, 'finance': finance}


def _assigner_champs(obj, donnees, exclus=()):
    """Pose chaque champ reçu ; un champ absent reprend sa valeur par défaut.

    Même résultat que la recréation de la ligne, sans en changer l'identité.
    """
    for champ in obj._meta.concrete_fields:
        if champ.primary_key or champ.name in exclus:
            continue
        if champ.name in donnees:
            setattr(obj, champ.name, donnees[champ.name])
        elif champ.has_default() or champ.null:
            setattr(obj, champ.attname, champ.get_default())


def _porte_un_suivi(annee_obj):
    """Une année porte un suivi dès qu'une réalisation y est enregistrée."""
    try:
        return annee_obj.realisation is not None
    except Exception:
        return False


def _pk(valeur):
    return getattr(valeur, 'pk', valeur)


def verifier_postes_du_plan(operation, lignes, champ='operation_annees'):
    """Chaque poste cité par une ligne de temps est un poste du plan de l'action.

    Un identifiant de poste d'un autre plan (séquence de l'instance) était
    accepté : la fiche révélait alors le libellé, l'organisme et le coût jour
    du poste de l'autre plan, et son plan ne pouvait plus le supprimer.
    """
    ids = {_pk(l.get('id_poste')) for l in lignes or [] if l.get('id_poste') not in (None, '')}
    if not ids:
        return
    plan = operation.get_plan_de_gestion() if operation is not None else None
    if plan is None or Poste.objects.filter(pk__in=ids, id_pg=plan).count() != len(ids):
        raise serializers.ValidationError({champ: [_(
            "Ce poste n'appartient pas à ce plan de gestion.")]})


class OperationAnneeRHSerializer(serializers.ModelSerializer):
    """Ligne RH prévisionnelle d'une année d'opération (lecture)."""
    poste_libelle = serializers.CharField(source='id_poste.libelle', read_only=True)
    organisme_nom = serializers.CharField(
        source='id_organisme.nom_organisme', read_only=True
    )
    # Organisme du poste : affiché sous le libellé du poste en déclinaison.
    poste_organisme_nom = serializers.CharField(
        source='id_poste.id_organisme.nom_organisme', read_only=True
    )
    # #600 — coût jour et organisme du poste, pour le calcul du coût salarial
    # (jours × coût jour) attribué à l'organisme, notamment dans la fiche action.
    poste_cout_jour = serializers.SerializerMethodField()
    poste_id_organisme = serializers.SerializerMethodField()
    categorie_depense_display = serializers.CharField(
        source='get_categorie_depense_display', read_only=True
    )

    class Meta:
        model = OperationAnneeRH
        fields = [
            'id_operation_annee_rh',
            'id_poste', 'poste_libelle', 'poste_organisme_nom',
            'poste_cout_jour', 'poste_id_organisme',
            'id_organisme', 'organisme_nom',
            'jours', 'finance', 'categorie_depense', 'categorie_depense_display',
        ]
        read_only_fields = ['id_operation_annee_rh']

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True))
    def get_poste_cout_jour(self, obj):
        return obj.id_poste.cout_jour if obj.id_poste_id else None

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_poste_id_organisme(self, obj):
        return obj.id_poste.id_organisme_id if obj.id_poste_id else None


class OperationAnneeRHWriteSerializer(serializers.Serializer):
    """Ligne RH prévisionnelle (écriture imbriquée dans operation_annees)."""
    id_poste = serializers.IntegerField(required=False, allow_null=True)
    id_organisme = serializers.IntegerField(required=False, allow_null=True)
    jours = serializers.DecimalField(
        max_digits=8, decimal_places=2, required=False, allow_null=True
    )
    finance = serializers.BooleanField(required=False, default=True)
    categorie_depense = serializers.ChoiceField(
        choices=CategorieDepense.CHOICES, required=False, allow_blank=True, default=''
    )


class RealisationOperationAnneeRHSerializer(serializers.ModelSerializer):
    """Ligne RH réalisée d'une année d'opération (lecture + écriture imbriquée)."""
    poste_libelle = serializers.CharField(source='id_poste.libelle', read_only=True)
    organisme_nom = serializers.CharField(
        source='id_organisme.nom_organisme', read_only=True
    )
    poste_organisme_nom = serializers.CharField(
        source='id_poste.id_organisme.nom_organisme', read_only=True
    )
    # #616 — coût jour et organisme du poste, miroir de la ligne prévisionnelle :
    # sans eux, les vues de synthèse ne peuvent pas valoriser le temps RÉALISÉ
    # (jours × coût jour) et affichaient un budget réalisé à 0 €.
    poste_cout_jour = serializers.SerializerMethodField()
    poste_id_organisme = serializers.SerializerMethodField()
    categorie_depense_display = serializers.CharField(
        source='get_categorie_depense_display', read_only=True
    )

    class Meta:
        model = RealisationOperationAnneeRH
        fields = [
            'id_realisation_operation_annee_rh',
            # Lien vers la ligne prévisionnelle réalisée : permet au suivi de
            # ré-attribuer le temps (« c'est en fait ce poste-là qui l'a
            # fait ») sans que le prévu et le réel se retrouvent dissociés.
            'id_operation_annee_rh',
            'id_poste', 'poste_libelle', 'poste_organisme_nom',
            'poste_cout_jour', 'poste_id_organisme',
            'id_organisme', 'organisme_nom',
            'jours', 'finance', 'categorie_depense', 'categorie_depense_display',
        ]
        read_only_fields = ['id_realisation_operation_annee_rh', 'categorie_depense_display']

    @extend_schema_field(serializers.DecimalField(max_digits=10, decimal_places=2, allow_null=True))
    def get_poste_cout_jour(self, obj):
        return obj.id_poste.cout_jour if obj.id_poste_id else None

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_poste_id_organisme(self, obj):
        return obj.id_poste.id_organisme_id if obj.id_poste_id else None


class GeoJSONGeometryField(serializers.Field):
    """
    Champ DRF pour les `GeometryField` exposés et acceptés en GeoJSON.
    Sérialise la géométrie en GeoJSON (dict) ; accepte en entrée soit un
    dict GeoJSON, soit une string GeoJSON / WKT.
    """

    def to_representation(self, value):
        if not value:
            return None
        import json as _json
        try:
            return _json.loads(value.geojson)
        except (AttributeError, ValueError, TypeError):
            return None

    def to_internal_value(self, data):
        if data is None:
            return None
        import json as _json
        from django.contrib.gis.geos import GEOSGeometry
        from apps.users.geo_utils import GeometryError, verifier_wgs84
        try:
            data_str = data if isinstance(data, str) else _json.dumps(data)
            geom = GEOSGeometry(data_str)
        except Exception as e:
            raise serializers.ValidationError(f"GeoJSON invalide: {e}")
        # #687 — emprise importée par la même carte que la géométrie d'un site.
        try:
            return verifier_wgs84(geom)
        except GeometryError as e:
            raise serializers.ValidationError(str(e))


class RealisationFinanceurSerializer(serializers.ModelSerializer):
    """#790 — montant réalisé d'un financeur sur l'année."""
    nom = serializers.CharField(source='id_financeur.nom', read_only=True)
    categorie_affichage = serializers.CharField(
        source='id_financeur.categorie_affichage', read_only=True)

    class Meta:
        model = RealisationFinanceur
        fields = ['id_financeur', 'nom', 'categorie_affichage', 'montant']


class RealisationOperationAnneeSerializer(serializers.ModelSerializer):
    """Réalisation annuelle d'une opération (1-1 avec OperationAnnee)."""
    niveau_realisation_label = serializers.CharField(
        source='id_niveau_realisation.label', read_only=True
    )
    niveau_realisation_mnemonique = serializers.CharField(
        source='id_niveau_realisation.mnemonique', read_only=True
    )
    # Emprise réalisée exposée et acceptée en GeoJSON (cohérent avec
    # `OperationSerializer.geom_geojson`). Lecture + écriture.
    geom_realisee = GeoJSONGeometryField(required=False, allow_null=True)
    # #560 — lignes RH réalisées (écriture imbriquée, remplacement complet)
    rh_lignes = RealisationOperationAnneeRHSerializer(many=True, required=False)
    # #790 — montants réalisés par financeur (remplacement complet).
    financeurs = RealisationFinanceurSerializer(many=True, required=False)

    class Meta:
        model = RealisationOperationAnnee
        fields = [
            'id_realisation_operation_annee',
            'id_operation_annee',
            'id_niveau_realisation', 'niveau_realisation_label', 'niveau_realisation_mnemonique',
            'periodicite_realisee', 'periodicite_mensuelle_realisee',
            'commentaires', 'geom_realisee',
            'budget_realise',
            'budget_fonctionnement_realise', 'budget_investissement_realise',
            'etp_realise',
            # #624 — détail des coûts réalisés au niveau année (mode
            # « par type de budget + type de poste », sans organismes).
            'cout_stage_realise',
            # #722 — coût salarial réalisé saisi (coût salarial non calculé).
            'cout_salarial_realise', 'cout_salarial_invest_realise',
            'cout_prestataire_realise', 'autre_cout_realise', 'autre_cout_commentaire_realise',
            'cout_prestataire_invest_realise', 'autre_cout_invest_realise',
            'autre_cout_invest_commentaire_realise',
            'operateurs_realises', 'financeurs_realises',
            'rh_lignes', 'financeurs',
            'date_ajout', 'date_maj', 'id_utilisateur_maj',
        ]
        read_only_fields = [
            'id_realisation_operation_annee', 'date_ajout', 'date_maj', 'id_utilisateur_maj',
        ]

    # #609 — mnémoniques des niveaux « réalisé » qui impliquent une périodicité
    # réalisée cochée. « Non réalisé » (ou vide) → périodicité décochée.
    _PERIODICITE_NIVEAUX = {'TERMINE', 'PARTIEL'}

    def validate(self, attrs):
        """
        #609 — La périodicité réalisée est DÉRIVÉE du niveau de réalisation :
        « réalisé » ou « partiellement réalisé » ⇒ cochée, « non réalisé » ⇒
        décochée. Le client ne saisit plus la case (supprimée de l'UI).
        """
        if 'id_niveau_realisation' in attrs:
            niveau = attrs.get('id_niveau_realisation')
            mnem = getattr(niveau, 'mnemonique', None)
            attrs['periodicite_realisee'] = mnem in self._PERIODICITE_NIVEAUX
        # #760 — réalisé décliné par poste : chaque temps saisi vise un poste.
        rh = attrs.get('rh_lignes')
        if rh and self.instance is not None:
            operation = self.instance.id_operation_annee.id_operation
            if operation.get_declinaison_par_poste_realise() and any(
                l.get('jours') is not None and l.get('id_poste') is None for l in rh
            ):
                raise serializers.ValidationError({'rh_lignes': [_(
                    "Le temps réalisé est décliné par type de poste : indiquez le "
                    "poste de chaque ligne de temps de travail."
                )]})
        return attrs

    def _set_rh_lignes(self, instance, rh_data):
        operation = instance.id_operation_annee.id_operation
        verifier_postes_du_plan(operation, rh_data, champ='rh_lignes')
        for rh in rh_data:
            prevue = rh.get('id_operation_annee_rh')
            if prevue is not None and prevue.id_operation_annee.id_operation_id != operation.pk:
                raise serializers.ValidationError({'rh_lignes': [_(
                    "Cette ligne de temps prévue n'appartient pas à cette action.")]})
        RealisationOperationAnneeRH.objects.filter(
            id_realisation_operation_annee=instance
        ).delete()
        RealisationOperationAnneeRH.objects.bulk_create([
            RealisationOperationAnneeRH(
                id_realisation_operation_annee=instance,
                id_operation_annee_rh=rh.get('id_operation_annee_rh'),
                id_poste=rh.get('id_poste'),
                id_organisme=rh.get('id_organisme'),
                jours=rh.get('jours'),
                # bulk_create contourne save() : on réconcilie ici (#597).
                **dict(zip(
                    ('categorie_depense', 'finance'),
                    CategorieDepense.resolve(rh.get('categorie_depense'), rh.get('finance')),
                )),
            )
            for rh in rh_data
        ])

    @transaction.atomic
    def create(self, validated_data):
        rh_data = validated_data.pop('rh_lignes', None)
        fin_data = validated_data.pop('financeurs', None)
        instance = super().create(validated_data)
        if rh_data is not None:
            self._set_rh_lignes(instance, rh_data)
            self._fusionner_temps_total(instance)
        if fin_data is not None:
            self._set_financeurs(instance, fin_data)
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        rh_data = validated_data.pop('rh_lignes', None)
        fin_data = validated_data.pop('financeurs', None)
        instance = super().update(instance, validated_data)
        if rh_data is not None:
            self._set_rh_lignes(instance, rh_data)
            self._fusionner_temps_total(instance)
        if fin_data is not None:
            self._set_financeurs(instance, fin_data)
        return instance

    def validate_financeurs(self, value):
        """#790 — financeurs du plan de l'action uniquement, une ligne chacun."""
        if self.instance is None:
            return value
        plan = self.instance.id_operation_annee.id_operation.get_plan_de_gestion()
        vus = set()
        for ligne in value:
            f = ligne['id_financeur']
            if plan is not None and f.id_pg_id != plan.pk:
                raise serializers.ValidationError(_(
                    "Ce financeur n'appartient pas à ce plan de gestion."))
            if f.pk in vus:
                raise serializers.ValidationError(_("Un financeur ne figure qu'une fois par année."))
            vus.add(f.pk)
        return value

    @staticmethod
    def _set_financeurs(instance, fin_data):
        # Contrôlé ici aussi : `validate_financeurs` ne voit pas le plan à la
        # création (pas encore d'instance), où un financeur d'un autre plan passait.
        plan = instance.id_operation_annee.id_operation.get_plan_de_gestion()
        for ligne in fin_data:
            if plan is None or ligne['id_financeur'].id_pg_id != plan.pk:
                raise serializers.ValidationError({'financeurs': [_(
                    "Ce financeur n'appartient pas à ce plan de gestion.")]})
        RealisationFinanceur.objects.filter(id_realisation_operation_annee=instance).delete()
        RealisationFinanceur.objects.bulk_create([
            RealisationFinanceur(id_realisation_operation_annee=instance,
                                 id_financeur=l['id_financeur'], montant=l.get('montant'))
            for l in fin_data
        ])

    @staticmethod
    def _fusionner_temps_total(instance):
        """#759 — aucune ventilation : un seul temps total réalisé par année."""
        annee = instance.id_operation_annee
        if est_temps_total_unique(annee.id_operation):
            fusionner_annee(annee)


class SuiviReglagesSerializer(serializers.Serializer):
    """#741 — réglages du tableau budgétaire du suivi d'une action."""
    id_operation = serializers.IntegerField(read_only=True)
    declinaison_par_type_cout_realise = serializers.BooleanField(required=False)
    cout_salarial_auto_realise = serializers.BooleanField(required=False)
    declinaison_verrouillee = serializers.BooleanField(read_only=True)
    # #760 — temps réalisé par poste ; verrouillé (coché) si la programmation l'est.
    declinaison_par_poste_realise = serializers.BooleanField(required=False)
    declinaison_poste_verrouillee = serializers.BooleanField(read_only=True)


class SuiviDefaultsSerializer(serializers.Serializer):
    """#761 — réglages du suivi proposés par défaut (1er suivi du plan)."""
    plan_id = serializers.IntegerField()
    source_operation_id = serializers.IntegerField(allow_null=True)
    declinaison_par_type_cout_realise = serializers.BooleanField(allow_null=True)
    declinaison_par_poste_realise = serializers.BooleanField(allow_null=True)


class VentilationDefaultsSerializer(serializers.Serializer):
    """#641 / #930 — paramétrage de programmation proposé à une nouvelle action."""
    plan_id = serializers.IntegerField()
    source_operation_id = serializers.IntegerField(allow_null=True)
    source_operation_libelle = serializers.CharField(allow_null=True)
    source_plan_parent = serializers.BooleanField(
        help_text="Repris de la version précédente du plan (le plan n'a pas encore d'action).")
    ventilation_mode = serializers.CharField()
    declinaison_par_type_cout = serializers.BooleanField()
    declinaison_par_poste = serializers.BooleanField()
    cout_salarial_auto = serializers.BooleanField()
    programmation_globale = serializers.BooleanField(
        help_text="Programmation « Globale sur la période » plutôt que « Par année » (#735).")


class OperationAnneeOrganismeSerializer(serializers.ModelSerializer):
    """Serializer pour la ventilation budget/travail par organisme."""
    organisme_nom = serializers.CharField(source='id_organisme.nom_organisme', read_only=True)
    realisation = RealisationOperationAnneeOrganismeSerializer(read_only=True)

    class Meta:
        model = OperationAnneeOrganisme
        fields = [
            'id_operation_annee_organisme',
            'id_organisme', 'organisme_nom',
            'budget_fonctionnement', 'budget_investissement',
            'cout_salarial', 'cout_salarial_invest',
            'cout_stage', 'cout_prestataire', 'autre_cout', 'autre_cout_commentaire',
            'cout_prestataire_invest', 'autre_cout_invest', 'autre_cout_invest_commentaire',
            'etp',
            'realisation',
        ]
        read_only_fields = ['id_operation_annee_organisme']


class OperationAnneeSerializer(serializers.ModelSerializer):
    """Serializer pour la programmation annuelle d'une opération."""
    organismes = OperationAnneeOrganismeSerializer(many=True, read_only=True)
    realisation = RealisationOperationAnneeSerializer(read_only=True)
    rh_lignes = OperationAnneeRHSerializer(many=True, read_only=True)

    class Meta:
        model = OperationAnnee
        fields = [
            'id_operation_annee', 'annee', 'periodicite',
            'budget', 'etp', 'budget_fonctionnement', 'budget_investissement',
            # #624 — détail des coûts au niveau année (mode « par type de
            # budget + type de poste », sans organismes).
            'cout_salarial', 'cout_salarial_invest',
            'cout_stage', 'cout_prestataire', 'autre_cout', 'autre_cout_commentaire',
            'cout_prestataire_invest', 'autre_cout_invest', 'autre_cout_invest_commentaire',
            'periodicite_mensuelle', 'geom', 'organismes',
            'rh_lignes',
            'realisation',
        ]
        read_only_fields = ['id_operation_annee']


class FinanceurSerializer(serializers.ModelSerializer):
    """#790 — Financeur d'un plan (nom + catégorie de la liste ou libre)."""
    categorie_label = serializers.CharField(source='id_categorie.label', read_only=True)
    categorie_affichage = serializers.CharField(read_only=True)
    nb_actions = serializers.SerializerMethodField()

    class Meta:
        model = Financeur
        fields = [
            'id_financeur', 'id_pg', 'nom', 'id_categorie', 'categorie_label',
            'categorie_libre', 'categorie_affichage', 'nb_actions',
        ]
        read_only_fields = ['id_financeur']
        extra_kwargs = {'id_categorie': {'required': False, 'allow_null': True}}

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_actions(self, obj):
        return obj.financements.count()

    def validate(self, attrs):
        plan = attrs.get('id_pg', getattr(self.instance, 'id_pg', None))
        nom = (attrs.get('nom', getattr(self.instance, 'nom', '')) or '').strip()
        cat = attrs.get('id_categorie', getattr(self.instance, 'id_categorie', None))
        libre = '' if cat else (attrs.get(
            'categorie_libre', getattr(self.instance, 'categorie_libre', '')) or '').strip()
        if not nom:
            raise serializers.ValidationError({'nom': _("Le nom du financeur est obligatoire.")})
        attrs['nom'], attrs['categorie_libre'] = nom, libre
        doublon = Financeur.objects.filter(
            id_pg=plan, nom__iexact=nom, id_categorie=cat, categorie_libre__iexact=libre)
        if self.instance is not None:
            doublon = doublon.exclude(pk=self.instance.pk)
        if doublon.exists():
            raise serializers.ValidationError({'nom': _(
                "Ce plan a déjà un financeur de ce nom dans cette catégorie.")})
        return attrs

    @transaction.atomic
    def update(self, instance, validated_data):
        instance = super().update(instance, validated_data)
        # Les lignes des actions recopient le financeur (exports, exploration).
        instance.financements.update(libelle=instance.nom, id_categorie=instance.id_categorie)
        return instance


class FinanceOperationSerializer(serializers.ModelSerializer):
    """Source de financement d'une action : un financeur du plan et son
    montant prévu global, facultatif (#790). ``libelle`` / ``id_categorie``
    seuls (ancien format, import) rattachent au financeur du même nom et de la
    même catégorie, créé au besoin."""
    categorie_label = serializers.CharField(source='id_categorie.label', read_only=True)
    categorie_affichage = serializers.CharField(
        source='id_financeur.categorie_affichage', read_only=True)
    categorie_libre = serializers.CharField(required=False, allow_blank=True, write_only=True)
    financeur_categorie_libre = serializers.CharField(
        source='id_financeur.categorie_libre', read_only=True, default='')
    libelle = serializers.CharField(required=False, allow_blank=True, max_length=255)
    id_financeur = serializers.PrimaryKeyRelatedField(
        queryset=Financeur.objects.all(), required=False, allow_null=True)

    class Meta:
        model = FinanceOperation
        fields = [
            'id_finance_operation', 'id_financeur', 'libelle',
            'id_categorie', 'categorie_label', 'categorie_libre', 'financeur_categorie_libre',
            'categorie_affichage', 'montant',
        ]
        read_only_fields = ['id_finance_operation']

    def validate(self, attrs):
        if not attrs.get('id_financeur') and not (attrs.get('libelle') or '').strip():
            raise serializers.ValidationError(_("Choisissez un financeur ou saisissez son nom."))
        return attrs


class ProtocoleSerializer(serializers.ModelSerializer):
    """Serializer pour un protocole."""

    class Meta:
        model = Protocole
        fields = [
            'id_protocole',
            'protocole_dans_campanule', 'protocole_campanule_nom',
            'cd_protocole_campanule', 'nb_etp_cycle',
            'nom_protocole', 'mode_validation',
            'respect_protocole', 'justification_non_respect', 'differences_protocole',
            'description_protocole', 'objectif_protocole', 'periode_echantillonnage',
            'periode_suivi', 'documentation_disponible', 'url_documentation',
            'date_ajout', 'date_maj',
        ]
        read_only_fields = ['id_protocole', 'date_ajout', 'date_maj']


def pop_protocoles_data(data):
    """
    Extrait la liste de protocoles d'un payload de suivi (#252).

    Accepte `protocoles` (canonique, liste) et `protocole` (singulier, déprécié —
    conservé pour les clients qui n'envoient qu'un protocole). Retourne None quand
    aucune des deux clés n'est fournie, ce qui signifie « ne touche pas à la liste ».
    """
    protocoles_data = data.pop('protocoles', None)
    protocole_data = data.pop('protocole', None)

    if protocoles_data is not None:
        return protocoles_data
    if protocole_data is not None:
        return [protocole_data] if protocole_data else []
    return None


def sync_suivi_protocoles(suivi, protocoles_data, user):
    """
    Réécrit la liste des protocoles d'un suivi (#252).

    Sémantique « copy-on-write » : la liste reçue fait foi. Les protocoles sont
    recréés pour ce suivi, puis les lignes devenues orphelines (plus référencées
    par aucun suivi) sont supprimées. Deux suivis peuvent donc pointer le même
    protocole, mais éditer l'un ne modifie jamais l'autre — cf. « chaque protocole
    reste rattaché individuellement (pas de fusion conceptuelle) ».
    """
    if protocoles_data is None:
        return

    anciens = list(suivi.protocoles.all())
    nouveaux = [
        Protocole.objects.create(id_utilisateur_ajout=user, **data)
        for data in protocoles_data
    ]
    suivi.protocoles.set(nouveaux)

    # Purge des protocoles devenus orphelins (évite les lignes mortes dans
    # general.t_protocoles, qui s'accumulaient déjà avec l'ancienne FK).
    for ancien in anciens:
        if not ancien.suivis.exists():
            ancien.delete()


class SuiviLabelsMixin(serializers.Serializer):
    """Libellés lisibles des nomenclatures d'un suivi (#571, #715).

    Les champs bruts stockent le mnémonique (OBJ_PHYSICO_CHIMIQUES, ESPECES,
    AN…) : la fiche action ET la fiche du module Inventaires affichent le
    libellé, résolu ici une seule fois pour les deux.
    """
    objectif_principal_label = serializers.SerializerMethodField()
    objectif_secondaire_label = serializers.SerializerMethodField()
    cibles_principales_label = serializers.SerializerMethodField()
    cible_secondaire_label = serializers.SerializerMethodField()
    type_indicateur_label = serializers.SerializerMethodField()
    frequence_unite_label = serializers.SerializerMethodField()
    bancarisation_label = serializers.SerializerMethodField()
    outil_saisie_label = serializers.SerializerMethodField()

    def _resolve_nomenclature_label(self, mnemonique, type_mnemonique):
        if not mnemonique:
            return None
        from apps.core.models import Nomenclature
        # iexact : d'anciennes unités de fréquence sont stockées en minuscules.
        nom = Nomenclature.objects.filter(
            mnemonique__iexact=mnemonique,
            id_type__mnemonique=type_mnemonique
        ).first()
        return nom.label if nom else mnemonique

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_bancarisation_label(self, obj):
        return self._resolve_nomenclature_label(obj.outil_bancarisation, 'BANCARISATION_STOCKAGE')

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_outil_saisie_label(self, obj):
        return self._resolve_nomenclature_label(obj.outil_saisie, 'OUTIL_SAISIE')

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_objectif_principal_label(self, obj):
        return self._resolve_nomenclature_label(obj.objectif_principal, 'OBJECTIF_SUIVI')

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_objectif_secondaire_label(self, obj):
        return self._resolve_nomenclature_label(obj.objectif_secondaire, 'OBJECTIF_SUIVI')

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_cibles_principales_label(self, obj):
        return self._resolve_nomenclature_label(obj.cibles_principales, 'CIBLE_SUIVI')

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_cible_secondaire_label(self, obj):
        return self._resolve_nomenclature_label(obj.cible_secondaire, 'CIBLE_SUIVI')

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_type_indicateur_label(self, obj):
        return self._resolve_nomenclature_label(obj.type_indicateur, 'TYPE_INDICATEUR')

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_frequence_unite_label(self, obj):
        return self._resolve_nomenclature_label(obj.frequence_unite, 'FREQUENCE_EMBOITEMENT')


class SuiviInventaireSerializer(SuiviLabelsMixin, serializers.ModelSerializer):
    """Serializer pour un suivi/inventaire (lecture)."""
    protocoles = ProtocoleSerializer(many=True, read_only=True)
    protocole = serializers.SerializerMethodField()

    class Meta:
        model = SuiviInventaire
        fields = [
            'id_suivi_inventaire',
            'intitule', 'actif',
            # #715 — type d'action du suivi (CS…), pour le retrouver ensuite
            # dans « Suivi existant ? » des autres actions.
            'id_type_action',
            # Détails
            'objectif_principal', 'objectif_principal_label',
            'objectif_secondaire', 'objectif_secondaire_label',
            'cibles_principales', 'cibles_principales_label',
            'cible_secondaire', 'cible_secondaire_label',
            'taxon_taxref', 'habitat_ref', 'habitats',
            'date_lancement_suivi',
            # Protocoles (#252 — `protocole` = premier de la liste, déprécié)
            'protocoles', 'protocole',
            # Bancarisation
            'outil_bancarisation', 'bancarisation_label',
            'outil_saisie', 'outil_saisie_label',
            'transmission_donnee',
            # Audit
            'date_ajout', 'date_maj',
        ]
        read_only_fields = ['id_suivi_inventaire', 'date_ajout', 'date_maj']

    @extend_schema_field(ProtocoleSerializer(allow_null=True))
    def get_protocole(self, obj):
        """Premier protocole, pour les clients antérieurs à #252."""
        premier = obj.protocoles.first()
        return ProtocoleSerializer(premier).data if premier else None


class SuiviInventaireWriteSerializer(serializers.ModelSerializer):
    """Serializer pour un suivi/inventaire (écriture, accepte protocoles nested)."""
    protocoles = ProtocoleSerializer(many=True, required=False)
    protocole = ProtocoleSerializer(required=False, allow_null=True)

    class Meta:
        model = SuiviInventaire
        fields = [
            'id_suivi_inventaire',
            'intitule', 'actif',
            'id_type_action',
            # Détails
            'objectif_principal', 'objectif_secondaire',
            'cibles_principales', 'cible_secondaire',
            'taxon_taxref', 'habitat_ref', 'habitats',
            'date_lancement_suivi',
            # Protocoles (nested writable) — `protocole` singulier déprécié (#252)
            'protocoles', 'protocole',
            # Bancarisation
            'outil_bancarisation', 'outil_saisie', 'transmission_donnee',
        ]
        read_only_fields = ['id_suivi_inventaire']


# =============================================================================
# Serializer détaillé
# =============================================================================

def _operation_enjeu_slug(obj):
    """Slug du premier enjeu atteint via les métriques de l'action.

    Chemins possibles : Indicateur → NE → OLT → Enjeu, ou
    Indicateur → RA → OO → Pression (M2M) → FI → Enjeu.
    Sert à ramener l'utilisateur à la position de l'action dans l'architecture
    du plan depuis la fiche action (#531).

    #552 — le facteur d'influence est partagé entre plusieurs enjeux (M2M via
    CorFacteurEnjeu) et ne porte plus de FK `id_enjeu` : on retient le premier
    enjeu lié, cohérent avec la sémantique « premier enjeu trouvé ».
    """
    for met in obj.metriques.all():
        if not met.id_indicateur_id:
            continue
        indicateur = met.id_indicateur
        # Chemin NE (onglet OLT)
        try:
            ne = indicateur.id_ne
            if ne and ne.id_olt and ne.id_olt.id_enjeu:
                return ne.id_olt.id_enjeu.slug
        except AttributeError:
            pass
        # Chemin RA (onglet Opérations)
        try:
            ra = indicateur.id_resultat_attendu
            if ra and ra.id_oo:
                pression = ra.id_oo.pressions.select_related(
                    'id_facteur_influence').first()
                if pression and pression.id_facteur_influence:
                    enjeu = pression.id_facteur_influence.enjeux.first()
                    if enjeu:
                        return enjeu.slug
        except AttributeError:
            pass
    return None


class MetriqueLieeSerializer(serializers.Serializer):
    """
    Schéma documentaire de `metriques` sur une opération : métrique rattachée,
    son indicateur et sa grille de lecture (clés de `_response_metrique_grid`).
    """
    id_metrique = serializers.IntegerField()
    nom_metrique = serializers.CharField()
    indicateur_id = serializers.IntegerField(allow_null=True)
    indicateur_nom = serializers.CharField(allow_null=True)
    indicateur_type = serializers.CharField(
        allow_null=True,
        help_text="ETAT, PRESSION ou REPONSE : type saisi, sinon déduit de la place de l'indicateur")
    etat_reference = serializers.CharField(required=False)
    type_metrique_id = serializers.IntegerField(required=False, allow_null=True)
    type_metrique_label = serializers.CharField(required=False, allow_null=True)
    format_metrique_id = serializers.IntegerField(allow_null=True)
    format_metrique_mnemonique = serializers.CharField(allow_null=True)
    type_metrique_mnemonique = serializers.CharField(allow_null=True)
    unite = serializers.CharField()
    ponderation = serializers.FloatField(allow_null=True)
    sens_variation = serializers.CharField(allow_null=True)
    has_borne_score1 = serializers.BooleanField()
    has_borne_score5 = serializers.BooleanField()
    inactive_levels = serializers.ListField(child=serializers.IntegerField())
    bloc_intitule = serializers.CharField()
    group_open = serializers.BooleanField(allow_null=True)


def _annee_globale_data(operation, context):
    """#735 — ligne de programmation globale sérialisée, ou None (action annuelle)."""
    if not operation.programmation_globale:
        return None
    globale = operation.annee_globale
    return OperationAnneeSerializer(globale, context=context).data if globale else None


class TypeActionComplementaireSerializer(serializers.Serializer):
    """#792 — un type d'action complémentaire d'une action."""
    id_nomenclature = serializers.IntegerField()
    code = serializers.CharField()
    label = serializers.CharField()
    actif = serializers.BooleanField()


def types_complementaires_json(op) -> list[dict]:
    """#792 — types complémentaires d'une action (lecture)."""
    if not op.pk:
        return []
    return [{
        'id_nomenclature': t.pk, 'code': t.cd_nomenclature or t.mnemonique or '',
        'label': t.label or '', 'actif': bool(t.actif),
    } for t in op.complementaires()]


class OperationSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour une Opération."""
    priorite_label = serializers.CharField(source='id_priorite.label', read_only=True)
    type_action_label = serializers.SerializerMethodField()
    categorie_action_reserve_label = serializers.SerializerMethodField()
    categorie_action_reserve_code = serializers.SerializerMethodField()
    code_prefix = serializers.CharField(read_only=True)
    code_affichage = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)
    metriques = serializers.SerializerMethodField()
    metrique_ids = serializers.SerializerMethodField()
    site_ids = serializers.SerializerMethodField()
    nb_sites = serializers.SerializerMethodField()
    # #531 — slug de l'enjeu parent, pour naviguer vers la position de l'action
    # dans l'architecture du plan depuis la fiche action.
    enjeu_slug = serializers.SerializerMethodField()
    operation_annees = OperationAnneeSerializer(many=True, read_only=True)
    # #735 — budget / temps de travail d'une action programmée globalement.
    operation_annee_globale = serializers.SerializerMethodField()
    # #741 — réglages effectifs du tableau budgétaire du SUIVI.
    declinaison_par_type_cout_realise = serializers.BooleanField(
        source='get_declinaison_par_type_cout_realise', read_only=True)
    cout_salarial_auto_realise = serializers.BooleanField(
        source='get_cout_salarial_auto_realise', read_only=True)
    declinaison_par_poste_realise = serializers.BooleanField(
        source='get_declinaison_par_poste_realise', read_only=True)
    # #751 — type d'action à actualiser après un passage de référentiel.
    type_action_a_actualiser = serializers.SerializerMethodField()
    # #792 — types d'action complémentaires, dans l'ordre de saisie.
    types_action_complementaires = serializers.SerializerMethodField()
    # #761 — sinon, le suivi propose les réglages du 1er suivi du plan.
    reglages_suivi_definis = serializers.BooleanField(read_only=True)
    finances = FinanceOperationSerializer(many=True, read_only=True)
    # #790 — bilan des coûts par financeur (fiche action), détail seulement.
    financeurs_bilan = serializers.SerializerMethodField()
    suivi_inventaire = SuiviInventaireSerializer(source='id_suivi', read_only=True)
    geom_geojson = serializers.SerializerMethodField()
    # #355/#379 — statut de réalisation global (sur la période)
    niveau_realisation_global_mnemonique = serializers.SerializerMethodField()
    niveau_realisation_global_label = serializers.SerializerMethodField()
    niveau_realisation_global_manuel = serializers.SerializerMethodField()
    niveau_realisation_global_commentaire = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_niveau_realisation_global_mnemonique(self, obj):
        return obj.get_niveau_realisation_global()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_niveau_realisation_global_label(self, obj):
        return obj.get_niveau_realisation_global_label()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_niveau_realisation_global_manuel(self, obj):
        return obj.is_niveau_realisation_global_manuel()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_niveau_realisation_global_commentaire(self, obj):
        return obj.get_niveau_realisation_global_commentaire()

    class Meta:
        model = Operation
        fields = [
            'id_operation', 'libelle', 'ordre', 'statut',
            'id_priorite', 'priorite_label',
            'id_type_action', 'type_action_label', 'type_action_a_actualiser',
            'types_action_complementaires',
            'id_categorie_action_reserve', 'categorie_action_reserve_label',
            'categorie_action_reserve_code',
            'code_prefix', 'code_affichage', 'numero_manuel',
            'id_referentiel_operations', 'code_operation',
            'description',
            'action_restauration',
            'annee_min', 'annee_max',
            # Suivi/inventaire
            'est_suivi_existant', 'id_suivi', 'suivi_inventaire',
            # Fréquence & acteurs
            'frequence_nombre', 'frequence_unite',
            'operateurs', 'partenaires', 'financeurs',
            'programmation_annuelle', 'programmation_mensuelle',
            'programmation_mensuelle_defaut',
            'ventilation_mode', 'declinaison_par_poste',
            # #600 (retour 08/2026) — réglages du tableau de programmation.
            'declinaison_par_type_cout', 'cout_salarial_auto',
            'programmation_globale', 'operation_annee_globale',
            'declinaison_par_type_cout_realise', 'cout_salarial_auto_realise',
            'declinaison_par_poste_realise', 'reglages_suivi_definis',
            'geom', 'geom_geojson', 'emprise_suit_sites',
            'id_indicateur',
            'metriques', 'metrique_ids',
            'site_ids', 'nb_sites', 'enjeu_slug',
            'operation_annees', 'finances', 'financeurs_bilan',
            'niveau_realisation_global_mnemonique',
            'niveau_realisation_global_label',
            'niveau_realisation_global_manuel',
            'niveau_realisation_global_commentaire',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_operation', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_financeurs_bilan(self, obj):
        view = self.context.get('view')
        if view is not None and getattr(view, 'action', None) != 'retrieve':
            return None
        from .financeurs import bilan_financeurs_json
        return bilan_financeurs_json(obj)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_enjeu_slug(self, obj):
        return _operation_enjeu_slug(obj)

    @extend_schema_field(OperationAnneeSerializer(allow_null=True))
    def get_operation_annee_globale(self, obj):
        return _annee_globale_data(obj, self.context)

    @extend_schema_field(geojson_geometry_schema(nullable=True))
    def get_geom_geojson(self, obj):
        """Emprise spatiale au format GeoJSON (consommable par Leaflet)."""
        if not obj.geom:
            return None
        import json
        try:
            return json.loads(obj.geom.geojson)
        except (AttributeError, ValueError, TypeError):
            return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_type_action_label(self, obj):
        if obj.id_type_action:
            return obj.id_type_action.label
        return None

    @extend_schema_field(TypeActionComplementaireSerializer(many=True))
    def get_types_action_complementaires(self, obj):
        return types_complementaires_json(obj)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_categorie_action_reserve_label(self, obj):
        if obj.id_categorie_action_reserve_id:
            return obj.id_categorie_action_reserve.label
        return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_categorie_action_reserve_code(self, obj):
        if obj.id_categorie_action_reserve_id:
            return obj.id_categorie_action_reserve.cd_nomenclature
        return None

    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_type_action_a_actualiser(self, obj):
        """Ancien type (conservé pendant la cohabitation, #776), équivalents
        proposés et note de la table de correspondance, tant que l'action attend
        un nouveau type (#751) ; sinon null."""
        from .models_referentiel import PassageReferentielObjet
        from .referentiel_actions import resume_attente

        ctx = self.context if self.context is not None else {}
        if '_ops_a_actualiser' not in ctx:
            ctx['_ops_a_actualiser'] = set(PassageReferentielObjet.objects.filter(
                statut=PassageReferentielObjet.STATUT_A_ACTUALISER,
                passage__statut='applique', passage__cible__courante=True,
                passage__cible__referentiel='TYPE_ACTION',
                operation__isnull=False,
            ).values_list('operation_id', flat=True))
        if obj.pk not in ctx['_ops_a_actualiser']:
            return None
        return resume_attente(obj)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_code_affichage(self, obj):
        cache = self.context.get('operation_codes') if self.context else None
        if cache is not None:
            return cache.get(obj.id_operation)
        return _compute_operation_code_affichage(obj)

    @extend_schema_field(MetriqueLieeSerializer(many=True))
    def get_metriques(self, obj):
        # Use prefetched data if available — avoids extra query
        result = []
        for m in obj.metriques.all():
            ind_type = sorte_indicateur(m.id_indicateur) if m.id_indicateur_id else None
            data = {
                'id_metrique': m.id_metrique,
                'nom_metrique': m.nom_metrique,
                'indicateur_id': m.id_indicateur_id,
                'indicateur_nom': getattr(m.id_indicateur, 'nom_indicateur', None) if m.id_indicateur_id else None,
                # #347/réponse — sorte de l'indicateur (ETAT/PRESSION/REPONSE) pour
                # distinguer les indicateurs de réponse des métriques associées.
                # Sans type saisi, sa place la donne (`sorte_indicateur`) : sinon
                # un indicateur d'état créé à l'écran arrive sans sorte.
                'indicateur_type': ind_type,
                'etat_reference': m.etat_reference or '',
                'type_metrique_id': m.type_metrique_id,
                'type_metrique_label': getattr(m.type_metrique, 'label', None) if m.type_metrique_id else None,
            }
            # #452/#464/#465 — grille + format exposés pour TOUTES les métriques en
            # grille (indicateurs de réponse ET métriques d'état/pression associées) :
            # la saisie du résultat propose alors un select des options de la grille
            # (libellés TEXTE / valeurs CHIFFRE) au lieu d'un champ texte libre.
            data.update(_response_metrique_grid(m))
            result.append(data)
        return result

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_metrique_ids(self, obj):
        # #398 — n'expose QUE les métriques État/Pression « associées » à l'action.
        # Les métriques d'indicateurs de réponse appartiennent à leur indicateur de
        # réponse et sont gérées à part : elles ne doivent pas transiter par cette
        # liste, qui pilote la (re)synchronisation des liens op↔métrique au save.
        return [
            m.id_metrique for m in obj.metriques.all()
            if getattr(getattr(m.id_indicateur, 'type_indicateur', None), 'mnemonique', None) != 'REPONSE'
        ]

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_site_ids(self, obj):
        return [s.id_site for s in obj.sites.all()]

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_sites(self, obj):
        return len(obj.sites.all()) if hasattr(obj, '_prefetched_objects_cache') and 'sites' in obj._prefetched_objects_cache else obj.sites.count()


# =============================================================================
# Serializer léger (pour listes et imbrication dans IndicateurSerializer)
# =============================================================================

class OperationListSerializer(serializers.ModelSerializer):
    """Serializer léger pour la liste des Opérations."""
    priorite_label = serializers.CharField(source='id_priorite.label', read_only=True)
    type_action_label = serializers.SerializerMethodField()
    categorie_action_reserve_label = serializers.SerializerMethodField()
    categorie_action_reserve_code = serializers.SerializerMethodField()
    code_prefix = serializers.CharField(read_only=True)
    code_affichage = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)
    metriques = serializers.SerializerMethodField()
    metrique_ids = serializers.SerializerMethodField()
    nb_sites = serializers.SerializerMethodField()
    nb_operation_annees = serializers.SerializerMethodField()
    nb_finances = serializers.SerializerMethodField()
    enjeu_slug = serializers.SerializerMethodField()
    oo_id = serializers.SerializerMethodField()
    # #355 — Niveau de réalisation GLOBAL (sur la période) : surcharge si présente,
    # sinon calcul automatique sur les années programmées.
    niveau_realisation_global_mnemonique = serializers.SerializerMethodField()
    niveau_realisation_global_label = serializers.SerializerMethodField()
    niveau_realisation_global_manuel = serializers.SerializerMethodField()

    class Meta:
        model = Operation
        fields = [
            'id_operation', 'libelle', 'ordre', 'statut',
            'id_priorite', 'priorite_label',
            'id_type_action', 'type_action_label',
            'id_categorie_action_reserve', 'categorie_action_reserve_label',
            'categorie_action_reserve_code',
            'code_prefix', 'code_affichage', 'numero_manuel',
            'id_referentiel_operations', 'code_operation',
            'description',
            'annee_min', 'annee_max',
            # Suivi/inventaire
            'est_suivi_existant', 'id_suivi',
            # Fréquence & acteurs
            'frequence_nombre', 'frequence_unite',
            'operateurs', 'partenaires', 'financeurs',
            'programmation_annuelle', 'programmation_mensuelle',
            'programmation_mensuelle_defaut',
            'id_indicateur',
            'metriques', 'metrique_ids',
            'nb_sites',
            'nb_operation_annees', 'nb_finances',
            'enjeu_slug', 'oo_id',
            'niveau_realisation_global_mnemonique',
            'niveau_realisation_global_label',
            'niveau_realisation_global_manuel',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_operation', 'date_ajout', 'date_maj']

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_niveau_realisation_global_mnemonique(self, obj):
        return obj.get_niveau_realisation_global()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_niveau_realisation_global_label(self, obj):
        return obj.get_niveau_realisation_global_label()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_niveau_realisation_global_manuel(self, obj):
        return obj.is_niveau_realisation_global_manuel()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_type_action_label(self, obj):
        if obj.id_type_action:
            return obj.id_type_action.label
        return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_categorie_action_reserve_label(self, obj):
        if obj.id_categorie_action_reserve_id:
            return obj.id_categorie_action_reserve.label
        return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_categorie_action_reserve_code(self, obj):
        if obj.id_categorie_action_reserve_id:
            return obj.id_categorie_action_reserve.cd_nomenclature
        return None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_code_affichage(self, obj):
        cache = self.context.get('operation_codes') if self.context else None
        if cache is not None:
            return cache.get(obj.id_operation)
        return _compute_operation_code_affichage(obj)

    @extend_schema_field(MetriqueLieeSerializer(many=True))
    def get_metriques(self, obj):
        result = []
        for m in obj.metriques.all():
            ind_type = sorte_indicateur(m.id_indicateur) if m.id_indicateur_id else None
            data = {
                'id_metrique': m.id_metrique,
                'nom_metrique': m.nom_metrique,
                'indicateur_id': m.id_indicateur_id,
                'indicateur_nom': getattr(m.id_indicateur, 'nom_indicateur', None) if m.id_indicateur_id else None,
                'indicateur_type': ind_type,
            }
            # #452/#464/#465 — grille + format exposés pour TOUTES les métriques en
            # grille (indicateurs de réponse ET métriques d'état/pression associées) :
            # la saisie du résultat propose alors un select des options de la grille
            # (libellés TEXTE / valeurs CHIFFRE) au lieu d'un champ texte libre.
            data.update(_response_metrique_grid(m))
            result.append(data)
        return result

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_metrique_ids(self, obj):
        # #398 — n'expose QUE les métriques État/Pression « associées » à l'action.
        # Les métriques d'indicateurs de réponse appartiennent à leur indicateur de
        # réponse et sont gérées à part : elles ne doivent pas transiter par cette
        # liste, qui pilote la (re)synchronisation des liens op↔métrique au save.
        return [
            m.id_metrique for m in obj.metriques.all()
            if getattr(getattr(m.id_indicateur, 'type_indicateur', None), 'mnemonique', None) != 'REPONSE'
        ]

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_sites(self, obj):
        return len(obj.sites.all()) if hasattr(obj, '_prefetched_objects_cache') and 'sites' in obj._prefetched_objects_cache else obj.sites.count()

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_operation_annees(self, obj):
        return len(obj.operation_annees.all()) if hasattr(obj, '_prefetched_objects_cache') and 'operation_annees' in obj._prefetched_objects_cache else obj.operation_annees.count()

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_finances(self, obj):
        return len(obj.finances.all()) if hasattr(obj, '_prefetched_objects_cache') and 'finances' in obj._prefetched_objects_cache else obj.finances.count()

    def _get_enjeu_via_ne(self, indicateur):
        """Traverse NE path: Indicateur → NE → OLT → Enjeu."""
        try:
            ne = indicateur.id_ne
            if ne and ne.id_olt and ne.id_olt.id_enjeu:
                return ne.id_olt.id_enjeu
        except AttributeError:
            pass
        return None

    def _get_enjeu_and_oo_via_ra(self, indicateur):
        """Traverse RA path: Indicateur → RA → OO → Pressions (M2M) → FI → Enjeu.

        #552 — le facteur d'influence est désormais partagé entre plusieurs
        enjeux (M2M via CorFacteurEnjeu) et ne porte plus de FK `id_enjeu`.
        On retient le premier enjeu lié, cohérent avec la sémantique
        « premier enjeu trouvé » de `get_enjeu_slug`.
        """
        try:
            ra = indicateur.id_resultat_attendu
            if ra and ra.id_oo:
                pression = ra.id_oo.pressions.select_related('id_facteur_influence').first()
                if pression and pression.id_facteur_influence:
                    enjeu = pression.id_facteur_influence.enjeux.first()
                    if enjeu:
                        return enjeu, ra.id_oo.id_oo
        except AttributeError:
            pass
        return None, None

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_enjeu_slug(self, obj):
        """Retourne le slug du premier enjeu trouvé via les métriques."""
        for met in obj.metriques.all():
            if not met.id_indicateur_id:
                continue
            indicateur = met.id_indicateur
            enjeu = self._get_enjeu_via_ne(indicateur)
            if enjeu:
                return enjeu.slug
            enjeu, _ = self._get_enjeu_and_oo_via_ra(indicateur)
            if enjeu:
                return enjeu.slug
        return None

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_oo_id(self, obj):
        """Retourne l'id du premier OO trouvé via les métriques."""
        for met in obj.metriques.all():
            if not met.id_indicateur_id:
                continue
            indicateur = met.id_indicateur
            _, oo_id = self._get_enjeu_and_oo_via_ra(indicateur)
            if oo_id:
                return oo_id
        return None


class OperationNestedSerializer(OperationListSerializer):
    """Serializer pour les opérations imbriquées dans les métriques.

    Étend OperationListSerializer avec operation_annees et finances
    pour afficher les données de programmation dans la vue détail,
    sans les champs coûteux (enjeu_slug, oo_id) du serializer complet.

    #263 — `enjeu_slug` et `oo_id` étaient effectivement listés dans
    Meta.fields hérités → ils déclenchaient un N+1 massif (traversée
    métrique → indicateur → NE/RA → OLT/OO → enjeu/pression) à chaque
    opération nichée. On les exclut explicitement.
    """
    operation_annees = OperationAnneeSerializer(many=True, read_only=True)
    operation_annee_globale = serializers.SerializerMethodField()
    declinaison_par_type_cout_realise = serializers.BooleanField(
        source='get_declinaison_par_type_cout_realise', read_only=True)
    cout_salarial_auto_realise = serializers.BooleanField(
        source='get_cout_salarial_auto_realise', read_only=True)
    declinaison_par_poste_realise = serializers.BooleanField(
        source='get_declinaison_par_poste_realise', read_only=True)
    # #761 — sinon, le suivi propose les réglages du 1er suivi du plan.
    reglages_suivi_definis = serializers.BooleanField(read_only=True)
    finances = FinanceOperationSerializer(many=True, read_only=True)

    @extend_schema_field(OperationAnneeSerializer(allow_null=True))
    def get_operation_annee_globale(self, obj):
        return _annee_globale_data(obj, self.context)

    class Meta(OperationListSerializer.Meta):
        fields = [
            f for f in OperationListSerializer.Meta.fields
            if f not in ('nb_operation_annees', 'nb_finances', 'enjeu_slug', 'oo_id')
        ] + ['operation_annees', 'finances', 'ventilation_mode',
             'declinaison_par_poste',
             'declinaison_par_type_cout', 'cout_salarial_auto',
             'programmation_globale', 'operation_annee_globale',
             'declinaison_par_type_cout_realise', 'cout_salarial_auto_realise',
             'declinaison_par_poste_realise', 'reglages_suivi_definis']


# =============================================================================
# Serializer de création/modification
# =============================================================================

class OperationAnneeOrganismeWriteSerializer(serializers.Serializer):
    """Write serializer for organisme budget data within an operation year."""
    id_organisme = serializers.IntegerField()
    budget_fonctionnement = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    budget_investissement = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    # #600 — coûts additionnels par organisme/année.
    cout_salarial = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    cout_salarial_invest = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    cout_stage = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    cout_prestataire = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    autre_cout = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    autre_cout_commentaire = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    # #602 — détail investissement (mode « par organisme + type budget + type poste »).
    cout_prestataire_invest = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    autre_cout_invest = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    autre_cout_invest_commentaire = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    etp = serializers.DecimalField(max_digits=8, decimal_places=2, required=False, allow_null=True)


class OperationAnneeWriteSerializer(serializers.Serializer):
    """Write serializer for operation year with nested organismes."""
    annee = serializers.IntegerField()
    periodicite = serializers.BooleanField(default=False)
    budget = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    etp = serializers.DecimalField(max_digits=8, decimal_places=2, required=False, allow_null=True)
    budget_fonctionnement = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    budget_investissement = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    # #624 — détail des coûts au niveau année (mode « par type de budget +
    # type de poste » : même décomposition que la ventilation maximale, sans
    # déclinaison par organisme).
    cout_salarial = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    cout_salarial_invest = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    cout_stage = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    cout_prestataire = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    autre_cout = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    autre_cout_commentaire = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    cout_prestataire_invest = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    autre_cout_invest = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    autre_cout_invest_commentaire = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')
    periodicite_mensuelle = serializers.JSONField(default=dict, required=False)
    geom = serializers.JSONField(required=False, allow_null=True, default=None)
    organismes = OperationAnneeOrganismeWriteSerializer(many=True, required=False, default=[])
    rh_lignes = OperationAnneeRHWriteSerializer(many=True, required=False, default=[])


class OperationAnneeGlobaleWriteSerializer(OperationAnneeWriteSerializer):
    """#735 — budget / temps de travail sur toute la période : ni année ni périodicité."""
    annee = None
    periodicite = None
    periodicite_mensuelle = None
    geom = None


# #930 — champs dont l'enregistrement fait d'une action la référence du
# paramétrage proposé aux nouvelles actions du plan (`ventilation-defaults`).
CHAMPS_PROGRAMMATION = frozenset({
    'ventilation_mode', 'declinaison_par_type_cout', 'declinaison_par_poste', 'cout_salarial_auto',
    'operation_annees', 'operation_annee_globale', 'programmation_globale',
})


class OperationCreateSerializer(SansValeurParDefautEnMiseAJourMixin, serializers.ModelSerializer):
    """Serializer pour la création/modification d'une Opération."""
    site_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        default=[]
    )
    metrique_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        default=[]
    )
    operation_annees = OperationAnneeWriteSerializer(many=True, required=False, default=[])
    operation_annee_globale = OperationAnneeGlobaleWriteSerializer(
        required=False, allow_null=True, write_only=True,
    )
    finances = FinanceOperationSerializer(many=True, required=False, default=[])
    suivi_inventaire = SuiviInventaireWriteSerializer(required=False, allow_null=True, write_only=True)
    # Emprise spatiale acceptée en GeoJSON (cohérent avec `geom_realisee` de la
    # réalisation et `geom_geojson` du serializer de lecture).
    geom_geojson = GeoJSONGeometryField(source='geom', required=False, allow_null=True)
    # #751 — type affiché à l'ouverture d'une action à actualiser : si un autre
    # référent l'a choisi entre-temps, l'enregistrement est refusé au lieu
    # d'écraser son choix.
    id_type_action_attendu = serializers.IntegerField(
        required=False, allow_null=True, write_only=True)
    # #792 — types d'action complémentaires (identifiants, dans l'ordre).
    types_action_complementaires_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, write_only=True)

    class Meta:
        model = Operation
        fields = [
            'id_operation', 'libelle', 'ordre', 'statut',
            'id_priorite', 'id_type_action',
            'id_categorie_action_reserve',
            'id_indicateur',
            'id_referentiel_operations', 'code_operation', 'numero_manuel',
            'description',
            'action_restauration',
            'annee_min', 'annee_max',
            # Suivi/inventaire
            'est_suivi_existant', 'id_suivi', 'suivi_inventaire',
            # Fréquence & acteurs
            'frequence_nombre', 'frequence_unite',
            'operateurs', 'partenaires', 'financeurs',
            'programmation_annuelle', 'programmation_mensuelle',
            'programmation_mensuelle_defaut',
            'ventilation_mode', 'declinaison_par_poste',
            # #600 (retour 08/2026) — réglages du tableau de programmation.
            'declinaison_par_type_cout', 'cout_salarial_auto',
            'programmation_globale', 'operation_annee_globale',
            'geom_geojson', 'emprise_suit_sites',
            'metrique_ids', 'site_ids',
            'operation_annees', 'finances',
            'id_type_action_attendu', 'types_action_complementaires_ids',
        ]
        read_only_fields = ['id_operation']
        extra_kwargs = {
            'id_suivi': {'required': False, 'allow_null': True},
            'id_categorie_action_reserve': {'required': False, 'allow_null': True},
            # #367 — rattachement direct à un indicateur (optionnel)
            'id_indicateur': {'required': False, 'allow_null': True},
        }

    def validate_id_suivi(self, value):
        """Un suivi existant ne se relie que s'il est visible (périmètre de
        ``SuiviInventaireViewSet``) et, s'il appartient à un plan, modifiable :
        relier le suivi autonome d'un autre organisme permettait ensuite de le
        renommer depuis sa propre action."""
        if value is None or (self.instance is not None and self.instance.id_suivi_id == value.pk):
            return value
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated:
            return value
        from django.db.models import Q
        from .access import scope_by_plan, user_can_write_plan
        extra = Q(id_utilisateur_ajout=user)
        if user.is_admin_organisme() and user.id_organisme_id:
            extra |= Q(id_utilisateur_ajout__id_organisme=user.id_organisme)
        visible = scope_by_plan(SuiviInventaire.objects.filter(pk=value.pk), user, 'id_pg', extra=extra).exists()
        if not visible or (value.id_pg_id and not user_can_write_plan(user, value.id_pg)):
            raise serializers.ValidationError(_("Ce suivi n'est pas accessible."))
        return value

    def to_representation(self, instance):
        """Use the read serializer for the response."""
        return OperationSerializer(instance, context=self.context).data

    def validate_types_action_complementaires_ids(self, value):
        """#792 — types du référentiel des types d'action, sans doublon."""
        from apps.core.models import Nomenclature
        from .referentiel_actions import TYPE_ACTION
        ids = list(dict.fromkeys(value or []))
        types = {n.pk: n for n in Nomenclature.objects.filter(
            pk__in=ids, id_type__mnemonique=TYPE_ACTION)}
        inconnus = [i for i in ids if i not in types]
        if inconnus:
            raise serializers.ValidationError(
                _("Type d'action inconnu : {ids}.").format(ids=", ".join(map(str, inconnus))))
        return [types[i] for i in ids]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        # #792 (Q2 → c) — le libellé est obligatoire dès que l'action a
        # plusieurs types : sans lui, elle prendrait le nom de son seul type
        # principal.
        instance = self.instance
        principal = attrs.get('id_type_action', getattr(instance, 'id_type_action', None))
        if 'types_action_complementaires_ids' in attrs:
            compl = [t for t in attrs['types_action_complementaires_ids']
                     if principal is None or t.pk != principal.pk]
            attrs['types_action_complementaires_ids'] = compl
        else:
            compl = instance.complementaires() if instance is not None else []
            if principal is not None:
                compl = [t for t in compl if t.pk != principal.pk]
        libelle = attrs.get('libelle', getattr(instance, 'libelle', '') or '')
        if compl and not (libelle or '').strip():
            raise serializers.ValidationError({'libelle': [_(
                "Le libellé est obligatoire pour une action qui a plusieurs types d'action.")]})
        attrs['_types_complementaires'] = compl
        return attrs

    @staticmethod
    def _type_de_suivi(type_action, complementaires):
        """#792 (Q3 → a) — type CS qui fait porter un suivi à l'action : le
        principal s'il est CS, sinon le premier complémentaire CS."""
        from .referentiel_actions import est_cs
        for t in [type_action, *complementaires]:
            if est_cs(t):
                return t
        return None

    @classmethod
    def _accepte_un_suivi(cls, type_action, complementaires=()):
        """Seules les actions CS (Connaissance et Suivi, GestRef) portent un
        suivi — un seul de leurs types CS suffit (#792).

        Une action sans type (import, saisie ancienne) garde le comportement
        antérieur : le type est obligatoire dans le formulaire depuis #588.
        """
        if type_action is None and not complementaires:
            return True
        return cls._type_de_suivi(type_action, complementaires) is not None

    @staticmethod
    def _enregistrer_complementaires(operation, types):
        """#792 — remplace les types complémentaires de l'action."""
        from .models_operations import CorOperationTypeAction
        CorOperationTypeAction.objects.filter(id_operation=operation).delete()
        CorOperationTypeAction.objects.bulk_create([
            CorOperationTypeAction(id_operation=operation, id_type_action=t, ordre=i)
            for i, t in enumerate(types)])

    def _save_annee_globale(self, operation, globale_data):
        """#735 — remplace la ligne globale ; aucune pour une action annuelle."""
        donnees = [globale_data] if operation.programmation_globale and globale_data else []
        self._maj_operation_annees(operation, donnees, globale=True)

    def _create_operation_annees(self, operation, annees_data):
        """Create OperationAnnee objects with nested organismes."""
        if not annees_data:
            return
        for annee_data in annees_data:
            organismes_data = annee_data.pop('organismes', [])
            rh_lignes_data = annee_data.pop('rh_lignes', [])
            annee_obj = OperationAnnee.objects.create(id_operation=operation, **annee_data)
            if organismes_data:
                OperationAnneeOrganisme.objects.bulk_create([
                    OperationAnneeOrganisme(
                        id_operation_annee=annee_obj,
                        id_organisme_id=org['id_organisme'],
                        **_valeurs_organisme(org),
                    )
                    for org in organismes_data
                ])
            # #560 — lignes RH prévisionnelles (poste/organisme × jours × financé)
            if rh_lignes_data:
                verifier_postes_du_plan(operation, rh_lignes_data)
                OperationAnneeRH.objects.bulk_create([
                    OperationAnneeRH(
                        id_operation_annee=annee_obj,
                        id_poste_id=rh.get('id_poste'),
                        id_organisme_id=rh.get('id_organisme'),
                        **_valeurs_rh(rh),
                    )
                    for rh in rh_lignes_data
                ])

    def _maj_operation_annees(self, operation, annees_data, globale=False):
        """Met à jour la programmation **en place**, année par année.

        Supprimer puis recréer les années effaçait en cascade tout le suivi
        saisi (réalisations, budgets et jours réalisés, financeurs réalisés,
        emprise, commentaires) : enregistrer la fiche d'une action sans rien
        changer suffisait à le perdre. Les lignes restent donc les mêmes ; seule
        la programmation change. Une année (ou un organisme) qui porte un suivi
        ne peut pas disparaître de la programmation : refus explicite.
        """
        existantes = OperationAnnee.tous.filter(
            id_operation=operation, annee__isnull=globale,
        ).select_related('realisation')
        par_annee = {a.annee: a for a in existantes}
        recues = []
        for annee_data in annees_data or []:
            annee_data = dict(annee_data)
            organismes_data = annee_data.pop('organismes', [])
            rh_lignes_data = annee_data.pop('rh_lignes', [])
            annee = None if globale else annee_data.get('annee')
            recues.append(annee)
            annee_obj = par_annee.get(annee)
            if annee_obj is None:
                annee_data['annee'] = annee
                self._create_operation_annees(operation, [{
                    **annee_data, 'organismes': organismes_data, 'rh_lignes': rh_lignes_data,
                }])
                continue
            _assigner_champs(annee_obj, annee_data, exclus={'id_operation', 'annee'})
            annee_obj.save()
            self._maj_organismes(annee_obj, organismes_data)
            self._maj_rh_lignes(annee_obj, rh_lignes_data)
        for annee, annee_obj in par_annee.items():
            if annee in recues:
                continue
            if _porte_un_suivi(annee_obj):
                raise serializers.ValidationError({'operation_annees': [_(
                    "L'année {annee} porte un suivi saisi : elle ne peut pas être retirée de "
                    "la programmation. Effacez d'abord son suivi."
                ).format(annee=annee if annee is not None else _("« Période »"))]})
            annee_obj.delete()

    @staticmethod
    def _maj_organismes(annee_obj, organismes_data):
        existants = {
            o.id_organisme_id: o
            for o in annee_obj.organismes.select_related('realisation')
        }
        recus = set()
        for org in organismes_data or []:
            id_org = org['id_organisme']
            recus.add(id_org)
            ligne = existants.get(id_org)
            if ligne is None:
                OperationAnneeOrganisme.objects.create(
                    id_operation_annee=annee_obj, id_organisme_id=id_org,
                    **_valeurs_organisme(org),
                )
                continue
            for champ, valeur in _valeurs_organisme(org).items():
                setattr(ligne, champ, valeur)
            ligne.save()
        for id_org, ligne in existants.items():
            if id_org in recus:
                continue
            if getattr(ligne, 'realisation', None) is not None:
                raise serializers.ValidationError({'operation_annees': [_(
                    "L'organisme « {nom} » a un suivi saisi en {annee} : il ne peut pas être "
                    "retiré de la programmation de cette année. Effacez d'abord son suivi."
                ).format(nom=ligne.id_organisme, annee=annee_obj.annee or _("« Période »"))]})
            ligne.delete()

    @staticmethod
    def _maj_rh_lignes(annee_obj, rh_lignes_data):
        """Lignes de temps prévues : mises à jour en place par (poste, organisme).

        Le temps réalisé garde ainsi son lien vers la ligne prévue qu'il réalise.
        """
        verifier_postes_du_plan(annee_obj.id_operation, rh_lignes_data)
        restantes = list(annee_obj.rh_lignes.all())
        for rh in rh_lignes_data or []:
            cle = (rh.get('id_poste'), rh.get('id_organisme'))
            ligne = next(
                (l for l in restantes if (l.id_poste_id, l.id_organisme_id) == cle), None)
            if ligne is None:
                OperationAnneeRH.objects.create(
                    id_operation_annee=annee_obj, id_poste_id=cle[0], id_organisme_id=cle[1],
                    **_valeurs_rh(rh),
                )
                continue
            restantes.remove(ligne)
            for champ, valeur in _valeurs_rh(rh).items():
                setattr(ligne, champ, valeur)
            ligne.save()
        for ligne in restantes:
            ligne.delete()

    def _create_finances(self, operation, finances_data):
        """Lignes de financement, rattachées aux financeurs du plan (#790)."""
        if not finances_data:
            return
        plan = operation.get_plan_de_gestion()
        lignes = []
        for finance in finances_data:
            financeur = finance.get('id_financeur')
            if financeur is not None and plan is not None and financeur.id_pg_id != plan.pk:
                raise serializers.ValidationError({'finances': [_(
                    "Ce financeur n'appartient pas à ce plan de gestion.")]})
            if financeur is None and plan is not None:
                financeur = Financeur.pour(
                    plan, finance.get('libelle'), finance.get('id_categorie'),
                    finance.get('categorie_libre', ''))
            lignes.append(FinanceOperation(
                id_operation=operation, id_financeur=financeur,
                libelle=financeur.nom if financeur else (finance.get('libelle') or '').strip(),
                id_categorie=financeur.id_categorie if financeur else finance.get('id_categorie'),
                montant=finance.get('montant'),
            ))
        FinanceOperation.objects.bulk_create(lignes)

    @transaction.atomic
    def create(self, validated_data):
        validated_data.pop('id_type_action_attendu', None)
        validated_data['date_maj_programmation'] = timezone.now()  # #930
        validated_data.pop('types_action_complementaires_ids', None)
        complementaires = validated_data.pop('_types_complementaires', [])
        site_ids = validated_data.pop('site_ids', [])
        metrique_ids = validated_data.pop('metrique_ids', [])
        annees_data = validated_data.pop('operation_annees', [])
        globale_data = validated_data.pop('operation_annee_globale', None)
        finances_data = validated_data.pop('finances', [])
        suivi_data = validated_data.pop('suivi_inventaire', None)

        # #735 — « aucune » / « par organisme » se saisissent en total tant que
        # le détail des coûts n'est pas demandé explicitement (le formulaire
        # envoie toujours la case ; un appel d'API sans elle garde le total).
        if 'declinaison_par_type_cout' not in validated_data and \
                validated_data.get('ventilation_mode', 'none') in ('none', 'by_org'):
            validated_data['declinaison_par_type_cout'] = False

        # #398 — garantir le rattachement à un indicateur : si aucun
        # `id_indicateur` n'est fourni mais des métriques le sont, on déduit
        # l'indicateur de la première métrique. Une action sans indicateur
        # n'apparaît sous aucun indicateur (orpheline).
        if not validated_data.get('id_indicateur') and metrique_ids:
            from .models_indicateurs import Metrique
            first_met = Metrique.objects.filter(id_metrique__in=metrique_ids).first()
            if first_met and first_met.id_indicateur_id:
                validated_data['id_indicateur'] = first_met.id_indicateur

        type_action = validated_data.get('id_type_action')
        if not self._accepte_un_suivi(type_action, complementaires):
            suivi_data = None
            validated_data['id_suivi'] = None
            validated_data['est_suivi_existant'] = False

        # Create SuiviInventaire if provided
        if suivi_data:
            user = validated_data.get('id_utilisateur_ajout')
            protocoles_data = pop_protocoles_data(suivi_data)
            # #715 — sans type, le suivi n'est plus proposé aux autres actions.
            # #792 — le suivi prend le type CS de l'action (principal ou complémentaire).
            if not suivi_data.get('id_type_action'):
                suivi_data['id_type_action'] = (
                    self._type_de_suivi(type_action, complementaires) or type_action)

            suivi = SuiviInventaire.objects.create(
                id_utilisateur_ajout=user,
                **suivi_data
            )
            sync_suivi_protocoles(suivi, protocoles_data, user)
            validated_data['id_suivi'] = suivi

        operation = Operation.objects.create(**validated_data)
        self._enregistrer_complementaires(operation, complementaires)

        # M2M sites
        if site_ids:
            from apps.users.models import Site
            sites = Site.objects.filter(id_site__in=site_ids)
            for site in sites:
                CorOperationSite.objects.create(
                    id_operation=operation,
                    id_site=site
                )

        # M2M metriques
        if metrique_ids:
            from .models_indicateurs import Metrique
            for met in Metrique.objects.filter(id_metrique__in=metrique_ids):
                CorOperationMetrique.objects.create(
                    id_operation=operation,
                    id_metrique=met
                )

        # Nested: operation_annees and finances
        self._create_operation_annees(operation, annees_data)
        self._save_annee_globale(operation, globale_data)
        # #759 — aucune ventilation : un seul temps de travail total par année.
        fusionner_temps_total(operation)
        self._create_finances(operation, finances_data)

        return operation

    @staticmethod
    def _verifier_type_attendu(instance, validated_data):
        """#751 — refuse d'écraser un type choisi par un autre référent."""
        if 'id_type_action_attendu' not in validated_data:
            return
        attendu = validated_data.pop('id_type_action_attendu')
        nouveau = validated_data.get('id_type_action', instance.id_type_action)
        nouveau_id = getattr(nouveau, 'pk', nouveau)
        if instance.id_type_action_id == attendu or instance.id_type_action_id == nouveau_id:
            return
        from .referentiel_actions import dernier_objet
        obj = dernier_objet(instance)
        qui = obj.actualise_par.get_full_name() if obj and obj.actualise_par else "un autre référent"
        raise serializers.ValidationError({'id_type_action': [
            f"Le type d'action vient d'être choisi par {qui} "
            f"(« {instance.id_type_action} ») : rechargez la fiche avant de le modifier."
        ]}, code='type_deja_modifie')

    @transaction.atomic
    def update(self, instance, validated_data):
        # #930 — seule une écriture qui porte la programmation en fait la
        # référence des nouvelles actions ; lier l'action à un indicateur non.
        if CHAMPS_PROGRAMMATION & validated_data.keys():
            validated_data['date_maj_programmation'] = timezone.now()
        site_ids = validated_data.pop('site_ids', None)
        metrique_ids = validated_data.pop('metrique_ids', None)
        annees_data = validated_data.pop('operation_annees', None)
        globale_data = validated_data.pop('operation_annee_globale', None)
        finances_data = validated_data.pop('finances', None)
        suivi_data = validated_data.pop('suivi_inventaire', None)
        complementaires_recus = 'types_action_complementaires_ids' in validated_data
        validated_data.pop('types_action_complementaires_ids', None)
        complementaires = validated_data.pop('_types_complementaires', [])

        self._verifier_type_attendu(instance, validated_data)
        type_avant = instance.id_type_action_id
        type_action = validated_data.get('id_type_action', instance.id_type_action)
        if not self._accepte_un_suivi(type_action, complementaires):
            # #715 — une action qui n'est plus CS se détache de son suivi (le
            # suivi reste, pour les autres actions et le module Inventaires).
            suivi_data = None
            validated_data['id_suivi'] = None
            validated_data['est_suivi_existant'] = False

        # #715 — « Suivi existant ? » Oui → Non : l'action quitte le suivi
        # qu'elle partageait et en crée un nouveau. Modifier le suivi rattaché
        # écraserait celui des autres actions.
        quitte_le_suivi_existant = (
            instance.est_suivi_existant
            and validated_data.get('est_suivi_existant') is False
        )

        # Handle nested suivi_inventaire
        if suivi_data is not None:
            user = validated_data.get('id_utilisateur_maj') or instance.id_utilisateur_ajout
            protocoles_data = pop_protocoles_data(suivi_data)
            if not suivi_data.get('id_type_action'):
                suivi_data['id_type_action'] = (
                    self._type_de_suivi(type_action, complementaires) or type_action)

            if instance.id_suivi and not quitte_le_suivi_existant:
                # Update existing SuiviInventaire
                for attr, value in suivi_data.items():
                    setattr(instance.id_suivi, attr, value)
                instance.id_suivi.id_utilisateur_maj = user
                instance.id_suivi.save()
                sync_suivi_protocoles(instance.id_suivi, protocoles_data, user)
            else:
                # Create new SuiviInventaire
                suivi = SuiviInventaire.objects.create(
                    id_utilisateur_ajout=user,
                    **suivi_data
                )
                sync_suivi_protocoles(suivi, protocoles_data, user)
                validated_data['id_suivi'] = suivi

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if complementaires_recus:
            self._enregistrer_complementaires(instance, complementaires)
        # #751 / #776 — type choisi (ou changement automatique corrigé).
        if instance.id_type_action_id != type_avant:
            from .referentiel_actions import noter_actualisation
            noter_actualisation(instance, validated_data.get('id_utilisateur_maj'))

        # Replace M2M sites
        if site_ids is not None:
            CorOperationSite.objects.filter(id_operation=instance).delete()
            from apps.users.models import Site
            sites = Site.objects.filter(id_site__in=site_ids)
            for site in sites:
                CorOperationSite.objects.create(
                    id_operation=instance,
                    id_site=site
                )

        # Replace M2M metriques — UNIQUEMENT les liens vers des métriques
        # État/Pression. Les liens vers les métriques d'indicateurs de réponse
        # sont gérés séparément (create-indicator / suppression de l'indicateur)
        # et ne doivent pas être réécrits ici (#398).
        if metrique_ids is not None:
            remplaces = CorOperationMetrique.objects.filter(
                id_operation=instance,
            ).exclude(
                id_metrique__id_indicateur__type_indicateur__mnemonique='REPONSE',
            )
            indicateurs_quittes = set(
                remplaces.exclude(id_metrique_id__in=metrique_ids)
                .values_list('id_metrique__id_indicateur_id', flat=True))
            remplaces.delete()
            from .models_indicateurs import Metrique
            for met in Metrique.objects.filter(id_metrique__in=metrique_ids):
                CorOperationMetrique.objects.get_or_create(
                    id_operation=instance,
                    id_metrique=met,
                )
            # #964 — le formulaire renvoie l'ancien indicateur direct : s'il
            # était celui d'une métrique retirée, l'action le quitte aussi.
            from .indicateur_direct import recaler_apres_retrait
            recaler_apres_retrait(instance, indicateurs_quittes)

        # Replace nested operation_annees (delete + recreate)
        if annees_data is not None:
            self._maj_operation_annees(instance, annees_data)
        # #735 — la ligne globale est réécrite quand elle est envoyée, et
        # supprimée dès que l'action redevient annuelle.
        if globale_data is not None or not instance.programmation_globale:
            self._save_annee_globale(instance, globale_data)
        # #759 — aucune ventilation : un seul temps de travail total par année.
        fusionner_temps_total(instance)

        # Replace nested finances (delete + recreate)
        if finances_data is not None:
            FinanceOperation.objects.filter(id_operation=instance).delete()
            self._create_finances(instance, finances_data)

        return instance
