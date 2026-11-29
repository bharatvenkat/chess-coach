"""The answer format: what the model must write to /app/answer.json.

The model commits to checkable claims in structured fields. The prose is
for the human reader. Field order puts analysis before conclusions,
because the model writes left to right.

Everything is stated from the point of view of the player who made the
mistake.
"""

from __future__ import annotations

import json
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from coach import taxonomy

MAX_LINE_PLIES = 12
MAX_BETTER = 2
MAX_OTHER = 2

Theme = Literal[taxonomy.THEMES]  # type: ignore[valid-type]
MistakeType = Literal[taxonomy.MISTAKE_TYPES]  # type: ignore[valid-type]
Assessment = Literal[taxonomy.ASSESSMENTS]  # type: ignore[valid-type]
Line = list[str]


def _bare(san: str) -> str:
    """A move without check marks or annotations, for comparing two spellings."""
    return san.strip().rstrip("+#!?")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Outcome(_Strict):
    """Where a line ends up, for the player who made the mistake.

    Every line states all three, so the model cannot pick whichever claim
    is easiest to get right.
    """

    material: int = Field(
        description="Net material change for the player from the start of the line "
        "to its end, in pawns (P=1, N=B=3, R=5, Q=9). Negative means the player lost material."
    )
    mate: Literal["player", "opponent"] | None = Field(
        default=None, description="Who delivers checkmate at the end of the line, if anyone."
    )
    assessment: Assessment = Field(description="The final position, for the player.")


class MoveAnalysis(_Strict):
    move: str = Field(description="The move, in SAN.")
    line: Line = Field(
        min_length=1,
        max_length=MAX_LINE_PLIES,
        description="A line starting with the move itself, ending at a quiet position.",
    )
    outcome: Outcome
    themes: list[Theme] = Field(
        default_factory=list, description="Tactical themes of the tactic in this line, if any."
    )

    @model_validator(mode="after")
    def _line_starts_with_move(self):
        if _bare(self.line[0]) != _bare(self.move):
            raise ValueError(f"line must start with the move itself ({self.move!r})")
        return self


class WhyBetter(_Strict):
    """Why this move is better than the played one.

    refutation_fails: the idea that punished the played move does not work
        here. `line` starts with the better move, then the opponent tries
        the same punishing move.
    wins_material / mate: this move wins by a tactic the played move missed.
        The evidence is the better move's own line and outcome.
    other: prose only. Not machine-checked.
    """

    kind: Literal["refutation_fails", "wins_material", "mate", "other"]
    line: Line | None = Field(default=None, max_length=MAX_LINE_PLIES)
    outcome: Outcome | None = None
    text: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _refutation_fails_needs_evidence(self):
        if self.kind == "refutation_fails" and (self.line is None or self.outcome is None):
            raise ValueError("kind 'refutation_fails' requires a line and an outcome")
        return self


class BetterMove(MoveAnalysis):
    why_better: WhyBetter


class Answer(_Strict):
    played: MoveAnalysis = Field(description="The move actually played and how it is punished.")
    better: list[BetterMove] = Field(min_length=1, max_length=MAX_BETTER)
    other_candidates: list[MoveAnalysis] = Field(
        default_factory=list,
        max_length=MAX_OTHER,
        description="Tempting moves that also fail, each with the line that shows why.",
    )
    mistake_type: MistakeType
    explanation: str = Field(min_length=1, max_length=1500)
    takeaway: str = Field(min_length=1, max_length=300)


class AnswerFormatError(ValueError):
    """The answer is not valid JSON or does not match the schema."""


def parse_answer(text: str) -> Answer:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AnswerFormatError(f"not valid JSON: {exc}") from exc
    try:
        return Answer.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise AnswerFormatError(problems) from exc


def json_schema() -> dict:
    """JSON Schema for the answer, for task instructions and structured output."""
    return Answer.model_json_schema()


assert set(get_args(Assessment)) == set(taxonomy.ASSESSMENTS)
