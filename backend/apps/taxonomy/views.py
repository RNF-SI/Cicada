"""Vues API pour le référentiel TaxRef."""

from django.db import models
from django.db.models import Q, F
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Taxref, VMTaxrefListForAutocomplete, TMetaTaxref
from .serializers import (
    TaxrefListSerializer,
    TaxrefDetailSerializer,
    TaxrefAutocompleteSerializer,
    TaxrefVersionSerializer,
)
from apps.core.parametres import entier_borne


class TaxrefViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API pour le référentiel taxonomique TaxRef.

    GET /api/taxref/             — liste paginée avec filtres
    GET /api/taxref/<cd_nom>/    — détail d'un taxon
    GET /api/taxref/autocomplete/?search=<terme>&limit=20
    GET /api/taxref/version/     — version courante
    GET /api/taxref/search/<field>/<ilike>/  — recherche libre
    """

    permission_classes = [IsAuthenticated]
    lookup_field = 'cd_nom'

    def get_queryset(self):
        qs = Taxref.objects.all()

        # Filtres
        cd_nom = self.request.query_params.get('cd_nom')
        if cd_nom:
            qs = qs.filter(cd_nom=cd_nom)

        regne = self.request.query_params.get('regne')
        if regne:
            qs = qs.filter(regne__iexact=regne)

        group2_inpn = self.request.query_params.get('group2_inpn')
        if group2_inpn:
            qs = qs.filter(group2_inpn__iexact=group2_inpn)

        id_rang = self.request.query_params.get('id_rang')
        if id_rang:
            qs = qs.filter(id_rang=id_rang)

        # rank_limit : ne garder que les rangs >= au rang donné
        rank_limit = self.request.query_params.get('rank_limit')
        if rank_limit:
            qs = qs.filter(id_rang=rank_limit)

        # Filtrer uniquement les noms valides (cd_nom == cd_ref)
        valid_only = self.request.query_params.get('valid_only')
        if valid_only and valid_only.lower() in ('true', '1'):
            qs = qs.filter(cd_nom=F('cd_ref'))

        return qs.order_by('cd_nom')

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return TaxrefDetailSerializer
        return TaxrefListSerializer

    @action(detail=False, methods=['get'])
    def version(self, request):
        """Retourne la version courante du référentiel TaxRef."""
        meta = TMetaTaxref.objects.filter(
            referential_name='taxref'
        ).order_by('-update_date').first()
        if not meta:
            return Response(
                {'detail': 'Aucune version de TaxRef installée.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(TaxrefVersionSerializer(meta).data)

    @action(detail=False, methods=['get'])
    def autocomplete(self, request):
        """
        Autocomplete sur les taxons via trigrammes + unaccent.

        Paramètres :
        - search : terme de recherche (min 2 caractères)
        - limit : nombre max de résultats (défaut 20)
        - regne : filtre optionnel par règne
        - group2_inpn : filtre optionnel par groupe
        """
        # Bornée : un ILIKE par mot sur toute la table, des milliers de mots
        # d'un caractère tenaient un worker et la base plusieurs minutes.
        search = request.query_params.get('search', '').strip()[:200]
        if len(search) < 2:
            return Response([])

        try:
            limit = max(1, min(int(request.query_params.get('limit', 20)), 100))
        except (TypeError, ValueError):
            limit = 20

        # #449 — Recherche élargie incluant les SYNONYMES. La vue
        # `vm_taxref_list_forautocomplete` ne contient que les noms valides
        # (cd_nom = cd_ref) ; pour retrouver un taxon par un de ses synonymes,
        # on interroge directement la table `taxref` (qui contient toutes les
        # graphies) et on expose le nom valide + un drapeau `is_synonyme`.
        include_synonyms = request.query_params.get('include_synonyms', '').lower() in ('1', 'true', 'yes')

        from django.db import connection
        # Recherche par mots : chaque mot doit apparaître (sous-chaîne, sans
        # accents) — sinon un espace casse la recherche (ex. « chene pubescent »
        # ne trouvait pas « Chêne pubescent » selon les variantes de casse/pluriel).
        words = [w for w in search.split() if len(w) >= 2][:8] or [search]
        # Colonne de recherche selon la source (vue = search_name ; table = lb_nom).
        search_col = 'lb_nom' if include_synonyms else 'search_name'
        with connection.cursor() as cursor:
            text_conds = " AND ".join(
                [f"unaccent({search_col}) ILIKE unaccent(%s)"] * len(words)
            )
            if include_synonyms:
                sql = f"""
                    SELECT cd_nom, cd_ref, lb_nom AS search_name, nom_valide,
                           nom_vern, lb_nom, regne, group2_inpn, id_rang,
                           (cd_nom <> cd_ref) AS is_synonyme
                    FROM taxonomie.taxref
                    WHERE {text_conds}
                """
            else:
                sql = f"""
                    SELECT cd_nom, cd_ref, search_name, nom_valide,
                           nom_vern, lb_nom, regne, group2_inpn, id_rang,
                           false AS is_synonyme
                    FROM taxonomie.vm_taxref_list_forautocomplete
                    WHERE {text_conds}
                """
            params = [f'%{w}%' for w in words]

            # Filtres optionnels (colonnes présentes dans la vue ET la table).
            regne = request.query_params.get('regne')
            if regne:
                sql += " AND regne = %s"
                params.append(regne)

            group2_inpn = request.query_params.get('group2_inpn')
            if group2_inpn:
                sql += " AND group2_inpn = %s"
                params.append(group2_inpn)

            # #443 : faire remonter les espèces et taxons infra-spécifiques
            # (sous-espèce, variété, forme) avant les genres / familles / rangs
            # supérieurs, qui « polluaient » le haut de la liste (retour CEN
            # Bourgogne). La similarité reste le tri secondaire.
            sql += f"""
                ORDER BY
                    CASE id_rang
                        WHEN 'ES'   THEN 0
                        WHEN 'SSES' THEN 1
                        WHEN 'VAR'  THEN 2
                        WHEN 'FO'   THEN 3
                        ELSE 4
                    END,
                    similarity(unaccent({search_col}), unaccent(%s)) DESC
                LIMIT %s
            """
            params.extend([search, limit])

            cursor.execute(sql, params)
            columns = [col[0] for col in cursor.description]
            results = [dict(zip(columns, row)) for row in cursor.fetchall()]

        return Response(results)

    @action(
        detail=False,
        methods=['get'],
        url_path='search/(?P<field>[a-z_]+)/(?P<ilike>.+)',
    )
    def search_field(self, request, field=None, ilike=None):
        """
        Recherche libre sur un champ donné du TaxRef.

        GET /api/taxref/search/nom_vern/renard/
        """
        allowed_fields = [
            'lb_nom', 'nom_complet', 'nom_valide', 'nom_vern',
            'nom_vern_eng', 'groupe2_inpn', 'famille', 'ordre', 'classe',
        ]
        if field not in allowed_fields:
            return Response(
                {'detail': f"Champ '{field}' non autorisé. "
                           f"Champs autorisés : {', '.join(allowed_fields)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        limit = entier_borne(request.query_params, 'limit', 20, 1, 100)
        qs = Taxref.objects.filter(
            **{f'{field}__icontains': ilike}
        ).order_by('cd_nom')[:limit]

        return Response(TaxrefListSerializer(qs, many=True).data)

    @staticmethod
    def _candidats(raw, nombre=3):
        """Noms approchants (trigrammes), à confirmer par l'utilisateur. Dans
        un point de sauvegarde : un échec (extension absente) ne doit pas
        laisser la transaction de la requête dans l'erreur."""
        from django.db import DatabaseError, connection, transaction
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("""
                    SELECT cd_nom, nom_valide, nom_vern
                    FROM taxonomie.vm_taxref_list_forautocomplete
                    WHERE unaccent(search_name) ILIKE unaccent(%s)
                    ORDER BY similarity(unaccent(search_name), unaccent(%s)) DESC
                    LIMIT %s
                """, [f'%{raw}%', raw, nombre])
                return [{'cd_nom': r[0], 'nom_valide': r[1], 'nom_vern': r[2]} for r in cursor.fetchall()]
        except DatabaseError:
            return []

    @action(detail=False, methods=['post'], url_path='validate-bulk')
    def validate_bulk(self, request):
        """
        Valide une liste d'entrées (codes cd_nom, noms scientifiques
        ou noms vernaculaires) contre le référentiel TaxRef.

        Auto-détection du format :
        - Entrée numérique → recherche par cd_nom (exact)
        - Entrée texte → recherche par nom scientifique puis nom vernaculaire

        POST body: {"items": ["212", "Lynx lynx", "Loutre d'Europe", ...]}
        Returns: {
            "found": [{"input": "...", "cd_nom": ..., "nom_complet": ..., ...}],
            "not_found": [{"input": "...", "candidates": [...]}],
        }
        """
        items = request.data.get('items', [])
        if not items:
            return Response({'found': [], 'not_found': []})
        if not isinstance(items, list) or len(items) > 500:
            return Response({'items': ["500 éléments au plus par appel."]}, status=400)

        found = []
        not_found = []
        already_found_cd_noms = set()

        # Regrouper numériques et textes
        numeric_items = []
        text_items = []
        for item in items:
            raw = str(item).strip()
            if not raw:
                continue
            try:
                numeric_items.append((raw, int(raw)))
            except (ValueError, TypeError):
                text_items.append(raw)

        # 1) Recherche par cd_nom (batch)
        if numeric_items:
            codes = [code for _, code in numeric_items]
            qs = Taxref.objects.filter(cd_nom__in=codes).values(
                'cd_nom', 'nom_complet', 'nom_valide', 'nom_vern',
                'regne', 'group2_inpn', 'id_rang',
            )
            found_map = {item['cd_nom']: item for item in qs}
            for raw, code in numeric_items:
                if code in found_map and code not in already_found_cd_noms:
                    entry = dict(found_map[code])
                    entry['input'] = raw
                    found.append(entry)
                    already_found_cd_noms.add(code)
                elif code not in found_map:
                    not_found.append({'input': raw, 'candidates': []})

        # 2) Recherche par nom (texte) — #843 : correspondances EXACTES
        # (insensibles à la casse) en une seule requête pour toute la liste,
        # par ordre de préférence des colonnes. Un nom sans correspondance
        # exacte n'est jamais « trouvé » : les noms approchants sont proposés
        # en candidats (une approximation rendue comme trouvée rattachait un
        # mauvais taxon — « Rosa » ramenait le premier taxon contenant « rosa »).
        colonnes = ('lb_nom', 'nom_complet', 'nom_valide', 'nom_vern')
        cles = {raw.lower() for raw in text_items}
        exacts = {}
        if cles:
            from django.db.models.functions import Lower
            filtre = Q()
            for col in colonnes:
                filtre |= Q(**{f'_{col}__in': cles})
            lignes = (Taxref.objects.annotate(**{f'_{col}': Lower(col) for col in colonnes})
                      .filter(filtre).order_by('cd_nom')
                      .values('cd_nom', 'nom_complet', 'nom_valide', 'nom_vern',
                              'regne', 'group2_inpn', 'id_rang', *(f'_{c}' for c in colonnes)))
            for ligne in lignes:
                for rang, col in enumerate(colonnes):
                    cle = ligne[f'_{col}']
                    if cle in cles and (cle not in exacts or rang < exacts[cle][0]):
                        exacts[cle] = (rang, {k: v for k, v in ligne.items() if not k.startswith('_')})

        for raw in text_items:
            match = exacts.get(raw.lower(), (None, None))[1]
            if match and match['cd_nom'] not in already_found_cd_noms:
                entry = dict(match)
                entry['input'] = raw
                found.append(entry)
                already_found_cd_noms.add(match['cd_nom'])
            elif not match:
                not_found.append({'input': raw, 'candidates': self._candidats(raw)})

        return Response({'found': found, 'not_found': not_found})
