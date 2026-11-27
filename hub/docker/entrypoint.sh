#!/bin/bash
# Démarrage du hub d'exploration.
#
# Beaucoup plus court que celui de CICADA : pas de superutilisateur à créer, pas
# de référentiel taxonomique à importer, pas de fichiers statiques à collecter.
# Deux référentiels seulement, et ils sont petits.
set -e

# Image de production : démarré en root, le temps de rendre le dossier des
# journaux (monté depuis l'hôte) à l'utilisateur `cicada`, puis relancé sous
# son identité. -h : jamais la cible d'un lien posé dans ce dossier. L'image de
# développement n'a ni gosu ni cet utilisateur : elle reste telle quelle.
if [ "$(id -u)" = "0" ] && command -v gosu >/dev/null 2>&1 && id cicada >/dev/null 2>&1; then
    chown -hR cicada:cicada /app/logs 2>/dev/null || true
    exec gosu cicada "$0" "$@"
fi

echo "=== Hub d'exploration — démarrage ==="

echo "→ Attente de PostgreSQL (${POSTGRES_HOST:-db}:${POSTGRES_PORT:-5432})…"
until nc -z "${POSTGRES_HOST:-db}" "${POSTGRES_PORT:-5432}"; do
  sleep 1
done
echo "  PostgreSQL est prêt."

echo "→ Migrations…"
python manage.py migrate --noinput

# Les deux référentiels sont ignorés s'ils sont déjà chargés : le redémarrage
# d'un hub qui tourne depuis des mois ne doit pas coûter un réimport.
echo "→ Référentiel géographique…"
python manage.py import_ref_geo

echo "→ Nomenclatures…"
python manage.py import_nomenclatures
echo "→ Référentiels versionnés (#780)…"
python manage.py import_referentiels

echo "=== Prêt ==="
exec "$@"
