"""The agent's engine tool.

Usage: analyze [--lines N] [MOVE ...]

MOVEs are played from the task position (the position before the mistake),
in SAN. With no moves, the task position itself is analysed.

  analyze                  the position before the mistake
  analyze Ng4              the position after 16...Ng4
  analyze Ng4 Qxc6+ Kd8    further down a line
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import chess

from coach.engine import Engine
from coach.lines import LineError, replay

TOOL_NODES = 200_000
SHOWN_PLIES = 8


def _score(line, board: chess.Board, player: chess.Color) -> str:
    own = board.turn == player
    win = line.win_prob if own else 1.0 - line.win_prob
    if line.mate is not None:
        mating_side = board.turn if line.mate > 0 else not board.turn
        if line.mate == 0:
            mating_side = not board.turn
            return f"checkmate, {chess.COLOR_NAMES[mating_side]} has won"
        return f"{chess.COLOR_NAMES[mating_side]} mates in {abs(line.mate)}"
    pawns = (line.cp if own else -line.cp) / 100
    return f"{win:.0%} win probability for {chess.COLOR_NAMES[player]} ({pawns:+.1f} pawns)"


def analysis_text(engine: Engine, start: chess.Board, moves: list[str], n_lines: int = 3) -> str:
    """What `analyze MOVE ...` prints, for `moves` played from `start`.
    Shared with the RL prompts, so both see the engine the same way."""
    player = start.turn
    positions = replay(start, moves)
    board = positions[-1] if positions else start
    out = [
        f"Position after: {' '.join(moves) or '(no moves: the position before the mistake)'}",
        f"FEN: {board.fen()}",
    ]
    if board.is_game_over():
        out.append(f"Game over: {board.result()} ({'checkmate' if board.is_checkmate() else 'draw'})")
        return "\n".join(out)
    out.append(f"{chess.COLOR_NAMES[board.turn].capitalize()} to move.")
    lines = engine.analyse(board, TOOL_NODES, multipv=n_lines)
    lines[0] = engine.extend(board, lines[0], SHOWN_PLIES, TOOL_NODES // 4)
    out.append(f"Evaluation: {_score(lines[0], board, player)}")
    out.append(f"Best moves for {chess.COLOR_NAMES[board.turn]}:")
    for rank, line in enumerate(lines, 1):
        out.append(f"  {rank}. {board.variation_san(line.pv[:SHOWN_PLIES])}")
        out.append(f"     {_score(line, board, player)}")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(prog="analyze", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("moves", nargs="*", metavar="MOVE")
    parser.add_argument("--lines", type=int, default=3, choices=range(1, 6), help="how many candidate moves to show (default 3)")
    args = parser.parse_args()

    task = json.loads(Path(os.environ.get("COACH_TASK", "/app/task.json")).read_text())
    start = chess.Board(task["fen"])
    with Engine() as engine:
        try:
            print(analysis_text(engine, start, args.moves, args.lines))
        except LineError as exc:
            sys.exit(f"cannot play that line from the task position: {exc}")


if __name__ == "__main__":
    main()
