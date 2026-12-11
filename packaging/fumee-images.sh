#!/bin/bash
# Test de fumée des images de production (#866).
#
# Démarre les images backend et frontend avec le compose LIVRÉ dans le paquet
# (docker-compose.yml + docker-compose.db.yml + docker-compose.frontend-ports.yml,
# tels quels), puis vérifie ce que les tests unitaires ne voient jamais :
#   1. web sain (migrations, démarrage de config.settings.production) ;
#   2. worker et beat stables 60 s (aucun redémarrage, cf. #827) ;
#   3. une tâche Celery envoyée par web s'exécute sur le worker ;
#   4. la page d'accueil, /api/health/ready/ (base + Redis) et /aide/ répondent
#      à travers le frontend ;
#   5. les journaux de production (django, error, audit) sont ouverts dans
#      le dossier de l'hôte (#848).
#
# Seuls changent, par un fichier d'override : les dossiers de l'hôte
# (/etc/cicada, /var/log/cicada, /var/lib/cicada/updates, /usr/share/cicada)
# remappés dans un dossier de travail, et les référentiels téléchargés
# désactivés (CICADA_IMPORTS_TELECHARGES=false : pas de dépendance à des sites
# externes).
#
# Usage :
#   packaging/fumee-images.sh                 # images ghcr.io/rnf-si/cicada-*:fumee déjà construites
#   packaging/fumee-images.sh --construire    # les construit d'abord (Dockerfile.prod, frontend/Dockerfile)
# Variables : CICADA_VERSION (étiquette des images, défaut « fumee »),
#   FUMEE_PORT (port local du frontend, défaut 18080), FUMEE_GARDER=1 (laisse
#   la pile en place après le test, pour l'inspecter).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RACINE="$(cd "$SCRIPT_DIR/.." && pwd)"
PAQUET="$SCRIPT_DIR/debian/usr/share/cicada"

export CICADA_VERSION="${CICADA_VERSION:-fumee}"
PORT="${FUMEE_PORT:-18080}"
BACKEND_IMAGE="ghcr.io/rnf-si/cicada-backend:$CICADA_VERSION"
FRONTEND_IMAGE="ghcr.io/rnf-si/cicada-frontend:$CICADA_VERSION"

etape() { echo; echo "=== $* ==="; }
echec() { echo "ÉCHEC : $*" >&2; exit 1; }

if [ "${1:-}" = "--construire" ]; then
    # Sans BuildKit, frontend/Dockerfile.dockerignore est ignoré et le
    # .dockerignore de la racine exclut frontend/ : la construction échoue.
    docker buildx version >/dev/null 2>&1 \
        || echec "BuildKit (docker buildx) requis pour construire l'image frontend"
    etape "Construction des images de production ($CICADA_VERSION)"
    docker build -q -t "$BACKEND_IMAGE" --build-arg CICADA_VERSION="$CICADA_VERSION" \
        -f "$RACINE/backend/Dockerfile.prod" "$RACINE/backend"
    docker build -q -t "$FRONTEND_IMAGE" -f "$RACINE/frontend/Dockerfile" "$RACINE"
fi

# Dossier de travail sous $HOME par défaut : Docker installé par snap ne voit
# pas /tmp. En CI, RUNNER_TEMP.
BASE="${RUNNER_TEMP:-$HOME/.cache}"
mkdir -p "$BASE"
TRAVAIL="$(mktemp -d "$BASE/cicada-fumee.XXXXXX")"
mkdir -p "$TRAVAIL/etc/usershub" "$TRAVAIL/logs" "$TRAVAIL/updates"
: > "$TRAVAIL/etc/instance_token"

aleatoire() { python3 -c 'import secrets; print(secrets.token_hex(24))'; }

cat > "$TRAVAIL/.env" <<EOF
CICADA_VERSION=$CICADA_VERSION
SECRET_KEY=$(aleatoire)
POSTGRES_DB=cicada
POSTGRES_USER=cicada
POSTGRES_PASSWORD=$(aleatoire)
REDIS_PASSWORD=$(aleatoire)
ALLOWED_HOSTS=localhost,127.0.0.1,web
SITE_URL=http://localhost:$PORT
CICADA_PUBLIC_URL=http://localhost:$PORT
CICADA_INSTANCE_ID=fumee
CICADA_INSTANCE_LABEL=Test de fumée
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
FRONTEND_BIND=127.0.0.1
FRONTEND_PORT=$PORT
NUM_PROXIES=0
EOF

# Compose merge les volumes par chemin dans le conteneur : chaque ligne
# ci-dessous remplace la source hôte de la même cible.
cat > "$TRAVAIL/docker-compose.fumee.yml" <<EOF
services:
  db:
    volumes:
      - $RACINE/docker/postgres/init.sql:/docker-entrypoint-initdb.d/init.sql:ro
  web:
    environment:
      - CICADA_IMPORTS_TELECHARGES=false
    volumes:
      - $TRAVAIL/etc/instance_token:/etc/cicada/instance_token:ro
      - $TRAVAIL/etc/usershub:/etc/cicada/usershub:ro
      - $TRAVAIL/logs:/app/logs
      - $TRAVAIL/updates:/var/lib/cicada
  celery-worker:
    volumes:
      - $TRAVAIL/etc/instance_token:/etc/cicada/instance_token:ro
      - $TRAVAIL/logs:/app/logs
  celery-beat:
    volumes:
      - $TRAVAIL/etc/instance_token:/etc/cicada/instance_token:ro
      - $TRAVAIL/logs:/app/logs
EOF

COMPOSE=(docker compose -p cicada-fumee --env-file "$TRAVAIL/.env"
    -f "$PAQUET/docker-compose.yml"
    -f "$PAQUET/docker-compose.db.yml"
    -f "$PAQUET/docker-compose.frontend-ports.yml"
    -f "$TRAVAIL/docker-compose.fumee.yml")

terminer() {
    code=$?
    if [ "$code" -ne 0 ]; then
        etape "État des conteneurs et journaux (échec)"
        "${COMPOSE[@]}" ps -a || true
        "${COMPOSE[@]}" logs --no-color --tail=150 || true
        for f in "$TRAVAIL"/logs/*.log; do
            [ -f "$f" ] && { echo "--- $f"; tail -n 50 "$f"; }
        done
    fi
    if [ "${FUMEE_GARDER:-}" = "1" ]; then
        echo "Pile laissée en place (FUMEE_GARDER=1) : ${COMPOSE[*]} down -v"
    else
        "${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
        # Les journaux appartiennent à l'utilisateur du conteneur.
        docker run --rm --user 0 --entrypoint sh -v "$TRAVAIL:/d" "$BACKEND_IMAGE" \
            -c 'rm -rf /d/* /d/.env' >/dev/null 2>&1 || true
        rm -rf "$TRAVAIL" 2>/dev/null || true
    fi
    exit "$code"
}
trap terminer EXIT

etape "Démarrage du compose du paquet (images $CICADA_VERSION)"
"${COMPOSE[@]}" config -q
"${COMPOSE[@]}" up -d --wait --wait-timeout 900 \
    || echec "un service n'est pas devenu sain"

etape "Worker et beat stables pendant 60 s"
redemarrages() {
    docker inspect -f '{{.RestartCount}} {{.State.Status}}' \
        cicada_prod_celery_worker cicada_prod_celery_beat | tr '\n' ' '
}
avant="$(redemarrages)"
sleep 60
apres="$(redemarrages)"
echo "avant : $avant / après : $apres"
[ "$avant" = "$apres" ] || echec "worker ou beat a redémarré"
case "$apres" in *exited*|*restarting*|*dead*) echec "worker ou beat arrêté" ;; esac

etape "Une tâche Celery s'exécute sur le worker"
"${COMPOSE[@]}" exec -T web python manage.py shell -c "
# Les résultats ne sont pas stockés (#851) : la preuve est l'effet de la
# tâche, le battement que le worker note dans le dossier des journaux (#844).
import time
from django.utils import timezone
from apps.system.supervision import dernier_battement
from apps.system.tasks import battement
debut = timezone.now()
battement.delay()
for _ in range(120):
    vu = dernier_battement()
    if vu and vu >= debut:
        print('tâche exécutée par le worker :', vu.isoformat())
        break
    time.sleep(1)
else:
    raise SystemExit('aucun battement 120 s après la mise en file')
" || echec "la tâche Celery ne s'est pas exécutée"

etape "Accueil, santé et aide à travers le frontend"
URL="http://127.0.0.1:$PORT"
curl -fsS "$URL/" | grep -q "<app-root" || echec "page d'accueil sans <app-root>"
sante="$(curl -fsS "$URL/api/health/ready/")" || echec "/api/health/ready/ ne répond pas"
echo "$sante"
curl -fsS -o /dev/null "$URL/aide/" || echec "/aide/ ne répond pas"

etape "Journaux de production ouverts sur l'hôte"
for f in django.log error.log audit.log; do
    [ -f "$TRAVAIL/logs/$f" ] || echec "$f absent du dossier de l'hôte"
done
ls -l "$TRAVAIL/logs"

etape "Test de fumée réussi"
