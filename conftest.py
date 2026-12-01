"""Runs one shard of the unit tests: `pytest --shard N` keeps the test files .github/python-test-shards.yml assigns to shard N.

The assignment is ci.scope.python_shards. Without the option every test runs.
"""

from __future__ import annotations

import pytest
from ci.scope import python_shards


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--shard", type=int, default=None, metavar="N", help="run only the test packages assigned to shard N of .github/python-test-shards.yml")


def _table(config: pytest.Config) -> list[list[str]]:
    try:
        table = python_shards.load_table(config.rootpath)
    except python_shards.ShardError as error:
        raise pytest.UsageError(str(error)) from error
    shard = config.getoption("--shard")
    if not 1 <= shard <= len(table):
        raise pytest.UsageError(f"--shard {shard}: the table has {len(table)} shards")
    return table


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    shard = config.getoption("--shard")
    if shard is None:
        return
    table = _table(config)
    kept, dropped = [], []
    for item in items:
        package = python_shards.package_of(item.path.relative_to(config.rootpath).as_posix())
        (kept if python_shards.shard_of(package, table) == shard else dropped).append(item)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = kept
