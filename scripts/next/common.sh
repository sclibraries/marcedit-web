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

check_host() {
    local user
    local root
    local protected
    local extra_protected
    local releases
    local path
    local current_target
    local releases_target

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
    if _next_path_is_at_or_below "$root" "$protected" \
        || _next_path_is_at_or_below "$protected" "$root"; then
        printf 'Refusing deployment root overlapping %s\n' "$protected" >&2
        return 1
    fi

    extra_protected="${MARCEDIT_NEXT_EXTRA_PROTECTED:-}"
    if [[ -n "$extra_protected" ]]; then
        extra_protected="$(realpath -m -- "$extra_protected")" || {
            printf 'Unable to resolve extra protected root\n' >&2
            return 1
        }
        if _next_path_is_at_or_below "$root" "$extra_protected" \
            || _next_path_is_at_or_below "$extra_protected" "$root"; then
            printf 'Refusing deployment root overlapping %s\n' "$extra_protected" >&2
            return 1
        fi
    fi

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
        current_target="$(realpath -m -- "$root/current")" || {
            printf 'Unable to resolve current release\n' >&2
            return 1
        }
        releases_target="$(realpath -m -- "$releases")" || {
            printf 'Unable to resolve releases directory\n' >&2
            return 1
        }
        if [[ ! -d "$current_target" || "$(dirname -- "$current_target")" != "$releases_target" ]]; then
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
    local checksum_file
    local checksum_line
    local computed_line
    local computed_sha
    local line_count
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
    if [[ ! "$archive_name" =~ ^marcedit-next-([[:xdigit:]]{40})\.tar\.gz$ ]]; then
        printf 'Invalid release archive name: %s\n' "$archive_name" >&2
        return 1
    fi
    archive_sha="${BASH_REMATCH[1]}"
    release_name="marcedit-next-$archive_sha"
    archive_path="$(realpath -e -- "$archive_path")" || {
        printf 'Release archive does not exist\n' >&2
        return 1
    }
    checksum_file="$archive_path.sha256"
    if [[ ! -f "$checksum_file" ]]; then
        printf 'Release checksum file is missing\n' >&2
        return 1
    fi
    line_count="$(wc -l < "$checksum_file")"
    if [[ "$line_count" -ne 1 ]] || ! IFS= read -r checksum_line < "$checksum_file"; then
        printf 'Invalid release checksum file\n' >&2
        return 1
    fi
    computed_line="$(sha256sum -- "$archive_path")" || {
        printf 'Unable to calculate release checksum\n' >&2
        return 1
    }
    computed_sha="${computed_line%% *}"
    if [[ "$checksum_line" != "$computed_sha  $archive_name" ]]; then
        printf 'Release checksum does not match archive name or contents\n' >&2
        return 1
    fi

    release_dir="$releases_dir/$archive_sha"
    if [[ -e "$release_dir" || -L "$release_dir" ]]; then
        printf 'Release %s is already installed\n' "$archive_sha" >&2
        return 1
    fi
    temp_dir="$releases_dir/.tmp-$archive_sha"
    if [[ -e "$temp_dir" || -L "$temp_dir" ]]; then
        printf 'Temporary release path already exists\n' >&2
        return 1
    fi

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
    if ! mkdir -p -- "$releases_dir"; then
        printf 'Unable to create releases directory\n' >&2
        return 1
    fi
    if ! mkdir -- "$temp_dir"; then
        if [[ "$releases_preexisting" -eq 0 ]]; then
            rmdir -- "$releases_dir" 2>/dev/null || true
        fi
        printf 'Unable to create temporary release directory\n' >&2
        return 1
    fi

    if ! tar -xzf "$archive_path" -C "$temp_dir" --strip-components=1 --no-same-owner --no-same-permissions \
        || [[ ! -f "$temp_dir/requirements-api.txt" || ! -d "$temp_dir/frontend/dist" ]] \
        || ! python3.9 -m venv "$temp_dir/.venv" \
        || ! "$temp_dir/.venv/bin/python" -m pip install -r "$temp_dir/requirements-api.txt" \
        || ! mv -T -- "$temp_dir" "$release_dir"; then
        rm -rf -- "$temp_dir"
        if [[ "$releases_preexisting" -eq 0 ]]; then
            rmdir -- "$releases_dir" 2>/dev/null || true
        fi
        printf 'Unable to install release %s\n' "$archive_sha" >&2
        return 1
    fi
}
