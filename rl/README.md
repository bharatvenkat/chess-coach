# RL training

GRPO with LoRA on the chess-coach reward. The reward is the Harbor
verifier's own checker (`coach.checker`), so training and evaluation
cannot drift apart. No LLM judge in the loop.

## Pieces

| File | What it does |
|---|---|
| `prompts.py` | L0 prompt: the game, engine analysis pre-run with the `analyze` tool's own renderer, then the Harbor instruction's answer rules (same template) |
| `build_dataset.py` | `data/rl/L0.jsonl` from `tasks/`: prompt + hidden task per row, split train/eval by game (15% eval) |
| `pool.py` | Process pool where each worker owns one Stockfish (and closes it, or the pool hangs at exit) |
| `reward.py` | Pull the JSON out of a reply, score it with `Checker.verify`; `summarize` gives valid-answer rate and score on valid answers |
| `evaluate.py` | Greedy generation on the eval split, scored; writes every reply with its score |
| `train.py` | One job: eval before, GRPO, eval after, save adapter, metrics and replies |
| `launch.py` | Submit `train.py` as a SageMaker training job (plain boto3, every setting visible) |
| `sagemaker_entry.py` | In the container: install Stockfish and the tagger, run `rl.train` |
| `configs/*.yaml` | One file per run |

## Use

```bash
uv sync --group rl
```

```bash
uv run python -m rl.build_dataset
```

```bash
uv run python -m rl.train --config rl/configs/run1.yaml --smoke
```

```bash
uv run python -m rl.launch --config rl/configs/run1.yaml --dry-run
```

`--smoke` swaps in Qwen3-0.6B, 2 steps and short answers: it only checks
that nothing crashes. Local outputs go to `runs/<name>/` (gitignored); job
outputs go to `s3://sagemaker-us-east-1-<account>/chess-coach/runs/<job>/`.

## Plan

1. Baselines at L0: base model, then after training (two numbers each:
   valid-answer rate, score on valid answers).
2. Warm start if the base model rarely produces a valid answer (a GRPO
   group where every sample scores the same teaches nothing).
3. GRPO with the programmatic reward only.
4. Evaluate on held-out moments; later add the calibrated judge, frontier
   models at L0, and higher analysis levels (L1+ need the engine as a tool
   during rollouts; TRL's `tools` / `environment_factory` support it).

Model: Qwen3-1.7B (text-only, Apache-2.0), LoRA on all linear layers.
Hardware: one `ml.g5.4xlarge` (A10G 24 GB, 16 vCPUs for the Stockfish
reward). The launcher uses the shell's `AWS_PROFILE` and finds the
account's `AmazonSageMaker-ExecutionRole-*` itself.

Train only on tasks where the current model sometimes succeeds and
sometimes fails. A group where every sample gets the same reward teaches
GRPO nothing.
