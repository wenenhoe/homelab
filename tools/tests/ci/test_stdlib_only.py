"""The CI modules workflows run on the runner's own python3 stay standard-library only.

Those jobs install no dependencies: the build workflows resolve tags in jobs
that hold a package-write token, the boot test and the Renovate check run in
jobs with nothing else to set up, and a pre-commit hook runs check-pins with
no extra packages. So these files may import only the standard library and
each other, and must parse on an older Python than the repo's own.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
CI = REPO_ROOT / "tools/ci"
DOC_SCRIPTS = REPO_ROOT / "tools/doc_scripts"
BARE_PYTHON = (
    "__init__.py",
    "json5.py",
    "output.py",
    "proc.py",
    "verification.py",
    "checksums/__init__.py",
    "checksums/registry.py",
    "checksums/pins.py",
    "checksums/manifest.py",
    "checksums/gpg.py",
    "checksums/verify.py",
    "checksums/aptkeys.py",
    "images/__init__.py",
    "images/registry.py",
    "images/build.py",
    "images/remote.py",
    "provenance/__init__.py",
    "provenance/registry.py",
    "provenance/pins.py",
    "provenance/verify.py",
    "branches/__init__.py",
    "branches/realign.py",
    "promotion/__init__.py",
    "promotion/rules.py",
    "promotion/checklist.py",
    "gates/__init__.py",
    "gates/compose_health.py",
    "gates/renovate_config.py",
    "gates/renovate_window.py",
    "gates/matrix_gate.py",
    "scan/__init__.py",
    "scan/trivy_config.py",
    "scan/gitleaks_range.py",
    "shell_tests/__init__.py",
    "shell_tests/pins.py",
    "shell_tests/fetch.py",
)


# The doc_scripts modules a job runs on the runner's own python3, with no dependencies installed.
BARE_DOC_SCRIPTS = ("check_mermaid.py",)


def _imported_modules(tree: ast.AST) -> list[str]:
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules.append(node.module or "")
    return modules


def _imports_outside(directory: Path, names: tuple[str, ...], own: set[str]) -> list[str]:
    """`name imports module` for each import that a runner's own python3 would not find; no name to read fails."""
    assert names
    return [
        f"{name} imports {module}"
        for name in names
        for module in _imported_modules(ast.parse((directory / name).read_text(), feature_version=(3, 10)))
        if module.split(".")[0] not in sys.stdlib_module_names | own
    ]


class TestStdlibOnly:
    def test_imports_are_standard_library_or_ci_only(self):
        assert _imports_outside(CI, BARE_PYTHON, {"ci"}) == []

    def test_every_listed_file_exists(self):
        assert [name for name in BARE_PYTHON if not (CI / name).is_file()] == []

    @pytest.mark.parametrize(
        ("workflow", "module"),
        [
            pytest.param("_compose-boot-test.yml", "ci.gates.compose_health", id="compose_health"),
            pytest.param("renovate.yml", "ci.gates.renovate_window", id="renovate_window"),
            pytest.param("renovate.yml", "ci.branches.realign", id="realign"),
            pytest.param("promotion-checklist.yml", "ci.promotion.checklist", id="promotion_checklist"),
            pytest.param("build-caddy-image.yml", "ci.images.registry", id="registry"),
            pytest.param("check-image-tags.yml", "ci.images.remote", id="remote"),
            pytest.param("pr-checks.yml", "ci.gates.matrix_gate", id="matrix_gate"),
            pytest.param("pr-checks.yml", "ci.provenance.verify", id="provenance_pr"),
            pytest.param("check-image-provenance.yml", "ci.provenance.verify", id="provenance_weekly"),
            pytest.param("_trivy-scan.yml", "ci.scan.trivy_config", id="trivy_config"),
            pytest.param("pr-checks.yml", "ci.scan.gitleaks_range", id="gitleaks_range"),
            pytest.param("pr-checks.yml", "ci.shell_tests.fetch", id="shell_tests_fetch"),
            pytest.param("pr-checks.yml", "ci.shell_tests.pins", id="shell_tests_pins_pr"),
            pytest.param("check-shell-test-pins.yml", "ci.shell_tests.pins", id="shell_tests_pins_weekly"),
        ],
    )
    def test_the_workflows_run_these_modules_with_plain_python3(self, workflow, module):
        text = (REPO_ROOT / ".github/workflows" / workflow).read_text()
        assert f"python3 -m {module}" in text
        assert f"uv run python -m {module}" not in text


class TestDocScriptsStdlibOnly:
    def test_imports_are_standard_library_only(self):
        assert _imports_outside(DOC_SCRIPTS, BARE_DOC_SCRIPTS, set()) == []
