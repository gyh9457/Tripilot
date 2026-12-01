#!/bin/sh
set -eu

config=/run/tripilot-nginx.conf
active=/var/lib/tripilot-proxy/active
directory=/etc/tripilot/nginx
lineage=/etc/letsencrypt/live/${SITE_ADDRESS}

render() {
    case "$SITE_ADDRESS" in
        ''|*[!a-zA-Z0-9.-]*) echo "SITE_ADDRESS must be a DNS hostname" >&2; return 1 ;;
    esac
    case "$HTTPS_PORT" in
        ''|*[!0-9]*) echo "HTTPS_PORT must be numeric" >&2; return 1 ;;
    esac

    TRUSTED_PEER_CONFIG=
    if [ -n "${PROXY_TRUSTED_PEER:-}" ]; then
        case "$PROXY_TRUSTED_PEER" in
            *[!0123456789.]*) echo "PROXY_TRUSTED_PEER must be a single IPv4 address" >&2; return 1 ;;
        esac
        if ! printf '%s\n' "$PROXY_TRUSTED_PEER" | grep -Eq '^([0-9]{1,3}\.){3}[0-9]{1,3}$'; then
            echo "PROXY_TRUSTED_PEER must be a single IPv4 address" >&2
            return 1
        fi
        TRUSTED_PEER_CONFIG="set_real_ip_from $PROXY_TRUSTED_PEER/32; real_ip_header X-Forwarded-For;"
    fi
    export TRUSTED_PEER_CONFIG

    TLS_SERVER=
    OBSERVABILITY_ROUTES=
    case "${OBSERVABILITY_PUBLIC_ENABLED:-false}" in
        true) OBSERVABILITY_ROUTES=$(cat "$directory/observability.conf");;
        false) ;;
        *) echo 'OBSERVABILITY_PUBLIC_ENABLED must be true or false' >&2; return 1 ;;
    esac
    export OBSERVABILITY_ROUTES
    HTTP_FALLBACK='return 503;'
    TLS_STATUS=503
    if [ -s "$lineage/fullchain.pem" ] && [ -s "$lineage/privkey.pem" ]; then
        TLS_STATUS=200
        TLS_SERVER=$(envsubst '${SITE_ADDRESS} ${TRUSTED_PEER_CONFIG} ${OBSERVABILITY_ROUTES}' < "$directory/tls.conf")
        origin=https://${SITE_ADDRESS}
        if [ "$HTTPS_PORT" != 443 ]; then
            origin=$origin:$HTTPS_PORT
        fi
        HTTP_FALLBACK="return 308 $origin\$request_uri;"
    fi
    export TLS_SERVER HTTP_FALLBACK TLS_STATUS

    candidate=$(mktemp /run/tripilot-nginx.XXXXXX)
    trap 'rm -f "$candidate"' EXIT
    envsubst '${SITE_ADDRESS} ${TLS_SERVER} ${HTTP_FALLBACK} ${TLS_STATUS}' < "$directory/nginx.conf" > "$candidate"
    nginx -t -c "$candidate"
    mv -f "$candidate" "$config"
}

case "${1:-}" in
    start)
        render
        exec nginx -c "$config" -g 'daemon off;'
        ;;
    reload)
        # A missing mount must never renew a running TLS listener into HTTP-only mode.
        [ -s "$lineage/fullchain.pem" ] && [ -s "$lineage/privkey.pem" ] || exit 1
        render
        nginx -c "$config" -s reload
        ;;
    maintenance)
        rm -f "$active"
        ;;
    require-tls)
        # Verify that the running config includes TLS and maintenance is active.
        wget -q -T 5 -O /dev/null http://127.0.0.1:8081/maintenance-with-tls
        ;;
    active)
        touch "$active"
        ;;
    *)
        echo "Usage: control.sh start|reload|maintenance|require-tls|active" >&2
        exit 2
        ;;
esac
