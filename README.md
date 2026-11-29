# chess-coach

An RL environment for a chess coach: given a real game and a mistake in it,
explain why the played move fails and why a better move is better, in enough
depth that a club player actually understands the difference.

Every chess fact in an answer is checked by a program (legality, lines,
outcomes, themes). Only clarity and teaching quality go to an LLM judge, and
only at evaluation time.

Status: mining pipeline works; first task not built yet. See [docs/design.md](docs/design.md).

## Layout

```
coach/                   Python package: data pipeline, tagger, checker (shared by everything)
generator/               mined moments -> Harbor task folders
tasks/<name>/            one Harbor task per directory
  task.toml              config: timeouts, network, verifier mode, artifacts
  instruction.md         what the agent is told
  environment/Dockerfile the agent's container
  solution/solve.sh      oracle solution (must score 1.0)
  tests/                 verifier: Dockerfile, test.sh, tests (writes /logs/verifier/reward.txt)
evals/                   frontier-model runs, judge calibration
rl/                      warm start + GRPO training
scripts/validate_task.sh lint + oracle==1 + nop==0 check
docs/design.md           design decisions
docs/notes.md            Harbor facts, task-quality checklist
```

`tasks/hello-file` is a placeholder that only proves the Harbor pipeline
works. It goes away when the first real chess task lands.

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

## Validate a task

```bash
scripts/validate_task.sh tasks/hello-file
```

## Run a real model on a task

```bash
harbor run -p tasks/hello-file -a terminus-2 -m anthropic/claude-sonnet-5-5 -k 5
```

`-k` is attempts per task. Use several to estimate the pass rate.
Results go to `jobs/`. Browse them with `harbor view jobs`.
