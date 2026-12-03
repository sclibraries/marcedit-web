#!/bin/bash
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

DIRTY_STATUS="$(git status --porcelain)"
if [ -n "$DIRTY_STATUS" ]; then
    printf 'Refusing to build release from a dirty working tree:\n%s\n' "$DIRTY_STATUS" >&2
    exit 1
fi

SHA="$(git rev-parse HEAD)"
RELEASE_NAME="marcedit-next-$SHA"
OUTPUT_DIR="$REPO_ROOT/dist-release"
TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/marcedit-next.XXXXXX")"
trap 'rm -rf "$TEMP_DIR"' EXIT

git archive HEAD frontend marcedit_web/schemas/api |
    docker run --rm -i node:24-slim sh -c '
        set -e
        mkdir /w
        tar -x -C /w
        cd /w/frontend
        npm ci --silent >&2
        npm run build >&2
        tar -C /w -cf - frontend/dist
    ' > "$TEMP_DIR/frontend-dist.tar"

git archive --prefix="$RELEASE_NAME/" HEAD marcedit_web requirements-api.txt scripts/next |
    tar -x -C "$TEMP_DIR"
tar -xf "$TEMP_DIR/frontend-dist.tar" -C "$TEMP_DIR/$RELEASE_NAME"
tar -czf "$TEMP_DIR/$RELEASE_NAME.tar.gz" --no-mac-metadata -C "$TEMP_DIR" "$RELEASE_NAME"

mkdir -p "$OUTPUT_DIR"
mv "$TEMP_DIR/$RELEASE_NAME.tar.gz" "$OUTPUT_DIR/$RELEASE_NAME.tar.gz"
(cd "$OUTPUT_DIR" && shasum -a 256 "$RELEASE_NAME.tar.gz" > "$RELEASE_NAME.tar.gz.sha256")

printf 'Built %s\n' "$OUTPUT_DIR/$RELEASE_NAME.tar.gz"
