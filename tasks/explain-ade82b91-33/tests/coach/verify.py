"""Verifier entry point: score an answer file against a task.

Usage: python -m coach.verify --task /tests/task.json --answer /app/answer.json --out /logs/verifier

Writes reward.txt (the total, 0..1) and report.json (the breakdown).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from coach.checker import Checker, Report, Task
from coach.engine import Engine


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--answer", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    task = Task.from_json(args.task.read_text())
    if args.answer.is_file():
        with Engine() as engine:
            report = Checker(engine).verify(task, args.answer.read_text())
    else:
        report = Report(gate=f"no answer file at {args.answer}")

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(report.to_json())
    (args.out / "reward.txt").write_text(f"{report.total}\n")
    print(report.to_json())


if __name__ == "__main__":
    main()
