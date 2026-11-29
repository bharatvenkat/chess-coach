import chess

from coach.engine import Engine, Line
from coach.material import follow, material
from coach.mine import analyse_game, classify


def _moves(sans):
    board, out = chess.Board(), []
    for san in sans:
        out.append(board.push_san(san))
    return out


def test_material_counts_from_each_side():
    board = chess.Board("4k3/8/8/8/8/8/8/Q3K3 w - - 0 1")
    assert material(board, chess.WHITE) == 9
    assert material(board, chess.BLACK) == -9


def test_follow_finishes_a_capture_sequence_past_the_horizon():
    board = chess.Board()
    moves = _moves(["e4", "d5", "exd5", "Qxd5", "Nc3"])
    # Horizon 2 would stop after ...d5; the two captures that follow are played out.
    end = follow(board, moves, horizon=2)
    assert end.fullmove_number == 3 and end.turn == chess.WHITE


def test_scholars_mate_blunder_is_mined():
    moves = _moves(["e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6", "Qxf7#"])
    with Engine() as engine:
        evals, moments = analyse_game(engine, moves, fast_nodes=20_000, deep_nodes=50_000)
    assert len(evals) == len(moves) + 1
    blunder = next(m for m in moments if m["ply"] == 5)
    assert blunder["played"] == "Nf6"
    assert blunder["refutation"] == ["Qxf7#"]
    assert blunder["shape"] == "blunder" and blunder["category"] == "tactical"
    assert blunder["mate_after"] == 1


def _line(mate=None):
    return Line(cp=0, mate=mate, pv=())


def test_classify_by_material_and_mate():
    quiet = _line()
    assert classify(0, 0, -3, quiet, quiet) == "blunder"  # played loses a piece
    assert classify(0, 5, 0, quiet, quiet) == "missed_win"  # best wins a rook
    assert classify(0, 1, -1, quiet, quiet) == "blunder"  # two pawns apart between lines
    assert classify(0, 0, -1, quiet, quiet) is None  # a single pawn is not enough
    assert classify(0, 0, 0, quiet, _line(mate=3)) == "blunder"  # opponent mates
    assert classify(0, 0, 0, _line(mate=2), quiet) == "missed_win"  # mover had a mate
    assert classify(0, 0, 0, quiet, _line(mate=-4)) is None  # opponent is the one getting mated
