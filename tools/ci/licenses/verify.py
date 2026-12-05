#!/usr/bin/env python3
"""Is every pin's licence one the repository may adopt, and is it still the one on record?

Three questions, asked of the registry (ci.licenses.registry) and the pins the tree
holds (ci.licenses.pins), for the rule of
docs/decisions/0090-licences-of-adopted-software/revision-000.md:

- Has every pin an entry, and every entry a pin? A pin with none has no licence on
  record, and an entry with no pin is evidence about nothing.
- Is every entry's licence OSI-approved? An exception is the two the decision names.
- For each pin that is new or at another version than on the base, does the licence
  its publisher states now equal the entry's? That is the file on the upstream's
  default branch, or the package index's metadata for the locked version. A text that
  is not one of the licences ci.licenses.texts knows does not equal anything.

A failure of any of them fails the run, an unreachable source included: a licence that
could not be read has not been shown to be the one on record. Standard library only.

Usage (from tools/): python -m ci.licenses.verify [--base REVISION | --all]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from ci.checksums.pins import PinError
from ci.images.remote import RemoteError
from ci.licenses import osi, sources
from ci.licenses.pins import Pin, discover
from ci.licenses.registry import ENTRIES, Entry, Kind, validate
from ci.output import write_summary

REPO_ROOT = Path(__file__).resolve().parents[3]

Reader = Callable[[str], str]


def standing(entries: tuple[Entry, ...], pins: set[Pin]) -> list[str]:
    """What is wrong with the registry as it stands, without reading any source."""
    problems: list[str] = []
    held = {pin.key for pin in pins}
    recorded = {entry.key for entry in entries if entry.kind is not Kind.EXCEPTION}
    problems += [
        f"{kind.value} {name}: the tree pins it and the registry has no entry, so its licence is not on record"
        for kind, name in sorted(held - recorded, key=_label)
    ]
    problems += [f"{kind.value} {name}: the registry has an entry and nothing in the tree pins it" for kind, name in sorted(recorded - held, key=_label)]
    for entry in entries:
        if entry.kind is Kind.EXCEPTION:
            continue
        try:
            accepted = osi.approved(entry.spdx)
        except ValueError as exc:
            problems.append(f"{entry.kind.value} {entry.name}: {exc}")
            continue
        if not accepted:
            problems.append(f"{entry.kind.value} {entry.name}: {entry.spdx} is not OSI-approved")
    return problems


def _label(key: tuple[Kind, str]) -> tuple[str, str]:
    return key[0].value, key[1]


def compare(entry: Entry, pin: Pin, file_licence: Reader = sources.file_licence, package_licence: Reader = sources.package_licence) -> str | None:
    """None when the licence its publisher states is the entry's, else what differs."""
    try:
        if entry.kind is Kind.PYTHON:
            stated = package_licence(entry.sources[0].format(name=pin.name, version=pin.version))
            return None if stated == entry.published else f"{pin.version} is published as {stated!r} and the entry records {entry.published!r}"
        found = {file_licence(url) for url in entry.sources}
    except sources.SourceError as exc:
        return str(exc)
    expected = set(osi.identifiers(entry.spdx))
    if found != expected:
        return f"the licence files read as {', '.join(sorted(found))} and the entry records {entry.spdx}"
    return None


def changed(now: set[Pin], before: set[Pin]) -> list[Pin]:
    """The pins that are new, or held at another version than before."""
    return sorted(now - before, key=lambda pin: pin.sort_key)


def base_pins(root: Path, revision: str) -> set[Pin]:
    """The pins of the tree at a revision, read from a copy of it made for the purpose."""
    with tempfile.TemporaryDirectory() as tmp:
        archive = subprocess.run(["git", "archive", revision], cwd=root, stdout=subprocess.PIPE, check=True).stdout
        subprocess.run(["tar", "-x", "-C", tmp], input=archive, check=True)
        return discover(Path(tmp))


def check_pins(
    entries: tuple[Entry, ...], pins: list[Pin], file_licence: Reader = sources.file_licence, package_licence: Reader = sources.package_licence
) -> list[str]:
    by_key = {entry.key: entry for entry in entries}
    problems = []
    for pin in pins:
        entry = by_key.get(pin.key)
        if entry is None:
            continue  # reported by `standing`
        if difference := compare(entry, pin, file_licence, package_licence):
            problems.append(f"{pin.kind.value} {pin.name} {pin.version}: {difference}")
    return problems


def main(argv: list[str] | None = None, root: Path = REPO_ROOT, entries: tuple[Entry, ...] = ENTRIES) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--base", metavar="REVISION", help="read the sources of the pins that are new or at another version than at this revision")
    scope.add_argument("--all", action="store_true", help="read the sources of every pin")
    args = parser.parse_args(argv)
    try:
        validate(entries)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        pins = discover(root)
    except (RemoteError, PinError) as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    problems = standing(entries, pins)
    to_read: list[Pin] = []
    if args.all:
        to_read = sorted(pins, key=lambda pin: pin.sort_key)
    elif args.base:
        to_read = changed(pins, base_pins(root, args.base))
    problems += check_pins(entries, to_read)
    lines = [f"{len(pins)} pins, {len(entries)} entries, {len(to_read)} read from their sources", *problems]
    print("\n".join(f"::error::{line}" if line in problems else line for line in lines))
    write_summary("Licence check", lines)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
