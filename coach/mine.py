"""Mine mistake moments from games.

A moment is one move that throws away at least MIN_DROP of win probability.
Each is tagged tactical (the swing shows up as material or mate within a
short engine line) or other (positional play, endgame technique, allowed
perpetuals). Both are kept; v1 tasks use tactical only.

Usage:
  python -m coach.mine --games data/chesscom/games.json --owner USERNAME --out data/mined
"""

from __future__ import annotations

import argparse
import io
import json
import multiprocessing
import sys
from pathlib import Path

import chess
import chess.pgn

from coach.engine import Engine, Line, win_prob

FAST_NODES = 40_000  # first pass over every position
DEEP_NODES = 400_000  # confirmation pass on candidates
EXTEND_NODES = 100_000  # per search when lengthening a truncated engine line
MIN_DROP = 0.20  # win probability lost by the move
MIN_WP_BEFORE = 0.30  # skip positions that were already lost
PASS1_SLACK = 0.05  # first pass is noisy; let borderline candidates through
HORIZON = 10  # plies of engine line used to measure material
MAX_EXTENSION = 6  # extra plies allowed to finish a capture sequence
MATERIAL_SWING = 2  # pawns; smaller swings are not called tactical
MIN_PLIES = 20
LINE_PLIES = 12  # length of engine lines stored with a moment

PIECE_VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def material(board: chess.Board, color: chess.Color) -> int:
    """Material balance in pawns from `color`'s point of view."""
    total = 0
    for piece_type, value in PIECE_VALUE.items():
        total += value * len(board.pieces(piece_type, color))
        total -= value * len(board.pieces(piece_type, not color))
    return total


def follow(board: chess.Board, moves, horizon: int) -> chess.Board:
    """Play `moves` for `horizon` plies, then keep going while the line is
    still capturing, so material is not counted mid-exchange."""
    end = board.copy()
    for i, move in enumerate(moves):
        if i >= horizon + MAX_EXTENSION:
            break
        if i >= horizon and not end.is_capture(move):
            break
        end.push(move)
    return end


def san_line(board: chess.Board, moves, limit: int = LINE_PLIES) -> list[str]:
    out, b = [], board.copy()
    for move in list(moves)[:limit]:
        out.append(b.san(move))
        b.push(move)
    return out


def classify(m0: int, m_best: int, m_played: int, best: Line, after: Line) -> str | None:
    """Shape of a tactical mistake, or None if the swing is not tactical.

    Tactical means the swing shows up as mate or as at least MATERIAL_SWING
    pawns of material, measured at the end of the engine's lines.

    blunder:    the played move gets punished (material lost, or mated).
    missed_win: the played move is survivable but a better one won material
                or mated.
    """
    mated_after = after.mate is not None and after.mate > 0  # opponent to move, and mating
    mates_best = best.mate is not None and best.mate > 0
    lost, gained = m0 - m_played, m_best - m0
    if mated_after or lost >= MATERIAL_SWING:
        return "blunder"
    if mates_best or gained >= MATERIAL_SWING:
        return "missed_win"
    if m_best - m_played >= MATERIAL_SWING:  # e.g. best wins a pawn, played loses one
        return "blunder" if lost > 0 else "missed_win"
    return None


def analyse_game(
    engine: Engine,
    moves: list[chess.Move],
    start: chess.Board | None = None,
    fast_nodes: int = FAST_NODES,
    deep_nodes: int = DEEP_NODES,
) -> tuple[list[int], list[dict]]:
    """Return (fast eval of every position for the side to move, moments)."""
    boards = [start.copy() if start else chess.Board()]
    for move in moves:
        nxt = boards[-1].copy()
        nxt.push(move)
        boards.append(nxt)

    fast = [engine.analyse(b, fast_nodes)[0] for b in boards]
    moments = []
    for ply, played in enumerate(moves):
        board = boards[ply]
        before = fast[ply].win_prob
        drop = before - (1.0 - fast[ply + 1].win_prob)
        if (
            drop < MIN_DROP - PASS1_SLACK
            or before < MIN_WP_BEFORE - PASS1_SLACK
            or board.legal_moves.count() < 2
            or (fast[ply].pv and fast[ply].pv[0] == played)
        ):
            continue

        best = engine.analyse(board, deep_nodes)[0]
        after = engine.analyse(boards[ply + 1], deep_nodes)[0]
        wp_before, wp_after = best.win_prob, 1.0 - after.win_prob
        if (
            wp_before - wp_after < MIN_DROP
            or wp_before < MIN_WP_BEFORE
            or not best.pv
            or best.pv[0] == played
        ):
            continue

        best = engine.extend(board, best, LINE_PLIES, EXTEND_NODES)
        after = engine.extend(boards[ply + 1], after, LINE_PLIES, EXTEND_NODES)
        mover = board.turn
        m0 = material(board, mover)
        m_best = material(follow(board, best.pv, HORIZON), mover)
        m_played = material(follow(boards[ply + 1], after.pv, HORIZON - 1), mover)
        shape = classify(m0, m_best, m_played, best, after)
        moments.append(
            {
                "ply": ply,
                "move_number": ply // 2 + 1,
                "color": "white" if mover == chess.WHITE else "black",
                "fen": board.fen(),
                "played": board.san(played),
                "best": board.san(best.pv[0]),
                "best_line": san_line(board, best.pv),
                "refutation": san_line(boards[ply + 1], after.pv),
                "cp_best": best.cp,
                "cp_played": -after.cp,
                "mate_best": best.mate,
                "mate_after": after.mate,
                "wp_before": round(wp_before, 4),
                "wp_after": round(wp_after, 4),
                "drop": round(wp_before - wp_after, 4),
                "material_start": m0,
                "material_best": m_best,
                "material_played": m_played,
                "legal_moves": board.legal_moves.count(),
                "category": "tactical" if shape else "other",
                "shape": shape,
            }
        )
    return [line.cp for line in fast], moments


def _base_seconds(time_control: str) -> float | None:
    try:
        return float(time_control.split("+")[0])
    except ValueError:
        return None


_engine: Engine | None = None


def _init_worker() -> None:
    global _engine
    _engine = Engine()


def process_game(game: dict, owner: str | None) -> dict:
    """Analyse one Chess.com game record. Returns {"game": ..., "moments": [...]}."""
    try:
        parsed = chess.pgn.read_game(io.StringIO(game["pgn"]))
        nodes = list(parsed.mainline())
        moves = [n.move for n in nodes]
        clocks = [n.clock() for n in nodes]
        if len(moves) < MIN_PLIES:
            return {"uuid": game["uuid"], "skipped": "too short"}

        evals, moments = analyse_game(_engine, moves, parsed.board())
        owner_color = None
        if owner:
            for color in ("white", "black"):
                if game[color]["username"].lower() == owner.lower():
                    owner_color = color
        base = _base_seconds(game["time_control"])
        for m in moments:
            ply = m["ply"]
            m["id"] = f"{game['uuid']}:{ply}"
            m["game"] = game["uuid"]
            m["by_owner"] = owner_color == m["color"]
            m["mover_rating"] = game[m["color"]]["rating"]
            m["clock_before"] = clocks[ply - 2] if ply >= 2 else base
            m["clock_after"] = clocks[ply]
        record = {
            "uuid": game["uuid"],
            "url": game["url"],
            "end_time": game["end_time"],
            "time_control": game["time_control"],
            "time_class": game["time_class"],
            "owner_color": owner_color,
            "white_rating": game["white"]["rating"],
            "black_rating": game["black"]["rating"],
            "white_result": game["white"]["result"],
            "black_result": game["black"]["result"],
            "start_fen": parsed.board().fen(),
            "moves": [m.uci() for m in moves],
            "clocks": clocks,
            "evals": evals,
        }
        return {"uuid": game["uuid"], "game": record, "moments": moments}
    except Exception as exc:  # one bad game must not stop the run
        return {"uuid": game.get("uuid"), "skipped": f"error: {exc!r}"}


def _star(args):
    return process_game(*args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=Path, required=True, help="Chess.com games JSON")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--owner", help="username whose mistakes get by_owner=true")
    parser.add_argument("--time-class", default="rapid")
    parser.add_argument("--limit", type=int, help="only the most recent N games")
    parser.add_argument("--workers", type=int, default=multiprocessing.cpu_count())
    args = parser.parse_args()

    games = [
        g
        for g in json.loads(args.games.read_text())
        if g["time_class"] == args.time_class and g["rules"] == "chess" and "pgn" in g
    ]
    games.sort(key=lambda g: g["end_time"], reverse=True)
    if args.limit:
        games = games[: args.limit]

    args.out.mkdir(parents=True, exist_ok=True)
    games_path, moments_path = args.out / "games.jsonl", args.out / "moments.jsonl"
    done = set()
    if games_path.exists():  # resume: skip games already analysed
        done = {json.loads(line)["uuid"] for line in games_path.open()}
    todo = [(g, args.owner) for g in games if g["uuid"] not in done]
    print(f"{len(games)} games, {len(done)} already done, {len(todo)} to analyse", file=sys.stderr)

    n_moments = n_skipped = 0
    with (
        multiprocessing.Pool(args.workers, initializer=_init_worker) as pool,
        games_path.open("a") as games_file,
        moments_path.open("a") as moments_file,
    ):
        for i, result in enumerate(pool.imap_unordered(_star, todo), 1):
            if "skipped" in result:
                n_skipped += 1
            else:
                games_file.write(json.dumps(result["game"]) + "\n")
                for moment in result["moments"]:
                    moments_file.write(json.dumps(moment) + "\n")
                n_moments += len(result["moments"])
                games_file.flush()
                moments_file.flush()
            if i % 25 == 0 or i == len(todo):
                print(f"{i}/{len(todo)} games, {n_moments} moments, {n_skipped} skipped", file=sys.stderr)


if __name__ == "__main__":
    main()
