import copy
import json

import pytest

from coach.schema import AnswerFormatError, json_schema, parse_answer

GOOD = {
    "played": {
        "move": "Nf6",
        "line": ["Nf6", "Qxf7#"],
        "outcome": {"material": -1, "mate": "opponent", "assessment": "losing"},
        "themes": [],
    },
    "better": [
        {
            "move": "g6",
            "line": ["g6", "Qf3", "Nf6"],
            "outcome": {"material": 0, "mate": None, "assessment": "equal"},
            "why_better": {
                "kind": "refutation_fails",
                "line": ["g6", "Qxf7+", "Kxf7"],
                "outcome": {"material": 8, "assessment": "winning"},
                "text": "The pawn on g6 blocks the queen's path to f7.",
            },
        }
    ],
    "mistake_type": "missed_threat",
    "explanation": "Qh5 and Bc4 both aim at f7. Nf6 attacks the queen but leaves f7 undefended.",
    "takeaway": "Check what the opponent's last move threatens before developing.",
}


def _parse(data):
    return parse_answer(json.dumps(data))


def test_good_answer_parses():
    answer = _parse(GOOD)
    assert answer.better[0].why_better.kind == "refutation_fails"
    assert answer.other_candidates == []


@pytest.mark.parametrize(
    "mutate, expect",
    [
        (lambda d: d.pop("takeaway"), "takeaway"),
        (lambda d: d.update(extra_field=1), "extra_field"),
        (lambda d: d["played"].update(line=["Qxf7#"]), "line must start with the move"),
        (lambda d: d.update(better=[]), "better"),
        (lambda d: d.update(better=d["better"] * 3), "better"),
        (lambda d: d["played"].update(themes=["telekinesis"]), "themes"),
        (lambda d: d.update(mistake_type="bad_luck"), "mistake_type"),
        (lambda d: d["played"]["outcome"].update(assessment="fine"), "assessment"),
        (lambda d: d["better"][0]["why_better"].pop("line"), "refutation_fails"),
        # Found in RL run 2: an empty line crashed the checker instead of failing the gate.
        (lambda d: d["better"][0]["why_better"].update(line=[]), "refutation_fails"),
        (lambda d: d["played"].update(line=["Nf6"] * 13), "line"),
    ],
)
def test_malformed_answers_are_rejected(mutate, expect):
    data = copy.deepcopy(GOOD)
    mutate(data)
    with pytest.raises(AnswerFormatError, match=expect):
        _parse(data)


def test_not_json_is_rejected():
    with pytest.raises(AnswerFormatError, match="not valid JSON"):
        parse_answer("Here is my answer: Nf6 was bad.")


def test_json_schema_is_exportable():
    schema = json_schema()
    assert {"played", "better", "mistake_type", "explanation", "takeaway"} <= set(schema["required"])
