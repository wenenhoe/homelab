"""Folds the timings a run measured into the recorded state.

A role is recorded only when every scenario on disk was timed once and
passed: a partial set would make a shard look faster than it is, a failed
scenario's time is the time to the failure, and a scenario timed twice means
a results file was copied or read twice and no row can be trusted. A role left out keeps its old
entry, whose fingerprint no longer matches, so the next run times it again.
Roles that no longer have Molecule scenarios are dropped.

A role named by --expect (a JSON array, the roles the run was meant to time)
that has no rows at all is reported too: its leg produced nothing.

A leg's whole-run time (`*.wall` files, from MOLECULE_WALL_FILE) is recorded
with its role when the role is. A leg that failed, ran scenarios the role was
not timed on, or was timed twice is reported and left out; the role is still
recorded, since its per-scenario times do not depend on it.

Usage (from tools/): python -m ci.timing.merge --state FILE --results DIR --out FILE [--expect JSON]
`--results` is searched for `*.tsv` files, which `molecule-test-all.sh` writes
when MOLECULE_TIMINGS_FILE is set, and for `*.wall` files, written when MOLECULE_WALL_FILE is set.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from collections.abc import Collection
from datetime import date
from pathlib import Path

from ci.output import write_summary
from ci.scope import molecule_shards
from ci.scope.molecule_scope import REPO_ROOT, ScopeError
from ci.timing import fingerprint, state

Wall = tuple[str, tuple[str, ...], int, int, str]


def legs_of(role: str, names: set[str], walls: list[Wall]) -> tuple[list[dict], list[str]]:
    """The recorded legs of one role, and a line for each leg that could not be recorded."""
    legs: dict[tuple[str, ...], dict] = {}
    problems = []
    seen = [scenarios for wall_role, scenarios, _, _, _ in walls if wall_role == role]
    for wall_role, scenarios, jobs, seconds, result in walls:
        if wall_role != role:
            continue
        label = ", ".join(scenarios) or "no scenarios"
        if seen.count(scenarios) > 1:
            problems.append(f"{role}: leg not recorded at -j (timed more than once: {label})")
        elif result != "passed":
            problems.append(f"{role}: leg not recorded at -j ({result}: {label})")
        elif not scenarios or not set(scenarios) <= names:
            problems.append(f"{role}: leg not recorded at -j (it ran scenarios that were not timed alone: {label})")
        else:
            legs[scenarios] = {"scenarios": list(scenarios), "jobs": jobs, "seconds": seconds}
    return [legs[key] for key in sorted(legs)], sorted(set(problems))


def merge(
    recorded: dict,
    current: dict[str, str],
    on_disk: dict[str, set[str]],
    rows: list[tuple[str, str, int, str]],
    today: date,
    expected: Collection[str] = (),
    walls: list[Wall] = (),
) -> tuple[dict, list[str]]:
    """The new state, and a line for each role that was timed but could not be recorded."""
    measured: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
    for role, scenario, seconds, result in rows:
        measured[role].append((scenario, seconds, result))
    roles = {role: entry for role, entry in recorded["roles"].items() if role in current}
    problems = [f"{role}: no timings received" for role in sorted(set(expected) - set(measured)) if role in current]
    for role, results in sorted(measured.items()):
        if role not in current:
            problems.append(f"{role}: has no Molecule scenarios in this tree")
            continue
        names = [scenario for scenario, _, _ in results]
        if repeated := sorted({name for name in names if names.count(name) > 1}):
            problems.append(f"{role}: not recorded (timed more than once: {', '.join(repeated)})")
            continue
        failed = sorted(scenario for scenario, _, result in results if result != "passed")
        missing = sorted(on_disk[role] - set(names))
        if failed or missing:
            detail = [f"failed: {', '.join(failed)}"] * bool(failed) + [f"not run: {', '.join(missing)}"] * bool(missing)
            problems.append(f"{role}: not recorded ({'; '.join(detail)})")
            continue
        entry = {"fingerprint": current[role], "measured": today.isoformat(), "seconds": {scenario: seconds for scenario, seconds, _ in results}}
        legs, leg_problems = legs_of(role, set(names), walls)
        problems += leg_problems
        if legs:
            entry["legs"] = legs
        roles[role] = entry
    return {"version": state.VERSION, "roles": roles}, problems


def read_results(directory: Path) -> list[tuple[str, str, int, str]]:
    rows = []
    for path in sorted(directory.rglob("*.tsv")):
        rows += state.parse_results(path.read_text(), str(path))
    return rows


def read_walls(directory: Path) -> list[Wall]:
    rows = []
    for path in sorted(directory.rglob("*.wall")):
        rows += state.parse_walls(path.read_text(), str(path))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--expect", default="[]")
    args = parser.parse_args(argv)
    try:
        current = fingerprint.fingerprints(REPO_ROOT)
        rows = read_results(args.results)
        walls = read_walls(args.results)
    except (ScopeError, fingerprint.FingerprintError, state.ResultError) as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    on_disk = {role: molecule_shards.scenarios_on_disk(REPO_ROOT, role) for role in current}
    merged, problems = merge(state.load(args.state), current, on_disk, rows, date.today(), json.loads(args.expect), walls)
    state.save(args.out, merged)
    for problem in problems:
        print(f"::warning::{problem}")
    if problems:
        write_summary("Molecule timings not recorded", problems)
    print(f"Recorded {len(merged['roles'])} of {len(current)} roles")
    return 0


if __name__ == "__main__":
    sys.exit(main())
