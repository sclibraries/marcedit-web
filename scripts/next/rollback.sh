#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
. "$SCRIPT_DIR/common.sh"

rollback_location_detail() {
    local backup_path="$1"
    local moved_data="${2:-}"
    local current_target
    local data_detail

    current_target="$(readlink -- "$MARCEDIT_NEXT_ROOT/current" 2>/dev/null || printf 'unavailable')"
    if [[ -e "$MARCEDIT_NEXT_ROOT/data" ]]; then
        data_detail="data path exists at $MARCEDIT_NEXT_ROOT/data"
    else
        data_detail="data path is absent"
    fi

    printf 'current points to %s; %s; backup is at %s' \
        "$current_target" "$data_detail" "$backup_path"
    if [[ -n "$moved_data" ]]; then
        printf '; moved-aside data is at %s' "$moved_data"
    fi
}

rollback_release() {
    local backup_name="$1"
    local backup_path
    local release_sha
    local moved_data

    check_host
    take_lock
    check_backup "$backup_name"
    backup_path="$MARCEDIT_NEXT_ROOT/backups/$backup_name"
    if ! release_sha="$(< "$backup_path/manifest")"; then
        printf 'Rollback failed reading backup manifest; %s\n' \
            "$(rollback_location_detail "$backup_path")" >&2
        return 1
    fi

    if ! stop_service; then
        report_recovery_failure "Rollback failed before restore; $(rollback_location_detail "$backup_path")"
        return 1
    fi
    if ! moved_data="$(restore_data "$backup_name")"; then
        report_recovery_failure "Rollback failed while restoring; $(rollback_location_detail "$backup_path")"
        return 1
    fi

    if ! switch_current "$release_sha"; then
        report_recovery_failure "Rollback failed; $(rollback_location_detail "$backup_path" "$moved_data")"
        return 1
    fi
    if ! start_service; then
        report_recovery_failure "Rollback failed to start release $release_sha; $(rollback_location_detail "$backup_path" "$moved_data")"
        return 1
    fi
    if ! check_health; then
        report_recovery_failure "Rollback health check failed for release $release_sha; $(rollback_location_detail "$backup_path" "$moved_data")"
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
