"""Install the pinned Stockfish into /opt/stockfish. Skips if already there."""

import io
import os
import tarfile
import urllib.request
from pathlib import Path

VERSION = "sf_17.1"


def _default_arch() -> str:
    # Docker's x86 emulation on Apple Silicon has no AVX2. The SSE4.1 build
    # gives the same search (same `bench` signature), only slower.
    try:
        flags = Path("/proc/cpuinfo").read_text().split()
    except OSError:
        flags = []
    return "x86-64-avx2" if "avx2" in flags else "x86-64-sse41-popcnt"


ARCH = os.environ.get("STOCKFISH_ARCH") or _default_arch()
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
