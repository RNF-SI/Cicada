"""
Page super-admin « Référentiels » (#777) : l'état et les passages de version de
chaque référentiel — types d'action (Gestref), PressRef, TaxRef, HabRef —,
distincts de la mise à jour de l'application.

- `GET  /api/plans/referentiels/admin/` : versions en service, versions
  disponibles (dossiers livrés), passage en cours et sa progression ;
- `POST /api/plans/referentiels/admin/<ref>/simuler|appliquer|annuler/` :
  `{version, sans_email?}`. Rien ne se fait au démarrage : seul ce geste (ou la
  commande `passage_referentiel`) change les données d'une instance ;
- `GET  /api/plans/referentiels/admin/<ref>/attente/` (#921) : par plan, ce
  qui attend encore le choix d'un référent, et qui en est prévenu ;
- `POST /api/plans/referentiels/admin/<ref>/relancer/` (#921) : `{plan?}`, une
  notification avec e-mail par destinataire.
"""
import json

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
from .referentiels import moteur

TYPES_ACTION = 'TYPE_ACTION'


def _resume_version(meta: dict) -> dict:
    """Ce que la page affiche d'une version livrée. `tables` : les versions de
    départ pour lesquelles une table de correspondance existe (une version se
    rejoint depuis plusieurs — Gestref V1 depuis Eden 62 ou depuis la bêta) ;
    `depuis` les nomme toutes."""
    tables = list(meta.get('tables') or {}) or [meta.get('depuis')]
    return {'code': meta.get('code'), 'libelle': meta.get('libelle'),
            'depuis': ', '.join(t for t in tables if t), 'tables': tables}


def _versions_types_action() -> list[dict]:
    out = []
    dossier = ra.DOSSIER_REFERENTIELS
    for p in sorted(dossier.iterdir()) if dossier.is_dir() else []:
        f = p / 'version.json'
        if f.exists():
            meta = json.loads(f.read_text(encoding='utf-8'))
            out.append({'nom': p.name, **_resume_version(meta)})
    return out


def _versions_generiques(ref) -> list[dict]:
    out = []
    for nom in moteur.versions_disponibles(ref):
        meta = json.loads((moteur.DOSSIER_VERSIONS / ref.dossier / nom / 'version.json')
                          .read_text(encoding='utf-8'))
        out.append({'nom': nom, **_resume_version(meta)})
    return out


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
    courante = ra.version_courante()
    code_ta = courante.code if courante else ra.VERSION_INITIALE
    libelle_ta = courante.libelle if courante else ra.LIBELLE_INITIAL
    lignes.append({
        'code': TYPES_ACTION, 'libelle': "Types d'action (Gestref)",
        'en_service': {'code': code_ta, 'libelle': libelle_ta},
        'versions': [_etat_version(v, code_ta) for v in _versions_types_action()],
        'passage': _progression(_passage_courant(TYPES_ACTION)),
    })
    for ref in moteur.REFERENTIELS.values():
        code, libelle = moteur.version_en_service(ref)
        lignes.append({
            'code': ref.code, 'libelle': ref.libelle,
            'charge': _charge(ref.code),
            'en_service': {'code': code, 'libelle': libelle},
            'versions': [_etat_version(v, code) for v in _versions_generiques(ref)],
            'passage': _progression(_passage_courant(ref.code)),
        })
    return lignes


class EtatReferentielsView(APIView):
    permission_classes = [IsAuthenticated, IsSuperAdmin]

    @extend_schema(tags=['administration'], summary="Référentiels : versions et passages (#777)",
                   responses={200: OpenApiResponse(description="Liste des référentiels")})
    def get(self, request):
        return Response({'referentiels': etat()})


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
