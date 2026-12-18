"""
#973 — Fonctions du socle RH affichées en écriture inclusive.

Les libellés **enregistrés** ne changent pas (« Conservateur ») : seule leur
**présentation** devient inclusive (« Conservateur·rice »). Les fonctions,
les postes et le temps saisi restent tels quels en base.

Seules les fonctions du socle (`id_pg` vide) sont concernées : une fonction
propre à un plan est un libellé saisi par l'utilisateur, montré tel qu'il l'a
écrit. Les formes épicènes (Garde, Stagiaire, Bénévole…) n'ont pas d'entrée.

Le sens inverse (`libelle_enregistre`) ramène une forme affichée à la forme
enregistrée : une saisie ou un import qui reprend ce qu'on lui a montré
retrouve la fonction du socle au lieu d'en créer une homonyme.
"""

# Forme enregistrée → forme affichée.
LIBELLES_INCLUSIFS = {
    "Conservateur": "Conservateur·rice",
    "Directeur": "Directeur·rice",
    "Technicien": "Technicien·ne",
    "Garde-technicien": "Garde-technicien·ne",
    "Garde animateur": "Garde animateur·rice",
    "Animateur nature": "Animateur·rice nature",
    "Chargé de mission": "Chargé·e de mission",
    "Chargé d'études": "Chargé·e d'études",
    "Chargé de communication": "Chargé·e de communication",
    "Alternant / apprenti": "Alternant·e / apprenti·e",
}

_ENREGISTRES = {affiche.casefold(): enregistre
                for enregistre, affiche in LIBELLES_INCLUSIFS.items()}


def libelle_affiche(libelle, socle=True):
    """Libellé à montrer pour une fonction (inclusif si elle est du socle)."""
    if not socle or not libelle:
        return libelle
    return LIBELLES_INCLUSIFS.get(libelle, libelle)


def libelle_enregistre(libelle):
    """Forme enregistrée d'un libellé saisi, qu'il soit inclusif ou non."""
    if not libelle:
        return libelle
    return _ENREGISTRES.get(libelle.strip().casefold(), libelle)
