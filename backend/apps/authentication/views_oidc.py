"""
Connexion par un fournisseur d'identité OpenID Connect (Keycloak…) — #690.

Public (page de connexion) :

- ``GET  /api/auth/oidc/<code>/connexion/?suite=/plans`` — redirige vers le fournisseur ;
- ``GET  /api/auth/oidc/<code>/retour/`` — retour du fournisseur : redirige
  vers ``/auth/retour?ticket=…`` (ou ``/auth/login?sso_erreur=…``) ;
- ``POST /api/auth/oidc/ticket/`` — échange le ticket contre la session CICADA.

Application installée (extension QGIS) : ``connexion/?application=<port>&defi=<S256>``,
puis retour sur ``http://127.0.0.1:<port>/?ticket=…`` (ou ``?erreur=…``) et
échange du ticket avec ``verificateur`` au lieu du cookie (`providers.oidc`).

Super administrateur (Administration > Paramètres > Connexion) :

- ``/api/auth/fournisseurs-identite/`` (liste, création, modification, suppression) ;
- ``POST …/<id>/tester/`` ;
- ``PATCH /api/auth/formulaire-mot-de-passe/`` — afficher ou masquer le formulaire
  identifiant / mot de passe de la page de connexion.

Les règles sont dans ``apps.authentication.providers.oidc``.
"""
import logging
from urllib.parse import urlencode

from django.http import HttpResponseRedirect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsSuperAdmin

from . import echecs, journal_connexion, reglages
from .models import CompteFournisseur, FournisseurIdentite
from .providers import oidc, oidc_sites
from .serializers import reponse_connexion
from .throttles import AuthRateThrottle

logger = logging.getLogger(__name__)
TAG = 'auth'


def _actif(code):
    return FournisseurIdentite.objects.filter(code=code, actif=True).first()


def _vers_connexion(erreur):
    """Retour sur la page de connexion, avec la raison (traduite par l'écran)."""
    return HttpResponseRedirect('/auth/login?' + urlencode({'sso_erreur': erreur}))


def _cookie(reponse, nom, valeur, duree):
    from django.conf import settings
    # « Lax » : le cookie d'état revient avec la redirection du fournisseur
    # (navigation de premier niveau), jamais avec une requête d'un autre site.
    reponse.set_cookie(nom, valeur, max_age=duree, path=oidc.CHEMIN_COOKIES, httponly=True,
                       secure=not settings.DEBUG, samesite='Lax')


# --------------------------------------------------------------------------- #
# Public
# --------------------------------------------------------------------------- #

class OidcConnexionView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        operation_id='auth_oidc_connexion', tags=[TAG], auth=[],
        summary="Se connecter avec un fournisseur d'identité",
        description=(
            "Redirige (302) vers le fournisseur. `suite` : page de l'application où revenir. "
            "Application installée : `application` (port d'écoute sur 127.0.0.1) et `defi` "
            "(défi PKCE S256 de son vérificateur) — le ticket lui sera remis sur la boucle locale."
        ),
        parameters=[OpenApiParameter('suite', str, required=False),
                    OpenApiParameter('application', int, required=False),
                    OpenApiParameter('defi', str, required=False)],
        responses={302: OpenApiResponse(description="Vers le fournisseur, ou vers la page de connexion en cas d'erreur.")},
    )
    def get(self, request, code):
        fournisseur = _actif(code)
        if fournisseur is None:
            return _vers_connexion('fournisseur_inconnu')
        try:
            application = None
            if request.query_params.get('application'):
                application = oidc.application_sure(request.query_params.get('application'),
                                                    request.query_params.get('defi'))
            adresse, cookie = oidc.debut(fournisseur, oidc.racine_publique(request),
                                         request.query_params.get('suite'), application)
        except oidc.ErreurOidc as exc:
            logger.error("OIDC %s : %s", code, exc.journal)
            return _vers_connexion(exc.code)
        reponse = HttpResponseRedirect(adresse)
        _cookie(reponse, oidc.COOKIE_ETAT, cookie, oidc.DUREE_ETAT)
        return reponse


class OidcRetourView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthRateThrottle]

    @extend_schema(
        operation_id='auth_oidc_retour', tags=[TAG], auth=[],
        summary="Retour du fournisseur d'identité",
        description=(
            "Adresse de retour à déclarer chez le fournisseur. Vérifie la réponse, rattache la personne à "
            "son compte CICADA, puis redirige vers `/auth/retour?ticket=…` (ou `/auth/login?sso_erreur=…`). "
            "Une personne identifiée mais refusée par CICADA passe d'abord par la fin de session du "
            "fournisseur, qui la ramène sur `/auth/login?state=sso_erreur.<raison>` : elle peut ainsi "
            "choisir un autre compte (#952)."
        ),
        responses={302: OpenApiResponse(description="Vers l'application, ou vers la fin de session du fournisseur.")},
    )
    def get(self, request, code):
        ip = echecs.adresse(request)
        fournisseur = _actif(code)
        if fournisseur is None:
            return _vers_connexion('fournisseur_inconnu')
        if request.query_params.get('error'):
            # Refus chez le fournisseur (« access_denied »), session close…
            journal_connexion.refus(code, ip, f"oidc-{request.query_params.get('error')}"[:60])
            reponse = _vers_connexion('refus_fournisseur')
            reponse.delete_cookie(oidc.COOKIE_ETAT, path=oidc.CHEMIN_COOKIES)
            return reponse
        etat = identite = None
        try:
            etat = oidc.lire_etat(fournisseur, request.COOKIES.get(oidc.COOKIE_ETAT),
                                  request.query_params.get('state'))
            identite = oidc.echanger(fournisseur, etat, request.query_params.get('code') or '')
            compte = oidc.compte_pour(fournisseur, identite)
        except oidc.ErreurOidc as exc:
            journal_connexion.refus(code, ip, f'oidc-{exc.journal}')
            # #952 — refusée après s'être identifiée, la personne garde sa
            # session chez le fournisseur : on la ferme, sinon l'essai suivant
            # ramène le même compte et le même refus.
            application = (etat or {}).get('app')
            if application:
                # L'application affiche la raison ; pas de fin de session chez
                # le fournisseur, qui ramènerait sur la page de connexion web.
                reponse = HttpResponseRedirect(oidc.adresse_application(application, erreur=exc.code))
                reponse.delete_cookie(oidc.COOKIE_ETAT, path=oidc.CHEMIN_COOKIES)
                return reponse
            sortie = oidc.sortie_apres_refus(fournisseur, identite, etat['r'], exc.code) if identite else ''
            reponse = HttpResponseRedirect(sortie) if sortie else _vers_connexion(exc.code)
            reponse.delete_cookie(oidc.COOKIE_ETAT, path=oidc.CHEMIN_COOKIES)
            return reponse

        session = oidc.ouvrir_session(compte, fournisseur, identite)
        application = etat.get('app')
        if application:
            ticket, _lien = oidc.emettre_ticket(compte, fournisseur, identite.id_token, session.pk,
                                                defi=application['d'])
            reponse = HttpResponseRedirect(oidc.adresse_application(application, ticket=ticket))
            reponse.delete_cookie(oidc.COOKIE_ETAT, path=oidc.CHEMIN_COOKIES)
            return reponse
        ticket, lien = oidc.emettre_ticket(compte, fournisseur, identite.id_token, session.pk)
        reponse = HttpResponseRedirect('/auth/retour?' + urlencode({'ticket': ticket, 'suite': etat['suite']}))
        reponse.delete_cookie(oidc.COOKIE_ETAT, path=oidc.CHEMIN_COOKIES)
        _cookie(reponse, oidc.COOKIE_TICKET, lien, oidc.DUREE_TICKET)
        return reponse


class OidcTicketView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthRateThrottle]

    @extend_schema(
        operation_id='auth_oidc_ticket', tags=[TAG], auth=[],
        summary="Échanger le ticket de connexion contre la session CICADA",
        description=(
            "Le ticket est à usage unique, valable une minute, et lié au navigateur qui a fait la "
            "connexion — ou, pour une application installée, à son `verificateur` PKCE. Réponse : "
            "celle de `POST /api/auth/login/`, plus `deconnexion` (adresse de fin "
            "de session chez le fournisseur, ou chaîne vide)."
        ),
        request=inline_serializer('TicketOidc', fields={
            'ticket': serializers.CharField(),
            'verificateur': serializers.CharField(required=False, help_text="Application installée"),
        }),
        responses={200: OpenApiTypes.OBJECT, 401: OpenApiResponse(description="Ticket refusé (`code`).")},
    )
    def post(self, request):
        donnees = request.data if isinstance(request.data, dict) else {}
        try:
            compte, fournisseur, id_token, session_id = oidc.lire_ticket(
                donnees.get('ticket'), request.COOKIES.get(oidc.COOKIE_TICKET), donnees.get('verificateur'))
        except oidc.ErreurOidc as exc:
            journal_connexion.refus('ticket', echecs.adresse(request), f'oidc-{exc.journal}')
            return Response({'code': exc.code, 'detail': exc.message}, status=status.HTTP_401_UNAUTHORIZED)
        journal_connexion.succes(compte.pk, echecs.adresse(request), f'oidc:{fournisseur.code}')
        # Le jeton CICADA désigne la session gardée côté serveur : chaque
        # rafraîchissement la revérifie chez le fournisseur (`oidc.reverifier`).
        claims = {oidc.CLAIM_SESSION: session_id} if session_id else None
        corps = {**reponse_connexion(compte, claims=claims),
                 'fournisseur': fournisseur.code,
                 'deconnexion': oidc.deconnexion(fournisseur, id_token, oidc.racine_publique(request))}
        reponse = Response(corps)
        reponse.delete_cookie(oidc.COOKIE_TICKET, path=oidc.CHEMIN_COOKIES)
        return reponse


# --------------------------------------------------------------------------- #
# Super administrateur
# --------------------------------------------------------------------------- #

def _journaliser(utilisateur, action_, description, metadata=None):
    from apps.core.services import ActivityService
    try:
        ActivityService.log_activity(
            entity_type='instance', entity_id=1, entity_name="Connexion", action=action_,
            actor=utilisateur, description=description, metadata=metadata or {}, visibility='system',
        )
    except Exception:  # noqa: BLE001
        logger.exception("Connexion : journalisation impossible")


def _enfermement(sans=None):
    """Formulaire masqué et plus aucun fournisseur actif (hors `sans`) : personne n'entrerait."""
    if reglages.ligne().formulaire_mot_de_passe:
        return False
    actifs = FournisseurIdentite.objects.filter(actif=True)
    if sans is not None:
        actifs = actifs.exclude(pk=sans.pk)
    return not actifs.exists()


class FournisseurIdentiteSerializer(serializers.ModelSerializer):
    client_secret = serializers.CharField(write_only=True, required=False, allow_blank=True,
                                          help_text="Jamais renvoyé. Vide = inchangé.")
    secret_defini = serializers.SerializerMethodField()
    comptes_lies = serializers.SerializerMethodField()
    adresse_retour = serializers.SerializerMethodField()
    adresse_apres_deconnexion = serializers.SerializerMethodField()

    class Meta:
        model = FournisseurIdentite
        fields = ['id', 'code', 'libelle', 'issuer', 'client_id', 'client_secret', 'secret_defini', 'scopes',
                  'role_requis', 'nouveaux_comptes', 'reprendre_organisme', 'creer_organismes',
                  'reprendre_sites', 'revendication_sites', 'modele_site', 'modele_site_referent', 'champ_site',
                  'deconnexion_fournisseur', 'actif', 'ordre',
                  'comptes_lies', 'adresse_retour', 'adresse_apres_deconnexion']
        read_only_fields = ['id']

    def _racine(self):
        return oidc.racine_publique(self.context['request'])

    def get_secret_defini(self, f) -> bool:
        return bool(f.client_secret_chiffre)

    def get_comptes_lies(self, f) -> int:
        return f.comptes.count()

    def get_adresse_retour(self, f) -> str:
        return oidc.adresse_retour(f, self._racine())

    def get_adresse_apres_deconnexion(self, f) -> str:
        return oidc.adresse_apres_deconnexion(self._racine())

    def validate_issuer(self, valeur):
        valeur = valeur.strip().rstrip('/')
        from django.conf import settings
        if not valeur.startswith('https://') and not settings.DEBUG:
            raise serializers.ValidationError("L'adresse doit commencer par https://.")
        return valeur

    def validate_scopes(self, valeur):
        portees = valeur.split()
        if 'openid' not in portees:
            raise serializers.ValidationError("La portée « openid » est obligatoire.")
        return ' '.join(portees)

    def _regle(self, donnees, champ):
        if champ in donnees:
            return donnees[champ]
        return getattr(self.instance, champ) if self.instance is not None \
            else FournisseurIdentite._meta.get_field(champ).default

    def _valider_sites(self, donnees):
        """Les réglages de reprise des sites, une fois réunis à ceux déjà enregistrés."""
        for champ in ('revendication_sites', 'modele_site', 'modele_site_referent'):
            if champ in donnees:
                donnees[champ] = donnees[champ].strip()
        erreurs = {}
        referent = self._regle(donnees, 'modele_site_referent')
        if referent and not oidc_sites.modele_valide(referent):
            erreurs['modele_site_referent'] = "Le modèle doit contenir {code} une fois, à la place du code du site."
        if self._regle(donnees, 'reprendre_sites'):
            if not self._regle(donnees, 'revendication_sites'):
                erreurs['revendication_sites'] = "Indiquez la revendication qui liste les sites."
            if not oidc_sites.modele_valide(self._regle(donnees, 'modele_site')):
                erreurs['modele_site'] = "Le modèle doit contenir {code} une fois, à la place du code du site."
            elif referent and referent == self._regle(donnees, 'modele_site'):
                erreurs['modele_site_referent'] = ("Ce modèle est celui des simples membres : toute personne "
                                                   "rattachée deviendrait référente.")
        if erreurs:
            raise serializers.ValidationError(erreurs)

    def validate(self, donnees):
        instance = self.instance
        self._valider_sites(donnees)
        secret = donnees.get('client_secret')
        if instance is None and not secret:
            raise serializers.ValidationError({'client_secret': "Le secret du client est requis."})
        if instance is not None and 'code' in donnees and donnees['code'] != instance.code \
                and instance.comptes.exists():
            raise serializers.ValidationError({'code': "Ne se modifie plus : il entre dans l'adresse de retour "
                                                       "déclarée chez le fournisseur."})
        if instance is not None and donnees.get('actif') is False and instance.actif and _enfermement(sans=instance):
            raise serializers.ValidationError({'actif': "C'est le dernier fournisseur actif et le formulaire "
                                                        "de mot de passe est masqué : personne ne pourrait entrer."})
        return donnees

    def _secret(self, donnees):
        secret = donnees.pop('client_secret', None)
        if secret:
            donnees['client_secret_chiffre'] = oidc.chiffrer(secret.strip())
        return donnees

    def create(self, donnees):
        return super().create({**self._secret(donnees), 'modifie_par': self.context['request'].user})

    def update(self, instance, donnees):
        return super().update(instance, {**self._secret(donnees), 'modifie_par': self.context['request'].user})


class FournisseurIdentiteViewSet(viewsets.ModelViewSet):
    """Fournisseurs d'identité de l'instance (super administrateur)."""

    permission_classes = [IsSuperAdmin]
    serializer_class = FournisseurIdentiteSerializer
    queryset = FournisseurIdentite.objects.all()
    pagination_class = None
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def perform_create(self, serializer):
        f = serializer.save()
        _journaliser(self.request.user, 'create', f"Fournisseur d'identité « {f.libelle} » ajouté", {'code': f.code})

    def perform_update(self, serializer):
        f = serializer.save()
        _journaliser(self.request.user, 'update', f"Fournisseur d'identité « {f.libelle} » modifié",
                     {'code': f.code, 'actif': f.actif})

    def destroy(self, request, *args, **kwargs):
        f = self.get_object()
        if f.actif and _enfermement(sans=f):
            return Response({'code': 'enfermement', 'detail': "C'est le dernier fournisseur actif et le "
                             "formulaire de mot de passe est masqué : personne ne pourrait entrer."},
                            status=status.HTTP_409_CONFLICT)
        _journaliser(request.user, 'delete', f"Fournisseur d'identité « {f.libelle} » supprimé", {'code': f.code})
        f.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(summary="Tester un fournisseur d'identité", request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=['post'])
    def tester(self, request, pk=None):
        f = self.get_object()
        try:
            return Response(oidc.tester(f))
        except oidc.ErreurOidc as exc:
            return Response({'ok': False, 'code': exc.code, 'detail': exc.message})


class FormulaireMotDePasseView(APIView):
    """Afficher ou masquer le formulaire identifiant / mot de passe de la page de connexion."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(
        operation_id='auth_formulaire_mot_de_passe', tags=[TAG],
        summary="Afficher ou masquer le formulaire de mot de passe",
        description=(
            "Corps : `{\"affiche\": false}`. Masquer est refusé (409 `enfermement`) sans fournisseur actif, "
            "ou si le super administrateur qui le demande n'est pas lui-même relié à un fournisseur actif "
            "(il ne pourrait plus entrer). Secours : `manage.py connexion_locale`."
        ),
        request=inline_serializer('FormulaireMotDePasse', fields={'affiche': serializers.BooleanField()}),
        responses={200: OpenApiTypes.OBJECT, 409: OpenApiTypes.OBJECT},
    )
    def patch(self, request):
        affiche = request.data.get('affiche') if isinstance(request.data, dict) else None
        if not isinstance(affiche, bool):
            return Response({'detail': "« affiche » (vrai ou faux) est requis."}, status=status.HTTP_400_BAD_REQUEST)
        if not affiche:
            actifs = FournisseurIdentite.objects.filter(actif=True)
            if not actifs.exists():
                return Response({'code': 'enfermement', 'detail': "Aucun fournisseur d'identité n'est actif : "
                                 "personne ne pourrait entrer."}, status=status.HTTP_409_CONFLICT)
            if not CompteFournisseur.objects.filter(compte=request.user, fournisseur__in=actifs).exists():
                return Response({'code': 'enfermement', 'detail': "Connectez-vous d'abord une fois avec un "
                                 "fournisseur d'identité : sans cela, vous ne pourriez plus entrer."},
                                status=status.HTTP_409_CONFLICT)
        enregistrement = reglages.ligne()
        enregistrement.formulaire_mot_de_passe = affiche
        enregistrement.save()
        _journaliser(request.user, 'update', "Formulaire de mot de passe " + ("affiché" if affiche else "masqué"))
        return Response({'affiche': affiche})
