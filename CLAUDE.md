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

## On the owner's Mac (Apple Silicon)

Repo at `~/projects/Chess Coach`. Start Docker Desktop (`open -a Docker`),
then `uv tool install harbor==0.27.0`, `uv sync`,
`scripts/install_stockfish.sh` (fetches the macOS arm64 build),
`scripts/install_tagger.sh`.

- Docker Desktop 4.100.1 (engine 29.9.3, VM kernel 7.0.14), Rosetta on.
  Updated 2026-11-29 from 4.22.1, whose in-app updater was stuck. The
  old version could not enforce `no-network` (kernel lacked
  `CONFIG_NFT_FIB_INET`) and its QEMU emulation had no AVX, which made
  Claude Code segfault in the container. Both fixed by the update.
- Task images are pinned to `linux/amd64` (no Linux ARM Stockfish build)
  and run under Rosetta. `install_engine.py` uses the AVX2 build when the
  CPU has it, else SSE4.1. Every 17.1 build gives bench signature 2030154,
  so results match the cloud.
- The subscription token is `CLAUDE_CODE_OAUTH_TOKEN`, exported in
  `~/.zshrc`. Claude Code's Bash tool does not load `.zshrc`; wrap runs
  that need it in `zsh -i -c '...'`. Harbor reads it from the environment,
  so never pass it with `--ae`.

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

Done: mining (570 rapid games, 1,232 moments, 823 tactical), answer
schema, checker with a hack suite, oracle, generator, first task
`tasks/explain-55cb6591-31` (oracle 1.0, do-nothing 0 through Harbor).

Next:

1. First red-team pass done 2026-11-29 (jobs/2026-11-29__00-07-54):
   Sonnet 5.5 via `claude-code`, k=3, network-isolated. All three scored
   0.975 with near-identical answers. Findings, each checked with
   python-chess or the engine:
   - Checker bug, fixed: `why_better` lost 0.125 in all three because
     the line ending after Rc8 Qxc6+ Rxc6 was judged "not quiet" (the
     4-ply lookahead caught a later desperado, f3 e5 Bf4 exf4). The
     quiet check now follows only forcing moves. Re-scored, all three
     answers get 1.0; the oracle no longer pads its line with f3.
   - Prose errors the checker cannot see (judge territory): one answer
     says Ng4 "hits White's queen" (Ng4 attacks f2 h2 e3 e5 f6 h6; the
     queen is on f3). None says why Ng4 tempted: it threatens Qxh2#.
     The real lesson is that White's checks come first. Seed examples
     for judge calibration.
   - Task is at ceiling for Sonnet on facts. Harder moments and levels
     are needed before baselines mean much.
   Run command (from an interactive zsh so the token loads):
   `CLAUDE_FORCE_OAUTH=1 harbor run -p tasks/<t> -a claude-code -m
   anthropic/claude-sonnet-5-5 --ak disable_web_search=true
   --allow-environment-host deb.debian.org --allow-environment-host
   downloads.claude.ai -k 3 -o jobs`. The two hosts are for installing
   Claude Code during setup; Harbor adds the API host for the agent.
2. Build a blind labeling page so the owner can label ~50-100 moments by
   mistake type, then score the rules in `coach/mistakes.py` against them.
3. Tasks generated for all 823 tactical moments (2026-11-29): 763
   built, 52 dropped because the oracle cannot reach 1.0 (mostly
   `why_better`). By type: missed_threat 229, missed_win 203,
   walked_into_tactic 162, miscalculated_capture 80, hung_piece 55,
   removed_defender 34. Two fixes made this possible: the oracle's
   missed-win line now continues until the win is collected (missed
   wins built went 170 -> 203), and the generator deletes the folder
   of a moment that no longer passes. Rebuild in 8 parallel shards
   (~3 s per moment). Not yet decided: whether to commit all 763
   folders (~100 MB, ~20k files, mostly copies of `coach`).
   Still to do: levels L0-L2.
   Sonnet 5.5 sample (2026-11-29): 30 tasks, 5 per mistake type,
   seeded, one attempt each. Mean 0.708 (0.727 re-scored after the
   hung-piece fix). Of the points lost: 57% format gate (5 answers
   scored 0: lines over 12 moves, missing `why_better` or its text),
   16% themes, 13% why_better, 7% played_line, 6% mistake_type. It
   never lost points on better_move or better_line: with `analyze`,
   finding moves is easy; the format and the explaining are not.
   Fixed from this run: a capture that no longer captures anything
   after the better move (Nxh5 with h5 empty) is no longer treated
   as the same punishing move (`punisher_available`, used by checker
   and oracle); the instruction now says `why_better.text` is always
   required and that a line over 12 moves voids the answer.
   Rerun with the clarified instruction (jobs/2026-11-29__12-39-35):
   valid answers 25/30 -> 29/30, mean 0.708 -> 0.853, score on valid
   answers 0.850 -> 0.883. All five earlier format failures came from
   two ambiguous sentences ("12 moves" read as full moves; "leave line
   and outcome out" read as leaving out more), not model carelessness.
   This rerun is the Sonnet 5.5 baseline. Report two numbers from now
   on: valid-answer rate, and score on valid answers (chess quality).
   Points still lost on valid answers: themes 1.20, why_better 0.68,
   mistake_type 0.65, played_line 0.56, prose_grounded 0.30.
   Open, for the owner: (a) a format-only `check-answer` command in
   the agent environment (deprioritized: format compliance is measured
   as its own number instead); (b) themes: in 7 of 25 answers the tagger
   found nothing while the model named a theme, scored 0; (c) the
   model disagrees with the rule-based mistake type in 11 of 25.
5. Running Claude Code on many tasks: mount a prebuilt Linux binary
   instead of letting Harbor install it per trial (the 384 MB download
   timed out 11 of 30 trials at 6-way concurrency). Build it once
   into `.tools/claude-code/claude` from a `linux/amd64` container
   (bootstrap.sh, then `cp -L ~/.local/bin/claude`), then add
   `--mounts '[{"type":"bind","source":"<repo>/.tools/claude-code/claude","target":"/root/.local/bin/claude","read_only":true}]'`.
   Harbor then skips the install, and no setup hosts are needed.
4. RL pipeline built 2026-11-29 (`rl/`, see `rl/README.md`): L0 prompts
   (`data/rl/L0.jsonl`, 646 train / 117 eval, split by game), reward =
   `Checker.verify`, GRPO + LoRA with TRL 1.19 on Qwen3-1.7B, one
   SageMaker job per run (eval before, train, eval after). Run 1 submitted
   2026-11-29: `run1-l0-qwen3-1-7b-20261129-183330`, ml.g5.4xlarge, 8 h cap.
   Run 1 result (stopped after 6 steps, ~2.75 h billed, ~$5.60; the
   smoke job added ~$2): base Qwen3-1.7B at L0, greedy, 117 eval tasks:
   valid 4/117 (3.4%), score on valid 0.43. Failures: 77 illegal moves
   (invents lines instead of copying the engine's), 21 copied the
   template's "..." placeholder into a line, 15 wrong structure. GRPO
   steps took ~270 s (HF generation; 150 steps would be ~11 h); only ~1
   group in 4 had any reward variance. The job then hung at step 7 with
   GPU and CPU idle for 2 h (cause unknown; not the earlier fork hang).
   Outputs: s3://sagemaker-us-east-1-<acct>/chess-coach/runs/<job>/,
   local copy in runs/run1-sagemaker/ (gitignored).
   Next (run 2): remove "..." from the template's example lines; SFT warm
   start on oracle answers (train split) before GRPO; vLLM for
   generation; a watchdog with stack dumps and per-batch reward timeouts
   so a hang fails fast instead of billing; max_completion_length 1024.
   Run 2 code built 2026-11-30 (`rl/configs/run2.yaml`): eval base ->
   SFT warm start (40 steps, completion-only loss on oracle answers) ->
   eval -> GRPO 100 steps with vLLM colocate -> eval. Watchdog (20 min
   without progress: stack dump, kill children, exit 3) and per-batch
   reward timeouts. SFT on the Mac made no step in 20 minutes (the
   watchdog stopped it); smoke-test on SageMaker instead.
   SageMaker smoke passed end to end on 2026-12-01
   (`run2-...-smoke-20261130-192229`, 527 s) after three fixes, each
   found by a failed smoke job: the image's flash-attn is built for
   torch 2.10 and breaks under vLLM's torch 2.14 (uninstalled in
   `sagemaker_entry.py`); inductor's compile-worker pool was closed
   when vLLM compiled (`TORCHINDUCTOR_COMPILE_THREADS=1`); the scorer
   pool hung at close (workers are now killed). Smoke jobs cost ~$3.
   Run 2 result (`run2-l0-qwen3-1-7b-sft-grpo-20261130-231938`, 3.3 h,
   ~$6.80; a first attempt died starting vLLM, fixed by
   `vllm_max_model_length: 4096`). Held-out 117 tasks, greedy:
   | stage | valid | score on valid | mean |
   | base (fixed template) | 23% | 0.55 | 0.13 |
   | after SFT (40 steps) | 56% | 0.82 | 0.45 |
   | after GRPO (100 steps) | 97% | 0.84 | 0.81 |
   GRPO steps ~95 s with vLLM; groups with zero reward variance 0-25%.
   Outputs in runs/run2-sagemaker/ (gitignored).
   The valid-rate gain is real (legal, well-formed answers). Most of the
   rest is reward hacking: GRPO collapsed to a safe template. All 113
   valid answers: themes [] (tagger empty on 60% of tasks scores 1.0),
   mistake_type always missed_threat, why_better always
   refutation_fails, 2-move lines, material claimed 0 in 106/113 (the
   oracle: 48/113). Example: "after Qd2 Qxc3 White is up 0 points" when
   Qxc3 Qxc3 wins the queen. Cause: `LineCheck.score` gives half credit
   for any valid demonstration and splits the rest over material, mate
   (nearly always trivially right), assessment and quiet, so a false
   material claim costs ~1/8 of a component while one illegal move zeroes
   the answer. Prose is now a template with these false numbers in it
   (`prose_grounded` only checks moves). Fixing the scoring is the
   owner's call (docs/design.md) before run 3.
   Checker bug found by run 2, fixed: `why_better.line: []` crashed
   `_why_better`; the schema now rejects an empty refutation line.
   Gotchas found on the way:
   - If the trainer dies, orphaned pool workers keep its stdout pipe
     open (locally 45 minutes). The watchdog now kills its children.
   - Stockfish worker pools must close their engines (python-chess runs a
     non-daemon thread) and must be spawned, not forked, once CUDA is up;
     the first cloud smoke job hung at exit for an hour. See `rl/pool.py`.
   - SageMaker job names allow only letters, digits and hyphens.
   - The AWS account allows one ml.g5.4xlarge training job at a time.
   - vLLM 0.34 pins torch 2.14 / transformers <5.23; run 1 uses plain HF
     generation on the stock PyTorch 2.10 image instead.
   - The Mac is too slow for full-length generation with the 1.7B model
     (an hour for 4 answers); use it only for smoke tests.

Not yet decided or done: an API key from the Claude Console for judge
calibration and warm-start data; ARM support for the task images.
