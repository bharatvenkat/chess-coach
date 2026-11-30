"""Fail fast instead of billing a stuck GPU.

Run 1 hung for two hours with GPU and CPU idle. A Watchdog thread expects
`beat()` at least every `timeout` seconds (generation batches, reward
calls and trainer steps all beat). If the beats stop, it prints every
thread's stack, the stacks of child processes (via py-spy, if installed),
and exits the process with code 3, so the SageMaker job fails and stops.
"""

from __future__ import annotations

import faulthandler
import os
import shutil
import subprocess
import sys
import threading
import time


class Watchdog:
    def __init__(self, timeout: float, label: str = "rl"):
        self.timeout = timeout
        self.label = label
        self._last = time.monotonic()
        self._what = "start"
        self._thread = threading.Thread(target=self._watch, name="watchdog", daemon=True)
        self._thread.start()

    def beat(self, what: str = "") -> None:
        self._last = time.monotonic()
        if what:
            self._what = what

    def _watch(self) -> None:
        while True:
            time.sleep(min(30.0, self.timeout / 4))
            idle = time.monotonic() - self._last
            if idle > self.timeout:
                self._fire(idle)

    def _fire(self, idle: float) -> None:
        print(f"\n[watchdog] no progress for {idle:.0f}s (last: {self._what}); dumping stacks and exiting", file=sys.stderr, flush=True)
        faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
        if shutil.which("py-spy"):
            children = subprocess.run(["pgrep", "-P", str(os.getpid())], capture_output=True, text=True).stdout.split()
            for pid in [str(os.getpid()), *children]:
                print(f"[watchdog] py-spy dump --pid {pid}", file=sys.stderr, flush=True)
                subprocess.run(["py-spy", "dump", "--pid", pid], stderr=subprocess.STDOUT, stdout=sys.stderr, timeout=60)
        sys.stderr.flush()
        os._exit(3)


class _Null:
    def beat(self, what: str = "") -> None:
        pass


NULL = _Null()
