"""Tests for ci.scope.python_shards and the repository-root conftest.py that applies it.

The rules are exercised on small temporary trees, and the real table is checked
against the real tree and against the shard list of pr-checks.yml.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import ClassVar

import pytest
import yaml
from ci.scope import python_shards as ps

REPO_ROOT = ps.REPO_ROOT
WORKFLOW = REPO_ROOT / ".github/workflows/pr-checks.yml"


def table_file(root: Path, text: str) -> None:
    path = root / ps.TABLE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def touch(root: Path, path: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text("")


class TestPackageOf:
    @pytest.mark.parametrize(
        ("path", "package"),
        [
            ("tools/tests/doc_site/test_page.py", "tools/tests/doc_site"),
            ("tools/tests/ci/gates/test_matrix_gate.py", "tools/tests/ci"),
            ("tools/tests/test_shared.py", "tools/tests"),
            ("ansible/tests/test_backup_plan.py", "ansible/tests"),
            ("elsewhere/deep/test_x.py", "elsewhere/deep"),
        ],
        ids=["a package", "a nested directory is its package", "a file directly in tools/tests", "ansible/tests is one package", "outside both roots"],
    )
    def test_a_test_file_belongs_to_one_package(self, path, package):
        assert ps.package_of(path) == package


class TestShardOf:
    TABLE: ClassVar[list[list[str]]] = [["tools/tests/a", "ansible/tests"], ["tools/tests/b"]]

    @pytest.mark.parametrize(("package", "shard"), [("tools/tests/a", 1), ("ansible/tests", 1), ("tools/tests/b", 2)], ids=["first", "also first", "second"])
    def test_a_listed_package_runs_in_the_shard_that_lists_it(self, package, shard):
        assert ps.shard_of(package, self.TABLE) == shard

    @pytest.mark.parametrize(
        ("package", "shards", "shard"),
        [("tools/tests/new_package", 2, 2), ("tools/tests/other_one", 2, 1), ("tools/tests/new_package", 3, 1), ("tools/tests/other_one", 3, 3)],
        ids=["two-a", "two-b", "three-a", "three-b"],
    )
    def test_an_unlisted_package_runs_in_the_shard_its_name_hashes_to(self, package, shards, shard):
        # The values are fixed so that a hash that differs between processes, such as `hash()`, fails: every shard has to agree.
        assert ps.shard_of(package, [["tools/tests/a"]] * shards) == shard


class TestLoadTable:
    @pytest.mark.parametrize(
        "text",
        ["- [a]\n", "a: [b, c]\n", "- [a]\n- []\n", "- [a]\n- [1]\n", "- [a]\n- b\n", "# nothing\n"],
        ids=["one shard", "a mapping", "an empty shard", "a non-string package", "a shard that is not a list", "an empty file"],
    )
    def test_a_malformed_table_is_an_error(self, root, text):
        table_file(root, text)
        with pytest.raises(ps.ShardError, match="at least two shards"):
            ps.load_table(root)

    def test_the_shards_are_read_in_order(self, root):
        table_file(root, "- [tools/tests/a]\n- [tools/tests/b, tools/tests/c]\n")
        assert ps.load_table(root) == [["tools/tests/a"], ["tools/tests/b", "tools/tests/c"]]


class TestCheckTable:
    @pytest.fixture
    def tree(self, root):
        for path in ("tools/tests/a/test_one.py", "tools/tests/b/sub/test_two.py", "ansible/tests/test_three.py", "tools/tests/test_four.py"):
            touch(root, path)
        return root

    def test_a_table_that_matches_the_tree_has_no_problem(self, tree):
        assert ps.check_table(tree, [["tools/tests/a", "ansible/tests"], ["tools/tests/b"]]) == []

    def test_a_package_may_be_left_unlisted(self, tree):
        assert ps.check_table(tree, [["tools/tests/a"], ["tools/tests/b"]]) == []

    def test_a_package_listed_twice_is_named(self, tree):
        assert ps.check_table(tree, [["tools/tests/a"], ["tools/tests/a", "tools/tests/b"]]) == ["listed more than once: tools/tests/a"]

    def test_a_package_with_no_test_files_is_named(self, tree):
        assert ps.check_table(tree, [["tools/tests/a"], ["tools/tests/gone"]]) == ["listed but has no test files (remove it): tools/tests/gone"]

    def test_the_packages_on_disk_are_those_of_the_test_files(self, tree):
        assert ps.packages_on_disk(tree) == {"tools/tests/a", "tools/tests/b", "ansible/tests", "tools/tests"}


class TestRealTree:
    def test_the_table_agrees_with_the_tree(self):
        assert ps.check_table(REPO_ROOT, ps.load_table(REPO_ROOT)) == []

    def test_every_shard_runs_at_least_one_package(self):
        # A shard that collects nothing ends the run with pytest's "no tests collected" status, which fails the job.
        table = ps.load_table(REPO_ROOT)
        assert {ps.shard_of(package, table) for package in ps.packages_on_disk(REPO_ROOT)} == set(range(1, len(table) + 1))

    def test_the_workflow_runs_one_job_for_each_shard_of_the_table(self):
        job = yaml.safe_load(WORKFLOW.read_text())["jobs"]["python-unit-test-shards"]
        assert job["strategy"]["matrix"]["shard"] == list(range(1, len(ps.load_table(REPO_ROOT)) + 1))

    def test_the_required_check_waits_for_the_shards(self):
        assert "python-unit-test-shards" in yaml.safe_load(WORKFLOW.read_text())["jobs"]["python-unit-tests"]["needs"]


class TestShardOption:
    """`pytest --shard N`, end to end, on one small test file from each shard."""

    @staticmethod
    def first_file(shard: int) -> str:
        table = ps.load_table(REPO_ROOT)
        package = next(p for p in sorted(ps.packages_on_disk(REPO_ROOT)) if ps.shard_of(p, table) == shard)
        base = REPO_ROOT / package
        return min(base.rglob("test_*.py")).relative_to(REPO_ROOT).as_posix()

    @staticmethod
    def collect(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--collect-only", "-q", *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_a_shard_collects_only_the_files_it_is_assigned(self):
        files = [self.first_file(1), self.first_file(2)]
        for shard, own in ((1, files[0]), (2, files[1])):
            done = self.collect("--shard", str(shard), *files)
            collected = {line.split("::")[0] for line in done.stdout.splitlines() if "::" in line}
            assert (done.returncode, collected) == (0, {own})
            assert "deselected" in done.stdout

    def test_without_the_option_every_file_is_collected(self):
        files = [self.first_file(1), self.first_file(2)]
        done = self.collect(*files)
        assert {line.split("::")[0] for line in done.stdout.splitlines() if "::" in line} == set(files)

    def test_a_shard_the_table_does_not_have_is_a_usage_error(self):
        done = self.collect("--shard", "9", self.first_file(1))
        assert done.returncode == 4
        assert "the table has 2 shards" in done.stderr
