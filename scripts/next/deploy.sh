#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
. "$SCRIPT_DIR/common.sh"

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

    if ! ln -s -- "releases/$release_sha" "$new_link" 2>/dev/null; then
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

    for ((attempt = 1; attempt <= 10; attempt++)); do
        if curl -fsS --max-time 5 "$HEALTH_URL" >/dev/null 2>&1; then
            return 0
        fi
        if [[ "$attempt" -lt 10 ]]; then
            sleep 1
        fi
    done
    printf 'Health check failed for current release\n' >&2
    return 1
}

_next_moved_aside_data() {
    local path
    local moved_data=""

    for path in "$MARCEDIT_NEXT_ROOT"/data.before-*; do
        if [[ -e "$path" || -L "$path" ]]; then
            moved_data="$path"
        fi
    done
    printf '%s' "$moved_data"
}

recover_previous_release() {
    local release_sha="$1"
    local backup_name="$2"
    local backup_path="$MARCEDIT_NEXT_ROOT/backups/$backup_name"
    local moved_data=""
    local failed=0

    if ! stop_service; then
        failed=1
    elif ! switch_current "$release_sha"; then
        failed=1
    elif ! restore_data "$backup_name"; then
        failed=1
    else
        moved_data="$(_next_moved_aside_data)"
        if ! start_service || ! check_health; then
            failed=1
        fi
    fi

    if [[ "$failed" -eq 1 ]]; then
        stop_service || true
        if [[ -z "$moved_data" ]]; then
            moved_data="not moved aside; current data is at $MARCEDIT_NEXT_ROOT/data"
        fi
        printf 'Recovery failed; service is stopped; backup is at %s; moved-aside data is %s\n' \
            "$backup_path" "$moved_data" >&2
        return 1
    fi
    return 0
}

restart_previous_release() {
    local release_sha="$1"

    if ! start_service; then
        stop_service || true
        printf 'Unable to restart previous release %s; current data is at %s/data\n' \
            "$release_sha" "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    fi
}

fail_first_deploy() {
    local failed_time
    local failed_data

    if ! stop_service; then
        printf 'Unable to stop first deployment; current data remains at %s/data\n' \
            "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    fi
    failed_time="$(_next_utc_time)" || {
        printf 'Unable to get failure time; deployment data remains at %s/data\n' \
            "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    }
    failed_data="$MARCEDIT_NEXT_ROOT/data.failed-$failed_time"
    if [[ -e "$failed_data" || -L "$failed_data" ]]; then
        printf 'Failed data path already exists: %s; current data remains at %s/data\n' \
            "$failed_data" "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    fi
    if ! rm -f -- "$MARCEDIT_NEXT_ROOT/current" 2>/dev/null \
        || ! mv -T -- "$MARCEDIT_NEXT_ROOT/data" "$failed_data" 2>/dev/null \
        || ! mkdir -m 0700 -- "$MARCEDIT_NEXT_ROOT/data" 2>/dev/null; then
        printf 'First deployment recovery failed; service is stopped; data may be at %s/data or %s\n' \
            "$MARCEDIT_NEXT_ROOT" "$failed_data" >&2
        return 1
    fi
    printf 'First deployment failed; service is stopped; failed data is at %s; empty data is at %s/data\n' \
        "$failed_data" "$MARCEDIT_NEXT_ROOT" >&2
    return 1
}

deploy_release() {
    local archive_path="$1"
    local archive_name
    local release_b
    local current_target
    local release_a
    local backup_name
    local backup_root="$MARCEDIT_NEXT_ROOT/backups"

    check_host
    take_lock
    install_release "$archive_path"
    printf 'Release installed: %s\n' "$archive_path"

    archive_name="$(basename -- "$archive_path")"
    if [[ ! "$archive_name" =~ ^marcedit-next-([0-9a-f]{40})\.tar\.gz$ ]]; then
        printf 'Invalid release archive name after install: %s\n' "$archive_name" >&2
        return 1
    fi
    release_b="${BASH_REMATCH[1]}"

    if [[ -L "$MARCEDIT_NEXT_ROOT/current" ]]; then
        current_target="$(readlink -- "$MARCEDIT_NEXT_ROOT/current")" || {
            printf 'Unable to read current release link\n' >&2
            return 1
        }
        release_a="${current_target##*/}"
        if ! stop_service; then
            printf 'Unable to stop service; another deploy needs a new SHA\n' >&2
            return 1
        fi
        if [[ ! -d "$backup_root" ]]; then
            if ! mkdir -m 0700 -- "$backup_root" 2>/dev/null; then
                printf 'Unable to create backups directory %s\n' "$backup_root" >&2
                restart_previous_release "$release_a" || true
                return 1
            fi
        fi
        if ! backup_name="$(backup_data "$release_a")"; then
            restart_previous_release "$release_a" || true
            return 1
        fi
        if ! switch_current "$release_b"; then
            restart_previous_release "$release_a" || true
            return 1
        fi
        if ! start_service; then
            printf 'Unable to start new release %s\n' "$release_b" >&2
            recover_previous_release "$release_a" "$backup_name" || true
            return 1
        fi
        if ! check_health; then
            recover_previous_release "$release_a" "$backup_name" || true
            return 1
        fi
        return 0
    fi

    if ! switch_current "$release_b"; then
        return 1
    fi
    if ! start_service || ! check_health; then
        fail_first_deploy
        return 1
    fi
}

if [[ "$#" -ne 1 ]]; then
    printf 'Usage: %s <archive>\n' "$0" >&2
    exit 2
fi

deploy_release "$1"
