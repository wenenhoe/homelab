"""Where code lives (ADR 0064): the repo's layout rules, as tests.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path, PurePosixPath

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS = REPO_ROOT / "tools"
GITHUB = REPO_ROOT / ".github"
# Where a workflow, composite action or pre-commit hook may name a module to run.
CALLERS = [*sorted((GITHUB / "workflows").glob("*.yml")), *sorted((GITHUB / "actions").glob("*/action.yml")), REPO_ROOT / ".config/.pre-commit-config.yaml"]
MODULE_RUN = re.compile(r"python3? -m ((?:ci|doc_scripts)(?:\.\w+)+)")
MODULE_RUNS = [(caller, module) for caller in CALLERS for module in MODULE_RUN.findall(caller.read_text())]
DISTINCT_MODULE_RUNS = list(dict.fromkeys(MODULE_RUNS))
TEST_FILES = [path for path in sorted((TOOLS / "tests").rglob("*.py")) if path.name != Path(__file__).name]
ANSIBLE_TESTS = sorted((REPO_ROOT / "ansible/tests").rglob("*.py"))
PACKAGES = sorted(init.parent.name for init in TOOLS.glob("*/__init__.py"))
TOOLS_DIRECTORIES = sorted(path.name for path in TOOLS.iterdir() if path.is_dir() and path.name != "__pycache__")


def _relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _imports_conftest(path: Path) -> bool:
    """Whether the file imports a module named `conftest`, by `import conftest` or `from conftest import ...`."""
    return any(
        (isinstance(node, ast.Import) and any(alias.name == "conftest" for alias in node.names))
        or (isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "conftest")
        for node in ast.walk(ast.parse(path.read_text()))
    )


class TestLayout:
    def test_github_scripts_holds_no_python(self):
        assert sorted(p.name for p in (GITHUB / "scripts").rglob("*.py")) == []

    def test_no_test_imports_a_conftest_by_name(self):
        # `conftest` names whichever conftest.py pytest imported last, so such an import resolves to another file when a run is given other
        # directories. A double that a test needs is a helper module of its own, as `_series_repo.py` is.
        assert [_relative(path) for path in [*TEST_FILES, *ANSIBLE_TESTS] if _imports_conftest(path)] == []

    @pytest.mark.parametrize("path", TEST_FILES, ids=_relative)
    def test_no_test_reaches_into_dot_github_for_code(self, path):
        assert ".github/scripts" not in path.read_text().replace("tools/doc_scripts", ""), "imports or runs code from .github/scripts"

    @pytest.mark.parametrize("caller", CALLERS, ids=_relative)
    def test_no_caller_runs_a_python_file_from_dot_github(self, caller):
        assert not re.search(r"python3?\s+\.github/scripts/\S+\.py", caller.read_text())

    @pytest.mark.parametrize(("caller", "module"), DISTINCT_MODULE_RUNS, ids=lambda value: _relative(value) if isinstance(value, Path) else value)
    def test_every_module_a_caller_runs_exists(self, caller, module):
        assert (TOOLS / (module.replace(".", "/") + ".py")).is_file(), f"tools/{module.replace('.', '/')}.py"

    def test_enough_module_runs_are_found_for_the_existence_check_to_mean_something(self):
        assert len(MODULE_RUNS) > 20

    @pytest.mark.parametrize("directory", TOOLS_DIRECTORIES)
    def test_every_directory_under_tools_triggers_the_unit_tests(self, directory):
        globs = yaml.safe_load((GITHUB / "detect-changes-filters.yml").read_text())["python_unit_tests"]
        assert any(PurePosixPath(f"tools/{directory}/a_file.py").full_match(glob) for glob in globs)

    @pytest.mark.parametrize("path", ["ansible/module_utils/shared.py", "ansible/roles/secrets/library/a_module.py"])
    def test_ansible_module_code_triggers_the_unit_tests(self, path):
        # What ansible/tests/ imports through pyproject.toml's pythonpath, outside any role's Molecule run.
        globs = yaml.safe_load((GITHUB / "detect-changes-filters.yml").read_text())["python_unit_tests"]
        assert any(PurePosixPath(path).full_match(glob) for glob in globs)

    @pytest.mark.parametrize("package", PACKAGES)
    def test_package_names_do_not_shadow_the_standard_library(self, package):
        assert package not in sys.stdlib_module_names
