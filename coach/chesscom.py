"""Download a player's public games from the Chess.com published-data API.

Usage: python -m coach.chesscom USERNAME --months 12 --out data/chesscom/games.json
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

API = "https://api.chess.com/pub/player/{user}/games/archives"
HEADERS = {"User-Agent": "chess-coach/0.1"}


def _get(url: str) -> dict:
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def fetch_games(user: str, months: int) -> list[dict]:
    archives = _get(API.format(user=user.lower()))["archives"]
    games: list[dict] = []
    for url in archives[-months:]:
        games.extend(_get(url)["games"])
    return games


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("--months", type=int, default=12)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    games = fetch_games(args.username, args.months)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(games))
    print(f"wrote {len(games)} games to {args.out}")


if __name__ == "__main__":
    main()
