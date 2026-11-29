#!/bin/bash
# Sanity-check a Harbor task: lint, then the oracle must score 1 and the
# do-nothing (nop) agent must score 0. Any task failing this is broken.
#
# Usage: scripts/validate_task.sh tasks/<task-name> [jobs-dir]
set -uo pipefail

TASK=${1:?usage: $0 tasks/<task-name> [jobs-dir]}
JOBS=${2:-jobs}
fail=0

echo "== lint"
harbor lint "$TASK" || fail=1

mean_reward() {
  # Mean reward of the most recent job in $JOBS.
  local latest
  latest=$(ls -td "$JOBS"/*/ | head -1)
  python3 - "$latest/result.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
evals = d["stats"]["evals"]
print(next(iter(evals.values()))["metrics"][0]["mean"])
PY
}

for agent in oracle nop; do
  echo "== $agent"
  harbor run -p "$TASK" -a "$agent" -o "$JOBS" -q >/dev/null 2>&1
  got=$(mean_reward)
  want=$([ "$agent" = oracle ] && echo 1 || echo 0)
  echo "reward=$got (want $want)"
  python3 -c "import sys; sys.exit(0 if abs(float('$got') - $want) < 1e-9 else 1)" || fail=1
done

[ $fail -eq 0 ] && echo "PASS: $TASK" || echo "FAIL: $TASK"
exit $fail
