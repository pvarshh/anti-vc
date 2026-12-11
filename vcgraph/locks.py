"""File locks so scheduled and manual runs never write the same raw data at once."""

from __future__ import annotations

import contextlib
import fcntl

from .records import ROOT

LOCKS = ROOT / "data" / "locks"


class Busy(RuntimeError):
    def __init__(self, name: str):
        super().__init__(f"{name} is already running in another process")
        self.name = name


@contextlib.contextmanager
def held(name: str, wait: bool = False):
    """Hold data/locks/<name>.lock for the block. Raises Busy when another process
    holds it, unless wait is set."""
    LOCKS.mkdir(parents=True, exist_ok=True)
    f = open(LOCKS / f"{name}.lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except BlockingIOError:
        f.close()
        raise Busy(name) from None
    try:
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()
