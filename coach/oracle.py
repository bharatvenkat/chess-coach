"""The oracle: builds a full-credit answer from engine output.

Lines are built one engine move at a time with the checker's own engine
settings, so the oracle and the verifier agree by construction. The prose
is templated. A task is only kept if its oracle answer scores 1.0.
"""

from __future__ import annotations

import chess

from coach import themes as themes_module
from coach.checker import Checker, Task, punisher_available
from coach.material import MATERIAL_SWING, material
from coach.mistakes import classify_mistake
from coach.schema import MAX_LINE_PLIES, Answer, BetterMove, MoveAnalysis, WhyBetter

ORACLE_PLIES = 10
assert ORACLE_PLIES <= MAX_LINE_PLIES

TAKEAWAYS = {
    "missed_threat": "Before choosing a move, ask what the opponent's last move threatens and deal with it first.",
    "hung_piece": "Before letting go of a piece, check that the square it lands on is safe.",
    "removed_defender": "Before moving a piece, check what it is guarding.",
    "miscalculated_capture": "Before starting an exchange, count attackers and defenders to the end of the sequence.",
    "walked_into_tactic": "After picking a move, look for the opponent's checks, captures and threats in the new position.",
    "missed_win": "When the opponent's pieces are loose or the king is exposed, look for forcing moves before a quiet one.",
}


def engine_line(
    checker: Checker,
    board: chess.Board,
    forced: list[chess.Move],
    min_plies: int,
    until=None,
) -> list[chess.Move]:
    """`forced` moves, then the engine's best move each ply, stopping at the
    first quiet position once `min_plies` have been played.

    With `until`, the line also has to reach a position where `until`
    holds (say, the win has been cashed in) before it may stop. If that
    never happens within ORACLE_PLIES, the plain line is used instead."""
    if until is not None:
        moves = _engine_line(checker, board, forced, min_plies, until)
        if until(_end(board, moves)):
            return moves
    return _engine_line(checker, board, forced, min_plies, None)


def _engine_line(checker, board, forced, min_plies, until) -> list[chess.Move]:
    moves, current = [], board.copy()
    for move in forced:
        moves.append(move)
        current.push(move)
    while len(moves) < ORACLE_PLIES and not current.is_game_over():
        if len(moves) >= min_plies and (until is None or until(current)) and checker.quiet(current):
            break
        move = checker.line_at(current).pv[0]
        moves.append(move)
        current.push(move)
    return moves


def _sans(board: chess.Board, moves: list[chess.Move]) -> list[str]:
    out, current = [], board.copy()
    for move in moves:
        out.append(current.san(move))
        current.push(move)
    return out


def _end(board: chess.Board, moves: list[chess.Move]) -> chess.Board:
    current = board.copy()
    for move in moves:
        current.push(move)
    return current


def reference_labels(checker: Checker, board: chess.Board, played: chess.Move, shape: str) -> str:
    """The rule-based mistake type for a moment."""
    after = board.copy()
    after.push(played)
    punish = None if after.is_game_over() else checker.line_at(after).pv[0]
    return classify_mistake(board, played, punish, shape, checker.win_prob)


def _describe(outcome, side: str) -> str:
    if outcome.mate == "opponent":
        return f"{side} is checkmated"
    if outcome.mate == "player":
        return f"{side} delivers checkmate"
    if outcome.material < 0:
        return f"{side} is down {-outcome.material} points of material and {outcome.assessment}"
    if outcome.material > 0:
        return f"{side} is up {outcome.material} points of material and {outcome.assessment}"
    return f"material is level and {side} is {outcome.assessment}"


def build_answer(checker: Checker, task: Task) -> Answer:
    board = task.board()
    player = board.turn
    side = "White" if player == chess.WHITE else "Black"
    played = board.parse_san(task.played)

    played_moves = engine_line(checker, board, [played], min_plies=2)
    played_out = checker.outcome_of(board, _end(board, played_moves), player)
    played_sans = _sans(board, played_moves)

    best = checker.line_at(board).pv[0]
    cashed_in = None
    if task.shape == "missed_win":
        # A missed win is shown by the line that collects it, not one that
        # stops at a quiet move before the material actually falls.
        start = material(board, player)
        cashed_in = lambda b: b.is_checkmate() or material(b, player) - start >= MATERIAL_SWING
    better_moves = engine_line(checker, board, [best], min_plies=2, until=cashed_in)
    better_out = checker.outcome_of(board, _end(board, better_moves), player)
    better_sans = _sans(board, better_moves)

    after_best = board.copy()
    after_best.push(best)
    after_played = board.copy()
    after_played.push(played)
    trick = played_moves[1] if len(played_moves) > 1 else None
    if task.shape == "missed_win":
        kind = "mate" if better_out.mate == "player" else "wins_material"
        if kind == "wins_material" and better_out.material < MATERIAL_SWING:
            kind = "other"
        why = WhyBetter(
            kind=kind,
            text=f"{better_sans[0]} wins on the spot: after {' '.join(better_sans)} {_describe(better_out, side)}.",
        )
    elif trick is not None and punisher_available(after_played, after_best, trick):
        why_moves = engine_line(checker, board, [best, trick], min_plies=3)
        why_out = checker.outcome_of(board, _end(board, why_moves), player)
        why_sans = _sans(board, why_moves)
        why = WhyBetter(
            kind="refutation_fails",
            line=why_sans,
            outcome=why_out,
            text=f"After {better_sans[0]} the same idea {why_sans[1]} no longer works: "
            f"after {' '.join(why_sans)} {_describe(why_out, side)}.",
        )
    else:
        why = WhyBetter(
            kind="refutation_fails",
            line=[better_sans[0]],
            outcome=checker.outcome_of(board, after_best, player),
            text=f"After {better_sans[0]} the move that punished {played_sans[0]} is no longer playable.",
        )

    played_themes: set[str] = set()
    better_themes: set[str] = set()
    if task.shape == "blunder":
        played_themes = themes_module.tag_line(board, played_moves)
    elif task.history:
        before = chess.Board(task.start_fen)
        for uci in task.history[:-1]:
            before.push_uci(uci)
        better_themes = themes_module.tag_line(before, [chess.Move.from_uci(task.history[-1]), *better_moves])

    explanation = (
        f"{played_sans[0]} was the mistake. After {' '.join(played_sans)} {_describe(played_out, side)}. "
        f"{better_sans[0]} was better: after {' '.join(better_sans)} {_describe(better_out, side)}. "
        f"{why.text}"
    )
    return Answer(
        played=MoveAnalysis(move=played_sans[0], line=played_sans, outcome=played_out, themes=sorted(played_themes)),
        better=[
            BetterMove(
                move=better_sans[0], line=better_sans, outcome=better_out,
                themes=sorted(better_themes), why_better=why,
            )
        ],
        mistake_type=task.mistake_type,
        explanation=explanation,
        takeaway=TAKEAWAYS[task.mistake_type],
    )
