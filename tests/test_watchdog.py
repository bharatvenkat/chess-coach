"""The watchdog kills a process that stops making progress, with a stack dump."""

import subprocess
import sys

CODE = """
import subprocess, time
from rl.watchdog import Watchdog
subprocess.Popen(["sleep", "300"])  # a child holding stdout, like a pool worker
dog = Watchdog(timeout=1.0)
for _ in range(3):
    time.sleep(0.2)
    dog.beat("working")
time.sleep(30)  # stuck: no more beats
print("not reached")
"""


def test_watchdog_exits_with_code_3_and_dumps_stacks():
    # Returns only once every holder of the stdout pipe is gone, so this
    # also checks that the watchdog killed the child.
    proc = subprocess.run([sys.executable, "-c", CODE], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 3
    assert "no progress" in proc.stderr and "last: working" in proc.stderr
    assert "most recent call first" in proc.stderr  # faulthandler's thread dump
    assert "not reached" not in proc.stdout
