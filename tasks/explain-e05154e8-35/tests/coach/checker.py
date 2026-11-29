"""The checker: verifies an answer and scores it.

One implementation, imported by the Harbor verifier and by the RL reward
function. Every chess fact is checked with python-chess and the pinned
engine. Nothing here judges prose quality.

Scoring: gates first (a gate failure scores 0), then weighted components,
minus penalties for false optional claims.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from statistics import mean

import chess

from coach import themes as themes_module
from coach.engine import Engine, Line
from coach.lines import LineError, move_mentions, parse_san, replay
from coach.material import MATERIAL_SWING, MAX_EXTENSION, follow_forcing, material
from coach.schema import Answer, AnswerFormatError, MoveAnalysis, Outcome, parse_answer

VERIFY_NODES = 200_000

DEFENDER_MARGIN = 0.10  # a defender's move may give up at most this much win probability
DEMO_MARGIN = 0.10  # a line must reach within this of what the engine says is achievable
BETTER_MARGIN = 0.10  # a "better" move must be within this of the engine's best
BAND_MARGIN = 0.05  # tolerance at the edges of an assessment band
QUIET_PLIES = 4  # plies of engine line fetched before looking for pending captures
EXTRA_PENALTY = 0.10  # per false optional claim (second better move, other candidate)

BANDS = {
    "losing": (0.0, 0.15),
    "worse": (0.15, 0.40),
    "equal": (0.40, 0.60),
    "better": (0.60, 0.85),
    "winning": (0.85, 1.0),
}

WEIGHTS = {
    "played_line": 0.25,
    "better_move": 0.15,
    "better_line": 0.20,
    "why_better": 0.20,
    "themes": 0.10,
    "mistake_type": 0.05,
    "prose_grounded": 0.05,
}
assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9


def band_of(win_prob: float) -> str:
    for name, (_, high) in BANDS.items():
        if win_prob <= high:
            return name
    return "winning"


def band_ok(claim: str, win_prob: float) -> bool:
    low, high = BANDS[claim]
    return low - BAND_MARGIN <= win_prob <= high + BAND_MARGIN


@dataclass(frozen=True)
class Task:
    """One position to explain, with the hidden reference labels."""

    id: str
    start_fen: str
    history: tuple[str, ...]  # UCI moves from start_fen up to the mistake
    played: str  # SAN of the mistake
    shape: str  # "blunder" or "missed_win"
    mistake_type: str
    player_rating: int | None = None

    def board(self) -> chess.Board:
        board = chess.Board(self.start_fen)
        for uci in self.history:
            board.push_uci(uci)
        return board

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Task":
        data = json.loads(text)
        data["history"] = tuple(data["history"])
        return cls(**data)


@dataclass
class LineCheck:
    defender_ok: bool
    demonstrates: bool
    quiet: bool
    material_ok: bool
    mate_ok: bool
    assessment_ok: bool
    actual_material: int
    actual_mate: str | None
    actual_win_prob: float
    note: str = ""

    def score(self, with_quiet: bool = True) -> float:
        """0 unless the line is a valid demonstration. Then half credit for
        that, and the other half for the outcome claims."""
        if not (self.defender_ok and self.demonstrates):
            return 0.0
        parts = [self.material_ok, self.mate_ok, self.assessment_ok]
        if with_quiet:
            parts.append(self.quiet)
        return 0.5 + 0.5 * mean(parts)


@dataclass
class Report:
    total: float = 0.0
    gate: str | None = None
    components: dict[str, float] = field(default_factory=dict)
    penalties: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


class _Gate(Exception):
    pass


def punisher_available(after_played: chess.Board, after_better: chess.Board, trick: chess.Move) -> bool:
    """Whether the move that punished the mistake can still be played after
    the better move. A capture only counts if it still captures something:
    Nxh5 with nothing left on h5 is a different move, not the same idea."""
    if trick not in after_better.legal_moves:
        return False
    return after_better.is_capture(trick) or not after_played.is_capture(trick)


class Checker:
    def __init__(self, engine: Engine, nodes: int = VERIFY_NODES):
        self.engine, self.nodes = engine, nodes
        self._cache: dict[str, Line] = {}

    # --- engine primitives -------------------------------------------------

    def line_at(self, board: chess.Board) -> Line:
        key = board.fen()
        if key not in self._cache:
            self._cache[key] = self.engine.analyse(board, self.nodes)[0]
        return self._cache[key]

    def win_prob(self, board: chess.Board, color: chess.Color) -> float:
        own = self.line_at(board).win_prob
        return own if board.turn == color else 1.0 - own

    def quiet(self, board: chess.Board) -> bool:
        """No capture sequence that swings material is pending."""
        if board.is_game_over():
            return True
        line = self.line_at(board)
        if len(line.pv) < QUIET_PLIES:
            line = self.engine.extend(board, line, QUIET_PLIES, self.nodes)
        # Only forcing moves continue an exchange; the first quiet move ends it.
        limit = QUIET_PLIES + MAX_EXTENSION
        ahead = follow_forcing(board, line.pv, limit)
        played = len(ahead.move_stack) - len(board.move_stack)
        if played == len(line.pv) < limit and not ahead.is_game_over():
            line = self.engine.extend(board, line, limit, self.nodes)
            ahead = follow_forcing(board, line.pv, limit)
        return abs(material(ahead, board.turn) - material(board, board.turn)) < MATERIAL_SWING

    def outcome_of(self, start: chess.Board, end: chess.Board, player: chess.Color) -> Outcome:
        """The true outcome of a line, in the answer's own vocabulary."""
        return Outcome(
            material=material(end, player) - material(start, player),
            mate=_mate_by(end, player),
            assessment=band_of(self.win_prob(end, player)),
        )

    # --- line verification -------------------------------------------------

    def check_line(
        self,
        start: chess.Board,
        sans: list[str],
        outcome: Outcome,
        prover: chess.Color,
        player: chess.Color,
        target: float,
        exempt: frozenset[int] = frozenset(),
    ) -> LineCheck:
        """Verify that `sans` demonstrates what it claims.

        The prover may play anything. The other side is the defender and
        must play near-best moves, except at the `exempt` plies (the move
        under discussion). `target` is the player's win probability the
        line should reach: at most that if the opponent is proving, at
        least that if the player is.
        """
        boards = [start] + replay(start, sans)
        defender_ok, note = True, ""
        for ply in range(len(sans)):
            mover = boards[ply].turn
            if mover == prover or ply in exempt:
                continue
            best = self.win_prob(boards[ply], mover)
            got = self.win_prob(boards[ply + 1], mover)
            if best - got > DEFENDER_MARGIN:
                defender_ok = False
                note = f"defender's move {sans[ply]!r} gives up {best - got:.2f} win probability"
                break
            # In a lost position win probability barely moves, so check
            # mate separately: the defender may not step into a forced
            # mate that was not already there.
            mated_before = (self.line_at(boards[ply]).mate or 0) < 0
            mate_after = self.line_at(boards[ply + 1]).mate
            mated_after = boards[ply + 1].is_checkmate() or (mate_after or 0) > 0
            if mated_after and not mated_before:
                defender_ok = False
                note = f"defender's move {sans[ply]!r} walks into a forced mate"
                break
        end = boards[-1]
        reached = self.win_prob(end, player)
        if prover == player:
            demonstrates = reached >= target - DEMO_MARGIN
        else:
            demonstrates = reached <= target + DEMO_MARGIN
        if not demonstrates and not note:
            note = f"line reaches {reached:.2f} for the player; {target:.2f} was achievable"
        actual = self.outcome_of(start, end, player)
        return LineCheck(
            defender_ok=defender_ok,
            demonstrates=demonstrates,
            quiet=self.quiet(end),
            material_ok=outcome.material == actual.material,
            mate_ok=outcome.mate == actual.mate,
            assessment_ok=band_ok(outcome.assessment, reached),
            actual_material=actual.material,
            actual_mate=actual.mate,
            actual_win_prob=round(reached, 4),
            note=note,
        )

    # --- the whole answer --------------------------------------------------

    def verify(self, task: Task, answer_text: str) -> Report:
        report = Report()
        try:
            try:
                answer = parse_answer(answer_text)
            except AnswerFormatError as exc:
                raise _Gate(f"format: {exc}") from exc
            try:
                self._score(task, answer, report)
            except LineError as exc:
                raise _Gate(f"illegal move: {exc}") from exc
        except _Gate as gate:
            report.gate = str(gate)
            report.total = 0.0
            return report
        raw = sum(WEIGHTS[name] * value for name, value in report.components.items())
        report.total = round(max(0.0, min(1.0, raw - EXTRA_PENALTY * len(report.penalties))), 4)
        return report

    def _score(self, task: Task, answer: Answer, report: Report) -> None:
        board = task.board()
        player, opponent = board.turn, not board.turn
        played = parse_san(board, task.played)

        # Gates: every line anywhere in the answer must be legal.
        for item in [answer.played, *answer.better, *answer.other_candidates]:
            replay(board, item.line)
        for better in answer.better:
            if better.why_better.line is not None:
                replay(board, better.why_better.line)
        if _first(board, answer.played) != played:
            raise _Gate(f"played.move must be the move from the game ({task.played})")
        if any(_first(board, b) == played for b in answer.better):
            raise _Gate("a better move cannot be the move that was played")

        best_value = self.win_prob(board, player)
        after_played = _push(board, played)
        played_value = self.win_prob(after_played, player)

        # played: the opponent proves the move only gets `played_value`.
        played_check = self.check_line(
            board, answer.played.line, answer.played.outcome,
            prover=opponent, player=player, target=played_value, exempt=frozenset({0}),
        )
        report.components["played_line"] = played_check.score()
        report.details["played"] = asdict(played_check)

        # better[0]: the player proves the move reaches its engine value.
        main = answer.better[0]
        main_move = _first(board, main)
        main_value = self.win_prob(_push(board, main_move), player)
        report.components["better_move"] = float(main_value >= best_value - BETTER_MARGIN)
        main_check = self.check_line(
            board, main.line, main.outcome, prover=player, player=player, target=main_value
        )
        report.components["better_line"] = main_check.score()
        report.details["better"] = asdict(main_check) | {"move_win_prob": round(main_value, 4)}
        report.details["engine"] = {"best": round(best_value, 4), "played": round(played_value, 4)}

        report.components["why_better"] = self._why_better(
            board, answer, main_move, main_value, main_check, player, report
        )
        report.components["themes"] = self._themes(task, board, answer, report)
        report.components["mistake_type"] = float(answer.mistake_type == task.mistake_type)
        report.components["prose_grounded"] = self._prose(task, board, answer, report)

        # Optional claims earn nothing, but false ones cost.
        for extra in answer.better[1:]:
            move = _first(board, extra)
            value = self.win_prob(_push(board, move), player)
            check = self.check_line(
                board, extra.line, extra.outcome, prover=player, player=player, target=value
            )
            if value < best_value - BETTER_MARGIN or check.score() == 0.0:
                report.penalties.append(f"second better move {extra.move} does not hold up")
        for other in answer.other_candidates:
            move = _first(board, other)
            value = self.win_prob(_push(board, move), player)
            check = self.check_line(
                board, other.line, other.outcome,
                prover=opponent, player=player, target=value, exempt=frozenset({0}),
            )
            if value >= best_value - BETTER_MARGIN or check.score() == 0.0:
                report.penalties.append(f"other candidate {other.move} is not shown to fail")

    def _why_better(self, board, answer, main_move, main_value, main_check, player, report) -> float:
        why = answer.better[0].why_better
        if why.kind == "other":
            return 0.0
        if why.kind == "wins_material":
            ok = main_check.score() > 0 and main_check.material_ok and main_check.actual_material >= MATERIAL_SWING
            return float(ok)
        if why.kind == "mate":
            return float(main_check.score() > 0 and main_check.mate_ok and main_check.actual_mate == "player")

        # refutation_fails: the move that punished the played move is tried
        # after the better move, and gets nowhere.
        if len(answer.played.line) < 2:
            report.details["why_better"] = "played.line shows no punishing move to compare against"
            return 0.0
        after_played = _push(board, _first(board, answer.played))
        trick = parse_san(after_played, answer.played.line[1])
        after_better = _push(board, main_move)
        if parse_san(board, why.line[0]) != main_move:
            report.details["why_better"] = "line must start with the better move"
            return 0.0
        available = punisher_available(after_played, after_better, trick)
        if not available and len(why.line) == 1:
            # The punishing move is gone: the better move alone is the whole proof.
            check = self.check_line(
                board, why.line, why.outcome, prover=player, player=player, target=main_value
            )
            report.details["why_better"] = asdict(check)
            return check.score(with_quiet=False)
        # Otherwise the same move must be tried and shown to fail. When it no
        # longer captures anything this is optional, but still a fair proof.
        tried = (
            len(why.line) >= 2
            and trick in after_better.legal_moves
            and parse_san(after_better, why.line[1]) == trick
        )
        if not tried:
            report.details["why_better"] = (
                "line must continue with the same punishing move as played.line"
                if available
                else "the punishing move is gone; line should be just the better move"
            )
            return 0.0
        check = self.check_line(
            board, why.line, why.outcome,
            prover=player, player=player, target=main_value, exempt=frozenset({1}),
        )
        report.details["why_better"] = asdict(check)
        return check.score()

    def _themes(self, task: Task, board: chess.Board, answer: Answer, report: Report) -> float:
        """F1 between claimed themes and the tagger's, on the line that holds the tactic."""
        if task.shape == "blunder":
            claimed = set(answer.played.themes)
            actual = themes_module.tag_line(board, _moves(board, answer.played.line))
        else:
            claimed = set(answer.better[0].themes)
            actual = set()
            if task.history:  # the tagger needs the move that allowed the tactic
                before = chess.Board(task.start_fen)
                for uci in task.history[:-1]:
                    before.push_uci(uci)
                line = [chess.Move.from_uci(task.history[-1]), *_moves(board, answer.better[0].line)]
                actual = themes_module.tag_line(before, line)
        report.details["themes"] = {"claimed": sorted(claimed), "tagger": sorted(actual)}
        if not claimed and not actual:
            return 1.0
        overlap = len(claimed & actual)
        if overlap == 0:
            return 0.0
        precision, recall = overlap / len(claimed), overlap / len(actual)
        return 2 * precision * recall / (precision + recall)

    def _prose(self, task: Task, board: chess.Board, answer: Answer, report: Report) -> float:
        """Every move mentioned in prose must come from a structured line or the game."""
        grounded = set()
        for item in [answer.played, *answer.better, *answer.other_candidates]:
            grounded |= _bare_sans(board, item.line)
        for better in answer.better:
            if better.why_better.line is not None:
                grounded |= _bare_sans(board, better.why_better.line)
        history = chess.Board(task.start_fen)
        for uci in task.history:
            move = chess.Move.from_uci(uci)
            grounded.add(history.san(move).rstrip("+#"))
            history.push(move)
        text = " ".join(
            [answer.explanation, answer.takeaway, *(b.why_better.text for b in answer.better)]
        )
        loose = sorted({m for m in move_mentions(text) if m.rstrip("+#") not in grounded})
        report.details["ungrounded_mentions"] = loose
        return float(not loose)


def _mate_by(end: chess.Board, player: chess.Color) -> str | None:
    if not end.is_checkmate():
        return None
    return "opponent" if end.turn == player else "player"


def _push(board: chess.Board, move: chess.Move) -> chess.Board:
    nxt = board.copy()
    nxt.push(move)
    return nxt


def _first(board: chess.Board, item: MoveAnalysis) -> chess.Move:
    return parse_san(board, item.line[0])


def _moves(board: chess.Board, sans: list[str]) -> list[chess.Move]:
    out, current = [], board.copy()
    for san in sans:
        move = parse_san(current, san)
        out.append(move)
        current.push(move)
    return out


def _bare_sans(board: chess.Board, sans: list[str]) -> set[str]:
    out, current = set(), board.copy()
    for san in sans:
        move = parse_san(current, san)
        out.add(current.san(move).rstrip("+#"))
        current.push(move)
    return out
