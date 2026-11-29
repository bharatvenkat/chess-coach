# chess-coach

An RL environment for a chess coach: given a real game and a mistake in it,
explain why the played move fails and why a better move is better, in enough
depth that a club player actually understands the difference.

Every chess fact in an answer is checked by a program (legality, lines,
outcomes, themes). Only clarity and teaching quality go to an LLM judge, and
only at evaluation time.

Status: scaffolding and design. See [docs/design.md](docs/design.md).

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
