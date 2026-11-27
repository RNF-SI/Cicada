#!/bin/sh
# Proxys dont l'Apache du conteneur croit l'en-tête X-Forwarded-For (cf.
# httpd.conf) : le sous-réseau Docker du conteneur — le proxy d'entrée de
# l'hôte y arrive par le pont Docker, Traefik y est branché — plus les
# adresses de FRONTEND_PROXYS_CONFIANCE (reverse proxy d'une autre machine qui
# joint le port directement). Un client qui joint le port publié directement
# garde son adresse (NAT de Docker) et n'en fait pas partie.
#
# Le sous-réseau dépend de ce que Docker attribue (172.x, 192.168.x, ou la
# plage de default-address-pools) : il se lit au démarrage, pas dans l'image.
set -e
plages="$(ip -o -4 addr show scope global 2>/dev/null | awk '{print $4}')"
for p in $(echo "${FRONTEND_PROXYS_CONFIANCE:-}" | tr ',' ' '); do
    case "$p" in
        *[!0-9a-fA-F.:/]*) echo "FRONTEND_PROXYS_CONFIANCE : « $p » ignoré (adresse ou plage CIDR attendue)" >&2 ;;
        *) plages="$plages $p" ;;
    esac
done
expr=""
for p in $plages; do
    expr="${expr:+$expr || }-R '$p'"
done
if [ -n "$expr" ]; then
    {
        echo "Define CICADA_XFF_CONFIANCE"
        echo "RequestHeader unset X-Forwarded-For \"expr=! ($expr)\""
    } > /usr/local/apache2/conf/reseau-docker.conf
fi
exec "$@"
