"""
Export Excel « de présentation » de l'arborescence d'un plan de gestion.

Distinct du format d'import round-trip (``services_import.py``) : ce module
produit un classeur **lisible / imprimable**, calqué sur le modèle
« Modèle_Export_CICADA_Arborescence » fourni par l'équipe :

- **un onglet par enjeu et par FCR** ;
- un bloc haut « Vision à long terme » (état de conservation) :
  OLT → niveau d'exigence → indicateurs d'état → métriques → actions ;
- un bloc bas « Stratégie d'action » (pressions) :
  facteurs d'influence → pressions → OO → résultats attendus →
  indicateurs de pression → métriques → actions ;
- une « grille de lecture des métriques » (scores 1..5) à droite de chaque bloc.

Le point d'entrée public est :func:`build_presentation_workbook`.
"""

from __future__ import annotations

import io
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import export_theme
from .metrique_seuils import NIVEAUX, intervalle_palier

# ---------------------------------------------------------------------------
# Couleurs — résolues en ARGB concrets pour être indépendantes du thème du
# classeur (le modèle d'origine s'appuyait sur des couleurs de thème Office).
# Bases issues du thème du modèle : accent1 bleu, accent2 rouge, accent3 vert,
# lt2 beige. Les teintes (tint) sont appliquées par le formule OOXML linéaire.
# ---------------------------------------------------------------------------

_THEME = {
    "blue": (0x4F, 0x81, 0xBD),   # accent1 — colonne Enjeu / influences
    "red": (0xC0, 0x50, 0x4D),    # accent2 — bandeau stratégie d'action
    "green": (0x9B, 0xBB, 0x59),  # accent3 — bandeau vision long terme
    "orange": (0xF7, 0x96, 0x46), # accent6 — corps du bloc stratégie d'action
    "beige": (0xEE, 0xEC, 0xE1),  # lt2 — bandeau grille de lecture
}


# #932 — mention d'une pression liée à plusieurs facteurs (libellé de l'écran).
ELEMENT_LIE = "élément lié"


def _tint(base: tuple[int, int, int], tint: float) -> str:
    """Applique une teinte OOXML (approximation linéaire par canal) → 'FFrrggbb'."""
    out = []
    for c in base:
        if tint < 0:
            v = c * (1 + tint)
        else:
            v = c * (1 - tint) + 255 * tint
        out.append(max(0, min(255, int(round(v)))))
    return "FF{:02X}{:02X}{:02X}".format(*out)


# Palette dérivée du modèle (#620 — bandeaux « Enjeu » et « Influences sur
# l'enjeu » au même bleu foncé, corps du bloc « Stratégie d'action » en orange).
_C_ENJEU = _tint(_THEME["blue"], -0.5)        # A6 — en-tête Enjeu
_C_ENJEU_DATA = _tint(_THEME["blue"], 0.6)    # cellule nom d'enjeu
_C_ETAT_DATA = _tint(_THEME["blue"], 0.8)     # état actuel / facteurs & pressions
_C_VLT = _tint(_THEME["green"], -0.25)        # D6 — VISION A LONG TERME
_C_VLT_HDR = _tint(_THEME["green"], 0.4)      # sous-en-têtes bloc haut
_C_VLT_DATA = _tint(_THEME["green"], 0.6)     # cellules données bloc haut
_C_STRAT = _tint(_THEME["red"], -0.5)         # D19 — STRATEGIE D'ACTION
_C_STRAT_HDR = _tint(_THEME["orange"], 0.4)   # sous-en-têtes bloc bas
_C_STRAT_DATA = _tint(_THEME["orange"], 0.6)  # cellules données bloc bas
_C_INFLU = _C_ENJEU                           # A19 — Influences sur l'enjeu
_C_INFLU_HDR = _tint(_THEME["blue"], 0.4)     # sous-en-têtes bleus (haut & bas)
_C_GRILLE = _tint(_THEME["beige"], 0.0)       # bandeau grille de lecture
_WHITE = "FFFFFFFF"

# Couleurs des scores (palette du modèle, indexées héritées Excel)
_SCORE_FILLS = {
    "indet": "FFC0C0C0",  # Indéterminé — gris
    1: "FFFF0000",        # très mauvais — rouge
    2: "FFFFCC00",        # mauvais — ambre
    3: "FFFFFF00",        # moyen — jaune
    4: "FF99CC00",        # bon — vert
    5: "FF00CCFF",        # très bon — cyan
}

# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

_FONT_TITLE = Font(name="Calibri", bold=True, size=14, color="FF025359")
_FONT_FLAG = Font(name="Calibri", bold=True, size=16, color="FFB74D5D")
_FONT_HDR = Font(name="Calibri", bold=True, size=11, color="FF000000")
_FONT_HDR_LIGHT = Font(name="Calibri", bold=True, size=11, color=_WHITE)
_FONT_DATA = Font(name="Calibri", size=10, color="FF000000")
_FONT_ACTION = Font(name="Calibri", size=10, color="FF000000")
_FONT_CODE = Font(name="Calibri", bold=True, size=10, color="FF025359")


def _appliquer_couleur_instance():
    """
    Réaligne les styles de marque sur la couleur d'export de l'instance (#601).

    Ne touche PAS la palette relevée sur le modèle Excel de référence (#620) ni
    les couleurs de score : seuls le titre du classeur et les codes d'action
    relèvent de l'identité visuelle de la structure.
    """
    global _FONT_TITLE, _FONT_CODE

    couleur = export_theme.argb()
    if couleur == _FONT_TITLE.color.rgb:
        return
    _FONT_TITLE = Font(name="Calibri", bold=True, size=14, color=couleur)
    _FONT_CODE = Font(name="Calibri", bold=True, size=10, color=couleur)


_thin = Side(style="thin", color="FF9A8F86")
_med = Side(style="medium", color="FF746F6E")
_BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
_BORDER_MED = Border(left=_med, right=_med, top=_med, bottom=_med)

_AL_CTR = Alignment(horizontal="center", vertical="center", wrap_text=True)
_AL_LEFT = Alignment(horizontal="left", vertical="top", wrap_text=True)
_AL_CTR_TOP = Alignment(horizontal="center", vertical="top", wrap_text=True)

# Largeurs de colonnes (issues du modèle)
_COL_WIDTHS = {
    1: 22.5, 2: 18.5, 3: 20.0, 4: 34.0, 5: 30.0, 6: 27.5, 7: 38.0,
    8: 10.0, 9: 46.0, 10: 30.0, 11: 12.5, 12: 4.0, 13: 4.0,
    14: 26.0, 15: 10.0, 16: 18.0, 17: 18.0, 18: 18.0, 19: 18.0, 20: 18.0,
    21: 20.0,
}

# Indices de colonnes (1-based)
COL_A, COL_B, COL_C, COL_D, COL_E = 1, 2, 3, 4, 5
COL_F, COL_G, COL_H, COL_I, COL_J, COL_K = 6, 7, 8, 9, 10, 11
# Grille de lecture — #619 : colonne « Unité » intercalée après « Métriques »
GR_MET, GR_UNITE, GR_INDET = 14, 15, 16
GR_S1, GR_S2, GR_S3, GR_S4, GR_S5 = 17, 18, 19, 20, 21


def _set(ws, row, col, value, *, fill=None, font=None, align=None, border=_BORDER):
    cell = ws.cell(row=row, column=col, value=value)
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)
    cell.font = font or _FONT_DATA
    cell.alignment = align or _AL_LEFT
    cell.border = border
    return cell


def _merge(ws, r1, c1, r2, c2, value=None, **kw):
    ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)
    cell = _set(ws, r1, c1, value, **kw)
    # borde toutes les cellules de la plage fusionnée
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            ws.cell(row=r, column=c).border = kw.get("border", _BORDER)
    return cell


def _sanitize_sheet_title(title: str, used: set) -> str:
    """Titre d'onglet valide Excel (<=31 car., pas de []:*?/\\), unique."""
    for ch in '[]:*?/\\':
        title = title.replace(ch, " ")
    title = title.strip() or "Feuille"
    title = title[:31]
    base = title
    i = 2
    while title.lower() in used:
        suffix = f" ({i})"
        title = base[: 31 - len(suffix)] + suffix
        i += 1
    used.add(title.lower())
    return title


# ---------------------------------------------------------------------------
# Extraction des données
# ---------------------------------------------------------------------------

def _txt(value) -> str:
    return (value or "").strip() if isinstance(value, str) else (value or "")


def _ind_type(ind) -> str:
    t = getattr(ind, "type_indicateur", None)
    return (getattr(t, "mnemonique", "") or "").upper()


def _score_labels(block) -> list[str]:
    """Retourne [s1..s5] pour la grille de lecture (label sinon plage de seuils).

    ``block`` est indifféremment une :class:`Metrique` (bloc principal) ou un
    :class:`MetriqueScoreBlock` (bloc complémentaire) : les deux exposent les
    mêmes champs ``score_N_inf/sup`` et ``inactive_levels`` (#619). Les seuils
    reprennent le nombre de décimales saisi (pas de padding) et la notation par
    crochets de la saisie, inclusivité comprise — « ]20 ; 40] » et non
    « 20 – 40 », qui ne disait pas de quel côté la borne appartenait (#619).
    """
    inactifs = set(getattr(block, "inactive_levels", None) or [])
    labels = []
    for i in NIVEAUX:
        if i in inactifs:
            labels.append("")
            continue
        lbl = _txt(getattr(block, f"score_{i}_label", None))
        if not lbl:
            lbl = intervalle_palier(block, i, inactifs=inactifs)
        labels.append(lbl or "")
    return labels


def _grille_ligne(met) -> tuple[str, str, list[str]]:
    """Ligne de la grille de lecture d'une métrique : (libellé, unité, scores).

    #619 — une métrique multi-blocs (#247) tient sur UNE seule ligne : chaque
    colonne de score combine tous les blocs dans la même cellule (comme à la
    saisie), le bloc principal puis chaque bloc complémentaire préfixé de son
    opérateur logique (ET / OU). Un bloc unique n'affiche que la plage, sans
    préfixe d'intitulé.
    """
    blocks = [met] + list(met.score_blocks.all())
    scores = [_score_labels(b) for b in blocks]
    single = len(blocks) == 1

    def _prefix(i, block) -> str:
        if i == 0:
            return _txt(getattr(met, "bloc_intitule", "")) or _txt(met.nom_metrique)
        op = "ET" if block.logical_op == "AND" else "OU"
        return f"{op} {_txt(block.intitule) or f'bloc {block.position + 1}'}"

    labels = []
    for s in range(5):
        parts = []
        for i, block in enumerate(blocks):
            val = scores[i][s]
            if not val:
                continue
            parts.append(val if single else f"{_prefix(i, block).upper()} : {val}")
        labels.append("\n".join(parts))

    return _txt(met.nom_metrique), _txt(getattr(met, "unite", "")), labels


def _priorite(op) -> str:
    p = getattr(op, "id_priorite", None)
    if not p:
        return ""
    # « Priorité 1 » → « 1 »
    lbl = _txt(getattr(p, "label", "")) or ""
    return lbl.replace("Priorité", "").strip() or lbl


def _actions_for(metrique=None, indicateur=None):
    """Actions (opérations) rattachées à une métrique et/ou directement à l'indicateur."""
    ops = []
    if metrique is not None:
        ops.extend(list(metrique.operations.all()))
    if indicateur is not None:
        ops.extend(list(indicateur.operations.all()))
    # dédoublonne en conservant l'ordre
    seen, out = set(), []
    for o in ops:
        if o.id_operation in seen:
            continue
        seen.add(o.id_operation)
        out.append(o)
    return out


def _code_action(op, codes) -> str:
    """Code affiché d'une action — #619.

    Le « code action » du plan est le code **calculé** (CS1, IP2…), celui que
    l'application affiche partout ; `code_operation` est un champ libre quasi
    toujours vide, d'où la colonne « Code » vide dans les exports.
    Même convention que ``services_export_finance`` (#618).
    """
    return (
        _txt(codes.get(op.id_operation))
        or _txt(op.code_operation)
        or (f"n°{op.numero_manuel}" if op.numero_manuel else "")
    )


def _leaf_rows_for_indicateurs(indicateurs, group_prefix, codes):
    """Génère les lignes feuilles (indicateur → métrique → action) d'un groupe.

    ``group_prefix`` : tuple identifiant le parent (olt/ne ou facteur/pression/oo/ra)
    utilisé pour calculer les fusions verticales sans coller des valeurs
    identiques de parents distincts.
    ``codes`` : {id_operation: code local du plan} (#619).
    Retourne une liste de dicts {path, ind, met, met_obj, code, action, priorite} ;
    ``met_obj`` (la métrique, ou ``None``) place la grille de lecture en face
    de sa métrique.

    Une action est rattachée à son indicateur (``Operation.id_indicateur``) même
    quand elle passe par une métrique : le formulaire pose les deux liens
    (#367/#398). Seules les actions qu'aucune métrique de l'indicateur ne porte
    sortent en lignes « sans métrique », sinon chaque action sortait deux fois.
    """
    rows = []
    for ind in indicateurs:
        mets = list(ind.metriques.all())
        sous_metrique = set()
        for met in mets:
            actions = _actions_for(metrique=met)
            sous_metrique.update(op.id_operation for op in actions)
            base = group_prefix + (("i", ind.id_indicateur), ("m", met.id_metrique))
            if not actions:
                rows.append({
                    "path": base, "ind": ind.nom_indicateur,
                    "met": met.nom_metrique, "met_obj": met, "code": "",
                    "action": "", "priorite": "",
                })
                continue
            for op in actions:
                rows.append({
                    "path": base,
                    "ind": ind.nom_indicateur, "met": met.nom_metrique,
                    "met_obj": met, "op_id": op.id_operation,
                    "code": _code_action(op, codes),
                    "action": op.libelle, "priorite": _priorite(op),
                })
        # actions rattachées à l'indicateur sans passer par une de ses métriques
        directes = [
            op for op in _actions_for(indicateur=ind)
            if op.id_operation not in sous_metrique
        ]
        for op in directes:
            rows.append({
                "path": group_prefix + (("i", ind.id_indicateur), ("m", 0)),
                "ind": ind.nom_indicateur, "met": "", "met_obj": None,
                "op_id": op.id_operation,
                "code": _code_action(op, codes),
                "action": op.libelle, "priorite": _priorite(op),
            })
        if not mets and not directes:
            rows.append({
                "path": group_prefix + (("i", ind.id_indicateur),),
                "ind": ind.nom_indicateur, "met": "", "met_obj": None, "code": "",
                "action": "", "priorite": "",
            })
    return rows


def _split_indicateurs(indicateurs):
    """(indicateurs non-réponse, indicateurs réponse)."""
    non_rep = [i for i in indicateurs if _ind_type(i) != "REPONSE"]
    rep = [i for i in indicateurs if _ind_type(i) == "REPONSE"]
    return non_rep, rep


def _ids_actions_de(ind) -> set:
    """Actions d'un indicateur : par ses métriques ou rattachées à lui."""
    ids = {op.id_operation for op in ind.operations.all()}
    for met in ind.metriques.all():
        ids.update(op.id_operation for op in met.operations.all())
    return ids


def reponses_par_action(plan) -> dict:
    """#937 — ``{id action: [noms de ses indicateurs de réponse]}`` pour tout le
    plan. Un indicateur de réponse n'est rangé que sous UN parent de son action
    (niveau d'exigence ou résultat attendu) : une action rattachée à des
    métriques de plusieurs parents sort sur plusieurs lignes, et chacune doit
    porter ses indicateurs de réponse, pas seulement celle du parent qui les range."""
    from .access import ids_indicateurs_reponse
    from .models_indicateurs import Indicateur

    resultat = {}
    for ind in (Indicateur.objects.filter(pk__in=ids_indicateurs_reponse(plan))
                .prefetch_related('operations', 'metriques__operations')
                .order_by('id_indicateur')):
        for op_id in sorted(_ids_actions_de(ind)):
            resultat.setdefault(op_id, []).append(ind.nom_indicateur)
    return resultat


def _lignes_avec_reponses(leaf, rep, prefix, reponses=None, actions_du_plan=()):
    """#937 — Place chaque indicateur de réponse en face de SON action.

    Un indicateur de réponse appartient à une action (``create-indicator``) et
    n'est rangé sous le niveau d'exigence ou le résultat attendu que pour le
    contexte. La colonne réunissait tous ceux du niveau dans une case fusionnée
    sur toutes ses lignes : on ne savait plus lequel répondait à quelle action.
    Chaque ligne d'action porte maintenant les siens ; un indicateur dont
    aucune action n'est affichée ici garde une ligne à lui, plutôt que de
    disparaître de l'export ou de s'afficher en face d'une autre action.
    """
    actions_de = [(i, _ids_actions_de(i)) for i in rep]
    affichees = {r.get("op_id") for r in leaf} - {None}
    for r in leaf:
        op_id = r.get("op_id")
        if reponses is not None:
            # Ceux de l'action, où qu'ils soient rangés dans le plan.
            r["reponse"] = " ; ".join(reponses.get(op_id, [])) if op_id is not None else ""
        else:
            r["reponse"] = " ; ".join(
                i.nom_indicateur for i, ids in actions_de if op_id is not None and op_id in ids)
    for i, ids in actions_de:
        # Déjà en face de son action, ici ou sous un autre parent du plan.
        if ids & affichees or ids & set(actions_du_plan):
            continue
        leaf.append({
            "path": prefix + (("r", i.id_indicateur),), "ind": "", "met": "",
            "met_obj": None, "code": "", "action": "", "priorite": "",
            "reponse": i.nom_indicateur,
        })
    if not leaf:
        leaf.append({
            "path": prefix, "ind": "", "met": "", "met_obj": None,
            "code": "", "action": "", "priorite": "", "reponse": "",
        })
    return leaf


def _collect_top(enjeu, codes, reponses=None):
    """Bloc haut (vision long terme / état). Retourne les lignes."""
    rows = []
    for olt in enjeu.objectifs_long_terme.all():
        for ne in olt.niveaux_exigence_partages.all():  # #963 — NE partagés compris
            inds = list(ne.indicateurs.all())
            non_rep, rep = _split_indicateurs(inds)
            prefix = (("o", olt.id_olt), ("n", ne.id_ne))
            leaf = _lignes_avec_reponses(
                _leaf_rows_for_indicateurs(non_rep, prefix, codes), rep, prefix,
                reponses, codes)
            for r in leaf:
                r["olt"] = olt.libelle
                r["ne"] = ne.libelle
                r["ne_key"] = prefix
            rows.extend(leaf)
    return rows


def _collect_bottom(enjeu, codes, reponses=None):
    """Bloc bas (stratégie d'action / pressions). Retourne les lignes."""
    from .models_enjeux import ObjectifOperationnel

    rows = []
    seen_oo = set()

    def emit_oo(oo, facteur_lbl, pression_lbl, keyprefix):
        for ra in oo.resultats_attendus.all():
            inds = list(ra.indicateurs.all())
            non_rep, rep = _split_indicateurs(inds)
            prefix = keyprefix + (("oo", oo.id_oo), ("ra", ra.id_ra))
            leaf = _lignes_avec_reponses(
                _leaf_rows_for_indicateurs(non_rep, prefix, codes), rep, prefix,
                reponses, codes)
            for r in leaf:
                r["facteur"] = facteur_lbl
                r["pression"] = pression_lbl
                r["oo"] = oo.libelle
                r["ra"] = ra.libelle
            rows.extend(leaf)
        if not oo.resultats_attendus.all():
            prefix = keyprefix + (("oo", oo.id_oo),)
            rows.append({
                "path": prefix, "facteur": facteur_lbl, "pression": pression_lbl,
                "oo": oo.libelle, "ra": "", "ind": "", "met": "", "code": "",
                "action": "", "priorite": "", "reponse": "",
            })

    # Via facteurs → pressions → OO
    # #932 — une pression liée à plusieurs facteurs apparaît sous chacun,
    # avec la mention « élément lié ». #953 — comme à l'écran, les lignes d'un
    # même facteur (pressions propres à certains enjeux) n'en font qu'un.
    from . import facteur_variantes
    from .models_enjeux import pressions_du_facteur

    def libelle_pression(pression):
        if facteur_variantes.nb_facteurs(pression) > 1:
            return f"{pression.libelle} ({ELEMENT_LIE})"
        return pression.libelle

    # #960 — même règle qu'à l'écran (#948, vue `mindmap`) : un OO rattaché à
    # plusieurs couples facteur / pression de l'enjeu n'est pas répété, avec
    # tout son sous-arbre, sous chacun. Il forme un bloc à part, écrit une
    # fois, dont les couples se répètent à gauche, une ligne par couple.
    couples = [(f, list(pressions_du_facteur(f))) for f in enjeu.facteurs_influence.all()]
    liens_par_oo, oos_par_id = {}, {}
    for facteur, pressions in couples:
        for pression in pressions:
            for oo in pression.objectifs_operationnels.all():
                oos_par_id.setdefault(oo.id_oo, oo)
                liens_par_oo.setdefault(oo.id_oo, []).append((facteur, pression))
    partages = {i for i, liens in liens_par_oo.items() if len(liens) > 1}

    for facteur, pressions in couples:
        for pression in pressions:
            pression_lbl = libelle_pression(pression)
            oos = list(pression.objectifs_operationnels.all())
            if not oos:
                rows.append({
                    "path": (("f", facteur.id_facteur_influence), ("p", pression.id_pression)),
                    "facteur": facteur.libelle, "pression": pression_lbl,
                    "oo": "", "ra": "", "ind": "", "met": "", "code": "",
                    "action": "", "priorite": "", "reponse": "",
                })
                continue
            # Une pression dont tous les OO sont partagés figure dans leurs
            # blocs, pas une fois de plus ici.
            for oo in oos:
                seen_oo.add(oo.id_oo)
                if oo.id_oo in partages:
                    continue
                emit_oo(oo, facteur.libelle, pression_lbl,
                        (("f", facteur.id_facteur_influence), ("p", pression.id_pression)))

    for id_oo, liens in liens_par_oo.items():  # ordre de première apparition
        if id_oo not in partages:
            continue
        debut = len(rows)
        emit_oo(oos_par_id[id_oo], "", "", (("lien", id_oo), ("lien", id_oo)))
        bloc = rows[debut:]
        # Moins de lignes que de couples : le bloc s'allonge (lignes vides à
        # droite, fusionnées avec la dernière).
        while len(bloc) < len(liens):
            ligne = {**bloc[-1], "code": "", "action": "", "priorite": "", "reponse": ""}
            rows.append(ligne)
            bloc.append(ligne)
        # Les couples se partagent les lignes du bloc, dans l'ordre.
        for k, r in enumerate(bloc):
            c = k * len(liens) // len(bloc)
            facteur, pression = liens[c]
            r["facteur"] = facteur.libelle
            r["pression"] = libelle_pression(pression)
            # Clés de fusion : un facteur sur des couples consécutifs ne
            # s'écrit qu'une fois ; chaque couple a sa case de pression.
            r["key_f"] = ("lien", id_oo, "f", facteur.id_facteur_influence)
            r["key_p"] = ("lien", id_oo, "p", c)

    # OO rattachés directement à l'enjeu (cas FCR notamment)
    direct = ObjectifOperationnel.objects.filter(id_enjeu=enjeu).exclude(
        id_oo__in=seen_oo
    ).prefetch_related(
        "resultats_attendus__indicateurs__metriques__operations",
        "resultats_attendus__indicateurs__metriques__score_blocks",
        "resultats_attendus__indicateurs__operations",
        "resultats_attendus__indicateurs__type_indicateur",
    )
    for oo in direct:
        if oo.id_oo in seen_oo:
            continue
        seen_oo.add(oo.id_oo)
        emit_oo(oo, "", "", (("oo", oo.id_oo),))

    return rows


# ---------------------------------------------------------------------------
# Rendu d'un onglet
# ---------------------------------------------------------------------------

def _merge_runs(ws, col, start_row, keys, values, *, fill, font=None, col_end=None):
    """Fusionne verticalement les lignes consécutives de même clé et écrit la valeur.

    ``keys`` : clé de regroupement par ligne (identité du parent).
    ``values`` : valeur affichée par ligne.
    ``col_end`` : dernière colonne quand la valeur s'étale sur plusieurs colonnes.
    """
    col_end = col if col_end is None else col_end
    n = len(keys)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and keys[j + 1] == keys[i]:
            j += 1
        r1, r2 = start_row + i, start_row + j
        val = values[i]
        if r2 > r1 or col_end > col:
            _merge(ws, r1, col, r2, col_end, val, fill=fill, font=font or _FONT_DATA,
                   align=_AL_LEFT)
        else:
            _set(ws, r1, col, val, fill=fill, font=font or _FONT_DATA, align=_AL_LEFT)
        i = j + 1


def _write_grille(ws, start_row, rows):
    """Écrit la grille de lecture (N..U) à droite d'un bloc, ligne à ligne.

    La grille suit les lignes du tableau de gauche : chaque métrique est écrite
    en face de sa première ligne et fusionnée sur toutes celles qu'elle occupe
    (une ligne par action). Une ligne sans métrique (indicateur sans métrique,
    action rattachée à l'indicateur seul) laisse la grille vide en face. Écrite
    d'un seul tenant, une ligne par métrique, la grille se décalait dès qu'une
    métrique portait deux actions.
    """
    cols = (GR_MET, GR_UNITE, GR_INDET, GR_S1, GR_S2, GR_S3, GR_S4, GR_S5)
    fills = (_C_GRILLE, _C_GRILLE, _SCORE_FILLS["indet"], *(
        _SCORE_FILLS[s] for s in range(1, 6)))
    aligns = (_AL_LEFT,) + (_AL_CTR,) * 7
    n = len(rows)
    i = 0
    while i < n:
        met = rows[i].get("met_obj")
        j = i
        if met is not None:
            while (j + 1 < n and rows[j + 1].get("met_obj") is not None
                   and rows[j + 1]["path"] == rows[i]["path"]):
                j += 1
            libelle, unite, labels = _grille_ligne(met)
            values = (libelle, unite, "", *labels)
        else:
            labels = []
            values = ("",) * len(cols)
        r1, r2 = start_row + i, start_row + j
        for col, val, fill, align in zip(cols, values, fills, aligns):
            if r2 > r1:
                _merge(ws, r1, col, r2, col, val, fill=fill, font=_FONT_DATA,
                       align=align)
            else:
                _set(ws, r1, col, val, fill=fill, font=_FONT_DATA, align=align)
        # #619 — une case multi-blocs porte plusieurs lignes : hauteur adaptée,
        # ajoutée à la dernière ligne quand la métrique en couvre plusieurs.
        nlines = max((lbl.count("\n") + 1 for lbl in labels), default=1)
        if nlines > 1:
            total = sum(ws.row_dimensions[r].height or 15 for r in range(r1, r2 + 1))
            besoin = 15 * nlines
            if total < besoin:
                cur = ws.row_dimensions[r2].height or 15
                ws.row_dimensions[r2].height = cur + besoin - total
        i = j + 1


def _grille_header(ws, row, title):
    _merge(ws, row, GR_MET, row, GR_S5, title, fill=_C_GRILLE, font=_FONT_HDR,
           align=_AL_CTR)


def _grille_subheader(ws, row, met_label):
    _set(ws, row, GR_MET, met_label, fill=_C_GRILLE, font=_FONT_HDR, align=_AL_CTR)
    _set(ws, row, GR_UNITE, "Unité", fill=_C_GRILLE, font=_FONT_HDR, align=_AL_CTR)
    _set(ws, row, GR_INDET, "Indéterminé", fill=_SCORE_FILLS["indet"],
         font=_FONT_HDR, align=_AL_CTR)
    heads = [
        (GR_S1, "très mauvais\nScore = 1", 1),
        (GR_S2, "Mauvais\nScore = 2", 2),
        (GR_S3, "Score moyen\n= 3", 3),
        (GR_S4, "Bon\nScore = 4", 4),
        (GR_S5, "Très bon\nScore = 5", 5),
    ]
    for col, label, s in heads:
        _set(ws, row, col, label, fill=_SCORE_FILLS[s], font=_FONT_HDR, align=_AL_CTR)


def _render_enjeu_sheet(ws, enjeu, *, is_fcr, codes, reponses=None):
    for col, w in _COL_WIDTHS.items():
        ws.column_dimensions[get_column_letter(col)].width = w

    name = _txt(enjeu.intitule_court) or _txt(enjeu.libelle) or f"Enjeu {enjeu.id_enjeu}"
    importance = getattr(getattr(enjeu, "id_importance", None), "label", "") or ""
    is_prioritaire = "1" in importance

    # Ligne 1 : drapeau prioritaire
    if is_prioritaire:
        _set(ws, 1, COL_A, "Enjeu prioritaire", font=_FONT_FLAG, align=_AL_LEFT,
             border=Border())
    # Ligne 2 : titre
    cat = "FCR" if is_fcr else "enjeu"
    fcr_cat = getattr(getattr(enjeu, "id_categorie_fcr", None), "label", "") or ""
    title = (
        f"Tableau d'arborescence pour un {cat}"
        + (f" « {fcr_cat} »" if is_fcr and fcr_cat else "")
        + " avec grille de lecture des indicateurs"
    )
    _merge(ws, 2, COL_A, 2, COL_K, title, font=_FONT_TITLE, align=_AL_LEFT,
           border=Border())

    top_rows = _collect_top(enjeu, codes, reponses)
    bottom_rows = _collect_bottom(enjeu, codes, reponses)

    # ============================ BLOC HAUT ============================
    h1 = 4  # bandeau
    h2 = 5  # sous-en-têtes
    data_start = 6
    _set(ws, h1, COL_A, "Enjeu", fill=_C_ENJEU, font=_FONT_HDR_LIGHT, align=_AL_CTR,
         border=_BORDER_MED)
    _merge(ws, h1, COL_B, h1, COL_C, "État de l'enjeu", fill=_C_ENJEU,
           font=_FONT_HDR_LIGHT, align=_AL_CTR, border=_BORDER_MED)
    _merge(ws, h1, COL_D, h1, COL_K, "VISION À LONG TERME", fill=_C_VLT,
           font=_FONT_HDR_LIGHT, align=_AL_CTR, border=_BORDER_MED)
    _grille_header(ws, h1, "Grille de lecture des métriques des indicateurs d'état de conservation")

    _set(ws, h2, COL_A, "", fill=_C_ENJEU, border=_BORDER_MED)
    # #620 — sous-en-tête du bloc « enjeu » en bleu (et non en vert du bloc VLT)
    _merge(ws, h2, COL_B, h2, COL_C, "État actuel de l'enjeu", fill=_C_INFLU_HDR,
           font=_FONT_HDR, align=_AL_CTR)
    top_heads = [
        (COL_D, "Objectifs à long terme"),
        (COL_E, "Niveau d'exigence\n(État visé sur le LT)"),
        (COL_F, "Indicateurs d'état"),
        (COL_G, "Métriques"),
        (COL_H, "Code"),
        (COL_I, "Actions de gestion"),
        (COL_J, "Indicateurs de réponse\n(réalisation)"),
        (COL_K, "Priorité"),
    ]
    for col, label in top_heads:
        _set(ws, h2, col, label, fill=_C_VLT_HDR, font=_FONT_HDR, align=_AL_CTR)
    _grille_subheader(ws, h2, "Métriques")

    n_top = max(len(top_rows), 1)
    # Colonne A (enjeu) + B:C (état actuel) fusionnées sur tout le bloc
    _merge(ws, data_start, COL_A, data_start + n_top - 1, COL_A, name,
           fill=_C_ENJEU_DATA, font=_FONT_HDR, align=_AL_CTR)
    _merge(ws, data_start, COL_B, data_start + n_top - 1, COL_C,
           _txt(enjeu.etat_enjeu), fill=_C_ETAT_DATA, font=_FONT_DATA, align=_AL_LEFT)

    if top_rows:
        keys_olt = [r["path"][0] for r in top_rows]
        keys_ne = [r["ne_key"] for r in top_rows]
        _merge_runs(ws, COL_D, data_start, keys_olt, [r["olt"] for r in top_rows],
                    fill=_C_VLT_DATA)
        _merge_runs(ws, COL_E, data_start, keys_ne, [r["ne"] for r in top_rows],
                    fill=_C_VLT_DATA)
        keys_ind = [r["path"][:3] if len(r["path"]) >= 3 else r["path"] for r in top_rows]
        _merge_runs(ws, COL_F, data_start, keys_ind, [r["ind"] for r in top_rows],
                    fill=_C_VLT_DATA)
        keys_met = [r["path"] for r in top_rows]
        _merge_runs(ws, COL_G, data_start, keys_met, [r["met"] for r in top_rows],
                    fill=_C_VLT_DATA)
        for i, r in enumerate(top_rows):
            rr = data_start + i
            _set(ws, rr, COL_H, r["code"], fill=_C_VLT_DATA, font=_FONT_CODE, align=_AL_CTR)
            _set(ws, rr, COL_I, r["action"], fill=_C_VLT_DATA, font=_FONT_ACTION)
            # #937 — indicateurs de réponse de l'action de cette ligne
            _set(ws, rr, COL_J, r["reponse"], fill=_C_VLT_DATA)
            _set(ws, rr, COL_K, r["priorite"], fill=_C_VLT_DATA, align=_AL_CTR)

    _write_grille(ws, data_start, top_rows)

    # ============================ BLOC BAS ============================
    gap = 1
    b_h1 = data_start + n_top + gap
    b_h2 = b_h1 + 1
    b_data = b_h2 + 1

    _merge(ws, b_h1, COL_A, b_h1, COL_C, "Influences sur l'enjeu", fill=_C_INFLU,
           font=_FONT_HDR_LIGHT, align=_AL_CTR, border=_BORDER_MED)
    _merge(ws, b_h1, COL_D, b_h1, COL_K, "STRATÉGIE D'ACTION (Durée du plan)",
           fill=_C_STRAT, font=_FONT_HDR_LIGHT, align=_AL_CTR, border=_BORDER_MED)
    _grille_header(ws, b_h1, "Grille de lecture des métriques des indicateurs de pression")

    # #620 — plus de colonne « Niveau d'exigence » en face des facteurs
    # d'influence : le bloc « influences » démarre sur les facteurs, et les
    # pressions occupent B:C pour rester alignées sur le bloc haut.
    bottom_heads = [
        (COL_A, "Facteurs d'influence"),
        (COL_B, "Pressions à gérer"),
        (COL_D, "Objectifs opérationnels"),
        (COL_E, "Résultats attendus"),
        (COL_F, "Indicateurs de pression"),
        (COL_G, "Métriques"),
        (COL_H, "Code"),
        (COL_I, "Actions de gestion"),
        (COL_J, "Indicateurs de réponse\n(réalisation)"),
        (COL_K, "Priorité"),
    ]
    for col, label in bottom_heads:
        if col == COL_B:  # « Pressions à gérer » s'étale sur B:C
            _merge(ws, b_h2, COL_B, b_h2, COL_C, label, fill=_C_INFLU_HDR,
                   font=_FONT_HDR, align=_AL_CTR)
            continue
        fill = _C_INFLU_HDR if col == COL_A else _C_STRAT_HDR
        _set(ws, b_h2, col, label, fill=fill, font=_FONT_HDR, align=_AL_CTR)
    _grille_subheader(ws, b_h2, "Métriques")

    if bottom_rows:
        def keyslice(r, depth):
            p = r["path"]
            return p[:depth] if len(p) >= depth else p
        # #960 — les lignes d'un OO partagé portent leurs propres clés de
        # facteur / pression (un couple par ligne, voir `_collect_bottom`).
        keys_f = [r.get("key_f") or keyslice(r, 1) for r in bottom_rows]
        keys_p = [r.get("key_p") or keyslice(r, 2) for r in bottom_rows]
        keys_oo = [keyslice(r, 3) for r in bottom_rows]
        keys_ra = [keyslice(r, 4) for r in bottom_rows]
        # Facteurs / pressions relèvent du bloc bleu « Influences sur l'enjeu »
        _merge_runs(ws, COL_A, b_data, keys_f, [r.get("facteur", "") for r in bottom_rows],
                    fill=_C_ETAT_DATA)
        _merge_runs(ws, COL_B, b_data, keys_p, [r.get("pression", "") for r in bottom_rows],
                    fill=_C_ETAT_DATA, col_end=COL_C)
        _merge_runs(ws, COL_D, b_data, keys_oo, [r.get("oo", "") for r in bottom_rows],
                    fill=_C_STRAT_DATA)
        _merge_runs(ws, COL_E, b_data, keys_ra, [r.get("ra", "") for r in bottom_rows],
                    fill=_C_STRAT_DATA)
        keys_ind_b = [r["path"] if r.get("met") else keyslice(r, 5) for r in bottom_rows]
        keys_met_b = [r["path"] for r in bottom_rows]
        _merge_runs(ws, COL_F, b_data, keys_ind_b, [r.get("ind", "") for r in bottom_rows],
                    fill=_C_STRAT_DATA)
        _merge_runs(ws, COL_G, b_data, keys_met_b, [r.get("met", "") for r in bottom_rows],
                    fill=_C_STRAT_DATA)
        for i, r in enumerate(bottom_rows):
            rr = b_data + i
            _set(ws, rr, COL_H, r.get("code", ""), fill=_C_STRAT_DATA, font=_FONT_CODE,
                 align=_AL_CTR)
            _set(ws, rr, COL_I, r.get("action", ""), fill=_C_STRAT_DATA, font=_FONT_ACTION)
            # #937 — indicateurs de réponse de l'action de cette ligne
            _set(ws, rr, COL_J, r.get("reponse", ""), fill=_C_STRAT_DATA)
            _set(ws, rr, COL_K, r.get("priorite", ""), fill=_C_STRAT_DATA, align=_AL_CTR)

    _write_grille(ws, b_data, bottom_rows)

    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "A6"


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

def _prefetched_enjeux(plan):
    from .models_enjeux import Enjeu
    qs = (
        Enjeu.objects.filter(id_pg=plan)
        .select_related("id_categorie", "id_categorie_fcr", "id_importance")
        .prefetch_related(
            "objectifs_long_terme__niveaux_exigence_partages__indicateurs__type_indicateur",
            "objectifs_long_terme__niveaux_exigence_partages__indicateurs__metriques__operations",
            # #619 — blocs de scoring complémentaires (grille multi-blocs)
            "objectifs_long_terme__niveaux_exigence_partages__indicateurs__metriques__score_blocks",
            "objectifs_long_terme__niveaux_exigence_partages__indicateurs__operations",
            "facteurs_influence__pressions__objectifs_operationnels__resultats_attendus__indicateurs__type_indicateur",
            "facteurs_influence__pressions__objectifs_operationnels__resultats_attendus__indicateurs__metriques__operations",
            "facteurs_influence__pressions__objectifs_operationnels__resultats_attendus__indicateurs__metriques__score_blocks",
            "facteurs_influence__pressions__objectifs_operationnels__resultats_attendus__indicateurs__operations",
            # #932 — pressions liées au facteur, et facteurs de chaque pression.
            "facteurs_influence__pressions__cor_facteurs__id_facteur_influence",
            "facteurs_influence__cor_pressions__id_pression__id_facteur_influence",
            "facteurs_influence__cor_pressions__id_pression__cor_facteurs__id_facteur_influence",
            "facteurs_influence__cor_pressions__id_pression__objectifs_operationnels__resultats_attendus__indicateurs__type_indicateur",
            "facteurs_influence__cor_pressions__id_pression__objectifs_operationnels__resultats_attendus__indicateurs__metriques__operations",
            "facteurs_influence__cor_pressions__id_pression__objectifs_operationnels__resultats_attendus__indicateurs__metriques__score_blocks",
            "facteurs_influence__cor_pressions__id_pression__objectifs_operationnels__resultats_attendus__indicateurs__operations",
        )
    )
    enjeux = list(qs)
    enjeux.sort(key=lambda e: (
        1 if (e.id_categorie and e.id_categorie.mnemonique == "FCR") else 0,
        e.ordre if e.ordre is not None else 0,
        e.id_enjeu,
    ))
    return enjeux


def build_presentation_workbook(plan) -> bytes:
    """Construit le classeur de présentation de l'arborescence du plan."""
    _appliquer_couleur_instance()
    # #619 — codes d'action locaux au plan (CS1, IP2…), calculés une seule fois.
    from .serializers_operations import compute_operation_codes_for_plan

    wb = Workbook()
    wb.remove(wb.active)
    used_titles: set = set()

    codes = compute_operation_codes_for_plan(plan.pk)
    reponses = reponses_par_action(plan)
    enjeux = _prefetched_enjeux(plan)
    if not enjeux:
        ws = wb.create_sheet(_sanitize_sheet_title("Arborescence", used_titles))
        ws["A1"] = "Ce plan ne contient pas encore d'arborescence."
        ws["A1"].font = _FONT_TITLE
    else:
        for enjeu in enjeux:
            is_fcr = bool(enjeu.id_categorie and enjeu.id_categorie.mnemonique == "FCR")
            label = _txt(enjeu.intitule_court) or _txt(enjeu.libelle) or f"Enjeu {enjeu.id_enjeu}"
            prefix = "FCR" if is_fcr else "Enjeu"
            title = _sanitize_sheet_title(f"{prefix} - {label}", used_titles)
            ws = wb.create_sheet(title)
            _render_enjeu_sheet(ws, enjeu, is_fcr=is_fcr, codes=codes, reponses=reponses)

    buf = io.BytesIO()
    from .export_theme import neutraliser_formules
    neutraliser_formules(wb)
    wb.save(buf)
    return buf.getvalue()
