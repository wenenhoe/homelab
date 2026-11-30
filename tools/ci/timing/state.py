"""The record of how long each Molecule scenario took, and the tree it was measured on.

One JSON file holds it, `{"version": 1, "roles": {role: entry}}`, where an
entry is `{"fingerprint": ..., "measured": "YYYY-MM-DD", "seconds": {scenario: n}}`,
plus `"legs": [{"scenarios": [...], "jobs": n, "seconds": n}]` when the role's legs
were also run side by side: the time each leg took as a whole, contention included.
A file that is missing, unreadable or of another version reads as empty, so
the run measures every role again instead of trusting numbers it cannot read.
"""

from __future__ import annotations

import json
from pathlib import Path

VERSION = 1
RESULT_FIELDS = 4
WALL_FIELDS = 5


class ResultError(Exception):
    """A results file that `molecule-test-all.sh` could not have written."""


def empty() -> dict:
    return {"version": VERSION, "roles": {}}


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except OSError, ValueError:
        return empty()
    if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("roles"), dict):
        return empty()
    return data


def save(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def parse_results(text: str, source: str = "results") -> list[tuple[str, str, int, str]]:
    """`role<TAB>scenario<TAB>seconds<TAB>result` rows, as `molecule-test-all.sh` writes them."""
    rows = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != RESULT_FIELDS or not fields[2].isdigit():
            raise ResultError(f"{source}:{number}: expected role, scenario, seconds and result separated by tabs, got {line!r}")
        rows.append((fields[0], fields[1], int(fields[2]), fields[3]))
    return rows


def parse_walls(text: str, source: str = "walls") -> list[tuple[str, tuple[str, ...], int, int, str]]:
    """`role<TAB>scenarios<TAB>jobs<TAB>seconds<TAB>result` rows, as `molecule-test-all.sh` writes to MOLECULE_WALL_FILE.

    The scenarios are comma-separated and come back sorted, so one leg reads the same whatever order it ran in.
    """
    rows = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != WALL_FIELDS or not fields[2].isdigit() or not fields[3].isdigit():
            raise ResultError(f"{source}:{number}: expected role, scenarios, jobs, seconds and result separated by tabs, got {line!r}")
        rows.append((fields[0], tuple(sorted(filter(None, fields[1].split(",")))), int(fields[2]), int(fields[3]), fields[4]))
    return rows
