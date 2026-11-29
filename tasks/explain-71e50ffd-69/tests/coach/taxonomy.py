"""Label vocabularies.

THEMES is the subset of the Lichess puzzle themes used in v1: tactical
motifs only, without the meta tags (length, phase, crushing/advantage).

MISTAKE_TYPES is the coaching taxonomy. PROVISIONAL: a strawman awaiting
review by the domain expert. Each type has a rule that can compute it.
"""

THEMES = (
    "fork",
    "pin",
    "skewer",
    "discoveredAttack",
    "doubleCheck",
    "hangingPiece",
    "trappedPiece",
    "deflection",
    "attraction",
    "capturingDefender",
    "intermezzo",
    "sacrifice",
    "backRankMate",
    "smotheredMate",
    "promotion",
)

MISTAKE_TYPES = (
    "missed_threat",  # the threat already existed and was not dealt with
    "hung_piece",  # moved a piece to where it can simply be taken
    "removed_defender",  # the moved piece was guarding something
    "miscalculated_capture",  # started or continued an exchange that loses material
    "walked_into_tactic",  # the move set up a fork, pin, skewer or similar
    "missed_win",  # a winning shot was available and not played
)

ASSESSMENTS = ("losing", "worse", "equal", "better", "winning")
