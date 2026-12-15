"""Pull requests whose notes the maintainer has read, kept beside the summary and valid only for the notes that were read.

An entry holds a fingerprint of the pull request's updates, release notes and matched lines as the summary showed them. A pull request that
Renovate updates to a newer release, or whose notes gain a flag, has another fingerprint, so what was read no longer covers it. The file is the
maintainer's own and is never read by anything that merges into a protected branch without the branch name typed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

FILE = "acknowledged.json"


class AckError(Exception):
    """The acknowledgement file cannot be read as one."""


def fingerprint(updates: Sequence[Mapping[str, str]], notes: str, flags: Sequence[Mapping[str, str]]) -> str:
    """A digest of what a reader sees of one pull request: its updates, its release notes and the lines that matched."""
    record = {
        "updates": [[update["name"], update["old"], update["new"]] for update in updates],
        "notes": notes,
        "flags": [[flag["category"], flag["line"]] for flag in flags],
    }
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def path_for(summary: Path) -> Path:
    return summary.with_name(FILE)


def load(path: Path) -> dict[int, str]:
    """The acknowledged pull requests by number, with the fingerprint each was read at; none when there is no file."""
    if not path.is_file():
        return {}
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        entries = {int(number): fingerprint_ for number, fingerprint_ in record["acknowledged"].items()}
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError) as error:
        raise AckError(f"{path} is not an acknowledgement file: {error!r}; delete it to start again") from error
    if not all(isinstance(value, str) for value in entries.values()):
        raise AckError(f"{path} is not an acknowledgement file: a fingerprint is not text; delete it to start again")
    return entries


def save(path: Path, entries: Mapping[int, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"acknowledged": {str(number): value for number, value in sorted(entries.items())}}, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def current(entries: Mapping[int, str], fingerprints: Mapping[int, str]) -> set[int]:
    """The pull requests whose acknowledgement still covers what they hold: the fingerprint is the one read, and not empty."""
    return {number for number, value in entries.items() if value and fingerprints.get(number) == value}


def expired(entries: Mapping[int, str], fingerprints: Mapping[int, str]) -> set[int]:
    """The acknowledged pull requests that are open but hold something other than what was read."""
    return {number for number in entries if number in fingerprints and number not in current(entries, fingerprints)}


def keep_open(entries: Mapping[int, str], open_numbers: Collection[int]) -> dict[int, str]:
    return {number: value for number, value in entries.items() if number in open_numbers}
