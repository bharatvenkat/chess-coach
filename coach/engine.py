"""Pinned, deterministic Stockfish access.

Mining, the oracle and the verifier all go through this module so that the
same position always gets the same evaluation: one thread, a fixed node
budget, and a cleared hash table before every search.
"""

from __future__ import annotations

import math
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.engine

STOCKFISH_VERSION = "17.1"
MATE_CP = 100_000
_REPO_BINARY = Path(__file__).resolve().parent.parent / ".tools" / "stockfish" / "stockfish"


def find_stockfish() -> str:
    """Locate the engine: $COACH_STOCKFISH, then .tools/, then PATH."""
    candidates = [os.environ.get("COACH_STOCKFISH"), str(_REPO_BINARY), shutil.which("stockfish")]
    for path in candidates:
        if path and Path(path).exists():
            return path
    raise FileNotFoundError("Stockfish not found. Run scripts/install_stockfish.sh")


def win_prob(cp: int) -> float:
    """Win probability (0..1) for the side the centipawn score is given for.

    Logistic curve with the constant Lichess uses for its win% scale. It
    makes thresholds mean the same thing everywhere: 100cp matters at
    equality and barely at +8.
    """
    return 1.0 / (1.0 + math.exp(-0.00368208 * cp))


@dataclass(frozen=True)
class Line:
    """One engine line, scored from the point of view of the side to move."""

    cp: int
    mate: int | None
    pv: tuple[chess.Move, ...]

    @property
    def win_prob(self) -> float:
        return win_prob(self.cp)


class Engine:
    def __init__(self, path: str | None = None, hash_mb: int = 16):
        self._engine = chess.engine.SimpleEngine.popen_uci(path or find_stockfish())
        name = self._engine.id.get("name", "")
        if STOCKFISH_VERSION not in name:
            self._engine.quit()
            raise RuntimeError(f"Expected Stockfish {STOCKFISH_VERSION}, found {name!r}")
        self._engine.configure({"Threads": 1, "Hash": hash_mb})

    def analyse(self, board: chess.Board, nodes: int, multipv: int = 1) -> list[Line]:
        """Best `multipv` lines for the side to move, best first."""
        if board.is_game_over():
            cp = -MATE_CP if board.is_checkmate() else 0
            return [Line(cp=cp, mate=0 if board.is_checkmate() else None, pv=())]
        # The engine sees only the position, never the moves that led to it,
        # so a result depends on the FEN alone and can be cached by it.
        board = chess.Board(board.fen())
        # A fresh `game` object makes python-chess send ucinewgame, which
        # clears the hash table. Without it, results depend on what was
        # searched before.
        infos = self._engine.analyse(
            board, chess.engine.Limit(nodes=nodes), multipv=multipv, game=object()
        )
        lines = []
        for info in infos:
            score = info["score"].pov(board.turn)
            lines.append(
                Line(cp=score.score(mate_score=MATE_CP), mate=score.mate(), pv=tuple(info.get("pv", ())))
            )
        return lines

    def extend(self, board: chess.Board, line: Line, plies: int, nodes: int) -> Line:
        """Lengthen a line to at least `plies` moves by searching from its end.

        Stockfish often reports a principal variation cut off after one or
        two moves. Claims about where a line leads need the whole line.
        """
        pv = list(line.pv)
        end = board.copy()
        for move in pv:
            end.push(move)
        while len(pv) < plies and not end.is_game_over():
            more = self.analyse(end, nodes)[0].pv
            if not more:
                break
            for move in more:
                pv.append(move)
                end.push(move)
        return Line(cp=line.cp, mate=line.mate, pv=tuple(pv))

    def close(self) -> None:
        self._engine.quit()

    def __enter__(self) -> "Engine":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
