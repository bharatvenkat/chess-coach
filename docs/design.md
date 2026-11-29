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

## Scoring (as implemented in `coach/checker.py`)

Gates, any of which scores 0: the answer is not valid JSON in the schema;
any line anywhere contains an illegal move; `played.move` is not the move
from the game; a "better" move is the played move.

Then weighted components:

| Component | Weight | Full credit when |
|---|---|---|
| `played_line` | 0.25 | The line is a valid demonstration and its outcome claims are true |
| `better_move` | 0.15 | The move is within 0.10 win probability of the engine's best |
| `better_line` | 0.20 | As for `played_line` |
| `why_better` | 0.20 | The stated reason checks out (`other` earns 0) |
| `themes` | 0.10 | F1 against the tagger run on the answer's own line |
| `mistake_type` | 0.05 | Matches the rule-based label |
| `prose_grounded` | 0.05 | Every move mentioned in prose appears in a line or the game |

A line is a valid demonstration when the defender's moves each give up at
most 0.10 win probability, the defender never steps into a forced mate
that was not already there, and the line reaches within 0.10 of what the
engine says is achievable. An invalid demonstration scores 0 for that
line. A valid one scores 0.5, plus up to 0.5 for its claims: material,
mate, assessment (bands with a 0.05 margin) and ending quiet.

Optional claims (a second better move, other candidates) earn nothing and
cost 0.10 each when false.

Known simplification: "a false claim costs more than a true one earns"
is only applied to optional claims so far. A false required claim just
forfeits its component.

The verifier runs the engine at 200,000 nodes per position, sees only the
FEN (never move history), and caches by FEN.

## Answer schema

Defined in code in `coach/schema.py`; `coach.schema.json_schema()` exports
it. Everything is stated from the point of view of the player who made
the mistake.

```json
{
  "played": {
    "move": "Nf6",
    "line": ["Nf6", "Qxf7#"],
    "outcome": {"material": -1, "mate": "opponent", "assessment": "losing"},
    "themes": []
  },
  "better": [
    {
      "move": "g6",
      "line": ["g6", "Qf3", "Nf6"],
      "outcome": {"material": 0, "mate": null, "assessment": "equal"},
      "themes": [],
      "why_better": {
        "kind": "refutation_fails",
        "line": ["g6", "Qxf7+", "Kxf7"],
        "outcome": {"material": 8, "mate": null, "assessment": "winning"},
        "text": "The pawn on g6 blocks the queen's path to f7."
      }
    }
  ],
  "other_candidates": [],
  "mistake_type": "missed_threat",
  "explanation": "Narrative for the student.",
  "takeaway": "One reusable lesson."
}
```

Rules:

- `played`, `better[]` and `other_candidates[]` share one sub-schema:
  `move`, `line`, `outcome`, `themes`. Every line starts with the move
  itself and has at most 12 plies.
- Every `outcome` states all three of: net material change in pawns
  (P=1, N=B=3, R=5, Q=9), who mates if anyone, and an assessment
  (`losing`, `worse`, `equal`, `better`, `winning`). Stating all three
  stops the model from picking whichever claim is easiest.
- `better` holds 1 or 2 moves. Each carries its own `why_better`, because
  different moves can be better for different reasons. Its `kind` is an
  extensible list: `refutation_fails` (the punishing idea does not work
  here, shown by a line), `wins_material`, `mate`, and `other` (prose
  only, not machine-checked).
- Lines must end at a quiet position (no favorable capture left).
  Checked by following the engine's line from the end position only
  through forcing moves (captures, promotions, checks, replies to
  check); a swing of 2+ pawns there means an exchange is pending. A
  sacrifice the engine plays after a quiet move does not count.
- `themes` is a list scored by overlap with the tagger, since themes are
  multi-label. It may sit on any line and describes the tactic in that
  line: the punishing line for a blunder, the better line for a missed win.
- Moves are SAN, parsed leniently: `0-0`, a missing or extra `+`/`#`,
  `!?` marks and leading move numbers are forgiven. Illegal and ambiguous
  moves are not.
- Every move mentioned in `explanation`, `takeaway` or a `text` must
  appear in one of the structured lines. Only tokens that can only be
  moves are checked (piece moves, captures, promotions, castling). A bare
  square like "e4" is not, since it cannot be told apart from talking
  about the square.
- Field order puts analysis before conclusions, since the model writes
  left to right.
- Unknown fields are rejected.
- Which fields are required may later depend on the difficulty level.

The mistake-type list in `coach/taxonomy.py` is provisional until the
domain expert has reviewed it.
