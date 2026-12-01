#!/usr/bin/env python3
"""Assigns the Python unit tests to the shards of pr-checks.yml's python-unit-test-shards job.

A shard is a partition and not a filter: every test file belongs to exactly one
shard, so the shards together run the whole suite. A test file's unit is its
package, the directory directly under tools/tests (or ansible/tests as a whole;
a file directly in tools/tests is the package `tools/tests`).
.github/python-test-shards.yml lists the packages that carry the balance, one
list per shard, from their recorded times. A package it does not list goes to
the shard its name hashes to, so a new package runs in some shard with no edit,
and the table is only kept for balance.

conftest.py at the repository root applies this as `pytest --shard N`. The table
is checked against the test files on disk by tools/tests/ci/scope/test_python_shards.py:
a listed package that has no tests, or one listed twice, fails there.
"""

from __future__ import annotations

import zlib
from pathlib import Path, PurePosixPath

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TABLE = ".github/python-test-shards.yml"
TEST_ROOTS = ("tools/tests", "ansible/tests")


class ShardError(Exception):
    """The shard table is malformed or disagrees with the repository."""


def load_table(root: Path) -> list[list[str]]:
    table = yaml.safe_load((root / TABLE).read_text()) or []
    if not isinstance(table, list) or len(table) < 2 or not all(isinstance(s, list) and s and all(isinstance(p, str) for p in s) for s in table):
        raise ShardError(f"{TABLE} must list at least two shards, each a non-empty list of test packages")
    return table


def package_of(path: str) -> str:
    """The package a test file belongs to, from its repository-relative path."""
    parts = PurePosixPath(path).parts
    if parts[:2] == ("tools", "tests"):
        return "/".join(parts[:3]) if len(parts) > 3 else "tools/tests"
    if parts[:2] == ("ansible", "tests"):
        return "ansible/tests"
    return "/".join(parts[:-1])


def shard_of(package: str, table: list[list[str]]) -> int:
    """The 1-based shard that runs a package: the one that lists it, else the one its name hashes to."""
    for index, packages in enumerate(table, start=1):
        if package in packages:
            return index
    return zlib.crc32(package.encode()) % len(table) + 1


def packages_on_disk(root: Path) -> set[str]:
    return {package_of(path.relative_to(root).as_posix()) for base in TEST_ROOTS for path in (root / base).rglob("test_*.py")}


def check_table(root: Path, table: list[list[str]]) -> list[str]:
    """One message per way the table disagrees with the repository; empty when it agrees."""
    listed = [package for shard in table for package in shard]
    problems = [f"listed more than once: {package}" for package in sorted({p for p in listed if listed.count(p) > 1})]
    problems += [f"listed but has no test files (remove it): {package}" for package in sorted(set(listed) - packages_on_disk(root))]
    return problems
