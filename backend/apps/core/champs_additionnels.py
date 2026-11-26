"""
Champs additionnels : règles de lecture et de contrôle (#126).

Les définitions vivent dans `ChampAdditionnel` (une par champ, par instance) ;
les valeurs sur l'objet concerné, dans un JSON `champs_additionnels` indexé par
le `code` du champ.

Tout passe par ce module, pour que les règles ne soient écrites qu'une fois :

- `valider()` — ce qu'un formulaire envoie devient ce qui s'enregistre. Le
  contrôle est fait **ici, côté serveur** (type, obligatoire, appartenance à la
  liste), pas seulement dans le navigateur ;
- `presenter()` — les valeurs prêtes à afficher (page du plan, exports) ;
- `reprendre()` — ce qu'une nouvelle version d'un plan garde de la précédente ;
- `publiques()` — ce que l'API publique des métadonnées sert.

## Ce que deviennent les valeurs d'un champ désactivé

Elles restent enregistrées et ne sont plus ni affichées ni modifiables :
`valider()` repart toujours des valeurs existantes et n'y touche que pour les
champs actifs. Réactiver le champ les fait réapparaître.

## Ces valeurs ne quittent pas l'instance

Ni l'exploration des données ni le hub ne les reçoivent (`CLES_SENSIBLES`,
`apps/plans/exploration.py`) : ce sont des informations de gestion propres à la
structure. Seule l'API publique des plans en sert, champ par champ, quand le
super administrateur l'a décidé.
"""

import datetime
import math
import re
from decimal import Decimal, InvalidOperation

from django.apps import apps
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from .models import ChampAdditionnel

CODE_VALIDE = re.compile(r'^[a-z][a-z0-9_]{0,49}$')

LONGUEURS = {
    ChampAdditionnel.TYPE_TEXTE: 500,
    ChampAdditionnel.TYPE_TEXTE_LONG: 5000,
    ChampAdditionnel.TYPE_LIEN: 500,
}

#: Emplacement → modèle qui porte les valeurs (`champs_additionnels`).
MODELES = {
    ChampAdditionnel.EMPLACEMENT_PLAN: ('plans', 'PlanGestion'),
}


class ErreursChamps(Exception):
    """Valeurs refusées : `erreurs` associe le code du champ à son message."""

    def __init__(self, erreurs):
        super().__init__(erreurs)
        self.erreurs = erreurs


def definitions(emplacement, actifs=True):
    """Définitions d'un formulaire, dans l'ordre d'affichage."""
    champs = ChampAdditionnel.objects.filter(emplacement=emplacement)
    if actifs:
        champs = champs.filter(actif=True)
    return list(champs)


def vide(valeur):
    return valeur is None or valeur == ''


def _nombre(valeur):
    if isinstance(valeur, bool):
        raise ValueError
    if isinstance(valeur, str):
        valeur = valeur.strip().replace(' ', '').replace(',', '.')
    try:
        nombre = Decimal(str(valeur))
    except (InvalidOperation, ValueError):
        raise ValueError
    if not nombre.is_finite():
        raise ValueError
    if nombre == nombre.to_integral_value():
        return int(nombre)
    flottant = float(nombre)
    if not math.isfinite(flottant):
        raise ValueError
    return flottant


def nettoyer(champ, valeur):
    """
    La valeur telle qu'elle s'enregistre, ou ``None`` si elle est vide.

    Lève `ValueError(message)` si elle ne convient pas au type du champ.
    """
    if vide(valeur) or (isinstance(valeur, str) and not valeur.strip()):
        return None
    genre = champ.type_champ

    if genre in LONGUEURS:
        if not isinstance(valeur, str):
            raise ValueError("Texte attendu.")
        valeur = valeur.strip()
        if len(valeur) > LONGUEURS[genre]:
            raise ValueError(f"{LONGUEURS[genre]} caractères au plus.")
        if genre == ChampAdditionnel.TYPE_LIEN:
            try:
                URLValidator(schemes=['http', 'https'])(valeur)
            except ValidationError:
                raise ValueError("L'adresse commence par http:// ou https://.")
        return valeur

    if genre == ChampAdditionnel.TYPE_NOMBRE:
        try:
            return _nombre(valeur)
        except ValueError:
            raise ValueError("Nombre attendu.")

    if genre == ChampAdditionnel.TYPE_DATE:
        if not isinstance(valeur, str):
            raise ValueError("Date attendue (AAAA-MM-JJ).")
        try:
            return datetime.date.fromisoformat(valeur.strip()).isoformat()
        except ValueError:
            raise ValueError("Date attendue (AAAA-MM-JJ).")

    if genre == ChampAdditionnel.TYPE_BOOLEEN:
        if not isinstance(valeur, bool):
            raise ValueError("Oui ou non attendu.")
        return valeur

    if genre == ChampAdditionnel.TYPE_LISTE:
        codes = {choix.get('code') for choix in champ.choix or [] if isinstance(choix, dict)}
        if not isinstance(valeur, str) or valeur not in codes:
            raise ValueError("Cette valeur n'est pas dans la liste.")
        return valeur

    raise ValueError("Type de champ inconnu.")


def valider(emplacement, recues, existantes=None, *, seulement=None, exiger_obligatoires=True):
    """
    Rend le JSON complet à enregistrer, ou lève `ErreursChamps`.

    - `recues` : ce que le formulaire envoie (`{code: valeur}`) ; une clé qui ne
      correspond à aucun champ actif est ignorée ;
    - `existantes` : les valeurs déjà enregistrées — celles des champs
      désactivés sont conservées telles quelles ;
    - `seulement` : codes modifiables par cet appel (plan validé : les seuls
      champs « modifiables sur un plan validé ») ; les autres ne bougent pas et
      ne sont pas contrôlés.
    """
    if recues is None:
        recues = {}
    if not isinstance(recues, dict):
        raise ErreursChamps({'champs_additionnels': "Un objet {code: valeur} est attendu."})
    resultat = dict(existantes or {})
    erreurs = {}
    for champ in definitions(emplacement):
        if seulement is not None and champ.code not in seulement:
            continue
        if champ.code in recues:
            try:
                valeur = nettoyer(champ, recues[champ.code])
            except ValueError as erreur:
                erreurs[champ.code] = str(erreur)
                continue
            if valeur is None:
                resultat.pop(champ.code, None)
            else:
                resultat[champ.code] = valeur
        if exiger_obligatoires and champ.obligatoire and vide(resultat.get(champ.code)):
            erreurs[champ.code] = "Ce champ est obligatoire."
    if erreurs:
        raise ErreursChamps(erreurs)
    return resultat


def _affichage(champ, valeur):
    genre = champ.type_champ
    if genre == ChampAdditionnel.TYPE_BOOLEEN:
        return "Oui" if valeur else "Non"
    if genre == ChampAdditionnel.TYPE_LISTE:
        for choix in champ.choix or []:
            if isinstance(choix, dict) and choix.get('code') == valeur:
                return choix.get('libelle') or valeur
        # Choix retiré de la liste depuis : mieux vaut le code que rien.
        return str(valeur)
    if genre == ChampAdditionnel.TYPE_DATE:
        try:
            return datetime.date.fromisoformat(str(valeur)).strftime('%d/%m/%Y')
        except ValueError:
            return str(valeur)
    if genre == ChampAdditionnel.TYPE_NOMBRE:
        return str(valeur).replace('.', ',')
    return str(valeur)


def presenter(emplacement, valeurs, champs=None):
    """
    Les valeurs renseignées des champs actifs, prêtes à afficher.

    `champs` : définitions déjà lues, pour une liste d'objets (une seule requête).
    """
    valeurs = valeurs or {}
    champs = definitions(emplacement) if champs is None else champs
    return [
        {
            'code': champ.code,
            'libelle': champ.libelle,
            'type': champ.type_champ,
            'valeur': valeurs[champ.code],
            'affichage': _affichage(champ, valeurs[champ.code]),
        }
        for champ in champs
        if not vide(valeurs.get(champ.code))
    ]


def reprendre(emplacement, valeurs):
    """
    Ce qu'une nouvelle version garde des valeurs de la précédente.

    Un champ « non repris » désigne ce document-là (son identifiant dans une
    gestion documentaire, par exemple) : le recopier ferait pointer la nouvelle
    version sur la fiche de l'ancienne. Les valeurs d'un champ désactivé
    suivent leur réglage ; celles d'un champ supprimé ne sont pas reprises.
    """
    valeurs = valeurs or {}
    repris = {
        champ.code for champ in definitions(emplacement, actifs=False)
        if champ.repris_nouvelle_version
    }
    return {code: valeur for code, valeur in valeurs.items() if code in repris}


def publiques(emplacement, valeurs, champs=None):
    """`{code: valeur}` des champs actifs servis par l'API publique."""
    valeurs = valeurs or {}
    champs = definitions(emplacement) if champs is None else champs
    return {
        champ.code: valeurs[champ.code]
        for champ in champs
        if champ.api_publique and not vide(valeurs.get(champ.code))
    }


def modifiables_hors_brouillon(emplacement):
    """Codes des champs qui se renseignent aussi sur un plan validé."""
    return {champ.code for champ in definitions(emplacement) if champ.modifiable_plan_valide}


def _objets(champ):
    application, modele = MODELES[champ.emplacement]
    return apps.get_model(application, modele).objects


def nombre_de_valeurs(champ):
    """Nombre d'objets qui portent une valeur pour ce champ."""
    return _objets(champ).filter(champs_additionnels__has_key=champ.code).count()


def choix_utilises(champ, codes):
    """Parmi `codes`, ceux qu'au moins un objet a choisis (liste de choix)."""
    return sorted(
        code for code in codes
        if _objets(champ).filter(**{f'champs_additionnels__{champ.code}': code}).exists()
    )
