#!/bin/bash
# Prepare a fresh Claude Code cloud session for this repo. Safe to rerun.
#
# Installs Harbor, the Python deps, the pinned Stockfish and the tagger,
# starts Docker, and (in the cloud sandbox only) builds a local stand-in
# for python:3.12-slim with the task images' dependencies preinstalled,
# because containers there cannot reach the network.
set -euo pipefail
cd "$(dirname "$0")/.."

command -v harbor >/dev/null || uv tool install harbor==0.27.0
uv sync
[ -x .tools/stockfish/stockfish ] || scripts/install_stockfish.sh
[ -f .tools/lichess-puzzler/tagger/cook.py ] || scripts/install_tagger.sh

if ! docker info >/dev/null 2>&1; then
  (dockerd >/tmp/dockerd.log 2>&1 &)
  for _ in $(seq 30); do docker info >/dev/null 2>&1 && break; sleep 1; done
fi

CA=/root/.ccr/ca-bundle.crt
label=$(docker image inspect python:3.12-slim --format '{{ index .Config.Labels "chess-coach.sandbox" }}' 2>/dev/null || true)
if [ -f "$CA" ] && [ "$label" != "1" ]; then
  ctx=$(mktemp -d)
  cp "$CA" "$ctx/ca.crt"
  cp .tools/stockfish/stockfish-ubuntu-x86-64-avx2 "$ctx/stockfish"
  mkdir "$ctx/tagger" && cp .tools/lichess-puzzler/tagger/{cook,model,util}.py "$ctx/tagger/"
  cat > "$ctx/Dockerfile" <<'DOCKER'
FROM python:3.12-slim
LABEL chess-coach.sandbox=1
COPY ca.crt /tmp/ca.crt
ARG HTTPS_PROXY
RUN HTTPS_PROXY=$HTTPS_PROXY PIP_CERT=/tmp/ca.crt pip install --no-cache-dir chess==1.11.2 pydantic==2.14.4 && rm /tmp/ca.crt
COPY stockfish /opt/stockfish/stockfish
COPY tagger /opt/lichess-puzzler/tagger
DOCKER
  docker build -q --network host --build-arg HTTPS_PROXY="${HTTPS_PROXY:-}" -t python:3.12-slim "$ctx" >/dev/null
  rm -rf "$ctx"
  echo "built sandbox stand-in for python:3.12-slim"
fi
echo "sandbox ready"
