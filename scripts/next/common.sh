#!/bin/bash
set -euo pipefail

MARCEDIT_NEXT_ROOT="${MARCEDIT_NEXT_ROOT:-/opt/marcedit-next}"

_next_path_is_at_or_below() {
    local path="$1"
    local base="$2"

    if [[ "$path" == "$base" ]]; then
        return 0
    fi
    if [[ "$base" == "/" ]]; then
        [[ "$path" == /* ]]
    else
        [[ "$path" == "$base/"* ]]
    fi
}

_next_paths_overlap() {
    _next_path_is_at_or_below "$1" "$2" \
        || _next_path_is_at_or_below "$2" "$1"
}

check_host() {
    local user
    local root
    local protected
    local extra_protected
    local -a protected_paths
    local releases
    local path
    local current_target
    local current_sha
    local current_release

    user="$(id -un)" || {
        printf 'Unable to determine effective user\n' >&2
        return 1
    }
    if [[ "$user" != "marcedit-next" ]]; then
        printf 'Refusing deployment as user %s\n' "$user" >&2
        return 1
    fi

    root="$(realpath -m -- "$MARCEDIT_NEXT_ROOT")" || {
        printf 'Unable to resolve deployment root\n' >&2
        return 1
    }
    protected="$(realpath -m -- /var/www/html)" || {
        printf 'Unable to resolve protected application root\n' >&2
        return 1
    }
    protected_paths=("$protected")

    extra_protected="${MARCEDIT_NEXT_EXTRA_PROTECTED:-}"
    if [[ -n "$extra_protected" ]]; then
        extra_protected="$(realpath -m -- "$extra_protected")" || {
            printf 'Unable to resolve extra protected root\n' >&2
            return 1
        }
        protected_paths+=("$extra_protected")
    fi
    for protected in "${protected_paths[@]}"; do
        if _next_paths_overlap "$root" "$protected"; then
            printf 'Refusing deployment root overlapping %s\n' "$protected" >&2
            return 1
        fi
    done

    MARCEDIT_NEXT_ROOT="$root"
    releases="$root/releases"
    for path in "$root/data" "$root/backups" "$releases" "$root/.deploy.lock"; do
        if [[ -L "$path" ]]; then
            printf 'Refusing symlink at %s\n' "$path" >&2
            return 1
        fi
    done

    for path in "$releases"/.tmp-*; do
        if [[ -L "$path" ]]; then
            printf 'Refusing symlink at %s\n' "$path" >&2
            return 1
        fi
    done

    if [[ -e "$root/current" || -L "$root/current" ]]; then
        if [[ ! -L "$root/current" ]]; then
            printf 'Refusing non-symlink current path\n' >&2
            return 1
        fi
        current_target="$(readlink -- "$root/current")" || {
            printf 'Unable to read current release link\n' >&2
            return 1
        }
        case "$current_target" in
            releases/*)
                current_sha="${current_target#releases/}"
                ;;
            "$root"/releases/*)
                current_sha="${current_target#"$root"/releases/}"
                ;;
            *)
                printf 'Refusing invalid current release link\n' >&2
                return 1
                ;;
        esac
        if [[ ! "$current_sha" =~ ^[0-9a-f]{40}$ ]]; then
            printf 'Refusing invalid current release link\n' >&2
            return 1
        fi
        current_release="$releases/$current_sha"
        if [[ ! -d "$current_release" ]]; then
            printf 'Refusing invalid current release link\n' >&2
            return 1
        fi
    fi
}

take_lock() {
    local lock_path="$MARCEDIT_NEXT_ROOT/.deploy.lock"

    if ! { exec 9>>"$lock_path"; } 2>/dev/null; then
        printf 'Unable to open deployment lock %s\n' "$lock_path" >&2
        return 1
    fi
    if ! flock -n 9; then
        printf 'Another deployment holds %s\n' "$lock_path" >&2
        return 1
    fi
}

install_release() {
    local archive_path="${1:-}"
    local archive_name
    local archive_sha
    local release_name
    local sidecar_file
    local computed_line
    local computed_sha
    local members
    local member
    local releases_dir="$MARCEDIT_NEXT_ROOT/releases"
    local release_dir
    local temp_dir
    local releases_preexisting=1

    if [[ -z "$archive_path" ]]; then
        printf 'Usage: install_release <archive>\n' >&2
        return 1
    fi
    archive_name="$(basename -- "$archive_path")"
    sidecar_file="$archive_path.sha256"
    if [[ ! "$archive_name" =~ ^marcedit-next-([0-9a-f]{40})\.tar\.gz$ ]]; then
        printf 'Invalid release archive name: %s\n' "$archive_name" >&2
        return 1
    fi
    archive_sha="${BASH_REMATCH[1]}"
    release_name="marcedit-next-$archive_sha"
    archive_path="$(realpath -e -- "$archive_path")" || {
        printf 'Release archive does not exist\n' >&2
        return 1
    }
    if [[ ! -f "$sidecar_file" ]]; then
        printf 'Release checksum file is missing\n' >&2
        return 1
    fi
    computed_line="$(sha256sum < "$archive_path")" || {
        printf 'Unable to calculate release checksum\n' >&2
        return 1
    }
    computed_sha="${computed_line%% *}"
    if ! printf '%s  %s\n' "$computed_sha" "$archive_name" \
        | cmp -s - "$sidecar_file"; then
        printf 'Release checksum does not match archive name or contents\n' >&2
        return 1
    fi

    release_dir="$releases_dir/$archive_sha"
    if [[ -e "$release_dir" || -L "$release_dir" ]]; then
        printf 'Release %s is already installed\n' "$archive_sha" >&2
        return 1
    fi
    temp_dir="$releases_dir/.tmp-$archive_sha"

    members="$(tar -tzf "$archive_path")" || {
        printf 'Unable to read release archive\n' >&2
        return 1
    }
    if [[ -z "$members" ]]; then
        printf 'Release archive is empty\n' >&2
        return 1
    fi
    while IFS= read -r member; do
        case "$member" in
            "$release_name"|"$release_name/"*) ;;
            *)
                printf 'Unexpected path in release archive: %s\n' "$member" >&2
                return 1
                ;;
        esac
        case "/$member/" in
            *"/../"*)
                printf 'Unsafe path in release archive: %s\n' "$member" >&2
                return 1
                ;;
        esac
    done <<< "$members"

    if [[ ! -e "$releases_dir" ]]; then
        releases_preexisting=0
    fi
    if mkdir -p -- "$releases_dir" \
        && rm -rf -- "$temp_dir" \
        && mkdir -- "$temp_dir" \
        && tar -xzf "$archive_path" -C "$temp_dir" --strip-components=1 --no-same-owner --no-same-permissions \
        && [[ -f "$temp_dir/requirements-api.txt" ]] \
        && [[ -f "$temp_dir/marcedit_web/api/__init__.py" ]] \
        && [[ -f "$temp_dir/frontend/dist/index.html" ]] \
        && python3.9 -m venv "$temp_dir/.venv" \
        && "$temp_dir/.venv/bin/python" -m pip install -r "$temp_dir/requirements-api.txt" \
        && mv -T -- "$temp_dir" "$release_dir"; then
        return 0
    fi

    rm -rf -- "$temp_dir"
    if [[ "$releases_preexisting" -eq 0 ]]; then
        rmdir -- "$releases_dir" 2>/dev/null || true
    fi
    printf 'Unable to install release %s\n' "$archive_sha" >&2
    return 1
}

backup_data() {
    local release_sha="${1:-}"
    local release_dir
    local backup_name
    local backup_dir

    if [[ ! "$release_sha" =~ ^[0-9a-f]{40}$ ]]; then
        printf 'Invalid release SHA for backup\n' >&2
        return 1
    fi
    release_dir="$MARCEDIT_NEXT_ROOT/releases/$release_sha"
    if [[ ! -d "$release_dir" || -L "$release_dir" ]]; then
        printf 'Release %s is not installed\n' "$release_sha" >&2
        return 1
    fi
    backup_name="$(date -u +%Y%m%dT%H%M%SZ 2>/dev/null)" || {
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
    if ! cp -a -- "$MARCEDIT_NEXT_ROOT/data" "$backup_dir/" 2>/dev/null; then
        rm -rf -- "$backup_dir" 2>/dev/null || true
        printf 'Unable to copy data into backup %s\n' "$backup_name" >&2
        return 1
    fi
    if ! { printf '%s\n' "$release_sha" > "$backup_dir/manifest"; } 2>/dev/null; then
        rm -rf -- "$backup_dir" 2>/dev/null || true
        printf 'Unable to write backup manifest %s\n' "$backup_name" >&2
        return 1
    fi
}

check_backup() {
    local name="${1:-}"
    local backup_dir
    local manifest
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
    if [[ "${#manifest_lines[@]}" -ne 1 ]]; then
        printf 'Invalid backup manifest in %s\n' "$name" >&2
        return 1
    fi
    manifest="${manifest_lines[0]}"
    if [[ ! "$manifest" =~ ^[0-9a-f]{40}$ \
        || ! -d "$MARCEDIT_NEXT_ROOT/releases/$manifest" \
        || -L "$MARCEDIT_NEXT_ROOT/releases/$manifest" ]]; then
        printf 'Invalid backup release in %s\n' "$name" >&2
        return 1
    fi
}

restore_data() {
    local name="${1:-}"
    local backup_dir
    local data_dir="$MARCEDIT_NEXT_ROOT/data"
    local old_data_dir
    local backup_time

    if ! check_backup "$name"; then
        return 1
    fi
    backup_dir="$MARCEDIT_NEXT_ROOT/backups/$name"
    backup_time="$(date -u +%Y%m%dT%H%M%SZ 2>/dev/null)" || {
        printf 'Unable to get restore time\n' >&2
        return 1
    }
    old_data_dir="$MARCEDIT_NEXT_ROOT/data.before-$backup_time"
    if [[ -e "$old_data_dir" || -L "$old_data_dir" ]]; then
        printf 'Previous data path already exists: %s\n' "$old_data_dir" >&2
        return 1
    fi
    if ! mv -T -- "$data_dir" "$old_data_dir" 2>/dev/null; then
        printf 'Unable to move current data; it remains at %s\n' "$data_dir" >&2
        return 1
    fi
    if ! cp -a -- "$backup_dir/data" "$MARCEDIT_NEXT_ROOT/" 2>/dev/null; then
        rm -rf -- "$data_dir" 2>/dev/null || true
        printf 'Unable to restore data; old data is at %s and backup is at %s\n' \
            "$old_data_dir" "$backup_dir" >&2
        return 1
    fi
}
