#!/bin/bash
# Download Lichess's puzzle theme tagger (AGPL-3.0) at a pinned commit into
# .tools/lichess-puzzler/. It is fetched at setup time and never committed
# to this repository.
set -euo pipefail

COMMIT=8e24b6d5e2b9618e41581a327926e4ac67c610a2
DEST="$(cd "$(dirname "$0")/.." && pwd)/.tools/lichess-puzzler"

rm -rf "$DEST"
mkdir -p "$DEST"
git -C "$DEST" init -q
git -C "$DEST" fetch -q --depth 1 https://github.com/ornicar/lichess-puzzler "$COMMIT"
git -C "$DEST" checkout -q FETCH_HEAD
echo "tagger at $(git -C "$DEST" rev-parse --short HEAD): $DEST/tagger"
