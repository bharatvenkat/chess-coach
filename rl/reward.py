"""The RL reward: the Harbor verifier's checker, applied to a model's reply.

One checker for training and evaluation (docs/design.md): this module only
pulls the JSON object out of the reply and calls `Checker.verify`. Scoring
runs in a pool of processes, each with its own pinned Stockfish.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

from coach.checker import Checker, Task
from rl import pool

_FENCE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)

_checker: Checker | None = None


def extract_answer(reply: str) -> str:
    """The answer JSON from a reply: a fenced block if there is one, else
    the span from the first "{" to the last "}". Anything else is left for
    the checker's format gate to reject."""
    reply = _THINK.sub("", reply)
    fenced = _FENCE.search(reply)
    if fenced:
        return fenced.group(1)
    start, end = reply.find("{"), reply.rfind("}")
    return reply[start : end + 1] if 0 <= start < end else reply


@dataclass
class Score:
    total: float
    valid: bool
    gate: str | None
    components: dict


def _init(engine) -> None:
    global _checker
    _checker = Checker(engine)


def _score_one(args: tuple[str, str]) -> Score:
    task_json, reply = args
    report = _checker.verify(Task.from_json(task_json), extract_answer(reply))
    return Score(total=report.total, valid=report.gate is None, gate=report.gate, components=dict(report.components))


class Scorer:
    """A pool of checker processes. Use as a context manager."""

    def __init__(self, workers: int | None = None):
        self.workers = workers or max(1, (os.cpu_count() or 2) - 2)
        self._pool = pool.engine_pool(self.workers, extra=_init)

    def score(self, tasks: list[str], replies: list[str]) -> list[Score]:
        return list(self._pool.map(_score_one, zip(tasks, replies)))

    def close(self) -> None:
        self._pool.shutdown()

    def __enter__(self) -> "Scorer":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def summarize(scores: list[Score]) -> dict:
    """The two headline numbers (CLAUDE.md): valid-answer rate, and the
    score on valid answers; plus the plain mean and per-component means."""
    valid = [s for s in scores if s.valid]
    out = {
        "n": len(scores),
        "valid_rate": len(valid) / len(scores) if scores else 0.0,
        "score_on_valid": sum(s.total for s in valid) / len(valid) if valid else 0.0,
        "mean": sum(s.total for s in scores) / len(scores) if scores else 0.0,
    }
    if valid:
        for key in valid[0].components:
            out[f"component/{key}"] = sum(s.components[key] for s in valid) / len(valid)
    return out


if __name__ == "__main__":
    # Smoke test: the oracle answers of a few tasks must score 1.0.
    import sys
    from pathlib import Path

    names = sys.argv[1:] or ["explain-55cb6591-31"]
    root = Path(__file__).resolve().parent.parent / "tasks"
    tasks = [(root / n / "tests" / "task.json").read_text() for n in names]
    replies = ["Here you go:\n```json\n" + (root / n / "solution" / "answer.json").read_text() + "\n```" for n in names]
    with Scorer(workers=2) as scorer:
        scores = scorer.score(tasks, replies)
    print(json.dumps(summarize(scores), indent=2))
