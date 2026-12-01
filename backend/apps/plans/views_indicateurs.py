"""
Vues API REST pour les Indicateurs, Métriques et Mesures.
"""
from django.shortcuts import get_object_or_404

from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from drf_spectacular.utils import extend_schema

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max

from .models_indicateurs import (
    Indicateur, Metrique, Mesure, IndicateurMesure, IndicateurRealisationGlobale,
    CorIndicateurGeologie, CorIndicateurNe, CorIndicateurRa,
)
from .models_enjeux import NiveauExigence, ResultatAttendu
from .permissions import CanModifyOnlyDraftPlan, IsReferentOrReadOnly, PeutEcrireLePlan
from .access import (
    INDICATEUR_TO_PG_PATHS, prefix_paths, scope_by_plan,
)
from .reorder import do_reorder
from .serializers_indicateurs import (
    IndicateurSerializer, IndicateurListSerializer, IndicateurCreateSerializer,
    MetriqueSerializer, MetriqueListSerializer, MetriqueCreateSerializer,
    MesureSerializer, MesureCreateSerializer, IndicateurMesureSerializer,
)
from .filters_indicateurs import IndicateurFilter, MetriqueFilter, MesureFilter
from .exploration import LectureExplorationMixin
from .suivi_porte import SuppressionSansPerteDeSuiviMixin


class IndicateurViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Indicateurs.

    Endpoints:
    - GET /api/plans/indicateurs/ - Liste
    - GET /api/plans/indicateurs/{id}/ - Détail
    - POST /api/plans/indicateurs/ - Créer
    - PATCH /api/plans/indicateurs/{id}/ - Modifier
    - DELETE /api/plans/indicateurs/{id}/ - Supprimer
    - GET /api/plans/indicateurs/by-ne/{ne_id}/ - Par niveau d'exigence
    """

    queryset = Indicateur.objects.select_related(
        'id_ne', 'id_resultat_attendu', 'type_indicateur',
        'id_utilisateur_ajout', 'id_utilisateur_maj'
    ).prefetch_related(
        'metriques', 'metriques__type_metrique', 'metriques__id_utilisateur_ajout',
        'metriques__mesures', 'metriques__mesures__id_utilisateur_ajout',
        'geologies',
        'metriques__operations', 'metriques__operations__id_priorite', 'metriques__operations__id_utilisateur_ajout'
    )

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = IndicateurFilter
    search_fields = ['nom_indicateur', 'description']
    ordering_fields = ['nom_indicateur', 'date_ajout', 'date_maj', 'id_indicateur']
    ordering = ['id_indicateur']

    def get_plan_for_payload(self, data):
        """#248 — check draft à la création via le parent (NE ou RA)."""
        ne_id = data.get('id_ne')
        if ne_id:
            try:
                return NiveauExigence.objects.select_related(
                    'id_olt__id_enjeu'
                ).get(pk=ne_id).get_plan_de_gestion()
            except NiveauExigence.DoesNotExist:
                return None
        ra_id = data.get('id_resultat_attendu')
        if ra_id:
            try:
                return ResultatAttendu.objects.get(pk=ra_id).get_plan_de_gestion()
            except ResultatAttendu.DoesNotExist:
                return None
        return None

    def get_serializer_class(self):
        if self.action == 'list':
            return IndicateurListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return IndicateurCreateSerializer
        return IndicateurSerializer

    #683 — lecture d'exploration (plans validés) sur ces seules actions.
    # `global` (série de scores) et les mesures restent hors périmètre.
    actions_exploration = ('retrieve', 'by_ne', 'by_resultat_attendu')

    def get_queryset(self):
        return scope_by_plan(
            self.queryset, self.request.user, INDICATEUR_TO_PG_PATHS,
            exploration=self.lecture_exploration(),
        )

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=True, methods=['get'], url_path='global')
    def global_evaluation(self, request, pk=None):
        """
        #355 — Évaluation GLOBALE d'un indicateur (État/Pression) sur la période.

        GET /api/plans/indicateurs/{id}/global/

        Retourne, par métrique et au niveau indicateur :
          - la série annuelle (valeur → score 1-5),
          - l'état courant (score de la dernière année renseignée),
          - la moyenne des scores et la tendance (premier ↔ dernier).
        La « globale partielle » est naturelle : seules les années renseignées
        comptent. Lecture seule (GET), accès aligné sur le tableau de bord.
        """
        from collections import defaultdict
        from .access import assert_suivi_access

        ind = self.get_object()
        plan_ind = ind.get_plan_de_gestion()
        if plan_ind is not None:
            # Les scores viennent des mesures : du suivi (#740, jamais #700).
            assert_suivi_access(request.user, plan_ind, lecture=True)

        def _trend(scores_by_year):
            """Tendance : comparaison premier ↔ dernier score renseigné."""
            years = sorted(scores_by_year.keys())
            if len(years) < 2:
                return 'stable'
            first, last = scores_by_year[years[0]], scores_by_year[years[-1]]
            if last > first:
                return 'hausse'
            if last < first:
                return 'baisse'
            return 'stable'

        metriques_payload = []
        ind_year_scores = defaultdict(list)  # année -> [scores métriques]

        for m in ind.metriques.all().prefetch_related('mesures', 'score_blocks'):
            # Dernière mesure par année (par date_mesure puis date_ajout)
            by_year = {}
            for mes in m.mesures.all():
                if not mes.date_mesure:
                    continue
                y = mes.date_mesure.year
                key = (mes.date_mesure, mes.date_ajout)
                prev = by_year.get(y)
                if prev is None or key >= prev['key']:
                    by_year[y] = {'mesure': mes, 'key': key}

            series = []
            scores_by_year = {}
            for y in sorted(by_year.keys()):
                mes_obj = by_year[y]['mesure']
                val = mes_obj.valeur
                # #247 — score combiné multi-blocs (mono-bloc = comportement historique).
                sc = _mesure_to_score(mes_obj, m)
                series.append({'annee': y, 'valeur': val, 'score': sc})
                if sc:
                    scores_by_year[y] = sc
                    ind_year_scores[y].append(sc)

            etat_courant = None
            if scores_by_year:
                ly = max(scores_by_year.keys())
                etat_courant = {'annee': ly, 'score': scores_by_year[ly]}
            moyenne = (
                round(sum(scores_by_year.values()) / len(scores_by_year), 2)
                if scores_by_year else None
            )
            metriques_payload.append({
                'id_metrique': m.id_metrique,
                'nom_metrique': m.nom_metrique,
                'etat_reference': m.etat_reference,
                'sens_variation': m.sens_variation,
                'series': series,
                'etat_courant': etat_courant,
                'moyenne': moyenne,
                'tendance': _trend(scores_by_year),
            })

        # Agrégat indicateur : moyenne des scores métriques par année
        ind_series = []
        ind_scores_by_year = {}
        for y in sorted(ind_year_scores.keys()):
            avg = round(sum(ind_year_scores[y]) / len(ind_year_scores[y]), 2)
            ind_series.append({'annee': y, 'score': avg})
            ind_scores_by_year[y] = avg
        etat_courant_score = (
            ind_scores_by_year[max(ind_scores_by_year)] if ind_scores_by_year else None
        )
        moyenne_score = (
            round(sum(ind_scores_by_year.values()) / len(ind_scores_by_year), 2)
            if ind_scores_by_year else None
        )

        # #356 — Surcharge manuelle d'interprétation (icône d'évaluation forcée).
        # Le score calculé reste inchangé ; l'icône affichée = override si posé.
        override = ind.get_evaluation_globale()
        score_override = override.score_override if override else None
        etat_courant_effectif = (
            score_override if score_override is not None else etat_courant_score
        )

        return Response({
            'id_indicateur': ind.id_indicateur,
            'nom_indicateur': ind.nom_indicateur,
            'type_indicateur': getattr(ind.type_indicateur, 'mnemonique', None),
            'type_indicateur_label': getattr(ind.type_indicateur, 'label', None),
            'metriques': metriques_payload,
            'serie': ind_series,
            'etat_courant_score': etat_courant_score,
            'moyenne_score': moyenne_score,
            'tendance': _trend(ind_scores_by_year),
            'score_override': score_override,
            'commentaire': override.commentaire_override if override else None,
            'etat_courant_effectif': etat_courant_effectif,
            'manuel': score_override is not None,
        })

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        Réordonne les indicateurs d'un parent NE ou RA (#249/#261).

        Cas spécial : un indicateur a deux parents possibles (id_ne XOR
        id_resultat_attendu). Le payload doit donc inclure `parent_type`.

        Payload:
            {
                "parent_type": "ne" | "ra",
                "parent_id": <id_ne|id_ra>,
                "ordered_ids": [id1, id2, ...]
            }
        """
        parent_type = request.data.get('parent_type')
        if parent_type not in ('ne', 'ra'):
            return Response(
                {"detail": "Le champ 'parent_type' doit valoir 'ne' ou 'ra'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        parent_field = 'id_ne' if parent_type == 'ne' else 'id_resultat_attendu'
        return do_reorder(self, request, parent_filter=parent_field)

    @action(detail=True, methods=['post'], url_path='move')
    def move(self, request, pk=None):
        """
        Déplace un indicateur entre niveaux d'exigence (NE) ou résultats
        attendus (RA) — #261.

        Payload : {"new_parent_type": "ne"|"ra", "new_parent_id": <int>, "position": <int>}

        Garde-fous :
        - Le nouveau parent doit exister et être dans le même plan que l'ancien.
        - Le plan doit être en brouillon (verrou #248).
        - Renumérote les siblings dans le nouveau parent.
        """
        indicateur = self.get_object()
        new_parent_type = request.data.get('new_parent_type')
        new_parent_id = request.data.get('new_parent_id')
        position = request.data.get('position', 0)

        if new_parent_type not in ('ne', 'ra') or new_parent_id is None:
            return Response(
                {"detail": "Payload invalide : 'new_parent_type' ('ne'|'ra') et 'new_parent_id' requis."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            new_parent_id = int(new_parent_id)
            position = int(position)
        except (TypeError, ValueError):
            return Response(
                {"detail": "'new_parent_id' et 'position' doivent être des entiers."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            if new_parent_type == 'ne':
                new_parent = NiveauExigence.objects.get(pk=new_parent_id)
            else:
                new_parent = ResultatAttendu.objects.get(pk=new_parent_id)
        except (NiveauExigence.DoesNotExist, ResultatAttendu.DoesNotExist):
            return Response(
                {"detail": "Parent introuvable."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Garde : même plan que la source
        source_plan = indicateur.get_plan_de_gestion()
        target_plan = new_parent.get_plan_de_gestion()
        # La cible doit être dans un plan où l'on écrit : un objet sans plan
        # (action créée sans métrique…) passait sinon dans le plan d'un autre.
        from .access import user_can_write_plan
        if target_plan is None or not user_can_write_plan(request.user, target_plan):
            return Response(
                {"detail": "Seuls les référents de ce plan et ses gestionnaires peuvent le modifier."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if source_plan and target_plan and source_plan.pk != target_plan.pk:
            return Response(
                {"detail": "Déplacement entre plans interdit."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Verrou #248 — plan doit être en statut éditable (draft uniquement)
        if target_plan and target_plan.statut not in CanModifyOnlyDraftPlan.EDITABLE_STATUSES:
            return Response(
                {"detail": "Modification interdite hors brouillon."},
                status=status.HTTP_403_FORBIDDEN,
            )

        filter_kwargs = (
            {'id_ne': new_parent.pk} if new_parent_type == 'ne'
            else {'id_resultat_attendu': new_parent.pk}
        )

        with transaction.atomic():
            if new_parent_type == 'ne':
                indicateur.id_ne = new_parent
                indicateur.id_resultat_attendu = None
            else:
                indicateur.id_ne = None
                indicateur.id_resultat_attendu = new_parent
            indicateur.ordre = position
            # #585 — DÉPLACER n'est pas PARTAGER : on efface les liaisons de
            # l'indicateur avant de le rattacher ailleurs, sinon il resterait
            # affiché sous son ancien parent en plus du nouveau. `save()`
            # recrée aussitôt la ligne du parent porteur (invariant #585).
            CorIndicateurNe.objects.filter(id_indicateur=indicateur).delete()
            CorIndicateurRa.objects.filter(id_indicateur=indicateur).delete()
            indicateur.save()

            # Renumérotation des siblings dans le nouveau parent
            siblings = (
                Indicateur.objects
                .filter(**filter_kwargs)
                .exclude(pk=indicateur.pk)
                .order_by('ordre', 'id_indicateur')
            )
            for idx, sib in enumerate(siblings):
                new_pos = idx if idx < position else idx + 1
                if sib.ordre != new_pos:
                    sib.ordre = new_pos
                    sib.save(update_fields=['ordre'])

        serializer = self.get_serializer(indicateur)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def _resolve_share_parent(self, request, indicateur):
        """#585 — Parent de partage demandé, validé pour cet indicateur.

        Renvoie ``(parent, cor_model, filtre, None)`` ou ``(None, None, None,
        Response d'erreur)``. Le partage se fait toujours entre parents de MÊME
        nature : un indicateur d'état ne peut être lié qu'à un autre niveau
        d'exigence, un indicateur de pression qu'à un autre résultat attendu —
        c'est la nature du parent porteur qui décide, l'indicateur n'ayant qu'un
        seul type de rattachement.
        """
        if indicateur.id_ne_id:
            parent_id = request.data.get('ne_id')
            if not parent_id:
                return None, None, None, Response(
                    {'detail': "ne_id requis pour un indicateur d'état."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            parent = get_object_or_404(NiveauExigence, pk=parent_id)
            return parent, CorIndicateurNe, {'id_ne': parent}, None

        if indicateur.id_resultat_attendu_id:
            parent_id = request.data.get('ra_id')
            if not parent_id:
                return None, None, None, Response(
                    {'detail': "ra_id requis pour un indicateur de pression."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            parent = get_object_or_404(ResultatAttendu, pk=parent_id)
            return parent, CorIndicateurRa, {'id_resultat_attendu': parent}, None

        return None, None, None, Response(
            {'detail': "Cet indicateur n'a aucun parent : il ne peut pas être partagé."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    @staticmethod
    def _assert_draft_or_403(plan):
        """#248 — lève une 403 si le plan n'est pas éditable (hors brouillon)."""
        if plan is None or plan.statut not in CanModifyOnlyDraftPlan.EDITABLE_STATUSES:
            return Response(
                {'detail': CanModifyOnlyDraftPlan.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    @action(detail=True, methods=['post'], url_path='link')
    def link(self, request, pk=None):
        """
        #585 — Partage cet indicateur avec un parent de plus.

        POST /api/plans/indicateurs/{id}/link/  body: { "ne_id": <int> }
        POST /api/plans/indicateurs/{id}/link/  body: { "ra_id": <int> }

        Un indicateur d'état se partage entre plusieurs **niveaux d'exigence**,
        un indicateur de pression entre plusieurs **résultats attendus**. C'est
        le MÊME indicateur, avec ses métriques et ses actions, qui apparaît sous
        chacun : toute modification se répercute partout.
        Contraintes : même plan, plan en brouillon.
        """
        indicateur = self.get_object()
        parent, cor_model, filtre, erreur = self._resolve_share_parent(request, indicateur)
        if erreur:
            return erreur

        plan = indicateur.get_plan_de_gestion()
        if plan is None or parent.get_plan_de_gestion() != plan:
            return Response(
                {'detail': "Un indicateur ne peut être lié qu'à un parent du même "
                           "plan de gestion."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        max_ordre = cor_model.objects.filter(**filtre).aggregate(m=Max('ordre'))['m']
        cor_model.objects.get_or_create(
            id_indicateur=indicateur, **filtre,
            defaults={'ordre': (max_ordre + 1) if max_ordre is not None else 0},
        )
        indicateur.id_utilisateur_maj = request.user
        indicateur.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(self.get_serializer(indicateur).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='unlink')
    def unlink(self, request, pk=None):
        """
        #585 — Retire cet indicateur d'un parent avec lequel il est partagé.

        POST /api/plans/indicateurs/{id}/unlink/  body: { "ne_id" | "ra_id" }

        Le parent **porteur** ne peut pas être détaché : ce serait un
        déplacement (cf. l'endpoint `move`), pas un départage, et l'indicateur
        se retrouverait sans parent de référence. Pour le supprimer, on le
        supprime.
        """
        indicateur = self.get_object()
        parent, cor_model, filtre, erreur = self._resolve_share_parent(request, indicateur)
        if erreur:
            return erreur

        plan = indicateur.get_plan_de_gestion()
        blocked = self._assert_draft_or_403(plan)
        if blocked:
            return blocked

        porteur_id = indicateur.id_ne_id or indicateur.id_resultat_attendu_id
        if parent.pk == porteur_id:
            return Response(
                {'detail': "Le parent porteur ne peut pas être détaché. Supprimez "
                           "l'indicateur, ou détachez-le d'un parent avec lequel "
                           "il est partagé."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cor_model.objects.filter(id_indicateur=indicateur, **filtre).delete()
        indicateur.id_utilisateur_maj = request.user
        indicateur.save(update_fields=['id_utilisateur_maj', 'date_maj'])
        return Response(self.get_serializer(indicateur).data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path=r'by-ne/(?P<ne_id>\d+)')
    def by_ne(self, request, ne_id=None):
        """
        Récupérer les indicateurs d'un niveau d'exigence.

        GET /api/plans/indicateurs/by-ne/{ne_id}/

        Inclut les indicateurs **partagés** avec ce niveau (#585), pas seulement
        ceux dont il est porteur.
        """
        ne = get_object_or_404(NiveauExigence, id_ne=ne_id)
        self.ancrer(ne)
        indicateurs = self.get_queryset().filter(niveaux_exigence=ne).distinct()
        return Response({
            'ne_id': int(ne_id),
            'ne_libelle': ne.libelle,
            'indicateurs': IndicateurSerializer(indicateurs, many=True).data,
            'total': indicateurs.count()
        })

    @action(detail=False, methods=['get'], url_path=r'by-ra/(?P<ra_id>\d+)')
    def by_resultat_attendu(self, request, ra_id=None):
        """
        Récupérer les indicateurs d'un résultat attendu.

        GET /api/plans/indicateurs/by-ra/{ra_id}/

        Inclut les indicateurs **partagés** avec ce résultat attendu (#585), pas
        seulement ceux dont il est porteur.
        """
        ra = get_object_or_404(ResultatAttendu, id_ra=ra_id)
        self.ancrer(ra)
        indicateurs = self.get_queryset().filter(resultats_attendus=ra).distinct()
        return Response({
            'ra_id': int(ra_id),
            'ra_libelle': ra.libelle,
            'indicateurs': IndicateurSerializer(indicateurs, many=True).data,
            'total': indicateurs.count()
        })

    @action(detail=True, methods=['post'])
    def duplicate(self, request, pk=None):
        """
        Duplique un indicateur (avec ses métriques et liens taxonomiques)
        sur un ou plusieurs niveaux d'exigence ou résultats attendus cibles
        (#262).

        POST /api/plans/indicateurs/{id}/duplicate/
        Body: { "ne_ids": [int], "ra_ids": [int] }

        Retourne la liste des IDs des indicateurs créés. Le clone porte le
        même nom (suffixe « (copie) ») et reprend la description, les
        métriques (avec leurs seuils de scores) et les liens taxon/
        habitat/géologie. Les mesures (données chiffrées dans le temps) ne
        sont **pas** copiées : elles restent associées à l'indicateur
        d'origine.
        """
        source = self.get_object()
        ne_ids = request.data.get('ne_ids') or []
        ra_ids = request.data.get('ra_ids') or []

        if not isinstance(ne_ids, list) or not isinstance(ra_ids, list):
            return Response(
                {'error': "ne_ids et ra_ids doivent être des listes."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not ne_ids and not ra_ids:
            return Response(
                {'error': "Au moins un niveau d'exigence ou résultat attendu cible est requis."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Le get_queryset garantit déjà que la source est accessible à
        # l'utilisateur. Pour les cibles, on vérifie qu'elles appartiennent
        # à un plan en draft accessible (CanModifyOnlyDraftPlan ne couvre
        # pas explicitement ce cas — on contrôle ici).
        targets_ne = list(NiveauExigence.objects.filter(pk__in=ne_ids).select_related('id_olt__id_enjeu__id_pg'))
        targets_ra = list(ResultatAttendu.objects.filter(pk__in=ra_ids).select_related('id_oo'))

        for ne in targets_ne:
            plan = ne.get_plan_de_gestion()
            if plan is None or plan.statut != 'draft':
                return Response(
                    {'error': f"Le niveau d'exigence {ne.id_ne} n'est pas dans un plan en brouillon."},
                    status=status.HTTP_403_FORBIDDEN,
                )
        for ra in targets_ra:
            plan = ra.get_plan_de_gestion()
            if plan is None or plan.statut != 'draft':
                return Response(
                    {'error': f"Le résultat attendu {ra.id_ra} n'est pas dans un plan en brouillon."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        with transaction.atomic():
            created = []
            for ne in targets_ne:
                created.append(self._clone_indicateur(source, id_ne=ne, id_resultat_attendu=None, user=request.user))
            for ra in targets_ra:
                created.append(self._clone_indicateur(source, id_ne=None, id_resultat_attendu=ra, user=request.user))

        return Response({
            'created_ids': [ind.id_indicateur for ind in created],
            'count': len(created),
        }, status=status.HTTP_201_CREATED)

    @staticmethod
    def _clone_indicateur(source: Indicateur, id_ne, id_resultat_attendu, user) -> Indicateur:
        """
        Clone un indicateur sur un nouveau parent. Copie : champs simples,
        métriques (avec seuils de scores), liens taxonomiques. Ne copie
        PAS les mesures (données dans le temps qui restent rattachées
        à l'instance d'origine).
        """
        new_ind = Indicateur.objects.create(
            id_ne=id_ne,
            id_resultat_attendu=id_resultat_attendu,
            nom_indicateur=f"{source.nom_indicateur} (copie)",
            description=source.description,
            type_indicateur=source.type_indicateur,
            est_standardise=source.est_standardise,
            id_utilisateur_ajout=user,
        )
        # Cloner les métriques
        for met in source.metriques.all():
            Metrique.objects.create(
                id_indicateur=new_ind,
                nom_metrique=met.nom_metrique,
                description=met.description,
                type_metrique=met.type_metrique,
                unite=met.unite,
                ponderation=met.ponderation,
                etat_reference=met.etat_reference,
                score_1_inf=met.score_1_inf, score_1_sup=met.score_1_sup,
                score_2_inf=met.score_2_inf, score_2_sup=met.score_2_sup,
                score_3_inf=met.score_3_inf, score_3_sup=met.score_3_sup,
                score_4_inf=met.score_4_inf, score_4_sup=met.score_4_sup,
                score_5_inf=met.score_5_inf, score_5_sup=met.score_5_sup,
                id_utilisateur_ajout=user,
            )
        # Cloner les liens géologiques
        for cor in source.geologies.all():
            CorIndicateurGeologie.objects.create(
                id_indicateur=new_ind,
                id_inpg=cor.id_inpg,
                nom=cor.nom,
            )
        return new_ind


class MetriqueViewSet(SuppressionSansPerteDeSuiviMixin, LectureExplorationMixin, viewsets.ModelViewSet):
    """
    ViewSet pour les Métriques.

    Endpoints:
    - GET /api/plans/metriques/ - Liste
    - GET /api/plans/metriques/{id}/ - Détail
    - POST /api/plans/metriques/ - Créer
    - PATCH /api/plans/metriques/{id}/ - Modifier
    - DELETE /api/plans/metriques/{id}/ - Supprimer
    - GET /api/plans/metriques/by-indicateur/{indicateur_id}/ - Par indicateur
    """

    queryset = Metrique.objects.select_related(
        'id_indicateur', 'type_metrique', 'format_metrique',
        'id_utilisateur_ajout', 'id_utilisateur_maj'
    ).prefetch_related('mesures', 'mesures__id_utilisateur_ajout')

    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly, CanModifyOnlyDraftPlan]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = MetriqueFilter
    search_fields = ['nom_metrique', 'description']
    ordering_fields = ['nom_metrique', 'date_ajout', 'date_maj', 'id_metrique']
    ordering = ['id_metrique']

    def get_plan_for_payload(self, data):
        """#248 — check draft à la création via l'indicateur parent."""
        indicateur_id = data.get('id_indicateur')
        if not indicateur_id:
            return None
        try:
            return Indicateur.objects.select_related(
                'id_ne__id_olt__id_enjeu', 'id_resultat_attendu'
            ).get(pk=indicateur_id).get_plan_de_gestion()
        except Indicateur.DoesNotExist:
            return None

    def get_serializer_class(self):
        if self.action == 'list':
            return MetriqueListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return MetriqueCreateSerializer
        return MetriqueSerializer

    actions_exploration = ('retrieve', 'by_indicateur')

    def get_queryset(self):
        return scope_by_plan(
            self.queryset, self.request.user,
            prefix_paths('id_indicateur', INDICATEUR_TO_PG_PATHS),
            exploration=self.lecture_exploration(),
        )

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['get'], url_path=r'by-indicateur/(?P<indicateur_id>\d+)')
    def by_indicateur(self, request, indicateur_id=None):
        """
        Récupérer les métriques d'un indicateur.

        GET /api/plans/metriques/by-indicateur/{indicateur_id}/
        """
        indicateur = get_object_or_404(Indicateur, id_indicateur=indicateur_id)
        self.ancrer(indicateur)
        metriques = self.get_queryset().filter(id_indicateur=indicateur)
        return Response({
            'indicateur_id': int(indicateur_id),
            'indicateur_nom': indicateur.nom_indicateur,
            'metriques': MetriqueSerializer(metriques, many=True).data,
            'total': metriques.count()
        })


class MesureViewSet(viewsets.ModelViewSet):
    """
    ViewSet pour les Mesures.

    Endpoints:
    - GET /api/plans/mesures/ - Liste
    - GET /api/plans/mesures/{id}/ - Détail
    - POST /api/plans/mesures/ - Créer
    - PATCH /api/plans/mesures/{id}/ - Modifier
    - DELETE /api/plans/mesures/{id}/ - Supprimer
    - GET /api/plans/mesures/by-metrique/{metrique_id}/ - Par métrique
    """

    queryset = Mesure.objects.select_related(
        'id_metrique', 'id_utilisateur_ajout', 'id_utilisateur_maj'
    )

    # Pas de CanModifyOnlyDraftPlan : une Mesure est une valeur *réalisée*
    # (indicateur de réponse, datée via date_mesure), saisie pendant la vie
    # active du plan — comme la réalisation annuelle (RealisationOperationAnnee).
    # Le verrou « brouillon uniquement » (#248) bloquait à tort cette saisie sur
    # un plan validé (403 à l'enregistrement d'un indicateur de réponse).
    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly]
    # Données de suivi : périmètre de saisie des suivis, pas l'écriture du contenu.
    ecriture_de_suivi = True
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = MesureFilter
    search_fields = ['valeur', 'commentaire']
    ordering_fields = ['date_mesure', 'date_ajout', 'date_maj']
    ordering = ['-date_mesure', '-date_ajout']

    def get_plan_for_payload(self, data):
        """#248 — check draft à la création via la métrique parent."""
        metrique_id = data.get('id_metrique')
        if not metrique_id:
            return None
        try:
            return Metrique.objects.select_related(
                'id_indicateur__id_ne__id_olt__id_enjeu',
                'id_indicateur__id_resultat_attendu',
            ).get(pk=metrique_id).get_plan_de_gestion()
        except Metrique.DoesNotExist:
            return None

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return MesureCreateSerializer
        return MesureSerializer

    # #542 — Une mesure remonte au plan par le parent de son indicateur, qui est
    # SOIT un Niveau d'Exigence (id_ne), SOIT un Résultat Attendu
    # (id_resultat_attendu) — jamais les deux (cf. Indicateur.clean). Le RA passe
    # par un OO, rattaché soit à des pressions (cas Enjeu), soit directement à un
    # enjeu (cas FCR, #337). Le scoping ne traitait que le chemin NE : les mesures
    # des indicateurs de réponse (souvent rattachés à un RA) étaient exclues de
    # tout GET pour les non super-admins → « le réalisé disparaît » (#542).
    _PG_PATHS = prefix_paths('id_metrique__id_indicateur', INDICATEUR_TO_PG_PATHS)

    def get_queryset(self):
        # Les mesures sont du suivi (#610) : lues dans le périmètre de lecture
        # des suivis (#740), jamais par le rédacteur externe (#700).
        from .access import scope_suivi_by_plan
        return scope_suivi_by_plan(self.queryset, self.request.user, self._PG_PATHS, lecture=True)

    def _mesure_existante(self, data):
        metrique, jour = data.get('id_metrique'), data.get('date_mesure')
        if not metrique or not jour:
            return None
        try:
            return Mesure.objects.filter(id_metrique_id=metrique, date_mesure=jour).first()
        except (TypeError, ValueError, ValidationError):
            return None

    @extend_schema(
        summary="Créer (ou mettre à jour) la mesure d'une métrique à une date",
        description=(
            "Idempotent sur (métrique, date de mesure) : si la métrique a déjà une "
            "mesure à cette date, elle est mise à jour et la réponse est 200 ; sinon "
            "la mesure est créée (201). Une saisie rejouée après un échec partiel ne "
            "crée donc pas de doublon (#859)."
        ),
        request=MesureCreateSerializer,
        responses={201: MesureCreateSerializer, 200: MesureCreateSerializer},
    )
    def create(self, request, *args, **kwargs):
        """#859 — Idempotent sur (métrique, date) : une mesure qui existe déjà à
        cette date est mise à jour (200) au lieu d'être dupliquée. La saisie
        du suivi, rejouée après un échec partiel, ne recrée plus ses mesures."""
        existante = self._mesure_existante(request.data)
        if existante is None:
            try:
                with transaction.atomic():
                    return super().create(request, *args, **kwargs)
            except IntegrityError:
                existante = self._mesure_existante(request.data)  # créée entre-temps
                if existante is None:
                    raise
        self.check_object_permissions(request, existante)
        serializer = self.get_serializer(existante, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_ajout=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['get'], url_path=r'by-metrique/(?P<metrique_id>\d+)')
    def by_metrique(self, request, metrique_id=None):
        """
        Récupérer les mesures d'une métrique.

        GET /api/plans/mesures/by-metrique/{metrique_id}/
        """
        metrique = get_object_or_404(Metrique, id_metrique=metrique_id)
        mesures = self.get_queryset().filter(id_metrique=metrique)
        return Response({
            'metrique_id': int(metrique_id),
            'metrique_nom': metrique.nom_metrique,
            'mesures': MesureSerializer(mesures, many=True).data,
            'total': mesures.count()
        })


# =============================================================================
# IndicateurMesure — saisie annuelle au niveau indicateur (override manuel
# + calcul auto exposé pour le frontend)
# =============================================================================


def _coerce_float(value):
    """#423 — Convertit une valeur en float en tolérant la virgule décimale
    française (« 20,6 » → 20.6). Retourne None si non convertible."""
    if value is None:
        return None
    try:
        return float(str(value).replace(',', '.').strip())
    except (TypeError, ValueError):
        return None


def _palier_inclusivity(metrique, level):
    """#423 / #545 / #554 — Inclusivité des bornes d'un palier, cohérente avec
    l'affichage (notation par crochets) ET **sens-aware**.

    L'inclusivité d'une frontière est portée par le flag ``score_L_sup_inclusive``
    du niveau L qui a cette frontière comme borne SUP ; la valeur-frontière
    appartient à L si le flag est True (sinon au palier voisin de valeur
    supérieure). En croissant le voisin de valeur inférieure d'un niveau est
    ``level-1`` ; en décroissant c'est ``level+1`` (l'ordre des valeurs est
    inversé). Une borne absente (``None``) = palier ouvert (±∞), inclusivité sans
    objet. Les anciens raccourcis « niveau 1 → inf inclusive / niveau 5 → sup
    inclusive » étaient corrects en croissant mais faux en décroissant (où c'est
    le niveau 5 qui est ouvert vers le bas et le niveau 1 ouvert vers le haut).
    """
    dec = getattr(metrique, 'sens_variation', 'CROISSANT') == 'DECROISSANT'

    # Borne inf : frontière partagée avec le voisin de VALEUR inférieure, dont le
    # flag sup décide de quel côté tombe la valeur-frontière.
    if getattr(metrique, f'score_{level}_inf', None) is None:
        inf_inclusive = True  # palier ouvert vers le bas
    else:
        lower_neighbour = level + 1 if dec else level - 1
        if lower_neighbour < 1 or lower_neighbour > 5:
            # Borne extrême (has_borne_scoreN) sans voisin de valeur inférieure :
            # inclusive par défaut, comme « ≥ » / « ≤ » dans l'éditeur.
            inf_inclusive = True
        else:
            flag = getattr(metrique, f'score_{lower_neighbour}_sup_inclusive', None)
            # La frontière appartient au voisin inférieur si son sup est inclusif ;
            # donc ce palier-ci ne l'inclut (inf inclusive) que si ce flag est False.
            inf_inclusive = (flag is False)

    # Borne sup : portée par le propre flag du niveau.
    if getattr(metrique, f'score_{level}_sup', None) is None:
        sup_inclusive = True  # palier ouvert vers le haut
    else:
        cur = getattr(metrique, f'score_{level}_sup_inclusive', None)
        sup_inclusive = (cur is not False)

    return inf_inclusive, sup_inclusive


def _resolve_metrique_mnemonique(metrique) -> str:
    """Type de métrique (TEXTE / CHIFFRE / NUMERIQUE). Miroir du frontend
    ``resolveMnemonique`` : lit ``type_metrique.mnemonique`` si présent, sinon
    déduit du contenu (libellés → TEXTE, valeurs discrètes → CHIFFRE, seuils →
    NUMERIQUE). Les ``MetriqueScoreBlock`` (sans ``type_metrique``) sont toujours
    numériques (seuils uniquement)."""
    mnem = getattr(getattr(metrique, 'type_metrique', None), 'mnemonique', None)
    if mnem:
        return mnem
    has_labels = any((getattr(metrique, f'score_{l}_label', None) or '').strip() for l in range(1, 6))
    has_vals = any(getattr(metrique, f'score_{l}_val', None) is not None for l in range(1, 6))
    has_bounds = any(getattr(metrique, f'score_{l}_inf', None) is not None
                     or getattr(metrique, f'score_{l}_sup', None) is not None for l in range(1, 6))
    if has_labels and not has_bounds:
        return 'TEXTE'
    if has_vals and not has_bounds:
        return 'CHIFFRE'
    return 'NUMERIQUE'


def _value_to_score(value, metrique) -> int | None:
    """Convertit une valeur en score 1-5 selon la grille de la métrique.

    Type-aware (#452), miroir du frontend ``computeMetriqueScore`` :
      - TEXTE   : le libellé saisi doit correspondre à un ``score_i_label`` ;
      - CHIFFRE : la valeur doit correspondre exactement à un ``score_i_val`` ;
      - NUMERIQUE : intervalle de seuils avec inclusivité des bornes (#423).
    """
    inactive = set(getattr(metrique, 'inactive_levels', None) or [])
    mnem = _resolve_metrique_mnemonique(metrique)

    if mnem == 'TEXTE':
        if value is None:
            return None
        v = str(value).strip()
        if not v:
            return None
        # #453 — un même libellé défini sur ≥2 niveaux rend la valeur ambiguë :
        # pas d'auto-calcul (score indéterminé → saisie manuelle).
        matches = [
            i for i in range(1, 6)
            if i not in inactive
            and (getattr(metrique, f'score_{i}_label', None) or '').strip()
            and (getattr(metrique, f'score_{i}_label', None) or '').strip() == v
        ]
        return matches[0] if len(matches) == 1 else None

    if mnem == 'CHIFFRE':
        v = _coerce_float(value)
        if v is None:
            return None
        # #453 — même valeur chiffrée sur ≥2 niveaux : ambigu → indéterminé.
        matches = [
            i for i in range(1, 6)
            if i not in inactive
            and getattr(metrique, f'score_{i}_val', None) is not None
            and float(getattr(metrique, f'score_{i}_val')) == v
        ]
        return matches[0] if len(matches) == 1 else None

    # NUMERIQUE — seuils
    v = _coerce_float(value)
    if v is None:
        return None
    for i in range(1, 6):
        if i in inactive:
            continue
        inf = getattr(metrique, f'score_{i}_inf', None)
        sup = getattr(metrique, f'score_{i}_sup', None)
        # #423 — une borne absente = palier ouvert (-∞ / +∞). Les paliers
        # extrêmes (très mauvais ouvert vers le bas, très bon ouvert vers le
        # haut) étaient ignorés à tort, ce qui décalait le score d'un cran.
        if inf is None and sup is None:
            continue
        # #423 — respecter l'inclusivité des bornes : « 35 » dans ]35;50] doit
        # tomber dans le palier dont la borne sup vaut 35 (35 inclus), pas dans
        # celui dont la borne inf vaut 35 (35 exclu).
        inf_incl, sup_incl = _palier_inclusivity(metrique, i)
        lower_ok = inf is None or (v >= float(inf) if inf_incl else v > float(inf))
        upper_ok = sup is None or (v <= float(sup) if sup_incl else v < float(sup))
        if lower_ok and upper_ok:
            return i
    return None


def combine_block_scores(tokens):
    """#247 — Évalue une expression de scores de blocs combinés par ET/OU avec
    parenthèses.

    - Opérandes : score 1-5 d'un bloc, ou ``None`` si non renseigné/non scorable.
    - Opérateurs : ``'AND'`` (= min, « il faut que tous soient bons ») et ``'OR'``
      (= max, « il suffit qu'un soit bon »). Précédence **AND > OR**, associativité
      gauche ; les parenthèses (``'lparen'`` / ``'rparen'``) priment.
    - ``None`` est neutre : ``op(None, x) == x`` (un bloc non renseigné n'impose rien) ;
      un groupe entièrement ``None`` vaut ``None``.

    ``tokens`` : liste de tuples ``('val', int|None)`` / ``('op', 'AND'|'OR')`` /
    ``('lparen',)`` / ``('rparen',)``. Retourne un int 1-5 ou ``None``.
    """
    prec = {'OR': 1, 'AND': 2}

    def _apply(op, a, b):
        if a is None:
            return b
        if b is None:
            return a
        return min(a, b) if op == 'AND' else max(a, b)

    values = []
    ops = []

    def _reduce():
        if len(values) < 2 or not ops:
            return
        op = ops.pop()
        b = values.pop()
        a = values.pop()
        values.append(_apply(op, a, b))

    for tok in tokens:
        kind = tok[0]
        if kind == 'val':
            values.append(tok[1])
        elif kind == 'op':
            while ops and ops[-1] != '(' and prec[ops[-1]] >= prec[tok[1]]:
                _reduce()
            ops.append(tok[1])
        elif kind == 'lparen':
            ops.append('(')
        elif kind == 'rparen':
            while ops and ops[-1] != '(':
                _reduce()
            if ops and ops[-1] == '(':
                ops.pop()
    while ops:
        if ops[-1] == '(':
            ops.pop()
            continue
        _reduce()
    return values[0] if values else None


def _explicit_niveau(mesure, metrique) -> int | None:
    """#453 — Palier explicitement choisi sur une grille discrète, s'il est valide.

    Renvoie ``None`` (→ déduction par la valeur) dès que le niveau mémorisé n'est
    plus exploitable :
      - aucun niveau enregistré (mesures antérieures au champ, saisie libre) ;
      - grille NUMERIQUE (les paliers sont des intervalles, pas des choix) ;
      - palier désactivé ou vidé depuis la saisie (la grille a été modifiée) ;
      - mesure vidée de sa valeur.

    Ce repli garantit qu'un niveau devenu incohérent ne fige pas un score faux.
    """
    niveau = getattr(mesure, 'niveau', None)
    if not niveau or not (1 <= niveau <= 5):
        return None
    if not str(mesure.valeur or '').strip():
        return None

    mnem = _resolve_metrique_mnemonique(metrique)
    if mnem not in ('TEXTE', 'CHIFFRE'):
        return None
    if niveau in set(getattr(metrique, 'inactive_levels', None) or []):
        return None

    # Le palier doit toujours exister dans la grille.
    field = f'score_{niveau}_label' if mnem == 'TEXTE' else f'score_{niveau}_val'
    palier = getattr(metrique, field, None)
    if palier is None or (mnem == 'TEXTE' and not str(palier).strip()):
        return None
    return niveau


def _mesure_to_score(mesure, metrique) -> int | None:
    """Score 1-5 d'une mesure pour une métrique.

    Mono-bloc → ``_value_to_score(mesure.valeur, metrique)`` (comportement historique).
    Multi-blocs (NUMERIQUE, ``score_blocks`` non vide) → chaque bloc est scoré via sa
    propre valeur (principal = ``valeur`` ; complémentaire ``b`` = ``valeurs_blocs[position]``)
    puis la formule ET/OU + parenthèses est évaluée (cf. :func:`combine_block_scores`).
    """
    if mesure is None:
        return None
    blocks = list(metrique.score_blocks.all())
    if not blocks:
        # #453 — grille discrète : si l'utilisateur a explicitement choisi un
        # palier (liste déroulante), il fait foi. Indispensable quand plusieurs
        # niveaux portent le même libellé / le même chiffre : la valeur seule est
        # alors ambiguë. Le niveau n'est retenu que s'il est encore cohérent avec
        # la grille (palier actif), sinon on retombe sur la déduction par valeur.
        niveau = _explicit_niveau(mesure, metrique)
        if niveau is not None:
            return niveau
        return _value_to_score(mesure.valeur, metrique)

    valeurs_blocs = mesure.valeurs_blocs or {}
    # Séquence [principal] + blocs complémentaires (ordonnés par position via Meta).
    entries = [(
        metrique, mesure.valeur,
        getattr(metrique, 'group_open', 0) or 0,
        getattr(metrique, 'group_close', 0) or 0,
        None,
    )]
    for b in blocks:
        entries.append((
            b, valeurs_blocs.get(str(b.position)),
            b.group_open or 0, b.group_close or 0, b.logical_op or 'OR',
        ))

    tokens = []
    for i, (block_obj, val, group_open, group_close, op) in enumerate(entries):
        if i > 0:
            tokens.append(('op', op))
        tokens.extend([('lparen',)] * group_open)
        tokens.append(('val', _value_to_score(val, block_obj)))
        tokens.extend([('rparen',)] * group_close)
    return combine_block_scores(tokens)


def arrondi_score(moyenne: float) -> int:
    """#867 — Niveau 1-5 d'une moyenne de scores : arrondi à l'entier le plus
    proche, x,5 vers le haut, comme l'écran (`Math.round`). `round()` de Python
    arrondit au pair (2,5 → 2) : le score pré-rempli différait alors d'un point
    de celui affiché."""
    import math
    return max(1, min(5, math.floor(moyenne + 0.5)))


def _compute_indicator_auto_score(indicateur: Indicateur, annee: int):
    """
    Calcule le score auto d'un indicateur pour une année donnée :
    moyenne pondérée des scores 1-5 de chaque métrique (la mesure
    retenue est la plus récente de l'année).

    Retourne {
        'score': 1-5 | None,
        'has_data': bool,                 # vrai si au moins une métrique scorée
        'per_metrique': [{ id_metrique, score, valeur }],
    }.
    """
    from datetime import date as _date
    metriques = indicateur.metriques.all()
    per_met = []
    weighted_sum = 0.0
    weight_total = 0.0
    has_any = False
    for met in metriques:
        # Mesure de l'année (la plus récente sur cette année)
        mesure = (
            met.mesures
            .filter(date_mesure__year=annee)
            .order_by('-date_mesure', '-date_ajout')
            .first()
        )
        if mesure is None:
            # Fallback : prendre la mesure la plus récente toutes années
            mesure = met.mesures.order_by('-date_mesure', '-date_ajout').first()
        # #247 — score combiné multi-blocs (mono-bloc = comportement historique).
        score = _mesure_to_score(mesure, met)
        weight = float(met.ponderation) if met.ponderation else 1.0
        per_met.append({
            'id_metrique': met.id_metrique,
            'score': score,
            'valeur': mesure.valeur if mesure else None,
            'ponderation': weight,
        })
        if score is not None:
            has_any = True
            weighted_sum += score * weight
            weight_total += weight
    if not has_any or weight_total == 0:
        return {'score': None, 'has_data': False, 'per_metrique': per_met}
    score_avg = arrondi_score(weighted_sum / weight_total)
    return {'score': score_avg, 'has_data': True, 'per_metrique': per_met}


def _can_manage_indicateur_global(user, indicateur):
    """
    #356 — Droit de surcharger l'évaluation GLOBALE d'un indicateur.
    Réservé à qui gère le plan (`user_can_manage_plan`, même règle que
    `peut_gerer` côté interface).
    """
    from .access import has_global_plan_access, user_can_manage_plan
    if has_global_plan_access(user):
        return True
    plan = indicateur.get_plan_de_gestion()
    return plan is not None and user_can_manage_plan(user, plan)


def _indicateur_du_suivi(request, id_indicateur, lecture):
    """Indicateur désigné par son identifiant, dans le périmètre des suivis.

    Scores, surcharges et évaluations sont des données de suivi : sans ce
    contrôle, tout compte qui connaissait (ou devinait) l'identifiant les
    lisait et les écrivait, quel que soit le plan.
    """
    from .access import assert_suivi_access
    indicateur = get_object_or_404(Indicateur, pk=id_indicateur)
    assert_suivi_access(request.user, indicateur.get_plan_de_gestion(), lecture=lecture)
    return indicateur

class IndicateurMesureViewSet(viewsets.ModelViewSet):
    """
    ViewSet pour la saisie annuelle au niveau Indicateur (override manuel).

    Endpoints:
    - GET    /api/plans/indicateur-mesures/            Liste (filtrable)
    - GET    /api/plans/indicateur-mesures/{id}/       Détail
    - POST   /api/plans/indicateur-mesures/            Créer
    - PATCH  /api/plans/indicateur-mesures/{id}/       Modifier
    - DELETE /api/plans/indicateur-mesures/{id}/       Supprimer
    - POST   /api/plans/indicateur-mesures/upsert/     Upsert par (indicateur, annee)
    - GET    /api/plans/indicateur-mesures/auto-score/?id_indicateur=X&annee=Y
                                                      Score auto calculé
    - GET    /api/plans/indicateur-mesures/resolved/?id_indicateur=X&annee=Y
                                                      Score effectif (override si présent, sinon auto)
    """

    queryset = IndicateurMesure.objects.select_related(
        'id_indicateur', 'id_indicateur__id_ne__id_olt__id_enjeu',
        'id_indicateur__id_resultat_attendu__id_oo',
    )
    serializer_class = IndicateurMesureSerializer
    permission_classes = [permissions.IsAuthenticated, IsReferentOrReadOnly]
    # Données de suivi : périmètre de saisie des suivis, pas l'écriture du contenu.
    ecriture_de_suivi = True
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = {
        'id_indicateur': ['exact'],
        'annee': ['exact', 'gte', 'lte'],
    }
    ordering = ['-annee']

    def get_queryset(self):
        # #610 — le scoping manquait totalement : toute personne « référente »
        # d'un site quelconque lisait les saisies annuelles de tous les plans.
        return scope_by_plan(
            self.queryset, self.request.user,
            prefix_paths('id_indicateur', INDICATEUR_TO_PG_PATHS),
        )

    def perform_create(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    def perform_update(self, serializer):
        serializer.save(id_utilisateur_maj=self.request.user)

    @action(detail=False, methods=['post'], url_path='upsert')
    def upsert(self, request):
        """Crée ou met à jour la saisie d'un (indicateur, année)."""
        id_ind = request.data.get('id_indicateur')
        annee = request.data.get('annee')
        if not id_ind or annee is None:
            return Response(
                {'detail': 'id_indicateur et annee sont requis.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            annee = int(annee)
        except (TypeError, ValueError):
            return Response({'detail': 'annee invalide.'}, status=status.HTTP_400_BAD_REQUEST)

        indicateur = _indicateur_du_suivi(request, id_ind, lecture=False)
        # #830 — une saisie refusée ne laisse pas de ligne vide derrière elle :
        # au transfert du suivi entre versions (#803), une année présente sur
        # la nouvelle version « prime » sur celle de l'ancienne.
        with transaction.atomic():
            instance, _ = IndicateurMesure.objects.get_or_create(
                id_indicateur=indicateur, annee=annee,
            )
            serializer = self.get_serializer(instance, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save(id_utilisateur_maj=request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='auto-score')
    def auto_score(self, request):
        """Score auto d'un indicateur pour une année donnée."""
        id_ind = request.query_params.get('id_indicateur')
        annee = request.query_params.get('annee')
        if not id_ind or annee is None:
            return Response(
                {'detail': 'id_indicateur et annee sont requis.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            annee = int(annee)
        except (TypeError, ValueError):
            return Response({'detail': 'annee invalide.'}, status=status.HTTP_400_BAD_REQUEST)
        indicateur = _indicateur_du_suivi(request, id_ind, lecture=True)
        result = _compute_indicator_auto_score(indicateur, annee)
        return Response({
            'id_indicateur': indicateur.id_indicateur,
            'annee': annee,
            **result,
        })

    @action(detail=False, methods=['get'], url_path='resolved')
    def resolved(self, request):
        """
        Score effectif d'un indicateur pour une année donnée :
        retourne le score_override s'il existe, sinon le score auto calculé.
        """
        id_ind = request.query_params.get('id_indicateur')
        annee = request.query_params.get('annee')
        if not id_ind or annee is None:
            return Response(
                {'detail': 'id_indicateur et annee sont requis.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            annee = int(annee)
        except (TypeError, ValueError):
            return Response({'detail': 'annee invalide.'}, status=status.HTTP_400_BAD_REQUEST)
        indicateur = _indicateur_du_suivi(request, id_ind, lecture=True)
        auto = _compute_indicator_auto_score(indicateur, annee)
        override = IndicateurMesure.objects.filter(
            id_indicateur=indicateur, annee=annee, score_override__isnull=False,
        ).first()
        return Response({
            'id_indicateur': indicateur.id_indicateur,
            'annee': annee,
            # #424 — id de l'override pour permettre au front de le supprimer
            # (repassage en calcul automatique).
            'id_indicateur_mesure': override.id_indicateur_mesure if override else None,
            'score_auto': auto['score'],
            'score_override': override.score_override if override else None,
            'commentaire_override': override.commentaire_override if override else None,
            'is_overridden': override is not None,
            'score_effective': override.score_override if override else auto['score'],
            'per_metrique': auto['per_metrique'],
        })

    @staticmethod
    def _global_eval_payload(indicateur):
        """État effectif de l'évaluation globale d'un indicateur (#356)."""
        override = indicateur.get_evaluation_globale()
        return {
            'id_indicateur': indicateur.id_indicateur,
            'score_override': override.score_override if override else None,
            'commentaire': override.commentaire_override if override else None,
            'manuel': bool(override and override.score_override is not None),
        }

    @action(detail=False, methods=['get', 'post', 'delete'],
            url_path=r'global-evaluation/(?P<indicateur_id>\d+)')
    def global_evaluation(self, request, indicateur_id=None):
        """
        #356 — Surcharge manuelle de l'évaluation GLOBALE d'un indicateur.

        GET    /api/plans/indicateur-mesures/global-evaluation/{indicateur_id}/
          → surcharge effective (score_override, commentaire, manuel).
        POST   …  body { score_override?, commentaire_override? }
          → pose/met à jour. Les deux sont optionnels : un commentaire seul est
            possible (n'active pas le mode manuel). Le score calculé ne change pas ;
            score_override ne fait que changer l'icône d'interprétation affichée.
        DELETE …  → retire la surcharge (retour au calcul automatique, commentaire effacé).

        Écritures réservées aux gestionnaires du plan. Non verrouillé brouillon
        (donnée de suivi, éditable après validation).
        """
        indicateur = _indicateur_du_suivi(request, indicateur_id, lecture=True)

        if request.method == 'GET':
            return Response(self._global_eval_payload(indicateur))

        if not _can_manage_indicateur_global(request.user, indicateur):
            return Response(
                {'detail': "Action réservée aux gestionnaires du plan."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if request.method == 'DELETE':
            IndicateurRealisationGlobale.objects.filter(id_indicateur=indicateur).delete()
            return Response(self._global_eval_payload(indicateur))

        # POST — score et/ou commentaire (au moins l'un des deux requis).
        score = request.data.get('score_override')
        commentaire = request.data.get('commentaire_override')
        if score in (None, '') and commentaire is None:
            return Response(
                {'detail': 'score_override ou commentaire_override est requis.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if score in (None, ''):
            score_value = None
        else:
            try:
                score_value = int(score)
            except (TypeError, ValueError):
                return Response({'detail': 'score_override invalide.'},
                                status=status.HTTP_400_BAD_REQUEST)
            if not (1 <= score_value <= 5):
                return Response({'detail': 'score_override doit être entre 1 et 5.'},
                                status=status.HTTP_400_BAD_REQUEST)
        IndicateurRealisationGlobale.objects.update_or_create(
            id_indicateur=indicateur,
            defaults={
                'score_override': score_value,
                'commentaire_override': commentaire or '',
                'id_utilisateur_maj': request.user,
            },
        )
        return Response(self._global_eval_payload(indicateur))
