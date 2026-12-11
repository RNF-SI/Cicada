"""
Passage d'une version du référentiel des types d'action à une autre (#751).

Le passage est **générique** : codification Eden 62 → Gestref V1 aujourd'hui,
Gestref V1 → V2 demain. Une version est décrite par un dossier de
`nomenclatures_data/referentiels_types_action/` (voir son README) ; la version
de départ des instances existantes, `EDEN62`, est relevée en base au premier
passage.

Rien ne se passe au démarrage d'une instance : seul `manage.py
passage_types_action` applique un passage, et il commence par une simulation.

Règles :

- correspondance **sûre** ou **probable** → l'action (ou le suivi) prend le
  nouveau type, et avec lui la catégorie de ce type (préfixe du code :
  CS.1.1 → CS) ; la catégorie d'action réserve (CT88) est hors référentiel et
  reste celle de l'action (#788) ;
- correspondance **à arbitrer** (ou code absent de la table) → **cohabitation**
  (#776) : l'objet garde son ancien type et sa catégorie, devient « à
  actualiser », et le référent choisit parmi les équivalents proposés (ou
  ailleurs dans le référentiel) ; les changements automatiques restent
  modifiables, même dans un plan validé ou archivé ;
- une action qui devient CS sans suivi en reçoit un (nouveau ou existant) ;
- les types et catégories de l'ancienne version sont désactivés (pas
  supprimés : l'historique et l'annulation en ont besoin) ;
- chaque référent d'un plan touché reçoit **une** notification par passage —
  jamais une par action — qui renvoie à la page « Actions à actualiser » ; quand
  un autre référent actualise une action, les autres reçoivent une
  notification de suivi regroupée (mise à jour tant qu'elle n'est pas lue) ;
- un passage s'annule : les anciens types et catégories sont restaurés à
  partir du journal (`PassageReferentielObjet`), et les destinataires en sont
  prévenus ; réappliqué vers la même version, il reprend les choix des
  référents que rien n'a rendus caducs depuis (#920).
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.core.models import Nomenclature, TypeNomenclature

from .models_referentiel import (
    REFERENTIEL_TYPES_ACTION, PassageReferentielActions, PassageReferentielObjet,
    VersionReferentielActions,
)
from .referentiels import enchainement

TYPE_ACTION = 'TYPE_ACTION'
# #788 — la catégorie d'action réserve (les 9 domaines CT88 : SP, CS, EI, IP,
# CI, MS, PR, PA, CC) n'appartient PAS au référentiel versionné : un passage ne
# la crée, ne la désactive, ni ne la modifie jamais, sur aucune action.
CATEGORIE = 'CATEGORIE_ACTION_RESERVE'
# Catégories d'une version (CS, IP, GE… de Gestref) : simples titres de groupe
# du sélecteur de types, rangés dans les lignes de la version, sans nomenclature.
GROUPE = 'GROUPE_TYPE_ACTION'
VERSION_INITIALE = 'EDEN62'
LIBELLE_INITIAL = 'Codification unique Eden 62'

DOSSIER_REFERENTIELS = (
    Path(__file__).resolve().parents[2] / 'nomenclatures_data' / 'referentiels_types_action'
)

# Les nomenclatures créées par un passage prennent leur identifiant à partir
# d'ici : `import_nomenclatures` pose des identifiants explicites et fait un
# upsert sur la clé primaire — une ligne tirée de la séquence pourrait être
# écrasée par la prochaine ligne ajoutée au fichier SQL. `--prune` ignore aussi
# cette plage.
REFERENTIEL_ID_BASE = 500_000

CONFIANCES_APPLIQUEES = (
    PassageReferentielObjet.CONFIANCE_SURE,
    PassageReferentielObjet.CONFIANCE_PROBABLE,
)

URL_A_ACTUALISER = '/actions-a-actualiser'


def reference_passage(passage) -> str:
    """#920 — `Notification.reference` des notifications d'un passage."""
    return f'passage-referentiel:{passage.pk}'


def est_repris(obj) -> bool:
    """#920 — entrée dont le choix a été repris d'un passage annulé."""
    return obj.statut == PassageReferentielObjet.STATUT_ACTUALISE and obj.precedent_id is not None


def _date(valeur) -> str:
    return timezone.localtime(valeur).strftime('%d/%m/%Y') if valeur else '—'


def en_attente_depuis(obj):
    """#921 — date du passage d'où vient l'attente d'un élément « à
    actualiser » : celle du premier passage d'une suite d'entrées reportées
    d'une version à la suivante ; None s'il attend depuis le passage en service."""
    date = None
    precedent = obj.precedent if obj.precedent_id else None
    while precedent is not None and precedent.statut == PassageReferentielObjet.STATUT_REPORTE:
        date = precedent.passage.date_application
        precedent = precedent.precedent if precedent.precedent_id else None
    return date


class ReferentielErreur(Exception):
    """Version ou table de correspondance inutilisable (message lisible)."""


# ---------------------------------------------------------------------------
# Lecture d'une version
# ---------------------------------------------------------------------------

@dataclass
class Correspondance:
    nouveau_code: str
    confiance: str
    note: str = ''
    # #776 — équivalents possibles ; le premier est le code proposé.
    options: list = field(default_factory=list)


@dataclass
class DefinitionVersion:
    code: str
    libelle: str
    depuis: str
    categories: list = field(default_factory=list)     # [(code, libelle)]
    types: list = field(default_factory=list)          # [(code, libelle)]
    # Table **en vigueur** pour cette instance : ancien_code → Correspondance.
    # Celle de `depuis` au chargement ; `version_de_depart()` y met celle de la
    # version en service.
    correspondance: dict = field(default_factory=dict)
    exclues: list = field(default_factory=list)
    # Une table par version de départ (version.json « tables ») : une version
    # se rejoint depuis plusieurs versions antérieures — Gestref V1 depuis
    # Eden 62 (instances jamais passées) ou depuis la bêta d'octobre 2026.
    tables: dict = field(default_factory=dict)          # code de version → {ancien_code: Correspondance}
    # Précisions de recherche d'un type (niveau 4 de Gestref) : jamais des
    # types à part entière, elles font retrouver le type dans le sélecteur.
    mots_cles: dict = field(default_factory=dict)       # code → [libellés]
    # Versions dont les conversions automatiques ne sont pas reprises
    # (version.json « versions_provisoires ») : la bêta de Gestref avait été
    # livrée avec une table d'essai depuis Eden 62. Une action que le passage
    # vers une telle version avait convertie d'office repart de son type
    # d'origine, par la table de la version d'avant.
    provisoires: list = field(default_factory=list)
    # Posés par `version_de_depart()` : version en service, et passage sans
    # table quand aucune n'est livrée pour elle (instance en retard, #791).
    en_service: str = ''
    sans_table: bool = False

    @property
    def codes_types(self) -> set:
        return {c for c, _l in self.types}

    @property
    def codes_categories(self) -> set:
        return {c for c, _l in self.categories}


def categorie_du_code(code: str) -> str:
    """Catégorie d'un code de type : CS.1.1 → CS, IP1.2 → IP."""
    m = re.match(r'[A-Za-z]+', code or '')
    return m.group(0).upper() if m else ''


def _hierarchie(rang_categorie: int, code: str) -> str:
    """Clé de tri : la catégorie dans l'ordre du fichier, puis les numéros
    (CS.1.10 après CS.1.9, ce que l'ordre alphabétique ne donne pas)."""
    nums = [int(n) for n in re.findall(r'\d+', code)]
    return '.'.join([f'{rang_categorie:02d}'] + [f'{n:03d}' for n in nums])


def charger_version(nom: str) -> DefinitionVersion:
    """Lit `<nom>/version.json`, `referentiel.csv` et ses tables de correspondance."""
    dossier = DOSSIER_REFERENTIELS / nom
    if not dossier.is_dir():
        raise ReferentielErreur(f"Version introuvable : {dossier}")
    try:
        meta = json.loads((dossier / 'version.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ReferentielErreur(f"version.json illisible : {e}") from e
    for cle in ('code', 'libelle', 'depuis'):
        if not meta.get(cle):
            raise ReferentielErreur(f"version.json : « {cle} » manquant")

    exclues = [c.upper() for c in meta.get('exclure_categories', [])]
    definition = DefinitionVersion(code=meta['code'], libelle=meta['libelle'],
                                   depuis=meta['depuis'], exclues=exclues,
                                   provisoires=list(meta.get('versions_provisoires') or []))
    with open(dossier / 'referentiel.csv', encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            code = (row.get('code') or '').strip()
            libelle = ' '.join((row.get('libelle') or '').split())
            if not code:
                continue
            if categorie_du_code(code) in exclues:
                continue
            if '.' in code:
                definition.types.append((code, libelle))
                mots = [m.strip() for m in (row.get('mots_cles') or '').split('|') if m.strip()]
                if mots:
                    definition.mots_cles[code] = mots
            else:
                definition.categories.append((code.upper(), libelle))
    if not definition.types:
        raise ReferentielErreur("referentiel.csv : aucun type d'action")
    sans_categorie = sorted({categorie_du_code(c) for c in definition.codes_types}
                            - definition.codes_categories)
    if sans_categorie:
        raise ReferentielErreur(
            f"referentiel.csv : catégorie absente pour {', '.join(sans_categorie)}")

    # Une table par version de départ. Sans « tables », le fichier
    # `correspondance.csv` est celle de `depuis` (forme d'origine, #751).
    fichiers = meta.get('tables') or {meta['depuis']: 'correspondance.csv'}
    if meta['depuis'] not in fichiers:
        raise ReferentielErreur(
            f"version.json : aucune table pour la version de départ « {meta['depuis']} »")
    for origine, fichier in fichiers.items():
        definition.tables[origine] = _lire_table(dossier / fichier, definition, exclues)
    definition.correspondance = definition.tables[meta['depuis']]
    return definition


def _lire_table(chemin, definition: DefinitionVersion, exclues) -> dict:
    """Une table de correspondance : ancien_code → Correspondance."""
    nom = chemin.name
    if not chemin.is_file():
        raise ReferentielErreur(f"Table de correspondance introuvable : {nom}")
    table = {}
    confiances = {c for c, _l in PassageReferentielObjet.CONFIANCES}
    with open(chemin, encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f):
            ancien = (row.get('ancien_code') or '').strip()
            if not ancien:
                continue
            nouveau = (row.get('nouveau_code') or '').strip()
            confiance = (row.get('confiance') or '').strip()
            note = (row.get('note') or '').strip()
            if confiance not in confiances:
                raise ReferentielErreur(
                    f"{nom} : confiance « {confiance} » inconnue ({ancien})")
            if nouveau and categorie_du_code(nouveau) in exclues:
                # Une catégorie écartée n'existe pas dans cette version : on ne
                # peut que proposer, pas poser.
                confiance = PassageReferentielObjet.CONFIANCE_A_ARBITRER
                note = (note + ' — ' if note else '') + "catégorie écartée de cette version"
                nouveau = ''
            elif nouveau and nouveau not in definition.codes_types:
                raise ReferentielErreur(
                    f"{nom} : « {nouveau} » ({ancien}) absent du référentiel")
            if confiance in CONFIANCES_APPLIQUEES and not nouveau:
                raise ReferentielErreur(
                    f"{nom} : « {ancien} » est {confiance} sans nouveau code")
            options = [nouveau] if nouveau else []
            for code in (row.get('options') or '').split('|'):
                code = code.strip()
                if not code or code in options or categorie_du_code(code) in exclues:
                    continue
                if code not in definition.codes_types:
                    raise ReferentielErreur(
                        f"{nom} : option « {code} » ({ancien}) absente du référentiel")
                options.append(code)
            table[ancien] = Correspondance(nouveau, confiance, note, options)
    return table


# ---------------------------------------------------------------------------
# Versions en base
# ---------------------------------------------------------------------------

def _ligne(nom: Nomenclature, nomenclature: str) -> dict:
    return {'id': nom.id_nomenclature, 'nomenclature': nomenclature,
            'code': nom.cd_nomenclature or nom.mnemonique or '',
            'libelle': nom.label or '', 'hierarchy': nom.hierarchy or '',
            'definition': nom.definition or ''}


def version_courante() -> VersionReferentielActions | None:
    return VersionReferentielActions.objects.filter(
        referentiel=REFERENTIEL_TYPES_ACTION, courante=True).first()


def _releve_version_initiale() -> VersionReferentielActions:
    """La version en service avant tout passage : types et catégories actifs."""
    lignes = [_ligne(nom, TYPE_ACTION)
              for nom in Nomenclature.objects.filter(id_type__mnemonique=TYPE_ACTION, actif=True)]
    version, _ = VersionReferentielActions.objects.update_or_create(
        code=VERSION_INITIALE,
        defaults={'libelle': LIBELLE_INITIAL, 'lignes': lignes, 'courante': True,
                  'referentiel': REFERENTIEL_TYPES_ACTION},
    )
    return version


NOTE_SANS_TABLE = ("Instance en retard de plusieurs versions : aucune correspondance "
                   "automatique, le nouveau type est à choisir")
NOTE_ABSENT = "Code absent de la table de correspondance"


def version_de_depart(definition: DefinitionVersion) -> VersionReferentielActions:
    """Version en service avant le passage, et table qui s'y applique.

    Une version est livrée avec une table par version de départ connue
    (`definition.tables`) : celle de la version en service devient la table en
    vigueur. Une instance restée sur une version sans table (#791) passe quand
    même, mais sans aide : `definition.sans_table`, tout code absent de la
    nouvelle version est à actualiser, sans proposition. Seul un passage vers
    la version déjà en service est refusé.
    """
    courante = version_courante()
    code_courant = courante.code if courante else VERSION_INITIALE
    if code_courant == definition.code:
        raise ReferentielErreur(f"{definition.libelle} est déjà la version en service.")
    definition.en_service = code_courant
    definition.sans_table = code_courant not in definition.tables
    definition.correspondance = definition.tables.get(code_courant, {})
    return courante


def _types_nomenclature():
    types = {t.mnemonique: t for t in TypeNomenclature.objects.filter(mnemonique=TYPE_ACTION)}
    if TYPE_ACTION not in types:
        raise ReferentielErreur(f"Nomenclatures absentes : {TYPE_ACTION}")
    return types


def _creer_lignes_version(definition: DefinitionVersion) -> list[dict]:
    """Crée (inactifs) ou retrouve les types de la version.

    Un type de même code est réutilisé quand il est **repris tel quel** d'une
    version à la suivante : les actions qui le portent n'ont rien à changer.

    Mais un même code ne désigne pas toujours la même chose : de la bêta à
    Gestref V1, « CS.1.2 » est passé de « qualité des eaux » à « dynamiques
    hydrologiques ». Réutiliser la ligne ferait changer de sens, en silence,
    toutes les actions qui la portent. Dès que la table en vigueur cite un
    code, la version reçoit donc **sa propre ligne** pour ce code : l'ancienne
    garde son libellé (désactivée), et les actions en sortent par la table.

    Une ligne déjà créée pour cette version (passage annulé puis rejoué) est
    reprise. Les types ne deviennent actifs qu'à l'activation. Les catégories
    de la version sont des lignes `GROUPE`, sans nomenclature (#788).
    """
    types = _types_nomenclature()
    prochain = max(
        Nomenclature.objects.filter(id_nomenclature__gte=REFERENTIEL_ID_BASE)
        .aggregate(m=Max('id_nomenclature'))['m'] or REFERENTIEL_ID_BASE - 1,
        REFERENTIEL_ID_BASE - 1,
    ) + 1
    rang = {code: i + 1 for i, (code, _l) in enumerate(definition.categories)}
    lignes = [{'nomenclature': GROUPE, 'code': c, 'libelle': l, 'hierarchy': f'{rang[c]:02d}',
               'definition': l} for c, l in definition.categories]
    mnemo = TYPE_ACTION
    deja = VersionReferentielActions.objects.filter(
        referentiel=REFERENTIEL_TYPES_ACTION, code=definition.code).first()
    ids_deja = {l['code']: l['id'] for l in (deja.lignes if deja else [])
                if l.get('nomenclature') == TYPE_ACTION and 'id' in l}
    for code, libelle in definition.types:
        hierarchie = _hierarchie(rang[categorie_du_code(code)], code)
        detail = definition_du_type(definition, code, libelle)
        nom = None
        if code in ids_deja:
            nom = Nomenclature.objects.filter(pk=ids_deja[code]).first()
        if nom is None and code not in definition.correspondance:
            nom = (Nomenclature.objects.filter(id_type=types[mnemo], cd_nomenclature=code)
                   .order_by('-actif', 'id_nomenclature').first())
        if nom is None:
            nom = Nomenclature.objects.create(
                id_nomenclature=prochain, id_type=types[mnemo], cd_nomenclature=code,
                mnemonique=code, label=libelle, definition=detail,
                source=definition.code, statut='Validé', hierarchy=hierarchie,
                actif=False, date_ajout=timezone.now(), date_maj=timezone.now(),
            )
            prochain += 1
        lignes.append({'id': nom.id_nomenclature, 'nomenclature': mnemo, 'code': code,
                       'libelle': libelle, 'hierarchy': hierarchie, 'definition': detail})
    return lignes


#: En-tête de la définition d'un type qui a des précisions de recherche.
PREFIXE_MOTS_CLES = 'Comprend : '


def definition_du_type(definition: DefinitionVersion, code: str, libelle: str) -> str:
    """Définition servie avec le type : ses précisions (« Comprend : fauche ;
    faucardage… ») quand la version en fournit, son libellé sinon. Le
    sélecteur de types cherche aussi dans ce texte."""
    mots = definition.mots_cles.get(code)
    return PREFIXE_MOTS_CLES + ' ; '.join(mots) if mots else libelle


def precisions_du_type(nom: Nomenclature | None) -> str:
    """Précisions de niveau 4 d'un type (« Suivis piézométriques ; … »), lues
    dans sa définition ; '' quand elle n'en porte pas (définition = libellé ou
    phrase d'explication). Servent à la recherche de l'exploration (#914)."""
    texte = (nom.definition or '') if nom is not None else ''
    return texte[len(PREFIXE_MOTS_CLES):].strip() if texte.startswith(PREFIXE_MOTS_CLES) else ''


def activer(version: VersionReferentielActions) -> None:
    """Rend actifs les types de la version (avec leurs libellés), et eux
    seuls, dans TYPE_ACTION. Les catégories des réserves ne sont pas touchées
    (#788) ; une ligne d'une version antérieure à #788 qui en désigne une est
    ignorée."""
    ids = set()
    for ligne in version.lignes:
        if ligne.get('nomenclature') != TYPE_ACTION or 'id' not in ligne:
            continue
        ids.add(ligne['id'])
        Nomenclature.objects.filter(pk=ligne['id']).update(
            actif=True, label=ligne['libelle'], hierarchy=ligne['hierarchy'] or None,
            definition=ligne['definition'] or None, date_maj=timezone.now(),
        )
    (Nomenclature.objects.filter(id_type__mnemonique=TYPE_ACTION, actif=True)
     .exclude(pk__in=ids).update(actif=False, date_maj=timezone.now()))
    (VersionReferentielActions.objects.filter(referentiel=REFERENTIEL_TYPES_ACTION)
     .exclude(pk=version.pk).update(courante=False))
    if not version.courante:
        version.courante = True
        version.save(update_fields=['courante'])


def libelles_groupes(version: VersionReferentielActions | None = None) -> dict[str, str]:
    """{code: libellé} des catégories de la version en service (CS, IP, GE… de
    Gestref) : titres de groupe du sélecteur de types et de l'export CSV. Vide
    en Eden 62, dont les groupes sont fixes (`action_type_groups`)."""
    version = version or version_courante()
    if version is None:
        return {}
    groupes = {l['code']: l['libelle'] for l in version.lignes
               if l.get('nomenclature') == GROUPE}
    if not groupes:
        # Version appliquée avant #788 : ses catégories étaient des nomenclatures.
        groupes = {l['code']: l['libelle'] for l in version.lignes
                   if l.get('nomenclature') == CATEGORIE}
    return groupes


def reappliquer_version_courante() -> bool:
    """À appeler après `import_nomenclatures --force` : l'upsert du fichier SQL
    réactive les types Eden 62. Sans passage appliqué, rien à faire."""
    courante = version_courante()
    if courante is None or courante.code == VERSION_INITIALE:
        return False
    activer(courante)
    return True


# ---------------------------------------------------------------------------
# Plans et destinataires
# ---------------------------------------------------------------------------

def _plan_par_operation() -> dict[int, object]:
    """{id_operation: plan}, par tous les chemins de l'arborescence."""
    from .access import OPERATION_TO_PG_PATHS
    from .models import PlanGestion
    from .models_operations import Operation

    out = {}
    for path in OPERATION_TO_PG_PATHS:
        rows = Operation.objects.filter(**{f'{path}__isnull': False}).values_list('pk', path)
        for op_id, plan_id in rows:
            out.setdefault(op_id, plan_id)
    plans = PlanGestion.objects.in_bulk(set(out.values()))
    return {op_id: plans.get(plan_id) for op_id, plan_id in out.items()}


def destinataires(plan) -> list:
    """Référents actifs du plan ; à défaut, administrateurs de ses organismes
    gestionnaires."""
    from apps.users.models import Role

    referents = list(plan.referents.filter(active=True))
    if referents:
        return referents
    organismes = [o.pk for o in plan.get_organismes_gestionnaires()]
    return list(Role.objects.filter(role_level='admin_og', active=True,
                                    id_organisme__in=organismes))


def plans_q_pour(user) -> Q | None:
    """Plans dont `user` actualise les types (référent, admin de l'organisme
    gestionnaire d'un plan sans référent, accès global). None = tous."""
    from .access import has_global_plan_access

    if has_global_plan_access(user):
        return None
    q = Q(referents=user)
    if user.role_level == 'admin_og' and user.id_organisme_id:
        q |= Q(referents__isnull=True,
               sites__site__corogsite__uuid_og_id=user.id_organisme_id)
    return q


def peut_actualiser(user, plan) -> bool:
    from .models import PlanGestion

    if plan is None:
        return bool(user.is_super_admin())
    q = plans_q_pour(user)
    return q is None or PlanGestion.objects.filter(q, pk=plan.pk).exists()


# ---------------------------------------------------------------------------
# Simulation / application
# ---------------------------------------------------------------------------

@dataclass
class ObjetPrevu:
    objet: object                 # Operation | SuiviInventaire
    est_operation: bool
    plan: object | None
    ancien_type: Nomenclature
    ancienne_categorie: Nomenclature | None
    corr: Correspondance
    # Vrai quand la correspondance part du type d'avant la version provisoire.
    depuis_l_origine: bool = False
    # #920 — entrée « actualisé » d'un passage annulé vers la même version :
    # `reprise` quand le choix est repris ; sinon `note_reprise` dit pourquoi.
    reprise: PassageReferentielObjet | None = None
    note_reprise: str = ''
    # Code de la nouvelle version que reprend `reprise` (#921 : converti
    # quand le choix avait été fait dans une autre version).
    code_repris: str = ''
    # #921 — entrée « à actualiser » du passage en service dont l'attente se
    # poursuit dans le nouveau passage.
    attente: PassageReferentielObjet | None = None


def _correspondance(definition, ancien_type, table=None) -> Correspondance:
    """Ce que devient un type. `table` : celle d'une autre version de départ
    que celle en vigueur (import d'un classeur venu d'une autre instance)."""
    code = ancien_type.cd_nomenclature or ancien_type.mnemonique or ''
    if table is not None:
        return table.get(code) or Correspondance(
            '', PassageReferentielObjet.CONFIANCE_A_ARBITRER, NOTE_ABSENT)
    # La table d'abord : un code peut exister dans les deux versions sans y
    # désigner la même chose (renumérotation). Ce n'est que si elle n'en dit
    # rien que le code est tenu pour repris tel quel.
    if code in definition.correspondance:
        return definition.correspondance[code]
    if code in definition.codes_types:
        return Correspondance(code, PassageReferentielObjet.CONFIANCE_SURE, options=[code])
    if definition.sans_table:
        return Correspondance('', PassageReferentielObjet.CONFIANCE_A_ARBITRER, NOTE_SANS_TABLE)
    return Correspondance('', PassageReferentielObjet.CONFIANCE_A_ARBITRER, NOTE_ABSENT)


class _Enchainement:
    """
    #921 — la version précédente n'est pas finie d'actualiser.

    - Un objet encore « à actualiser » dans le passage en service garde son
      ancien type : la nouvelle table ne le connaît pas. Ses aides (options,
      suggestion, note) sont converties par cette table (`traduire_aides`),
      sauf si la version livrée a une table directe depuis la version de son
      type, qui passe alors avant.
    - Un objet sans entrée au journal dont le type vient d'une version plus
      ancienne (import d'un ancien classeur) suit les tables gardées en base
      jusqu'à la nouvelle version (`enchainer`).
    """

    def __init__(self, definition: DefinitionVersion):
        self.definition = definition
        self.passage = passage_en_service()
        self.par_operation, self.par_suivi = {}, {}
        self._graphe = self._versions = None
        if self.passage is None or self.passage.cible.code != definition.en_service:
            self.passage = None
            return
        self.etape = enchainement.Etape(
            self.passage.cible.libelle, definition.libelle,
            {} if definition.sans_table else definition.correspondance, definition.codes_types)
        self.etiquette = f"{self.passage.source.libelle} → {self.passage.cible.libelle}"
        for e in (self.passage.objets.filter(statut=PassageReferentielObjet.STATUT_A_ACTUALISER)
                  .select_related('passage__source').order_by('pk')):
            if e.operation_id:
                self.par_operation[e.operation_id] = e
            elif e.suivi_id:
                self.par_suivi[e.suivi_id] = e

    def attente(self, objet, est_operation) -> tuple[Correspondance, PassageReferentielObjet] | None:
        """(correspondance, entrée en attente) d'un objet qui attend encore un choix."""
        e = (self.par_operation if est_operation else self.par_suivi).get(objet.pk)
        if e is None or objet.id_type_action_id != e.ancien_type_id:
            return None
        depart = e.passage.source.code
        direct = (self.definition.tables.get(depart)
                  if depart != self.definition.en_service else None)
        if direct and e.ancien_code in direct:
            return direct[e.ancien_code], e
        propose, confiance, note, options = enchainement.traduire_aides(
            e.options, e.suggestion_code, e.note, self.etiquette, self.etape)
        return Correspondance(propose, confiance, note, options), e

    def _version_des_types(self) -> dict[int, str]:
        """Type → version la plus récente qui le contient, hors version en service."""
        if self._versions is None:
            par_type, en_service = {}, set()
            for v in (VersionReferentielActions.objects.filter(referentiel=REFERENTIEL_TYPES_ACTION)
                      .order_by('date_creation', 'pk')):
                ids = {l['id'] for l in v.lignes if l.get('nomenclature') == TYPE_ACTION and 'id' in l}
                if v.code == self.definition.en_service:
                    en_service = ids
                elif v.code != self.definition.code:
                    par_type.update(dict.fromkeys(ids, v.code))
            self._versions = {i: c for i, c in par_type.items() if i not in en_service}
        return self._versions

    def ancienne(self, type_actuel) -> Correspondance | None:
        """Correspondance d'un type d'une version plus ancienne, table après table."""
        depart = self._version_des_types().get(type_actuel.pk)
        if depart is None:
            return None
        if self._graphe is None:
            self._graphe = enchainement.Graphe(
                REFERENTIEL_TYPES_ACTION, self.definition, Correspondance,
                lambda v: {l['code'] for l in v.lignes if l.get('nomenclature') == TYPE_ACTION},
                self.definition.codes_types)
        etapes = self._graphe.etapes(depart)
        if not etapes:
            return None
        return Correspondance(*enchainement.enchainer(type_actuel.cd_nomenclature or '', etapes))


class _Origines:
    """
    Types d'origine des objets d'une instance en version **provisoire**.

    La bêta de Gestref avait été livrée avec une table d'essai depuis Eden 62 :
    ce que son passage a converti d'office n'a pas de valeur. En passant à la
    version suivante, ces objets repartent de leur type d'avant (gardé par le
    journal du passage) et suivent la table de **cette** version de départ.

    Ne sont repris ainsi que les objets auxquels personne n'a touché depuis :
    un type choisi par un référent, ou saisi directement dans la version
    provisoire, est une décision — il suit la table de la version provisoire.
    """

    def __init__(self, definition: DefinitionVersion):
        self.table = None
        self.par_operation, self.par_suivi = {}, {}
        self.passage = None
        if definition.en_service not in definition.provisoires:
            return
        passage = passage_en_service()
        if passage is None or passage.source.code not in definition.tables:
            return
        self.passage = passage
        self.table = definition.tables[passage.source.code]
        for entree in (passage.objets.exclude(statut=PassageReferentielObjet.STATUT_ACTUALISE)
                       .filter(ancien_type__isnull=False).select_related('ancien_type')
                       .order_by('pk')):
            if entree.operation_id:
                self.par_operation[entree.operation_id] = entree
            elif entree.suivi_id:
                self.par_suivi[entree.suivi_id] = entree

    def correspondance(self, definition, type_actuel, entree) -> tuple[Correspondance, bool]:
        """(correspondance, reprise depuis l'origine ?) d'un objet."""
        if entree is None or type_actuel.pk != _type_pose_par_le_passage(entree):
            return _correspondance(definition, type_actuel), False
        corr = _correspondance(definition, entree.ancien_type, self.table)
        origine = f"Repris de son type d'origine {entree.ancien_code} « {entree.ancien_libelle} »"
        return replace(corr, note=f"{origine} — {corr.note}" if corr.note else origine), True


class _Reprises:
    """
    #920 — choix d'un passage annulé vers la **même** version, à reprendre.

    Un passage annulé garde au journal les choix des référents (`type_choisi`,
    `actualise_par`, `actualise_le`). Réappliqué, il les reprend au lieu de les
    redemander, à deux conditions :

    - personne n'a touché à l'objet depuis l'annulation : son type est encore
      l'`ancien_type` de l'entrée ;
    - le type choisi est un type de la version réappliquée.

    Une action que le choix avait fait passer en CS garde le suivi rattaché à
    ce moment (l'annulation n'y touche pas) ; s'il a été supprimé depuis, le
    choix n'est pas repris.
    """

    def __init__(self, definition: DefinitionVersion):
        self.par_operation, self.par_suivi = {}, {}
        self.annule_le = None
        self.definition, self.conversion, self.annule = definition, None, None
        annules = (PassageReferentielActions.objects
                   .filter(cible__referentiel=REFERENTIEL_TYPES_ACTION,
                           statut=PassageReferentielActions.STATUT_ANNULE)
                   .select_related('cible').order_by('-date_annulation', '-pk'))
        annule = annules.filter(cible__code=definition.code).first()
        if annule is None:
            # #921 — un passage annulé vers une autre version, parti de la
            # version en service : ses choix sont convertis par la table livrée
            # depuis cette version, s'ils y ont un équivalent unique.
            annule = annules.filter(source__code=definition.en_service,
                                    cible__code__in=list(definition.tables)).first()
            if annule is not None:
                self.conversion = enchainement.Etape(
                    annule.cible.libelle, definition.libelle,
                    definition.tables[annule.cible.code], definition.codes_types)
        if annule is None:
            return
        self.annule = annule
        self.annule_le = annule.date_annulation
        self.ids_version = {l['id'] for l in annule.cible.lignes
                            if l.get('nomenclature') == TYPE_ACTION and 'id' in l}
        for entree in (annule.objets.filter(statut=PassageReferentielObjet.STATUT_ACTUALISE,
                                            type_choisi__isnull=False)
                       .select_related('type_choisi', 'actualise_par').order_by('pk')):
            if entree.operation_id:
                self.par_operation[entree.operation_id] = entree
            elif entree.suivi_id:
                self.par_suivi[entree.suivi_id] = entree

    def examiner(self, objet, est_operation) -> tuple[PassageReferentielObjet | None, str, str]:
        """(entrée reprise, note, code repris) ; (None, '', '') sans choix antérieur."""
        entree = (self.par_operation if est_operation else self.par_suivi).get(objet.pk)
        if entree is None:
            return None, '', ''
        choisi = entree.type_choisi
        code = choisi.cd_nomenclature or ''
        if self.conversion is not None:
            code = enchainement.reprendre(code, self.conversion) or ''
        if objet.id_type_action_id != entree.ancien_type_id:
            raison = ("l'action a été modifiée depuis" if est_operation
                      else "le suivi a été modifié depuis")
        elif self.conversion is None and choisi.pk not in self.ids_version:
            raison = "ce type n'existe plus"
        elif self.conversion is not None and not code:
            raison = f"pas d'équivalent unique en {self.definition.libelle}"
        elif est_operation and devient_cs(objet, SimpleNamespace(cd_nomenclature=code)):
            raison = "le suivi rattaché à ce choix a été supprimé"
        else:
            qui = entree.actualise_par.get_full_name() if entree.actualise_par else '—'
            if self.conversion is None:
                return entree, (f"Repris du passage annulé du {_date(self.annule_le)} "
                                f"(choix de {qui} le {_date(entree.actualise_le)})"), code
            return entree, (f"Repris du passage annulé vers {self.annule.cible.libelle} du "
                            f"{_date(self.annule_le)} (choix de {qui} le {_date(entree.actualise_le)} : "
                            f"{choisi.cd_nomenclature} → {code})"), code
        return None, (f"Votre choix du {_date(entree.actualise_le)} ({choisi.cd_nomenclature}) "
                      f"n'a pas pu être repris : {raison}"), ''


def _objets_prevus(definition) -> list[ObjetPrevu]:
    from .models_operations import Operation, SuiviInventaire

    plans = _plan_par_operation()
    origines = _Origines(definition)
    reprises = _Reprises(definition)
    suite = _Enchainement(definition)

    def prevu(objet, est_operation, plan, categorie, entree_origine):
        corr, depuis_origine = origines.correspondance(definition, objet.id_type_action, entree_origine)
        attente = None
        if not depuis_origine:
            en_attente = suite.attente(objet, est_operation)
            if en_attente is not None:
                corr, attente = en_attente
            elif corr.note == NOTE_ABSENT:
                corr = suite.ancienne(objet.id_type_action) or corr
        reprise, note_reprise, code_repris = reprises.examiner(objet, est_operation)
        return ObjetPrevu(objet, est_operation, plan, objet.id_type_action, categorie, corr,
                          depuis_origine, reprise, note_reprise, code_repris, attente)

    out = []
    for op in (Operation.objects.filter(id_type_action__isnull=False)
               .select_related('id_type_action', 'id_categorie_action_reserve')
               .prefetch_related('types_complementaires_lignes__id_type_action')
               .order_by('pk')):
        out.append(prevu(op, True, plans.get(op.pk), op.id_categorie_action_reserve,
                         origines.par_operation.get(op.pk)))
    for suivi in (SuiviInventaire.objects.filter(id_type_action__isnull=False)
                  .select_related('id_type_action', 'id_pg').order_by('pk')):
        out.append(prevu(suivi, False, suivi.id_pg, None, origines.par_suivi.get(suivi.pk)))
    return out


def _rapport_attente(prevus, etape) -> dict | None:
    """#921 — simulation : actions qui attendent encore un choix du passage en service."""
    attentes = [p for p in prevus if p.attente is not None and p.reprise is None]
    if not attentes:
        return None
    passage = attentes[0].attente.passage
    par_plan = Counter(p.plan.nom if p.plan else None for p in attentes)
    return {
        'total': len(attentes),
        'vers': passage.cible.libelle,
        'depuis': passage.date_application,
        'options_gardees': sum(1 for p in attentes if p.corr.options),
        'suggestions_perdues': sum(1 for p in attentes if etape is not None
                                   and enchainement.suggestion_perdue(p.attente.suggestion_code, etape)),
        'plans': [{'plan': nom, 'n': n} for nom, n in sorted(
            par_plan.items(), key=lambda x: (x[0] is None, x[0] or ''))],
    }


def simuler(definition: DefinitionVersion) -> dict:
    """Ce que ferait le passage, sans rien écrire."""
    version_de_depart(definition)
    prevus = _objets_prevus(definition)
    ops = [p for p in prevus if p.est_operation]
    etape = enchainement.Etape('', definition.libelle,
                               {} if definition.sans_table else definition.correspondance,
                               definition.codes_types)
    suivis = [p for p in prevus if not p.est_operation]
    from .models_operations import Operation

    par_plan = defaultdict(Counter)
    for p in ops:
        par_plan[p.plan][p.corr.confiance] += 1
    devient_cs = [p for p in ops
                  if p.corr.nouveau_code and categorie_du_code(p.corr.nouveau_code) == 'CS'
                  and categorie_du_code(p.ancien_type.cd_nomenclature or '') != 'CS']
    a_arbitrer = Counter((p.ancien_type.cd_nomenclature or '') for p in ops
                         if p.corr.confiance == PassageReferentielObjet.CONFIANCE_A_ARBITRER)
    plans_sans_destinataire = [pl for pl in par_plan if pl is not None and not destinataires(pl)]
    return {
        'depuis': definition.depuis,
        'vers': definition.code,
        'en_service': definition.en_service,
        'sans_table': definition.sans_table,
        # Versions de départ pour lesquelles une table est livrée.
        'tables': sorted(definition.tables),
        # Objets repris depuis leur type d'avant une version provisoire.
        'repris_de_l_origine': sum(1 for p in prevus if p.depuis_l_origine),
        # #920 — choix d'un passage annulé vers cette version : repris, ou
        # devenus caducs (objet modifié depuis, type disparu, suivi supprimé).
        'choix_repris': sum(1 for p in prevus if p.reprise),
        'choix_non_repris': sum(1 for p in prevus if p.note_reprise and not p.reprise),
        # #921 — actions qui attendent encore un choix du passage en service.
        'attente': _rapport_attente(ops, etape),
        'types': len(definition.types),
        'categories': [c for c, _l in definition.categories],
        'exclues': definition.exclues,
        'actions': {
            'total': Operation.objects.count(),
            'sans_type': Operation.objects.filter(id_type_action__isnull=True).count(),
            **Counter(p.corr.confiance for p in ops),
        },
        'suivis': dict(Counter(p.corr.confiance for p in suivis)),
        'devient_cs': {'total': len(devient_cs),
                       'sans_suivi': sum(1 for p in devient_cs if not p.objet.id_suivi_id),
                       # Sûres ou probables : passent en CS d'office, sans suivi
                       # rattaché ; les autres posent les questions du suivi au choix.
                       'automatiques': sum(1 for p in devient_cs if not p.objet.id_suivi_id
                                           and p.corr.confiance in CONFIANCES_APPLIQUEES)},
        'a_arbitrer_par_code': a_arbitrer.most_common(),
        'plans': sorted(
            ({'plan': pl.nom if pl else None, 'statut': pl.statut if pl else None,
              **dict(c)} for pl, c in par_plan.items()),
            key=lambda d: (d['plan'] is None, d['plan'] or ''),
        ),
        'plans_sans_destinataire': [pl.nom for pl in plans_sans_destinataire],
        'sans_plan': sum(1 for p in ops if p.plan is None),
    }


def _type_par_code(version) -> dict[str, Nomenclature]:
    ids = [l['id'] for l in version.lignes if 'id' in l]
    return {(n.cd_nomenclature or ''): n for n in Nomenclature.objects.filter(
        pk__in=ids).select_related('id_type')}


@transaction.atomic
def appliquer(definition: DefinitionVersion, *, envoyer_email=True) -> PassageReferentielActions:
    from .referentiels import moteur
    moteur.verrouiller(REFERENTIEL_TYPES_ACTION)  # #835 — avant le contrôle « déjà en service »
    source = version_de_depart(definition) or _releve_version_initiale()
    cible, _ = VersionReferentielActions.objects.update_or_create(
        code=definition.code,
        defaults={'libelle': definition.libelle, 'lignes': _creer_lignes_version(definition),
                  'courante': False, 'referentiel': REFERENTIEL_TYPES_ACTION,
                  # #921 — gardées pour enchaîner à la version suivante.
                  'tables': enchainement.tables_en_json(definition.tables)},
    )
    nouveaux = _type_par_code(cible)
    types_cible = {c: n for c, n in nouveaux.items() if n.id_type.mnemonique == TYPE_ACTION}

    prevus = _objets_prevus(definition)
    precedent = passage_en_service()
    passage = PassageReferentielActions.objects.create(source=source, cible=cible)
    journal = []
    repris = []
    for p in prevus:
        corr = p.corr
        applique = corr.confiance in CONFIANCES_APPLIQUEES
        nouveau_type = types_cible.get(corr.nouveau_code) if applique else None
        note = ' — '.join(n for n in (p.note_reprise, corr.note) if n)
        if p.reprise is not None:
            # #920 — le choix fait avant l'annulation est repris tel quel
            # (#921 : converti s'il avait été fait dans une autre version).
            type_repris = types_cible.get(p.code_repris) or p.reprise.type_choisi
            p.objet.id_type_action = type_repris
            p.objet.save(update_fields=['id_type_action'])
            if p.est_operation:
                repris.append(p.objet)
            journal.append(PassageReferentielObjet(
                passage=passage,
                operation=p.objet if p.est_operation else None,
                suivi=None if p.est_operation else p.objet,
                plan=p.plan, ancien_type=p.ancien_type,
                ancien_code=p.ancien_type.cd_nomenclature or p.ancien_type.mnemonique or '',
                ancien_libelle=p.ancien_type.label or '',
                ancienne_categorie=p.ancienne_categorie, nouveau_type=nouveau_type,
                nouvelle_categorie=p.ancienne_categorie, suggestion_code=corr.nouveau_code,
                options=corr.options, confiance=corr.confiance, note=note,
                statut=PassageReferentielObjet.STATUT_ACTUALISE,
                type_choisi=type_repris, actualise_par=p.reprise.actualise_par,
                actualise_le=p.reprise.actualise_le, precedent=p.reprise,
            ))
            continue
        # À arbitrer : cohabitation, l'objet garde son ancien type jusqu'au
        # choix du référent (#776). La catégorie réserve ne bouge jamais (#788).
        if applique:
            p.objet.id_type_action = nouveau_type
            p.objet.save(update_fields=['id_type_action'])
        journal.append(PassageReferentielObjet(
            passage=passage,
            operation=p.objet if p.est_operation else None,
            suivi=None if p.est_operation else p.objet,
            plan=p.plan,
            ancien_type=p.ancien_type,
            ancien_code=p.ancien_type.cd_nomenclature or p.ancien_type.mnemonique or '',
            ancien_libelle=p.ancien_type.label or '',
            ancienne_categorie=p.ancienne_categorie,
            nouveau_type=nouveau_type,
            nouvelle_categorie=p.ancienne_categorie,
            suggestion_code=corr.nouveau_code,
            options=corr.options,
            confiance=corr.confiance,
            note=note,
            statut=(PassageReferentielObjet.STATUT_APPLIQUE if applique
                    else PassageReferentielObjet.STATUT_A_ACTUALISER),
            precedent=p.attente,
        ))
    PassageReferentielObjet.objects.bulk_create(journal)
    # #921 — l'attente se poursuit dans ce passage ; le précédent n'a plus
    # rien à actualiser, et sa notification est remplacée par la nouvelle.
    PassageReferentielObjet.objects.filter(
        pk__in=[o.precedent_id for o in journal
                if o.precedent_id and o.statut != PassageReferentielObjet.STATUT_ACTUALISE],
    ).update(statut=PassageReferentielObjet.STATUT_REPORTE)
    if precedent is not None:
        _retirer_notifications(precedent)
    # Le suivi rattaché prend le type repris, comme au choix (#715) : après la
    # boucle, que la ligne du suivi lui-même ne l'écrase pas.
    for op in repris:
        if op.id_suivi_id and est_cs(op.id_type_action):
            op.id_suivi.id_type_action = op.id_type_action
            op.id_suivi.save(update_fields=['id_type_action'])
    _convertir_complementaires(definition, passage, types_cible)

    activer(cible)
    passage.resume = dict(Counter(o.confiance for o in journal if o.operation_id))
    passage.save(update_fields=['resume'])
    _journaliser(passage)
    transaction.on_commit(lambda: notifier_passage(passage, envoyer_email=envoyer_email))
    return passage


@transaction.atomic
def annuler(definition: DefinitionVersion) -> PassageReferentielActions:
    """Revient à la version de départ du dernier passage vers `definition`."""
    from .referentiels import moteur
    moteur.verrouiller(REFERENTIEL_TYPES_ACTION)  # #835
    passage = (PassageReferentielActions.objects
               .filter(cible__code=definition.code, cible__referentiel=REFERENTIEL_TYPES_ACTION,
                       statut=PassageReferentielActions.STATUT_APPLIQUE)
               .select_related('source', 'cible').first())
    if passage is None:
        raise ReferentielErreur(f"Aucun passage vers {definition.code} à annuler.")
    if version_courante() != passage.cible:
        raise ReferentielErreur(
            f"La version en service n'est plus {definition.code} : annuler d'abord les passages suivants.")
    # Ce que chaque destinataire perd ou garde, lu avant de défaire.
    bilan = bilan_annulation(passage.objets.filter(operation__isnull=False))
    for obj in passage.objets.select_related('operation', 'suivi'):
        # La catégorie réserve n'a pas été touchée par le passage (#788) : on
        # ne la restaure pas, ce qui défairait un choix fait depuis.
        objet = obj.operation if obj.operation_id else obj.suivi
        if objet is not None:
            objet.id_type_action = obj.ancien_type
            objet.save(update_fields=['id_type_action'])
    _annuler_complementaires(passage)
    reprendre_attentes(passage)
    activer(passage.source)
    passage.statut = PassageReferentielActions.STATUT_ANNULE
    passage.date_annulation = timezone.now()
    passage.save(update_fields=['statut', 'date_annulation'])
    _retirer_notifications(passage)
    transaction.on_commit(lambda: notifier_annulation(passage, bilan))
    return passage


def reprendre_attentes(passage) -> int:
    """#921 — à l'annulation d'un passage, les entrées du passage précédent
    dont il avait poursuivi l'attente redeviennent « à actualiser »."""
    return PassageReferentielObjet.objects.filter(
        pk__in=passage.objets.filter(precedent__isnull=False).values('precedent_id'),
        statut=PassageReferentielObjet.STATUT_REPORTE,
    ).update(statut=PassageReferentielObjet.STATUT_A_ACTUALISER)


def _convertir_complementaires(definition, passage, types_cible) -> None:
    """#792 — chaque type complémentaire d'une action est converti séparément :
    correspondance sûre ou probable → son équivalent (l'ancien est noté pour
    l'annulation) ; à arbitrer → gardé, le gestionnaire le remplace dans la
    fiche action. Un équivalent déjà présent sur l'action n'est pas doublé."""
    from .models_operations import CorOperationTypeAction

    lignes = list(CorOperationTypeAction.objects.select_related(
        'id_type_action', 'id_operation', 'type_avant_passage')
                  .order_by('id_operation_id', 'ordre', 'pk'))
    presents = {}
    for ligne in lignes:
        presents.setdefault(ligne.id_operation_id, set()).add(ligne.id_type_action_id)
    origines = _Origines(definition)
    for ligne in lignes:
        if (origines.passage is not None and ligne.passage_id == origines.passage.pk
                and ligne.type_avant_passage_id):
            # Converti d'office par le passage vers la version provisoire :
            # repris de son type d'avant, comme le type principal.
            corr = _correspondance(definition, ligne.type_avant_passage, origines.table)
        else:
            corr = _correspondance(definition, ligne.id_type_action)
        nouveau = (types_cible.get(corr.nouveau_code)
                   if corr.confiance in CONFIANCES_APPLIQUEES else None)
        if nouveau is None or nouveau.pk == ligne.id_type_action_id:
            continue
        deja = presents[ligne.id_operation_id]
        if nouveau.pk in deja or nouveau.pk == ligne.id_operation.id_type_action_id:
            ligne.delete()
            continue
        deja.add(nouveau.pk)
        ligne.type_avant_passage = ligne.id_type_action
        ligne.id_type_action = nouveau
        ligne.passage = passage
        ligne.save(update_fields=['type_avant_passage', 'id_type_action', 'passage'])


def _annuler_complementaires(passage) -> None:
    """#792 — rend leur ancien type aux types complémentaires convertis."""
    for ligne in passage.types_complementaires.filter(type_avant_passage__isnull=False):
        ligne.id_type_action_id = ligne.type_avant_passage_id
        ligne.type_avant_passage = None
        ligne.passage = None
        ligne.save(update_fields=['id_type_action', 'type_avant_passage', 'passage'])


def _journaliser(passage) -> None:
    from apps.core.services import ActivityService

    ActivityService.log_activity(
        entity_type='instance', entity_id=passage.pk,
        entity_name=f"Référentiel des types d'action : {passage.cible.libelle}",
        action='update', actor=None,
        description=(f"Passage du référentiel des types d'action de « {passage.source.libelle} » "
                     f"à « {passage.cible.libelle} »."),
        metadata={'passage': passage.pk, **passage.resume}, visibility='system',
    )


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------

def notifier_passage(passage, *, envoyer_email=True) -> int:
    """Une notification par destinataire, tous plans confondus."""
    from apps.notifications.services import NotificationService

    par_dest = defaultdict(lambda: {'plans': Counter(), 'auto': 0, 'repris': 0, 'reportes': 0})
    objets = (passage.objets.filter(operation__isnull=False, plan__isnull=False)
              .select_related('plan', 'precedent__passage'))
    par_plan = {}
    depuis = None
    for obj in objets:
        if obj.plan_id not in par_plan:
            par_plan[obj.plan_id] = destinataires(obj.plan)
        reporte = (obj.statut == PassageReferentielObjet.STATUT_A_ACTUALISER
                   and obj.precedent_id is not None)
        if reporte:
            depuis = en_attente_depuis(obj) or depuis
        for dest in par_plan[obj.plan_id]:
            entree = par_dest[dest]
            if obj.statut == PassageReferentielObjet.STATUT_A_ACTUALISER:
                entree['plans'][obj.plan.nom] += 1
                entree['reportes'] += reporte
            elif obj.statut == PassageReferentielObjet.STATUT_ACTUALISE:
                # #920 — seule une reprise crée une entrée déjà actualisée.
                entree['repris'] += 1
            else:
                entree['auto'] += 1
    envoyees = 0
    for dest, e in par_dest.items():
        a_faire = sum(e['plans'].values())
        detail = ', '.join(f"« {nom} » : {n}" for nom, n in e['plans'].most_common())
        message = (f"Le référentiel des types d'action passe de « {passage.source.libelle} » "
                   f"à « {passage.cible.libelle} ». ")
        if e['auto']:
            message += f"{e['auto']} action(s) de vos plans ont reçu leur nouveau type automatiquement. "
        if e['repris']:
            message += (f"{e['repris']} choix fait(s) avant l'annulation de ce passage ont été repris : "
                        "ils figurent parmi les actions déjà actualisées et restent modifiables. ")
        if a_faire:
            message += (f"{a_faire} action(s) n'ont pas d'équivalent certain : elles gardent leur "
                        f"ancien type en attendant que vous choisissiez le nouveau ({detail}).")
        if e['reportes']:
            message += (f" {e['reportes']} d'entre elles attendaient encore votre choix depuis le "
                        f"passage du {_date(depuis)} : les équivalents proposés alors ont été "
                        f"convertis vers « {passage.cible.libelle} ».")
        NotificationService.create_notification(
            recipient=dest, notification_type='referentiel_actions',
            title=("Types d'action à actualiser" if a_faire
                   else "Types d'action mis à jour automatiquement"),
            message=message.strip(), priority='medium',
            action_url=URL_A_ACTUALISER, send_email=envoyer_email and bool(a_faire),
            reference=reference_passage(passage),
        )
        envoyees += 1
    return envoyees


TYPES_NOTIFICATION_PASSAGE = ('referentiel_actions', 'referentiel_actions_suivi')


def retirer_notifications(passage, prefixe_titre: str) -> None:
    """#920 — retire les notifications **de ce passage**, et elles seules.

    Elles portent sa référence. Celles créées avant #920 n'en ont pas : on les
    reconnaît, comme avant, à leur date et au début de leur titre (« Types
    d'action… », « Types de pression (PressRef) : … »), qui distingue les
    référentiels entre eux."""
    from apps.notifications.models import Notification

    Notification.objects.filter(notification_type__in=TYPES_NOTIFICATION_PASSAGE).filter(
        Q(reference=reference_passage(passage))
        | Q(reference='', created_at__gte=passage.date_application,
            title__startswith=prefixe_titre)
    ).delete()


def _retirer_notifications(passage) -> None:
    retirer_notifications(passage, "Types d'action")


def bilan_annulation(objets) -> dict:
    """{destinataire: {'choix': n, 'attente': n, 'auto': n}} des objets d'un
    passage, par plan (à lire avant d'annuler)."""
    par_dest = defaultdict(Counter)
    cache = {}
    for obj in objets.filter(plan__isnull=False).select_related('plan'):
        if obj.plan_id not in cache:
            cache[obj.plan_id] = destinataires(obj.plan)
        cle = {PassageReferentielObjet.STATUT_ACTUALISE: 'choix',
               PassageReferentielObjet.STATUT_A_ACTUALISER: 'attente'}.get(obj.statut, 'auto')
        if cle == 'attente' and obj.precedent_id:
            cle = 'reporte'           # #921 — attendra de nouveau dans le passage précédent
        for dest in cache[obj.plan_id]:
            par_dest[dest][cle] += 1
    return par_dest


def notifier_annulation(passage, bilan: dict, *, sujet: str = "référentiel des types d'action",
                        quoi: str = "actions", modifies: str = "actions modifiées",
                        valeur: str = "type") -> int:
    """#920 — une notification dans l'application par destinataire, tous
    plans confondus, sans e-mail : le passage est annulé ; ses choix sont
    gardés pour une réapplication."""
    from apps.notifications.services import NotificationService

    debut = (f"Le passage du {sujet} de « {passage.source.libelle} » "
             f"à « {passage.cible.libelle} » a été annulé")
    for dest, c in bilan.items():
        if c['choix']:
            message = (f"{debut}. Les choix faits dans vos plans ({c['choix']}) sont conservés : "
                       f"ils seront repris si le passage est appliqué de nouveau, sauf pour les "
                       f"{modifies} entre-temps.")
        elif c['attente'] and not c['reporte']:
            message = f"{debut} : vous n'avez plus rien à actualiser pour l'instant."
        elif not c['reporte']:
            message = f"{debut} : les {quoi} de vos plans reprennent leur {valeur} d'avant."
        else:
            message = f"{debut}."
        if c['reporte']:
            message += (f" {c['reporte']} {quoi} de vos plans attendent de nouveau votre choix, "
                        f"pour la version « {passage.source.libelle} ».")
        NotificationService.create_notification(
            recipient=dest, notification_type='referentiel_annule',
            title="Passage de référentiel annulé", message=message, priority='low',
            send_email=False, reference=reference_passage(passage),
        )
    return len(bilan)


def attente_par_plan(objets) -> list[dict]:
    """#921 — vue de suivi du super admin : par plan, les objets qui attendent
    encore le choix d'un référent, et qui en est prévenu. `objets` : lignes « à
    actualiser » du passage en service."""
    par_plan, plans = Counter(), {}
    for obj in objets.select_related('plan'):
        par_plan[obj.plan_id] += 1
        plans[obj.plan_id] = obj.plan
    out = []
    for pid, n in par_plan.items():
        plan = plans[pid]
        dests = destinataires(plan) if plan is not None else []
        out.append({
            'id_pg': pid, 'nom': plan.nom if plan else None, 'slug': plan.slug if plan else None,
            'statut': plan.statut if plan else None, 'en_attente': n,
            'destinataires': sorted(d.get_full_name() for d in dests),
            # Personne n'est prévenu : à régler avant de relancer.
            'sans_destinataire': plan is not None and not dests,
        })
    return sorted(out, key=lambda p: (-p['en_attente'], p['nom'] or ''))


def relancer_referents(passage, objets, *, titre: str, quoi: str = "action(s)",
                       attente: str = "le choix de leur nouveau type", sujet: str = '') -> int:
    """#921 — « Relancer les référents » : une notification avec e-mail par
    destinataire, tous plans confondus, pour les objets encore en attente."""
    from apps.notifications.services import NotificationService

    par_dest, cache = defaultdict(Counter), {}
    for obj in objets.filter(plan__isnull=False).select_related('plan'):
        if obj.plan_id not in cache:
            cache[obj.plan_id] = destinataires(obj.plan)
        for dest in cache[obj.plan_id]:
            par_dest[dest][obj.plan.nom] += 1
    for dest, plans in par_dest.items():
        detail = ', '.join(f"« {nom} » : {n}" for nom, n in plans.most_common())
        NotificationService.create_notification(
            recipient=dest, notification_type='referentiel_actions', title=titre,
            message=(f"{sujet}Rappel : {sum(plans.values())} {quoi} de vos plans attendent encore "
                     f"{attente} depuis le passage du {_date(passage.date_application)} de "
                     f"« {passage.source.libelle} » à « {passage.cible.libelle} » ({detail})."),
            priority='medium', action_url=URL_A_ACTUALISER, send_email=True,
            reference=reference_passage(passage),
        )
    return len(par_dest)


def _notifier_suivi(obj, auteur) -> None:
    """Prévient les autres destinataires du plan qu'une action a été actualisée.

    Une seule notification non lue par personne, par passage et par plan : on
    la complète au lieu d'en empiler une par action.
    """
    from apps.notifications.models import Notification
    from apps.notifications.services import NotificationService

    if obj.plan is None:
        return
    # Types d'action : on compte les actions ; autres référentiels (#779) : les
    # objets de la même cible (taxons d'enjeu, pressions…).
    meme_nature = (obj.passage.objets.filter(plan=obj.plan, cible=obj.cible) if obj.cible
                   else obj.passage.objets.filter(plan=obj.plan, operation__isnull=False))
    restantes = meme_nature.filter(statut=PassageReferentielObjet.STATUT_A_ACTUALISER).count()
    for dest in destinataires(obj.plan):
        if dest.pk == getattr(auteur, 'pk', None):
            continue
        notif = Notification.objects.filter(
            recipient=dest, notification_type='referentiel_actions_suivi',
            related_plan=obj.plan, read=False,
            created_at__gte=obj.passage.date_application).first()
        faites = meme_nature.filter(statut=PassageReferentielObjet.STATUT_ACTUALISE).exclude(
            actualise_par=dest).count()
        quoi = "élément(s)" if obj.cible else "action(s)"
        message = (f"{faites} {quoi} du plan « {obj.plan.nom} » ont reçu leur nouveau "
                   f"{'code' if obj.cible else 'type'} par un autre référent (dernière : "
                   f"{auteur.get_full_name() if auteur else '—'}). Il en reste {restantes} à actualiser.")
        if notif:
            notif.message = message
            notif.created_at = timezone.now()
            notif.save(update_fields=['message', 'created_at'])
        else:
            NotificationService.create_notification(
                recipient=dest, notification_type='referentiel_actions_suivi',
                title="Types d'action actualisés", message=message, priority='low',
                related_plan=obj.plan, related_user=auteur, action_url=URL_A_ACTUALISER,
                reference=reference_passage(obj.passage),
            )


# ---------------------------------------------------------------------------
# Actualisation par un utilisateur
# ---------------------------------------------------------------------------

def passage_en_service() -> PassageReferentielActions | None:
    """Dernier passage appliqué vers la version des types d'action en service."""
    return (PassageReferentielActions.objects
            .filter(statut=PassageReferentielActions.STATUT_APPLIQUE, cible__courante=True,
                    cible__referentiel=REFERENTIEL_TYPES_ACTION)
            .select_related('source', 'cible').first())


def _objets_courants():
    return PassageReferentielObjet.objects.filter(
        passage__statut=PassageReferentielActions.STATUT_APPLIQUE, passage__cible__courante=True,
        passage__cible__referentiel=REFERENTIEL_TYPES_ACTION)


def objet_du_passage(operation) -> PassageReferentielObjet | None:
    """Ligne d'une action pour le passage en service, quel que soit son statut."""
    return (_objets_courants().filter(operation=operation)
            .select_related('passage__cible', 'plan').first())


def objet_en_attente(operation) -> PassageReferentielObjet | None:
    """Ligne « à actualiser » d'une action pour le passage en service."""
    return (_objets_courants()
            .filter(operation=operation, statut=PassageReferentielObjet.STATUT_A_ACTUALISER)
            .select_related('passage__cible', 'plan').first())


def _type_pose_par_le_passage(obj) -> int | None:
    if obj.statut == PassageReferentielObjet.STATUT_ACTUALISE:
        return obj.type_choisi_id
    if obj.statut == PassageReferentielObjet.STATUT_APPLIQUE:
        return obj.nouveau_type_id
    return obj.ancien_type_id


def noter_actualisation(operation, user) -> PassageReferentielObjet | None:
    """Le type de l'action a changé depuis le passage : sa ligne passe à
    « actualisé » (choix fait, ou changement automatique corrigé). Les autres
    référents du plan sont prévenus quand c'était un choix attendu."""
    if operation.id_type_action_id is None:
        return None
    obj = objet_du_passage(operation)
    if obj is None or operation.id_type_action_id == _type_pose_par_le_passage(obj):
        return None
    attendu = obj.statut == PassageReferentielObjet.STATUT_A_ACTUALISER
    obj.statut = PassageReferentielObjet.STATUT_ACTUALISE
    obj.actualise_par = user if getattr(user, 'pk', None) else None
    obj.actualise_le = timezone.now()
    obj.type_choisi_id = operation.id_type_action_id
    obj.save(update_fields=['statut', 'actualise_par', 'actualise_le', 'type_choisi'])
    if attendu:
        transaction.on_commit(lambda: _notifier_suivi(obj, obj.actualise_par))
    return obj


def dernier_objet(operation) -> PassageReferentielObjet | None:
    return (PassageReferentielObjet.objects.filter(operation=operation)
            .select_related('actualise_par').order_by('-pk').first())


class TypeDejaModifie(Exception):
    """Le type a changé depuis que l'utilisateur a ouvert l'action."""

    def __init__(self, operation, obj):
        super().__init__("type déjà modifié")
        self.operation = operation
        self.obj = obj


class SuiviRequis(Exception):
    """L'action devient CS sans suivi : il faut en créer ou en rattacher un."""


def est_cs(type_action) -> bool:
    return bool(type_action) and (type_action.cd_nomenclature or '').startswith('CS')


def devient_cs(op, nouveau_type) -> bool:
    """L'action passe d'un type hors CS à un type CS sans avoir de suivi : il
    faut alors poser les questions du suivi (#776). Une action déjà CS garde
    son état, avec ou sans suivi."""
    return (est_cs(nouveau_type) and not est_cs(op.id_type_action) and not op.id_suivi_id
            and not _complementaire_cs(op))


def _complementaire_cs(op) -> bool:
    """#792 (Q3 → a) — un type complémentaire CS fait porter un suivi à l'action."""
    return any(est_cs(t) for t in op.complementaires())


def _rattacher_suivi(op, nouveau_type, suivi, user) -> None:
    """Suivi d'une action qui devient CS : existant (`id_suivi`) ou nouveau
    (intitulé, objectif, cible, protocoles), dans le plan de l'action."""
    from .models_operations import SuiviInventaire
    from .serializers_operations import pop_protocoles_data, sync_suivi_protocoles

    if suivi.get('id_suivi'):
        op.id_suivi = SuiviInventaire.objects.get(pk=suivi['id_suivi'])
        op.est_suivi_existant = True
        return
    donnees = {k: v for k, v in suivi.items() if k != 'id_suivi'}
    protocoles = pop_protocoles_data(donnees)
    nouveau = SuiviInventaire.objects.create(
        **donnees, id_type_action=nouveau_type, id_pg=op.get_plan_de_gestion(),
        id_utilisateur_ajout=user if getattr(user, 'pk', None) else None,
    )
    sync_suivi_protocoles(nouveau, protocoles, user)
    op.id_suivi = nouveau
    op.est_suivi_existant = False


def actualiser_type(operation, nouveau_type, user, *, type_attendu_id,
                    suivi=None) -> PassageReferentielObjet | None:
    """Pose le type choisi, même dans un plan validé ou archivé (#248 : seule
    exception, le type et ce qui en découle).

    `type_attendu_id` = le type affiché quand l'utilisateur a choisi ; s'il ne
    correspond plus, un autre référent est passé avant lui. Une action qui
    devient CS sans suivi exige `suivi` (`{'id_suivi': …}` ou les champs d'un
    nouveau suivi) — sinon `SuiviRequis`.
    """
    from .models_operations import Operation

    with transaction.atomic():
        op = Operation.objects.select_for_update().get(pk=operation.pk)
        if op.id_type_action_id != type_attendu_id:
            raise TypeDejaModifie(op, dernier_objet(op))
        champs = ['id_type_action']
        if devient_cs(op, nouveau_type):
            if not suivi:
                raise SuiviRequis()
            _rattacher_suivi(op, nouveau_type, suivi, user)
            champs += ['id_suivi', 'est_suivi_existant']
        elif not est_cs(nouveau_type) and op.id_suivi_id and not _complementaire_cs(op):
            # #715 — une action qui n'est plus CS se détache de son suivi
            # (#792 : sauf si un de ses types complémentaires est CS).
            op.id_suivi = None
            op.est_suivi_existant = False
            champs += ['id_suivi', 'est_suivi_existant']
        # La catégorie réserve reste celle choisie pour l'action (#788).
        op.id_type_action = nouveau_type
        op.save(update_fields=champs)
        # Le suivi rattaché prend le type de son action (#715).
        if op.id_suivi_id and est_cs(nouveau_type) and op.id_suivi.id_type_action_id != nouveau_type.pk:
            op.id_suivi.id_type_action = nouveau_type
            op.id_suivi.save(update_fields=['id_type_action'])
        return noter_actualisation(op, user)


def options_de(obj, types_par_code: dict | None = None) -> list[Nomenclature]:
    """Équivalents proposés (types actifs), dans l'ordre de la table.
    `types_par_code` : {code: type actif} déjà lus, pour une liste d'objets."""
    codes = obj.options or ([obj.suggestion_code] if obj.suggestion_code else [])
    par_code = types_par_code if types_par_code is not None else {
        n.cd_nomenclature: n for n in Nomenclature.objects.filter(
            id_type__mnemonique=TYPE_ACTION, actif=True, cd_nomenclature__in=codes)}
    return [par_code[c] for c in codes if c in par_code]


def _option(n) -> dict:
    return {'id': n.pk, 'code': n.cd_nomenclature, 'libelle': n.label}


def accepter_propositions(user, plan_id=None) -> dict:
    """« Accepter toutes les propositions » : pose l'équivalent des actions à
    actualiser qui n'en ont qu'un ; les autres attendent un choix (plusieurs
    équivalents, ou action qui deviendrait CS sans suivi)."""
    from .models import PlanGestion

    objets = (_objets_courants()
              .filter(operation__isnull=False, statut=PassageReferentielObjet.STATUT_A_ACTUALISER)
              .select_related('operation'))
    q = plans_q_pour(user)
    if q is not None:
        objets = objets.filter(plan__in=PlanGestion.objects.filter(q))
    if plan_id:
        objets = objets.filter(plan_id=plan_id)
    bilan = {'acceptees': 0, 'plusieurs_options': 0, 'suivi_requis': 0}
    for obj in objets:
        options = options_de(obj)
        if len(options) != 1:
            bilan['plusieurs_options'] += 1
            continue
        op = obj.operation
        if devient_cs(op, options[0]):
            bilan['suivi_requis'] += 1
            continue
        try:
            actualiser_type(op, options[0], user, type_attendu_id=op.id_type_action_id)
        except TypeDejaModifie:
            continue
        bilan['acceptees'] += 1
    return bilan


def resume_attente(operation) -> dict | None:
    """Ce que la fiche action affiche d'une action à actualiser."""
    obj = objet_en_attente(operation)
    if obj is None:
        return None
    options = options_de(obj)
    suggestion = options[0] if options else None
    return {
        'passage': obj.passage_id,
        'version': obj.passage.cible.libelle,
        'ancien_code': obj.ancien_code,
        'ancien_libelle': obj.ancien_libelle,
        'suggestion_id': suggestion.pk if suggestion else None,
        'suggestion_code': suggestion.cd_nomenclature if suggestion else '',
        'suggestion_libelle': suggestion.label if suggestion else '',
        'options': [_option(n) for n in options],
        'note': obj.note,
    }


# ---------------------------------------------------------------------------
# Import d'un classeur d'actions (#786)
# ---------------------------------------------------------------------------
#
# Un classeur exporté par une instance restée sur une ancienne version (ou
# avant le passage) porte des types que l'instance cible a désactivés. Il
# s'importe avec les règles du passage : sûre / probable → équivalent,
# modifiable ; à arbitrer → ancien type gardé, action « à actualiser ».

_CODE_EN_TETE = re.compile(r'^\s*([A-Za-z]{1,4}\.?\d[\w.]*)\s+[—–-]\s+\S')


def libelle_type_action(nom: Nomenclature | None) -> str:
    """« CS.8.3 — Études de la végétation » : le code reste lisible d'une
    version du référentiel à l'autre, le libellé non."""
    if nom is None:
        return ''
    code = nom.cd_nomenclature or nom.mnemonique or ''
    if code and nom.label:
        return f'{code} — {nom.label}'
    return nom.label or code


def _cle(valeur) -> str:
    from .services_import import _norm
    return _norm(valeur)


@dataclass
class TypeImporte:
    type: Nomenclature                       # type posé sur l'action
    ancien: Nomenclature | None = None       # type d'une ancienne version reconnu
    corr: Correspondance | None = None

    @property
    def converti(self) -> bool:
        return self.ancien is not None and self.type != self.ancien

    @property
    def a_actualiser(self) -> bool:
        return self.ancien is not None and self.type == self.ancien


class ResolveurTypesImport:
    """Rapproche une cellule « type d'action » du référentiel en service."""

    def __init__(self):
        self._index = {}
        self._precisions = None
        self._definition = None
        self._definition_lue = False

    def _par(self, actif: bool):
        if actif not in self._index:
            par_code, par_libelle = {}, {}
            for n in (Nomenclature.objects.filter(id_type__mnemonique=TYPE_ACTION, actif=actif)
                      .order_by('id_nomenclature')):
                for code in (n.cd_nomenclature, n.mnemonique):
                    if code:
                        par_code.setdefault(_cle(code), n)
                if n.label:
                    par_libelle.setdefault(_cle(n.label), n)
            self._index[actif] = (par_code, par_libelle)
        return self._index[actif]

    def _par_precision(self, valeur: str):
        """#914 — type actif désigné par une de ses précisions de niveau 4, à
        condition qu'il soit le seul à l'avoir ; None sinon. La parenthèse
        d'une précision (« Suivis piézométriques (dont relevés des
        piézomètres) ») est facultative. Une précision peut contenir elle-même
        « ; » : toute suite de segments consécutifs en est une candidate."""
        if self._precisions is None:
            index = defaultdict(set)
            types = {}
            for n in Nomenclature.objects.filter(id_type__mnemonique=TYPE_ACTION, actif=True):
                segments = [s.strip() for s in precisions_du_type(n).split(' ; ') if s.strip()]
                for i in range(len(segments)):
                    for j in range(i + 1, len(segments) + 1):
                        candidate = ' ; '.join(segments[i:j])
                        for forme in {candidate, re.sub(r'\s*\([^()]*\)\s*$', '', candidate)}:
                            if forme:
                                index[_cle(forme)].add(n.pk)
                types[n.pk] = n
            self._precisions = (index, types)
        index, types = self._precisions
        trouves = index.get(_cle(valeur)) or set()
        return types[next(iter(trouves))] if len(trouves) == 1 else None

    def _ancien_de_ce_nom(self, code: str, libelle: str):
        """Type désactivé qui porte ce code **et** ce libellé : d'une version à
        l'autre, un même code peut avoir changé de sens (renumérotation)."""
        return (Nomenclature.objects.filter(id_type__mnemonique=TYPE_ACTION, actif=False)
                .filter(Q(cd_nomenclature__iexact=code) | Q(mnemonique__iexact=code))
                .filter(label__iexact=libelle).order_by('-id_nomenclature').first())

    def _trouver(self, actif: bool, code: str, valeur: str, libelle: str):
        par_code, par_libelle = self._par(actif)
        if code:
            return par_code.get(_cle(code))
        return (par_code.get(_cle(valeur)) or par_libelle.get(_cle(valeur))
                or (par_libelle.get(_cle(libelle)) if libelle else None))

    def definition(self) -> DefinitionVersion | None:
        """Table de correspondance de la version en service (dernier passage)."""
        if not self._definition_lue:
            self._definition_lue = True
            courante = version_courante()
            dossier = DOSSIER_REFERENTIELS
            if courante and dossier.is_dir():
                for p in sorted(dossier.iterdir()):
                    try:
                        meta = json.loads((p / 'version.json').read_text(encoding='utf-8'))
                    except (OSError, ValueError):
                        continue
                    if meta.get('code') == courante.code:
                        try:
                            self._definition = charger_version(p.name)
                        except ReferentielErreur:
                            pass
                        break
        return self._definition

    def libelle_version(self) -> str:
        courante = version_courante()
        return courante.libelle if courante else LIBELLE_INITIAL

    def resoudre(self, valeur) -> TypeImporte | None:
        valeur = ' '.join(str(valeur or '').split())
        if not valeur:
            return None
        m = _CODE_EN_TETE.match(valeur)
        code = m.group(1) if m else ''
        libelle = valeur[m.end() - 1:].strip() if m else ''
        # Avec un code, il fait foi ; sans, valeur nue (code ou libellé).
        essais = [(code, valeur, libelle)] if code else []
        essais.append(('', valeur, libelle))
        for c, v, l in essais:
            actif = self._trouver(True, c, v, l)
            if actif is not None and c and l and _cle(actif.label or '') != _cle(l):
                # Le code existe, mais pas sous ce libellé : le classeur vient
                # d'une version où ce code désignait autre chose. On suit le
                # sens (le libellé), pas le numéro — sans quoi l'action
                # changerait de type en silence.
                ancien = self._ancien_de_ce_nom(c, l)
                if ancien is not None:
                    return self._depuis_ancien(ancien)
                du_libelle = self._par(True)[1].get(_cle(l))
                if du_libelle is not None:
                    return TypeImporte(du_libelle)
            if actif is not None:
                return TypeImporte(actif)
            ancien = self._trouver(False, c, v, l)
            if ancien is not None:
                return self._depuis_ancien(ancien)
        # Ni code ni libellé : un libellé de niveau 4 (#914).
        for v in (valeur, libelle):
            precise = self._par_precision(v) if v else None
            if precise is not None:
                return TypeImporte(precise)
        return None

    def _depuis_ancien(self, ancien: Nomenclature) -> TypeImporte:
        definition = self.definition()
        if definition is None:
            return TypeImporte(ancien, ancien, None)
        # La table de la version qui a créé ce type (`source`), à défaut celle
        # de la version de départ déclarée.
        corr = _correspondance(definition, ancien, definition.tables.get(ancien.source or ''))
        if corr.confiance in CONFIANCES_APPLIQUEES:
            nouveau = self._trouver(True, corr.nouveau_code, corr.nouveau_code, '')
            if nouveau is not None:
                return TypeImporte(nouveau, ancien, corr)
        return TypeImporte(ancien, ancien, corr)


def journaliser_import(operation, importe: TypeImporte, plan) -> None:
    """Action créée par un import avec un type d'une ancienne version : elle
    entre dans le passage en service comme si elle y avait été (changement
    automatique modifiable, ou « à actualiser » avec ses équivalents)."""
    if importe is None or importe.ancien is None or importe.corr is None:
        return
    passage = passage_en_service()
    if passage is None:
        return
    ancien, corr = importe.ancien, importe.corr
    PassageReferentielObjet.objects.create(
        passage=passage, operation=operation, plan=plan,
        ancien_type=ancien,
        ancien_code=ancien.cd_nomenclature or ancien.mnemonique or '',
        ancien_libelle=ancien.label or '',
        ancienne_categorie=operation.id_categorie_action_reserve,
        nouveau_type=importe.type if importe.converti else None,
        nouvelle_categorie=operation.id_categorie_action_reserve,
        suggestion_code=corr.nouveau_code, options=corr.options,
        confiance=corr.confiance, note=corr.note,
        statut=(PassageReferentielObjet.STATUT_APPLIQUE if importe.converti
                else PassageReferentielObjet.STATUT_A_ACTUALISER),
    )
