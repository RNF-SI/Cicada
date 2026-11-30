"""
#841 — Lecture tolérante des paramètres de requête numériques.

`int(request.query_params.get('limit', 20))` répondait 500 à `?limit=abc`,
et `?limit=-1` ou une valeur énorme finissait refusée par PostgreSQL (500).
Un paramètre illisible prend la valeur par défaut ; une valeur lisible est
ramenée dans ses bornes. Jamais d'exception.
"""
import re

_ENTIER = re.compile(r'^-?\d{1,50}$')

# Plus grand entier qu'une colonne `integer` PostgreSQL accepte.
ENTIER_MAX_SQL = 2 ** 31 - 1


def entier(texte):
    """Entier écrit en chiffres (signe « - » unique admis), sinon None."""
    texte = (texte or '').strip()
    return int(texte) if _ENTIER.match(texte) else None


def entier_borne(params, nom, defaut, mini=None, maxi=None):
    """Paramètre `nom` de `params` (QueryDict) en entier borné ; `defaut` s'il
    est absent, vide ou illisible."""
    valeur = entier(params.get(nom))
    if valeur is None:
        return defaut
    if mini is not None:
        valeur = max(mini, valeur)
    if maxi is not None:
        valeur = min(maxi, valeur)
    return valeur
