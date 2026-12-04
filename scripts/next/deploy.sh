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

recover_previous_release() {
    local release_sha="$1"
    local backup_name="$2"
    local backup_path="$MARCEDIT_NEXT_ROOT/backups/$backup_name"
    local moved_data
    local current_target

    if ! stop_service; then
        report_recovery_failure "Recovery failed; current remains on B; data is at $MARCEDIT_NEXT_ROOT/data; backup is at $backup_path"
        return 1
    fi
    if ! moved_data="$(restore_data "$backup_name")"; then
        printf 'Recovery failed; current remains on B at %s/current; service remains stopped; data locations are reported above\n' \
            "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    fi
    if ! switch_current "$release_sha"; then
        current_target="$(readlink -- "$MARCEDIT_NEXT_ROOT/current" 2>/dev/null || printf 'unavailable')"
        report_recovery_failure "Recovery failed; current points to $current_target; restored data is at $MARCEDIT_NEXT_ROOT/data; backup is at $backup_path; moved-aside data is at $moved_data"
        return 1
    fi
    if ! start_service; then
        report_recovery_failure "Recovery failed; current is A; data is at $MARCEDIT_NEXT_ROOT/data; backup is at $backup_path; moved-aside data is at $moved_data"
        return 1
    fi
    if ! check_health; then
        report_recovery_failure "Recovery failed; current is A; data is at $MARCEDIT_NEXT_ROOT/data; backup is at $backup_path; moved-aside data is at $moved_data"
        return 1
    fi
}

restart_previous_release() {
    local release_sha="$1"
    local backup_name="${2:-}"
    local backup_detail="no backup was taken"
    local failure=""

    if ! start_service; then
        failure="Unable to start previous release"
    elif ! check_health; then
        failure="Previous release failed its health check"
    else
        return 0
    fi
    if [[ -n "$backup_name" ]]; then
        backup_detail="backup is at $MARCEDIT_NEXT_ROOT/backups/$backup_name"
    fi
    if stop_service; then
        printf '%s %s; current is A; data for A is at %s/data; %s; service is stopped\n' \
            "$failure" "$release_sha" "$MARCEDIT_NEXT_ROOT" "$backup_detail" >&2
    else
        printf '%s %s; current is A; data for A is at %s/data; %s; stop was refused and service may still be running\n' \
            "$failure" "$release_sha" "$MARCEDIT_NEXT_ROOT" "$backup_detail" >&2
    fi
    return 1
}

fail_first_deploy() {
    local release_sha="$1"
    local failed_time
    local failed_data
    local current_state
    local data_state

    if ! stop_service; then
        printf 'Unable to stop first deployment; current points to releases/%s; data remains at %s/data; stop was refused and service may still be running\n' \
            "$release_sha" "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    fi
    failed_time="$(_next_utc_time)" || {
        printf 'Unable to get failure time; current points to releases/%s; data remains at %s/data; service is stopped\n' \
            "$release_sha" "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    }
    failed_data="$MARCEDIT_NEXT_ROOT/data.failed-$failed_time"
    if [[ -e "$failed_data" || -L "$failed_data" ]]; then
        printf 'Failed data path already exists: %s; current points to releases/%s; data remains at %s/data; service is stopped\n' \
            "$failed_data" "$release_sha" "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    fi

    if ! rm -f -- "$MARCEDIT_NEXT_ROOT/current" 2>/dev/null; then
        if [[ -e "$MARCEDIT_NEXT_ROOT/current" || -L "$MARCEDIT_NEXT_ROOT/current" ]]; then
            current_state="current still points to releases/$release_sha"
        else
            current_state="current is absent"
        fi
        printf 'Unable to remove current; %s; data remains at %s/data; service is stopped\n' \
            "$current_state" "$MARCEDIT_NEXT_ROOT" >&2
        return 1
    fi
    if ! mv -T -- "$MARCEDIT_NEXT_ROOT/data" "$failed_data" 2>/dev/null; then
        if [[ -e "$MARCEDIT_NEXT_ROOT/data" || -L "$MARCEDIT_NEXT_ROOT/data" ]]; then
            data_state="data remains at $MARCEDIT_NEXT_ROOT/data"
        else
            data_state="data is absent"
        fi
        if [[ -e "$failed_data" || -L "$failed_data" ]]; then
            data_state="$data_state; failed data is at $failed_data"
        fi
        printf 'Unable to move first-deploy data; current is absent; %s; service is stopped\n' \
            "$data_state" >&2
        return 1
    fi
    if ! mkdir -m 0700 -- "$MARCEDIT_NEXT_ROOT/data" 2>/dev/null; then
        if [[ -e "$MARCEDIT_NEXT_ROOT/data" || -L "$MARCEDIT_NEXT_ROOT/data" ]]; then
            data_state="data path exists at $MARCEDIT_NEXT_ROOT/data"
        else
            data_state="data path is absent"
        fi
        printf 'Unable to create new data; current is absent; failed data is at %s; %s; service is stopped\n' \
            "$failed_data" "$data_state" >&2
        return 1
    fi
    printf 'First deployment failed; current is absent; service is stopped; failed data is at %s; empty data is at %s/data\n' \
        "$failed_data" "$MARCEDIT_NEXT_ROOT" >&2
    return 1
}

deploy_release() {
    local archive_path="$1"
    local release_b
    local current_target
    local release_a
    local backup_name=""
    local backup_root="$MARCEDIT_NEXT_ROOT/backups"
    local release_b_failed=0

    check_host
    take_lock
    install_release "$archive_path"
    printf 'Release installed: %s\n' "$archive_path"

    release_b="$(_next_release_sha_from_archive "$archive_path")" || return 1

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
            restart_previous_release "$release_a" "$backup_name" || true
            return 1
        fi
        if ! start_service; then
            printf 'Unable to start new release %s\n' "$release_b" >&2
            release_b_failed=1
        elif ! check_health; then
            release_b_failed=1
        fi
        if [[ "$release_b_failed" -eq 1 ]]; then
            recover_previous_release "$release_a" "$backup_name" || true
            return 1
        fi
        return 0
    fi

    if ! switch_current "$release_b"; then
        return 1
    fi
    if ! start_service; then
        printf 'Unable to start first deployment release %s\n' "$release_b" >&2
        fail_first_deploy "$release_b" || true
        return 1
    fi
    if ! check_health; then
        fail_first_deploy "$release_b" || true
        return 1
    fi
    return 0
}

if [[ "$#" -ne 1 ]]; then
    printf 'Usage: %s <archive>\n' "$0" >&2
    exit 2
fi

deploy_release "$1"
