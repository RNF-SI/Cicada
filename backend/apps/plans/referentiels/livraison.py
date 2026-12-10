"""
Versions de référentiel livrées avec l'application (#777, #956).

Une version livrée (dossier de `referentiels_types_action/` ou
`referentiels_versions/<ref>/`) ne s'applique jamais seule : le super admin en
décide dans *Administration › Référentiels*. Ce module dit ce qui est livré, ce
qui attend sa décision (pastille du menu) et l'en prévient une fois par version
(`annoncer()`, lancé au démarrage par `docker/entrypoint.sh`).
"""
from __future__ import annotations

import json
import logging

from django.db import transaction
from django.db.models import Q

from . import moteur

logger = logging.getLogger(__name__)

TYPES_ACTION = 'TYPE_ACTION'
LIBELLE_TYPES_ACTION = "Types d'action (Gestref)"
URL_PAGE = '/administration/referentiels'


def resume_version(meta: dict) -> dict:
    """Ce que la page affiche d'une version livrée. `tables` : les versions de
    départ pour lesquelles une table de correspondance existe (une version se
    rejoint depuis plusieurs — Gestref V1 depuis Eden 62 ou depuis la bêta) ;
    `depuis` les nomme toutes."""
    tables = list(meta.get('tables') or {}) or [meta.get('depuis')]
    return {'code': meta.get('code'), 'libelle': meta.get('libelle'),
            'depuis': ', '.join(t for t in tables if t), 'tables': tables}


def versions_types_action() -> list[dict]:
    from .. import referentiel_actions as ra
    out = []
    dossier = ra.DOSSIER_REFERENTIELS
    for p in sorted(dossier.iterdir()) if dossier.is_dir() else []:
        f = p / 'version.json'
        if f.exists():
            meta = json.loads(f.read_text(encoding='utf-8'))
            out.append({'nom': p.name, **resume_version(meta)})
    return out


def versions_generiques(ref) -> list[dict]:
    out = []
    for nom in moteur.versions_disponibles(ref):
        meta = json.loads((moteur.DOSSIER_VERSIONS / ref.dossier / nom / 'version.json')
                          .read_text(encoding='utf-8'))
        out.append({'nom': nom, **resume_version(meta)})
    return out


def referentiels() -> list[tuple]:
    """(code, libellé, (code, libellé) en service, versions livrées), par référentiel."""
    from .. import referentiel_actions as ra
    courante = ra.version_courante()
    en_service = ((courante.code, courante.libelle) if courante
                  else (ra.VERSION_INITIALE, ra.LIBELLE_INITIAL))
    lignes = [(TYPES_ACTION, LIBELLE_TYPES_ACTION, en_service, versions_types_action())]
    for ref in moteur.REFERENTIELS.values():
        lignes.append((ref.code, ref.libelle, moteur.version_en_service(ref),
                       versions_generiques(ref)))
    return lignes


def versions_a_decider() -> list[dict]:
    """Versions livrées qui ne sont pas en service : même règle que
    `applicable` sur la page (#791 — toute version autre que celle en service
    s'applique)."""
    return [{'referentiel': code, 'referentiel_libelle': libelle,
             'code': v['code'], 'libelle': v['libelle']}
            for code, libelle, (en_service, _), versions in referentiels()
            for v in versions if v['code'] != en_service]


def _super_admins():
    from apps.users.models import Role
    return Role.objects.filter(Q(role_level='super_admin') | Q(is_superuser=True), active=True)


def annoncer() -> list[dict]:
    """Prévient les super admins, dans l'application et sans e-mail, de chaque
    version à décider jamais annoncée. Une seule fois par version : l'annonce
    est notée (`AnnonceVersionReferentiel`), elle ne revient ni après la purge
    des notifications lues, ni après l'annulation d'un passage. Sans super admin
    (installation neuve), rien n'est noté : l'annonce attend le démarrage suivant."""
    from apps.notifications.services import NotificationService

    from ..models_referentiel import AnnonceVersionReferentiel

    admins = list(_super_admins())
    if not admins:
        return []
    deja = set(AnnonceVersionReferentiel.objects.values_list('referentiel', 'code'))
    annoncees = []
    for v in versions_a_decider():
        if (v['referentiel'], v['code']) in deja:
            continue
        with transaction.atomic():
            AnnonceVersionReferentiel.objects.create(referentiel=v['referentiel'], code=v['code'])
            for admin in admins:
                NotificationService.create_notification(
                    recipient=admin, notification_type='referentiel_disponible',
                    title=f"Nouvelle version disponible : {v['libelle']}",
                    message=(f"{v['referentiel_libelle']} : la version « {v['libelle']} » est livrée "
                             "avec cette version de CICADA. Rien ne change dans les plans tant que "
                             "vous ne l'appliquez pas. Simulez puis appliquez le passage dans "
                             "Administration › Référentiels."),
                    priority='medium', send_email=False, action_url=URL_PAGE,
                    reference=f"version-referentiel:{v['referentiel']}:{v['code']}"[:100],
                )
        logger.info("#956 — version %s (%s) annoncée à %s super admin(s)",
                    v['code'], v['referentiel'], len(admins))
        annoncees.append(v)
    return annoncees
