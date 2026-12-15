"""
Couches SIG d'un plan de gestion et des sites, pour les clients cartographiques
(extension QGIS « CICADA »).

Un contrat à part, plutôt que la réutilisation des réponses de l'arborescence :
celles-ci sont faites pour les écrans de l'application (imbriquées, paginées,
changeantes), un client SIG veut des entités à plat, des attributs lisibles
et un format stable. `VERSION_CONTRAT` change dès qu'un client existant
pourrait mal lire la réponse.

**Les droits sont ceux de l'application, sans exception** : sites lus par
`Role.accessible_site_ids()`, plan et contenu par le périmètre #610
(`access.user_can_access_plan`), emprises réalisées par le périmètre de
lecture des suivis (#740, jamais pour un rédacteur externe). Aucune lecture
d'exploration (#683) : elle est faite pour consulter un plan validé d'une
autre structure dans l'application, pas pour en extraire les emprises.

Toutes les géométries sont en EPSG:4326 (#687 : le backend ne reprojette pas).
Les emprises d'action sont des `GeometryField` : une même couche peut mêler
points, lignes et polygones — au client de les répartir.
"""
import json

from .access import plan_operation_ids, user_can_access_plan, user_can_access_suivi
from .bilan_filtres import OPERATION_PREFETCH, enjeux_du_plan, enjeux_operation

VERSION_CONTRAT = 1

COUCHES = (
    ('sites', "Sites du plan"),
    ('perimetre', "Périmètre du plan"),
    ('enjeux', "Enjeux"),
    ('actions', "Actions — emprise prévue"),
    ('actions_annees', "Actions — emprise prévue par année"),
    ('realisations', "Actions — emprise réalisée"),
)


def _geometrie(geom):
    return json.loads(geom.geojson) if geom else None


def _entite(geom, proprietes, identifiant=None):
    entite = {'type': 'Feature', 'geometry': _geometrie(geom), 'properties': proprietes}
    if identifiant is not None:
        entite['id'] = identifiant
    return entite


def _collection(entites):
    return {'type': 'FeatureCollection', 'features': entites}


def _libelle(nomenclature):
    return (nomenclature.label or nomenclature.mnemonique or '') if nomenclature else None


def _code(nomenclature):
    return (nomenclature.cd_nomenclature or nomenclature.mnemonique) if nomenclature else None


# --------------------------------------------------------------------------- #
# Sites
# --------------------------------------------------------------------------- #

def sites_visibles(user):
    from apps.users.models import Site

    ids = user.accessible_site_ids()
    queryset = Site.objects.all() if ids is None else Site.objects.filter(id_site__in=ids)
    return queryset.select_related('id_type_site').order_by('nom_site')


def propriete_site(site):
    return {
        'id_site': site.id_site,
        'slug': site.slug,
        'nom': site.nom_site,
        'type_site': site.id_type_site.mnemonique if site.id_type_site_id else None,
        'id_inpn': site.id_inpn,
        'surface_officielle_ha': site.surf_off,
        'actif': site.active,
        'chemin': f'/sites/{site.slug}',
    }


def sites_geojson(sites):
    """Sites avec leur contour, à défaut leur point de référence."""
    return _collection([
        _entite(site.geom or site.geom_pt, propriete_site(site), site.id_site)
        for site in sites
    ])


# --------------------------------------------------------------------------- #
# Plans
# --------------------------------------------------------------------------- #

def plans_visibles(user, site_id=None):
    from .access import accessible_plan_ids
    from .models import PlanGestion

    queryset = PlanGestion.objects.all()
    ids = accessible_plan_ids(user)
    if ids is not None:
        queryset = queryset.filter(id_pg__in=ids)
    if site_id is not None:
        queryset = queryset.filter(sites__site_id=site_id)
    return queryset.prefetch_related('sites__site').distinct().order_by('nom', 'id_pg')


def resume_plan(plan):
    sites = [lien.site for lien in plan.sites.all()]
    return {
        'id_pg': plan.id_pg,
        'slug': plan.slug,
        'nom': plan.nom,
        'statut': plan.statut,
        'rang': plan.rang,
        'version': plan.version,
        'annee_debut': plan.annee_debut,
        'annee_fin': plan.annee_fin,
        'sites': [{'id_site': s.id_site, 'nom': s.nom_site} for s in sites],
        'chemin': f'/plans/{plan.slug}',
    }


def peut_lire_plan(user, plan):
    return user_can_access_plan(user, plan)


def couches_plan(user, plan):
    """Toutes les couches du plan que `user` peut lire, dans l'ordre de `COUCHES`."""
    from .models_operations import Operation, OperationAnnee, RealisationOperationAnnee

    sites = [lien.site for lien in plan.sites.select_related('site__id_type_site')]
    enjeux = {e['enjeu_id']: e for e in enjeux_du_plan(plan)}

    from .serializers_operations import compute_operation_codes_for_plan
    try:
        codes = compute_operation_codes_for_plan(plan.pk)
    except Exception:  # noqa: BLE001 — un code manquant ne doit pas priver de la carte
        codes = {}

    operations = list(
        Operation.objects.filter(pk__in=plan_operation_ids(plan))
        .select_related('id_type_action', 'id_priorite', 'id_indicateur')
        .prefetch_related(*OPERATION_PREFETCH)
        .order_by('code_operation', 'id_operation')
    )
    attributs_action = {}
    for op in operations:
        codes_enjeux = sorted(enjeux[i]['code'] for i in enjeux_operation(op) if i in enjeux)
        attributs_action[op.id_operation] = {
            'id_operation': op.id_operation,
            'code': codes.get(op.id_operation) or op.code_operation,
            'libelle': op.libelle,
            'type_action': _code(op.id_type_action),
            'type_action_libelle': _libelle(op.id_type_action),
            'priorite': _libelle(op.id_priorite),
            'annee_debut': op.annee_min,
            'annee_fin': op.annee_max,
            'enjeux': ', '.join(codes_enjeux),
        }

    couches = {
        'sites': sites_geojson([s for s in sites if s.geom or s.geom_pt]),
        'perimetre': _collection(
            [_entite(plan.geometrie, resume_plan(plan), plan.id_pg)] if plan.geometrie else []),
        'enjeux': _collection([
            _entite(e.geom, {
                'id_enjeu': e.id_enjeu,
                'code': enjeux.get(e.id_enjeu, {}).get('code'),
                'categorie': enjeux.get(e.id_enjeu, {}).get('categorie'),
                'libelle': e.libelle or e.intitule_court or '',
            }, e.id_enjeu)
            for e in plan.enjeux.filter(geom__isnull=False).order_by('ordre', 'id_enjeu')
        ]),
        'actions': _collection([
            _entite(op.geom, attributs_action[op.id_operation], op.id_operation)
            for op in operations if op.geom
        ]),
        'actions_annees': _collection([
            _entite(oa.geom, {**attributs_action[oa.id_operation_id], 'annee': oa.annee},
                    oa.id_operation_annee)
            for oa in OperationAnnee.objects.filter(
                id_operation_id__in=attributs_action, geom__isnull=False).order_by('annee')
        ]),
    }
    if user_can_access_suivi(user, plan, lecture=True):
        couches['realisations'] = _collection([
            _entite(r.geom_realisee, {
                **attributs_action[r.id_operation_annee.id_operation_id],
                'annee': r.id_operation_annee.annee,
                'niveau_realisation': _libelle(r.id_niveau_realisation),
            }, r.pk)
            for r in RealisationOperationAnnee.objects.filter(
                id_operation_annee__id_operation_id__in=attributs_action, geom_realisee__isnull=False,
            ).select_related('id_operation_annee', 'id_niveau_realisation')
            .order_by('id_operation_annee__annee')
        ])

    return [
        {'id': cle, 'titre': titre, 'entites': couches[cle]}
        for cle, titre in COUCHES if cle in couches
    ]
