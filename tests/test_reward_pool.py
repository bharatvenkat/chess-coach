"""The RL reward pool: scores oracle answers, and survives a stuck batch."""

from pathlib import Path

import pytest

from rl.reward import Scorer, extract_answer

TASK = Path(__file__).resolve().parent.parent / "tasks" / "explain-55cb6591-31"


@pytest.fixture(scope="module")
def task_and_answer():
    return (TASK / "tests" / "task.json").read_text(), (TASK / "solution" / "answer.json").read_text()


def test_extract_answer_takes_the_fenced_json():
    assert extract_answer('Sure:\n```json\n{"a": 1}\n```\nDone.') == '{"a": 1}'
    assert extract_answer('<think>x</think> {"a": {"b": 2}} trailing') == '{"a": {"b": 2}}'


def test_a_timed_out_batch_scores_zero_and_the_pool_recovers(task_and_answer, tmp_path):
    task, answer = task_and_answer
    stuck = tmp_path / "stuck.jsonl"
    with Scorer(workers=2, batch_timeout=0.001, stuck_log=stuck) as scorer:
        first = scorer.score([task, task], [answer, answer])
        assert all(s.total == 0.0 and s.gate.startswith("timeout") for s in first)
        assert len(stuck.read_text().splitlines()) == 2
        scorer.batch_timeout = 120
        (second,) = scorer.score([task], [answer])
        assert second.valid and second.total == pytest.approx(1.0)
