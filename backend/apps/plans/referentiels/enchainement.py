"""
Enchaîner les tables de correspondance d'un référentiel (#921).

Un passage laisse « à actualiser » les éléments sans équivalent certain : ils
gardent leur ancien code en attendant le choix d'un référent. Si une version
suivante arrive avant ce choix, sa table part des codes de la version en
service, pas de l'ancien code de ces éléments : sans enchaînement, ils
tombaient en « Code absent de la table de correspondance », sans aide.

Ce module ne connaît que des codes et des tables ; les deux moteurs (types
d'action, `referentiel_actions.py` ; PressRef / TaxRef / HabRef, `moteur.py`)
s'y appuient :

- `traduire_aides()` : les options, la suggestion et la note d'un élément resté
  en attente, converties par la table du nouveau passage ;
- `enchainer()` : un code d'une version antérieure, suivi table après table
  jusqu'à la nouvelle version (élément sans entrée au journal) ;
- `chemin()` : la suite de versions par laquelle passer, d'après les tables
  gardées en base (`VersionReferentielActions.tables`) — chaque instance ne
  garde sur disque que le dossier de la dernière version (#791).

Chaque moteur construit sa propre `Correspondance` à partir de ce qui est
renvoyé ici : (nouveau_code, confiance, note, options).
"""
from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass

logger = logging.getLogger(__name__)

SURE, PROBABLE, A_ARBITRER = 'sure', 'probable', 'a_arbitrer'
_RANG = {SURE: 0, PROBABLE: 1, A_ARBITRER: 2}


@dataclass
class Etape:
    """Une table : de la version `depuis` à la version `vers` (libellés)."""
    depuis: str
    vers: str
    table: dict                     # ancien_code → Correspondance
    # Codes de la version d'arrivée. None : inconnus — un code absent de la
    # table est alors tenu pour repris tel quel.
    codes_vers: set | None = None


def _options(corr) -> list[str]:
    return list(corr.options) or ([corr.nouveau_code] if corr.nouveau_code else [])


def convertir(code: str, etape: Etape) -> tuple[list[str], str, str]:
    """(équivalents, confiance, note) d'un code par une table. La table passe
    avant le code : un même code peut changer de sens d'une version à l'autre."""
    corr = etape.table.get(code)
    if corr is not None:
        return _options(corr), corr.confiance, corr.note
    if etape.codes_vers is None or code in etape.codes_vers:
        return [code], SURE, ''
    return [], A_ARBITRER, ''


def _union(listes) -> list[str]:
    out = []
    for liste in listes:
        for code in liste:
            if code not in out:
                out.append(code)
    return out


def _note(etape: Etape, notes) -> str:
    notes = [n for i, n in enumerate(notes) if n and n not in notes[:i]]
    return f"{etape.depuis} → {etape.vers} : {' ; '.join(notes)}" if notes else ''


def traduire_aides(options: list[str], suggestion: str, note: str, etiquette: str,
                   etape: Etape) -> tuple[str, str, str, list[str]]:
    """Ce que proposait le passage précédent à un élément resté en attente,
    converti par la table du nouveau passage.

    - chaque option est convertie ; les équivalents sont réunis dans l'ordre,
      sans doublon ; une option sans équivalent disparaît ;
    - la suggestion reste la suggestion quand son équivalent est unique ; si
      elle n'en a plus, la note le dit ;
    - les deux notes se suivent (`etiquette` : « Eden 62 → Gestref V1 ») ;
    - l'élément reste à arbitrer : le référent n'a pas encore choisi.
    """
    candidats = list(options) or ([suggestion] if suggestion else [])
    conversions = {c: convertir(c, etape) for c in _union([candidats, [suggestion] if suggestion else []])}
    equivalents = _union(conversions[c][0] for c in candidats)
    notes = [f"{etiquette} : {note}"] if note else []
    suite = _note(etape, [conversions[c][2] for c in candidats])
    if suite:
        notes.append(suite)
    propose = ''
    if suggestion:
        siens = conversions[suggestion][0]
        if len(siens) == 1:
            propose = siens[0]
            equivalents = [propose] + [c for c in equivalents if c != propose]
        elif not siens:
            notes.append(f"La suggestion du passage précédent ({suggestion}) n'existe plus "
                         f"en {etape.vers}.")
    return propose, A_ARBITRER, ' · '.join(notes), equivalents


def enchainer(code: str, etapes: list[Etape]) -> tuple[str, str, str, list[str]]:
    """Un code suivi table après table. Posé d'office seulement s'il arrive à
    un équivalent unique par des étapes toutes sûres ou probables (la moins
    sûre donne la confiance) ; sinon à arbitrer, avec tous les équivalents."""
    codes, confiance, notes = [code], SURE, []
    for etape in etapes:
        resultats = [convertir(c, etape) for c in codes]
        codes = _union(r[0] for r in resultats)
        for _o, conf, _n in resultats:
            if _RANG[conf] > _RANG[confiance]:
                confiance = conf
        suite = _note(etape, [r[2] for r in resultats])
        if suite:
            notes.append(suite)
    if len(codes) != 1:
        confiance = A_ARBITRER
    note = ' · '.join(notes) or "Converti en enchaînant les tables de correspondance"
    return (codes[0] if confiance != A_ARBITRER else ''), confiance, note, codes


def suggestion_perdue(suggestion: str, etape: Etape) -> bool:
    """La suggestion du passage précédent n'a plus d'équivalent."""
    return bool(suggestion) and not convertir(suggestion, etape)[0]


def reprendre(code: str, etape: Etape) -> str | None:
    """#920/#921 — un choix fait dans une autre version, converti par une
    table : son équivalent s'il est unique, None sinon."""
    equivalents = convertir(code, etape)[0]
    return equivalents[0] if len(equivalents) == 1 else None


def chemin(depart: str, arrivee: str, graphe: dict[str, set]) -> list[tuple[str, str]] | None:
    """Suite de (version de départ, version d'arrivée) qui mène de `depart` à
    `arrivee` ; `graphe` : {version : versions depuis lesquelles une table y
    mène}. None : aucun chemin. Le plus court l'emporte."""
    if depart == arrivee:
        return []
    suivants = _suivants(graphe)
    precedent = {depart: None}
    file = deque([depart])
    while file:
        v = file.popleft()
        for w in sorted(suivants.get(v, ())):
            if w in precedent:
                continue
            precedent[w] = v
            if w == arrivee:
                etapes, x = [], w
                while precedent[x] is not None:
                    etapes.append((precedent[x], x))
                    x = precedent[x]
                return list(reversed(etapes))
            file.append(w)
    return None


def _suivants(graphe: dict[str, set]) -> dict[str, set]:
    """Inverse le graphe : {version : versions qu'une table rejoint depuis elle}."""
    out: dict[str, set] = {}
    for arrivee, departs in graphe.items():
        for depart in departs:
            out.setdefault(depart, set()).add(arrivee)
    return out


# ---------------------------------------------------------------------------
# Tables gardées en base
# ---------------------------------------------------------------------------

def tables_en_json(tables: dict) -> dict:
    """{version de départ : {ancien : Correspondance}} → JSON."""
    return {depart: {ancien: [c.nouveau_code, c.confiance, c.note, list(c.options)]
                     for ancien, c in table.items()}
            for depart, table in (tables or {}).items()}


def tables_depuis_json(donnees: dict, fabrique) -> dict:
    """Inverse de `tables_en_json()` ; `fabrique` : la `Correspondance` du moteur."""
    return {depart: {ancien: fabrique(*valeurs) for ancien, valeurs in table.items()}
            for depart, table in (donnees or {}).items()}


class Graphe:
    """Les tables d'un référentiel : celles gardées en base par chaque version
    appliquée, et celles de la version livrée (`definition`, nouvelle arrivée).

    `codes_de(version)` : codes d'une version gardée (None : inconnus) ;
    `codes_nouvelle` : ceux de la version livrée."""

    def __init__(self, referentiel: str, definition, fabrique, codes_de, codes_nouvelle):
        from ..models_referentiel import VersionReferentielActions

        self.definition, self.fabrique = definition, fabrique
        self.codes_de, self.codes_nouvelle = codes_de, codes_nouvelle
        self.versions = {v.code: v for v in
                         VersionReferentielActions.objects.filter(referentiel=referentiel)}
        self.arrivees = {code: set(v.tables or {}) for code, v in self.versions.items()}
        self.arrivees[definition.code] = set(definition.tables)
        self._tables = {}

    def _libelle(self, code):
        if code == self.definition.code:
            return self.definition.libelle
        v = self.versions.get(code)
        return v.libelle if v else code

    def _table(self, depart, arrivee):
        if arrivee == self.definition.code:
            return self.definition.tables[depart]
        if (depart, arrivee) not in self._tables:
            self._tables[(depart, arrivee)] = tables_depuis_json(
                {depart: self.versions[arrivee].tables[depart]}, self.fabrique)[depart]
        return self._tables[(depart, arrivee)]

    def _codes(self, code):
        return self.codes_nouvelle if code == self.definition.code else self.codes_de(self.versions[code])

    def etapes(self, depart: str) -> list[Etape] | None:
        """Les tables à suivre de `depart` à la version livrée ; None : aucun chemin."""
        suite = chemin(depart, self.definition.code, self.arrivees)
        if not suite:
            return None
        return [Etape(self._libelle(a), self._libelle(b), self._table(a, b), self._codes(b))
                for a, b in suite]


def relever_tables_livrees(Version) -> int:
    """Migration (#921) : les versions appliquées avant que les tables soient
    gardées en base les reçoivent, tant que leur dossier est encore livré.
    Une version déjà relevée n'est pas touchée. `Version` : le modèle (y
    compris historique). Renvoie le nombre de versions relevées."""
    from .. import referentiel_actions as ra
    from . import moteur

    livrees = []          # (referentiel, chargeur)
    dossier = ra.DOSSIER_REFERENTIELS
    if dossier.is_dir():
        for d in sorted(dossier.iterdir()):
            if (d / 'version.json').exists():
                livrees.append((ra.REFERENTIEL_TYPES_ACTION, lambda nom=d.name: ra.charger_version(nom)))
    for ref in moteur.REFERENTIELS.values():
        for nom in moteur.versions_disponibles(ref):
            livrees.append((ref.code, lambda ref=ref, nom=nom: moteur.charger(ref, nom)))
    releves = 0
    for referentiel, charger in livrees:
        try:
            definition = charger()
        except Exception as e:  # noqa: BLE001 — un dossier illisible ne bloque pas la mise à jour
            logger.warning("Tables de correspondance non relevées (%s) : %s", referentiel, e)
            continue
        version = Version.objects.filter(referentiel=referentiel, code=definition.code).first()
        if version is None or version.tables:
            continue
        version.tables = tables_en_json(definition.tables)
        version.save(update_fields=['tables'])
        releves += 1
    return releves
