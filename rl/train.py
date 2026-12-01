"""Warm start + GRPO with LoRA on the chess-coach reward, at analysis level L0.

Usage:
  python -m rl.train --config rl/configs/run2.yaml           # the real run (GPU)
  python -m rl.train --config rl/configs/run2.yaml --smoke   # tiny model, a few steps, CPU/MPS

One job does everything, so a run is one artifact to review:
  1. evaluate the base model on the held-out split
  2. optional SFT warm start on the oracle answers of the train split
     (completion-only loss), then evaluate again
  3. GRPO on the train split, reward = the Harbor verifier's checker
  4. evaluate again, save the LoRA adapter, metrics and every eval reply

A watchdog kills the job if nothing makes progress for `watchdog_minutes`
(run 1 hung for two hours). On SageMaker, outputs go to /opt/ml/model
(adapter) and /opt/ml/output/data (metrics, replies, logs).
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import time
from pathlib import Path

import yaml

from rl.evaluate import chat_text, device_and_dtype, evaluate, load_rows
from rl.reward import Scorer, summarize
from rl.watchdog import Watchdog

ROOT = Path(__file__).resolve().parent.parent

SMOKE = {
    "model": "Qwen/Qwen3-0.6B",
    "sft_steps": 2,
    "sft_max_length": 3072,
    "max_steps": 2,
    "num_generations": 2,
    "per_device_train_batch_size": 2,
    "gradient_accumulation_steps": 1,
    "max_completion_length": 128,
    "eval_n": 2,
    "eval_max_new_tokens": 128,
    "eval_batch_size": 2,
    "train_n": 8,
    "reward_workers": 2,
    "gradient_checkpointing": True,
}


def output_dirs(name: str) -> tuple[Path, Path]:
    if "SM_MODEL_DIR" in os.environ:
        return Path(os.environ["SM_MODEL_DIR"]), Path(os.environ.get("SM_OUTPUT_DATA_DIR", "/opt/ml/output/data"))
    run = ROOT / "runs" / name
    return run / "adapter", run


def make_reward(scorer: Scorer, dog: Watchdog):
    def chess_reward(prompts, completions, task, log_metric=None, **_):
        dog.beat("reward")
        replies = [c[-1]["content"] if isinstance(c, list) else c for c in completions]
        scores = scorer.score(list(task), replies)
        dog.beat("reward done")
        if log_metric is not None:
            for key, value in summarize(scores).items():
                if key != "n":
                    log_metric(f"chess/{key}", value)
            log_metric("chess/timeouts", sum(s.gate is not None and s.gate.startswith("timeout") for s in scores))
        return [s.total for s in scores]

    chess_reward.__name__ = "chess_reward"
    return chess_reward


def heartbeat_callback(dog: Watchdog):
    from transformers import TrainerCallback

    class Heartbeat(TrainerCallback):
        def on_step_end(self, args, state, control, **kw):
            dog.beat(f"step {state.global_step}")

        def on_log(self, args, state, control, logs=None, **kw):
            dog.beat(f"log at step {state.global_step}")

    return Heartbeat()


def free_gpu() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


def warm_start(model, tokenizer, rows: list[dict], cfg: dict, out_dir: Path, dog: Watchdog, on_gpu: bool):
    """SFT on the oracle answers. The prompt is rendered exactly as at
    generation time (chat template, thinking off), and only the answer
    tokens carry loss."""
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer

    ds = Dataset.from_list(
        [{"prompt": chat_text(tokenizer, r["prompt"]), "completion": r["reference"]} for r in rows]
    )
    args = SFTConfig(
        output_dir=str(out_dir / "sft"),
        max_steps=cfg["sft_steps"],
        learning_rate=cfg.get("sft_learning_rate", 1e-4),
        lr_scheduler_type="cosine",
        warmup_steps=cfg.get("sft_warmup_steps", 0),
        per_device_train_batch_size=cfg.get("sft_batch_size", 2),
        gradient_accumulation_steps=cfg.get("sft_gradient_accumulation_steps", 1),
        max_length=cfg.get("sft_max_length", 4096),
        completion_only_loss=True,
        gradient_checkpointing=cfg.get("gradient_checkpointing", on_gpu),
        bf16=on_gpu,
        logging_steps=1,
        save_strategy="no",
        report_to="none",
        seed=cfg.get("seed", 0),
    )
    trainer = SFTTrainer(model=model, args=args, train_dataset=ds, processing_class=tokenizer, callbacks=[heartbeat_callback(dog)])
    sample = trainer.train_dataset[0]
    shown = [t for t, label in zip(sample["input_ids"], sample["labels"]) if label != -100][-8:]
    print(f"[sft] example completion ends with: {tokenizer.decode(shown)!r}", flush=True)
    t0 = time.time()
    trainer.train()
    (out_dir / "sft_log.json").write_text(json.dumps(trainer.state.log_history, indent=1) + "\n")
    model = trainer.model
    del trainer
    free_gpu()
    return model, round(time.time() - t0, 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="tiny model and a few steps, to catch crashes locally")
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
    dog = Watchdog(cfg.get("watchdog_minutes", 20) * 60)

    from datasets import Dataset
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import GRPOConfig, GRPOTrainer

    device, dtype = device_and_dtype()
    on_gpu = device == "cuda"
    data = ROOT / cfg["data"]
    train_rows = load_rows(data, "train", cfg.get("train_n"))
    eval_rows = load_rows(data, "eval", cfg.get("eval_n"))
    print(f"device={device} dtype={dtype} train={len(train_rows)} eval={len(eval_rows)}", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(cfg["model"])
    base = AutoModelForCausalLM.from_pretrained(cfg["model"], dtype=dtype).to(device)
    lora = LoraConfig(
        r=cfg["lora_r"],
        lora_alpha=cfg["lora_alpha"],
        lora_dropout=cfg.get("lora_dropout", 0.05),
        target_modules="all-linear",
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(base, lora)  # LoRA starts as a no-op (B = 0)
    model.print_trainable_parameters()

    summary: dict = {}
    eval_kw = dict(
        max_new_tokens=cfg.get("eval_max_new_tokens", cfg["max_completion_length"]),
        batch_size=cfg.get("eval_batch_size", 8),
        out=out_dir,
        watchdog=dog,
    )
    with Scorer(cfg.get("reward_workers"), batch_timeout=cfg.get("reward_timeout_seconds", 600), stuck_log=out_dir / "stuck.jsonl") as scorer:
        if not args.skip_eval:
            summary["base"] = evaluate(model, tokenizer, eval_rows, scorer, tag="base", **eval_kw)

        if cfg.get("sft_steps"):
            model, summary["sft_seconds"] = warm_start(model, tokenizer, train_rows, cfg, out_dir, dog, on_gpu)
            if not args.skip_eval:
                summary["after_sft"] = evaluate(model, tokenizer, eval_rows, scorer, tag="after_sft", **eval_kw)
            (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

        if cfg.get("max_steps"):
            train_ds = Dataset.from_list(
                [{"prompt": [{"role": "user", "content": r["prompt"]}], "task": r["task"], "id": r["id"]} for r in train_rows]
            )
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
                # Qwen3's default context (40,960) does not fit vLLM's share of
                # the GPU; prompts are <= 2,937 tokens, answers <= 1,024.
                vllm_max_model_length=cfg.get("vllm_max_model_length", 4096),
                gradient_checkpointing=cfg.get("gradient_checkpointing", on_gpu),
                logging_steps=1,
                save_steps=cfg.get("save_steps", 50),
                save_total_limit=2,
                log_completions=True,
                num_completions_to_print=1,
                report_to="none",
                seed=cfg.get("seed", 0),
            )
            trainer = GRPOTrainer(
                model=model,
                reward_funcs=make_reward(scorer, dog),
                args=grpo,
                train_dataset=train_ds,
                processing_class=tokenizer,
                callbacks=[heartbeat_callback(dog)],
            )
            t0 = time.time()
            trainer.train()
            summary["grpo_seconds"] = round(time.time() - t0, 1)
            (out_dir / "train_log.json").write_text(json.dumps(trainer.state.log_history, indent=1) + "\n")
            model = trainer.model

        # Save before anything else can go wrong (the pool closes after this).
        model.save_pretrained(str(model_dir))
        tokenizer.save_pretrained(str(model_dir))
        print(f"adapter saved to {model_dir}", flush=True)

        if not args.skip_eval and cfg.get("max_steps"):
            summary["after_grpo"] = evaluate(model, tokenizer, eval_rows, scorer, tag="after_grpo", **eval_kw)
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print("[summary] " + json.dumps(summary), flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
    # Everything is written. Exit hard so no leftover non-daemon thread
    # (engine, tokenizer, trainer) can keep a paid instance alive.
    os._exit(0)
