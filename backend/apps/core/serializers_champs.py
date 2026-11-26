"""Serializers des champs additionnels (#126)."""

from rest_framework import serializers

from . import champs_additionnels as regles
from .models import ChampAdditionnel

#: Bornes d'une liste de choix.
CHOIX_MAX = 200
LONGUEUR_CHOIX = 100


class ChoixSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=LONGUEUR_CHOIX)
    libelle = serializers.CharField(max_length=LONGUEUR_CHOIX)


class ChampAdditionnelSerializer(serializers.ModelSerializer):
    """
    Définition d'un champ additionnel.

    `code`, `emplacement` et `type_champ` se fixent à la création et ne
    changent plus : ce sont eux qui donnent un sens aux valeurs enregistrées.
    `nb_valeurs` (lecture) dit combien d'objets portent une valeur — un champ
    qui en porte se désactive, il ne se supprime pas.
    """

    choix = ChoixSerializer(many=True, required=False)
    nb_valeurs = serializers.SerializerMethodField()

    class Meta:
        model = ChampAdditionnel
        fields = [
            'id', 'code', 'emplacement', 'libelle', 'aide', 'type_champ', 'choix',
            'obligatoire', 'ordre', 'actif', 'repris_nouvelle_version',
            'api_publique', 'modifiable_plan_valide', 'nb_valeurs',
        ]
        read_only_fields = ['id', 'nb_valeurs']
        # L'unicité (emplacement, code) est contrôlée dans `validate`, avec un
        # message lisible ; le validateur automatique exigerait les deux champs
        # à chaque PATCH.
        validators = []

    def get_nb_valeurs(self, champ) -> int:
        # Compté seulement pour l'écran d'administration (une requête par champ).
        if not self.context.get('avec_valeurs'):
            return 0
        return regles.nombre_de_valeurs(champ)

    def validate_code(self, valeur):
        if not regles.CODE_VALIDE.match(valeur or ''):
            raise serializers.ValidationError(
                "Lettres minuscules sans accent, chiffres et tirets bas ; "
                "commence par une lettre (50 caractères au plus).")
        return valeur

    def validate_libelle(self, valeur):
        if not valeur.strip():
            raise serializers.ValidationError("Le libellé est requis.")
        return valeur.strip()

    def validate(self, donnees):
        champ = self.instance
        if champ is not None:
            for fige in ('code', 'emplacement', 'type_champ'):
                if fige in donnees and donnees[fige] != getattr(champ, fige):
                    raise serializers.ValidationError({
                        fige: "Ne se modifie plus après la création : les valeurs "
                              "déjà enregistrées en dépendent."
                    })
        else:
            for requis in ('code', 'libelle'):
                if not donnees.get(requis):
                    raise serializers.ValidationError({requis: "Ce champ est obligatoire."})
            emplacement = donnees.get('emplacement', ChampAdditionnel.EMPLACEMENT_PLAN)
            if ChampAdditionnel.objects.filter(emplacement=emplacement, code=donnees['code']).exists():
                raise serializers.ValidationError({
                    'code': "Un champ porte déjà ce nom technique (il est peut-être désactivé)."
                })

        genre = donnees.get('type_champ', champ.type_champ if champ else ChampAdditionnel.TYPE_TEXTE)
        if genre == ChampAdditionnel.TYPE_LISTE:
            choix = donnees.get('choix', champ.choix if champ else None) or []
            if not choix:
                raise serializers.ValidationError({'choix': "Une liste a besoin d'au moins un choix."})
            if len(choix) > CHOIX_MAX:
                raise serializers.ValidationError({'choix': f"{CHOIX_MAX} choix au plus."})
            codes = [c['code'].strip() for c in choix]
            if len(set(codes)) != len(codes) or not all(codes):
                raise serializers.ValidationError({'choix': "Chaque choix a un code, différent des autres."})
            if 'choix' in donnees:
                donnees['choix'] = [
                    {'code': c['code'].strip(), 'libelle': c['libelle'].strip()} for c in choix
                ]
                if champ is not None:
                    retires = {c.get('code') for c in champ.choix or []} - set(codes)
                    utilises = regles.choix_utilises(champ, retires)
                    if utilises:
                        raise serializers.ValidationError({
                            'choix': "Ces choix sont utilisés et ne peuvent pas être retirés : "
                                     + ', '.join(utilises) + "."
                        })
        elif 'choix' in donnees:
            donnees['choix'] = []
        return donnees
