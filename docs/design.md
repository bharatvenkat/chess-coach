# Design

## The task

Given a real game, the player's rating, and one move flagged as a mistake:
explain why the played move fails and why a better move is better. The
answer must go deep enough that the reader understands *why* the proposed
line beats the played one, not just that it does.

## Decided

**One environment, with an "analysis provided" dial.** Same task, same
answer format, same verifier. Only the prompt changes.

| Level | The model is given | Engine tool |
|---|---|---|
| L0 (translator) | Engine top moves with lines, refutation of the played move, evals | Not needed |
| L1 | Best move and the refutation only | Yes, for follow-ups |
| L2 | Eval numbers only | Yes |
| L3 (analyst) | Just the game and the moment | Yes, the only source of chess facts |

Frontier models are evaluated at L3 (the agentic Harbor task). The small
model trains from L0 upward as a curriculum.

The engine tool takes moves from the current position
(`analyze(["Nxe5", "dxe5"])`), not a FEN the model has to construct.

**Output: structured fields plus prose.** The model commits to checkable
claims in fields. The prose is for the human reader. Schema: see below.

**Reward.**

- Gates: invalid format, or any illegal move anywhere, scores 0.
- Then weighted partial credit, with the deep parts (why the better move
  is better, outcome claims) weighted above the cheap parts.
- A false claim costs more than a true claim earns.
- Never reward length.
- Lines and outcomes are verified by re-running the engine on what the
  model claims, so any correct line gets credit. Stored answers are used
  only for fixed facts.
- Engine grading is deterministic: pinned Stockfish version, fixed node
  count, single thread.
- No LLM judge in the training reward. The judge, calibrated against
  expert grades, is used for evaluation only.
- In analyst mode, reward the final answer only, never the tool calls.

**One checker.** A single Python package (`coach`) is imported by both
the Harbor verifier and the RL reward function.

**Data.** Mine moments from Lichess rapid games in a rating band matched
to Chess.com 1650-1750 (Lichess ratings run higher). Train on those.
Hold out the owner's own Chess.com games as the final test. Split by
game, never by position.

**Labels.** Two axes:

- Tactical themes: the Lichess puzzle themes, assigned by Lichess's
  open-source tagger (AGPL).
- Mistake type: a short coaching taxonomy, defined by the domain expert.

**Scope of v1.** Tactical mistakes only: the eval swing is realized by a
forcing line that ends in a material or mate outcome. Positional mistakes
come later, since they need a different way of checking claims.

**When a task is too hard.** Filter to tasks with pass rate strictly
between 0 and 1, give partial credit, warm-start with supervised
fine-tuning, and move up the difficulty knobs as a curriculum. Knobs: the
analysis level, position complexity, and how many fields are required.

## Answer schema (proposed, under discussion)

```json
{
  "played": {
    "move": "Nd4",
    "line": ["Nd4", "Bxd4", "exd4", "Qb4+", "Kf1", "Qxb2"],
    "outcome": {"type": "loses_material", "material": "P"},
    "themes": ["fork"]
  },
  "better": [
    {
      "move": "Be3",
      "line": ["Be3", "O-O", "O-O"],
      "outcome": {"type": "eval", "assessment": "equal"},
      "why_better": {
        "kind": "refutation_fails",
        "line": ["Be3", "Qb4+", "c3"],
        "outcome": {"type": "eval", "assessment": "white_better"},
        "text": "After Be3 the check on b4 is met by c3 and b2 stays defended."
      }
    }
  ],
  "other_candidates": [],
  "mistake_type": "missed_opponent_threat",
  "explanation": "Narrative for the student.",
  "takeaway": "One reusable lesson."
}
```

Rules:

- `played`, `better[]` and `other_candidates[]` share one sub-schema:
  `move`, `line`, `outcome`. Every line starts with the move itself.
- `better` holds 1 or 2 moves. Each carries its own `why_better`, because
  different moves can be better for different reasons.
- Lines end at a quiet position (no favorable capture left) and are capped
  in length.
- `themes` is a list scored by overlap with the tagger, since themes are
  multi-label. It describes the idea that punishes the played move.
- Moves are SAN, parsed leniently (`0-0`, missing `+`).
- Every move mentioned in `explanation` or `takeaway` must appear in one
  of the structured lines.
- Field order puts analysis before conclusions, since the model writes
  left to right.
- Which fields are required depends on the difficulty level.

Open questions are tracked in the conversation, not here, until settled.
