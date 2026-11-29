#!/bin/bash
# Oracle solution: must score reward 1.0.
set -euo pipefail
awk '{s += $1} END {print s}' /app/numbers.txt > /app/answer.txt
