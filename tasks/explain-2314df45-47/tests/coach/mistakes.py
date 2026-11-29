"""Mistake types, assigned by rules ("labeling functions") over engine output.

These labels are heuristic. They are scored against the domain expert's
hand labels before being trusted, and carry a low weight in the reward.
"""

from __future__ import annotations

from typing import Callable

import chess

PASS_TEST_MARGIN = 0.10

WinProb = Callable[[chess.Board, chess.Color], float]


def classify_mistake(
    board: chess.Board,
    played: chess.Move,
    punish: chess.Move | None,
    shape: str,
    win_prob: WinProb,
) -> str:
    """`board` is the position before the mistake. `punish` is the engine's
    best reply to the played move. `win_prob(board, color)` evaluates a
    position for `color`."""
    if shape == "missed_win" or punish is None:
        return "missed_win"

    player = board.turn
    after = board.copy()
    after.push(played)

    # Pass test: if the punishing move works just as well when the player
    # skips their turn, the threat was already there and was ignored.
    if not board.is_check():
        passed = board.copy()
        passed.push(chess.Move.null())
        if punish in passed.legal_moves:
            real = after.copy()
            real.push(punish)
            passed.push(punish)
            if win_prob(passed, player) <= win_prob(real, player) + PASS_TEST_MARGIN:
                return "missed_threat"

    if board.is_capture(played):
        return "miscalculated_capture"
    if after.is_capture(punish) and punish.to_square == played.to_square:
        return "hung_piece"
    if after.is_capture(punish):
        target = punish.to_square
        defended_before = played.from_square in board.attackers(player, target)
        defended_after = played.to_square in after.attackers(player, target)
        if defended_before and not defended_after:
            return "removed_defender"
    return "walked_into_tactic"
