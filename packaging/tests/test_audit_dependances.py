"""
#925 — l'audit des dépendances échoue vraiment quand il trouve une faille.

Le workflow `audit-dependances.yml` était en `continue-on-error` : une faille
trouvée laissait le passage vert, et personne ne lisait les journaux. Ces
contrôles gardent ce qui le rend fiable :

- aucun job ni aucune étape en `continue-on-error` ;
- les projets Python (site d'aide compris), le frontend (livré et outillage) et les trois
  images publiées sont couverts ;
- l'outil de scan des images est épinglé par son empreinte, pas par une
  étiquette qu'un tiers peut déplacer ;
- une exception ne s'écrit jamais sans sa raison.
"""
import re
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parents[2]
WORKFLOW = RACINE / '.github' / 'workflows' / 'audit-dependances.yml'
EXCEPTIONS = RACINE / '.github' / 'audit'


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text())


def _commandes(job):
    return '\n'.join(etape.get('run', '') for etape in job['steps'])


def test_aucun_echec_tolere():
    texte = WORKFLOW.read_text()
    code = '\n'.join(ligne for ligne in texte.splitlines() if not ligne.lstrip().startswith('#'))
    assert 'continue-on-error' not in code
    # « || true » n'est admis que sur l'étape de relevé, qui porte son nom.
    for nom, job in _workflow()['jobs'].items():
        for etape in job['steps']:
            if '|| true' in etape.get('run', ''):
                assert 'information' in etape.get('name', '').lower(), (nom, etape.get('name'))


def test_les_projets_python_sont_audites():
    job = _workflow()['jobs']['python']
    assert job['strategy']['matrix']['projet'] == ['backend', 'hub', 'tracking-api', 'documentation']
    assert job['strategy']['fail-fast'] is False
    assert 'pip-audit' in _commandes(job)


def test_le_frontend_est_audite_livre_et_outillage():
    commandes = _commandes(_workflow()['jobs']['npm'])
    assert 'npm audit --omit=dev --audit-level=high' in commandes
    # L'outillage de build produit ce qui est livré : il est audité aussi.
    assert re.search(r'^\s*npm audit --audit-level=high\s*$', commandes, re.M)


def test_les_trois_images_publiees_sont_scannees():
    job = _workflow()['jobs']['images']
    assert job['strategy']['matrix']['image'] == ['backend', 'frontend', 'hub']
    assert job['strategy']['fail-fast'] is False
    commandes = _commandes(job)
    assert 'ghcr.io/rnf-si/cicada-${{ matrix.image }}:latest' in commandes
    assert '--exit-code 1' in commandes
    assert '--severity HIGH,CRITICAL' in commandes


def test_le_scanner_est_epingle_par_son_empreinte():
    commandes = _commandes(_workflow()['jobs']['images'])
    assert re.search(r'aquasec/trivy@sha256:[0-9a-f]{64}', commandes)
    assert not re.search(r'aquasec/trivy:[\w.]+', commandes)


def _exceptions(fichier):
    """[(identifiant, commentaire qui le précède)] d'un fichier d'exceptions."""
    resultat, commentaire = [], []
    for ligne in (EXCEPTIONS / fichier).read_text().splitlines():
        ligne = ligne.strip()
        if ligne.startswith('#'):
            commentaire.append(ligne.lstrip('# '))
        elif ligne:
            resultat.append((ligne.split()[0], ' '.join(commentaire)))
            commentaire = []
        else:
            commentaire = []
    return resultat


def test_une_exception_porte_sa_raison():
    for fichier in ('pip-audit-ignore.txt', 'trivyignore'):
        for identifiant, raison in _exceptions(fichier):
            assert re.match(r'^(CVE|GHSA|PYSEC)-', identifiant), (fichier, identifiant)
            assert len(raison) > 40, f'{fichier} : {identifiant} est ignorée sans explication'


def test_les_fichiers_d_exceptions_sont_ceux_du_workflow():
    texte = WORKFLOW.read_text()
    assert '.github/audit/pip-audit-ignore.txt' in texte
    assert '/audit/trivyignore' in texte
