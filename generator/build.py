"""Turn mined moments into Harbor task folders.

Usage:
  python -m generator.build --id GAME_UUID:PLY [--id ...] --out tasks

Each task folder is self-contained: it carries a copy of the `coach`
package for its verifier and its `analyze` tool. A moment only becomes a
task if the oracle answer scores 1.0 against the verifier.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import chess
import chess.pgn

from coach.checker import Checker, Task
from coach.engine import Engine
from coach.oracle import build_answer, reference_labels

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = Path(__file__).resolve().parent / "template"
COACH = ROOT / "coach"
ENV_MODULES = ("__init__.py", "engine.py", "lines.py", "tool.py")  # what the agent's tool needs
VERIFIER_SKIP = {"chesscom.py", "mine.py", "tool.py", "oracle.py"}


def make_task(checker: Checker, moment: dict, game: dict) -> Task:
    ply = moment["ply"]
    board = chess.Board(game["start_fen"])
    for uci in game["moves"][:ply]:
        board.push_uci(uci)
    played = board.parse_san(moment["played"])
    return Task(
        id=moment["id"],
        start_fen=game["start_fen"],
        history=tuple(game["moves"][:ply]),
        played=moment["played"],
        shape=moment["shape"],
        mistake_type=reference_labels(checker, board, played, moment["shape"]),
        player_rating=moment["mover_rating"],
    )


def game_pgn(task: Task) -> str:
    """The game up to and including the mistake. No comments, clocks or names."""
    board = task.board()
    game = chess.pgn.Game.from_board(board)
    game.headers.clear()
    if task.start_fen != chess.STARTING_FEN:
        game.headers["FEN"], game.headers["SetUp"] = task.start_fen, "1"
    game.end().add_main_variation(board.parse_san(task.played))
    game.headers["Result"] = "*"
    return str(game) + "\n"


def task_name(moment_id: str) -> str:
    uuid, ply = moment_id.split(":")
    return f"explain-{uuid[:8]}-{ply}"


def write_task(task: Task, answer_json: str, out: Path) -> Path:
    board = task.board()
    side = "White" if board.turn == chess.WHITE else "Black"
    name = task_name(task.id)
    dest = out / name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(TEMPLATE, dest, ignore=shutil.ignore_patterns("install_*.py", "__pycache__"))

    rating = round((task.player_rating or 1700) / 50) * 50
    fields = {
        "name": name,
        "side": side,
        "move_number": board.fullmove_number,
        "played": task.played,
        "rating": rating,
    }
    for rel in ("task.toml", "instruction.md"):
        path = dest / rel
        path.write_text(path.read_text().format(**fields))

    env, tests = dest / "environment", dest / "tests"
    public = {
        "fen": board.fen(),
        "side": side.lower(),
        "move_number": board.fullmove_number,
        "played": task.played,
        "rating": rating,
    }
    (env / "task.json").write_text(json.dumps(public, indent=2) + "\n")
    (env / "game.pgn").write_text(game_pgn(task))
    (env / "coach").mkdir()
    for module in ENV_MODULES:
        shutil.copy(COACH / module, env / "coach" / module)
    shutil.copy(TEMPLATE / "install_engine.py", env)

    (tests / "task.json").write_text(task.to_json() + "\n")
    shutil.copytree(
        COACH, tests / "coach",
        ignore=lambda _dir, names: [n for n in names if n in VERIFIER_SKIP or n == "__pycache__"],
    )
    shutil.copy(TEMPLATE / "install_engine.py", tests)
    shutil.copy(TEMPLATE / "install_tagger.py", tests)

    (dest / "solution" / "answer.json").write_text(answer_json + "\n")
    for script in (dest / "solution" / "solve.sh", tests / "test.sh"):
        script.chmod(0o755)
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", action="append", required=True, help="moment id, GAME_UUID:PLY")
    parser.add_argument("--mined", type=Path, default=ROOT / "data" / "mined")
    parser.add_argument("--out", type=Path, default=ROOT / "tasks")
    args = parser.parse_args()

    moments = {m["id"]: m for m in map(json.loads, (args.mined / "moments.jsonl").open())}
    games = {g["uuid"]: g for g in map(json.loads, (args.mined / "games.jsonl").open())}
    built = dropped = 0
    with Engine() as engine:
        checker = Checker(engine)
        for moment_id in args.id:
            moment = moments[moment_id]
            if moment["category"] != "tactical":
                print(f"{moment_id}: skipped, not a tactical moment", file=sys.stderr)
                dropped += 1
                continue
            task = make_task(checker, moment, games[moment["game"]])
            answer = build_answer(checker, task).model_dump_json(indent=2)
            report = checker.verify(task, answer)
            if report.total < 1.0:
                weak = {k: v for k, v in report.components.items() if v < 1.0}
                print(f"{moment_id}: dropped, oracle scores {report.total} {report.gate or weak}", file=sys.stderr)
                # A task built earlier must not outlive a moment that no longer passes.
                stale = args.out / task_name(moment_id)
                if stale.is_dir():
                    shutil.rmtree(stale)
                dropped += 1
                continue
            dest = write_task(task, answer, args.out)
            print(f"{moment_id}: {dest} ({task.shape}, {task.mistake_type})")
            built += 1
    print(f"built {built}, dropped {dropped}", file=sys.stderr)


if __name__ == "__main__":
    main()
