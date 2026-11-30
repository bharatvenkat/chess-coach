"""The RL reward: the Harbor verifier's checker, applied to a model's reply.

One checker for training and evaluation (docs/design.md): this module only
pulls the JSON object out of the reply and calls `Checker.verify`. Scoring
runs in a pool of processes, each with its own pinned Stockfish.
"""

from __future__ import annotations

import json
import os
import re
import sys
import traceback
from concurrent.futures import wait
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


TIMEOUT = Score(total=0.0, valid=False, gate="timeout: scoring did not finish", components={})


class Scorer:
    """A pool of checker processes. Use as a context manager.

    A batch that does not finish within `batch_timeout` seconds does not
    block training: unfinished answers score 0, their inputs are appended
    to `stuck_log` for reproduction, and the pool is replaced."""

    def __init__(self, workers: int | None = None, batch_timeout: float = 600.0, stuck_log=None):
        self.workers = workers or max(1, (os.cpu_count() or 2) - 2)
        self.batch_timeout = batch_timeout
        self.stuck_log = stuck_log
        self._pool = pool.engine_pool(self.workers, extra=_init)

    def score(self, tasks: list[str], replies: list[str]) -> list[Score]:
        futures = [self._pool.submit(_score_one, (t, r)) for t, r in zip(tasks, replies)]
        done, pending = wait(futures, timeout=self.batch_timeout)
        results, failed = [], []
        for f, t, r in zip(futures, tasks, replies):
            if f in pending:
                results.append(TIMEOUT)
                failed.append((t, r))
                continue
            try:
                results.append(f.result())
            except Exception as exc:  # a dead worker (BrokenProcessPool) or a checker crash
                results.append(Score(total=0.0, valid=False, gate=f"scoring error: {type(exc).__name__}", components={}))
                failed.append((t, r))
        if failed:
            self._log_stuck(failed)
            self._restart()
        return results

    def _log_stuck(self, items) -> None:
        print(f"[reward] {len(items)} answers timed out (>{self.batch_timeout:.0f}s) or failed scoring; restarting the pool", flush=True)
        if self.stuck_log is not None:
            with open(self.stuck_log, "a") as f:
                for task, reply in items:
                    f.write(json.dumps({"task": task, "reply": reply}) + "\n")

    def _restart(self) -> None:
        self.close()
        self._pool = pool.engine_pool(self.workers, extra=_init)

    def close(self) -> None:
        """Kill the workers rather than wait for them: they hold no state,
        and a graceful shutdown hung on SageMaker (workers stuck at exit on
        python-chess's engine thread). Each Stockfish exits when its
        worker's pipe closes."""
        for proc in list((getattr(self._pool, "_processes", None) or {}).values()):
            proc.kill()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def __enter__(self) -> "Scorer":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc is not None:  # print it now, in case anything below hangs
            traceback.print_exception(exc_type, exc, tb)
            sys.stderr.flush()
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
