"""Facteurs, pressions et objectifs opérationnels d'un enjeu, dans l'ordre de lecture.

#948 / #960 — le tableau d'arborescence et son export suivent **l'ordre des
objectifs opérationnels** de l'enjeu, pas celui des facteurs d'influence :

- l'ordre est celui de l'écran des enjeux (ordre propre à l'enjeu,
  ``CorOoEnjeu``, sinon ``ObjectifOperationnel.ordre``), comme la numérotation
  (``compute_oo_numbers_for_plan``) ;
- un OO n'est donné qu'une fois, avec tous ses couples facteur / pression dans
  cet enjeu (aucun pour un OO rattaché directement à l'enjeu, #337) ;
- ce qui n'a pas d'objectif (pression sans OO, facteur sans pression) vient
  après, dans l'ordre des facteurs.

Seule source de cet ordre pour la vue ``mindmap`` et ``services_export_arbo`` :
ne pas le recalculer ailleurs.
"""
from dataclasses import dataclass, field

from .models_enjeux import pressions_du_facteur


@dataclass
class Strategie:
    #: [(oo, [(facteur, pression), …])] dans l'ordre des OO de l'enjeu.
    objectifs: list = field(default_factory=list)
    #: [(facteur, [pressions sans OO])] ; liste vide = facteur sans pression.
    sans_objectif: list = field(default_factory=list)


def strategie(enjeu, directs=None) -> Strategie:
    """``directs`` : OO rattachés directement à l'enjeu, si l'appelant les a
    déjà chargés avec son propre prefetch."""
    liens, oos = {}, {}
    resultat = Strategie()
    for facteur in enjeu.facteurs_influence.all():
        pressions = list(pressions_du_facteur(facteur))  # #932 — pressions liées comprises
        vides = []
        for pression in pressions:
            oos_pression = list(pression.objectifs_operationnels.all())
            if not oos_pression:
                vides.append(pression)
            for oo in oos_pression:
                oos.setdefault(oo.id_oo, oo)
                liens.setdefault(oo.id_oo, []).append((facteur, pression))
        if vides or not pressions:
            resultat.sans_objectif.append((facteur, vides))

    if directs is None:
        directs = enjeu.objectifs_operationnels_directs.all()
    for oo in directs:
        if oo.id_oo not in oos:  # déjà rangé sous une pression de cet enjeu
            oos[oo.id_oo] = oo
            liens[oo.id_oo] = []

    ordre_enjeu = {cor.id_oo_id: cor.ordre for cor in enjeu.cor_oos.all()}
    for oo in sorted(oos.values(), key=lambda o: (ordre_enjeu.get(o.id_oo, o.ordre), o.id_oo)):
        resultat.objectifs.append((oo, liens[oo.id_oo]))
    return resultat
