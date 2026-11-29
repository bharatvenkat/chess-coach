import chess
import pytest

from coach.engine import Engine, win_prob


def test_win_prob_is_symmetric_and_monotonic():
    assert win_prob(0) == pytest.approx(0.5)
    assert win_prob(300) + win_prob(-300) == pytest.approx(1.0)
    assert win_prob(100) < win_prob(300) < win_prob(900)


def test_same_position_gets_same_result_regardless_of_history():
    a = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3")
    b = chess.Board()
    with Engine() as engine:
        first = engine.analyse(a, 20_000)[0]
        engine.analyse(b, 20_000)
        second = engine.analyse(a, 20_000)[0]
    assert first == second


def test_checkmate_is_scored_without_searching():
    mated = chess.Board("r1bqkb1r/pppp1Qpp/2n2n2/4p3/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 0 4")
    with Engine() as engine:
        line = engine.analyse(mated, 1_000)[0]
    assert line.mate == 0 and line.win_prob < 1e-6


def test_extend_lengthens_a_truncated_line():
    board = chess.Board()
    with Engine() as engine:
        line = engine.analyse(board, 5_000)[0]
        short = type(line)(cp=line.cp, mate=line.mate, pv=line.pv[:1])
        full = engine.extend(board, short, plies=8, nodes=5_000)
    assert len(full.pv) >= 8 and full.pv[0] == line.pv[0]
    check = board.copy()
    for move in full.pv:
        assert move in check.legal_moves
        check.push(move)
