"""Runs one shard of the unit tests: `pytest --shard N` keeps the test files .github/python-test-shards.yml assigns to shard N.

The assignment is ci.scope.python_shards. Without the option every test runs.

Every run also records the repository files the tests open and fails when one is outside the `python_unit_tests` filter
(ci.scope.read_coverage), so a test cannot depend on a file whose change would not queue it.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from ci.scope import python_shards, read_coverage

ROOT = Path(__file__).resolve().parent
RECORDER = read_coverage.Recorder(ROOT)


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


def pytest_testnodedown(node, error) -> None:
    """On the xdist controller: take the files a worker opened, which it sent in `workeroutput`."""
    RECORDER.opened.update(getattr(node, "workeroutput", {}).get("repo_reads", []))


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    config = session.config
    if hasattr(config, "workeroutput"):
        config.workeroutput["repo_reads"] = sorted(RECORDER.opened)
        return
    if exitstatus not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED) or config.option.collectonly:
        return
    lines = read_coverage.report(ROOT, RECORDER.opened)
    if not lines:
        return
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    reporter.write_sep("=", "files the tests read that the unit-test filter does not cover", red=True)
    for line in lines:
        reporter.write_line(line)
    session.exitstatus = pytest.ExitCode.TESTS_FAILED
