#!/bin/bash

# Script d'initialisation pour l'application Django
set -e

# Fixer les permissions des volumes montes (executes en root)
if [ "$(id -u)" = "0" ]; then
    # -h : jamais la cible d'un lien posé dans ces dossiers (l'un d'eux est
    # monté depuis l'hôte).
    chown -hR cicada:cicada /app/logs /app/media /app/static 2>/dev/null || true
    # Jeton de l'instance auprès de l'API de suivi (#696) : monté depuis l'hôte
    # en root:root 600, donc illisible par l'utilisateur `cicada` une fois les
    # privilèges abandonnés. Lu ici, encore en root, et transmis par
    # l'environnement (que l'application consulte en premier). Sans cela, la
    # demande d'adhésion au hub restait introuvable dans l'interface, alors
    # qu'un `docker exec` (root) la disait possible.
    if [ -z "${CICADA_TRACKING_TOKEN:-}" ] && [ -r /etc/cicada/instance_token ]; then
        CICADA_TRACKING_TOKEN="$(tr -d '[:space:]' < /etc/cicada/instance_token)"
        export CICADA_TRACKING_TOKEN
    fi
    # Modules Docker : si la socket Docker est montée en dev, rattacher
    # l'utilisateur cicada au groupe propriétaire de la socket pour qu'il
    # puisse piloter les conteneurs sans tourner en root.
    if [ -S /var/run/docker.sock ]; then
        _docker_gid="$(stat -c '%g' /var/run/docker.sock 2>/dev/null || true)"
        if [ -n "$_docker_gid" ]; then
            if ! getent group "$_docker_gid" >/dev/null 2>&1; then
                groupadd -g "$_docker_gid" dockerhost 2>/dev/null || true
            fi
            usermod -aG "$_docker_gid" cicada 2>/dev/null || true
        fi
    fi
    exec gosu cicada "$0" "$@"
fi

# Si la commande est celery (worker ou beat), l'exécuter directement sans init.
# Les workers n'ont pas besoin de migrer — seul le conteneur web le fait.
if [ "$#" -gt 0 ] && echo "$1" | grep -q "celery"; then
    echo "=== Exécution Celery : $@ ==="
    exec "$@"
fi

# --- Initialisation (toujours exécutée pour web/gunicorn/runserver) ---

echo "=== Initialisation de l'application Django ==="

# Fonction pour attendre que la base de données soit disponible
wait_for_db() {
    echo "En attente de la base de données..."
    while ! nc -z $DB_HOST $DB_PORT; do
        echo "PostgreSQL n'est pas encore disponible - attente..."
        sleep 2
    done
    echo "PostgreSQL est disponible !"
}

# Fonction pour attendre que Redis soit disponible
wait_for_redis() {
    # #851 — attente bornée : l'application sait tourner sans Redis (tâches de
    # fond en échec, protégées). Un web qui redémarre pendant une panne Redis
    # doit démarrer quand même.
    echo "En attente de Redis..."
    _attente=0
    while ! nc -z -w 2 $REDIS_HOST $REDIS_PORT; do
        if [ "$_attente" -ge 60 ]; then
            echo "Redis injoignable depuis 60 s : démarrage sans lui (tâches de fond indisponibles)."
            return 0
        fi
        echo "Redis n'est pas encore disponible - attente..."
        sleep 2
        _attente=$((_attente + 2))
    done
    echo "Redis est disponible !"
}

# Extraction des paramètres de connexion depuis DATABASE_URL et REDIS_URL
if [ -n "$DATABASE_URL" ]; then
    export DB_HOST=$(echo $DATABASE_URL | sed -n 's/.*@\([^:]*\):.*/\1/p')
    export DB_PORT=$(echo $DATABASE_URL | sed -n 's/.*:\([0-9]*\)\/.*/\1/p')
fi

if [ -n "$REDIS_URL" ]; then
    export REDIS_HOST=$(echo $REDIS_URL | sed -n 's/.*@\([^:]*\):.*/\1/p')
    export REDIS_PORT=$(echo $REDIS_URL | sed -n 's/.*:\([0-9]*\)\/.*/\1/p')
fi

# Valeurs par défaut (POSTGRES_HOST/POSTGRES_PORT du docker-compose, sinon DB_HOST/DB_PORT)
export DB_HOST=${DB_HOST:-${POSTGRES_HOST:-db}}
export DB_PORT=${DB_PORT:-${POSTGRES_PORT:-5432}}
export REDIS_HOST=${REDIS_HOST:-redis}
export REDIS_PORT=${REDIS_PORT:-6379}

# Vérifier que netcat est disponible (installé dans le Dockerfile)
if ! command -v nc &> /dev/null; then
    echo "ERREUR: netcat n'est pas installé. Vérifiez le Dockerfile."
    exit 1
fi

# Attendre les services externes
wait_for_db
wait_for_redis

echo "=== Application des migrations ==="
python manage.py migrate --noinput

echo "=== Import des nomenclatures ==="
python manage.py import_nomenclatures || echo "WARN: import_nomenclatures a échoué (non bloquant)"

# #866 — CICADA_IMPORTS_TELECHARGES=false saute les référentiels téléchargés
# (HabRef, TaxRef, INPG, découpage administratif) : test de fumée des images,
# sans dépendre de sites externes. Jamais posé sur une instance.
if [ "${CICADA_IMPORTS_TELECHARGES:-true}" = "false" ]; then
    echo "=== Référentiels téléchargés : sautés (CICADA_IMPORTS_TELECHARGES=false) ==="
else
echo "=== Import HabRef ==="
python manage.py import_habref || echo "WARN: import_habref a échoué (non bloquant)"

echo "=== Import TaxRef ==="
python manage.py import_taxref ${TAXREF_IMPORT_OPTS:-} || echo "WARN: import_taxref a échoué (non bloquant)"

echo "=== Import INPG ==="
python manage.py import_inpg || echo "WARN: import_inpg a échoué (non bloquant)"
fi

echo "=== Import CAMPanule ==="
python manage.py import_campanule || echo "WARN: import_campanule a échoué (non bloquant)"

if [ "${CICADA_IMPORTS_TELECHARGES:-true}" != "false" ]; then
echo "=== Import référentiel géographique (régions/départements) ==="
python manage.py import_ref_geo || echo "WARN: import_ref_geo a échoué (non bloquant)"
fi

# Amorçage de l'index de recherche : rien à faire si l'index est déjà à jour.
# En régime courant il est maintenu par les signaux (validation d'un plan) ;
# mais une mise à jour applicative qui enrichit l'indexation ne réécrit rien
# toute seule — le contenu d'un plan validé ne bouge plus. D'où `--if-stale`,
# qui reconstruit quand les extracteurs ont changé de version (#634).
echo "=== Index de recherche ==="
python manage.py rebuild_search_index --if-stale || echo "WARN: rebuild_search_index a échoué (non bloquant)"

# #956 — une version de référentiel livrée attend la décision du super admin :
# il en est prévenu une fois par version (notification dans l'application).
echo "=== Nouvelles versions de référentiel ==="
python manage.py annoncer_referentiels || echo "WARN: annoncer_referentiels a échoué (non bloquant)"

echo "=== Collecte des fichiers statiques ==="
python manage.py collectstatic --noinput --clear

echo "=== Vérification du système Django ==="
python manage.py check

# Création d'un superutilisateur en développement si les variables sont définies
if [ "$DEBUG" = "True" ] && [ -n "$DJANGO_SUPERUSER_EMAIL" ]; then
    echo "=== Création du superutilisateur de développement ==="
    python manage.py shell -c "
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(email='$DJANGO_SUPERUSER_EMAIL').exists():
    User.objects.create_superuser(
        email='$DJANGO_SUPERUSER_EMAIL',
        password='$DJANGO_SUPERUSER_PASSWORD',
        nom_role='Admin',
        prenom_role='Super'
    )
    print('Superutilisateur créé avec succès')
else:
    print('Superutilisateur déjà existant')
"
fi

echo "=== Initialisation terminée ==="

# Durée maximale d'une requête SQL pour le serveur web (pas pour les commandes
# d'initialisation ni Celery, qui importent les référentiels) : une requête
# continue sinon après la mort du worker qui l'attendait (délai gunicorn 120 s).
export CICADA_DB_STATEMENT_TIMEOUT_MS="${CICADA_DB_STATEMENT_TIMEOUT_MS:-90000}"

# Lancer la commande passée (gunicorn en prod) ou runserver par défaut
if [ "$#" -gt 0 ]; then
    exec "$@"
else
    exec python manage.py runserver 0.0.0.0:8000
fi
