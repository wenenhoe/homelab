"""The Python test conventions that a script can decide, as tests (docs/topics/testing/python-tests.md).

A test that ends in no check, a `sys.path` edit, a `TestCase` and a `subTest` each fail here, so a file added later is held to the
rules without a reviewer having to notice. What a script cannot decide, such as whether an assertion is on an outcome the code
decides, stays with review.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TEST_FILES = sorted([*(REPO_ROOT / "tools/tests").rglob("test_*.py"), *(REPO_ROOT / "ansible/tests").rglob("test_*.py")])
PYTHON_FILES = sorted([*(REPO_ROOT / "tools/tests").rglob("*.py"), *(REPO_ROOT / "ansible/tests").rglob("*.py")])
# A call whose name starts so is a check: a helper that asserts for its test, or a mock's assert_called_once_with.
CHECK_PREFIXES = ("assert", "_assert", "check", "verify", "expect")
CHECK_CALLS = {"raises", "warns", "fail", "skip", "xfail"}
# These only say that a mock was called, not with what; `assert_called_once_with` is the check.
BARE_MOCK_CALLS = {"assert_called", "assert_called_once"}


def _call_name(call: ast.Call) -> str:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _checks(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for node in ast.walk(function):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name in BARE_MOCK_CALLS:
                continue
            if name in CHECK_CALLS or name.startswith(CHECK_PREFIXES):
                return True
        # `with subtests.test(...)` carries the checks inside it, which the walk reaches; the context manager alone is not one.
    return False


def unchecked_tests(source: str) -> list[str]:
    return [
        node.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test") and not _checks(node)
    ]


def sys_path_edits(source: str) -> list[int]:
    """Line numbers of `sys.path.insert/append/extend(...)` and of an assignment to `sys.path`."""

    def edits(node: ast.AST) -> bool:
        if isinstance(node, ast.Call):
            return isinstance(node.func, ast.Attribute) and ast.unparse(node.func.value) == "sys.path"
        return isinstance(node, ast.Assign) and any(ast.unparse(target) == "sys.path" for target in node.targets)

    return [node.lineno for node in ast.walk(ast.parse(source)) if edits(node)]


def unittest_style(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and any("TestCase" in ast.unparse(base) for base in node.bases):
            found.append(f"class {node.name} is a TestCase")
        if isinstance(node, ast.Attribute) and node.attr == "subTest":
            found.append(f"subTest on line {node.lineno}")
    return found


def _relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


class TestTheRules:
    """The checkers themselves, on source written for the purpose, so a checker that stopped seeing anything fails here."""

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param("assert value == 1", id="assert"),
            pytest.param("with pytest.raises(ValueError):\n        run()", id="raises"),
            pytest.param("mock.assert_called_once_with(1)", id="mock-assertion"),
            pytest.param("mock.assert_called_once_with()", id="mock-assertion-on-no-arguments"),
            pytest.param("mock.assert_not_called()", id="mock-not-called"),
            pytest.param("mock.assert_called_once()\n    assert value == 1", id="bare-mock-assertion-beside-an-assert"),
            pytest.param("assert_report(run())", id="helper-named-assert"),
            pytest.param("with subtests.test(name=1):\n        assert run() == 1", id="subtest-with-assert"),
        ],
    )
    def test_a_test_with_a_check_passes(self, body):
        assert unchecked_tests(f"def test_a():\n    {body}\n") == []

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param("run()", id="call-only"),
            pytest.param("with subtests.test(name=1):\n        run()", id="subtest-without-assert"),
            pytest.param("pass", id="empty"),
            pytest.param("mock.assert_called_once()", id="bare-assert-called-once"),
            pytest.param("mock.assert_called()", id="bare-assert-called"),
        ],
    )
    def test_a_test_that_only_runs_the_code_is_found(self, body):
        assert unchecked_tests(f"def test_a():\n    {body}\n") == ["test_a"]

    def test_a_helper_that_is_not_a_test_is_not_held_to_it(self):
        assert unchecked_tests("def build():\n    return 1\n") == []

    def test_a_method_of_a_test_class_is_held_to_it(self):
        assert unchecked_tests("class TestA:\n    def test_a(self):\n        run()\n") == ["test_a"]

    @pytest.mark.parametrize(
        ("source", "lines"),
        [
            pytest.param("import sys\nsys.path.insert(0, 'x')\n", [2], id="insert"),
            pytest.param("import sys\nsys.path.append('x')\n", [2], id="append"),
            pytest.param("import sys\nsys.path = ['x']\n", [2], id="assignment"),
            pytest.param("import sys\nprint(sys.path)\n", [], id="read-only"),
        ],
    )
    def test_a_sys_path_edit_is_found(self, source, lines):
        assert sys_path_edits(source) == lines

    @pytest.mark.parametrize(
        ("source", "found"),
        [
            pytest.param("import unittest\nclass T(unittest.TestCase):\n    pass\n", ["class T is a TestCase"], id="testcase"),
            pytest.param("def test_a(self):\n    with self.subTest(i=1):\n        pass\n", ["subTest on line 2"], id="subtest"),
            pytest.param("def test_a(subtests):\n    with subtests.test(i=1):\n        pass\n", [], id="the-fixture"),
        ],
    )
    def test_unittest_style_is_found(self, source, found):
        assert unittest_style(source) == found


def _offenders(check, paths=TEST_FILES) -> list[str]:
    """`path: what` for each test file the check finds fault with; one test per rule, so a failure lists every file at once."""
    return [f"{_relative(path)}: {found}" for path in paths if (found := check(path.read_text()))]


class TestEveryTestFile:
    def test_the_test_files_are_found(self):
        assert len(TEST_FILES) > 100
        assert {path.name for path in PYTHON_FILES} > {"conftest.py"}

    def test_every_test_ends_in_a_check(self):
        assert _offenders(unchecked_tests) == []

    def test_no_file_edits_an_import_path(self):
        # `[tool.pytest] pythonpath` in pyproject.toml is where a source directory is added.
        # Helpers and conftest.py files too: an edit there changes the path for every test beside them.
        assert _offenders(sys_path_edits, PYTHON_FILES) == []

    def test_no_file_is_unittest_style(self):
        assert _offenders(unittest_style) == []
