"""Modules run by a python3 with nothing installed stay standard-library only.

Those are the runner's own python3 in CI jobs that install no dependencies,
a hosted session before its environment exists, and a node or canary a file is
copied to. They may import only the standard library and their own package,
and must parse on the older Python found there.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS = REPO_ROOT / "tools"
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
    "licenses/__init__.py",
    "licenses/osi.py",
    "licenses/texts.py",
    "licenses/sources.py",
    "licenses/registry.py",
    "licenses/pins.py",
    "licenses/verify.py",
    "branches/__init__.py",
    "branches/realign.py",
    "promotion/__init__.py",
    "promotion/rules.py",
    "promotion/checklist.py",
    "gates/__init__.py",
    "gates/compose_health.py",
    "gates/renovate_config.py",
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
# The renovate_merge modules the automerge workflow runs on the runner's own python3.
RENOVATE_DECISION = ("__init__.py", "changelog.py", "flags.py", "digest.py", "analysis.py", "decide.py")
PROGRESS_LOG = tuple(sorted(path.name for path in (TOOLS / "progress_log").glob("*.py")))


def _imported_modules(tree: ast.AST) -> list[str]:
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules.append(node.module or "")
    return modules


def _imports_outside(directory: Path, names: tuple[str, ...], own: set[str], python: tuple[int, int]) -> list[str]:
    """`name imports module` for each import that a bare python3 would not find; no name to read fails.

    Parsing for the older interpreter also refuses syntax it cannot read, such as `except A, B:` without parentheses.
    """
    assert names
    return [
        f"{name} imports {module}"
        for name in names
        for module in _imported_modules(ast.parse((directory / name).read_text(), feature_version=python))
        if module.split(".")[0] not in sys.stdlib_module_names | own
    ]


@pytest.mark.parametrize(
    ("directory", "names", "own", "python"),
    [
        pytest.param(TOOLS / "ci", BARE_PYTHON, {"ci"}, (3, 10), id="ci"),
        pytest.param(TOOLS / "doc_scripts", BARE_DOC_SCRIPTS, set(), (3, 10), id="doc_scripts"),
        pytest.param(TOOLS / "renovate_merge", RENOVATE_DECISION, {"renovate_merge"}, (3, 10), id="renovate_merge"),
        pytest.param(TOOLS / "progress_log", PROGRESS_LOG, {"progress_log"}, (3, 10), id="progress_log"),
        pytest.param(
            TOOLS / "cloud_session",
            ("prepare.py", "runc_ca.py", "apt_proxy.py", "install.py", "molecule.py", "ipv6.py"),
            {"cloud_session"},
            (3, 12),
            id="cloud_session",
        ),
        # Copied alone to a node or a canary, so nothing of the repository is there to import.
        pytest.param(TOOLS / "network_checks", ("scratch_canaries.py", "probe.py"), set(), (3, 12), id="copied_to_a_node"),
    ],
)
def test_a_module_run_by_a_bare_python3_imports_only_what_is_there(directory, names, own, python):
    assert _imports_outside(directory, names, own, python) == []


def test_the_progress_log_has_modules_to_check():
    assert len(PROGRESS_LOG) >= 5


class TestStdlibOnly:
    def test_every_listed_file_exists(self):
        assert [name for name in BARE_PYTHON if not (TOOLS / "ci" / name).is_file()] == []

    @pytest.mark.parametrize(
        ("workflow", "module"),
        [
            pytest.param("_compose-boot-test.yml", "ci.gates.compose_health", id="compose_health"),
            pytest.param("renovate.yml", "ci.branches.realign", id="realign"),
            pytest.param("promotion-checklist.yml", "ci.promotion.checklist", id="promotion_checklist"),
            pytest.param("build-caddy-image.yml", "ci.images.registry", id="registry"),
            pytest.param("check-image-tags.yml", "ci.images.remote", id="remote"),
            pytest.param("pr-checks.yml", "ci.gates.matrix_gate", id="matrix_gate"),
            pytest.param("pr-checks.yml", "ci.provenance.verify", id="provenance_pr"),
            pytest.param("check-image-provenance.yml", "ci.provenance.verify", id="provenance_weekly"),
            pytest.param("pr-checks.yml", "ci.licenses.verify", id="licences_pr"),
            pytest.param("check-licenses.yml", "ci.licenses.verify", id="licences_weekly"),
            pytest.param("_trivy-scan.yml", "ci.scan.trivy_config", id="trivy_config"),
            pytest.param("pr-checks.yml", "ci.scan.gitleaks_range", id="gitleaks_range"),
            pytest.param("pr-checks.yml", "ci.shell_tests.fetch", id="shell_tests_fetch"),
            pytest.param("pr-checks.yml", "ci.shell_tests.pins", id="shell_tests_pins_pr"),
            pytest.param("check-shell-test-pins.yml", "ci.shell_tests.pins", id="shell_tests_pins_weekly"),
            pytest.param("renovate-automerge.yml", "renovate_merge.decide", id="renovate_decide"),
        ],
    )
    def test_the_workflows_run_these_modules_with_plain_python3(self, workflow, module):
        jobs = yaml.safe_load((REPO_ROOT / ".github/workflows" / workflow).read_text())["jobs"]
        scripts = "\n".join(step.get("run", "") for job in jobs.values() for step in job.get("steps", []))
        assert f"python3 -m {module}" in scripts
        assert f"uv run python -m {module}" not in scripts
