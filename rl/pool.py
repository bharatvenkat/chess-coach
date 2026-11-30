"""A process pool where every worker owns one pinned Stockfish (coach.engine).

python-chess drives each engine from a non-daemon background thread. A
worker that never closes its engine therefore cannot exit, and the pool's
shutdown hangs after all the work is done. Each worker registers the
engine's close() with multiprocessing's exit hooks, which run before the
interpreter waits on threads.
"""

from __future__ import annotations

import multiprocessing
import multiprocessing.util
from concurrent.futures import ProcessPoolExecutor

from coach.engine import Engine

engine: Engine | None = None  # the worker's engine, set by the initializer


def _init(extra) -> None:
    global engine
    engine = Engine()
    multiprocessing.util.Finalize(None, engine.close, exitpriority=100)
    if extra is not None:
        extra(engine)


def engine_pool(workers: int, extra=None) -> ProcessPoolExecutor:
    """`extra(engine)` runs once in each worker after its engine starts.

    Workers are spawned, never forked: the pool starts its workers lazily,
    and during training that is after CUDA and the trainer's threads are
    up. A forked child of such a process can deadlock (it did, at exit, in
    the first SageMaker smoke job)."""
    return ProcessPoolExecutor(
        workers, mp_context=multiprocessing.get_context("spawn"), initializer=_init, initargs=(extra,)
    )
