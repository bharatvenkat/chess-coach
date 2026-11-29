"""Tactical themes, assigned by Lichess's rule-based puzzle tagger.

The tagger (AGPL-3.0) is not part of this repository. It is fetched by
scripts/install_tagger.sh, or baked into the verifier image.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import chess
import chess.pgn

from coach.taxonomy import THEMES

_DEFAULT_DIR = Path(__file__).resolve().parent.parent / ".tools" / "lichess-puzzler" / "tagger"
_modules = None


def _load():
    global _modules
    if _modules is None:
        path = Path(os.environ.get("COACH_TAGGER_DIR", _DEFAULT_DIR))
        if not (path / "cook.py").exists():
            raise FileNotFoundError(f"Lichess tagger not found at {path}. Run scripts/install_tagger.sh")
        sys.path.insert(0, str(path))
        try:
            _modules = (importlib.import_module("cook"), importlib.import_module("model"))
        finally:
            sys.path.remove(str(path))
    return _modules


def tag_line(before: chess.Board, line: list[chess.Move]) -> set[str]:
    """Themes of a tactic, in Lichess's puzzle convention.

    `line[0]` is the move that allows the tactic, played from `before`.
    After it the solver and the defender alternate, solver first.
    """
    if len(line) < 2:
        return set()
    moves = line if len(line) % 2 == 0 else line[:-1]  # end on a solver move
    cook, model = _load()
    game = chess.pgn.Game.from_board(chess.Board(before.fen()))
    node = game
    for move in moves:
        node = node.add_main_variation(move)
    try:
        tags = cook.cook(model.Puzzle("moment", game, 999))
    except Exception:  # the tagger assumes puzzle-shaped lines; odd lines get no themes
        return set()
    return set(tags) & set(THEMES)
