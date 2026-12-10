"""
Page super-admin « Référentiels » (#777) : l'état et les passages de version de
chaque référentiel — types d'action (Gestref), PressRef, TaxRef, HabRef —,
distincts de la mise à jour de l'application.

- `GET  /api/plans/referentiels/admin/` : versions en service, versions
  disponibles (dossiers livrés), passage en cours et sa progression ;
- `POST /api/plans/referentiels/admin/<ref>/simuler|appliquer|annuler/` :
  `{version, sans_email?}`. Rien ne se fait au démarrage : seul ce geste (ou la
  commande `passage_referentiel`) change les données d'une instance ;
- `GET  /api/plans/referentiels/admin/a-decider/` (#956) : versions livrées
  qui ne sont pas en service (pastille du menu d'administration) ;
- `GET  /api/plans/referentiels/admin/<ref>/attente/` (#921) : par plan, ce
  qui attend encore le choix d'un référent, et qui en est prévenu ;
- `POST /api/plans/referentiels/admin/<ref>/relancer/` (#921) : `{plan?}`, une
  notification avec e-mail par destinataire.
"""

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsSuperAdmin

from . import referentiel_actions as ra
from .models_referentiel import (
    REFERENTIEL_TYPES_ACTION, PassageReferentielActions, PassageReferentielObjet,
)
from .referentiels import livraison, moteur

TYPES_ACTION = livraison.TYPES_ACTION


def _progression(passage) -> dict | None:
    if passage is None:
        return None
    objets = passage.objets.all()
    if passage.cible.referentiel == REFERENTIEL_TYPES_ACTION:
        objets = objets.filter(operation__isnull=False)
    S = PassageReferentielObjet
    return {
        'id': passage.pk, 'depuis': passage.source.libelle, 'vers': passage.cible.libelle,
        'vers_code': passage.cible.code, 'date': passage.date_application,
        'a_actualiser': objets.filter(statut=S.STATUT_A_ACTUALISER).count(),
        'automatiques': objets.filter(statut=S.STATUT_APPLIQUE).count(),
        'actualises': objets.filter(statut=S.STATUT_ACTUALISE).count(),
    }


def _passage_courant(code):
    return (PassageReferentielActions.objects
            .filter(statut=PassageReferentielActions.STATUT_APPLIQUE, cible__courante=True,
                    cible__referentiel=code)
            .select_related('source', 'cible').first())


def _etat_version(v: dict, en_service: str) -> dict:
    """#791 — toute version autre que celle en service s'applique ; elle passe
    sans table de correspondance si aucune n'est livrée pour la version en
    service (`sans_table`)."""
    return {**v, 'applicable': v['code'] != en_service, 'en_service': v['code'] == en_service,
            'sans_table': v['code'] != en_service and en_service not in v['tables']}


def _charge(code) -> bool:
    """#854 — TaxRef et HabRef sont chargés au démarrage, depuis Internet : un
    téléchargement en échec laisse l'application sans eux (autocomplétion vide),
    avec pour seule trace une ligne du journal du conteneur. La page le dit."""
    if code == 'TAXREF':
        from apps.taxonomy.models import Taxref
        return Taxref.objects.exists()
    if code == 'HABREF':
        from apps.habitats.models import Habref
        return Habref.objects.exists()
    return True


def etat() -> list[dict]:
    lignes = []
    for code, libelle, (code_vs, libelle_vs), versions in livraison.referentiels():
        ligne = {'code': code, 'libelle': libelle}
        if code != TYPES_ACTION:
            ligne['charge'] = _charge(code)
        lignes.append({
            **ligne,
            'en_service': {'code': code_vs, 'libelle': libelle_vs},
            'versions': [_etat_version(v, code_vs) for v in versions],
            'passage': _progression(_passage_courant(code)),
        })
    return lignes


class EtatReferentielsView(APIView):
    permission_classes = [IsAuthenticated, IsSuperAdmin]

    @extend_schema(tags=['administration'], summary="Référentiels : versions et passages (#777)",
                   responses={200: OpenApiResponse(description="Liste des référentiels")})
    def get(self, request):
        return Response({'referentiels': etat()})


class VersionsADeciderView(APIView):
    """#956 — versions livrées qui ne sont pas en service : pastille du menu
    d'administration. Léger (aucun comptage de passage), appelé à l'ouverture
    de l'administration."""
    permission_classes = [IsAuthenticated, IsSuperAdmin]

    @extend_schema(tags=['administration'],
                   summary="Référentiels : versions livrées en attente de décision (#956)",
                   responses={200: OpenApiResponse(description="`total` et `versions` (référentiel, "
                                                               "code, libellé)")})
    def get(self, request):
        versions = livraison.versions_a_decider()
        return Response({'total': len(versions), 'versions': versions})


class PassageDemandeSerializer(serializers.Serializer):
    version = serializers.CharField()
    sans_email = serializers.BooleanField(required=False, default=False)


def _simuler(code, nom):
    if code == TYPES_ACTION:
        return ra.simuler(ra.charger_version(nom))
    ref = moteur.referentiel(code)
    return moteur.simuler(ref, moteur.charger(ref, nom))


def _appliquer(code, nom, sans_email):
    if code == TYPES_ACTION:
        return ra.appliquer(ra.charger_version(nom), envoyer_email=not sans_email)
    ref = moteur.referentiel(code)
    return moteur.appliquer(ref, moteur.charger(ref, nom), envoyer_email=not sans_email)


def _annuler(code, nom):
    if code == TYPES_ACTION:
        return ra.annuler(ra.charger_version(nom))
    ref = moteur.referentiel(code)
    return moteur.annuler(ref, moteur.charger(ref, nom))


ERREURS = (ra.ReferentielErreur, moteur.ReferentielErreur)


def _en_attente(code):
    """(passage en service, lignes « à actualiser ») d'un référentiel ;
    (None, None) sans passage. KeyError : référentiel inconnu."""
    S = PassageReferentielObjet
    if code == TYPES_ACTION:
        passage = ra.passage_en_service()
        objets = passage.objets.filter(operation__isnull=False) if passage else None
    else:
        r = moteur.referentiel(code)
        passage = _passage_courant(code)
        objets = moteur.objets_courants(r) if passage else None
    if passage is None:
        return None, None
    return passage, objets.filter(statut=S.STATUT_A_ACTUALISER)


class PlanEnAttenteSerializer(serializers.Serializer):
    id_pg = serializers.IntegerField(allow_null=True)
    nom = serializers.CharField(allow_null=True)
    slug = serializers.CharField(allow_null=True)
    statut = serializers.CharField(allow_null=True)
    en_attente = serializers.IntegerField()
    destinataires = serializers.ListField(child=serializers.CharField())
    sans_destinataire = serializers.BooleanField()


class AttenteReponseSerializer(serializers.Serializer):
    passage = serializers.JSONField(allow_null=True)
    total = serializers.IntegerField()
    plans = PlanEnAttenteSerializer(many=True)


class AttenteReferentielView(APIView):
    """#921 — vue de suivi : ce qui attend encore un choix, plan par plan."""

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    @extend_schema(tags=['administration'], summary="Référentiels : éléments en attente, par plan (#921)",
                   responses={200: AttenteReponseSerializer,
                              404: OpenApiResponse(description="Référentiel inconnu")})
    def get(self, request, code):
        try:
            passage, objets = _en_attente(code.upper())
        except (KeyError, *ERREURS):
            return Response({'detail': "Référentiel inconnu."}, status=status.HTTP_404_NOT_FOUND)
        if passage is None:
            return Response({'passage': None, 'total': 0, 'plans': []})
        plans = ra.attente_par_plan(objets)
        return Response({
            'passage': {'id': passage.pk, 'depuis': passage.source.libelle,
                        'vers': passage.cible.libelle, 'date': passage.date_application},
            'total': sum(p['en_attente'] for p in plans),
            'plans': plans,
        })


class RelanceDemandeSerializer(serializers.Serializer):
    plan = serializers.IntegerField(required=False, allow_null=True)


class RelanceReponseSerializer(serializers.Serializer):
    destinataires = serializers.IntegerField()


class RelancerReferentsView(APIView):
    """#921 — « Relancer les référents » d'un référentiel (ou d'un plan)."""

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    @extend_schema(tags=['administration'], summary="Référentiels : relancer les référents (#921)",
                   request=RelanceDemandeSerializer,
                   responses={200: RelanceReponseSerializer,
                              404: OpenApiResponse(description="Référentiel inconnu")})
    def post(self, request, code):
        data = RelanceDemandeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        code = code.upper()
        try:
            passage, objets = _en_attente(code)
        except (KeyError, *ERREURS):
            return Response({'detail': "Référentiel inconnu."}, status=status.HTTP_404_NOT_FOUND)
        if passage is None:
            return Response({'destinataires': 0})
        if data.validated_data.get('plan'):
            objets = objets.filter(plan_id=data.validated_data['plan'])
        if code == TYPES_ACTION:
            n = ra.relancer_referents(passage, objets, titre="Rappel : types d'action à actualiser")
        else:
            libelle = moteur.referentiel(code).libelle
            n = ra.relancer_referents(
                passage, objets, titre=f"Rappel : {libelle}, éléments à actualiser",
                quoi="élément(s)", attente="le choix de leur nouveau code", sujet=f"{libelle} — ")
        return Response({'destinataires': n})


class PassageReferentielView(APIView):
    """`action` : simuler | appliquer | annuler."""

    permission_classes = [IsAuthenticated, IsSuperAdmin]

    @extend_schema(tags=['administration'], summary="Simuler, appliquer ou annuler un passage (#777)",
                   request=PassageDemandeSerializer,
                   responses={200: OpenApiResponse(description="Rapport de simulation ou passage"),
                              400: OpenApiResponse(description="Version inutilisable ou incohérente")})
    def post(self, request, code, action):
        data = PassageDemandeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        nom, code = data.validated_data['version'], code.upper()
        try:
            if action == 'simuler':
                return Response({'rapport': _simuler(code, nom)})
            if action == 'appliquer':
                passage = _appliquer(code, nom, data.validated_data['sans_email'])
            elif action == 'annuler':
                passage = _annuler(code, nom)
            else:
                return Response({'detail': "Action inconnue."}, status=status.HTTP_404_NOT_FOUND)
        except ERREURS as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'passage': {'id': passage.pk, 'resume': passage.resume,
                                     'statut': passage.statut},
                         'referentiels': etat()})
