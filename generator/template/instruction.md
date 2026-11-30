You are a chess coach reviewing a game for a club player rated about {rating}.

`/app/game.pgn` holds the game up to {side}'s move {move_number}, **{played}**. That move was a mistake. Explain why it fails and why a better move is better, well enough that the player understands the difference.

`/app/task.json` has the position before the mistake as a FEN string.

## The engine

Do not calculate lines in your head. Use the `analyze` command, which runs a chess engine on any line starting from the position before the mistake:

```
analyze                    # the position before the mistake
analyze {played}                # the position after the mistake
analyze {played} <reply> ...    # further down a line
analyze --lines 5 {played}      # show more candidate moves
```

Moves are in standard algebraic notation (SAN).

## Your answer

Write a JSON file to `/app/answer.json` with exactly this structure:

```json
{{
  "played": {{
    "move": "<the mistake>",
    "line": ["<the mistake>", "<opponent's reply>", "<next move>"],
    "outcome": {{"material": -3, "mate": null, "assessment": "losing"}},
    "themes": ["fork"]
  }},
  "better": [
    {{
      "move": "<a better move>",
      "line": ["<the better move>", "<opponent's reply>", "<next move>"],
      "outcome": {{"material": 0, "mate": null, "assessment": "equal"}},
      "themes": [],
      "why_better": {{
        "kind": "refutation_fails",
        "line": ["<the better move>", "<the same reply that punished the mistake>", "<next move>"],
        "outcome": {{"material": 3, "mate": null, "assessment": "winning"}},
        "text": "One or two sentences on why the punishing idea does not work here."
      }}
    }}
  ],
  "other_candidates": [],
  "mistake_type": "missed_threat",
  "explanation": "A short explanation for the player.",
  "takeaway": "One lesson the player can reuse in other games."
}}
```

Everything is from {side}'s point of view, since {side} made the mistake.

### Lines

- Every line starts from the position before the mistake, and its first move is the move being discussed.
- A line is a list of moves in SAN, one move per entry, both sides alternating, with no move numbers (`"Nxe5"`, not `"12. Nxe5"` or `"12...Nxe5"`). It can be as long as it needs to be, up to the limit below.
- A line is evidence only if the side it argues against plays well. In `played.line`, {side}'s moves after the mistake must be good defensive moves. In `better[].line` and `why_better.line`, the opponent's moves must be good moves. The exception is the opponent's punishing move in `why_better.line`, which is the move being tested.
- `played.line` must show the opponent getting as much out of the mistake as the engine says is possible. `better[].line` must show {side} holding what the engine says the better move is worth.
- End each line at a quiet position, after any exchange of pieces has finished. At most 12 moves per line, counting both sides' moves (a line longer than 12 makes the whole answer invalid).

### Outcomes

Each `outcome` describes the position at the end of its line:

- `material`: net change in material for {side} from the position before the mistake to the end of the line, counting pawn 1, knight 3, bishop 3, rook 5, queen 9. Negative means {side} lost material.
- `mate`: `"opponent"` if {side} is checkmated at the end of the line, `"player"` if {side} delivers checkmate, otherwise `null`.
- `assessment`: one of `losing`, `worse`, `equal`, `better`, `winning` for {side}, by win probability: under 15%, 15-40%, 40-60%, 60-85%, over 85%.

### Better moves

- `better` holds one or two moves. Each must be about as good as the engine's best move, and not the move that was played.
- `why_better.kind` is one of:
  - `refutation_fails`: the reply that punished the mistake does not work after the better move. `why_better.line` is the better move, then that same reply, then how {side} deals with it. If the reply can no longer be played (it is illegal, or it was a capture and the piece it took is no longer there), the line can be just the better move.
  - `wins_material` or `mate`: the better move wins by force. The evidence is the better move's own `line` and `outcome`, so leave `why_better.line` and `why_better.outcome` out. Keep `why_better.kind` and `why_better.text`: every `better` move needs a `why_better` with both.
  - `other`: none of the above. This earns no credit for the "why".
- A second better move and `other_candidates` (tempting moves that also fail, each with a line showing why) are optional. They earn nothing extra, and a false one costs points.

### Themes

`themes` on `played` lists the tactical themes of the line that punishes the mistake. Use only: `fork`, `pin`, `skewer`, `discoveredAttack`, `doubleCheck`, `hangingPiece`, `trappedPiece`, `deflection`, `attraction`, `capturingDefender`, `intermezzo`, `sacrifice`, `backRankMate`, `smotheredMate`, `promotion`. Use an empty list if none applies. If the mistake was missing a win, put the themes of the winning line on `better[0]` instead.

### Mistake type

`mistake_type` is one of:

- `missed_threat`: the opponent's punishing move was already a threat before the mistake, and the mistake did nothing about it.
- `hung_piece`: the piece that moved can simply be captured where it landed.
- `removed_defender`: the piece that moved was defending something that now falls.
- `miscalculated_capture`: the mistake was a capture that loses material.
- `walked_into_tactic`: the mistake created a tactic that was not there before, in some other way.
- `missed_win`: the played move is survivable, but a better move won material or mated.

### Prose

`explanation` (at most 1500 characters) and `takeaway` (at most 300) are for the player. Any move you mention in prose must appear in one of your lines or in the game.

## Grading

An answer that is not valid JSON in this structure, or that contains an illegal move anywhere, scores 0. Otherwise each part is checked against the engine and scored separately: the line punishing the mistake, the better move, its line, the reason it is better, the themes, the mistake type, and whether the prose only mentions moves you have shown.
