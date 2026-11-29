# chess-coach

An RL environment for a chess coach: explain a mistake from a real game,
with every chess claim checked by a pinned engine. Built as interview prep
for a role creating RL tasks with domain experts. The owner plays at
~1650-1750 on Chess.com and is the domain expert.

Read `docs/design.md` before changing the task, schema or scoring. It
records decisions already made with the owner. `docs/notes.md` has Harbor
facts and known limits.

## Start of a cloud session

```bash
scripts/sandbox_setup.sh
```

Installs Harbor, deps, Stockfish and the tagger, starts Docker, and builds
a local stand-in base image (containers in the cloud sandbox cannot reach
the network).

## Checks

```bash
uv run pytest
```

```bash
scripts/validate_task.sh tasks/explain-55cb6591-31
```

## Conventions

- Work directly on `main`.
- One checker (`coach/checker.py`) is shared by the Harbor verifier and,
  later, the RL reward. Do not fork its logic.
- All engine access goes through `coach/engine.py` (pinned Stockfish 17.1,
  one thread, fixed nodes, FEN only). Never call the engine another way.
- Tasks are generated (`python -m generator.build`). Edit the template or
  the `coach` package and regenerate; do not hand-edit `tasks/`.
- The Lichess tagger is AGPL and is fetched at setup. Never commit it.
- Never claim a chess fact (why a move is bad, what defends what) without
  checking it with python-chess or the engine. Two unverified claims in
  this project's history were wrong.

## Status (update this section as work lands)

Done: mining (570 rapid games, 1,235 moments, 825 tactical), answer
schema, checker with a hack suite, oracle, generator, first task
`tasks/explain-55cb6591-31` (oracle 1.0, do-nothing 0 through Harbor).

Next:

1. Run a frontier model on the first task and read its answers against
   the verifier breakdown (first red-team pass). The owner has a Claude
   Code subscription token from `claude setup-token`, stored in the
   environment variable `HARBOR_CLAUDE_CODE_OATH_TOKEN` (spelled exactly so, "OATH"). Pass it to Harbor's
   `claude-code` agent as `CLAUDE_CODE_OAUTH_TOKEN` with
   `CLAUDE_FORCE_OAUTH=1`. Never print the token. The task is
   `no-network`, so the agent phase needs an allowlist for the API host.
   Containers in this sandbox may be unable to reach the network at all;
   if so, say so and the run moves to the owner's own machine.
2. Build a blind labeling page so the owner can label ~50-100 moments by
   mistake type, then score the rules in `coach/mistakes.py` against them.
3. Generate tasks for all tactical moments; build levels L0-L2.
4. Baselines table, then RL as SageMaker training jobs on `ml.g5.4xlarge`
   (see `rl/README.md`).

Not yet decided or done: an API key from the Claude Console for judge
calibration and warm-start data; ARM support for the task images.
