#!/bin/bash
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

DIRTY_STATUS="$(git status --porcelain --untracked-files=all)"
if [ -n "$DIRTY_STATUS" ]; then
    printf 'Refusing to build release from a dirty working tree:\n%s\n' "$DIRTY_STATUS" >&2
    exit 1
fi

SHA="$(git rev-parse HEAD)"
RELEASE_NAME="marcedit-next-$SHA"
OUTPUT_DIR="$REPO_ROOT/dist-release"
ARCHIVE_NAME="$RELEASE_NAME.tar.gz"
CHECKSUM_NAME="$ARCHIVE_NAME.sha256"
TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/marcedit-next.XXXXXX")"
trap 'rm -rf "$TEMP_DIR"' EXIT

git archive "$SHA" frontend marcedit_web/schemas/api |
    docker run --rm -i node:24-slim sh -c '
        set -e
        mkdir /w
        tar -x -C /w
        cd /w/frontend
        npm ci --silent >&2
        npm run build >&2
        tar -C /w -cf - frontend/dist
    ' > "$TEMP_DIR/frontend-dist.tar"

git archive --prefix="$RELEASE_NAME/" "$SHA" \
    marcedit_web/__init__.py marcedit_web/api marcedit_web/lib marcedit_web/schemas \
    requirements-api.txt scripts/next |
    tar -x -C "$TEMP_DIR"
tar -xf "$TEMP_DIR/frontend-dist.tar" -C "$TEMP_DIR/$RELEASE_NAME"
tar -czf "$TEMP_DIR/$ARCHIVE_NAME" --no-mac-metadata --no-xattrs --no-fflags \
    -C "$TEMP_DIR" "$RELEASE_NAME"
(cd "$TEMP_DIR" && shasum -a 256 "$ARCHIVE_NAME" > "$CHECKSUM_NAME")

mkdir -p "$OUTPUT_DIR"
mv "$TEMP_DIR/$CHECKSUM_NAME" "$OUTPUT_DIR/$CHECKSUM_NAME"
mv "$TEMP_DIR/$ARCHIVE_NAME" "$OUTPUT_DIR/$ARCHIVE_NAME"

printf 'Built %s\n' "$OUTPUT_DIR/$ARCHIVE_NAME"
