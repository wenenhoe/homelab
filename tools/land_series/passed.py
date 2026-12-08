"""Checks that passed on a state of the code, remembered so a later replay of the same state does not run them again.

A replay that fails at the third layer used to leave nothing of the two before it, and the delivery of a series that a fix changes
reran every check of every layer. A pass is kept on this machine, outside any clone, under a key that holds what the check can see:
the trees and messages of the pull request's commits up to the one checked, the tree it was judged against, the command, and the
hooks skipped. Trees stand for the code and not the commits, since `git am` makes new commits each run and the same trees.

Only a pass is kept. A check that failed, or could not run, is run again, and so is every check after a week, since what a pass
rested on outside the tree (an image, a browser, the network) drifts. A pass older than that is deleted whenever a new one is recorded.
"""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

MAX_AGE_SECONDS = 7 * 24 * 3600


def cache_dir(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    base = Path(env["XDG_CACHE_HOME"]) if env.get("XDG_CACHE_HOME") else Path(env.get("HOME", "~")).expanduser() / ".cache"
    return base / "homelab" / "land-series" / "passed"


def age(seconds: float) -> str:
    """How long ago, as a person reads it."""
    if seconds < 90:
        return f"{round(seconds)}s ago"
    if seconds < 90 * 60:
        return f"{round(seconds / 60)}m ago"
    if seconds < 36 * 3600:
        return f"{round(seconds / 3600)}h ago"
    return f"{round(seconds / 86400)}d ago"


@dataclass(frozen=True)
class Passed:
    """The passes remembered in `root`. `reuse` False still records a pass but never believes one, which is what a fresh run asks for."""

    root: Path = field(default_factory=cache_dir)
    reuse: bool = True
    clock: Callable[[], float] = time.time

    @staticmethod
    def key(parts: Sequence[str]) -> str:
        """The name of a pass: a hash of what the check could see. A part may hold any text, so each is hashed before they are joined."""
        return hashlib.sha256("".join(hashlib.sha256(part.encode("utf-8", errors="surrogateescape")).hexdigest() for part in parts).encode()).hexdigest()

    def seen(self, key: str) -> str | None:
        """How long ago the check passed under `key`, or None when it did not or the pass is too old to believe."""
        if not self.reuse:
            return None
        try:
            then = float((self.root / key).read_text())
        except OSError, ValueError:
            return None
        elapsed = self.clock() - then
        return age(max(elapsed, 0.0)) if elapsed <= MAX_AGE_SECONDS else None

    def record(self, key: str) -> None:
        """Remember a pass, and forget those too old to be believed. A cache that cannot be written is not a failure of the check."""
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / key).write_text(f"{self.clock():.0f}")
            self._forget_old()
        except OSError:
            return

    def _forget_old(self) -> None:
        """Delete each pass written more than a week ago, by the time the file was written."""
        cutoff = self.clock() - MAX_AGE_SECONDS
        for path in self.root.iterdir():
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                continue
