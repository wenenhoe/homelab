"""One landing at a time per base branch, across the runs of a clone.

Two runs landing on one base would each push a branch built on a base the other is about to change, and each merge would send the other
back to rebuild. The run that comes second waits for the first to finish and then lands on what the first left. The lock is an advisory
`flock` on a file beside the kept branches' records: the system releases it when the holder's process ends, however it ends, so a run that
died leaves nothing to clear.
"""

from __future__ import annotations

import fcntl
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

LOCKS_DIR = "locks"
POLL_SECONDS = 5.0


@contextmanager
def landing_lock(common_dir: Path, base: str, say: Callable[[str], None], sleep: Callable[[float], None] = time.sleep) -> Iterator[None]:
    """Hold the landing lock of `base` for the block, waiting (and saying so once) while another run holds it."""
    directory = common_dir / "land-series" / LOCKS_DIR
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(directory / f"{base.replace('/', '-')}.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        waited = False
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not waited:
                    say(f"another run is landing on {base}; waiting for it to finish")
                    waited = True
                sleep(POLL_SECONDS)
        if waited:
            say(f"the other run has finished landing on {base}")
        yield
    finally:
        os.close(descriptor)
