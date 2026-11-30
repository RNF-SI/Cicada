"""#849 — Délais en cascade dans le bon ordre : proxy > gunicorn > requête SQL.

Avec Apache à 60 s (défaut) devant gunicorn à 120 s, une opération de 60 à
120 s répondait 502 alors que Django finissait le travail ; l'utilisateur
relançait (plan dupliqué deux fois, import rejoué)."""
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]


def _proxy():
    texte = (RACINE / 'frontend/docker/apache/httpd.conf').read_text()
    m = re.search(r'^\s*ProxyTimeout\s+(\d+)', texte, re.M)
    assert m, "ProxyTimeout absent du httpd.conf du frontend (défaut Apache : 60 s)"
    return int(m.group(1))


def _gunicorn():
    texte = (RACINE / 'backend/Dockerfile.prod').read_text()
    return int(re.search(r'"--timeout",\s*"(\d+)"', texte).group(1)), texte


def _sql_s():
    texte = (RACINE / 'backend/docker/entrypoint.sh').read_text()
    return int(re.search(r'CICADA_DB_STATEMENT_TIMEOUT_MS:-(\d+)', texte).group(1)) / 1000


def test_proxy_au_dessus_de_gunicorn_au_dessus_de_la_requete_sql():
    gunicorn, _ = _gunicorn()
    assert _proxy() > gunicorn > _sql_s()


def test_gunicorn_sert_plusieurs_requetes_par_processus():
    """Trois opérations lentes ne figent plus l'instance pour tous."""
    _, texte = _gunicorn()
    assert '"--worker-class", "gthread"' in texte
    assert int(re.search(r'"--threads",\s*"(\d+)"', texte).group(1)) >= 4
