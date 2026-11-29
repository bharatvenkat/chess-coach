"""Counting material along a line."""

from __future__ import annotations

import chess

PIECE_VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
MATERIAL_SWING = 2  # pawns; smaller swings are not called tactical
MAX_EXTENSION = 6  # extra plies allowed to finish a capture sequence


def material(board: chess.Board, color: chess.Color) -> int:
    """Material balance in pawns from `color`'s point of view."""
    total = 0
    for piece_type, value in PIECE_VALUE.items():
        total += value * len(board.pieces(piece_type, color))
        total -= value * len(board.pieces(piece_type, not color))
    return total


def is_forcing(board: chess.Board, move: chess.Move) -> bool:
    """A capture, promotion or check, or any reply to check."""
    return (
        board.is_check()
        or board.is_capture(move)
        or move.promotion is not None
        or board.gives_check(move)
    )


def follow_forcing(board: chess.Board, moves, limit: int) -> chess.Board:
    """Play `moves` while they are forcing, at most `limit` plies.

    The first quiet move ends it: a sacrifice the engine finds after a
    quiet move is a new decision, not an exchange still in progress.
    """
    end = board.copy()
    for i, move in enumerate(moves):
        if i >= limit or not is_forcing(end, move):
            break
        end.push(move)
    return end


def follow(board: chess.Board, moves, horizon: int) -> chess.Board:
    """Play `moves` for `horizon` plies, then keep going while the line is
    still capturing, so material is not counted mid-exchange."""
    end = board.copy()
    for i, move in enumerate(moves):
        if i >= horizon + MAX_EXTENSION:
            break
        if i >= horizon and not end.is_capture(move):
            break
        end.push(move)
    return end
