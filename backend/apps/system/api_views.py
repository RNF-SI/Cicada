"""
API vues pour les infos système (version, mise à jour).
Accessibles via JWT, réservées au super_admin.
"""
import json
from pathlib import Path

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.views import APIView
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework import status

from config.version import __version__
from rest_framework.permissions import AllowAny, IsAuthenticated

from apps.core.models import SiteConfiguration

from apps.users.permissions import IsSuperAdmin

from . import nouveautes


# Fichiers d'échange avec l'hôte (dossier /var/lib/cicada/updates du serveur,
# monté ici sous /var/lib/cicada) : écrits par cicada-heartbeat et cicada-updater,
# lus par l'application ; le déclencheur est écrit par l'application.
UPDATE_AVAILABLE_FILE = Path("/var/lib/cicada/update_available.json")
UPDATE_TRIGGER_FILE = Path("/var/lib/cicada/update_trigger.json")
UPDATE_RESULT_FILE = Path("/var/lib/cicada/update_result.json")
# Déposé par le bouton « Vérifier les mises à jour » : cicada-heartbeat-check.path
# lance alors le heartbeat sur l'hôte, qui le supprime en démarrant.
CHECK_TRIGGER_FILE = Path("/var/lib/cicada/check_trigger.json")
# #796 — résumé des sauvegardes, écrit par cicada-backup / cicada-update sur
# l'hôte (les sauvegardes elles-mêmes restent dans un dossier réservé à root).
BACKUPS_FILE = Path("/var/lib/cicada/backups.json")


def _read_json(path: Path):
    """Contenu JSON du fichier, ou None s'il est absent ou illisible."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _version_key(version):
    """« 0.1.51 » → (0, 1, 51) ; None si ce n'est pas un numéro de version."""
    try:
        return tuple(int(part) for part in str(version).split('.'))
    except (TypeError, ValueError):
        return None


#: #845 — au-delà, la page signale qu'aucune sauvegarde n'a réussi.
SAUVEGARDE_ALERTE_HEURES = 48


def _date(valeur):
    from datetime import datetime
    try:
        d = datetime.fromisoformat(valeur)
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.astimezone()


def alerte_sauvegarde(sauvegardes, maintenant=None):
    """#845 — Alerte de la page d'administration sur les sauvegardes, ou None.

    ``echec`` : la dernière tentative (de nuit, d'avant mise à jour ou manuelle)
    a échoué — sa cause est rendue. ``ancienne`` : la dernière sauvegarde
    réussie date de plus de 48 h, ce que rien d'autre ne trahit quand la
    sauvegarde a été tuée sans rien écrire. Rien tant qu'aucune sauvegarde
    n'est connue (instance de développement, pas encore installée).
    """
    from datetime import datetime
    if not sauvegardes:
        return None
    tentative = sauvegardes.get('derniere_tentative') or {}
    derniere = _date((sauvegardes.get('derniere') or {}).get('date'))
    if tentative.get('ok') is False:
        return {'code': 'echec', 'date': tentative.get('date'), 'erreur': tentative.get('erreur'),
                'derniere_reussie': derniere.isoformat() if derniere else None}
    if derniere is None:
        return None
    maintenant = maintenant or datetime.now().astimezone()
    heures = int((maintenant - derniere).total_seconds() // 3600)
    if heures >= SAUVEGARDE_ALERTE_HEURES:
        return {'code': 'ancienne', 'heures': heures, 'derniere_reussie': derniere.isoformat()}
    return None


def _alerte_taches():
    from . import supervision
    return supervision.alerte_taches(ping=supervision.worker_repond)


def version_disponible(announced=None):
    """
    Version installée, version annoncée et « plus récente ? ».

    La version installée est celle de l'application elle-même (``__version__``),
    pas celle notée par le dernier heartbeat : juste après une mise à jour, le
    heartbeat n'est pas encore passé et son fichier dit encore l'ancienne
    version. La mise à jour n'est « disponible » que si la version annoncée est
    plus récente que celle qui tourne. Lu par la page, la pastille du menu et
    l'annonce aux super admins (#957).
    """
    if announced is None:
        announced = _read_json(UPDATE_AVAILABLE_FILE) or {}
    current = __version__ if __version__ != "0.0.0" else announced.get('current_version', __version__)
    latest = announced.get('latest_version')
    latest_key, current_key = _version_key(latest), _version_key(current)
    if latest_key and current_key:
        update_available = latest_key > current_key
    else:
        update_available = bool(announced.get('update_available', False))
    return {'current_version': current, 'update_available': update_available, 'latest_version': latest}


def get_update_info():
    """État de la mise à jour, vu par la page d'administration."""
    announced = _read_json(UPDATE_AVAILABLE_FILE) or {}
    disponible = version_disponible(announced)
    a_installer = disponible['latest_version'] if disponible['update_available'] else None
    return {
        **disponible,
        # #974 — résumé de la version disponible, rédigé par RNF : l'API de
        # suivi le lit dans son clone du dépôt et le heartbeat l'écrit ici
        # (absent d'un suivi d'avant #974 : la page dit alors seulement le lien).
        'latest_summary': nouveautes.resume_recu(announced.get('latest_summary')) if a_installer else None,
        'latest_release_url': nouveautes.lien(a_installer),
        'last_check': announced.get('last_check'),
        # Échec de la dernière interrogation de l'API de suivi (réseau, jeton…),
        # effacé par la suivante qui réussit
        'last_check_error': announced.get('last_check_error'),
        # Vérification demandée par le bouton, pas encore prise par le heartbeat
        'check_pending': CHECK_TRIGGER_FILE.exists(),
        # Déclencheur déposé par le bouton et pas encore consommé par l'updater
        'update_pending': UPDATE_TRIGGER_FILE.exists(),
        # Dernière mise à jour : success, version, timestamp, error, et depuis
        # #796 statut (reussie, annulee, echec_retour_fait, echec_sans_retour,
        # retour_demande #800), origine, depart, cible, retour_arriere,
        # sauvegarde, journal, commande
        'last_update': _read_json(UPDATE_RESULT_FILE),
        # Dernière sauvegarde de l'instance et nombre conservé (#796)
        'last_backup': (sauvegardes := _read_json(BACKUPS_FILE)),
        # #845 — échec de la dernière sauvegarde, ou plus de 48 h sans réussite
        'backup_alert': alerte_sauvegarde(sauvegardes),
        # #844 — worker Celery ou beat arrêté depuis plus de 15 minutes
        'taches_alerte': _alerte_taches(),
    }


TAG = 'system'

REPONSE_401 = OpenApiResponse(description="Authentification requise.")
REPONSE_403 = OpenApiResponse(description="Réservé au super administrateur.")

ERREUR_SYSTEME = inline_serializer('SystemErreur', fields={
    'error': serializers.CharField(),
})

ETAT_MISE_A_JOUR = inline_serializer('SystemVersion', fields={
    'current_version': serializers.CharField(
        help_text="Version de l'application qui tourne."),
    'update_available': serializers.BooleanField(
        help_text="Vrai si la version annoncée est plus récente que l'installée."),
    'latest_version': serializers.CharField(
        allow_null=True, help_text="Dernière version annoncée par le dépôt."),
    'latest_summary': serializers.CharField(
        allow_null=True,
        help_text="#974 — résumé, pour les utilisateurs, de la version disponible (texte Markdown à puces, "
                  "transmis par l'API de suivi), ou nul : à jour, ou suivi qui ne le transmet pas."),
    'latest_release_url': serializers.CharField(
        allow_null=True, help_text="#974 — notes détaillées de la version disponible (release GitHub)."),
    'last_check': serializers.CharField(
        allow_null=True, help_text="Horodatage du dernier passage du heartbeat."),
    'update_pending': serializers.BooleanField(
        help_text="Un déclencheur a été déposé et n'est pas encore consommé par "
                  "cicada-updater."),
    'last_check_error': serializers.CharField(
        allow_null=True, help_text="Échec de la dernière interrogation de l'API de suivi."),
    'check_pending': serializers.BooleanField(
        help_text="Vérification demandée, pas encore prise en charge par l'hôte."),
    'last_update': serializers.DictField(
        allow_null=True,
        help_text="Résultat de la dernière mise à jour, ou nul : `success`, `version`, `timestamp`, "
                  "`error` (cause lisible), `statut` (`reussie`, `a_jour`, `annulee` — rien n'a changé —, "
                  "`echec_retour_fait` — version précédente et base d'avant rétablies —, "
                  "`echec_sans_retour` — application arrêtée, reprise par `commande` —, `retour_demande` — "
                  "retour à la version d'avant voulu par l'administrateur, pas un échec), `origine` (`bouton`, "
                  "`commande`, `paquet`, `reprise`, `retour_version` — retour à la version d'une sauvegarde), `depart`, "
                  "`cible`, `retour_arriere`, `sauvegarde`, `journal`, `avertissement` (service déjà en "
                  "échec avant la mise à jour, toujours en échec après)."),
    'last_backup': serializers.DictField(
        allow_null=True,
        help_text="Sauvegardes de l'instance (`nombre`, `dossier`, `place_totale` — #922, place "
                  "réellement occupée sur le disque, fichiers partagés comptés une fois —, `derniere` : "
                  "`nom`, `date`, `raison`, `version`, `taille` (contenu), `place` (ce qu'elle ajoute "
                  "sur le disque) ; `derniere_tentative` : `date`, `raison`, `ok`, `erreur`), ou nul si "
                  "aucune n'est connue."),
    'taches_alerte': serializers.DictField(
        allow_null=True,
        help_text="#844 — tâches de fond arrêtées, ou nul : `code` `worker` (le worker Celery ne "
                  "répond pas) ou `beat` (plus rien n'est programmé), `depuis` (dernier passage "
                  "d'une tâche programmée), `minutes`."),
    'backup_alert': serializers.DictField(
        allow_null=True,
        help_text="#845 — alerte sur les sauvegardes, ou nul : `code` `echec` (dernière tentative "
                  "en échec, `date`, `erreur`) ou `ancienne` (dernière réussie il y a `heures` ≥ 48 h) ; "
                  "`derniere_reussie`."),
})


class SystemVersionView(APIView):
    """
    GET /api/system/version/
    Retourne la version actuelle et, le cas échéant, la dernière version disponible.
    Super admin uniquement.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(
        operation_id='system_version_retrieve',
        summary="Version installée et état de la mise à jour",
        description=(
            "Version courante, dernière version annoncée par le dépôt APT (via "
            "cicada-heartbeat), déclencheur en attente et résultat de la dernière "
            "mise à jour. Réservé au super administrateur."
        ),
        responses={200: ETAT_MISE_A_JOUR, 401: REPONSE_401, 403: REPONSE_403},
        tags=[TAG],
    )
    def get(self, request: Request) -> Response:
        return Response(get_update_info())


class SystemMiseAJourDisponibleView(APIView):
    """
    GET /api/system/mise-a-jour-disponible/
    #957 — pastille « Mise à jour » du menu d'administration : la seule
    comparaison des versions, sans le contrôle du worker ni les sauvegardes de
    `version/`. Super admin uniquement.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(
        operation_id='system_mise_a_jour_disponible_retrieve',
        summary="Une version plus récente est-elle publiée ?",
        description="Version installée, dernière version annoncée par cicada-heartbeat, et si elle est "
                    "plus récente (#957). Réservé au super administrateur.",
        responses={
            200: inline_serializer('SystemMiseAJourDisponible', fields={
                'current_version': serializers.CharField(),
                'update_available': serializers.BooleanField(),
                'latest_version': serializers.CharField(allow_null=True),
            }),
            401: REPONSE_401, 403: REPONSE_403,
        },
        tags=[TAG],
    )
    def get(self, request: Request) -> Response:
        return Response(version_disponible())


class SystemAppVersionView(APIView):
    """
    GET /api/system/app-version/
    Version de l'application, pour l'afficher dans l'administration (#646).

    Endpoint distinct de SystemVersionView : celle-ci reste réservée au super
    admin car elle porte aussi l'état de mise à jour, en pendant du bouton qui
    la déclenche. Le pied de la sidebar d'administration, lui, est vu par le
    référent et l'admin organisme — d'où une réponse limitée à la version.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='system_app_version_retrieve',
        summary="Version de l'application",
        description="Numéro de version seul, pour tout utilisateur connecté (#646).",
        responses={
            200: inline_serializer('SystemAppVersion', fields={
                'version': serializers.CharField(),
            }),
            401: REPONSE_401,
        },
        tags=[TAG],
    )
    def get(self, request: Request) -> Response:
        return Response({'version': __version__})


NOUVEAUTES = inline_serializer('SystemNouveautes', fields={
    'version_en_service': serializers.CharField(help_text="Version de l'application qui tourne."),
    'a_voir': serializers.BooleanField(
        help_text="Le compte n'a pas encore vu les nouveautés de la version en service "
                  "(bandeau « Quoi de neuf »)."),
    'versions': inline_serializer('SystemNouveautesVersion', many=True, fields={
        'version': serializers.CharField(),
        'resume': serializers.CharField(
            allow_null=True,
            help_text="Résumé pour les utilisateurs (Markdown à puces), ou nul : rien de visible "
                      "(« Corrections et améliorations de stabilité »)."),
        'lien': serializers.CharField(help_text="Notes détaillées (release GitHub)."),
    }, help_text="Les dernières versions installées, la plus récente (celle en service) en tête."),
})


class SystemNouveautesView(APIView):
    """
    GET /api/system/nouveautes/
    #974 — page « Nouveautés » et bandeau « Quoi de neuf » : résumés livrés
    avec le code, sans réseau. Tout compte connecté.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='system_nouveautes_retrieve',
        summary="Nouveautés des dernières versions",
        description="Résumés, pour les utilisateurs, des dernières versions installées (livrés avec le "
                    "code), et si le compte a déjà vu ceux de la version en service (#974).",
        responses={200: NOUVEAUTES, 401: REPONSE_401},
        tags=[TAG],
    )
    def get(self, request: Request) -> Response:
        return Response({
            'version_en_service': nouveautes.__version__,
            'a_voir': nouveautes.a_voir(request.user),
            'versions': nouveautes.versions(),
        })


class SystemNouveautesVuesView(APIView):
    """
    POST /api/system/nouveautes/vues/
    #974 — le compte a vu les nouveautés de la version en service : le bandeau
    « Quoi de neuf » ne revient qu'à la version suivante.
    """
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='system_nouveautes_vues_create',
        summary="Nouveautés vues",
        description="Retient que le compte a vu les nouveautés de la version en service (#974).",
        request=None,
        responses={204: OpenApiResponse(description="Retenu."), 401: REPONSE_401},
        tags=[TAG],
    )
    def post(self, request: Request) -> Response:
        nouveautes.marquer_vues(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SystemCheckUpdateView(APIView):
    """
    POST /api/system/check-update/
    Demande à l'hôte d'interroger l'API de suivi tout de suite, sans attendre
    le heartbeat de la nuit. L'application n'a pas le jeton d'instance (il
    reste sur l'hôte, lisible par root seul) : elle dépose un déclencheur, que
    cicada-heartbeat-check.path transforme en passage de cicada-heartbeat.
    Super admin uniquement.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(
        operation_id='system_check_update_create',
        summary="Vérifier les mises à jour maintenant",
        description=(
            "Dépose le déclencheur lu par cicada-heartbeat-check.path sur l'hôte, "
            "qui interroge l'API de suivi dans les secondes qui suivent. Le résultat "
            "se lit ensuite sur GET /api/system/version/ (`check_pending` repasse à "
            "faux). Réservé au super administrateur."
        ),
        request=None,
        responses={
            200: inline_serializer('SystemCheckUpdateReponse', fields={
                'success': serializers.BooleanField(),
            }),
            401: REPONSE_401,
            403: REPONSE_403,
            500: OpenApiResponse(ERREUR_SYSTEME,
                                 description="Impossible d'écrire le déclencheur."),
        },
        tags=[TAG],
    )
    def post(self, request: Request) -> Response:
        try:
            CHECK_TRIGGER_FILE.write_text(json.dumps({'requested_by': request.user.email}))
        except OSError as e:
            return Response(
                {'error': f'Impossible d\'écrire le déclencheur: {e}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        return Response({'success': True})


class SystemTriggerUpdateView(APIView):
    """
    POST /api/system/trigger-update/
    Body: { "version": "0.1.13" }
    Crée le fichier trigger pour que cicada-updater effectue la mise à jour.
    Super admin uniquement.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(
        operation_id='system_trigger_update_create',
        summary="Programmer une mise à jour",
        description=(
            "Dépose le fichier déclencheur lu par cicada-updater sur l'hôte, qui "
            "effectue la mise à jour vers la version demandée dans les instants "
            "qui suivent. Réservé au super administrateur."
        ),
        request=inline_serializer('SystemTriggerUpdateRequete', fields={
            'version': serializers.CharField(help_text="Version cible, ex. `0.1.56`."),
        }),
        responses={
            200: inline_serializer('SystemTriggerUpdateReponse', fields={
                'success': serializers.BooleanField(),
                'message': serializers.CharField(),
            }),
            400: OpenApiResponse(ERREUR_SYSTEME, description="Version manquante."),
            401: REPONSE_401,
            403: REPONSE_403,
            409: OpenApiResponse(ERREUR_SYSTEME,
                                 description="Une mise à jour est déjà programmée, ou la version "
                                             "demandée est déjà en service."),
            500: OpenApiResponse(ERREUR_SYSTEME,
                                 description="Impossible d'écrire le déclencheur."),
        },
        tags=[TAG],
    )
    def post(self, request: Request) -> Response:
        version = request.data.get('version') if isinstance(request.data, dict) else None
        if not version:
            return Response(
                {'error': 'Version requise'},
                status=status.HTTP_400_BAD_REQUEST
            )
        # Une seule demande à la fois, et jamais la version qui tourne déjà : une
        # deuxième demande (second onglet, page rechargée pendant la coupure)
        # relançait l'updater juste après la mise à jour, et son « déjà à jour »
        # remplaçait le compte rendu de la vraie mise à jour sur cette page.
        if UPDATE_TRIGGER_FILE.exists():
            return Response(
                {'error': 'Une mise à jour est déjà programmée.'},
                status=status.HTTP_409_CONFLICT
            )
        if str(version) == __version__:
            return Response(
                {'error': f'CICADA {version} est déjà en service.'},
                status=status.HTTP_409_CONFLICT
            )
        trigger_file = UPDATE_TRIGGER_FILE
        try:
            trigger_file.write_text(json.dumps({
                'version': version,
                'requested_by': request.user.email,
            }))
        except OSError as e:
            return Response(
                {'error': f'Impossible d\'écrire le trigger: {e}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        # #938 — chaque écran ouvert affiche « mise à jour en cours ».
        from . import annonce
        annonce.lancer(request.user)
        return Response({
            'success': True,
            'message': f'Mise à jour vers {version} programmée. Elle sera effectuée dans quelques instants.',
        })


# ---------------------------------------------------------------------------
# #938 — Annonce d'une mise à jour à tous les utilisateurs
# ---------------------------------------------------------------------------

ANNONCE = inline_serializer('SystemAnnonce', fields={
    'debut': serializers.DateTimeField(),
    'fin': serializers.DateTimeField(help_text="Début + durée prévue."),
    'duree_minutes': serializers.IntegerField(),
    'message': serializers.CharField(allow_blank=True),
    'commencee': serializers.BooleanField(help_text="L'heure annoncée est passée."),
})

ETAT_ANNONCE = inline_serializer('SystemAnnonceEtat', fields={
    'annonce': ANNONCE,
    'version': serializers.CharField(
        help_text="Version qui tourne : un écran ouvert la compare à celle qu'il a vue au "
                  "chargement pour savoir que la mise à jour est faite."),
    'mise_a_jour_lancee': serializers.BooleanField(
        help_text="Le super admin a lancé la mise à jour, l'hôte ne l'a pas encore prise."),
})


def _etat_annonce():
    from . import annonce
    resultat = _read_json(UPDATE_RESULT_FILE) or {}
    return {
        'annonce': annonce.annonce(fin_constatee=_date(resultat.get('timestamp'))),
        'version': __version__,
        'mise_a_jour_lancee': UPDATE_TRIGGER_FILE.exists(),
    }


class SystemAnnonceView(APIView):
    """
    GET /api/system/annonce/
    Annonce de mise à jour en vigueur, pour le bandeau de chaque écran (#938).

    Public, y compris la page de connexion. Sans authentification (un jeton
    périmé ne doit pas faire échouer l'appel, que chaque onglet répète) et
    sans limite de débit (même raison que /api/health/ : chaque onglet
    l'interroge, et la limite des appels anonymes est partagée par adresse).
    """
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    @extend_schema(
        operation_id='system_annonce_retrieve',
        summary="Annonce de mise à jour",
        description="Annonce en vigueur (`annonce` nulle sinon), version en service et mise à "
                    "jour lancée. Public, sans limite de débit (#938).",
        auth=[],
        responses={200: ETAT_ANNONCE},
        tags=[TAG],
    )
    def get(self, request: Request) -> Response:
        return Response(_etat_annonce())


class AnnonceDemandeSerializer(serializers.Serializer):
    debut = serializers.DateTimeField()
    duree_minutes = serializers.IntegerField(min_value=1, max_value=240)
    message = serializers.CharField(required=False, allow_blank=True, max_length=1000, default='')
    notifier = serializers.BooleanField(
        required=False, default=False,
        help_text="Notification dans l'application à chaque compte actif.")
    email = serializers.BooleanField(
        required=False, default=False,
        help_text="Avec `notifier` : la notification part aussi par e-mail.")

    def validate_debut(self, value):
        from django.utils import timezone
        from . import annonce
        if value < timezone.now() - annonce.MARGE_PASSE:
            raise serializers.ValidationError("La date annoncée est déjà passée.")
        return value


class SystemAnnonceGestionView(APIView):
    """
    GET / PUT / DELETE /api/system/annonce/gestion/
    Annoncer une mise à jour, la retirer (#938). Super admin uniquement.
    """
    permission_classes = [IsSuperAdmin]

    def _reponse(self, request, **extra):
        from . import annonce
        return Response({
            **_etat_annonce(),
            'notifiee': SiteConfiguration.get_instance().maintenance_notifiee,
            'utilisateurs_actifs': annonce.utilisateurs_actifs(exclure=request.user),
            **extra,
        })

    @extend_schema(
        operation_id='system_annonce_gestion_retrieve',
        summary="Annonce de mise à jour (gestion)",
        description="État de l'annonce, et nombre de personnes passées sur CICADA dans les 15 "
                    "dernières minutes (hors soi). Réservé au super administrateur.",
        responses={200: OpenApiResponse(description="État de l'annonce"), 401: REPONSE_401,
                   403: REPONSE_403},
        tags=[TAG],
    )
    def get(self, request: Request) -> Response:
        return self._reponse(request)

    @extend_schema(
        operation_id='system_annonce_gestion_update',
        summary="Annoncer une mise à jour",
        description="Pose ou remplace l'annonce ; avec `notifier`, une notification part à chaque "
                    "compte actif (et un e-mail avec `email`). Réservé au super administrateur.",
        request=AnnonceDemandeSerializer,
        responses={200: OpenApiResponse(description="État de l'annonce, `notifies`"),
                   400: OpenApiResponse(description="Date passée, durée hors de 1 à 240 minutes"),
                   401: REPONSE_401, 403: REPONSE_403},
        tags=[TAG],
    )
    def put(self, request: Request) -> Response:
        from . import annonce
        data = AnnonceDemandeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        resultat = annonce.publier(
            request.user, debut=v['debut'], duree_minutes=v['duree_minutes'],
            message=v.get('message', ''), notifier=v['notifier'],
            email=v['notifier'] and v['email'])
        return self._reponse(request, notifies=resultat['notifies'])

    @extend_schema(
        operation_id='system_annonce_gestion_destroy',
        summary="Retirer l'annonce de mise à jour",
        description="Retire l'annonce ; si elle avait été notifiée et n'a pas commencé, chacun "
                    "est prévenu de l'annulation (sans e-mail).",
        request=None,
        responses={200: OpenApiResponse(description="État de l'annonce, `notifies`"),
                   401: REPONSE_401, 403: REPONSE_403},
        tags=[TAG],
    )
    def delete(self, request: Request) -> Response:
        from . import annonce
        n = annonce.retirer(request.user)
        return self._reponse(request, notifies=n)


# ---------------------------------------------------------------------------
# Déclaration de la structure auprès du service de suivi RNF
# ---------------------------------------------------------------------------

ETAT_DECLARATION = inline_serializer('SystemDeclaration', fields={
    'disponible': serializers.BooleanField(
        help_text="Faux si l'instance n'a pas de jeton de suivi, ou si le suivi ne répond pas."),
    'raison': serializers.CharField(
        allow_null=True, help_text="`jeton_absent` ou `suivi_indisponible` quand `disponible` est faux."),
    'declaree': serializers.BooleanField(
        help_text="Le service de suivi connaît le nom de l'organisme."),
    'structure': serializers.CharField(allow_blank=True, help_text="Nom de l'organisme connu du suivi."),
    'contact_autorise': serializers.BooleanField(
        help_text="Une personne à prévenir est enregistrée au suivi, avec son accord."),
    'contact_nom': serializers.CharField(allow_blank=True),
    'contact_email': serializers.CharField(allow_blank=True),
    'proposition': inline_serializer('SystemDeclarationProposition', fields={
        'structure': serializers.CharField(allow_blank=True, help_text="Nom de l'instance, s'il est réglé."),
        'contact_nom': serializers.CharField(allow_blank=True, help_text="Nom du compte connecté."),
        'contact_email': serializers.CharField(allow_blank=True, help_text="Adresse du compte connecté."),
    }),
})

ERREUR_DECLARATION = inline_serializer('SystemDeclarationErreur', fields={
    'erreur': serializers.CharField(
        help_text="`jeton_absent`, `suivi_indisponible`, `instance_refusee`, `declaration_refusee` "
                  "ou `declaration_non_enregistree`."),
    'detail': serializers.CharField(),
})


class DeclarationDemandeSerializer(serializers.Serializer):
    structure = serializers.CharField(max_length=200, help_text="Nom de l'organisme qui exploite l'instance.")
    contact_nom = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default='',
        help_text="Personne à prévenir. Facultatif.")
    contact_email = serializers.EmailField(
        required=False, allow_blank=True, default='',
        help_text="Adresse à laquelle RNF peut écrire au sujet de l'instance (mise à jour de sécurité, "
                  "incident). La donner vaut accord pour que RNF conserve ce contact ; vide, le contact "
                  "enregistré est effacé.")

    def validate(self, data):
        if data.get('contact_nom', '').strip() and not data.get('contact_email', '').strip():
            raise serializers.ValidationError(
                {'contact_email': _("Indiquez l'adresse de la personne à prévenir, ou retirez son nom.")})
        return data


class SystemDeclarationView(APIView):
    """
    GET / PUT /api/system/declaration/
    Dire au service de suivi RNF quel organisme exploite l'instance, et qui prévenir.

    Le nom de l'organisme ne désigne pas une personne : le formulaire
    d'installation le demande à tous, et il se corrige ici. La personne à
    prévenir (nom, adresse) est une donnée personnelle : elle ne part qu'avec
    l'accord de l'administrateur, et se retire en enregistrant sans adresse.
    Rien n'est conservé par l'application : l'état se lit au suivi. Super admin
    uniquement.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(
        operation_id='system_declaration_retrieve',
        summary="Déclaration de la structure au service de suivi",
        description="Ce que le service de suivi RNF sait de la structure (organisme, personne à "
                    "prévenir), et les valeurs proposées à la saisie. Réservé au super administrateur.",
        responses={200: ETAT_DECLARATION, 401: REPONSE_401, 403: REPONSE_403},
        tags=[TAG],
    )
    def get(self, request: Request) -> Response:
        from . import declaration
        return Response(declaration.etat(request.user))

    @extend_schema(
        operation_id='system_declaration_update',
        summary="Déclarer la structure au service de suivi",
        description="Transmet au service de suivi RNF le nom de l'organisme et, avec l'accord de "
                    "l'administrateur, une personne à prévenir. Sans adresse de contact, le contact "
                    "enregistré est effacé et le nom de l'organisme gardé. Une instance que le suivi "
                    "ne connaît pas encore y est enregistrée du même geste. Réservé au super "
                    "administrateur.",
        request=DeclarationDemandeSerializer,
        responses={
            200: ETAT_DECLARATION,
            400: OpenApiResponse(description="Nom de l'organisme manquant ou adresse invalide."),
            401: REPONSE_401, 403: REPONSE_403,
            409: OpenApiResponse(ERREUR_DECLARATION,
                                 description="Pas de jeton de suivi, ou instance refusée par le suivi."),
            429: OpenApiResponse(ERREUR_DECLARATION, description="Trop de demandes au suivi."),
            502: OpenApiResponse(ERREUR_DECLARATION,
                                 description="Service de suivi injoignable, ou nom non enregistré."),
        },
        tags=[TAG],
    )
    def put(self, request: Request) -> Response:
        from . import declaration
        demande = DeclarationDemandeSerializer(data=request.data)
        demande.is_valid(raise_exception=True)
        try:
            return Response(declaration.declarer(request.user, **demande.validated_data))
        except declaration.ErreurDeclaration as erreur:
            return Response(erreur.corps(), status=erreur.statut_http)


class SystemDeclarationRappelView(APIView):
    """
    GET /api/system/declaration/rappel/
    Faut-il rappeler au super administrateur d'indiquer son organisme ?

    Vrai seulement si le service de suivi RNF connaît l'instance sans connaître
    l'organisme qui l'exploite — une instance installée avant que le nom soit
    demandé à tous. Faux quand on ne sait pas (pas de jeton, suivi muet). La
    réponse du suivi est gardée en cache : cet appel est fait à chaque
    ouverture de l'application par un super administrateur.
    """
    permission_classes = [IsSuperAdmin]

    @extend_schema(
        operation_id='system_declaration_rappel_retrieve',
        summary="Rappel : organisme à indiquer au service de suivi",
        description="Vrai si le service de suivi RNF connaît l'instance mais pas l'organisme qui "
                    "l'exploite. Faux sans jeton de suivi ou si le suivi ne répond pas. Réservé au "
                    "super administrateur.",
        responses={
            200: inline_serializer('SystemDeclarationRappel', fields={
                'a_declarer': serializers.BooleanField(
                    help_text="Le nom de l'organisme manque au service de suivi."),
            }),
            401: REPONSE_401, 403: REPONSE_403,
        },
        tags=[TAG],
    )
    def get(self, request: Request) -> Response:
        from . import declaration
        return Response({'a_declarer': declaration.organisme_a_declarer()})
