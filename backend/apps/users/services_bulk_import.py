"""
Service pour l'import en masse de sites depuis des fichiers GeoJSON ou CSV.
"""
import csv
import io
import json
import logging
import re
import unicodedata

from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Polygon
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from apps.core.models import Nomenclature
from apps.notifications.models import ValidationRequest
from apps.notifications.services import NotificationService

from .models import BibOrganismes, BulkImportJob, CorOgSite, CorRoleSite, Role, Site

logger = logging.getLogger(__name__)

# Mapping auto-détection: clé source (lowercase) -> champ cible
FIELD_MAPPING_HINTS = {
    # nom_site
    'nom_site': 'nom_site',
    'nom': 'nom_site',
    'name': 'nom_site',
    'site_name': 'nom_site',
    'site': 'nom_site',
    'label': 'nom_site',
    'libelle': 'nom_site',
    # id_inpn
    'id_inpn': 'id_inpn',
    'inpn': 'id_inpn',
    'code_inpn': 'id_inpn',
    'cdsinp': 'id_inpn',
    # id_local
    'id_local': 'id_local',
    'id': 'id_local',
    'code': 'id_local',
    'code_local': 'id_local',
    'identifiant': 'id_local',
    # type_site_id
    'type_site_id': 'type_site_id',
    'type_site': 'type_site_id',
    'type': 'type_site_id',
    'id_type_site': 'type_site_id',
    # surf_off
    'surf_off': 'surf_off',
    'surface': 'surf_off',
    'superficie': 'surf_off',
    'area': 'surf_off',
    'surface_ha': 'surf_off',
    # marin
    'marin': 'marin',
    'marine': 'marin',
    'milieu_marin': 'marin',
    # outre_mer
    'outre_mer': 'outre_mer',
    'outremer': 'outre_mer',
    'overseas': 'outre_mer',
    # organisme (#647) : rattachement du site à son (ses) organisme(s)
    'organisme': 'organisme',
    'organismes': 'organisme',
    'nom_organisme': 'organisme',
    'id_organisme': 'organisme',
    'uuid_organisme': 'organisme',
    'gestionnaire': 'organisme',
    'gestionnaires': 'organisme',
    'organisme_gestionnaire': 'organisme',
    'structure': 'organisme',
    'operateur': 'organisme',
    'opérateur': 'organisme',
    # referent (#647) : rattachement du site à son (ses) utilisateur(s)
    'referent': 'referent',
    'référent': 'referent',
    'referents': 'referent',
    'référents': 'referent',
    'referent_email': 'referent',
    'email_referent': 'referent',
    'utilisateur': 'referent',
    'utilisateurs': 'referent',
}

TARGET_FIELDS = [
    'nom_site', 'id_inpn', 'id_local', 'type_site_id', 'surf_off', 'marin',
    'outre_mer', 'organisme', 'referent',
]

# Séparateurs acceptés pour déclarer plusieurs organismes / référents sur une
# même ligne. La virgule est exclue : elle sépare déjà les colonnes en CSV.
_MULTI_VALUE_SEPARATORS = re.compile(r"[;|\n]+")


def _texte(mapped, champ):
    """#842 — Valeur texte d'un champ mappé. Un GeoJSON peut porter un nombre
    (`"id_inpn": 12345`) : `.strip()` sur un entier levait une erreur 500."""
    valeur = mapped.get(champ)
    return '' if valeur is None else str(valeur).strip()


def _normalize_key(value):
    """Clé de comparaison : minuscules, sans accent, espaces normalisés."""
    text = unicodedata.normalize('NFKD', str(value).strip().lower())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', text).strip()


def _split_multi(value):
    """Découpe une cellule pouvant contenir plusieurs valeurs (« A ; B »)."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        raw = value
    else:
        raw = _MULTI_VALUE_SEPARATORS.split(str(value))
    return [str(v).strip() for v in raw if v is not None and str(v).strip()]


class _Ambiguous:
    """Marqueur : plusieurs enregistrements portent la même clé."""


class RelationResolver:
    """
    Résout, pour tout un lot d'import, les colonnes « organisme » et
    « référent » vers de vrais enregistrements (#647).

    Sans cette résolution, tous les sites d'un import étaient rattachés au
    seul organisme de l'importateur (et à lui seul comme référent), ce qui
    obligeait à corriger en SQL après coup.

    Deux requêtes au plus pour l'ensemble du lot, jamais une par ligne.
    """

    def __init__(self, sites, user=None):
        self.user = user
        self._organismes = self._build_organisme_index(sites)
        self._users = self._build_user_index(sites)

    # ------------------------------------------------------------------ index

    @staticmethod
    def _collect_tokens(sites, field):
        tokens = []
        for site_data in sites:
            mapped = site_data.get('mapped_data') or {}
            tokens.extend(_split_multi(mapped.get(field)))
        return tokens

    def _build_organisme_index(self, sites):
        if not self._collect_tokens(sites, 'organisme'):
            return {}
        index = {}

        def _add(key, org):
            if not key:
                return
            current = index.get(key)
            if current is None:
                index[key] = org
            elif current is not _Ambiguous and current.pk != org.pk:
                index[key] = _Ambiguous

        for org in BibOrganismes.objects.only(
            'id_organisme', 'uuid_organisme', 'nom_organisme'
        ):
            _add(_normalize_key(org.nom_organisme or ''), org)
            _add(str(org.id_organisme), org)
            if org.uuid_organisme:
                _add(str(org.uuid_organisme).lower(), org)
        return index

    def _build_user_index(self, sites):
        tokens = {_normalize_key(t) for t in self._collect_tokens(sites, 'referent')}
        tokens.discard('')
        if not tokens:
            return {}
        index = {}
        candidates = (
            Role.objects.annotate(
                _email_lower=Lower('email'),
                _identifiant_lower=Lower('identifiant'),
            )
            .filter(Q(_email_lower__in=tokens) | Q(_identifiant_lower__in=tokens))
            .select_related('id_organisme')
        )

        def _add(key, role):
            if not key:
                return
            current = index.get(key)
            if current is None:
                index[key] = role
            elif current is not _Ambiguous and current.pk != role.pk:
                index[key] = _Ambiguous

        for role in candidates:
            _add(_normalize_key(role.email or ''), role)
            _add(_normalize_key(role.identifiant or ''), role)
        return index

    # ---------------------------------------------------------------- resolve

    def resolve_organismes(self, mapped):
        """Retourne (liste d'organismes, liste de warnings) pour une ligne."""
        organismes = []
        warnings = []
        for token in _split_multi(mapped.get('organisme')):
            found = self._organismes.get(_normalize_key(token))
            if found is _Ambiguous:
                warnings.append(
                    f"Plusieurs organismes portent le nom \"{token}\" : "
                    "le site ne sera pas rattaché automatiquement."
                )
            elif found is None:
                warnings.append(
                    f"Organisme introuvable : \"{token}\". {self._fallback_org_message()}"
                )
            elif not self._can_link(found):
                warnings.append(
                    f"« {token} » n'est pas votre organisme : il ne sera pas "
                    "rattaché au site. Demandez ce lien depuis la fiche du site, "
                    "il sera validé par cet organisme. "
                    f"{self._fallback_org_message()}"
                )
            elif all(o.pk != found.pk for o in organismes):
                organismes.append(found)
        return organismes, warnings

    def resolve_referents(self, mapped):
        """Retourne (liste d'utilisateurs, liste de warnings) pour une ligne."""
        referents = []
        warnings = []
        for token in _split_multi(mapped.get('referent')):
            found = self._users.get(_normalize_key(token))
            if found is _Ambiguous:
                warnings.append(
                    f"Plusieurs utilisateurs correspondent à \"{token}\" : "
                    "aucun ne sera rattaché au site."
                )
            elif found is None:
                warnings.append(
                    f"Utilisateur introuvable : \"{token}\". {self._fallback_referent_message()}"
                )
            elif not found.active:
                warnings.append(
                    f"Le compte \"{token}\" est désactivé : "
                    "il ne sera pas rattaché au site."
                )
            elif not self._can_assign(found):
                warnings.append(
                    f"L'utilisateur \"{token}\" n'appartient pas à votre organisme : "
                    "il ne sera pas rattaché au site."
                )
            elif all(r.pk != found.pk for r in referents):
                referents.append(found)
        return referents, warnings

    def _can_link(self, organisme):
        """Un admin d'organisme (ou un utilisateur) ne déclare gestionnaire
        d'un site que son propre organisme, comme à la création d'un site à
        l'unité : la création est validée par son organisme, qui n'engage pas
        une autre structure. Un lien vers un autre organisme passe par une
        demande que cet organisme valide (``site_org_link``)."""
        user = self.user
        if user is None or user.is_super_admin() or user.is_redacteur_principal():
            return True
        # `Role.id_organisme` pointe l'organisme par son UUID (to_field).
        return bool(user.id_organisme_id) and organisme.uuid_organisme == user.id_organisme_id

    def _can_assign(self, role):
        """Un admin d'organisme ne peut rattacher que ses propres utilisateurs."""
        user = self.user
        if user is None or user.is_super_admin() or user.is_redacteur_principal():
            return True
        if not user.id_organisme:
            return False
        return role.id_organisme_id == user.id_organisme_id

    def _fallback_org_message(self):
        user = self.user
        if user is not None and user.id_organisme:
            return (
                "Le site sera rattaché à votre organisme "
                f"(« {user.id_organisme.nom_organisme} »)."
            )
        return "Aucun organisme ne sera rattaché au site."

    def _fallback_referent_message(self):
        if self.user is not None:
            return "Vous serez référent du site."
        return "Aucun référent ne sera rattaché au site."


class BulkSiteImportService:
    """Service pour parser, valider et importer des sites en masse."""

    # #842 — Plafond de lignes par fichier : au-delà, la validation (doublons,
    # noms proches) dépassait le délai du serveur dans la requête.
    LIGNES_MAX = 2000

    @classmethod
    def _verifier_plafond(cls, nombre):
        if nombre > cls.LIGNES_MAX:
            raise ValueError(
                f"Le fichier compte {nombre} lignes : au plus {cls.LIGNES_MAX} par import. "
                "Découpez-le en plusieurs fichiers.")

    # Géométries nues : refusées en import en masse (aucune propriété de site
    # comme le nom) mais détectées pour un message d'erreur explicite (#439).
    _BARE_GEOMETRY_TYPES = (
        'Point', 'MultiPoint', 'LineString', 'MultiLineString',
        'Polygon', 'MultiPolygon', 'GeometryCollection',
    )

    @staticmethod
    def parse_geojson(file_content):
        """
        Parse un fichier GeoJSON pour l'import en masse de sites.

        Accepte une FeatureCollection ou une Feature seule (enveloppée). Une
        géométrie nue (Polygon, Point…) est refusée avec un message explicite :
        elle ne porte aucune propriété de site (nom…), donc rien à importer
        (#439). Retourne une liste de dicts avec 'properties' et 'geometry'.
        """
        try:
            data = json.loads(file_content)
        except (json.JSONDecodeError, ValueError) as e:
            raise ValueError(f"Fichier JSON invalide : {e}")

        if not isinstance(data, dict) or 'type' not in data:
            raise ValueError(
                "GeoJSON non reconnu : le fichier doit être une FeatureCollection "
                "(ou une Feature) contenant les sites à importer."
            )

        geo_type = data.get('type')
        if geo_type == 'FeatureCollection':
            pass
        elif geo_type == 'Feature':
            data = {'type': 'FeatureCollection', 'features': [data]}
        elif geo_type in BulkSiteImportService._BARE_GEOMETRY_TYPES:
            raise ValueError(
                f"Le fichier ne contient qu'une géométrie « {geo_type} » sans "
                "propriétés de site (nom, code…). L'import en masse attend une "
                "FeatureCollection de Features (une par site, avec ses attributs)."
            )
        else:
            raise ValueError(
                f"Type GeoJSON « {geo_type} » non pris en charge. Attendu : une "
                "FeatureCollection (ou une Feature) décrivant les sites."
            )

        features = data.get('features', [])
        if not features:
            raise ValueError("Le fichier ne contient aucune entité (feature) à importer.")
        BulkSiteImportService._verifier_plafond(len(features))

        result = []
        for i, feature in enumerate(features):
            if not isinstance(feature, dict) or feature.get('type') != 'Feature':
                continue
            properties = feature.get('properties', {}) or {}
            geometry = feature.get('geometry')
            result.append({
                'row_index': i,
                'properties': properties,
                'geometry': geometry,
            })

        if not result:
            raise ValueError("Aucune feature valide trouvée dans le fichier.")

        return result

    @staticmethod
    def parse_csv(file_content):
        """
        Parse un fichier CSV.
        Retourne une liste de dicts avec 'properties' (pas de géométrie).
        """
        try:
            if isinstance(file_content, bytes):
                file_content = file_content.decode('utf-8-sig')
            reader = csv.DictReader(io.StringIO(file_content))
            rows = list(reader)
        except Exception as e:
            raise ValueError(f"Fichier CSV invalide: {e}")

        if not rows:
            raise ValueError("Le fichier CSV est vide.")
        BulkSiteImportService._verifier_plafond(len(rows))

        result = []
        for i, row in enumerate(rows):
            # Filter out None keys from csv.DictReader
            properties = {k: v for k, v in row.items() if k is not None}
            result.append({
                'row_index': i,
                'properties': properties,
                'geometry': None,
            })

        return result

    @staticmethod
    def detect_field_mapping(property_names):
        """
        Auto-détecte le mapping entre les propriétés source et les champs cibles.
        Retourne un dict {source_property: target_field}.
        """
        mapping = {}
        used_targets = set()

        for prop in property_names:
            prop_lower = prop.lower().strip()
            target = FIELD_MAPPING_HINTS.get(prop_lower)
            if target and target not in used_targets:
                mapping[prop] = target
                used_targets.add(target)

        return mapping

    @staticmethod
    def apply_field_mapping(sites, mapping):
        """
        Applique le mapping des champs aux données parsées.
        Retourne une liste de dicts avec les champs cibles.
        """
        result = []
        for site_data in sites:
            properties = site_data['properties']
            mapped = {}
            for source_key, target_field in mapping.items():
                if source_key in properties:
                    mapped[target_field] = properties[source_key]

            result.append({
                'row_index': site_data['row_index'],
                'original_properties': properties,
                'mapped_data': mapped,
                'geometry': site_data.get('geometry'),
            })
        return result

    @staticmethod
    def validate_batch(sites, user=None):
        """
        Valide un batch de sites.
        Retourne la même liste enrichie de 'errors', 'warnings', 'duplicate_info'.

        `user` (l'importateur) sert à résoudre les colonnes « organisme » et
        « référent » (#647) : messages de repli et périmètre autorisé.
        """
        resolver = RelationResolver(sites, user)
        # Collect all id_inpn in DB for duplicate check
        all_inpn_in_batch = [
            _texte(s['mapped_data'], 'id_inpn')
            for s in sites
            if s['mapped_data'].get('id_inpn')
        ]
        existing_inpn_sites = {}
        if all_inpn_in_batch:
            for site in Site.objects.filter(id_inpn__in=all_inpn_in_batch).values('id_inpn', 'nom_site', 'id_site'):
                existing_inpn_sites[site['id_inpn']] = site

        # Collect all nom_site in DB for exact name duplicate check
        all_names_in_batch = [
            _texte(s['mapped_data'], 'nom_site')
            for s in sites
            if s['mapped_data'].get('nom_site')
        ]
        existing_name_sites = {}
        noms_minuscules = {n.lower() for n in all_names_in_batch if n}
        if noms_minuscules:
            # #842 — une requête `IN` plutôt qu'un `OR` d'`iexact` par ligne.
            for site in (Site.objects.annotate(_nom=Lower('nom_site'))
                         .filter(_nom__in=noms_minuscules, active=True).values('nom_site', 'id_site')):
                existing_name_sites[site['nom_site'].lower()] = site

        # Collect similar names in DB (word-based + icontains)
        similar_name_sites = {}
        batch_name_words = {}
        names_to_check = [
            n for n in all_names_in_batch
            if n and len(n) >= 3 and n.lower() not in existing_name_sites
        ]
        if names_to_check:
            # Pre-compute significant words per batch name
            all_search_words = set()
            for name in names_to_check:
                words = _extract_significant_words(name)
                batch_name_words[name.lower()] = words
                all_search_words.update(words)

            # Build DB query: icontains for full names + significant words.
            # #842 — par lots de noms : une seule requête à des milliers de
            # `OR` dépassait le délai du serveur.
            mots = [w for w in sorted(all_search_words) if len(w) >= 5][:50]
            vus = set()
            db_candidates = []
            lots = [names_to_check[i:i + 200] for i in range(0, len(names_to_check), 200)] or [[]]
            for k, lot in enumerate(lots):
                search_q = Q()
                for name in lot:
                    search_q |= Q(nom_site__icontains=name)
                if k == 0:
                    for word in mots:
                        search_q |= Q(nom_site__icontains=word)
                if not search_q:
                    continue
                for cand in (Site.objects.annotate(_nom=Lower('nom_site'))
                             .filter(search_q, active=True)
                             .exclude(_nom__in=noms_minuscules)
                             .values('id_site', 'nom_site').distinct()[:200]):
                    if cand['id_site'] not in vus:
                        vus.add(cand['id_site'])
                        db_candidates.append(cand)

            # Match candidates to each batch name
            for name_lower, words in batch_name_words.items():
                matches = []
                for cand in db_candidates:
                    cand_lower = cand['nom_site'].lower()
                    if cand_lower == name_lower:
                        continue
                    # Original substring match
                    is_substring = name_lower in cand_lower
                    # Word overlap match (2+ shared significant words)
                    has_word_overlap = _names_are_similar_words(
                        words, _extract_significant_words(cand['nom_site'])
                    )
                    if is_substring or has_word_overlap:
                        matches.append(cand)
                if matches:
                    similar_name_sites[name_lower] = matches[:5]

        # Pre-compute significant words for intra-batch comparison
        batch_site_words = {}
        for site_data in sites:
            nom = _texte(site_data['mapped_data'], 'nom_site')
            if nom and len(nom) >= 3:
                batch_site_words[site_data['row_index']] = {
                    'name': nom,
                    'words': _extract_significant_words(nom),
                }

        # Track intra-batch duplicates
        seen_inpn = {}
        seen_names = {}

        # Build lookup tables for site type nomenclatures
        site_type_nomenclatures = Nomenclature.objects.filter(
            id_type__mnemonique='Espace naturel'
        )
        valid_nomenclature_ids = set()
        nomenclature_by_mnemonique = {}
        nomenclature_by_label = {}
        for nom in site_type_nomenclatures:
            valid_nomenclature_ids.add(nom.id_nomenclature)
            nomenclature_by_mnemonique[nom.mnemonique.lower()] = nom.id_nomenclature
            nomenclature_by_label[nom.label.lower()] = nom.id_nomenclature

        valid_type_names = [
            f"{n.mnemonique} ({n.label})"
            for n in site_type_nomenclatures
        ]

        for site_data in sites:
            errors = []
            warnings = []
            duplicate_info = None
            mapped = site_data['mapped_data']

            # Validate nom_site
            nom_site = _texte(mapped, 'nom_site')
            if not nom_site:
                errors.append("Le nom du site est obligatoire.")
            elif len(nom_site) < 3:
                errors.append("Le nom doit contenir au moins 3 caractères.")

            # Validate surf_off
            surf_off = mapped.get('surf_off')
            if surf_off is not None and surf_off != '':
                try:
                    surf_val = float(surf_off)
                    if surf_val < 0:
                        errors.append("La surface ne peut pas être négative.")
                except (ValueError, TypeError):
                    errors.append("La surface doit être un nombre.")

            # Validate and resolve type_site_id (accepts ID, mnemonique or label)
            type_site_id = mapped.get('type_site_id')
            if type_site_id is not None and type_site_id != '':
                resolved_id = _resolve_site_type(
                    type_site_id, valid_nomenclature_ids,
                    nomenclature_by_mnemonique, nomenclature_by_label,
                )
                if resolved_id is not None:
                    mapped['type_site_id'] = resolved_id
                else:
                    errors.append(
                        f"Type de site introuvable : \"{type_site_id}\". "
                        f"Valeurs acceptées : {', '.join(valid_type_names)}"
                    )

            # Validate id_inpn uniqueness
            id_inpn = _texte(mapped, 'id_inpn')
            if id_inpn:
                # Check DB duplicate
                if id_inpn in existing_inpn_sites:
                    db_site = existing_inpn_sites[id_inpn]
                    errors.append(
                        f"Ce code INPN est déjà utilisé par le site \"{db_site['nom_site']}\"."
                    )
                    duplicate_info = {
                        'type': 'exact_inpn',
                        'existing_site_id': db_site['id_site'],
                        'existing_site_name': db_site['nom_site'],
                    }
                # Check intra-batch duplicate
                elif id_inpn in seen_inpn:
                    errors.append(
                        f"Code INPN en doublon dans le fichier (ligne {seen_inpn[id_inpn] + 1})."
                    )
                else:
                    seen_inpn[id_inpn] = site_data['row_index']

            # Validate nom_site uniqueness
            if nom_site:
                nom_site_lower = nom_site.lower()
                # Check DB duplicate (exact match, case-insensitive)
                if nom_site_lower in existing_name_sites:
                    db_site = existing_name_sites[nom_site_lower]
                    errors.append(
                        f"Ce nom de site est déjà utilisé par le site \"{db_site['nom_site']}\"."
                    )
                    if not duplicate_info:
                        duplicate_info = {
                            'type': 'exact_name',
                            'existing_site_id': db_site['id_site'],
                            'existing_site_name': db_site['nom_site'],
                        }
                # Check intra-batch duplicate (exact match, case-insensitive)
                elif nom_site_lower in seen_names:
                    errors.append(
                        f"Nom de site en doublon dans le fichier (ligne {seen_names[nom_site_lower] + 1})."
                    )
                else:
                    seen_names[nom_site_lower] = site_data['row_index']

                # Similar names in DB (non-blocking warning)
                if nom_site_lower not in existing_name_sites and len(nom_site) >= 3:
                    similar = similar_name_sites.get(nom_site_lower, [])
                    if similar:
                        names_list = ", ".join(
                            f'"{s["nom_site"]}"' for s in similar
                        )
                        warnings.append(
                            f"Nom similaire à des sites existants : {names_list}."
                        )
                        site_data['similar_names'] = similar

                # Similar names intra-batch (non-blocking warning)
                if len(nom_site) >= 3:
                    current_info = batch_site_words.get(site_data['row_index'])
                    if current_info and current_info['words']:
                        similar_in_batch = []
                        for other_idx, other_info in batch_site_words.items():
                            if other_idx == site_data['row_index']:
                                continue
                            if other_info['name'].lower() == nom_site_lower:
                                continue
                            if _names_are_similar_words(
                                current_info['words'], other_info['words']
                            ):
                                similar_in_batch.append(other_info['name'])
                        if similar_in_batch:
                            names_list = ", ".join(
                                f'"{n}"' for n in similar_in_batch[:5]
                            )
                            warnings.append(
                                f"Nom similaire à d'autres sites du fichier : {names_list}."
                            )

            # Résolution organisme / référent (#647)
            organismes, org_warnings = resolver.resolve_organismes(mapped)
            referents, ref_warnings = resolver.resolve_referents(mapped)
            warnings.extend(org_warnings)
            warnings.extend(ref_warnings)
            site_data['resolved_organismes'] = [
                {'id_organisme': o.id_organisme, 'nom_organisme': o.nom_organisme}
                for o in organismes
            ]
            site_data['resolved_referents'] = [
                {'id_role': r.pk, 'nom': r.get_full_name(), 'email': r.email}
                for r in referents
            ]

            # Validate geometry
            geometry = site_data.get('geometry')
            has_geometry = False
            if geometry:
                try:
                    geom = GEOSGeometry(json.dumps(geometry))
                    if geom.geom_type not in ('Polygon', 'MultiPolygon'):
                        errors.append("La géométrie doit être un Polygon ou MultiPolygon.")
                    else:
                        has_geometry = True
                except Exception as e:
                    errors.append(f"Géométrie invalide: {e}")

            site_data['errors'] = errors
            site_data['warnings'] = warnings
            site_data['duplicate_info'] = duplicate_info
            site_data['has_geometry'] = has_geometry

        return sites

    @staticmethod
    def import_sites(sites, user, selected_indices=None, progression=None):
        """
        Importe les sites validés.
        - Super admin: sites actifs + CorRoleSite(referent) + CorOgSite(principal)
        - Autres: sites inactifs + ValidationRequest(site_creation)

        Les colonnes « organisme » et « référent » du fichier (#647) déterminent
        les rattachements ligne par ligne. À défaut (colonne absente ou valeur
        introuvable), on retombe sur l'ancien comportement : organisme de
        l'importateur, importateur référent.

        Les valeurs sont re-résolues ici et jamais reprises telles quelles du
        client : la réponse de validation transite par le navigateur.

        ``progression(traites)`` (#842) est appelé tous les 25 sites : la tâche
        Celery y écrit l'avancement du job.

        Returns dict with {created, failed, validation_pending, details}.
        """
        if selected_indices is not None:
            sites = [s for s in sites if s['row_index'] in selected_indices]

        resolver = RelationResolver(sites, user)
        is_super_admin = user.is_super_admin()
        created = 0
        failed = 0
        validation_pending = 0
        details = []

        for rang, site_data in enumerate(sites):
            if progression and rang and rang % 25 == 0:
                progression(rang)
            mapped = site_data['mapped_data']
            nom_site = _texte(mapped, 'nom_site')

            try:
                with transaction.atomic():
                    # Prepare site fields
                    site_kwargs = {
                        'nom_site': nom_site,
                        'active': is_super_admin,
                    }

                    id_local = mapped.get('id_local')
                    if id_local:
                        site_kwargs['id_local'] = str(id_local).strip()

                    id_inpn = _texte(mapped, 'id_inpn')
                    if id_inpn:
                        site_kwargs['id_inpn'] = id_inpn

                    surf_off = mapped.get('surf_off')
                    if surf_off is not None and surf_off != '':
                        site_kwargs['surf_off'] = float(surf_off)

                    marin = mapped.get('marin')
                    if marin is not None and marin != '':
                        site_kwargs['marin'] = _parse_bool(marin)

                    outre_mer = mapped.get('outre_mer')
                    if outre_mer is not None and outre_mer != '':
                        site_kwargs['outre_mer'] = _parse_bool(outre_mer)

                    # Type de site (already resolved to ID during validation)
                    type_site_id = mapped.get('type_site_id')
                    if type_site_id is not None and type_site_id != '':
                        try:
                            site_kwargs['id_type_site'] = Nomenclature.objects.get(
                                id_nomenclature=int(type_site_id)
                            )
                        except (Nomenclature.DoesNotExist, ValueError, TypeError):
                            pass

                    # Create site
                    site = Site(**site_kwargs)

                    # Geometry (normalisation + réparation partagée)
                    geometry = site_data.get('geometry')
                    if geometry:
                        from .geo_utils import normalize_to_multipolygon
                        site.geom = normalize_to_multipolygon(geometry)

                    site.save()

                    # Rattachements issus du fichier, avec repli sur
                    # l'importateur quand la ligne n'en déclare pas (#647)
                    organismes, _org_warnings = resolver.resolve_organismes(mapped)
                    if not organismes and user.id_organisme:
                        organismes = [user.id_organisme]
                    referents, _ref_warnings = resolver.resolve_referents(mapped)

                    for position, organisme in enumerate(organismes):
                        CorOgSite.objects.get_or_create(
                            id_site=site,
                            uuid_og=organisme,
                            defaults={'principal': position == 0},
                        )

                    for referent in referents:
                        CorRoleSite.objects.get_or_create(
                            id_site=site,
                            id_role=referent,
                            defaults={
                                'referent': True,
                                'referent_valid': True,
                                'conservateur': False,
                            },
                        )

                    if is_super_admin:
                        # Super admin : le site est actif immédiatement.
                        # L'importateur ne devient référent que si le fichier
                        # n'a désigné personne.
                        if not referents:
                            CorRoleSite.objects.get_or_create(
                                id_site=site,
                                id_role=user,
                                defaults={
                                    'referent': True,
                                    'referent_valid': True,
                                    'conservateur': False,
                                },
                            )
                        created += 1
                        details.append({
                            'row_index': site_data['row_index'],
                            'nom_site': nom_site,
                            'status': 'created',
                            'site_id': site.id_site,
                            'organismes': [o.nom_organisme for o in organismes],
                            'referents': [r.get_full_name() for r in referents] or [user.get_full_name()],
                        })
                    else:
                        # Non-admin: validation request
                        validation_request = ValidationRequest.objects.create(
                            request_type='site_creation',
                            status='pending',
                            requester=user,
                            target_site=site,
                            justification=f"Import en masse - Création du site {nom_site}",
                            request_as_referent=True,
                        )
                        NotificationService.notify_validators(validation_request)
                        validation_pending += 1
                        details.append({
                            'row_index': site_data['row_index'],
                            'nom_site': nom_site,
                            'status': 'validation_pending',
                            'site_id': site.id_site,
                            'validation_request_id': validation_request.id,
                            'organismes': [o.nom_organisme for o in organismes],
                            'referents': [r.get_full_name() for r in referents],
                        })

            except Exception as e:
                logger.error(f"Erreur import site ligne {site_data['row_index']}: {e}")
                failed += 1
                details.append({
                    'row_index': site_data['row_index'],
                    'nom_site': nom_site,
                    'status': 'failed',
                    'error': str(e),
                })

        return {
            'created': created,
            'failed': failed,
            'validation_pending': validation_pending,
            'details': details,
        }


def _resolve_site_type(value, valid_ids, by_mnemonique, by_label):
    """
    Resolve a site type value to a nomenclature ID.
    Accepts: numeric ID, mnemonique (e.g. 'RNN'), or label (e.g. 'Réserve Naturelle Nationale').
    Case-insensitive for mnemonique and label.
    Returns the id_nomenclature or None if not found.
    """
    # Try as numeric ID first
    try:
        type_id = int(value)
        if type_id in valid_ids:
            return type_id
    except (ValueError, TypeError):
        pass

    # Try as mnemonique or label (case-insensitive)
    value_lower = str(value).strip().lower()
    if value_lower in by_mnemonique:
        return by_mnemonique[value_lower]
    if value_lower in by_label:
        return by_label[value_lower]

    return None


def _parse_bool(value):
    """Parse a boolean value from various formats."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ('true', '1', 'oui', 'yes', 'o', 'y')
    return bool(value)


# Common words in French conservation site names that should be ignored
# when comparing name similarity (they appear in nearly all site names).
_SITE_NAME_COMMON_WORDS = {
    'réserve', 'reserve', 'naturelle', 'naturel', 'nationale', 'national',
    'régionale', 'regional', 'régional', 'regionale',
    'parc', 'espace', 'site', 'zone', 'aire',
    'forêt', 'foret', 'protection', 'conservatoire', 'domaine',
    'dans', 'avec', 'pour', 'plus', 'sans', 'sous',
    'tout', 'tous', 'cette', 'entre', 'aussi',
}


def _extract_significant_words(name):
    """
    Extract significant words from a site name for similarity comparison.
    Filters out short words (< 4 chars) and common conservation terms.
    """
    normalized = re.sub(r"[''`\-/]", " ", name.lower())
    words = normalized.split()
    return {w for w in words if len(w) >= 4 and w not in _SITE_NAME_COMMON_WORDS}


def _names_are_similar_words(words_a, words_b):
    """Check if two sets of significant words share enough overlap (>= 2)."""
    if not words_a or not words_b:
        return False
    return len(words_a & words_b) >= 2
