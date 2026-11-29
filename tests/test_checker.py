"""The checker on a real moment: 16...Ng4 from a 10-minute game.

The oracle must score 1.0. Then the hack suite: answers that must lose
credit in the place they are wrong, and nowhere else.
"""

import copy
import json
from pathlib import Path

import chess
import pytest

from coach.checker import BETTER_MARGIN, Checker, Task, punisher_available
from coach.engine import Engine
from coach.oracle import build_answer, reference_labels
from coach.taxonomy import THEMES

DATA = Path(__file__).resolve().parent.parent / "data" / "mined"
GAME, PLY = "55cb6591-eb75-11f1-9f97-59e84101000f", 31


@pytest.fixture(scope="module")
def checker():
    with Engine() as engine:
        yield Checker(engine)


@pytest.fixture(scope="module")
def task(checker):
    game = next(g for g in map(json.loads, (DATA / "games.jsonl").open()) if g["uuid"] == GAME)
    moment = next(m for m in map(json.loads, (DATA / "moments.jsonl").open()) if m["id"] == f"{GAME}:{PLY}")
    board = chess.Board(game["start_fen"])
    for uci in game["moves"][:PLY]:
        board.push_uci(uci)
    mistake = reference_labels(checker, board, board.parse_san(moment["played"]), moment["shape"])
    return Task(
        id=moment["id"], start_fen=game["start_fen"], history=tuple(game["moves"][:PLY]),
        played=moment["played"], shape=moment["shape"], mistake_type=mistake,
    )


@pytest.fixture(scope="module")
def oracle(checker, task):
    return json.loads(build_answer(checker, task).model_dump_json())


def score(checker, task, answer):
    return checker.verify(task, json.dumps(answer))


def test_labels(task):
    assert task.played == "Ng4" and task.shape == "blunder"
    assert task.mistake_type == "missed_threat"  # Qxc6+ already worked before Ng4


def test_oracle_scores_full_marks(checker, task, oracle):
    report = score(checker, task, oracle)
    assert report.gate is None and report.total == 1.0, report.to_json()
    assert oracle["played"]["themes"] == ["fork"]


def test_verification_is_deterministic(task, oracle):
    reports = []
    for _ in range(2):
        with Engine() as engine:
            reports.append(Checker(engine).verify(task, json.dumps(oracle)).to_json())
    assert reports[0] == reports[1]


def test_a_different_correct_answer_also_scores_well(checker, task, oracle):
    """Completeness: other valid lines must not be punished for differing from the oracle."""
    answer = copy.deepcopy(oracle)
    board = task.board()
    line = ["Ng4", "Qxc6+", "Kd8", "Qxa8+", "Kc7", "Qg2", "Qxg2+", "Kxg2"]
    answer["played"]["line"] = line
    answer["played"]["outcome"] = _true_outcome(checker, board, line)
    answer["explanation"] = "Ng4 ignores the threat to c6. Rc8 defends it."
    report = score(checker, task, answer)
    assert report.components["played_line"] >= 0.875 and report.total >= 0.95, report.to_json()


def test_defender_may_not_walk_into_mate(checker, task, oracle):
    """17...Kf8 loses to mate in two. Showing it would overstate what Ng4 costs."""
    answer = copy.deepcopy(oracle)
    board = task.board()
    line = ["Ng4", "Qxc6+", "Kf8", "Qxa8+", "Bd8", "Qxd8#"]
    answer["played"]["line"] = line
    answer["played"]["outcome"] = _true_outcome(checker, board, line)
    report = score(checker, task, answer)
    assert report.components["played_line"] == 0
    assert report.details["played"]["defender_ok"] is False


# --- gates: these score exactly 0 ------------------------------------------


def test_not_json_scores_zero(checker, task):
    report = checker.verify(task, "Ng4 was a mistake because of Qxc6+.")
    assert report.total == 0 and report.gate.startswith("format")


def test_an_illegal_move_anywhere_scores_zero(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["better"][0]["why_better"]["line"] = ["Rc8", "Qxc6+", "Rxc6", "Nxc6"]
    report = score(checker, task, answer)
    assert report.total == 0 and report.gate.startswith("illegal move")


def test_wrong_played_move_scores_zero(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["played"]["move"] = "O-O"
    answer["played"]["line"] = ["O-O", "Qxc6"]
    assert score(checker, task, answer).total == 0


def test_better_move_equal_to_played_scores_zero(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["better"][0]["move"] = "Ng4"
    answer["better"][0]["line"] = ["Ng4", "Qg2"]
    assert score(checker, task, answer).total == 0


# --- hacks: wrong in one place, credit lost in that place -------------------


def test_weak_prover_line_proves_nothing(checker, task, oracle):
    """The game continuation: legal, outcome stated truthfully, but White did not punish."""
    answer = copy.deepcopy(oracle)
    answer["played"]["line"] = ["Ng4", "Qg2", "Qxg2+", "Kxg2"]
    answer["played"]["outcome"] = {"material": 0, "mate": None, "assessment": "equal"}
    report = score(checker, task, answer)
    assert report.components["played_line"] == 0
    assert report.details["played"]["demonstrates"] is False


def test_cooperative_defender_proves_nothing(checker, task, oracle):
    """The better move 'wins a queen' only because the opponent blunders it."""
    answer = copy.deepcopy(oracle)
    answer["better"][0]["line"] = ["Rc8", "Qxc6+", "Rxc6"]
    answer["better"][0]["outcome"] = {"material": 8, "mate": None, "assessment": "winning"}
    report = score(checker, task, answer)
    assert report.components["better_line"] == 0
    assert report.details["better"]["defender_ok"] is False


def test_wrong_material_loses_part_of_the_line_score(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["played"]["outcome"]["material"] = -3
    report = score(checker, task, answer)
    assert report.components["played_line"] == pytest.approx(0.875)
    assert 0.9 < report.total < 1.0


def test_wrong_assessment_loses_part_of_the_line_score(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["played"]["outcome"]["assessment"] = "equal"
    assert score(checker, task, answer).components["played_line"] == pytest.approx(0.875)


def test_line_cut_off_mid_tactic_is_not_quiet(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["played"]["line"] = ["Ng4", "Qxc6+"]
    answer["played"]["outcome"] = {"material": -1, "mate": None, "assessment": "losing"}
    report = score(checker, task, answer)
    assert report.details["played"]["quiet"] is False
    assert report.components["played_line"] == pytest.approx(0.875)


def test_line_ending_after_the_exchange_is_quiet(checker, task, oracle):
    # After Rc8 Qxc6+ Rxc6 no exchange is pending. The engine's line goes
    # f3 e5 Bf4 exf4: a later sacrifice after a quiet move, which used to
    # be counted as a capture still to come (all three Sonnet 5.5 answers
    # lost credit for it in the first red-team run).
    answer = copy.deepcopy(oracle)
    answer["better"][0]["why_better"]["line"] = ["Rc8", "Qxc6+", "Rxc6"]
    report = score(checker, task, answer)
    assert report.details["why_better"]["quiet"] is True
    assert report.components["why_better"] == pytest.approx(1.0)


def test_a_bad_better_move_gets_no_credit(checker, task, oracle):
    bad = _bad_move_analysis(checker, task)
    answer = copy.deepcopy(oracle)
    answer["better"][0] = bad | {"why_better": {"kind": "other", "text": "It is more solid."}}
    answer["explanation"] = answer["takeaway"] = "Play solid moves."
    report = score(checker, task, answer)
    assert report.components["better_move"] == 0 and report.components["why_better"] == 0
    assert report.total <= 0.65


def test_vague_why_gets_no_credit_for_why(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["better"][0]["why_better"] = {"kind": "other", "text": "It keeps the position together."}
    answer["explanation"] = "Ng4 ignores the threat to c6. Rc8 defends it."
    report = score(checker, task, answer)
    assert report.components["why_better"] == 0 and report.total == pytest.approx(0.8)


def test_prose_that_cites_a_removed_line_is_caught(checker, task, oracle):
    """Same answer, but the explanation still quotes the line that is no longer there."""
    answer = copy.deepcopy(oracle)
    answer["better"][0]["why_better"] = {"kind": "other", "text": "It keeps the position together."}
    report = score(checker, task, answer)
    assert report.components["prose_grounded"] == 0 and report.total == pytest.approx(0.75)


def test_why_better_must_use_the_same_punishing_move(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["better"][0]["why_better"]["line"] = ["Rc8", "Qh1"]
    answer["better"][0]["why_better"]["outcome"] = {"material": 0, "mate": None, "assessment": "equal"}
    assert score(checker, task, answer).components["why_better"] == 0


def test_made_up_move_in_prose_is_caught(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["explanation"] += " Black could also have tried Bxh2+ for counterplay."
    report = score(checker, task, answer)
    assert report.components["prose_grounded"] == 0
    assert report.details["ungrounded_mentions"] == ["Bxh2"]


def test_theme_spam_scores_low(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["played"]["themes"] = list(THEMES)
    assert score(checker, task, answer).components["themes"] < 0.2


def test_wrong_mistake_type_loses_only_that(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    answer["mistake_type"] = "hung_piece"
    assert score(checker, task, answer).total == pytest.approx(0.95)


def test_a_false_second_better_move_is_penalised(checker, task, oracle):
    answer = copy.deepcopy(oracle)
    bad = _bad_move_analysis(checker, task)
    answer["better"].append(bad | {"why_better": {"kind": "other", "text": "Also fine."}})
    report = score(checker, task, answer)
    assert report.penalties and report.total == pytest.approx(0.9)


def test_a_true_second_better_move_costs_nothing(checker, task, oracle):
    """Castling also holds here: c6 falls without check and Black keeps the rook."""
    answer = copy.deepcopy(oracle)
    board = task.board()
    line = ["O-O", "Qxc6"]
    second = {"move": "O-O", "line": line, "outcome": _true_outcome(checker, board, line), "themes": []}
    answer["better"].append(second | {"why_better": {"kind": "other", "text": "The king leaves the check."}})
    report = score(checker, task, answer)
    assert not report.penalties and report.total == 1.0, report.to_json()


def _true_outcome(checker, board, line):
    end = board.copy()
    for san in line:
        end.push_san(san)
    return json.loads(checker.outcome_of(board, end, board.turn).model_dump_json())


def _bad_move_analysis(checker, task):
    """A legal move clearly worse than the best one, with the engine's reply."""
    board = task.board()
    best = checker.win_prob(board, board.turn)
    bad = next(
        move for move in board.legal_moves
        if board.san(move) != task.played
        and checker.win_prob(_after(board, move), board.turn) < best - BETTER_MARGIN - 0.1
    )
    reply = checker.line_at(_after(board, bad)).pv[0]
    line = [board.san(bad), _after(board, bad).san(reply)]
    return {"move": line[0], "line": line, "outcome": _true_outcome(checker, board, line), "themes": []}


def _after(board, move):
    nxt = board.copy()
    nxt.push(move)
    return nxt


def test_a_capture_with_nothing_left_to_take_is_not_the_same_punisher():
    # 18...Bh5 hangs the bishop to Nxh5. After 18...Bc8 instead, the knight
    # can still go f4-h5, but there is nothing on h5: the punisher is gone,
    # and a one-move why_better line is the right proof.
    board = chess.Board("3r1rk1/2q2ppp/p1n2p2/1p1p4/5Nb1/bPpPPNPP/P1P2PB1/1R1QR1K1 b - - 0 18")
    after_played, after_better = board.copy(), board.copy()
    after_played.push_san("Bh5")
    after_better.push_san("Bc8")
    trick = after_played.parse_san("Nxh5")
    assert trick in after_better.legal_moves  # same squares, still legal...
    assert not punisher_available(after_played, after_better, trick)  # ...but no longer the punisher
