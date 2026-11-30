"""Prompts for the RL model, by analysis level (see docs/design.md).

L0 ("translator"): the prompt carries the engine analysis the agent would
otherwise ask for with `analyze`, rendered by the same code, so a model
trained here and a frontier agent at L3 see the engine the same way. The
answer rules are the Harbor instruction's own, from the same template.
"""

from __future__ import annotations

import json
from pathlib import Path

import chess

from coach.checker import punisher_available
from coach.engine import Engine
from coach.tool import TOOL_NODES, analysis_text

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "generator" / "template" / "instruction.md"
ANSWER_HEADING = "## Your answer"
FILE_SENTENCE = "Write a JSON file to `/app/answer.json` with exactly this structure:"
REPLY_SENTENCE = "Reply with one JSON object with exactly this structure, and nothing else:"


def answer_rules(fields: dict) -> str:
    """The instruction from "## Your answer" on, asking for a reply instead of a file."""
    text = TEMPLATE.read_text()
    rules = text[text.index(ANSWER_HEADING):]
    assert FILE_SENTENCE in rules, "instruction template changed; update rl/prompts.py"
    return rules.replace(FILE_SENTENCE, REPLY_SENTENCE).format(**fields)


def game_moves(pgn: str) -> str:
    """The movetext of the task's PGN, without headers or the result marker."""
    body = [line for line in pgn.splitlines() if line and not line.startswith("[")]
    return " ".join(body).removesuffix("*").strip()


def l0_prompt(task_dir: Path, engine: Engine) -> str:
    public = json.loads((task_dir / "environment" / "task.json").read_text())
    pgn = (task_dir / "environment" / "game.pgn").read_text()
    side = public["side"].capitalize()
    fields = {
        "rating": public["rating"],
        "side": side,
        "move_number": public["move_number"],
        "played": public["played"],
    }
    start = chess.Board(public["fen"])
    played = start.parse_san(public["played"])
    after_played = start.copy()
    after_played.push(played)

    best = engine.analyse(start, TOOL_NODES)[0].pv[0]
    best_san = start.san(best)
    sections = [
        f"### Before the mistake\n\n{analysis_text(engine, start, [])}",
        f"### After the mistake\n\n{analysis_text(engine, start, [public['played']])}",
    ]
    reply = engine.analyse(after_played, TOOL_NODES)[0].pv[:1] if not after_played.is_game_over() else ()
    if reply and best != played:
        trick = reply[0]
        trick_san = after_played.san(trick)
        after_best = start.copy()
        after_best.push(best)
        if punisher_available(after_played, after_best, trick):
            line = [best_san, after_best.san(trick)]
            sections.append(
                f"### The engine's best move, {best_san}, against the reply that punished the mistake\n\n"
                + analysis_text(engine, start, line)
            )
        else:
            sections.append(
                f"### The engine's best move, {best_san}, against the reply that punished the mistake\n\n"
                f"After {best_san}, the reply {trick_san} can no longer be played."
            )

    head = (
        f"You are a chess coach reviewing a game for a club player rated about {fields['rating']}.\n\n"
        f"Here is the game up to {side}'s move {fields['move_number']}, **{fields['played']}**:\n\n"
        f"{game_moves(pgn)}\n\n"
        f"That move was a mistake. Explain why it fails and why a better move is better, "
        f"well enough that the player understands the difference.\n\n"
        f"## Engine analysis\n\n"
        f"Every line below starts from the position before the mistake ({side} to move). "
        f"Base every chess claim on these lines; do not calculate lines in your head.\n\n"
    )
    return head + "\n\n".join(sections) + "\n\n" + answer_rules(fields)
