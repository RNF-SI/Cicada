"""
Export Excel de la page « Inventaires et suivis » (#828).

Une ligne par inventaire ou suivi, tels que la liste de l'écran les montre
(périmètre et filtres appliqués par la vue). Les champs stockés en mnémonique
(objectif, cible, fréquence, outils…) sont écrits en libellés, avec la même
règle que l'écran (`SuiviLabelsMixin` : mnémonique sans tenir compte de la
casse, à défaut le mnémonique lui-même), mais chargés en une seule requête.
"""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .export_theme import argb, neutraliser_formules

# (en-tête, largeur) — l'ordre est celui des colonnes du classeur.
COLONNES = [
    ('Intitulé', 40),
    ("Type d'action", 34),
    ('Statut', 12),
    ('Actif', 8),
    ('Plan de gestion', 34),
    ('Intégré au plan de gestion', 12),
    ('Sites', 30),
    ('Actions liées', 10),
    ('Objectif principal', 28),
    ('Objectif secondaire', 28),
    ('Cible principale', 24),
    ('Cible secondaire', 24),
    ('Taxon (TaxRef)', 24),
    ('Habitats', 30),
    ('Suit un indicateur', 10),
    ("Type d'indicateur", 14),
    ('Protocoles', 40),
    ('Date de lancement', 14),
    ('Année de fin', 10),
    ('Fréquence', 18),
    ('Outil de bancarisation', 22),
    ('Outil de saisie', 22),
    ('Transmission de la donnée', 12),
    ('Prix indicatif (€/an)', 12),
    ('Commentaires', 50),
]

# Champ du suivi → type de nomenclature dont il porte le mnémonique.
NOMENCLATURES = {
    'objectif_principal': 'OBJECTIF_SUIVI',
    'objectif_secondaire': 'OBJECTIF_SUIVI',
    'cibles_principales': 'CIBLE_SUIVI',
    'cible_secondaire': 'CIBLE_SUIVI',
    'type_indicateur': 'TYPE_INDICATEUR',
    'frequence_unite': 'FREQUENCE_EMBOITEMENT',
    'outil_bancarisation': 'BANCARISATION_STOCKAGE',
    'outil_saisie': 'OUTIL_SAISIE',
}


def _libelles():
    """{(type, mnémonique en minuscules): libellé} pour les nomenclatures des suivis."""
    from apps.core.models import Nomenclature
    lignes = Nomenclature.objects.filter(
        id_type__mnemonique__in=set(NOMENCLATURES.values())
    ).values_list('id_type__mnemonique', 'mnemonique', 'label')
    libelles = {}
    for type_, mnemonique, label in lignes:
        libelles.setdefault((type_, (mnemonique or '').lower()), label)
    return libelles


def _oui_non(valeur):
    if valeur is None:
        return None
    return 'Oui' if valeur else 'Non'


def _habitats(suivi):
    habitats = suivi.habitats or []
    noms = [h.get('lb_hab_fr') or str(h.get('cd_hab', '')) for h in habitats if isinstance(h, dict)]
    return ', '.join(n for n in noms if n) or (suivi.habitat_ref or None)


def _frequence(suivi, libelle):
    if not suivi.frequence_nombre and not suivi.frequence_unite:
        return None
    unite = libelle('frequence_unite', suivi.frequence_unite) or ''
    texte = f"{suivi.frequence_nombre or ''} × {unite}".strip(' ×')
    if suivi.frequence_unite_precision:
        texte = f"{texte} ({suivi.frequence_unite_precision})"
    return texte or None


def construire_export_inventaires(suivis) -> bytes:
    """Classeur des suivis/inventaires donnés (déjà filtrés par la vue)."""
    libelles = _libelles()

    def libelle(champ, mnemonique):
        if not mnemonique:
            return None
        return libelles.get((NOMENCLATURES[champ], mnemonique.lower()), mnemonique)

    classeur = Workbook()
    feuille = classeur.active
    feuille.title = 'Inventaires et suivis'
    feuille.append([titre for titre, _ in COLONNES])
    entete = Font(bold=True, color='FFFFFFFF')
    fond = PatternFill('solid', fgColor=argb())
    for colonne, (_titre, largeur) in enumerate(COLONNES, start=1):
        cellule = feuille.cell(row=1, column=colonne)
        cellule.font = entete
        cellule.fill = fond
        cellule.alignment = Alignment(wrap_text=True, vertical='center')
        feuille.column_dimensions[get_column_letter(colonne)].width = largeur
    feuille.freeze_panes = 'B2'

    for suivi in suivis:
        type_action = suivi.id_type_action
        operations = list(suivi.operations.all())
        sites = sorted({site.nom_site for op in operations for site in op.sites.all() if site.nom_site})
        feuille.append([
            suivi.intitule,
            f"{type_action.cd_nomenclature} — {type_action.label}" if type_action else None,
            suivi.id_statut.label if suivi.id_statut_id else None,
            _oui_non(suivi.actif),
            suivi.id_pg.nom if suivi.id_pg_id else None,
            _oui_non(suivi.integre_plan_gestion),
            ', '.join(sites) or None,
            len(operations),
            libelle('objectif_principal', suivi.objectif_principal),
            libelle('objectif_secondaire', suivi.objectif_secondaire),
            libelle('cibles_principales', suivi.cibles_principales),
            libelle('cible_secondaire', suivi.cible_secondaire),
            suivi.taxon_taxref or None,
            _habitats(suivi),
            _oui_non(suivi.suit_indicateur),
            libelle('type_indicateur', suivi.type_indicateur),
            ', '.join(n for n in (p.nom_protocole or p.protocole_campanule_nom for p in suivi.protocoles.all()) if n) or None,
            suivi.date_lancement_suivi,
            suivi.annee_fin_suivi,
            _frequence(suivi, libelle),
            libelle('outil_bancarisation', suivi.outil_bancarisation),
            libelle('outil_saisie', suivi.outil_saisie),
            _oui_non(suivi.transmission_donnee),
            float(suivi.prix_indicatif) if suivi.prix_indicatif is not None else None,
            suivi.commentaires or None,
        ])
        feuille.cell(row=feuille.max_row, column=18).number_format = 'DD/MM/YYYY'

    neutraliser_formules(classeur)
    tampon = io.BytesIO()
    classeur.save(tampon)
    return tampon.getvalue()
