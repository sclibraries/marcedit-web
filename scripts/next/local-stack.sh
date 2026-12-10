#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
LOCAL_DIR="$ROOT/.local/next"
PROJECT_NAME="${COMPOSE_PROJECT_NAME:-marcedit-next-local}"
PORT="${MARCEDIT_NEXT_LOCAL_PORT:-8443}"
API_ENV="$LOCAL_DIR/api.env"

cd "$ROOT"
source "$SCRIPT_DIR/local-apache.sh"

export COMPOSE_PROJECT_NAME="$PROJECT_NAME"
export MARCEDIT_NEXT_LOCAL_PORT="$PORT"

compose() {
    docker compose --env-file /dev/null -f docker-compose.next.yml -p "$PROJECT_NAME" "$@"
}

prepare_local_files() {
    local secret
    umask 077
    mkdir -p "$LOCAL_DIR"
    chmod 700 "$LOCAL_DIR"

    secret="$(openssl rand -hex 32)"
    [ "${#secret}" -eq 64 ] || return 1
    case "$secret" in
        ''|*[!0123456789abcdef]*) return 1 ;;
    esac

    printf 'MARCEDIT_WEB_PROXY_SECRET=%s\n' "$secret" > "$API_ENV"
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
        -subj /CN=localhost \
        -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
        -keyout "$LOCAL_DIR/local-key.pem" \
        -out "$LOCAL_DIR/local-cert.pem" >/dev/null 2>&1
    fill_next_attestation \
        "$ROOT/deploy/next/marcedit-next-attestation.conf.example" \
        "$LOCAL_DIR/marcedit-next-attestation.conf" "$secret"
    make_next_basic_auth_snippet \
        "$ROOT/deploy/next/marcedit-next.conf.snippet" \
        "$LOCAL_DIR/httpd-test-snippet.conf"

    touch "$LOCAL_DIR/cataloger.htpasswd"
    docker run --rm \
        --volume "$LOCAL_DIR/cataloger.htpasswd:/tmp/cataloger.htpasswd" \
        httpd:2.4 htpasswd -bc /tmp/cataloger.htpasswd \
        admin@example.invalid local-password >/dev/null
    docker run --rm \
        --volume "$LOCAL_DIR/cataloger.htpasswd:/tmp/cataloger.htpasswd" \
        httpd:2.4 htpasswd -b /tmp/cataloger.htpasswd \
        cataloger@example.invalid local-password \
        >/dev/null
    chmod 600 "$API_ENV" "$LOCAL_DIR/local-key.pem" \
        "$LOCAL_DIR/marcedit-next-attestation.conf" \
        "$LOCAL_DIR/httpd-test-snippet.conf"
    chmod 644 "$LOCAL_DIR/cataloger.htpasswd"
    chmod 644 "$LOCAL_DIR/local-cert.pem"
}

wait_for_health() {
    local attempt=1
    while [ "$attempt" -le 60 ]; do
        if curl --fail --silent --show-error --user 'admin@example.invalid:local-password' \
            --insecure "https://localhost:$PORT/marcedit-next/api/v1/health" >/dev/null 2>&1; then
            return 0
        fi
        sleep 2
        attempt=$((attempt + 1))
    done
    printf 'Local API did not become healthy through Apache.\n' >&2
    return 1
}

up() {
    prepare_local_files
    compose up -d
    wait_for_health
    printf 'Local API: https://localhost:%s/marcedit-next/\n' "$PORT"
    printf 'Sign in with admin@example.invalid or cataloger@example.invalid (password: local-password).\n'
}

down() {
    mkdir -p "$LOCAL_DIR"
    if [ ! -f "$API_ENV" ]; then
        (umask 077 && : > "$API_ENV")
    fi
    compose down
}

case "${1:-}" in
    up) up ;;
    down) down ;;
    *)
        printf 'Usage: %s up|down\n' "${0##*/}" >&2
        exit 2
        ;;
esac
