#!/bin/bash

_next_release_is_installed() {
    local release_sha="${1:-}"
    local release_dir="$MARCEDIT_NEXT_ROOT/releases/$release_sha"

    [[ "$release_sha" =~ ^[0-9a-f]{40}$ && -d "$release_dir" && ! -L "$release_dir" ]]
}

_next_utc_time() {
    date -u +%Y%m%dT%H%M%SZ 2>/dev/null
}

backup_data() {
    local release_sha="${1:-}"
    local data_dir="$MARCEDIT_NEXT_ROOT/data"
    local backup_name
    local backup_dir

    if ! _next_release_is_installed "$release_sha"; then
        printf 'Release for backup is invalid or not installed\n' >&2
        return 1
    fi
    if [[ ! -d "$data_dir" || -L "$data_dir" ]]; then
        printf 'Data path is not a real directory: %s\n' "$data_dir" >&2
        return 1
    fi
    backup_name="$(_next_utc_time)" || {
        printf 'Unable to get backup time\n' >&2
        return 1
    }
    backup_dir="$MARCEDIT_NEXT_ROOT/backups/$backup_name"
    if [[ -e "$backup_dir" || -L "$backup_dir" ]]; then
        printf 'Backup %s already exists\n' "$backup_name" >&2
        return 1
    fi
    if ! mkdir -m 0700 -- "$backup_dir" 2>/dev/null; then
        printf 'Unable to create backup %s\n' "$backup_name" >&2
        return 1
    fi
    if ! cp -a -- "$data_dir" "$backup_dir/" 2>/dev/null; then
        rm -rf -- "$backup_dir" 2>/dev/null || true
        printf 'Unable to copy data into backup %s\n' "$backup_name" >&2
        return 1
    fi
    if ! { printf '%s\n' "$release_sha" > "$backup_dir/manifest"; } 2>/dev/null; then
        rm -rf -- "$backup_dir" 2>/dev/null || true
        printf 'Unable to write backup manifest %s\n' "$backup_name" >&2
        return 1
    fi
    printf '%s\n' "$backup_name"
}

check_backup() {
    local name="${1:-}"
    local backup_dir
    local -a manifest_lines

    if [[ -z "$name" || "$name" == "." || "$name" == *'/'* \
        || "$name" == *'..'* ]]; then
        printf 'Invalid backup name\n' >&2
        return 1
    fi
    backup_dir="$MARCEDIT_NEXT_ROOT/backups/$name"
    if [[ ! -d "$backup_dir" || -L "$backup_dir" ]]; then
        printf 'Invalid backup %s\n' "$name" >&2
        return 1
    fi
    if [[ ! -d "$backup_dir/data" || -L "$backup_dir/data" ]]; then
        printf 'Invalid backup data in %s\n' "$name" >&2
        return 1
    fi
    if [[ ! -f "$backup_dir/manifest" || -L "$backup_dir/manifest" ]]; then
        printf 'Invalid backup manifest in %s\n' "$name" >&2
        return 1
    fi
    mapfile -t manifest_lines < "$backup_dir/manifest"
    if [[ "${#manifest_lines[@]}" -ne 1 ]] \
        || ! _next_release_is_installed "${manifest_lines[0]:-}"; then
        printf 'Invalid backup release in %s\n' "$name" >&2
        return 1
    fi
}

restore_data() {
    local name="${1:-}"
    local backup_dir
    local data_dir="$MARCEDIT_NEXT_ROOT/data"
    local restoring_dir
    local old_data_dir
    local restore_time
    local had_data=0

    if ! check_backup "$name" >/dev/null 2>&1; then
        printf 'Cannot restore an invalid backup\n' >&2
        return 1
    fi
    backup_dir="$MARCEDIT_NEXT_ROOT/backups/$name"
    restore_time="$(_next_utc_time)" || {
        printf 'Unable to get restore time\n' >&2
        return 1
    }
    restoring_dir="$MARCEDIT_NEXT_ROOT/data.restoring-$restore_time"
    old_data_dir="$MARCEDIT_NEXT_ROOT/data.before-$restore_time"
    if [[ -e "$restoring_dir" || -L "$restoring_dir" ]]; then
        printf 'Restore staging path already exists: %s\n' "$restoring_dir" >&2
        return 1
    fi
    if [[ -e "$data_dir" || -L "$data_dir" ]]; then
        had_data=1
        if [[ -e "$old_data_dir" || -L "$old_data_dir" ]]; then
            printf 'Previous data path already exists: %s\n' "$old_data_dir" >&2
            return 1
        fi
    fi
    if ! cp -a -- "$backup_dir/data" "$restoring_dir" 2>/dev/null; then
        rm -rf -- "$restoring_dir" 2>/dev/null || true
        if [[ -e "$data_dir" || -L "$data_dir" ]]; then
            printf 'Restore copy failed; data is unchanged at %s; backup is at %s\n' \
                "$data_dir" "$backup_dir" >&2
        else
            printf 'Restore copy failed; data remains absent; backup is at %s\n' \
                "$backup_dir" >&2
        fi
        return 1
    fi
    if [[ "$had_data" -eq 1 ]] \
        && ! mv -T -- "$data_dir" "$old_data_dir" 2>/dev/null; then
        printf 'Unable to move current data; current data is at %s, restored copy is at %s, backup is at %s\n' \
            "$data_dir" "$restoring_dir" "$backup_dir" >&2
        return 1
    fi
    if ! mv -T -- "$restoring_dir" "$data_dir" 2>/dev/null; then
        if [[ "$had_data" -eq 1 ]]; then
            printf 'Unable to move restored copy; current data is at %s, restored copy is at %s, backup is at %s\n' \
                "$old_data_dir" "$restoring_dir" "$backup_dir" >&2
        else
            printf 'Unable to move restored copy; current data is absent, restored copy is at %s, backup is at %s\n' \
                "$restoring_dir" "$backup_dir" >&2
        fi
        return 1
    fi
    if [[ "$had_data" -eq 1 ]]; then
        printf '%s\n' "$old_data_dir"
    fi
}
