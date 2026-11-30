"""
API de dépôt de l'index par les instances (#636).

Trois points d'entrée, qui matérialisent les trois temps d'une publication.
Voir ``federation.py`` pour le raisonnement derrière ce découpage.
"""

import logging
from datetime import timedelta

from django.conf import settings

from django.db import connection, transaction
from django.db.models import Count, Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet

from .federation import (
    EstAdministrateurDuRegistre, EstFedere, EstInstanceAutorisee, basculer,
    ingerer_plan,
)
from .identites import identites
from .models import ContenuIndexe, Instance, LotPublication, PlanIndexe
from .serializers_federation import (
    EnrolementSerializer, OuvertureLotSerializer, PagePlansSerializer,
)

logger = logging.getLogger(__name__)


class LotPublicationViewSet(ViewSet):
    """Dépôt de l'index d'une instance, en trois temps."""

    permission_classes = [EstInstanceAutorisee]
    lookup_field = 'pk'

    def _lot_ouvert(self, request, pk):
        """
        Récupère un lot ouvert **appartenant à l'appelant**.

        Le filtre sur `instance_id` n'est pas une précaution de forme : sans
        lui, le porteur d'un jeton valide pourrait alimenter puis basculer le
        lot d'une autre instance, c'est-à-dire purger son index.
        """
        return get_object_or_404(
            LotPublication,
            pk=pk,
            instance_id=request.instance_id,
            etat=LotPublication.ETAT_OUVERT,
        )

    def create(self, request):
        """Ouvre un lot pour l'instance porteuse du jeton."""
        serializer = OuvertureLotSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # #701 — régulation : au-delà de N dépôts en cours, « revenez plus
        # tard ». Un lot ouvert depuis trop longtemps (dépôt interrompu) a
        # expiré et ne compte plus, sans quoi il bloquerait sa place à jamais.
        limite = timezone.now() - timedelta(minutes=settings.HUB_LOT_DUREE_MAX_MINUTES)
        # Lots expirés : ils ne seront jamais basculés, on les retire (sans
        # toucher aux plans déjà reçus, cf. `destroy`).
        LotPublication.objects.filter(
            etat=LotPublication.ETAT_OUVERT, date_ouverture__lt=limite,
        ).delete()
        ouverts = LotPublication.objects.filter(etat=LotPublication.ETAT_OUVERT)
        # La limite compte des **instances**, pas des lots : un seul jeton qui
        # ouvrait des lots en boucle bloquait toutes les publications — et
        # tous les retraits — des autres structures. L'instance qui ouvre ne
        # compte pas : son lot remplace ceux qu'elle avait ouverts (#853).
        en_cours = (
            ouverts.exclude(instance_id=request.instance_id)
            .values('instance_id').distinct().count()
        )
        if en_cours >= settings.HUB_LOTS_CONCURRENTS_MAX:
            delai = settings.HUB_RETRY_AFTER_SECONDES
            logger.info(
                "Lot refusé à l'instance %s : %s dépôt(s) en cours (max %s).",
                request.instance_id, en_cours, settings.HUB_LOTS_CONCURRENTS_MAX,
            )
            return Response(
                {
                    'detail': "Trop de dépôts en cours sur le hub : réessayez plus tard.",
                    'retry_after': delai,
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={'Retry-After': str(delai)},
            )

        with transaction.atomic():
            # #853 — le dernier lot ouvert fait foi : les autres lots ouverts
            # de l'instance sont clos (leurs pages et leur bascule répondent
            # 404). Deux publications qui se chevauchaient écrivaient les mêmes
            # plans ; la première basculée purgeait ceux que la seconde avait
            # touchés en dernier, puis supprimait la seconde. Les plans déjà
            # reçus restent (cf. `destroy`). Verrou par instance : deux
            # ouvertures simultanées ne laissent pas deux lots ouverts.
            with connection.cursor() as curseur:
                curseur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',
                                [f'hub:lot:{request.instance_id}'])
            clos, _ = ouverts.filter(instance_id=request.instance_id).delete()
            if clos:
                logger.info("Lot(s) ouvert(s) de l'instance %s clos par un lot plus récent : %s.",
                            request.instance_id, clos)
            lot = self._creer_lot(request, serializer)
        logger.info("Lot %s ouvert par l'instance %s.", lot.id, lot.instance_id)
        return Response(
            {
                'lot_id': str(lot.id),
                'instance_id': lot.instance_id,
                'format_version': lot.format_version,
            },
            status=status.HTTP_201_CREATED,
        )

    @staticmethod
    def _creer_lot(request, serializer):
        return LotPublication.objects.create(
            instance_id=request.instance_id,
            format_version=serializer.validated_data['format_version'],
            # Identité d'affichage, telle que l'instance se nomme aujourd'hui.
            # Portée par le lot et non par le registre : une instance qui publie
            # encore par jeton d'environnement n'a pas de ligne au registre, et
            # lui en créer une ici la ferait basculer du côté « enrôlée » — donc
            # ferait refuser son propre jeton (cf. `identifier_porteur`).
            libelle_declare=serializer.validated_data['libelle'],
            url_publique_declaree=serializer.validated_data['url_publique'],
        )

    @action(detail=True, methods=['post'], url_path='plans')
    def deposer_plans(self, request, pk=None):
        """
        Dépose une page de plans dans un lot ouvert.

        Chaque page est ingérée dans sa propre transaction : une page qui échoue
        n'annule pas les précédentes, et l'émetteur peut la rejouer. Rien n'est
        visible avant la bascule de toute façon — au sens où rien n'est purgé.
        """
        lot = self._lot_ouvert(request, pk)

        serializer = PagePlansSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plans = serializer.validated_data['plans']

        contenus = 0
        with transaction.atomic():
            for charge in plans:
                contenus += ingerer_plan(charge, lot.instance_id, lot)

            # `F()` plutôt qu'une lecture puis une écriture : deux pages peuvent
            # être envoyées en parallèle par un émetteur pressé.
            from django.db.models import F
            LotPublication.objects.filter(pk=lot.pk).update(
                plans_recus=F('plans_recus') + len(plans),
                contenus_recus=F('contenus_recus') + contenus,
            )

        return Response({'plans_recus': len(plans), 'contenus_recus': contenus})

    @action(detail=True, methods=['post'], url_path='bascule')
    def bascule(self, request, pk=None):
        """Publie le lot et purge les plans de cette instance qui n'y figurent pas."""
        lot = self._lot_ouvert(request, pk)

        with transaction.atomic():
            lot.refresh_from_db()
            purges = basculer(lot)

        return Response({
            'lot_id': str(lot.id),
            'instance_id': lot.instance_id,
            'plans_recus': lot.plans_recus,
            'contenus_recus': lot.contenus_recus,
            'plans_purges': purges,
        })

    def destroy(self, request, pk=None):
        """
        Abandonne un lot ouvert.

        Utile quand l'émetteur détecte lui-même que sa publication est
        incomplète : mieux vaut abandonner que basculer un état partiel, qui
        purgerait du contenu encore valide.
        """
        lot = self._lot_ouvert(request, pk)
        # Abandonner **n'annule pas** ce qui a déjà été écrit : les plans reçus
        # dans ce lot restent à jour de ce que l'émetteur venait d'envoyer. Ce
        # que l'abandon empêche, c'est la purge — donc la disparition de tout ce
        # qui n'avait pas encore été transmis. C'est le bon compromis : la
        # donnée déjà reçue est fraîche, seule la vue d'ensemble est incomplète,
        # et la publication suivante fait de toute façon autorité sur l'état
        # entier de l'instance.
        lot.delete()
        logger.info("Lot %s abandonné par l'instance %s.", pk, request.instance_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RegistreDesInstances(APIView):
    """
    Qui participe à la fédération, et où en est chacun.

    ## Pourquoi cette vue existe

    Les informations qu'elle rend étaient déjà toutes en base — le registre pour
    l'identité, ``LotPublication`` pour l'historique des dépôts, l'index pour
    les volumes — mais réparties dans trois tables qu'il fallait interroger en
    SQL sur le serveur du hub. Or la question « untel publie-t-il encore ? » se
    pose depuis l'extérieur, souvent dans l'urgence, et sans accès à la base.

    ## Ce qu'elle ne rend pas

    Ni jeton, ni empreinte. Une empreinte SHA-256 d'un jeton de 256 bits n'est
    pas inversible, mais elle permettrait de **vérifier** un jeton deviné hors
    ligne, sans que le hub ne journalise rien.

    ## Instances non enrôlées

    Une instance qui publie via un jeton d'environnement n'a pas de ligne dans
    le registre. Elle figure quand même ici, marquée ``enrolee: false`` : c'est
    précisément la liste de ce qu'il reste à enrôler, et l'omettre donnerait
    d'un hub à moitié migré l'image d'un hub vide.
    """

    permission_classes = [EstFedere]

    def get(self, request):
        plans = dict(
            PlanIndexe.objects.values_list('instance_id')
            .annotate(n=Count('id')).values_list('instance_id', 'n')
        )
        contenus = dict(
            ContenuIndexe.objects.values_list('instance_id')
            .annotate(n=Count('id')).values_list('instance_id', 'n')
        )
        # Dernière bascule *réussie* : un lot ouvert et jamais basculé n'a rien
        # publié, l'afficher ferait passer une publication avortée pour un
        # succès.
        derniers = dict(
            LotPublication.objects
            .filter(etat=LotPublication.ETAT_BASCULE)
            .values_list('instance_id')
            .annotate(d=Max('date_bascule'))
            .values_list('instance_id', 'd')
        )
        enrolees = {i.instance_id: i for i in Instance.objects.all()}

        identifiants = sorted(
            set(enrolees) | set(plans) | set(derniers)
        )
        # Nom et URL résolus par la même cascade que l'exploration : registre,
        # puis ce que l'instance a déclaré en publiant, puis l'identifiant. Deux
        # résolutions séparées finiraient par nommer différemment la même
        # structure selon l'écran.
        connues = identites(identifiants)
        # #701 — une instance qui ne publie plus vieillit en silence : on la
        # signale passé le délai (une nuit sautée ne perd rien, deux alertent).
        seuil = timezone.now() - timedelta(hours=settings.HUB_RETARD_PUBLICATION_HEURES)
        instances = []
        for identifiant in identifiants:
            enrolee = enrolees.get(identifiant)
            derniere = derniers.get(identifiant)
            instances.append({
                'instance_id': identifiant,
                'libelle': connues.get(identifiant, {}).get('libelle') or identifiant,
                'url_publique': connues.get(identifiant, {}).get('url_publique', ''),
                'enrolee': enrolee is not None,
                'active': enrolee.active if enrolee else True,
                'date_enrolement': enrolee.date_enrolement if enrolee else None,
                'derniere_publication': derniere,
                'en_retard': derniere is None or derniere < seuil,
                'plans_publies': plans.get(identifiant, 0),
                'contenus_publies': contenus.get(identifiant, 0),
            })

        return Response({
            'hub': settings.HUB_INSTANCE_ID,
            'count': len(instances),
            'instances': instances,
        })


def _enrolement_refuse(identifiant, donnees):
    """Raison de refuser l'enrôlement d'un identifiant nouveau au registre.

    - Un identifiant qui **publie déjà** (par jeton d'amorce, sans ligne au
      registre) appartient à une structure : l'enrôler au nom d'une autre
      couperait la vraie (son jeton d'environnement cesse d'être accepté) et
      donnerait au nouveau venu de quoi purger ses plans.
    - Une **empreinte déjà enrôlée** pour une autre instance ferait de ses
      jetons ceux d'une autre identité, qui capterait ses publications.
    """
    from django.conf import settings
    from django.db.models import Q

    if PlanIndexe.objects.filter(instance_id=identifiant).exists() or \
            identifiant in settings.HUB_FEDERATION_TOKENS or identifiant in settings.HUB_READ_TOKENS:
        return (f"L'identifiant « {identifiant} » est déjà utilisé par une instance qui publie. "
                "Rien n'a été modifié : à trancher sur le hub avec « enroler_instance ».")
    empreintes = {donnees['empreinte_depot'], donnees['empreinte_lecture']}
    if Instance.objects.filter(
            Q(empreinte_depot__in=empreintes) | Q(empreinte_lecture__in=empreintes)).exists():
        return "Ces jetons sont déjà ceux d'une autre instance : tirez-en de nouveaux."
    return None


class EnrolementInstance(APIView):
    """
    Enrôlement d'une instance dont RNF a accepté l'adhésion (#696).

    ## Qui appelle

    La seule API de suivi RNF, porteuse de ``HUB_ADMIN_TOKEN``. Une structure
    demande l'adhésion depuis son instance ; un administrateur RNF l'accepte
    dans l'admin du suivi ; le suivi enrôle alors l'instance ici.

    ## Pourquoi des empreintes fournies

    ``enroler_instance`` tire les jetons sur le hub, puis il faut les remettre à
    la structure — un secret qui voyage. Ici, l'instance tire ses jetons
    elle-même et n'envoie que leurs empreintes : le hub n'en a jamais stocké
    d'autre, il n'a donc pas besoin de voir le jeton pour l'accepter ensuite.
    Aucun jeton n'est généré ni renvoyé par cette vue.

    ## Idempotence, et ce qu'elle ne couvre pas

    Un nouvel appel avec **exactement** les mêmes empreintes répond 200 : le
    suivi peut réessayer après une coupure réseau sans échouer sur sa propre
    réussite. Un identifiant déjà enrôlé avec **d'autres** empreintes répond
    409, et rien n'est modifié : remplacer les empreintes d'une instance
    existante reviendrait à la déposséder de ses jetons. Ce cas se tranche à la
    main avec ``enroler_instance``, par quelqu'un qui sait pourquoi.

    Une instance enrôlée par cette vue figure au registre : un jeton
    d'environnement portant son nom cesse alors d'être accepté (cf.
    ``identifier_porteur``) — c'est la règle ordinaire du registre.
    """

    permission_classes = [EstAdministrateurDuRegistre]

    def post(self, request):
        serializer = EnrolementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        donnees = serializer.validated_data
        identifiant = donnees['instance_id']

        with transaction.atomic():
            # Verrou sur la ligne : deux réessais simultanés du suivi ne doivent
            # pas produire l'un 201, l'autre une erreur d'intégrité.
            existante = (
                Instance.objects.select_for_update()
                .filter(pk=identifiant).first()
            )
            if existante is not None:
                memes = (
                    existante.empreinte_depot == donnees['empreinte_depot']
                    and existante.empreinte_lecture == donnees['empreinte_lecture']
                )
                if not memes:
                    logger.warning(
                        "Enrôlement refusé : « %s » est déjà enrôlée avec "
                        "d'autres jetons.", identifiant,
                    )
                    return Response(
                        {'detail': (
                            f"L'instance « {identifiant} » est déjà enrôlée avec "
                            "d'autres jetons. Rien n'a été modifié : à trancher "
                            "sur le hub avec « enroler_instance »."
                        )},
                        status=status.HTTP_409_CONFLICT,
                    )
                return Response(
                    {'instance_id': identifiant, 'active': existante.active,
                     'cree': False},
                    status=status.HTTP_200_OK,
                )

            refus = _enrolement_refuse(identifiant, donnees)
            if refus:
                logger.warning("Enrôlement refusé pour « %s » : %s", identifiant, refus)
                return Response({'detail': refus}, status=status.HTTP_409_CONFLICT)

            Instance.objects.create(
                instance_id=identifiant,
                libelle=donnees['libelle'],
                url_publique=donnees['url_publique'],
                empreinte_depot=donnees['empreinte_depot'],
                empreinte_lecture=donnees['empreinte_lecture'],
                active=True,
            )

        logger.info("Instance « %s » enrôlée par l'API de suivi.", identifiant)
        return Response(
            {'instance_id': identifiant, 'active': True, 'cree': True},
            status=status.HTTP_201_CREATED,
        )
