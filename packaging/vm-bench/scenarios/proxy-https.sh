# DESCRIPTION: Apache de l'hôte devant CICADA : HTTPS côté application (ENABLE_SSL) sans boucle, adresse du client non falsifiable (X-Forwarded-For), en passant par Apache comme en joignant le port directement
# shellcheck shell=bash
# Sourcé par guest/run-scenario.sh.
#
#   ./bench.sh run proxy-https --backend-image /tmp/backend.tar --frontend-image /tmp/frontend.tar
#
# Les images testées (non publiées) arrivent par --backend-image / --frontend-image :
# ENABLE_SSL ne redirige plus côté Django (backend), l'Apache du conteneur
# frontend efface un X-Forwarded-For qui ne vient pas du pont Docker (frontend).

. "$BENCH_DIR/scenarios/behind-apache.sh"

FAUSSE_IP="203.0.113.77"

_charger_image() {   # $1 = backend | frontend
    local tar="$BENCH_DIR/$1-image.tar" loaded version
    [ -f "$tar" ] || { record INFO "Image $1 publiée (pas de --$1-image)"; return 0; }
    loaded="$(docker load -i "$tar" | sed -n 's/^Loaded image: //p' | tail -1)"
    version="$(env_value CICADA_VERSION)"
    docker tag "$loaded" "ghcr.io/rnf-si/cicada-$1:$version"
    record INFO "Image $1 locale : $loaded"
}

# Dernière ligne de connexion (succès ou refus) de audit.log : son adresse.
_derniere_ip() {
    grep 'CONNEXION' /var/log/cicada/audit.log | tail -1 | python3 -c 'import json,sys; print(json.loads(sys.stdin.read()).get("ip",""))'
}

_essai() {   # $1 = URL de connexion, $2.. = options curl ; mot de passe faux, fausse adresse
    local url="$1"; shift
    curl -s -o /dev/null --max-time 20 "$@" -H 'Content-Type: application/json' \
        -H "X-Forwarded-For: $FAUSSE_IP" \
        -d "{\"username\":\"$ADMIN_EMAIL\",\"password\":\"faux-mot-de-passe\"}" "$url"
}

scenario_checks() {
    step "Images testées"
    _charger_image backend
    _charger_image frontend
    bash -c '. /usr/share/cicada/compose-files.sh && cd /usr/share/cicada && docker compose $(compose_files_args) --env-file /var/lib/cicada/.env up -d' >/dev/null 2>&1
    wait_for 300 test "$(container_health cicada_prod_web)" = healthy
    wait_for 120 test "$(http_code "http://127.0.0.1:$FRONTEND_PORT/")" = 200
    # Le contrôle commun de connexion a tourné avec les images publiées : un
    # backend d'avant ce correctif redirige vers HTTPS dès ENABLE_SSL=true (301).
    check "Connexion du super-admin sur le port du frontend, images testées" test "$(http_code \
        -H 'Content-Type: application/json' -d "{\"username\":\"$ADMIN_EMAIL\",\"password\":\"$ADMIN_PASSWORD\"}" \
        "http://127.0.0.1:$FRONTEND_PORT/api/auth/login/")" = 200

    step "HTTPS côté application"
    check "ENABLE_SSL=true écrit par l'installateur (site publié en https)" grep -qx 'ENABLE_SSL=true' /var/lib/cicada/.env
    check "ENABLE_SSL transmis au conteneur web" bash -c "docker exec cicada_prod_web printenv ENABLE_SSL | grep -qx true"

    step "Vhost du guide actuel (tout vers :$FRONTEND_PORT)"
    vhost "guide actuel" ""
    check "Connexion du super-admin à travers Apache, sans boucle de redirection" test "$(login_via_apache)" = 200
    check "HSTS posé par l'application quand le proxy annonce HTTPS (X-Forwarded-Proto)" bash -c \
        "curl -s -D - -o /dev/null --max-time 10 -H 'X-Forwarded-Proto: https' --resolve '$DOMAIN:80:127.0.0.1' 'http://$DOMAIN/api/health/' | grep -qi '^strict-transport-security'"

    step "Adresse du client"
    _essai "http://$DOMAIN/api/auth/login/" --resolve "$DOMAIN:80:127.0.0.1"
    sleep 1
    local ip; ip="$(_derniere_ip)"
    check "À travers Apache : adresse lue = celle du client ($ip), pas l'en-tête forgé" \
        bash -c "[ -n '$ip' ] && [ '$ip' != '$FAUSSE_IP' ]"

    # Client extérieur simulé : un espace de noms réseau relié à l'hôte par une
    # paire veth. Ses paquets arrivent par une interface de l'hôte et passent
    # par la NAT de Docker comme ceux d'un poste du réseau (un appel de la VM
    # vers elle-même arriverait, lui, par la passerelle Docker).
    ip netns add client 2>/dev/null || true
    ip link add veth-hote type veth peer name veth-client 2>/dev/null || true
    ip link set veth-client netns client 2>/dev/null || true
    ip addr add 198.18.0.1/24 dev veth-hote 2>/dev/null || true
    ip link set veth-hote up
    ip netns exec client ip addr add 198.18.0.2/24 dev veth-client 2>/dev/null || true
    ip netns exec client ip link set veth-client up
    ip netns exec client ip link set lo up
    ip netns exec client ip route add default via 198.18.0.1 2>/dev/null || true

    ip netns exec client curl -s -o /dev/null --max-time 20 -H "Host: $DOMAIN" -H 'Content-Type: application/json' \
        -H "X-Forwarded-For: $FAUSSE_IP" \
        -d "{\"username\":\"$ADMIN_EMAIL\",\"password\":\"faux-mot-de-passe\"}" "http://198.18.0.1:$FRONTEND_PORT/api/auth/login/"
    sleep 1
    ip="$(_derniere_ip)"
    check "Port joint directement : adresse lue = celle du client 198.18.0.2 (lue : $ip), pas l'en-tête forgé" test "$ip" = 198.18.0.2

    step "Proxy de confiance déclaré (FRONTEND_PROXYS_CONFIANCE)"
    echo 'FRONTEND_PROXYS_CONFIANCE=198.18.0.2' >> /var/lib/cicada/.env
    bash -c '. /usr/share/cicada/compose-files.sh && cd /usr/share/cicada && docker compose $(compose_files_args) --env-file /var/lib/cicada/.env up -d frontend' >/dev/null 2>&1
    wait_for 120 test "$(http_code "http://127.0.0.1:$FRONTEND_PORT/")" = 200
    ip netns exec client curl -s -o /dev/null --max-time 20 -H "Host: $DOMAIN" -H 'Content-Type: application/json' \
        -H "X-Forwarded-For: $FAUSSE_IP" \
        -d "{\"username\":\"$ADMIN_EMAIL\",\"password\":\"faux-mot-de-passe\"}" "http://198.18.0.1:$FRONTEND_PORT/api/auth/login/"
    sleep 1
    ip="$(_derniere_ip)"
    check "Proxy déclaré : son X-Forwarded-For est cru (lue : $ip)" test "$ip" = "$FAUSSE_IP"
    sed -i '/^FRONTEND_PROXYS_CONFIANCE=/d' /var/lib/cicada/.env
}
