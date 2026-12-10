#!/bin/bash

set -u
set -o pipefail

ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || {
    printf 'FAIL: locate worktree root\n' >&2
    exit 1
}
cd "$ROOT" || {
    printf 'FAIL: enter worktree root\n' >&2
    exit 1
}

TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/marcedit-next-local.XXXXXX") || {
    printf 'FAIL: create temporary directory\n' >&2
    exit 1
}
PROJECT_NAME="marcedit-next-check-$$"
SOURCE_DIR="$TMP_DIR/source"
PORT=
AUDIT_EXPECTED=

compose() {
    docker compose --env-file /dev/null -f "$SOURCE_DIR/docker-compose.next.yml" \
        -p "$PROJECT_NAME" "$@"
}

cleanup() {
    local status="$1"
    trap - EXIT INT TERM
    compose down -v --remove-orphans >/dev/null 2>&1 || true
    rm -rf "$TMP_DIR"
    exit "$status"
}
trap 'cleanup $?' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

check() {
    local label="$1"
    shift
    if "$@"; then
        printf 'PASS: %s\n' "$label"
    else
        printf 'FAIL: %s\n' "$label" >&2
        return 1
    fi
}

docker_available() { docker info >/dev/null 2>&1; }

archive_source() {
    mkdir "$SOURCE_DIR" || return 1
    git archive HEAD | tar -x -C "$SOURCE_DIR" || return 1
    [ -f "$SOURCE_DIR/docker-compose.next.yml" ] &&
        [ -f "$SOURCE_DIR/scripts/next/local-stack.sh" ] &&
        [ -f "$SOURCE_DIR/scripts/next/local-httpd.conf" ] &&
        [ -f "$SOURCE_DIR/tests/fixtures/next-apache/httpd-test.conf" ]
}

choose_port() {
    PORT=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()') || return 1
    case "$PORT" in ''|*[!0-9]*) return 1 ;; esac
}

start_stack() {
    COMPOSE_PROJECT_NAME="$PROJECT_NAME" MARCEDIT_NEXT_LOCAL_PORT="$PORT" \
        bash "$SOURCE_DIR/scripts/next/local-stack.sh" up
}

http_acceptance_check() {
    compose exec -T api python - <<'PY'
import base64
import http.client
import json
import ssl

context = ssl._create_unverified_context()


def get(path, email):
    connection = http.client.HTTPSConnection(
        "127.0.0.1", 8443, context=context, timeout=5
    )
    token = base64.b64encode((email + ":local-password").encode("ascii")).decode("ascii")
    connection.request("GET", path, headers={"Authorization": "Basic " + token})
    response = connection.getresponse()
    body = response.read()
    status = response.status
    connection.close()
    return status, body


status, body = get("/marcedit-next/", "admin@example.invalid")
if status != 200 or b"<title>Smith Metadata Studio</title>" not in body or b'id="root"' not in body:
    raise AssertionError("admin frontend request did not return the built index.html")

status, body = get("/marcedit-next/api/v1/me", "admin@example.invalid")
admin = json.loads(body.decode("utf-8")) if status == 200 else {}
if admin.get("email") != "admin@example.invalid" or admin.get("role") != "admin":
    raise AssertionError("admin /me response was not an administrator: {!r}".format(admin))

status, body = get("/marcedit-next/api/v1/me", "cataloger@example.invalid")
cataloger = json.loads(body.decode("utf-8")) if status == 200 else {}
if cataloger.get("email") != "cataloger@example.invalid" or cataloger.get("role") == "admin":
    raise AssertionError("cataloger /me response had the wrong identity or role: {!r}".format(cataloger))
PY
}

port_and_identity_boundary_check() {
    local api_container published api_port
    api_container=$(compose ps -q api) || return 1
    [ -n "$api_container" ] || return 1
    published=$(docker port "$api_container" 8443) || return 1
    [ "$published" = "127.0.0.1:$PORT" ] || {
        printf 'Unexpected HTTPS port binding: %s\n' "$published" >&2
        return 1
    }
    for port in 8080 8503; do
        api_port=$(docker port "$api_container" "$port" 2>/dev/null) || api_port=
        [ -z "$api_port" ] || {
            printf 'API port %s is published on the host: %s\n' "$port" "$api_port" >&2
            return 1
        }
    done
    compose exec -T api python -c '
import http.client
c = http.client.HTTPConnection("127.0.0.1", 8503, timeout=3)
c.putrequest("GET", "/marcedit-next/api/v1/me")
c.putheader("X-MarcEdit-User", "admin@example.invalid")
c.putheader("X-MarcEdit-Proxy-Attestation", "forged")
c.endheaders()
r = c.getresponse()
r.read()
c.close()
raise SystemExit(0 if r.status == 401 else 1)
' || return 1
    python3 <<'PY'
import socket

for port in (8080, 8503):
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", port))
    except OSError as error:
        raise AssertionError("host port {} is already bound: {}".format(port, error))
    finally:
        sock.close()
PY
}

audit_count() {
    compose exec -T api python -c 'import sqlite3; c = sqlite3.connect("/var/lib/marcedit-next/marcedit.db"); print(c.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]); c.close()'
}

record_direct_anonymous_audit() {
    local before after
    before=$(audit_count) || return 1
    compose exec -T api python -c '
import http.client
c = http.client.HTTPConnection("127.0.0.1", 8503, timeout=3)
c.request("GET", "/marcedit-next/api/v1/me")
r = c.getresponse()
r.read()
c.close()
raise SystemExit(0 if r.status == 401 else 1)
' || return 1
    after=$(audit_count) || return 1
    case "$before:$after" in *[!0-9:]*) return 1 ;; esac
    [ "$after" -eq "$((before + 1))" ] || return 1
    AUDIT_EXPECTED="$after"
}

restart_keeps_audit_row() {
    COMPOSE_PROJECT_NAME="$PROJECT_NAME" MARCEDIT_NEXT_LOCAL_PORT="$PORT" \
        bash "$SOURCE_DIR/scripts/next/local-stack.sh" down || return 1
    COMPOSE_PROJECT_NAME="$PROJECT_NAME" MARCEDIT_NEXT_LOCAL_PORT="$PORT" \
        bash "$SOURCE_DIR/scripts/next/local-stack.sh" up || return 1
    local after
    after=$(audit_count) || return 1
    [ "$after" = "$AUDIT_EXPECTED" ]
}

check 'Docker host is available' docker_available || exit 1
check 'committed source is archived from HEAD' archive_source || exit 1
check 'a free loopback port is selected' choose_port || exit 1
check 'local stack starts through Apache' start_stack || exit 1
check 'built frontend and both synthetic identities work' http_acceptance_check || exit 1
check 'API is private and Apache is the only trusted identity source' port_and_identity_boundary_check || exit 1
check 'direct anonymous API request adds one audit row' record_direct_anonymous_audit || exit 1
check 'audit row survives down and up' restart_keeps_audit_row || exit 1
