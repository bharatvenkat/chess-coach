"""Fetch Lichess's puzzle theme tagger (AGPL-3.0) at a pinned commit.
Skips if already there."""

import urllib.request
from pathlib import Path

COMMIT = "8e24b6d5e2b9618e41581a327926e4ac67c610a2"
DEST = Path("/opt/lichess-puzzler/tagger")
BASE = f"https://raw.githubusercontent.com/ornicar/lichess-puzzler/{COMMIT}/tagger"

DEST.mkdir(parents=True, exist_ok=True)
for name in ("cook.py", "model.py", "util.py"):
    if not (DEST / name).exists():
        with urllib.request.urlopen(f"{BASE}/{name}", timeout=120) as response:
            (DEST / name).write_bytes(response.read())
print("tagger at", DEST)
