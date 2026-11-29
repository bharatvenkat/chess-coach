# chess-coach

An RL environment for a chess coach: given a real game and a mistake in it,
explain why the played move fails and why a better move is better, in enough
depth that a club player actually understands the difference.

Every chess fact in an answer is checked by a program (legality, lines,
outcomes, themes). Only clarity and teaching quality go to an LLM judge, and
only at evaluation time.

Status: the first task is built and validated (oracle 1.0, do-nothing 0).
No model has been run on it yet. See [docs/design.md](docs/design.md).

## Layout

```
coach/                   Python package shared by everything
  engine.py              pinned, deterministic Stockfish access
  mine.py                games -> mistake moments
  schema.py              the answer format
  lines.py               lenient move parsing, line replay
  checker.py             verifies and scores an answer
  oracle.py              builds a full-credit answer from engine output
  themes.py              tactical themes via Lichess's tagger
  mistakes.py            mistake types via rules
  tool.py                the agent's `analyze` command
  verify.py              verifier entry point
generator/               mined moments -> Harbor task folders
tasks/explain-*/         one Harbor task per moment (generated)
data/mined/              mined games and moments
tests/                   unit tests and the checker's hack suite
evals/                   frontier-model runs, judge calibration (not built yet)
rl/                      warm start + GRPO training (not built yet)
scripts/                 installers and validate_task.sh
docs/design.md           design decisions
docs/notes.md            Harbor facts, task-quality checklist
```

## Setup

Requires Docker and [uv](https://docs.astral.sh/uv/).

```bash
uv tool install harbor==0.27.0
```

```bash
uv sync
```

```bash
scripts/install_stockfish.sh
```

```bash
scripts/install_tagger.sh
```

The Stockfish script downloads the pinned Stockfish 17.1 into `.tools/`. Every
evaluation in the project uses that exact build with one thread, a fixed
node budget and a cleared hash, so results are reproducible. The tagger script fetches Lichess's puzzle
theme tagger (AGPL-3.0) at a pinned commit, also into `.tools/`; it is
never committed here.

## Mine moments from your games

```bash
uv run python -m coach.chesscom USERNAME --months 12 --out data/chesscom/games.json
```

```bash
uv run python -m coach.mine --games data/chesscom/games.json --owner USERNAME --out data/mined
```

This writes `data/mined/games.jsonl` (every game with a quick eval of every
position) and `data/mined/moments.jsonl` (every move that lost at least 20
points of win probability, tagged tactical or other). About 25 minutes for
600 rapid games on 4 cores. The run can be interrupted and resumed.
The mined output is committed (it has no usernames, only moves, ratings,
clocks and game links). The raw download is gitignored.

## Build a task

```bash
uv run python -m generator.build --id 55cb6591-eb75-11f1-9f97-59e84101000f:31
```

The id is `GAME_UUID:PLY` from `data/mined/moments.jsonl`. The generator
computes the hidden labels, builds the oracle answer, and writes the task
folder only if the oracle scores 1.0 against the verifier. Each task
folder is self-contained: it carries its own copy of the checker and of
the `analyze` tool.

## Validate a task

```bash
scripts/validate_task.sh tasks/explain-55cb6591-31
```

Lint, then the oracle must score 1 and the do-nothing agent 0.

## Run a real model on a task

```bash
harbor run -p tasks/explain-55cb6591-31 -a terminus-2 -m anthropic/claude-sonnet-5-5 -k 5
```

`-k` is attempts per task. Use several to estimate the pass rate.
Results go to `jobs/`. Browse them with `harbor view jobs`. Each trial's
`verifier/report.json` has the score breakdown.

## Tests

```bash
uv run pytest
```
