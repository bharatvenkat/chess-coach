#!/bin/bash
# Download the pinned Stockfish build into .tools/stockfish/.
# Every eval in this project (mining, oracle, verifier) uses this exact
# version, so results are reproducible.
set -euo pipefail

VERSION=sf_17.1
# Same Stockfish version on every host. Builds of one version give
# identical search results (same `bench` signature), so a Mac and the
# Linux task images agree.
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) BUILD=macos-${STOCKFISH_ARCH:-m1-apple-silicon} ;;
  Darwin-*)     BUILD=macos-${STOCKFISH_ARCH:-x86-64-avx2} ;;
  *)            BUILD=ubuntu-${STOCKFISH_ARCH:-x86-64-avx2} ;;
esac
DEST="$(cd "$(dirname "$0")/.." && pwd)/.tools/stockfish"
URL="https://github.com/official-stockfish/Stockfish/releases/download/${VERSION}/stockfish-${BUILD}.tar"

mkdir -p "$DEST"
curl -fsSL "$URL" | tar -x -C "$DEST" --strip-components=1
ln -sf "stockfish-${BUILD}" "$DEST/stockfish"
echo "uci" | "$DEST/stockfish" | grep "^id name"
