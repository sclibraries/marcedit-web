#!/bin/bash

HEALTH_URL="http://127.0.0.1:8503/marcedit-next/api/v1/health"

stop_service() {
    sudo -n /bin/systemctl stop marcedit-next.service >/dev/null 2>&1
}

start_service() {
    sudo -n /bin/systemctl start marcedit-next.service >/dev/null 2>&1
}

switch_current() {
    local release_sha="$1"
    local link_path="$MARCEDIT_NEXT_ROOT/current"
    local new_link="$MARCEDIT_NEXT_ROOT/current.new-$release_sha"

    if ! rm -f -- "$new_link" 2>/dev/null; then
        printf 'Unable to remove stale current link %s\n' "$new_link" >&2
        return 1
    fi
    if ! ln -s -T -- "releases/$release_sha" "$new_link" 2>/dev/null; then
        printf 'Unable to create current link for release %s\n' "$release_sha" >&2
        return 1
    fi
    if ! mv -T -- "$new_link" "$link_path" 2>/dev/null; then
        rm -f -- "$new_link" 2>/dev/null || true
        printf 'Unable to switch current to release %s\n' "$release_sha" >&2
        return 1
    fi
}

check_health() {
    local attempt
    local status

    for ((attempt = 1; attempt <= 12; attempt++)); do
        if status="$(curl -q -sS -o /dev/null -w '%{http_code}' --max-time 5 \
            "$HEALTH_URL" 2>/dev/null)" && [[ "$status" == "200" ]]; then
            return 0
        fi
        if [[ "$attempt" -lt 12 ]]; then
            sleep 5
        fi
    done
    printf 'Health check failed for current release\n' >&2
    return 1
}

report_recovery_failure() {
    local detail="$1"

    if stop_service; then
        printf '%s; service is stopped\n' "$detail" >&2
    else
        printf '%s; stop was refused; service may still be running\n' "$detail" >&2
    fi
}
