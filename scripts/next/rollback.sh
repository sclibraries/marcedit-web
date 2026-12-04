#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
. "$SCRIPT_DIR/common.sh"

rollback_release() {
    local backup_name="$1"
    local backup_path
    local release_sha
    local moved_data
    local current_target
    local moved_data_detail

    check_host
    take_lock
    check_backup "$backup_name"
    backup_path="$MARCEDIT_NEXT_ROOT/backups/$backup_name"
    release_sha="$(< "$backup_path/manifest")"

    if ! stop_service; then
        report_recovery_failure "Rollback failed before restore; current is unchanged; data remains at $MARCEDIT_NEXT_ROOT/data; backup is at $backup_path"
        return 1
    fi
    if ! moved_data="$(restore_data "$backup_name")"; then
        report_recovery_failure "Rollback failed while restoring; backup is at $backup_path"
        return 1
    fi
    if [[ -n "$moved_data" ]]; then
        moved_data_detail="moved-aside data is at $moved_data"
    else
        moved_data_detail="there was no existing data to move aside"
    fi

    if ! switch_current "$release_sha"; then
        current_target="$(readlink -- "$MARCEDIT_NEXT_ROOT/current" 2>/dev/null || printf 'unavailable')"
        report_recovery_failure "Rollback failed; current points to $current_target; restored data is at $MARCEDIT_NEXT_ROOT/data; backup is at $backup_path; $moved_data_detail"
        return 1
    fi
    if ! start_service; then
        report_recovery_failure "Rollback failed to start release $release_sha; current is releases/$release_sha; data is at $MARCEDIT_NEXT_ROOT/data; backup is at $backup_path; $moved_data_detail"
        return 1
    fi
    if ! check_health; then
        report_recovery_failure "Rollback health check failed for release $release_sha; current is releases/$release_sha; data is at $MARCEDIT_NEXT_ROOT/data; backup is at $backup_path; $moved_data_detail"
        return 1
    fi

    printf 'Rollback complete: current is %s; data was restored from backup %s. The newer release cannot be deployed again; use a new SHA to roll forward.\n' \
        "$release_sha" "$backup_path"
}

if [[ "$#" -ne 1 ]]; then
    printf 'Usage: %s <backup-name>\n' "$0" >&2
    exit 2
fi

rollback_release "$1"
