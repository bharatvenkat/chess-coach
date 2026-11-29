"""Install the pinned Stockfish into /opt/stockfish. Skips if already there."""

import io
import os
import tarfile
import urllib.request
from pathlib import Path

VERSION = "sf_17.1"
ARCH = os.environ.get("STOCKFISH_ARCH", "x86-64-avx2")
DEST = Path("/opt/stockfish")
URL = f"https://github.com/official-stockfish/Stockfish/releases/download/{VERSION}/stockfish-ubuntu-{ARCH}.tar"

if not (DEST / "stockfish").exists():
    DEST.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(URL, timeout=300) as response:
        archive = tarfile.open(fileobj=io.BytesIO(response.read()))
    member = next(m for m in archive.getmembers() if m.name.endswith(f"stockfish-ubuntu-{ARCH}"))
    (DEST / "stockfish").write_bytes(archive.extractfile(member).read())
    (DEST / "stockfish").chmod(0o755)
print("stockfish at", DEST / "stockfish")
