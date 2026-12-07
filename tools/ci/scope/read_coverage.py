#!/usr/bin/env python3
"""The repository files the unit tests open, and the ones no `python_unit_tests` glob covers.

`python_unit_tests` in `.github/detect-changes-filters.yml` decides whether a pull request runs the unit tests. A test that
reads a file outside every glob can be turned red by a change that never queues it. The root `conftest.py` installs a
`Recorder` for the whole run and fails the session when `uncovered` finds such a file, so a test that starts reading a
new tree fails in the change that adds it, which is a `tools/**` change and does run the tests.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from ci.scope import filter_scope

FILTER = "python_unit_tests"
# Trees a run creates or fills that are not repository content.
IGNORED_PARTS = frozenset({".git", ".venv", "__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", ".mypy_cache"})
WRITING = os.O_WRONLY | os.O_RDWR


class Recorder:
    """An audit hook that notes every file under `root` the process opens for reading, by the path it was given."""

    def __init__(self, root: Path) -> None:
        self.root = Path(os.path.abspath(root))
        self.opened: set[str] = set()
        sys.addaudithook(self)

    def __call__(self, event: str, args: tuple) -> None:
        if event != "open" or not isinstance(args[0], str | bytes | os.PathLike) or (args[2] or 0) & WRITING:
            return
        path = os.path.normpath(os.path.join(os.getcwd(), os.fsdecode(args[0])))
        if path.startswith(f"{self.root}{os.sep}"):
            self.opened.add(path)


def uncovered(root: Path, opened: Iterable[str], globs: list[str]) -> list[str]:
    """The repo-relative paths among `opened` that exist, are repository content and match no glob."""
    found = []
    for path in sorted(set(opened)):
        relative = PurePosixPath(Path(path).relative_to(root).as_posix())
        if IGNORED_PARTS & set(relative.parts) or not (root / relative).is_file():
            continue
        if not any(relative.full_match(glob) for glob in globs):
            found.append(str(relative))
    return found


def report(root: Path, opened: Iterable[str]) -> list[str]:
    """The lines that tell a person which files the filter does not cover, empty when it covers them all."""
    missing = uncovered(root, opened, filter_scope.globs_of(root, FILTER))
    if not missing:
        return []
    return [
        f"{filter_scope.FILTERS_FILE}: the `{FILTER}` filter has no glob for {len(missing)} file(s) the tests opened, so a change to one",
        "would not queue the unit tests. Add a glob that covers them:",
        *[f"  {path}" for path in missing[:20]],
        *([f"  ... and {len(missing) - 20} more"] if len(missing) > 20 else []),
    ]
