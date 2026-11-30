"""Build the RL prompt set from the generated Harbor tasks.

Usage: python -m rl.build_dataset [--level L0] [--tasks tasks] [--out data/rl] [--workers 8]

Writes data/rl/<level>.jsonl, one row per task:
  id       moment id (GAME_UUID:PLY)
  name     task folder name
  split    "train" or "eval", by game, never by position (docs/design.md)
  prompt   the user message
  task     the hidden reference (tests/task.json), for the reward only
  reference  the oracle answer (solution/answer.json), for the SFT warm start only
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from rl import pool
from rl.prompts import l0_prompt

ROOT = Path(__file__).resolve().parent.parent
EVAL_PERCENT = 15

def split_of(moment_id: str) -> str:
    game = moment_id.split(":")[0]
    bucket = int(hashlib.sha256(game.encode()).hexdigest(), 16) % 100
    return "eval" if bucket < EVAL_PERCENT else "train"


def _row(task_dir: str) -> dict:
    d = Path(task_dir)
    hidden = (d / "tests" / "task.json").read_text()
    moment_id = json.loads(hidden)["id"]
    return {
        "id": moment_id,
        "name": d.name,
        "split": split_of(moment_id),
        "prompt": l0_prompt(d, pool.engine),
        "task": hidden,
        "reference": json.dumps(json.loads((d / "solution" / "answer.json").read_text()), indent=2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--level", default="L0", choices=["L0"])
    parser.add_argument("--tasks", type=Path, default=ROOT / "tasks")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "rl")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    dirs = sorted(str(d) for d in args.tasks.iterdir() if (d / "tests" / "task.json").is_file())
    with pool.engine_pool(args.workers) as workers:
        rows = list(workers.map(_row, dirs, chunksize=8))
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{args.level}.jsonl"
    with path.open("w") as f:
        for row in sorted(rows, key=lambda r: r["id"]):
            f.write(json.dumps(row) + "\n")
    n_eval = sum(r["split"] == "eval" for r in rows)
    print(f"{path}: {len(rows)} rows, {len(rows) - n_eval} train, {n_eval} eval")


if __name__ == "__main__":
    main()
