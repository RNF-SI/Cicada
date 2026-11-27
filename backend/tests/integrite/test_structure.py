"""Filets de structure (#869) : ce qu'on oublie de régénérer.

- un modèle modifié sans sa migration : l'instance mise à jour par le bouton
  n'aurait pas la colonne ;
- un endpoint modifié sans régénérer le schéma OpenAPI committé : la référence
  de l'API servie sous `/aide/` décrirait autre chose que le code.

Le troisième filet, les clés de traduction absentes de `fr.json`, est côté
interface : `frontend/src/app/shared/utils/cles-traduction.spec.ts`.
"""
import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command

SCHEMA_COMMITTE = Path(__file__).resolve().parents[3] / 'documentation' / 'docs' / 'api' / 'openapi.json'


@pytest.mark.django_db
def test_aucune_migration_manquante():
    sortie = StringIO()
    try:
        call_command('makemigrations', check=True, dry_run=True, stdout=sortie, stderr=sortie)
    except SystemExit:
        pytest.fail(
            "Un modèle a changé sans migration : lancer "
            "`docker compose exec web python manage.py makemigrations`.\n" + sortie.getvalue())


def _differences(avant, apres, chemin=''):
    """Chemins qui diffèrent entre deux schémas (les 20 premiers suffisent)."""
    if avant == apres:
        return
    if isinstance(avant, dict) and isinstance(apres, dict):
        for cle in sorted(set(avant) | set(apres)):
            if cle not in avant:
                yield f'+ {chemin}/{cle}'
            elif cle not in apres:
                yield f'- {chemin}/{cle}'
            else:
                yield from _differences(avant[cle], apres[cle], f'{chemin}/{cle}')
    else:
        yield f'~ {chemin}'


def test_schema_openapi_committe_a_jour(tmp_path):
    if not SCHEMA_COMMITTE.exists():
        pytest.skip(
            "documentation/ hors de portée (conteneur de développement : seul backend/ est "
            "monté) ; le contrôle tourne en CI, où tout le dépôt est présent.")
    genere = tmp_path / 'openapi.json'
    call_command('spectacular', format='openapi-json', file=str(genere), stdout=StringIO(), stderr=StringIO())
    ecarts = list(_differences(
        json.loads(SCHEMA_COMMITTE.read_text(encoding='utf-8')),
        json.loads(genere.read_text(encoding='utf-8'))))
    assert not ecarts, (
        "Le schéma OpenAPI committé n'est plus à jour : relancer `scripts/export-openapi.sh` "
        "et committer les JSON.\n" + '\n'.join(ecarts[:20]))
