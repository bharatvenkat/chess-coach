"""Verifier for hello-file. Copied to /tests/ and run by /tests/test.sh.

Separate verifier mode: this runs in its own container built from
tests/Dockerfile. The agent's files are not visible here except those listed
in `artifacts` in task.toml, which Harbor copies to the same path.
"""

from pathlib import Path

EXPECTED = 252  # 17 - 4 + 230 + 9
ANSWER = Path("/app/answer.txt")


def test_answer_exists():
    assert ANSWER.is_file(), f"{ANSWER} was not produced"


def test_answer_is_correct_sum():
    text = ANSWER.read_text().strip()
    assert text == str(EXPECTED), f"expected {EXPECTED}, got {text!r}"
