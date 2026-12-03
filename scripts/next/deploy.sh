#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
. "$SCRIPT_DIR/common.sh"

if [[ "$#" -ne 1 ]]; then
    printf 'Usage: %s <archive>\n' "$0" >&2
    exit 2
fi

check_host
take_lock
install_release "$1"
printf 'Release installed: %s\n' "$1"
