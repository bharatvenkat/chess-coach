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
