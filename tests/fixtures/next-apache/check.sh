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

TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/marcedit-next-apache.XXXXXX") || {
    printf 'FAIL: create temporary directory\n' >&2
    exit 1
}
RUN_ID=$(basename "$TMP_DIR")-$$
APP_NAME="marcedit-next-app-$RUN_ID"
HTTPD_NAME="marcedit-next-httpd-$RUN_ID"
HTPASSWD_NAME="marcedit-next-htpasswd-$RUN_ID"
CONFIGTEST_NAME="marcedit-next-configtest-$RUN_ID"
RUN_SECRET=
AUDIT_BEFORE=
AUDIT_AFTER=

cleanup() {
    local status="$1"
    trap - EXIT INT TERM
    if [ "$status" -ne 0 ]; then
        printf 'Container logs after failure:\n' >&2
        if docker inspect "$HTTPD_NAME" >/dev/null 2>&1; then
            docker logs "$HTTPD_NAME" >&2 || true
        fi
        if docker inspect "$APP_NAME" >/dev/null 2>&1; then
            docker logs "$APP_NAME" >&2 || true
        fi
    fi
    docker rm -f "$HTTPD_NAME" "$APP_NAME" >/dev/null 2>&1 || true
    docker rm -f "$HTPASSWD_NAME" "$CONFIGTEST_NAME" >/dev/null 2>&1 || true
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
    mkdir "$TMP_DIR/source" || return 1
    git archive HEAD | tar -x -C "$TMP_DIR/source" || return 1
    [ -f "$TMP_DIR/source/requirements-api.txt" ] && [ -f "$TMP_DIR/source/deploy/next/marcedit-next.conf.snippet" ] &&
        [ -f "$TMP_DIR/source/deploy/next/marcedit-next-attestation.conf.example" ] && [ -f "$TMP_DIR/source/tests/fixtures/next-apache/httpd-test.conf" ]
}

make_run_secret() {
    RUN_SECRET=$(openssl rand -hex 32) || return 1
    [ "${#RUN_SECRET}" -eq 64 ] || return 1
    case "$RUN_SECRET" in
        ''|*[!0123456789abcdef]*) return 1 ;;
    esac
}

start_api() {
    docker run -d \
        --name "$APP_NAME" \
        --volume "$TMP_DIR/source:/app:ro" \
        --workdir /app \
        --env MARCEDIT_WEB_PROD=1 \
        --env "MARCEDIT_WEB_PROXY_SECRET=$RUN_SECRET" \
        --env MARCEDIT_WEB_PUBLIC_URL=https://libtools2.example.invalid/marcedit-next/ \
        --env MARCEDIT_WEB_DATA_ROOT=/tmp/marcedit-next-data \
        --env MARCEDIT_WEB_DB_PATH=/tmp/marcedit-next-data/marcedit.db \
        --env MARCEDIT_WEB_PORT=8503 \
        python:3.9-slim \
        sh -c 'python -m pip install --disable-pip-version-check --no-cache-dir -r requirements-api.txt && mkdir -p "$MARCEDIT_WEB_DATA_ROOT" && exec python -m marcedit_web.api' \
        >/dev/null || return 1
}

wait_for_api() {
    local attempt=1
    while [ "$attempt" -le 60 ]; do
        if docker exec "$APP_NAME" python -c 'import http.client; c = http.client.HTTPConnection("127.0.0.1", 8503, timeout=2); c.request("GET", "/marcedit-next/api/v1/health"); r = c.getresponse(); r.read(); c.close(); raise SystemExit(0 if r.status == 200 else 1)' >/dev/null 2>&1; then
            return 0
        fi
        sleep 2 || return 1
        attempt=$((attempt + 1))
    done
    return 1
}

prepare_httpd_files() {
    awk -v secret="$RUN_SECRET" '
        {
            replaced = gsub(/REPLACE_WITH_SECRET/, secret)
            total += replaced
            print
        }
        END {
            if (total != 1) {
                exit 1
            }
        }
    ' "$TMP_DIR/source/deploy/next/marcedit-next-attestation.conf.example" \
        > "$TMP_DIR/marcedit-next-attestation.conf" || return 1

    awk '
        $0 == "    AuthType shibboleth" {
            auth_type += 1
            print "    AuthType Basic"
            print "    AuthName \"MARCEDIT next test\""
            print "    AuthUserFile /tmp/cataloger.htpasswd"
            next
        }
        $0 == "    ShibRequestSetting requireSession 1" {
            shib_setting += 1
            next
        }
        $0 == "    Require shib-session" {
            shib_require += 1
            print "    Require valid-user"
            next
        }
        { print }
        END {
            if (auth_type != 1 || shib_setting != 1 || shib_require != 1) {
                exit 1
            }
        }
    ' "$TMP_DIR/source/deploy/next/marcedit-next.conf.snippet" \
        > "$TMP_DIR/marcedit-next-test-snippet.conf" || return 1

    cp "$TMP_DIR/source/tests/fixtures/next-apache/httpd-test.conf" \
        "$TMP_DIR/httpd-test.conf" || return 1
    touch "$TMP_DIR/cataloger.htpasswd" || return 1
    docker run --rm --name "$HTPASSWD_NAME" \
        --volume "$TMP_DIR/cataloger.htpasswd:/tmp/cataloger.htpasswd" \
        httpd:2.4 htpasswd -bc /tmp/cataloger.htpasswd \
        cataloger@example.invalid test-password >/dev/null || return 1
}

httpd_configtest() {
    docker run --rm --name "$CONFIGTEST_NAME" \
        --network "container:$APP_NAME" \
        --volume "$TMP_DIR/httpd-test.conf:/tmp/httpd-test.conf:ro" \
        --volume "$TMP_DIR/marcedit-next-test-snippet.conf:/tmp/marcedit-next-test-snippet.conf:ro" \
        --volume "$TMP_DIR/marcedit-next-attestation.conf:/etc/httpd/marcedit-next-attestation.conf:ro" \
        --volume "$TMP_DIR/cataloger.htpasswd:/tmp/cataloger.htpasswd:ro" \
        httpd:2.4 apachectl configtest -f /tmp/httpd-test.conf
}

start_httpd() {
    docker run -d \
        --name "$HTTPD_NAME" \
        --network "container:$APP_NAME" \
        --volume "$TMP_DIR/httpd-test.conf:/tmp/httpd-test.conf:ro" \
        --volume "$TMP_DIR/marcedit-next-test-snippet.conf:/tmp/marcedit-next-test-snippet.conf:ro" \
        --volume "$TMP_DIR/marcedit-next-attestation.conf:/etc/httpd/marcedit-next-attestation.conf:ro" \
        --volume "$TMP_DIR/cataloger.htpasswd:/tmp/cataloger.htpasswd:ro" \
        httpd:2.4 httpd-foreground -f /tmp/httpd-test.conf >/dev/null || return 1
}

wait_for_httpd() {
    local attempt=1
    while [ "$attempt" -le 30 ]; do
        if docker exec "$APP_NAME" python -c 'import socket; s = socket.create_connection(("127.0.0.1", 8080), timeout=2); s.close()' >/dev/null 2>&1; then
            return 0
        fi
        sleep 1 || return 1
        attempt=$((attempt + 1))
    done
    return 1
}

app_http_check() {
    local mode="$1"
    docker exec -i "$APP_NAME" python - "$mode" <<'PY'
import base64
import http.client
import json
import sys

email = "cataloger@example.invalid"
password = "test-password"
me = "/marcedit-next/api/v1/me"
cases = {
    "me-plain": (me, True, []),
    "me-forged": (me, True, [("X-MarcEdit-User", "forged@example.invalid")]),
    "me-duplicate": (me, True, [("X-MarcEdit-User", "first@example.invalid"), ("X-MarcEdit-User", "second@example.invalid")]),
    "me-underscore": (me, True, [("X_MarcEdit_User", "forged@example.invalid")]),
    "me-forged-attestation": (me, True, [("X-MarcEdit-User", "forged@example.invalid"), ("X-MarcEdit-Proxy-Attestation", "forged")]),
    "anonymous-api": ("/marcedit-next/api/v1/admin/access", False, []),
    "anonymous-root": ("/marcedit-next/", False, []),
}
path, authenticated, headers = cases[sys.argv[1]]
connection = http.client.HTTPConnection("127.0.0.1", 8080, timeout=5)
connection.putrequest("GET", path)
if authenticated:
    credentials = base64.b64encode((email + ":" + password).encode("ascii")).decode("ascii")
    connection.putheader("Authorization", "Basic " + credentials)
for name, value in headers:
    connection.putheader(name, value)
connection.endheaders()
response = connection.getresponse()
status = response.status
challenge = response.getheader("WWW-Authenticate", "")
body = response.read()
connection.close()

if sys.argv[1].startswith("me-"):
    if status != 200:
        raise AssertionError("/me returned {}: {}".format(status, body[:200].decode("utf-8", "replace")))
    payload = json.loads(body.decode("utf-8"))
    if payload.get("email") != email:
        raise AssertionError("/me returned unexpected identity: {!r}".format(payload.get("email")))
else:
    if status != 401:
        raise AssertionError("anonymous request returned {}".format(status))
    if not challenge.lower().startswith("basic"):
        raise AssertionError("401 lacked a Basic challenge: {!r}".format(challenge))
PY
}

audit_count() { docker exec "$APP_NAME" python -c 'import sqlite3; c = sqlite3.connect("/tmp/marcedit-next-data/marcedit.db"); print(c.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]); c.close()'; }

capture_audit_baseline() {
    AUDIT_BEFORE=$(audit_count) || return 1
    case "$AUDIT_BEFORE" in ''|*[!0-9]*) return 1 ;; esac
}

assert_no_apache_audit_rows() {
    AUDIT_AFTER=$(audit_count) || return 1
    case "$AUDIT_AFTER" in ''|*[!0-9]*) return 1 ;; esac
    if [ "$AUDIT_AFTER" != "$AUDIT_BEFORE" ]; then
        printf 'Audit rows changed across anonymous Apache requests (%s to %s).\n' \
            "$AUDIT_BEFORE" "$AUDIT_AFTER" >&2
        return 1
    fi
}

direct_anonymous_audit_check() {
    docker exec -i "$APP_NAME" python - <<'PY'
import http.client
import sqlite3
database = "/tmp/marcedit-next-data/marcedit.db"
def audit_count():
    connection = sqlite3.connect(database)
    try:
        return connection.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
    finally:
        connection.close()

before = audit_count()
connection = http.client.HTTPConnection("127.0.0.1", 8503, timeout=5)
connection.request("GET", "/marcedit-next/api/v1/admin/access")
response = connection.getresponse()
status = response.status
response.read()
connection.close()
after = audit_count()
if status != 401:
    raise AssertionError("direct anonymous API request returned {}".format(status))
if after != before + 1:
    raise AssertionError("audit row count changed from {} to {}, expected one new row".format(before, after))
PY
}

check 'Docker host is available' docker_available || exit 1
check 'committed source is archived from HEAD' archive_source || exit 1
check 'API proxy secret is generated for this run' make_run_secret || exit 1
check 'API container starts from archived source' start_api || exit 1
check 'API health endpoint becomes ready on loopback' wait_for_api || exit 1
check 'Basic auth fixture and attestation are prepared' prepare_httpd_files || exit 1
check 'apachectl configtest accepts the shipped snippet and attestation' httpd_configtest || exit 1
check 'Apache starts in the API container network namespace' start_httpd || exit 1
check 'Apache listener becomes ready on port 8080' wait_for_httpd || exit 1
check 'signed-in /me returns the authenticated identity' app_http_check me-plain || exit 1
check 'a forged X-MarcEdit-User cannot replace the identity' app_http_check me-forged || exit 1
check 'duplicate X-MarcEdit-User headers cannot replace the identity' app_http_check me-duplicate || exit 1
check 'X_MarcEdit_User cannot replace the identity' app_http_check me-underscore || exit 1
check 'forged user and attestation headers cannot replace the identity' app_http_check me-forged-attestation || exit 1
check 'audit row baseline can be read from SQLite' capture_audit_baseline || exit 1
check 'anonymous admin API request gets a Basic 401 challenge' app_http_check anonymous-api || exit 1
check 'anonymous frontend request gets a Basic 401 challenge' app_http_check anonymous-root || exit 1
check 'anonymous Apache requests add no audit rows' assert_no_apache_audit_rows || exit 1
check 'direct anonymous API request gets 401 and adds exactly one audit row' direct_anonymous_audit_check || exit 1
