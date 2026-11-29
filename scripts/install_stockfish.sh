#!/bin/bash
# Download the pinned Stockfish build into .tools/stockfish/.
# Every eval in this project (mining, oracle, verifier) uses this exact
# version, so results are reproducible.
set -euo pipefail

VERSION=sf_17.1
ARCH=${STOCKFISH_ARCH:-x86-64-avx2}
DEST="$(cd "$(dirname "$0")/.." && pwd)/.tools/stockfish"
URL="https://github.com/official-stockfish/Stockfish/releases/download/${VERSION}/stockfish-ubuntu-${ARCH}.tar"

mkdir -p "$DEST"
curl -fsSL "$URL" | tar -x -C "$DEST" --strip-components=1
ln -sf "stockfish-ubuntu-${ARCH}" "$DEST/stockfish"
echo "uci" | "$DEST/stockfish" | grep "^id name"
