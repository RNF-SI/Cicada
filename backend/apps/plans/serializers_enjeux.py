"""
Serializers pour l'API REST Enjeux, FCR et Responsabilités.
"""
from django.db import transaction

from apps.core.serializer_mixins import SansValeurParDefautEnMiseAJourMixin
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from drf_spectacular.types import OpenApiTypes
from django.contrib.gis.geos import GEOSGeometry
from django.db.models import Max, Q
from django.utils.translation import gettext_lazy as _

from .models_enjeux import (
    Enjeu, FacteurInfluence, Pression, Responsabilite,
    ObjectifLongTerme, NiveauExigence,
    ObjectifOperationnel, ResultatAttendu,
    CorEnjeuTaxon, CorEnjeuHabitat, CorEnjeuGeologie, CorEnjeuObjetGeologique,
    CorEnjeuFichier, CorFacteurEnjeu, pressions_du_facteur, enjeu_ids_de_la_pression,
    CorResponsabiliteTaxon, CorResponsabiliteHabitat, CorResponsabiliteGeologie,
    CorResponsabiliteEnjeu
)
from apps.core.models import Nomenclature, SiteConfiguration


def _prefetched_count(obj, attr):
    """#263 — Compte les objets liés sans déclencher de requête COUNT si le
    related manager a déjà été prefetché. Évite N+1 sur les `nb_*` exposés
    par les serializers imbriqués dans `by-plan`."""
    cache = getattr(obj, '_prefetched_objects_cache', None)
    if cache is not None and attr in cache:
        return len(cache[attr])
    return getattr(obj, attr).count()


def _prefetched_list(obj, attr):
    """#263 — Récupère la liste des objets liés depuis le cache prefetch
    si disponible, sinon depuis le manager. Sert à `pression_ids` etc."""
    cache = getattr(obj, '_prefetched_objects_cache', None)
    if cache is not None and attr in cache:
        return list(cache[attr])
    return list(getattr(obj, attr).all())


# =============================================================================
# Serializers pour les relations taxonomiques
# =============================================================================

class TaxonRefSerializer(serializers.Serializer):
    """Serializer pour les références taxonomiques."""
    cd_nom = serializers.IntegerField()
    nom_complet = serializers.CharField(max_length=500, required=False, allow_blank=True)
    nom_vern = serializers.CharField(max_length=255, required=False, allow_blank=True)


class HabitatRefSerializer(serializers.Serializer):
    """Serializer pour les références habitats.

    #368 — `cd_hab` est optionnel : un habitat « libre » (hors HabRef, ex.
    Outre-mer) n'a pas de code, seul `lb_hab_fr` est renseigné.
    """
    cd_hab = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)
    lb_hab_fr = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate(self, attrs):
        if not (attrs.get('cd_hab') or '').strip() and not (attrs.get('lb_hab_fr') or '').strip():
            raise serializers.ValidationError(
                _("Un habitat doit avoir un code HabRef ou un libellé saisi.")
            )
        return attrs


class GeologieRefSerializer(serializers.Serializer):
    """Serializer pour les références géologiques."""
    id_inpg = serializers.CharField(max_length=50)
    nom = serializers.CharField(max_length=255, required=False, allow_blank=True)


class CorEnjeuTaxonSerializer(serializers.ModelSerializer):
    """Serializer pour les relations Enjeu-Taxon."""

    class Meta:
        model = CorEnjeuTaxon
        fields = ['id', 'cd_nom', 'nom_complet', 'nom_vern']
        read_only_fields = ['id']


class CorEnjeuHabitatSerializer(serializers.ModelSerializer):
    """Serializer pour les relations Enjeu-Habitat."""

    class Meta:
        model = CorEnjeuHabitat
        fields = ['id', 'cd_hab', 'lb_hab_fr']
        read_only_fields = ['id']


class CorEnjeuGeologieSerializer(serializers.ModelSerializer):
    """Serializer pour les relations Enjeu-Géologie."""

    class Meta:
        model = CorEnjeuGeologie
        fields = ['id', 'id_inpg', 'nom']
        read_only_fields = ['id']


class ObjetGeologiqueRefSerializer(serializers.Serializer):
    """#237 — Payload d'un objet géologique sélectionné : référence la
    nomenclature TYPE_OBJET_GEOLOGIQUE (par id), + précision libre pour « Autre »."""
    id_objet_geologique = serializers.IntegerField()
    precision = serializers.CharField(max_length=255, required=False, allow_blank=True)


class CorEnjeuObjetGeologiqueSerializer(serializers.ModelSerializer):
    """#237 — Serializer (lecture) d'une relation Enjeu-Objet géologique.
    Expose la nomenclature (code + libellé dénormalisés pour l'affichage)."""
    code = serializers.CharField(source='id_objet_geologique.cd_nomenclature', read_only=True)
    libelle = serializers.CharField(source='id_objet_geologique.label', read_only=True)

    class Meta:
        model = CorEnjeuObjetGeologique
        fields = ['id', 'id_objet_geologique', 'code', 'libelle', 'precision']
        read_only_fields = ['id', 'code', 'libelle']


class CorEnjeuFichierSerializer(serializers.ModelSerializer):
    """#237 — Serializer pour les documents (numériques/papier) d'un enjeu."""

    fichier = serializers.FileField(write_only=True, required=False)
    file_size_human = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()

    class Meta:
        model = CorEnjeuFichier
        fields = [
            'id', 'uuid_public', 'id_enjeu', 'support', 'nom_fichier', 'fichier', 'url',
            'titre', 'description', 'taille_fichier', 'file_size_human',
            'extension', 'ordre_affichage', 'date_upload',
        ]
        read_only_fields = [
            'id', 'nom_fichier', 'taille_fichier', 'extension', 'date_upload',
        ]

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_file_size_human(self, obj):
        return obj.get_file_size_human()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_url(self, obj):
        if obj.chemin_fichier:
            return f"/media/enjeux/{obj.id_enjeu_id}/{obj.nom_fichier}"
        return None

    def validate(self, attrs):
        """Un document numérique exige un fichier (à la création) ;
        un document papier exige un titre/référence."""
        support = attrs.get('support') or (self.instance.support if self.instance else 'numerique')
        if support == 'papier':
            titre = attrs.get('titre') if 'titre' in attrs else (self.instance.titre if self.instance else '')
            if not (titre or '').strip():
                raise serializers.ValidationError(
                    {'titre': _("Une référence (titre) est requise pour un document papier.")}
                )
        elif self.instance is None and not attrs.get('fichier'):
            raise serializers.ValidationError(
                {'fichier': _("Un fichier est requis pour un document numérique.")}
            )
        return attrs

    def validate_fichier(self, value):
        """#745 — Taille maximale réglée par l'administrateur de l'instance."""
        return SiteConfiguration.verifier_taille_document(value)

    @transaction.atomic
    def create(self, validated_data):
        fichier = validated_data.pop('fichier', None)
        instance = super().create(validated_data)
        if fichier:
            instance.handle_file_upload(fichier)
        return instance


class CorResponsabiliteTaxonSerializer(serializers.ModelSerializer):
    """Serializer pour les relations Responsabilité-Taxon."""

    class Meta:
        model = CorResponsabiliteTaxon
        fields = ['id', 'cd_nom', 'nom_complet', 'nom_vern']
        read_only_fields = ['id']


class CorResponsabiliteHabitatSerializer(serializers.ModelSerializer):
    """Serializer pour les relations Responsabilité-Habitat."""

    class Meta:
        model = CorResponsabiliteHabitat
        fields = ['id', 'cd_hab', 'lb_hab_fr']
        read_only_fields = ['id']


class CorResponsabiliteGeologieSerializer(serializers.ModelSerializer):
    """Serializer pour les relations Responsabilité-Géologie."""

    class Meta:
        model = CorResponsabiliteGeologie
        fields = ['id', 'id_inpg', 'nom']
        read_only_fields = ['id']


# =============================================================================
# Serializers pour les Niveaux d'Exigence
# =============================================================================

class NiveauExigenceSerializer(serializers.ModelSerializer):
    """Serializer pour la lecture d'un Niveau d'Exigence."""
    from .serializers_indicateurs import IndicateurSerializer as _IndicateurSerializer

    # #585 — via la liaison partagée : un indicateur d'état lié à ce niveau doit
    # apparaître sous lui, pas seulement ceux dont il est porteur.
    indicateurs = _IndicateurSerializer(
        many=True, read_only=True, source='indicateurs_partages',
    )
    nb_indicateurs = serializers.SerializerMethodField()
    olt_ids = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = NiveauExigence
        fields = [
            'id_ne', 'id_olt', 'olt_ids',
            'libelle', 'description', 'ordre',
            'indicateurs', 'nb_indicateurs',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_ne', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_indicateurs(self, obj):
        return _prefetched_count(obj, 'indicateurs_partages')

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_olt_ids(self, obj):
        """#963 — objectifs à long terme sous lesquels ce NE apparaît (porteur
        inclus). Plus d'un identifiant = niveau d'exigence partagé (badge)."""
        ids = {olt.pk for olt in obj.objectifs_long_terme.all()}
        ids.add(obj.id_olt_id)
        return sorted(ids)


class NiveauExigenceCreateSerializer(serializers.ModelSerializer):
    """Serializer pour la création/modification d'un Niveau d'Exigence."""

    class Meta:
        model = NiveauExigence
        fields = [
            'id_ne', 'id_olt',
            'libelle', 'description', 'ordre'
        ]
        read_only_fields = ['id_ne']


# =============================================================================
# Serializers pour les Résultats Attendus (OO)
# =============================================================================

class ResultatAttenduSerializer(serializers.ModelSerializer):
    """Serializer pour la lecture d'un Résultat Attendu."""
    from .serializers_indicateurs import IndicateurSerializer as _IndicateurSerializer

    # #585 — via la liaison partagée : un indicateur de pression lié à ce
    # résultat attendu doit apparaître sous lui, pas seulement ceux dont il est
    # porteur.
    indicateurs = _IndicateurSerializer(
        many=True, read_only=True, source='indicateurs_partages',
    )
    nb_indicateurs = serializers.SerializerMethodField()
    oo_ids = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = ResultatAttendu
        fields = [
            'id_ra', 'id_oo', 'oo_ids',
            'libelle', 'description', 'ordre',
            'indicateurs', 'nb_indicateurs',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_ra', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_indicateurs(self, obj):
        return _prefetched_count(obj, 'indicateurs_partages')

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_oo_ids(self, obj):
        """#585 — objectifs sous lesquels ce RA apparaît (porteur inclus).

        Plus d'un identifiant = résultat attendu partagé ; c'est ce qui permet
        au front d'afficher le badge « lié à plusieurs objectifs ».
        """
        ids = {oo.pk for oo in obj.objectifs_operationnels.all()}
        ids.add(obj.id_oo_id)
        return sorted(ids)


class ResultatAttenduCreateSerializer(serializers.ModelSerializer):
    """Serializer pour la création/modification d'un Résultat Attendu."""

    class Meta:
        model = ResultatAttendu
        fields = [
            'id_ra', 'id_oo',
            'libelle', 'description', 'ordre'
        ]
        read_only_fields = ['id_ra']


# =============================================================================
# Serializers pour les Objectifs Opérationnels
# =============================================================================

class PressionLightSerializer(serializers.Serializer):
    """Serializer léger pour les pressions liées à un OO (M2M)."""
    id_pression = serializers.IntegerField()
    libelle = serializers.CharField()
    facteur_influence_libelle = serializers.SerializerMethodField()
    facteurs_influence_libelles = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_facteur_influence_libelle(self, obj):
        try:
            return obj.id_facteur_influence.libelle
        except AttributeError:
            return None

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_facteurs_influence_libelles(self, obj):
        """#932 — Facteur d'origine puis facteurs liés : le résumé d'un OO
        cite tous les facteurs de ses pressions, pas le seul facteur d'origine."""
        libelles = []
        origine = getattr(obj, 'id_facteur_influence', None)
        if origine is not None:
            libelles.append(origine.libelle)
        cor = getattr(obj, 'cor_facteurs', None)
        for lien in (cor.all() if cor is not None else []):
            if lien.id_facteur_influence_id != obj.id_facteur_influence_id:
                libelles.append(lien.id_facteur_influence.libelle)
        return libelles


def _oo_shared_enjeu_ids(obj):
    """#552 — IDs distincts des enjeux sous lesquels cet OO apparaît.

    Un OO est partagé quand il est rattaché (via ses pressions → facteur →
    enjeux) à plus d'un enjeu ; on ajoute aussi le rattachement direct FCR
    (``id_enjeu``). Utilisé pour le bandeau « élément lié » (partagé si > 1).
    """
    ids = set()
    for p in _prefetched_list(obj, 'pressions'):
        ids.update(enjeu_ids_de_la_pression(p))  # #932 — facteurs liés compris
    if getattr(obj, 'id_enjeu_id', None):
        ids.add(obj.id_enjeu_id)
    return sorted(ids)


def compute_oo_numeros_for_plan(plan_id):
    """Numéro d'affichage **plan-wide** de chaque OO du plan (#552).

    Même principe que le code des actions (``compute_operation_codes_for_plan``) :
    un seul numéro par OO, attribué à sa **première rencontre** dans l'ordre de
    lecture du plan — enjeux triés par ``ordre``, puis OO triés par leur ordre
    **propre à l'enjeu** (surcharge ``CorOoEnjeu``, sinon ordre global). Un OO
    partagé entre plusieurs enjeux a donc le même numéro partout, celui de son
    premier enjeu.

    ``numero_manuel`` réserve son indice pour tout le plan : l'OO garde ce
    numéro et l'auto-numérotation des autres le saute (#485/#526).

    Retour : dict {id_oo: numero}.
    """
    from .models import PlanGestion
    from .models_enjeux import Enjeu, ObjectifOperationnel, CorOoEnjeu

    if PlanGestion.objects.filter(pk=plan_id).first() is None:
        return {}

    enjeux = list(
        Enjeu.objects.filter(id_pg_id=plan_id).order_by('ordre', 'id_enjeu')
    )
    enjeu_ids = [e.pk for e in enjeux]

    # Ordre propre à l'enjeu : {(id_oo, id_enjeu): ordre}
    overrides = {
        (c.id_oo_id, c.id_enjeu_id): c.ordre
        for c in CorOoEnjeu.objects.filter(id_enjeu_id__in=enjeu_ids)
    }

    # OO du plan avec leurs enjeux (via pressions → facteur → enjeux, ou direct).
    oos = (
        ObjectifOperationnel.objects
        .filter(
            Q(pressions__id_facteur_influence__enjeux__id_pg=plan_id)
            | Q(id_enjeu__id_pg=plan_id)
        )
        .distinct()
        .prefetch_related('pressions__id_facteur_influence__enjeux',
                          'pressions__cor_facteurs__id_facteur_influence__enjeux')
    )

    # Regroupe les OO par enjeu.
    by_enjeu = {eid: [] for eid in enjeu_ids}
    for oo in oos:
        oo_enjeu_ids = set()
        for p in oo.pressions.all():
            oo_enjeu_ids.update(enjeu_ids_de_la_pression(p))  # #932
        if oo.id_enjeu_id:
            oo_enjeu_ids.add(oo.id_enjeu_id)
        for eid in oo_enjeu_ids:
            if eid in by_enjeu:
                by_enjeu[eid].append(oo)

    # Indices réservés par les numéros fixés manuellement (plan-wide).
    reserved = {
        oo.numero_manuel
        for bucket in by_enjeu.values() for oo in bucket
        if oo.numero_manuel
    }

    numeros = {}
    counter = 0
    for eid in enjeu_ids:
        bucket = sorted(
            by_enjeu[eid],
            key=lambda oo: (overrides.get((oo.id_oo, eid), oo.ordre), oo.id_oo),
        )
        for oo in bucket:
            if oo.id_oo in numeros:
                continue  # déjà numéroté sous un enjeu précédent (partagé)
            if oo.numero_manuel:
                numeros[oo.id_oo] = oo.numero_manuel
                continue
            counter += 1
            while counter in reserved:
                counter += 1
            numeros[oo.id_oo] = counter
    return numeros


class ObjectifOperationnelSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour un Objectif Opérationnel avec résultats attendus imbriqués."""
    # #585 — les résultats attendus PARTAGÉS avec cet objectif s'affichent sous
    # lui au même titre que ceux qu'il porte. La source est donc la liaison M2M
    # (qui contient toujours le porteur), pas la clé étrangère : sinon un RA
    # partagé n'apparaît jamais dans l'arborescence de l'objectif d'accueil.
    resultats_attendus = ResultatAttenduSerializer(
        many=True, read_only=True, source='resultats_attendus_partages',
    )
    nb_resultats_attendus = serializers.SerializerMethodField()
    pressions = PressionLightSerializer(many=True, read_only=True)
    pression_ids = serializers.SerializerMethodField()
    shared_enjeu_ids = serializers.SerializerMethodField()
    # #552 — numéro d'affichage plan-wide (identique sous tous les enjeux),
    # calculé par compute_oo_numeros_for_plan et passé via le context by-plan.
    numero_affichage = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = ObjectifOperationnel
        fields = [
            'id_oo', 'pressions', 'pression_ids', 'id_enjeu', 'shared_enjeu_ids',
            'libelle', 'description', 'ordre', 'numero_manuel', 'numero_affichage',
            'resultats_attendus', 'nb_resultats_attendus',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_oo', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_resultats_attendus(self, obj):
        return _prefetched_count(obj, 'resultats_attendus_partages')

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_pression_ids(self, obj):
        return [p.pk for p in _prefetched_list(obj, 'pressions')]

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_shared_enjeu_ids(self, obj):
        return _oo_shared_enjeu_ids(obj)

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_numero_affichage(self, obj):
        return (self.context.get('oo_numeros') or {}).get(obj.id_oo)


class ObjectifOperationnelListSerializer(serializers.ModelSerializer):
    """Serializer léger pour la liste des Objectifs Opérationnels."""
    nb_resultats_attendus = serializers.SerializerMethodField()
    pressions = PressionLightSerializer(many=True, read_only=True)
    pression_ids = serializers.SerializerMethodField()
    shared_enjeu_ids = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = ObjectifOperationnel
        fields = [
            'id_oo', 'pressions', 'pression_ids', 'id_enjeu', 'shared_enjeu_ids',
            'libelle', 'description', 'ordre', 'numero_manuel',
            'nb_resultats_attendus',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_oo', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_resultats_attendus(self, obj):
        return _prefetched_count(obj, 'resultats_attendus_partages')

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_pression_ids(self, obj):
        return [p.pk for p in _prefetched_list(obj, 'pressions')]

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_shared_enjeu_ids(self, obj):
        return _oo_shared_enjeu_ids(obj)


class ObjectifOperationnelCreateSerializer(serializers.ModelSerializer):
    """Serializer pour la création/modification d'un Objectif Opérationnel.

    Un OO est rattaché soit à des pressions (cas Enjeu), soit directement à un
    enjeu/FCR via ``id_enjeu`` (cas FCR sans pression, #337).
    """
    pression_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        help_text="Liste des IDs de pressions à lier"
    )

    class Meta:
        model = ObjectifOperationnel
        fields = [
            'id_oo', 'pression_ids', 'id_enjeu',
            'libelle', 'description', 'ordre', 'numero_manuel'
        ]
        read_only_fields = ['id_oo']

    def validate(self, attrs):
        """Contrôle d'intégrité du rattachement d'un OO selon la catégorie du parent.

        Le mode de rattachement d'un OO dépend de la nature de l'enjeu parent :

        - Enjeu « classique » : la chaîne Enjeu → Facteur d'influence → Pression
          est STRUCTURANTE. Un OO descend obligatoirement d'au moins une pression
          (``pression_ids``) et n'est JAMAIS rattaché directement à l'enjeu.

        - FCR (Facteur Clé de Réussite) : la chaîne facteur/pression est
          FACULTATIVE et purement DESCRIPTIVE. Un OO de FCR est TOUJOURS rattaché
          directement au FCR via ``id_enjeu`` (sans pression), même si le FCR
          porte par ailleurs des facteurs/pressions.

        On verrouille donc les croisements interdits pour garantir l'intégrité du
        modèle (cf. évolution FCR / #337) :
          1. un OO doit être ancré quelque part (pression OU enjeu direct) ;
          2. le rattachement direct (``id_enjeu``) est réservé aux FCR ;
          3. un OO de FCR ne peut pas être rattaché à une pression.

        Ces règles ne s'appliquent qu'à la création : en modification, le
        rattachement initial n'est pas remis en cause.
        """
        if self.instance is not None:
            return attrs

        pression_ids = attrs.get('pression_ids') or []
        enjeu = attrs.get('id_enjeu')  # instance Enjeu (FK résolue par DRF) ou None

        # (1) Un OO doit être ancré : au moins une pression OU un enjeu direct.
        if not pression_ids and not enjeu:
            raise serializers.ValidationError(
                _("Un objectif opérationnel doit être rattaché à au moins une pression ou à un FCR.")
            )

        # (2) Rattachement direct via id_enjeu → réservé aux FCR.
        if enjeu is not None:
            if not enjeu.is_fcr():
                raise serializers.ValidationError(
                    _("Le rattachement direct d'un objectif opérationnel est réservé aux FCR. "
                      "Pour un enjeu classique, rattachez l'objectif à une ou plusieurs pressions.")
                )
            # #474 — un OO de FCR est rattaché AU FCR (id_enjeu), et PEUT EN PLUS être
            # lié, de façon facultative, à une ou plusieurs pressions (issues des
            # enjeux écologiques du plan). On n'interdit donc plus la présence
            # simultanée de `id_enjeu` (FCR) et de `pression_ids` : les deux
            # rattachements coexistent (FK directe + M2M descriptive).

        # (3) Rattachement par pressions → l'enjeu parent (remonté via la chaîne
        #     Pression → Facteur → Enjeu) ne doit PAS être un FCR.
        else:  # pression_ids non vide (sinon bloqué en (1))
            parent_pression = (
                Pression.objects
                .filter(pk__in=pression_ids)
                .select_related('id_facteur_influence')
                .prefetch_related('id_facteur_influence__enjeux__id_categorie')
                .first()
            )
            if parent_pression is not None:
                # #552 — le facteur peut être partagé entre plusieurs enjeux ;
                # une pression ne doit remonter à AUCUN FCR (les OO de FCR se
                # rattachent directement au FCR, cf. #337).
                facteur = parent_pression.id_facteur_influence
                if any(e.is_fcr() for e in facteur.enjeux.all()):
                    raise serializers.ValidationError(
                        _("Un objectif opérationnel de FCR doit être rattaché directement au FCR, "
                          "pas à une pression.")
                    )

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        pression_ids = validated_data.pop('pression_ids', [])
        oo = super().create(validated_data)
        if pression_ids:
            oo.pressions.set(pression_ids)
        return oo

    @transaction.atomic
    def update(self, instance, validated_data):
        pression_ids = validated_data.pop('pression_ids', None)
        oo = super().update(instance, validated_data)
        if pression_ids is not None:
            oo.pressions.set(pression_ids)
        return oo


# =============================================================================
# Serializers pour les Objectifs à Long Terme
# =============================================================================

class ObjectifLongTermeSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour un Objectif à Long Terme avec niveaux d'exigence imbriqués."""
    # #963 — les niveaux d'exigence PARTAGÉS avec cet objectif s'affichent sous
    # lui au même titre que ceux qu'il porte : source = la liaison (qui contient
    # toujours le porteur), pas la clé étrangère.
    niveaux_exigence = NiveauExigenceSerializer(
        many=True, read_only=True, source='niveaux_exigence_partages',
    )
    nb_niveaux_exigence = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = ObjectifLongTerme
        fields = [
            'id_olt', 'id_enjeu',
            'libelle', 'description', 'ordre', 'numero_manuel',
            'niveaux_exigence', 'nb_niveaux_exigence',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_olt', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_niveaux_exigence(self, obj):
        return _prefetched_count(obj, 'niveaux_exigence_partages')


class ObjectifLongTermeListSerializer(serializers.ModelSerializer):
    """Serializer léger pour la liste des Objectifs à Long Terme."""
    nb_niveaux_exigence = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = ObjectifLongTerme
        fields = [
            'id_olt', 'id_enjeu',
            'libelle', 'description', 'ordre', 'numero_manuel',
            'nb_niveaux_exigence',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_olt', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_niveaux_exigence(self, obj):
        return _prefetched_count(obj, 'niveaux_exigence_partages')


class ObjectifLongTermeCreateSerializer(serializers.ModelSerializer):
    """Serializer pour la création/modification d'un Objectif à Long Terme."""

    class Meta:
        model = ObjectifLongTerme
        fields = [
            'id_olt', 'id_enjeu',
            'libelle', 'description', 'ordre', 'numero_manuel'
        ]
        read_only_fields = ['id_olt']


# =============================================================================
# Serializers pour les Pressions
# =============================================================================

def _types_complementaires(pression):
    """#929 — codes PressRef complémentaires, dans l'ordre des codes (lit le
    prefetch ``types_pression_complementaires`` s'il est posé)."""
    return sorted(pression.types_pression_complementaires.all(),
                  key=lambda t: (t.cd_nomenclature or '', t.pk))


class PressionSerializer(serializers.ModelSerializer):
    """Serializer pour la lecture d'une Pression avec OO imbriqués."""
    objectifs_operationnels = ObjectifOperationnelSerializer(many=True, read_only=True)
    nb_objectifs_operationnels = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)
    pressref_code = serializers.CharField(source='id_type_pression.cd_nomenclature', read_only=True, default=None)
    pressref_label = serializers.CharField(source='id_type_pression.label', read_only=True, default=None)
    pressref_definition = serializers.CharField(source='id_type_pression.definition', read_only=True, default=None)
    # #932 — facteur d'origine puis facteurs liés : la pression est partagée
    # (« élément lié ») quand la liste en compte plusieurs.
    facteur_ids = serializers.SerializerMethodField()
    # #932 — vrai quand la pression est rendue sous un facteur auquel elle
    # n'est que liée (pas son facteur d'origine).
    lien = serializers.SerializerMethodField()
    # #929 — codes PressRef complémentaires (le principal reste
    # ``id_type_pression``, seul retenu pour les regroupements).
    types_pression_complementaires = serializers.SerializerMethodField()
    pressref_complementaires = serializers.SerializerMethodField()

    class Meta:
        model = Pression
        fields = [
            'id_pression', 'id_facteur_influence', 'facteur_ids', 'lien', 'id_pressref',
            'id_type_pression', 'pressref_code', 'pressref_label', 'pressref_definition',
            'types_pression_complementaires', 'pressref_complementaires',
            'libelle', 'description', 'ordre',
            'objectifs_operationnels', 'nb_objectifs_operationnels',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_pression', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_objectifs_operationnels(self, obj):
        return _prefetched_count(obj, 'objectifs_operationnels')

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_facteur_ids(self, obj):
        return obj.facteur_ids()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_lien(self, obj):
        return bool(getattr(obj, '_lien_facteur', False))

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_types_pression_complementaires(self, obj):
        return [t.pk for t in _types_complementaires(obj)]

    @extend_schema_field(serializers.ListField(child=serializers.DictField()))
    def get_pressref_complementaires(self, obj):
        return [{'id': t.pk, 'code': t.cd_nomenclature, 'label': t.label}
                for t in _types_complementaires(obj)]


class PressionCreateSerializer(serializers.ModelSerializer):
    """Serializer pour la création/modification d'une Pression."""
    # #929 — absent de la requête : inchangé ; liste vide : retirés.
    types_pression_complementaires = serializers.PrimaryKeyRelatedField(
        many=True, required=False,
        queryset=Nomenclature.objects.filter(id_type__mnemonique='TYPE_PRESSION'),
    )

    # #953 — à la création : enjeux du facteur sous lesquels la pression
    # apparaît. Absent : sous tous ceux de la ligne `id_facteur_influence`.
    # Ensuite, la répartition se change par l'action `repartir`.
    enjeu_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False)

    class Meta:
        model = Pression
        fields = [
            'id_pression', 'id_facteur_influence', 'enjeu_ids', 'id_pressref',
            'id_type_pression', 'types_pression_complementaires', 'libelle', 'description', 'ordre'
        ]
        read_only_fields = ['id_pression']

    def _poser_complementaires(self, pression, types):
        """Le code principal n'est jamais repris en complémentaire."""
        if types is None:
            types = list(pression.types_pression_complementaires.all())
        pression.types_pression_complementaires.set(
            [t for t in types if t.pk != pression.id_type_pression_id])

    @transaction.atomic
    def create(self, validated_data):
        from . import facteur_variantes

        types = validated_data.pop('types_pression_complementaires', [])
        enjeux = validated_data.pop('enjeu_ids', None)
        pression = super().create(validated_data)
        self._poser_complementaires(pression, types)
        if enjeux is not None:
            try:
                facteur_variantes.repartir(
                    pression, pression.id_facteur_influence, enjeux,
                    pression.id_utilisateur_ajout)
            except facteur_variantes.RepartitionRefusee as refus:
                raise serializers.ValidationError({'enjeu_ids': [str(refus)]})
        return pression

    @transaction.atomic
    def update(self, instance, validated_data):
        types = validated_data.pop('types_pression_complementaires', None)
        validated_data.pop('enjeu_ids', None)  # #953 — action `repartir`
        pression = super().update(instance, validated_data)
        self._poser_complementaires(pression, types)
        return pression


# =============================================================================
# Serializers pour les Facteurs d'Influence
# =============================================================================

def _facteur_enjeu_ids(obj):
    """#552 — IDs des enjeux auxquels ce facteur est rattaché (partagé si > 1)."""
    return [e.pk for e in obj.enjeux.all()]


def _facteur_ordre(obj):
    """#552 — Ordre du facteur DANS l'enjeu courant.

    Injecté par le serializer parent (``_enjeu_ordre``) quand le facteur est
    rendu dans le contexte d'un enjeu ; 0 par défaut hors contexte.
    """
    return getattr(obj, '_enjeu_ordre', 0)


class FacteurInfluenceSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour un Facteur d'Influence avec pressions (et OO imbriqués sous pressions)."""
    # #932 — ses pressions et celles qui lui sont liées.
    pressions = serializers.SerializerMethodField()
    nb_pressions = serializers.SerializerMethodField()
    enjeu_ids = serializers.SerializerMethodField()
    ordre = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = FacteurInfluence
        fields = [
            'id_facteur_influence', 'enjeu_ids', 'groupe',
            'libelle', 'description', 'ordre',
            'pressions', 'nb_pressions',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_facteur_influence', 'groupe', 'date_ajout', 'date_maj']

    @extend_schema_field(PressionSerializer(many=True))
    def get_pressions(self, obj):
        return PressionSerializer(pressions_du_facteur(obj), many=True, context=self.context).data

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_pressions(self, obj):
        return _prefetched_count(obj, 'pressions') + _prefetched_count(obj, 'cor_pressions')

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_enjeu_ids(self, obj):
        return _facteur_enjeu_ids(obj)

    @extend_schema_field(OpenApiTypes.INT)
    def get_ordre(self, obj):
        return _facteur_ordre(obj)


class FacteurInfluenceListSerializer(serializers.ModelSerializer):
    """Serializer léger pour la liste des Facteurs d'Influence."""
    nb_pressions = serializers.SerializerMethodField()
    enjeu_ids = serializers.SerializerMethodField()
    ordre = serializers.SerializerMethodField()
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = FacteurInfluence
        fields = [
            'id_facteur_influence', 'enjeu_ids', 'groupe',
            'libelle', 'description', 'ordre',
            'nb_pressions',
            'date_ajout', 'date_maj', 'createur_nom'
        ]
        read_only_fields = ['id_facteur_influence', 'groupe', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_pressions(self, obj):
        return _prefetched_count(obj, 'pressions') + _prefetched_count(obj, 'cor_pressions')

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_enjeu_ids(self, obj):
        return _facteur_enjeu_ids(obj)

    @extend_schema_field(OpenApiTypes.INT)
    def get_ordre(self, obj):
        return _facteur_ordre(obj)


class FacteurInfluenceCreateSerializer(serializers.ModelSerializer):
    """Serializer pour la création/modification d'un Facteur d'Influence.

    #552 — Un facteur est rattaché à un enjeu via la table de liaison
    ``CorFacteurEnjeu``. À la création on reçoit ``id_enjeu`` (write-only) et on
    crée la liaison (ordre = dernier de l'enjeu + 1). Le déplacement d'un
    facteur entre enjeux passe par les actions ``link``/``unlink``, pas par un
    ``update`` de ce champ.

    Le champ garde le nom ``id_enjeu`` (et non ``enjeu_id``) bien qu'il ne
    corresponde plus à une FK : c'est la convention de nommage du projet, et
    c'est ce que le frontend envoie déjà.
    """
    id_enjeu = serializers.IntegerField(write_only=True, required=False)

    class Meta:
        model = FacteurInfluence
        fields = [
            'id_facteur_influence', 'id_enjeu',
            'libelle', 'description'
        ]
        read_only_fields = ['id_facteur_influence']

    def validate_id_enjeu(self, value):
        if not Enjeu.objects.filter(pk=value).exists():
            raise serializers.ValidationError(_("L'enjeu indiqué n'existe pas."))
        return value

    @transaction.atomic
    def create(self, validated_data):
        enjeu_id = validated_data.pop('id_enjeu', None)
        if enjeu_id is None:
            raise serializers.ValidationError({'id_enjeu': _("Ce champ est requis.")})
        facteur = super().create(validated_data)
        max_ordre = CorFacteurEnjeu.objects.filter(id_enjeu_id=enjeu_id).aggregate(m=Max('ordre'))['m']
        CorFacteurEnjeu.objects.create(
            id_facteur_influence=facteur,
            id_enjeu_id=enjeu_id,
            ordre=(max_ordre + 1) if max_ordre is not None else 0,
        )
        return facteur

    @transaction.atomic
    def update(self, instance, validated_data):
        # Le rattachement aux enjeux se gère via link/unlink (#552), pas ici.
        validated_data.pop('id_enjeu', None)
        return super().update(instance, validated_data)


class FacteurDetacherSerializer(serializers.Serializer):
    """#953 — Corps de `facteurs-influence/{id}/detacher/`."""
    enjeu_id = serializers.IntegerField()
    libelle = serializers.CharField(max_length=500, required=False)
    description = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class PressionRepartirSerializer(serializers.Serializer):
    """#953 — Corps de `pressions/{id}/repartir/`."""
    facteur_id = serializers.IntegerField()
    enjeu_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=True)


# =============================================================================
# Serializers pour les Enjeux
# =============================================================================

class EnjeuListSerializer(serializers.ModelSerializer):
    """Serializer pour la liste des Enjeux/FCR."""

    # Labels des nomenclatures
    categorie_label = serializers.CharField(source='id_categorie.label', read_only=True)
    categorie_mnemonique = serializers.CharField(source='id_categorie.mnemonique', read_only=True)
    categorie_fcr_label = serializers.CharField(source='id_categorie_fcr.label', read_only=True)
    importance_label = serializers.CharField(source='id_importance.label', read_only=True)
    plan_nom = serializers.CharField(source='id_pg.nom', read_only=True)

    # Compteurs
    nb_taxons = serializers.SerializerMethodField()
    nb_habitats = serializers.SerializerMethodField()
    nb_geologies = serializers.SerializerMethodField()
    nb_facteurs_influence = serializers.SerializerMethodField()

    class Meta:
        model = Enjeu
        fields = [
            'id_enjeu', 'id_pg', 'plan_nom', 'slug',
            'id_categorie', 'categorie_label', 'categorie_mnemonique',
            'libelle', 'intitule_court', 'ordre', 'numero_manuel',
            # Champs Enjeu
            'rang', 'categorie_ecologique',
            'habitat', 'espece', 'patrimoine_geologique', 'geo_ex_situ', 'geo_in_situ', 'geo_documents', 'geo_autre', 'geo_autre_precision', 'fonctionnalite_ecosysteme', 'autre_ecologique', 'autre_ecologique_precision', 'processus',
            'valeur_paysagere', 'patrimoine_culturel', 'developpement_durable', 'usages', 'valeur_ajoutee', 'autre_socioeco', 'autre_socioeco_precision',
            # Champs FCR
            'id_categorie_fcr', 'categorie_fcr_label',
            # Optionnels
            'id_importance', 'importance_label',
            # Compteurs
            'nb_taxons', 'nb_habitats', 'nb_geologies', 'nb_facteurs_influence',
            # Audit
            'date_ajout', 'date_maj'
        ]
        read_only_fields = ['id_enjeu', 'slug', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_taxons(self, obj):
        return _prefetched_count(obj, 'taxons')

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_habitats(self, obj):
        return _prefetched_count(obj, 'habitats')

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_geologies(self, obj):
        return _prefetched_count(obj, 'geologies')

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_facteurs_influence(self, obj):
        return _prefetched_count(obj, 'facteurs_influence')


class EnjeuDetailSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour un Enjeu/FCR."""

    # Labels des nomenclatures
    categorie_label = serializers.CharField(source='id_categorie.label', read_only=True)
    categorie_mnemonique = serializers.CharField(source='id_categorie.mnemonique', read_only=True)
    categorie_fcr_label = serializers.CharField(source='id_categorie_fcr.label', read_only=True)
    importance_label = serializers.CharField(source='id_importance.label', read_only=True)
    plan_nom = serializers.CharField(source='id_pg.nom', read_only=True)

    # Relations taxonomiques (nested)
    taxons = CorEnjeuTaxonSerializer(many=True, read_only=True)
    habitats = CorEnjeuHabitatSerializer(many=True, read_only=True)
    geologies = CorEnjeuGeologieSerializer(many=True, read_only=True)
    # #237 — objets géologiques (typologie Corentin)
    objets_geologiques = CorEnjeuObjetGeologiqueSerializer(many=True, read_only=True)
    # #237 — documents du patrimoine « Documents » (numériques + références papier)
    documents = CorEnjeuFichierSerializer(source='fichiers', many=True, read_only=True)

    # Facteurs d'influence (nested). #552 — un facteur peut être partagé entre
    # plusieurs enjeux ; l'ordre d'affichage est propre à cet enjeu (porté par
    # CorFacteurEnjeu). On sérialise via les lignes de liaison ``cor_facteurs``
    # (préchargées, ordonnées) en injectant l'ordre contextuel sur chaque facteur.
    facteurs_influence = serializers.SerializerMethodField()
    nb_facteurs_influence = serializers.SerializerMethodField()

    # #552 — Ordre des OO propre à cet enjeu ({id_oo: ordre}), pour trier les
    # OO partagés indépendamment dans chaque enjeu.
    oo_ordre = serializers.SerializerMethodField()

    # Objectifs à long terme (nested, avec NE inclus)
    objectifs_long_terme = ObjectifLongTermeSerializer(many=True, read_only=True)
    nb_objectifs_long_terme = serializers.SerializerMethodField()

    # #337 — Objectifs opérationnels rattachés directement à l'enjeu/FCR
    # (sans pression). Pour un Enjeu classique, les OO transitent par les
    # pressions ; pour un FCR, ils sont exposés ici.
    objectifs_operationnels = ObjectifOperationnelSerializer(
        source='objectifs_operationnels_directs', many=True, read_only=True
    )
    nb_objectifs_operationnels = serializers.SerializerMethodField()

    # Créateur
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = Enjeu
        fields = [
            'id_enjeu', 'id_pg', 'plan_nom', 'slug',
            'id_categorie', 'categorie_label', 'categorie_mnemonique',
            'libelle', 'intitule_court', 'description', 'ordre', 'numero_manuel',
            # Champs Enjeu
            'rang', 'categorie_ecologique',
            'habitat', 'espece', 'patrimoine_geologique', 'geo_ex_situ', 'geo_in_situ', 'geo_documents', 'geo_autre', 'geo_autre_precision', 'fonctionnalite_ecosysteme', 'autre_ecologique', 'autre_ecologique_precision', 'processus',
            'valeur_paysagere', 'patrimoine_culturel', 'developpement_durable', 'usages', 'valeur_ajoutee', 'autre_socioeco', 'autre_socioeco_precision',
            'etat_enjeu',
            # Champs FCR
            'id_categorie_fcr', 'categorie_fcr_label',
            # Optionnels
            'id_importance', 'importance_label', 'geom',
            # Relations
            'taxons', 'habitats', 'geologies', 'objets_geologiques', 'documents',
            # Facteurs d'influence
            'facteurs_influence', 'nb_facteurs_influence',
            # #552 — ordre des OO propre à cet enjeu
            'oo_ordre',
            # Objectifs à long terme (avec NE inclus)
            'objectifs_long_terme', 'nb_objectifs_long_terme',
            # #337 — OO rattachés directement (FCR)
            'objectifs_operationnels', 'nb_objectifs_operationnels',
            # Audit
            'date_ajout', 'date_maj', 'id_utilisateur_ajout', 'createur_nom'
        ]
        read_only_fields = ['id_enjeu', 'slug', 'date_ajout', 'date_maj', 'id_utilisateur_ajout']

    @extend_schema_field(serializers.ListField(child=serializers.DictField(), help_text='Même forme que FacteurInfluenceSerializer, avec l\'ordre propre à l\'enjeu'))
    def get_facteurs_influence(self, obj):
        """#552 — Sérialise les facteurs de cet enjeu via les lignes de liaison
        ``cor_facteurs`` (préchargées + ordonnées par ``ordre``), en injectant
        l'ordre contextuel de l'enjeu sur chaque facteur. Le format de sortie
        est identique à l'ancien ``FacteurInfluenceSerializer(many=True)``.
        """
        facteurs = []
        for cor in obj.cor_facteurs.all():
            fi = cor.id_facteur_influence
            fi._enjeu_ordre = cor.ordre
            facteurs.append(fi)
        return FacteurInfluenceSerializer(facteurs, many=True, context=self.context).data

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_facteurs_influence(self, obj):
        return len(obj.cor_facteurs.all())

    @extend_schema_field(serializers.DictField(child=serializers.IntegerField(), help_text='id_oo (en chaîne) → ordre dans cet enjeu'))
    def get_oo_ordre(self, obj):
        """#552 — Ordre des OO propre à CET enjeu ({id_oo: ordre}).

        Un OO peut être partagé entre plusieurs enjeux avec un ordre différent
        dans chacun (CorOoEnjeu, surcharge de l'ordre global). Le front applique
        ce map pour trier les OO de l'enjeu ; un OO absent du map retombe sur son
        ``ordre`` global. Lu depuis le prefetch ``cor_oos`` (aucun N+1).
        """
        return {cor.id_oo_id: cor.ordre for cor in obj.cor_oos.all()}

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_objectifs_long_terme(self, obj):
        return _prefetched_count(obj, 'objectifs_long_terme')

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_objectifs_operationnels(self, obj):
        return _prefetched_count(obj, 'objectifs_operationnels_directs')


def synchroniser_taxons(modele, parent_champ, parent, taxon_ids, taxons_data):
    """#835 — Met les taxons d'un enjeu ou d'une responsabilité à jour **en
    place**, par ``cd_nom`` : une ligne gardée garde sa clé. Supprimer puis
    recréer à chaque enregistrement changeait les clés, et le journal d'un
    passage TaxRef (``PassageReferentielObjet.objet_id``) désignait alors une
    ligne disparue : élément « à actualiser » impossible à solder."""
    data = {int(t['cd_nom']): t for t in taxons_data or [] if t.get('cd_nom') not in (None, '')}
    voulus = list(dict.fromkeys(int(c) for c in taxon_ids))
    gardees = {}
    for ligne in modele.objects.filter(**{parent_champ: parent}).order_by('pk'):
        if ligne.cd_nom in voulus and ligne.cd_nom not in gardees:
            gardees[ligne.cd_nom] = ligne
        else:
            ligne.delete()           # retiré, ou doublon d'un même code
    for cd_nom in voulus:
        d = data.get(cd_nom, {})
        ligne = gardees.get(cd_nom)
        if ligne is None:
            modele.objects.create(**{parent_champ: parent}, cd_nom=cd_nom,
                                  nom_complet=d.get('nom_complet', ''), nom_vern=d.get('nom_vern', ''))
            continue
        champs = [c for c in ('nom_complet', 'nom_vern') if c in d and (d[c] or '') != (getattr(ligne, c) or '')]
        for c in champs:
            setattr(ligne, c, d[c] or '')
        if champs:
            ligne.save(update_fields=champs)


def synchroniser_habitats(modele, parent_champ, parent, voulus):
    """#835 — Même règle pour les habitats. ``voulus`` : liste de
    ``(cd_hab ou None, libellé ou None)`` ; un habitat codé se retrouve par son
    ``cd_hab``, un habitat libre (#368, sans code) par son libellé. Libellé
    ``None`` : celui de la ligne gardée ne change pas."""
    restants = list(modele.objects.filter(**{parent_champ: parent}).order_by('pk'))
    a_creer = []
    for cd_hab, libelle in voulus:
        ligne = next((r for r in restants if (r.cd_hab or None) == cd_hab
                      and (cd_hab is not None or (r.lb_hab_fr or '') == (libelle or ''))), None)
        if ligne is None:
            a_creer.append((cd_hab, libelle))
            continue
        restants.remove(ligne)
        if libelle is not None and (ligne.lb_hab_fr or '') != libelle:
            ligne.lb_hab_fr = libelle
            ligne.save(update_fields=['lb_hab_fr'])
    for ligne in restants:
        ligne.delete()
    for cd_hab, libelle in a_creer:
        modele.objects.create(**{parent_champ: parent}, cd_hab=cd_hab, lb_hab_fr=libelle or '')


class EnjeuCreateSerializer(SansValeurParDefautEnMiseAJourMixin, serializers.ModelSerializer):
    """Serializer pour la création/modification d'un Enjeu/FCR."""

    # IDs pour les relations taxonomiques (write-only)
    taxon_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        default=list
    )
    habitat_ids = serializers.ListField(
        child=serializers.CharField(),
        write_only=True,
        required=False,
        default=list
    )
    geologie_ids = serializers.ListField(
        child=serializers.CharField(),
        write_only=True,
        required=False,
        default=list
    )

    # Données complètes des taxons/habitats (optionnel, pour dénormalisation)
    taxons_data = serializers.ListField(
        child=TaxonRefSerializer(),
        write_only=True,
        required=False,
        default=list
    )
    habitats_data = serializers.ListField(
        child=HabitatRefSerializer(),
        write_only=True,
        required=False,
        default=list
    )
    geologies_data = serializers.ListField(
        child=GeologieRefSerializer(),
        write_only=True,
        required=False,
        default=list
    )
    # #237 — objets géologiques sélectionnés (code + libellé de la typologie)
    objets_geologiques_data = serializers.ListField(
        child=ObjetGeologiqueRefSerializer(),
        write_only=True,
        required=False,
        default=list
    )

    class Meta:
        model = Enjeu
        fields = [
            'id_enjeu', 'id_pg', 'slug', 'id_categorie',
            'libelle', 'intitule_court', 'description', 'ordre', 'numero_manuel',
            # Champs Enjeu
            'rang', 'categorie_ecologique',
            'habitat', 'espece', 'patrimoine_geologique', 'geo_ex_situ', 'geo_in_situ', 'geo_documents', 'geo_autre', 'geo_autre_precision', 'fonctionnalite_ecosysteme', 'autre_ecologique', 'autre_ecologique_precision', 'processus',
            'valeur_paysagere', 'patrimoine_culturel', 'developpement_durable', 'usages', 'valeur_ajoutee', 'autre_socioeco', 'autre_socioeco_precision',
            'etat_enjeu',
            # Champs FCR
            'id_categorie_fcr',
            # Optionnels
            'id_importance', 'geom',
            # Relations (write-only)
            'taxon_ids', 'habitat_ids', 'geologie_ids',
            'taxons_data', 'habitats_data', 'geologies_data',
            'objets_geologiques_data',
        ]
        read_only_fields = ['id_enjeu', 'slug']

    def validate(self, attrs):
        """Validation métier selon le type (Enjeu ou FCR)."""
        id_categorie = attrs.get('id_categorie')
        id_categorie_fcr = attrs.get('id_categorie_fcr')

        if id_categorie:
            mnemonique = id_categorie.mnemonique if hasattr(id_categorie, 'mnemonique') else None

            if mnemonique == 'ENJEU':
                # #441 : la priorité d'un enjeu est facultative. Beaucoup de PG
                # (CEN notamment) ne priorisent pas leurs enjeux ; on ne force
                # donc plus la valeur 1 par défaut. Une valeur absente/null
                # signifie « priorité non définie ».
                pass

            elif mnemonique == 'FCR':
                # Pour un FCR, la catégorie FCR est recommandée
                # On ne force pas la validation pour permettre la flexibilité
                pass

        # Si id_categorie_fcr est fourni, s'assurer que id_categorie est bien FCR
        if id_categorie_fcr and id_categorie:
            mnemonique = id_categorie.mnemonique if hasattr(id_categorie, 'mnemonique') else None
            if mnemonique != 'FCR':
                # Corriger automatiquement : chercher la nomenclature FCR
                from apps.core.models import Nomenclature
                try:
                    fcr_nomenclature = Nomenclature.objects.get(
                        id_type__mnemonique='CATEGORIE_ENJEU',
                        mnemonique='FCR'
                    )
                    attrs['id_categorie'] = fcr_nomenclature
                except Nomenclature.DoesNotExist:
                    raise serializers.ValidationError(
                        {"id_categorie": _("Catégorie FCR introuvable dans les nomenclatures.")}
                    )

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        """Créer un enjeu avec ses relations taxonomiques."""
        # Extraire les IDs et données des relations
        taxon_ids = validated_data.pop('taxon_ids', [])
        habitat_ids = validated_data.pop('habitat_ids', [])
        geologie_ids = validated_data.pop('geologie_ids', [])
        taxons_data = validated_data.pop('taxons_data', [])
        habitats_data = validated_data.pop('habitats_data', [])
        geologies_data = validated_data.pop('geologies_data', [])
        objets_geologiques_data = validated_data.pop('objets_geologiques_data', [])

        # Si les IDs ne sont pas fournis, les extraire depuis les données
        if not taxon_ids and taxons_data:
            taxon_ids = [t['cd_nom'] for t in taxons_data]
        if not habitat_ids and habitats_data:
            # #368 — un habitat libre n'a pas de cd_hab ; on filtre les vides ici
            # (l'itération réelle se fait sur habitats_data dans _create_habitat_relations).
            habitat_ids = [h.get('cd_hab') for h in habitats_data if h.get('cd_hab')]
        if not geologie_ids and geologies_data:
            geologie_ids = [g['id_inpg'] for g in geologies_data]

        # Créer l'enjeu
        enjeu = Enjeu.objects.create(**validated_data)

        # Créer les relations taxonomiques
        self._create_taxon_relations(enjeu, taxon_ids, taxons_data)
        self._create_habitat_relations(enjeu, habitat_ids, habitats_data)
        self._create_geologie_relations(enjeu, geologie_ids, geologies_data)
        self._create_objet_geologique_relations(enjeu, objets_geologiques_data)

        return enjeu

    @transaction.atomic
    def update(self, instance, validated_data):
        """Mettre à jour un enjeu avec ses relations taxonomiques."""
        # Extraire les IDs et données des relations
        taxon_ids = validated_data.pop('taxon_ids', None)
        habitat_ids = validated_data.pop('habitat_ids', None)
        geologie_ids = validated_data.pop('geologie_ids', None)
        taxons_data = validated_data.pop('taxons_data', None)
        habitats_data = validated_data.pop('habitats_data', None)
        geologies_data = validated_data.pop('geologies_data', None)
        objets_geologiques_data = validated_data.pop('objets_geologiques_data', None)

        # Si les IDs ne sont pas fournis, les extraire depuis les données
        if taxon_ids is None and taxons_data is not None:
            taxon_ids = [t['cd_nom'] for t in taxons_data]
        if habitat_ids is None and habitats_data is not None:
            # #368 — habitats libres (cd_hab vide) filtrés ici ; liste reste
            # non-None pour déclencher le remplacement (delete + recreate).
            habitat_ids = [h.get('cd_hab') for h in habitats_data if h.get('cd_hab')]
        if geologie_ids is None and geologies_data is not None:
            geologie_ids = [g['id_inpg'] for g in geologies_data]

        # Mettre à jour les champs de l'enjeu
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # Mettre à jour les relations si fournies — taxons et habitats en
        # place (#835 : le journal des passages de référentiel désigne ces lignes).
        if taxon_ids is not None:
            synchroniser_taxons(CorEnjeuTaxon, 'id_enjeu', instance, taxon_ids, taxons_data)

        if habitat_ids is not None:
            if habitats_data:
                voulus = [((h.get('cd_hab') or '').strip() or None, h.get('lb_hab_fr', '') or '')
                          for h in habitats_data]
            else:
                voulus = [(cd_hab, None) for cd_hab in habitat_ids]
            synchroniser_habitats(CorEnjeuHabitat, 'id_enjeu', instance, voulus)

        if geologie_ids is not None:
            instance.geologies.all().delete()
            self._create_geologie_relations(instance, geologie_ids, geologies_data or [])

        # #237 — remplacement complet des objets géologiques si fournis
        if objets_geologiques_data is not None:
            instance.objets_geologiques.all().delete()
            self._create_objet_geologique_relations(instance, objets_geologiques_data)

        return instance

    def _create_taxon_relations(self, enjeu, taxon_ids, taxons_data):
        """Créer les relations avec les taxons."""
        # Créer un dictionnaire des données pour lookup rapide
        data_dict = {t['cd_nom']: t for t in taxons_data}

        for cd_nom in taxon_ids:
            data = data_dict.get(cd_nom, {})
            CorEnjeuTaxon.objects.create(
                id_enjeu=enjeu,
                cd_nom=cd_nom,
                nom_complet=data.get('nom_complet', ''),
                nom_vern=data.get('nom_vern', '')
            )

    def _create_habitat_relations(self, enjeu, habitat_ids, habitats_data):
        """Créer les relations avec les habitats.

        #368 — Si `habitats_data` est fourni, on l'itère directement (un habitat
        par entrée) pour supporter les habitats « libres » (cd_hab vide → None,
        plusieurs possibles). Sinon, fallback historique sur `habitat_ids`.
        """
        if habitats_data:
            for data in habitats_data:
                cd = (data.get('cd_hab') or '').strip() or None
                CorEnjeuHabitat.objects.create(
                    id_enjeu=enjeu,
                    cd_hab=cd,
                    lb_hab_fr=data.get('lb_hab_fr', '') or ''
                )
            return

        for cd_hab in habitat_ids:
            CorEnjeuHabitat.objects.create(
                id_enjeu=enjeu,
                cd_hab=cd_hab,
                lb_hab_fr=''
            )

    def _create_geologie_relations(self, enjeu, geologie_ids, geologies_data):
        """Créer les relations avec les éléments géologiques."""
        data_dict = {g['id_inpg']: g for g in geologies_data}

        for id_inpg in geologie_ids:
            data = data_dict.get(id_inpg, {})
            CorEnjeuGeologie.objects.create(
                id_enjeu=enjeu,
                id_inpg=id_inpg,
                nom=data.get('nom', '')
            )

    def _create_objet_geologique_relations(self, enjeu, objets_data):
        """#237 — Créer les relations avec les objets géologiques sélectionnés.
        Chaque entrée référence une nomenclature TYPE_OBJET_GEOLOGIQUE (par id) ;
        `precision` complète un objet de type « Autre »."""
        valid_ids = set(
            Nomenclature.objects
            .filter(id_type__mnemonique='TYPE_OBJET_GEOLOGIQUE')
            .values_list('id_nomenclature', flat=True)
        )
        seen = set()
        for obj in objets_data or []:
            nid = obj.get('id_objet_geologique')
            if not nid or nid in seen or nid not in valid_ids:
                continue
            seen.add(nid)
            CorEnjeuObjetGeologique.objects.create(
                id_enjeu=enjeu,
                id_objet_geologique_id=nid,
                precision=obj.get('precision', '') or '',
            )


# =============================================================================
# Serializers pour les Responsabilités
# =============================================================================

class EnjeuLieSerializer(serializers.Serializer):
    """Schéma documentaire d'un enjeu lié à une responsabilité."""
    id_enjeu = serializers.IntegerField()
    libelle = serializers.CharField()


class ResponsabiliteListSerializer(serializers.ModelSerializer):
    """Serializer pour la liste des Responsabilités."""

    # Labels des nomenclatures
    type_label = serializers.CharField(source='id_type_responsabilite.label', read_only=True)
    niveau_label = serializers.CharField(source='id_niveau_responsabilite.label', read_only=True)
    site_nom = serializers.CharField(source='id_site.nom_site', read_only=True)

    # Compteurs
    nb_taxons = serializers.SerializerMethodField()
    nb_habitats = serializers.SerializerMethodField()
    nb_enjeux_lies = serializers.SerializerMethodField()

    class Meta:
        model = Responsabilite
        fields = [
            'id_responsabilite', 'id_site', 'site_nom',
            'id_type_responsabilite', 'type_label',
            'id_niveau_responsabilite', 'niveau_label',
            'description',
            'nb_taxons', 'nb_habitats', 'nb_enjeux_lies',
            'date_ajout', 'date_maj'
        ]
        read_only_fields = ['id_responsabilite', 'date_ajout', 'date_maj']

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_taxons(self, obj):
        return _prefetched_count(obj, 'taxons')

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_habitats(self, obj):
        return _prefetched_count(obj, 'habitats')

    @extend_schema_field(OpenApiTypes.INT)
    def get_nb_enjeux_lies(self, obj):
        return _prefetched_count(obj, 'enjeux_lies')


class ResponsabiliteDetailSerializer(serializers.ModelSerializer):
    """Serializer détaillé pour une Responsabilité."""

    # Labels des nomenclatures
    type_label = serializers.CharField(source='id_type_responsabilite.label', read_only=True)
    niveau_label = serializers.CharField(source='id_niveau_responsabilite.label', read_only=True)
    site_nom = serializers.CharField(source='id_site.nom_site', read_only=True)

    # Relations taxonomiques (nested)
    taxons = CorResponsabiliteTaxonSerializer(many=True, read_only=True)
    habitats = CorResponsabiliteHabitatSerializer(many=True, read_only=True)
    geologies = CorResponsabiliteGeologieSerializer(many=True, read_only=True)

    # Enjeux liés
    enjeux_lies = serializers.SerializerMethodField()

    # Créateur
    createur_nom = serializers.CharField(source='id_utilisateur_ajout.get_full_name', read_only=True)

    class Meta:
        model = Responsabilite
        fields = [
            'id_responsabilite', 'id_site', 'site_nom',
            'id_type_responsabilite', 'type_label',
            'id_niveau_responsabilite', 'niveau_label',
            'description',
            'taxons', 'habitats', 'geologies', 'enjeux_lies',
            'date_ajout', 'date_maj', 'id_utilisateur_ajout', 'createur_nom'
        ]
        read_only_fields = ['id_responsabilite', 'date_ajout', 'date_maj', 'id_utilisateur_ajout']

    @extend_schema_field(EnjeuLieSerializer(many=True))
    def get_enjeux_lies(self, obj):
        """Retourner les enjeux liés."""
        return [
            {'id_enjeu': cor.id_enjeu.id_enjeu, 'libelle': cor.id_enjeu.libelle}
            for cor in obj.enjeux_lies.select_related('id_enjeu')
        ]


class ResponsabiliteCreateSerializer(SansValeurParDefautEnMiseAJourMixin, serializers.ModelSerializer):
    """Serializer pour la création/modification d'une Responsabilité."""

    # IDs pour les relations (write-only)
    taxon_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        default=list
    )
    habitat_ids = serializers.ListField(
        child=serializers.CharField(),
        write_only=True,
        required=False,
        default=list
    )
    geologie_ids = serializers.ListField(
        child=serializers.CharField(),
        write_only=True,
        required=False,
        default=list
    )
    enjeu_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
        default=list
    )

    # Données complètes (optionnel)
    taxons_data = serializers.ListField(
        child=TaxonRefSerializer(),
        write_only=True,
        required=False,
        default=list
    )
    habitats_data = serializers.ListField(
        child=HabitatRefSerializer(),
        write_only=True,
        required=False,
        default=list
    )
    geologies_data = serializers.ListField(
        child=GeologieRefSerializer(),
        write_only=True,
        required=False,
        default=list
    )

    class Meta:
        model = Responsabilite
        fields = [
            'id_responsabilite', 'id_site',
            'id_type_responsabilite', 'id_niveau_responsabilite',
            'description',
            'taxon_ids', 'habitat_ids', 'geologie_ids', 'enjeu_ids',
            'taxons_data', 'habitats_data', 'geologies_data'
        ]
        read_only_fields = ['id_responsabilite']

    @transaction.atomic
    def create(self, validated_data):
        """Créer une responsabilité avec ses relations."""
        # Extraire les IDs et données des relations
        taxon_ids = validated_data.pop('taxon_ids', [])
        habitat_ids = validated_data.pop('habitat_ids', [])
        geologie_ids = validated_data.pop('geologie_ids', [])
        enjeu_ids = validated_data.pop('enjeu_ids', [])
        taxons_data = validated_data.pop('taxons_data', [])
        habitats_data = validated_data.pop('habitats_data', [])
        geologies_data = validated_data.pop('geologies_data', [])

        # Si les IDs ne sont pas fournis, les extraire depuis les données
        if not taxon_ids and taxons_data:
            taxon_ids = [t['cd_nom'] for t in taxons_data]
        if not habitat_ids and habitats_data:
            habitat_ids = [h.get('cd_hab') for h in habitats_data if h.get('cd_hab')]
        if not geologie_ids and geologies_data:
            geologie_ids = [g['id_inpg'] for g in geologies_data]

        # Créer la responsabilité
        responsabilite = Responsabilite.objects.create(**validated_data)

        # Créer les relations
        self._create_taxon_relations(responsabilite, taxon_ids, taxons_data)
        self._create_habitat_relations(responsabilite, habitat_ids, habitats_data)
        self._create_geologie_relations(responsabilite, geologie_ids, geologies_data)
        self._create_enjeu_relations(responsabilite, enjeu_ids)

        return responsabilite

    @transaction.atomic
    def update(self, instance, validated_data):
        """Mettre à jour une responsabilité avec ses relations."""
        taxon_ids = validated_data.pop('taxon_ids', None)
        habitat_ids = validated_data.pop('habitat_ids', None)
        geologie_ids = validated_data.pop('geologie_ids', None)
        enjeu_ids = validated_data.pop('enjeu_ids', None)
        taxons_data = validated_data.pop('taxons_data', None)
        habitats_data = validated_data.pop('habitats_data', None)
        geologies_data = validated_data.pop('geologies_data', None)

        # Si les IDs ne sont pas fournis, les extraire depuis les données
        if taxon_ids is None and taxons_data is not None:
            taxon_ids = [t['cd_nom'] for t in taxons_data]
        if habitat_ids is None and habitats_data is not None:
            # #368 — habitats libres (cd_hab vide) filtrés ici ; liste reste
            # non-None pour déclencher le remplacement (delete + recreate).
            habitat_ids = [h.get('cd_hab') for h in habitats_data if h.get('cd_hab')]
        if geologie_ids is None and geologies_data is not None:
            geologie_ids = [g['id_inpg'] for g in geologies_data]

        # Mettre à jour les champs
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # Mettre à jour les relations si fournies — taxons et habitats en
        # place (#835, cf. EnjeuCreateSerializer.update).
        if taxon_ids is not None:
            synchroniser_taxons(CorResponsabiliteTaxon, 'id_responsabilite', instance,
                                taxon_ids, taxons_data)

        if habitat_ids is not None:
            libelles = {h.get('cd_hab'): h.get('lb_hab_fr', '') for h in habitats_data or [] if h.get('cd_hab')}
            synchroniser_habitats(CorResponsabiliteHabitat, 'id_responsabilite', instance,
                                  [(cd_hab, libelles.get(cd_hab, '')) for cd_hab in habitat_ids])

        if geologie_ids is not None:
            instance.geologies.all().delete()
            self._create_geologie_relations(instance, geologie_ids, geologies_data or [])

        if enjeu_ids is not None:
            instance.enjeux_lies.all().delete()
            self._create_enjeu_relations(instance, enjeu_ids)

        return instance

    def _create_taxon_relations(self, responsabilite, taxon_ids, taxons_data):
        """Créer les relations avec les taxons."""
        data_dict = {t['cd_nom']: t for t in taxons_data}

        for cd_nom in taxon_ids:
            data = data_dict.get(cd_nom, {})
            CorResponsabiliteTaxon.objects.create(
                id_responsabilite=responsabilite,
                cd_nom=cd_nom,
                nom_complet=data.get('nom_complet', ''),
                nom_vern=data.get('nom_vern', '')
            )

    def _create_habitat_relations(self, responsabilite, habitat_ids, habitats_data):
        """Créer les relations avec les habitats."""
        # #368 — clé sûre (un habitat libre peut ne pas avoir de cd_hab).
        data_dict = {h.get('cd_hab'): h for h in habitats_data if h.get('cd_hab')}

        for cd_hab in habitat_ids:
            data = data_dict.get(cd_hab, {})
            CorResponsabiliteHabitat.objects.create(
                id_responsabilite=responsabilite,
                cd_hab=cd_hab,
                lb_hab_fr=data.get('lb_hab_fr', '')
            )

    def _create_geologie_relations(self, responsabilite, geologie_ids, geologies_data):
        """Créer les relations avec les éléments géologiques."""
        data_dict = {g['id_inpg']: g for g in geologies_data}

        for id_inpg in geologie_ids:
            data = data_dict.get(id_inpg, {})
            CorResponsabiliteGeologie.objects.create(
                id_responsabilite=responsabilite,
                id_inpg=id_inpg,
                nom=data.get('nom', '')
            )

    def _create_enjeu_relations(self, responsabilite, enjeu_ids):
        """Créer les relations avec les enjeux."""
        for enjeu_id in enjeu_ids:
            CorResponsabiliteEnjeu.objects.create(
                id_responsabilite=responsabilite,
                id_enjeu_id=enjeu_id
            )
