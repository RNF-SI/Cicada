"""
Périmètre de LECTURE d'un plan de gestion et de son contenu (#610).

Règle métier : un utilisateur *lié* à un plan de gestion doit pouvoir consulter
l'intégralité de son contenu en lecture seule, même s'il n'est pas « référent ».
Est considéré comme lié :

- membre ou référent du plan (``CorRolePlan``) ;
- référent du plan via le M2M ``PlanGestion.referents`` ;
- utilisateur rattaché à un des sites du plan (``CorRoleSite``) ;
- utilisateur d'un organisme gestionnaire d'un des sites du plan.

#714 — Être **organisme rédacteur** n'ouvre plus le plan à ses utilisateurs :
c'est une mention (qui a rédigé), pas un droit. Un bureau d'étude dont un
rédacteur externe est rattaché au plan devient organisme rédacteur, mais ses
autres salariés n'ont pas à voir ce plan. Seul le rattachement individuel
(membre / référent) et la gestion d'un site donnent accès.

Ce périmètre est **le même** que celui de ``PlanGestionViewSet.get_queryset()`` :
voir le plan implique voir son contenu. Les helpers ci-dessous factorisent cette
logique, auparavant dupliquée dans une vingtaine de ``get_queryset()`` avec des
variantes divergentes (certaines ouvraient tout plan ``statut='valide'`` à
n'importe quel compte, d'autres ignoraient les membres ou les référents).

L'écriture reste gouvernée par ``IsReferent`` + ``CanModifyOnlyDraftPlan``.
"""
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

from .models import CorRolePlan, PlanGestion


# Chemins ORM menant d'un Indicateur à son plan : via le niveau d'exigence
# (indicateur d'état) ou via le résultat attendu (indicateur de pression),
# lui-même rattaché à un OO par ses pressions ou directement par un enjeu (#337).
# Un indicateur de réponse, propre à une action, suit le même chemin que
# l'indicateur d'état ou de pression auquel l'action est rattachée.
INDICATEUR_TO_PG_PATHS = (
    'id_ne__id_olt__id_enjeu__id_pg',
    'id_resultat_attendu__id_oo__pressions__id_facteur_influence__enjeux__id_pg',
    'id_resultat_attendu__id_oo__id_enjeu__id_pg',
)


def ids_indicateurs_reponse(plan) -> set:
    """Identifiants des indicateurs de réponse d'UN plan.

    Un indicateur de réponse se saisit dans une action et lui appartient. Il est
    rangé sous le niveau d'exigence ou le résultat attendu de l'action pour le
    contexte, sans être pour autant un indicateur d'état ou de pression : tout
    affichage qui parcourt l'arborescence par ses indicateurs l'écarte (#477).
    """
    from .models_indicateurs import Indicateur

    du_plan = Q()
    for chemin in INDICATEUR_TO_PG_PATHS:
        du_plan |= Q(**{chemin: plan})
    return set(
        Indicateur.objects
        .filter(du_plan, type_indicateur__mnemonique='REPONSE')
        .values_list('pk', flat=True)
    )


def prefix_paths(prefix, paths):
    """Préfixe une série de chemins ORM (``'id_indicateur'`` + ``'id_ne__…'``)."""
    return tuple(f'{prefix}__{path}' for path in paths)


# Chemins ORM menant d'une Operation à son plan : par son suivi/inventaire en
# priorité, sinon par son indicateur ou par une de ses métriques.
OPERATION_TO_PG_PATHS = (
    prefix_paths('metriques__id_indicateur', INDICATEUR_TO_PG_PATHS)
    + prefix_paths('id_indicateur', INDICATEUR_TO_PG_PATHS)
    + ('id_suivi__id_pg',)
)


def plan_operation_ids(plan) -> set:
    """Identifiants des actions d'UN plan, par tous les chemins de l'arborescence.

    #671 — les exports ne suivaient que la branche NE → OLT → enjeu et
    perdaient les actions rattachées par pressions / résultats attendus.
    Une requête simple par chemin plutôt qu'un seul filtre OR-é : ce dernier
    dépasse 60 jointures et bascule le planificateur en GEQO sur une base
    sans statistiques (cf. `_plan_realisations()`).
    """
    from .models_operations import Operation

    ids = set()
    for path in OPERATION_TO_PG_PATHS:
        ids.update(Operation.objects.filter(**{path: plan}).values_list('pk', flat=True))
    return ids


def has_global_plan_access(user) -> bool:
    """Vrai pour les rôles qui voient tous les plans (super admin, rédacteur principal)."""
    return user.is_super_admin() or user.is_redacteur_principal()


def plan_scope_q(user) -> Q:
    """
    Construit le ``Q`` de filtrage des ``PlanGestion`` accessibles à ``user``.

    Ne doit pas être appelé pour un utilisateur à accès global :
    cf. :func:`has_global_plan_access`.
    """
    organisme = user.id_organisme if user.id_organisme_id else None

    # Admin organisme : les plans des sites dont son organisme est gestionnaire
    # (#714 — être organisme rédacteur n'ouvre pas le plan).
    if user.is_admin_organisme() and organisme is not None:
        return Q(sites__site__corogsite__uuid_og=organisme)

    direct = (
        Q(pk__in=CorRolePlan.objects.filter(id_role=user).values('plan_de_gestion_id')) |
        Q(referents=user)
    )
    # #700 — Rédacteur externe : uniquement les plans auxquels il a été
    # rattaché à sa demande. Ni ses sites, ni son organisme (un bureau d'étude
    # n'est pas gestionnaire des plans qu'il rédige) n'ouvrent d'autres plans.
    if user.is_redacteur():
        return direct

    scope = direct | Q(sites__site__corrolesite__id_role=user)
    if organisme is not None:
        scope |= Q(sites__site__corogsite__uuid_og=organisme)
    return scope


def accessible_plan_ids(user):
    """
    Queryset (paresseux) des IDs de plans accessibles à ``user``, destiné à être
    utilisé comme sous-requête dans un ``__in``. Retourne ``None`` pour un
    utilisateur à accès global (aucun filtrage nécessaire).
    """
    if has_global_plan_access(user):
        return None
    return PlanGestion.objects.filter(plan_scope_q(user)).values('id_pg')


def q_exploration(paths=''):
    """
    ``Q`` des objets dont le plan est **validé** — lecture d'exploration (#683).

    L'exploration des données ouvre à tout utilisateur connecté, de n'importe
    quel organisme, la *structure* d'un plan validé, modifié ou archivé : c'est
    exactement ce que publie déjà la fiche publique de l'exploration, et ce
    qu'indexe le moteur de recherche. Ce qui change avec #683, c'est que cette
    lecture passe désormais par les **écrans réels** du plan et donc par l'API
    normale — d'où ce périmètre supplémentaire, OR-é au périmètre de lecture.

    Il ne donne **jamais** accès aux données sensibles : mesures, réalisations,
    budget, RH, fichiers, personnes. Ces données sont servies par des ViewSets
    qui n'appliquent pas ce périmètre (suivis : :func:`scope_suivi_by_plan`),
    ou retirées des sérialiseurs quand le lecteur n'est là que par
    l'exploration (cf. :mod:`apps.plans.exploration`).

    Un brouillon ou un plan en workflow CSRPN n'y entre pas : il n'est pas
    encore public.
    """
    if isinstance(paths, str):
        paths = (paths,)
    scope = Q()
    for path in paths:
        champ = f'{path}__statut__in' if path else 'statut__in'
        scope |= Q(**{champ: PlanGestion.VALIDATED_STATUSES})
    return scope


def scope_by_plan(queryset, user, paths='', extra=None, exploration=False):
    """
    Restreint ``queryset`` aux objets rattachés à un plan accessible à ``user``.

    :param paths: chemin ORM (ou tuple de chemins) menant de l'objet filtré
        jusqu'au ``PlanGestion``. Chaîne vide pour filtrer ``PlanGestion``
        lui-même. Plusieurs chemins sont combinés en OR (une entité peut être
        rattachée au plan par plusieurs branches de l'arborescence).
    :param extra: ``Q`` additionnel OR-é au périmètre (ex. le créateur d'une
        opération orpheline, qui doit continuer à la voir).
    :param exploration: ajoute au périmètre les objets des plans validés
        (#683, cf. :func:`q_exploration`). À ne passer que pour une **lecture**
        de la structure, jamais pour une écriture ni pour des données
        sensibles.
    """
    plan_ids = accessible_plan_ids(user)
    if plan_ids is None:
        return queryset

    if isinstance(paths, str):
        paths = (paths,)

    scope = Q()
    for path in paths:
        scope |= Q(**{f'{path}__in' if path else 'pk__in': plan_ids})
    if extra is not None:
        scope |= extra
    if exploration:
        scope |= q_exploration(paths)
    return queryset.filter(scope).distinct()


def user_can_access_plan(user, plan) -> bool:
    """Vrai si ``user`` a accès (au moins en lecture) au plan donné."""
    if has_global_plan_access(user):
        return True
    return PlanGestion.objects.filter(pk=plan.pk).filter(plan_scope_q(user)).exists()


def user_can_explore_plan(user, plan) -> bool:
    """
    Vrai si ``user`` peut lire la structure du plan : lié au plan, **ou** plan
    validé (#683). Cf. :func:`q_exploration`.
    """
    return plan.statut in PlanGestion.VALIDATED_STATUSES or user_can_access_plan(user, plan)


def lecture_exploration(user, plan) -> bool:
    """
    Vrai si ``user`` ne voit ce plan **que** par l'exploration (#683).

    C'est le cas qui impose de retirer les données sensibles de ce qui lui est
    servi : il n'est ni membre, ni référent, ni d'un organisme lié au plan — il
    consulte un plan validé d'une autre structure.
    """
    return not user_can_access_plan(user, plan)


def user_manages_plan(user, plan) -> bool:
    """Vrai si ``user`` a déjà la main sur ce plan **par son rôle** (#657).

    C'est-à-dire : super admin, rédacteur principal, ou admin d'un organisme
    gestionnaire d'un des sites du plan (#714 — pas rédacteur). Ces comptes ne
    demandent pas l'accès à un plan de leur périmètre — ils l'ont déjà, et la
    demande n'aurait aucun destinataire pertinent.

    À distinguer de :func:`user_can_access_plan`, qui est vrai pour tout compte
    simplement *lié* au plan (membre, référent, utilisateur d'un site) : ceux-là
    peuvent légitimement demander à être rattachés au plan.
    """
    if has_global_plan_access(user):
        return True
    if not user.is_admin_organisme() or not user.id_organisme_id:
        return False
    organisme = user.id_organisme
    return PlanGestion.objects.filter(
        pk=plan.pk, sites__site__corogsite__uuid_og=organisme
    ).exists()


def assert_plan_access(user, plan, exploration=False):
    """
    Lève une 403 si ``user`` n'a pas accès au plan.

    À utiliser dans les ``@action`` prenant un ``plan_id`` et qui interrogent
    les modèles directement (agrégations du bilan…) : celles-là ne passent pas
    par ``get_queryset()`` et ne sont donc pas bornées par le périmètre.

    :param exploration: admet aussi un plan validé (#683) — pour les seules
        lectures de structure.
    """
    autorise = (
        user_can_explore_plan(user, plan) if exploration
        else user_can_access_plan(user, plan)
    )
    if not autorise:
        raise PermissionDenied("Vous n'avez pas accès à ce plan de gestion.")


# ---------------------------------------------------------------------------
# Accès aux SUIVIS (bilan, suivi des actions, tableau de bord) — #610
#
# Contrairement au contenu du plan (arborescence, fiches action prévisionnelles),
# les suivis ne sont PAS ouverts à tout utilisateur simplement lié : ils sont
# réservés aux référents (du plan ou d'un de ses sites) et aux gestionnaires
# (admin de l'organisme du plan, super admin, rédacteur principal). Un simple
# membre ou un utilisateur lié par organisme/site n'y accède pas.
# ---------------------------------------------------------------------------

def suivi_scope_q(user, lecture=False) -> Q:
    """``Q`` des plans dont ``user`` peut saisir les suivis (#610) — ou, avec
    ``lecture=True``, les consulter (#740).

    Saisie : référents du plan, référents validés d'un de ses sites, admin de
    l'organisme gestionnaire. Lecture : en plus, tout utilisateur lié au plan —
    membre déclaré (``CorRolePlan``) ou rattaché à un de ses sites.

    Ne doit pas être appelé pour un utilisateur à accès global
    (cf. :func:`has_global_plan_access`)."""
    # #700 — Le rédacteur externe saisit le plan, mais n'a jamais accès aux
    # suivis (bilan, suivi des actions, tableau de bord), même référent.
    if user.is_redacteur():
        return Q(pk__in=[])

    scope = (
        Q(referents=user) |
        Q(sites__site__corrolesite__id_role=user,
          sites__site__corrolesite__referent=True,
          sites__site__corrolesite__referent_valid=True)
    )
    if user.is_admin_organisme() and user.id_organisme_id:
        organisme = user.id_organisme
        scope |= Q(sites__site__corogsite__uuid_og=organisme)
    if lecture:
        scope |= (
            Q(pk__in=CorRolePlan.objects.filter(id_role=user).values('plan_de_gestion_id')) |
            Q(sites__site__corrolesite__id_role=user)
        )
    return scope


def suivi_accessible_plan_ids(user, lecture=False):
    """IDs des plans dont ``user`` peut saisir (ou lire) les suivis (``None`` si accès global)."""
    if has_global_plan_access(user):
        return None
    return PlanGestion.objects.filter(suivi_scope_q(user, lecture)).values('id_pg')


def scope_suivi_by_plan(queryset, user, paths='', extra=None, lecture=False):
    """Comme :func:`scope_by_plan`, mais borné au périmètre SUIVI (#610) ;
    ``lecture=True`` l'élargit aux utilisateurs liés au plan (#740)."""
    plan_ids = suivi_accessible_plan_ids(user, lecture)
    if plan_ids is None:
        return queryset

    if isinstance(paths, str):
        paths = (paths,)

    scope = Q()
    for path in paths:
        scope |= Q(**{f'{path}__in' if path else 'pk__in': plan_ids})
    if extra is not None:
        scope |= extra
    return queryset.filter(scope).distinct()


def _porteur_du_brouillon(plan):
    """Version en vigueur qui porte le suivi d'un brouillon de nouvelle version
    au même rang (``None`` sinon, ou pour un plan absent)."""
    if plan is None or getattr(plan, 'statut', None) != 'draft':
        return None
    from .suivi_version import porteur_pendant_le_brouillon
    return porteur_pendant_le_brouillon(plan)


def user_can_access_suivi(user, plan, lecture=False) -> bool:
    """Vrai si ``user`` peut saisir les suivis du plan (#610) — ou les lire (#740).

    #803 — le suivi d'une version dont le rang se poursuit dans une version plus
    récente (``suivi_poursuivi_dans``) n'est plus saisissable : il se lit, et ses
    pages renvoient vers la version qui le porte. De même, le brouillon d'une
    nouvelle version au même rang : son suivi se saisit sur la version en
    vigueur, il n'y passe qu'à la validation (:func:`_porteur_du_brouillon`)."""
    if not lecture and plan is not None and getattr(plan, 'suivi_poursuivi_dans_id', None):
        return False
    if not lecture and _porteur_du_brouillon(plan) is not None:
        return False
    if has_global_plan_access(user):
        return True
    if plan is None:
        # Objet rattaché à aucun plan : personne d'autre n'en a la charge.
        return False
    return PlanGestion.objects.filter(pk=plan.pk).filter(suivi_scope_q(user, lecture)).exists()


def saisie_du_suivi_ailleurs(plan):
    """#803 — Pourquoi le suivi de ``plan`` ne s'y saisit pas, quels que soient
    les droits : il se saisit sur une autre version du même rang. Message pour
    l'utilisateur, ou ``None``."""
    if plan is None:
        return None
    if getattr(plan, 'suivi_poursuivi_dans_id', None):
        suite = plan.suivi_poursuivi_dans
        return (f"Le suivi de ce plan se poursuit dans la version {suite.version} "
                f"(« {suite.nom} ») : c'est là qu'il se saisit.")
    porteur = _porteur_du_brouillon(plan)
    if porteur is not None:
        return (f"Ce plan est une nouvelle version en cours de rédaction : son suivi se saisit "
                f"sur la version en vigueur, la version {porteur.version} (« {porteur.nom} »). "
                f"Il passera dans cette version à sa validation.")
    return None


def assert_suivi_access(user, plan, lecture=False):
    """Lève une 403 si ``user`` n'a pas accès aux suivis du plan (#610, #740)."""
    motif = None if lecture else saisie_du_suivi_ailleurs(plan)
    if motif:
        raise PermissionDenied(motif)
    if not user_can_access_suivi(user, plan, lecture):
        raise PermissionDenied(
            "Les suivis de ce plan sont réservés aux utilisateurs liés au plan."
            if lecture else
            "La saisie des suivis de ce plan est réservée à ses référents et gestionnaires."
        )


def user_can_manage_plan(user, plan) -> bool:
    """Droit de **gérer** ce plan : cycle de vie (statut, version, prolongation,
    révision, validations administratives), documents, suppression, surcharges
    globales du suivi.

    Mêmes personnes qu'en écriture (:func:`user_can_write_plan`) : super admin,
    rédacteur principal, admin d'un organisme gestionnaire d'un des sites du
    plan, référents du plan. Être administrateur de *son* organisme ne suffit
    pas : la règle porte sur le plan, sans dépendre du périmètre de lecture du
    ViewSet (qui laisse aussi passer le lecteur d'exploration, #683). Le statut
    (brouillon, #248) est contrôlé à part.
    """
    return user_can_write_plan(user, plan)


def user_can_export_plan(user, plan) -> bool:
    """Droit d'exporter le contenu du plan : ceux qui le gèrent.

    Les exports extraient l'intégralité du contenu du plan (documents rédigés,
    classeurs, budget, RH, suivis) : un utilisateur simplement lié au plan le
    consulte en lecture seule (#610, #740) sans pouvoir l'extraire. Exposé sur
    le plan (``peut_exporter``) ; les exports qui contiennent du suivi
    demandent en plus le droit de lire le suivi.
    """
    return user_can_manage_plan(user, plan)


def user_can_write_plan(user, plan) -> bool:
    """Droit d'écrire dans **ce** plan : son contenu, ses documents, ses réglages.

    Super admin, rédacteur principal, admin d'un organisme gestionnaire d'un de
    ses sites, ou référent de ce plan (rédacteur externe compris). Être
    référent d'un autre plan ou d'un site ne suffit pas : c'est ce critère
    global (``Role.is_referent()``) qui ouvrait l'écriture à un simple lecteur
    ayant créé un plan ailleurs. Même règle que ``canEditPlan`` côté
    interface ; le statut (brouillon, #248) est contrôlé à part.
    """
    if plan is None or user is None or not user.is_authenticated:
        return False
    if user_manages_plan(user, plan):
        return True
    return plan.referents.filter(pk=user.pk).exists()


def assert_plan_write(user, plan):
    """Lève une 403 si ``user`` ne peut pas écrire dans ``plan``."""
    if not user_can_write_plan(user, plan):
        raise PermissionDenied(
            "Seuls les référents de ce plan et ses gestionnaires peuvent le modifier.")

