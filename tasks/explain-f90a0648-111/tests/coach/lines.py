"""Reading moves the model wrote: lenient SAN parsing, replaying lines,
and finding move mentions in prose."""

from __future__ import annotations

import re

import chess


class LineError(ValueError):
    """A line contains a move that cannot be played."""

    def __init__(self, index: int, san: str, reason: str):
        super().__init__(f"move {index + 1} ({san!r}): {reason}")
        self.index, self.san, self.reason = index, san, reason


_ANNOTATION = re.compile(r"[!?]+$")
_MOVE_NUMBER = re.compile(r"^\d+\.(\.\.)?\s*")


def parse_san(board: chess.Board, san: str) -> chess.Move:
    """Parse one move, forgiving the slips that are not chess mistakes:
    `0-0` for castling, a missing or extra `+`/`#`, `!?` annotations, a
    leading move number. Illegal or ambiguous moves raise ValueError."""
    text = _MOVE_NUMBER.sub("", san.strip())
    text = _ANNOTATION.sub("", text).rstrip("+#")
    text = text.replace("0-0-0", "O-O-O").replace("0-0", "O-O")
    if not text:
        raise ValueError("empty move")
    return board.parse_san(text)


def replay(board: chess.Board, sans: list[str]) -> list[chess.Board]:
    """Play `sans` from `board`. Returns the position after each move.
    Raises LineError at the first move that is illegal or unreadable."""
    positions = []
    current = board.copy()
    for index, san in enumerate(sans):
        try:
            move = parse_san(current, san)
        except ValueError as exc:
            raise LineError(index, san, type(exc).__name__.replace("Error", "").lower() or "invalid") from exc
        current = current.copy()
        current.push(move)
        positions.append(current)
    return positions


def canonical(board: chess.Board, sans: list[str]) -> list[str]:
    """The same line in standard SAN, so lines can be compared."""
    out, current = [], board.copy()
    for index, san in enumerate(sans):
        try:
            move = parse_san(current, san)
        except ValueError as exc:
            raise LineError(index, san, str(exc)) from exc
        out.append(current.san(move))
        current.push(move)
    return out


# A move mention in prose. A bare square like "e4" is deliberately not
# matched: it cannot be told apart from talking about the square. Only
# tokens that can only be moves are checked: piece moves, captures,
# promotions and castling.
_MENTION = re.compile(
    r"(?<![A-Za-z0-9])("
    r"O-O-O|O-O|0-0-0|0-0"
    r"|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]"
    r"|[a-h]x[a-h][1-8](?:=[QRBN])?"
    r"|[a-h][18]=[QRBN]"
    r")[+#]?(?![A-Za-z0-9])"
)


def move_mentions(text: str) -> list[str]:
    """Moves mentioned in prose, without check marks, castling normalised."""
    return [m.replace("0-0-0", "O-O-O").replace("0-0", "O-O") for m in _MENTION.findall(text)]
