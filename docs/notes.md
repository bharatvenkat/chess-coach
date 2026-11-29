# Notes

## Harbor 0.27 facts we verified

- `harbor task init` scaffolds the task layout. The default verifier mode is
  **separate**: the verifier runs in its own container built from
  `tests/Dockerfile`, so the agent can't tamper with the grading environment.
- In separate mode, the verifier only sees agent files listed in
  `artifacts` in `task.toml`. Harbor copies them to the **same path** in the
  verifier container (e.g. `/app/answer.txt`).
- Reward: write a number to `/logs/verifier/reward.txt`, or key/value pairs
  to `/logs/verifier/reward.json` for multiple rewards.
- Built-in `oracle` agent runs `solution/solve.sh`; `nop` does nothing.
- `network_mode` values: `no-network`, `public`, `allowlist`.

## Task quality checklist

- [ ] Oracle scores 1, nop scores 0
- [ ] Instruction is unambiguous: one correct reading, explicit output format
- [ ] Verifier checks the outcome, not a specific method
- [ ] Can't be passed by hacking the reward: hidden expected values, no
      tests in the agent container, no way to fake the output check
- [ ] Deterministic: pinned versions, fixed seeds, no network
- [ ] Base-model pass rate is measured and not 0% or 100%
- [ ] Parametrized (seeded) so we can make many variants and a held-out split

## Sandbox quirk (Claude Code cloud container only)

Containers here cannot reach the network through the egress proxy. For
local runs, `python:3.12-slim` is shadowed by a locally built image with
the task images' dependencies preinstalled (python-chess, pydantic,
Stockfish 17.1, the Lichess tagger). The task Dockerfiles install the same
things themselves and skip what is already present, so they are unchanged
and portable.

## Known limits

- The task images download the x86-64 AVX2 build of Stockfish. On an ARM
  machine (Apple Silicon) set `STOCKFISH_ARCH` or build for linux/amd64.
- Tasks are generated at analysis level L3 only. L0-L2 are not built yet.
- The mistake-type rules have not been checked against hand labels yet.
