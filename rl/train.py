"""GRPO with LoRA on the chess-coach reward, at analysis level L0.

Usage:
  python -m rl.train --config rl/configs/run1.yaml           # the real run (GPU)
  python -m rl.train --config rl/configs/run1.yaml --smoke   # tiny model, 2 steps, CPU/MPS

One job does everything, so a run is one artifact to review:
  1. evaluate the model before training on the held-out split
  2. GRPO on the train split, reward = the Harbor verifier's checker
  3. evaluate again, save the LoRA adapter, metrics and every eval reply

On SageMaker, outputs go to /opt/ml/model (adapter) and /opt/ml/output/data
(metrics, samples, logs), which SageMaker uploads to S3 when the job ends.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import yaml

from rl.evaluate import device_and_dtype, evaluate, load_rows
from rl.reward import Scorer, summarize

ROOT = Path(__file__).resolve().parent.parent

SMOKE = {
    "model": "Qwen/Qwen3-0.6B",
    "max_steps": 2,
    "num_generations": 2,
    "per_device_train_batch_size": 2,
    "gradient_accumulation_steps": 1,
    "max_completion_length": 128,
    "eval_n": 2,
    "eval_max_new_tokens": 128,
    "eval_batch_size": 2,
    "train_n": 8,
    "use_vllm": False,
    "reward_workers": 2,
    "gradient_checkpointing": True,
}


def output_dirs(name: str) -> tuple[Path, Path]:
    if "SM_MODEL_DIR" in os.environ:
        return Path(os.environ["SM_MODEL_DIR"]), Path(os.environ.get("SM_OUTPUT_DATA_DIR", "/opt/ml/output/data"))
    run = ROOT / "runs" / name
    return run / "adapter", run


def make_reward(scorer: Scorer):
    def chess_reward(prompts, completions, task, log_metric=None, **_):
        replies = [c[-1]["content"] if isinstance(c, list) else c for c in completions]
        scores = scorer.score(list(task), replies)
        if log_metric is not None:
            for key, value in summarize(scores).items():
                if key != "n":
                    log_metric(f"chess/{key}", value)
        return [s.total for s in scores]

    chess_reward.__name__ = "chess_reward"
    return chess_reward


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="tiny model and 2 steps, to catch crashes locally")
    parser.add_argument("--skip-eval", action="store_true")
    args = parser.parse_args()

    cfg = yaml.safe_load(args.config.read_text())
    if args.smoke:
        cfg |= SMOKE
        cfg["name"] = cfg["name"] + "-smoke"
    model_dir, out_dir = output_dirs(cfg["name"])
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "config.json").write_text(json.dumps(cfg, indent=2) + "\n")
    print("config:", json.dumps(cfg), flush=True)

    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoTokenizer
    from trl import GRPOConfig, GRPOTrainer

    device, dtype = device_and_dtype()
    data = ROOT / cfg["data"]
    train_rows = load_rows(data, "train", cfg.get("train_n"))
    eval_rows = load_rows(data, "eval", cfg.get("eval_n"))
    print(f"device={device} dtype={dtype} train={len(train_rows)} eval={len(eval_rows)}", flush=True)

    train_ds = Dataset.from_list(
        [{"prompt": [{"role": "user", "content": r["prompt"]}], "task": r["task"], "id": r["id"]} for r in train_rows]
    )
    tokenizer = AutoTokenizer.from_pretrained(cfg["model"])
    on_gpu = device == "cuda"
    grpo = GRPOConfig(
        output_dir=str(out_dir / "trainer"),
        max_steps=cfg["max_steps"],
        learning_rate=cfg["learning_rate"],
        lr_scheduler_type=cfg.get("lr_scheduler_type", "constant_with_warmup"),
        warmup_steps=cfg.get("warmup_steps", 0),
        per_device_train_batch_size=cfg["per_device_train_batch_size"],
        gradient_accumulation_steps=cfg["gradient_accumulation_steps"],
        num_generations=cfg["num_generations"],
        max_completion_length=cfg["max_completion_length"],
        temperature=cfg.get("temperature", 1.0),
        beta=cfg.get("beta", 0.0),
        chat_template_kwargs={"enable_thinking": False},
        bf16=on_gpu,
        use_vllm=on_gpu and cfg.get("use_vllm", False),
        vllm_mode="colocate",
        vllm_gpu_memory_utilization=cfg.get("vllm_gpu_memory_utilization", 0.35),
        gradient_checkpointing=cfg.get("gradient_checkpointing", on_gpu),
        logging_steps=1,
        save_steps=cfg.get("save_steps", 50),
        save_total_limit=2,
        log_completions=True,
        num_completions_to_print=1,
        report_to="none",
        seed=cfg.get("seed", 0),
        model_init_kwargs={"dtype": "bfloat16" if on_gpu else "float32"},
    )
    lora = LoraConfig(
        r=cfg["lora_r"],
        lora_alpha=cfg["lora_alpha"],
        lora_dropout=cfg.get("lora_dropout", 0.05),
        target_modules="all-linear",
        task_type="CAUSAL_LM",
    )

    with Scorer(cfg.get("reward_workers")) as scorer:
        trainer = GRPOTrainer(
            model=cfg["model"],
            reward_funcs=make_reward(scorer),
            args=grpo,
            train_dataset=train_ds,
            processing_class=tokenizer,
            peft_config=lora,
        )
        eval_kw = dict(
            max_new_tokens=cfg.get("eval_max_new_tokens", cfg["max_completion_length"]),
            batch_size=cfg.get("eval_batch_size", 8),
            out=out_dir,
        )
        if not args.skip_eval:
            # LoRA starts as a no-op (B = 0), so this is the base model.
            before = evaluate(trainer.model, tokenizer, eval_rows, scorer, tag="before", **eval_kw)

        t0 = time.time()
        trainer.train()
        train_seconds = time.time() - t0
        (out_dir / "train_log.json").write_text(json.dumps(trainer.state.log_history, indent=1) + "\n")

        # Save before anything else can go wrong (the pool closes after this).
        trainer.save_model(str(model_dir))
        print(f"adapter saved to {model_dir}", flush=True)

        if not args.skip_eval:
            after = evaluate(trainer.model, tokenizer, eval_rows, scorer, tag="after", **eval_kw)
            summary = {"before": before, "after": after, "train_seconds": round(train_seconds, 1)}
            (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
            print("[summary] " + json.dumps(summary), flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
    # Everything is written. Exit hard so no leftover non-daemon thread
    # (engine, tokenizer, trainer) can keep a paid instance alive.
    os._exit(0)
