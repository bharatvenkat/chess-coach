import chess
import pytest

from coach.lines import LineError, canonical, move_mentions, parse_san, replay

SCHOLARS = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3"


@pytest.mark.parametrize("san", ["Nf6", "Nf6+", "Nf6!?", "3...Nf6", " Nf6 ", "Ng8f6"])
def test_parse_san_forgives_notation_slips(san):
    board = chess.Board(SCHOLARS)
    assert parse_san(board, san) == chess.Move.from_uci("g8f6")


def test_parse_san_accepts_zero_castling():
    board = chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    assert parse_san(board, "0-0") == chess.Move.from_uci("e1g1")
    assert parse_san(board, "0-0-0") == chess.Move.from_uci("e1c1")


@pytest.mark.parametrize("san", ["Nf3", "Qxf7", "Ke9", "banana", "", "N"])
def test_parse_san_rejects_illegal_moves(san):
    with pytest.raises(ValueError):
        parse_san(chess.Board(SCHOLARS), san)


def test_parse_san_rejects_ambiguous_moves():
    board = chess.Board("4k3/8/8/8/8/8/4K3/R6R w - - 0 1")  # both rooks can reach d1
    with pytest.raises(ValueError):
        parse_san(board, "Rd1")
    assert parse_san(board, "Rad1") == chess.Move.from_uci("a1d1")


def test_replay_returns_each_position():
    positions = replay(chess.Board(SCHOLARS), ["Nf6", "Qxf7"])
    assert len(positions) == 2 and positions[-1].is_checkmate()


def test_replay_reports_the_first_illegal_move():
    with pytest.raises(LineError) as info:
        replay(chess.Board(SCHOLARS), ["Nf6", "Qxf7#", "Kxf7"])
    assert info.value.index == 2 and info.value.san == "Kxf7"


def test_replay_does_not_mutate_the_board():
    board = chess.Board(SCHOLARS)
    replay(board, ["Nf6"])
    assert board.fen() == SCHOLARS


def test_canonical_normalises_notation():
    assert canonical(chess.Board(SCHOLARS), ["Nf6!", "Qxf7"]) == ["Nf6", "Qxf7#"]


def test_move_mentions_finds_moves_but_not_bare_squares():
    text = "After Nf6 the queen takes with Qxf7#. The pawn on e4 and the square f7 matter; 0-0 was safer than exd5 or e8=Q."
    assert move_mentions(text) == ["Nf6", "Qxf7", "O-O", "exd5", "e8=Q"]


def test_move_mentions_ignores_ordinary_words():
    assert move_mentions("Black resigned. Be careful: Bad bishops and Knights on b3.") == []
