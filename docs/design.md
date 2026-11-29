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

**Labels.** Two axes, both produced by rules. No LLM is involved in
ground truth.

- Tactical themes: the Lichess puzzle themes, assigned by Lichess's
  open-source rule-based tagger (AGPL). A mined moment has the same shape
  as a Lichess puzzle (a mistake, then the line that punishes it), so the
  tagger applies directly.
- Mistake type: a short coaching taxonomy defined by the domain expert,
  assigned by a few rules over engine output ("labeling functions"):
  - Pass test: if the punishing tactic already works when the player
    skips their turn, the threat existed and was ignored. Otherwise the
    played move created the problem.
  - Missed win: a winning move was available and something else was played.
  - One-move hang: the played move leaves a piece that can simply be taken.
  - Time trouble (a contributing factor, not a type): clock under ~30s.

  The expert hand-labels 50-100 moments. Each rule is scored against those
  labels (how often it fires, how often it is right), fixed where it is
  wrong, and then applied to every mined moment. These labels are noisy,
  so `mistake_type` carries a low weight in the reward.

**Scope of v1: tactical mistakes only.** The eval swing is realized by a
forcing line that ends in a material or mate outcome, which is what makes
claims checkable. Two shapes are covered: a blunder (the played move
loses to a tactic) and a missed win (a better move wins by a tactic).

**Path to positional mistakes (not built in v1, but designed for).**
The engine still verifies *that* the better move is better. Verifying the
*reason* gets weaker guarantees, in layers:

1. Computable features (pawn structure, open files, outposts, bishop
   pair, king cover, mobility): check the claimed feature exists in one
   line's final position and not the other's.
2. Plans as lines: check that the claimed maneuver happens in the
   engine's main line while the eval holds.
3. Attribution: compare an eval-term breakdown between the two lines to
   see which term moved most. A signal, not proof.
4. A judge given the verified features, calibrated on expert labels.

To keep that path open now: claim kinds are an extensible list, the
checker is a registry mapping each claim kind to its verification
function, and the mining pipeline tags every moment tactical or other
(positional play, endgame technique, allowed perpetuals) and keeps both.

**Verifying a line: prover and defender.** A line only proves something
if the side it is being proved against plays well. Each line has a prover
(may play anything) and a defender (every move must be within a margin of
the engine's best).

| Line | Claim | Prover | Defender |
|---|---|---|---|
| `played.line` | The played move loses | Opponent | Player |
| `better.line` | This move holds or wins | Player | Opponent |
| `why_better.line` | The punishing trick fails here | Player | Opponent |

**Baselines.** All measured on the same held-out set with the same
verifier and decoding settings, before any training:

- Oracle (generated by program from engine output): must score 1.0.
- Template baseline at L0: a non-LLM script that reformats the provided
  engine analysis. Shows how much of the L0 programmatic score is plain
  transcription.
- Frontier models at L0 and L3.
- Small model out of the box, then after warm start, then after GRPO.

The out-of-the-box small-model run also picks the training set: keep
tasks it sometimes passes and sometimes fails.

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
  multi-label. It may sit on any line and describes the tactic in that
  line: the punishing line for a blunder, the better line for a missed win.
- Moves are SAN, parsed leniently (`0-0`, missing `+`).
- Every move mentioned in `explanation` or `takeaway` must appear in one
  of the structured lines.
- Field order puts analysis before conclusions, since the model writes
  left to right.
- Which fields are required depends on the difficulty level.

Open questions are tracked in the conversation, not here, until settled.
