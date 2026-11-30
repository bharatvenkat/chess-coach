"""Generate answers on the held-out split and score them with the checker.

Usage: python -m rl.evaluate --model Qwen/Qwen3-1.7B [--adapter DIR] [--n 20] [--out DIR]

Reports the two headline numbers (valid-answer rate, score on valid
answers) and writes every reply with its score, for reading by hand.
Greedy decoding, so before/after comparisons are not sampling noise.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path

import torch

from rl.reward import Scorer, summarize
from rl.watchdog import NULL

ROOT = Path(__file__).resolve().parent.parent


def load_rows(path: Path, split: str, n: int | None = None) -> list[dict]:
    rows = [r for r in map(json.loads, path.open()) if r["split"] == split]
    return rows[:n] if n else rows


def device_and_dtype() -> tuple[str, torch.dtype]:
    if torch.cuda.is_available():
        return "cuda", torch.bfloat16
    if torch.backends.mps.is_available():
        return "mps", torch.float32
    return "cpu", torch.float32


def chat_text(tokenizer, prompt: str) -> str:
    return tokenizer.apply_chat_template(
        [{"role": "user", "content": prompt}],
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=False,
    )


@torch.no_grad()
def generate(model, tokenizer, prompts: list[str], max_new_tokens: int, batch_size: int, watchdog=NULL) -> list[str]:
    """Greedy replies, in order."""
    was_training = model.training
    model.eval()
    tokenizer.padding_side = "left"
    replies = []
    for i in range(0, len(prompts), batch_size):
        texts = [chat_text(tokenizer, p) for p in prompts[i : i + batch_size]]
        enc = tokenizer(texts, return_tensors="pt", padding=True).to(model.device)
        out = model.generate(
            **enc,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            use_cache=True,
        )
        replies += tokenizer.batch_decode(out[:, enc["input_ids"].shape[1] :], skip_special_tokens=True)
        print(f"  generated {min(i + batch_size, len(prompts))}/{len(prompts)}", flush=True)
        watchdog.beat("eval generation")
    if was_training:
        model.train()
    return replies


def evaluate(model, tokenizer, rows: list[dict], scorer: Scorer, max_new_tokens: int, batch_size: int, out: Path | None, tag: str, watchdog=NULL) -> dict:
    t0 = time.time()
    replies = generate(model, tokenizer, [r["prompt"] for r in rows], max_new_tokens, batch_size, watchdog)
    watchdog.beat("eval scoring")
    scores = scorer.score([r["task"] for r in rows], replies)
    watchdog.beat("eval scored")
    metrics = summarize(scores) | {"seconds": round(time.time() - t0, 1)}
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / f"eval_{tag}.json").write_text(json.dumps(metrics, indent=2) + "\n")
        with (out / f"eval_{tag}_samples.jsonl").open("w") as f:
            for row, reply, score in zip(rows, replies, scores):
                f.write(json.dumps({"id": row["id"], "name": row["name"], "reply": reply} | asdict(score)) + "\n")
    print(f"[eval {tag}] " + json.dumps(metrics), flush=True)
    return metrics


def main() -> None:
    from transformers import AutoModelForCausalLM, AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True)
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "rl" / "L0.jsonl")
    parser.add_argument("--split", default="eval")
    parser.add_argument("--n", type=int)
    parser.add_argument("--max-new-tokens", type=int, default=1536)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--tag", default="model")
    args = parser.parse_args()

    device, dtype = device_and_dtype()
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(args.model, dtype=dtype).to(device)
    if args.adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, args.adapter)
    rows = load_rows(args.data, args.split, args.n)
    with Scorer(args.workers) as scorer:
        evaluate(model, tokenizer, rows, scorer, args.max_new_tokens, args.batch_size, args.out, args.tag)


if __name__ == "__main__":
    main()
