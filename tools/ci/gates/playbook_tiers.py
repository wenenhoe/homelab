#!/usr/bin/env python3
"""Checks that every playbook is listed with the layer that tests its own tasks (ADR 0126).

`ansible/tests/playbook_tiers.toml` names each file in `ansible/playbooks/` with a
tier and, for every tier but `roles-only`, the files that hold the test. A
playbook with no test is `none` with a reason, so a new playbook cannot go
untested unnoticed. The check fails on:

- a playbook missing from the list, and an entry whose playbook is gone;
- a tier outside the set, or an entry with no tier;
- `none` with no reason;
- a tier other than `roles-only` or `none` with no tests, or a test file that does not exist.

It does not run or read the tests: that a named file really exercises the playbook is for review.

Runs in pre-commit, with the standard library alone. The list is TOML and not YAML because `ansible-lint` reads every YAML file under `ansible/` as a playbook.

Usage (from tools/): python -m ci.gates.playbook_tiers
"""

from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
PLAYBOOKS_DIR = "ansible/playbooks"
REGISTRY = "ansible/tests/playbook_tiers.toml"

TIERS = ("roles-only", "static", "control-node", "platform", "gate", "none")
NEEDS_TESTS = ("static", "control-node", "platform", "gate")


@dataclass(frozen=True)
class Violation:
    name: str
    rule: str
    message: str


def check(entries: object, playbooks: set[str], root: Path = REPO_ROOT) -> list[Violation]:
    """Every rule the registry breaks, for the playbook file names found and the registry as read."""
    if not isinstance(entries, dict):
        return [Violation(REGISTRY, "shape", "is not a mapping of playbook file name to entry")]
    violations = [Violation(name, "unlisted", "has no entry, so nothing says what tests it") for name in sorted(playbooks - entries.keys())]
    for name, entry in entries.items():
        if name not in playbooks:
            violations.append(Violation(name, "stale", f"is listed but {PLAYBOOKS_DIR}/{name} does not exist"))
            continue
        tier = entry.get("tier") if isinstance(entry, dict) else None
        if tier not in TIERS:
            violations.append(Violation(name, "tier", f"has tier {tier!r}, which is not one of {', '.join(TIERS)}"))
            continue
        if tier == "none" and not str(entry.get("reason") or "").strip():
            violations.append(Violation(name, "reason", "is tier none with no reason"))
        if tier not in NEEDS_TESTS:
            continue
        tests = entry.get("tests")
        if not isinstance(tests, list) or not tests:
            violations.append(Violation(name, "tests", f"is tier {tier} with no test files named"))
            continue
        violations.extend(Violation(name, "test-missing", f"names {path}, which does not exist") for path in tests if not (root / str(path)).is_file())
    return violations


def main() -> int:
    playbooks = {path.name for path in (REPO_ROOT / PLAYBOOKS_DIR).iterdir() if path.suffix in (".yaml", ".yml")}
    try:
        entries = tomllib.loads((REPO_ROOT / REGISTRY).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"{REGISTRY}: {exc}", file=sys.stderr)
        return 1
    if not playbooks:
        print(f"{PLAYBOOKS_DIR}: holds no playbook, so nothing was checked", file=sys.stderr)
        return 1
    violations = check(entries, playbooks)
    for violation in violations:
        print(f"{violation.name}: {violation.rule}: {violation.message}", file=sys.stderr)
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
