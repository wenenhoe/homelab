"""Each path filter of the pull request checks reaches the jobs it queues.

A filter whose verdict is not passed on, or is read by no job, skips its check
on every pull request while the run stays green.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
FILTERS = yaml.safe_load((REPO_ROOT / ".github/detect-changes-filters.yml").read_text())
JOBS = yaml.safe_load((REPO_ROOT / ".github/workflows/pr-checks.yml").read_text())["jobs"]

# Passed on through the step that also runs everything when the checks' own wiring changed.
THROUGH_THE_EFFECTIVE_STEP = {"uv_lock", "deploy_ordering", "python_unit_tests"}

# Every filter and the jobs it queues.
QUEUES = {
    "ansible_lint": {"ansible-lint"},
    "deploy_ordering": {"deploy-ordering-check"},
    "doc_site": {"doc-site"},
    "image_provenance": {"provenance"},
    "licences": {"licences"},
    "mermaid_check": {"mermaid-check"},
    "python_unit_tests": {"python-unit-test-shards", "python-unit-tests"},
    "release_checksums": {"release-checksums"},
    "renovate_config": {"renovate-config-check"},
    "shell_test_pins": {"shell-tests"},
    "shell_tests": {"shell-tests"},
    "tofu": {"tofu-checks"},
    "trivy_ansible": {"trivy-scan"},
    "uv_lock": {"uv-lock"},
}


def readers(name: str) -> set[str]:
    """The jobs that read a filter's verdict anywhere: their condition, a step's, or an input."""
    verdict = re.compile(rf"needs\.detect-changes\.outputs\.{name}\b")
    return {job for job, body in JOBS.items() if verdict.search(yaml.safe_dump(body, width=10_000))}


def needed(job: str) -> list[str]:
    needs = JOBS[job]["needs"]
    return [needs] if isinstance(needs, str) else needs


def test_every_filter_is_listed_here():
    assert FILTERS
    assert set(QUEUES) == set(FILTERS)


@pytest.mark.parametrize("name", sorted(FILTERS))
def test_detect_changes_passes_the_verdict_on(name):
    step = "effective" if name in THROUGH_THE_EFFECTIVE_STEP else "filter"
    assert JOBS["detect-changes"]["outputs"][name] == f"${{{{ steps.{step}.outputs.{name} }}}}"
    if step == "effective":
        (run,) = [body["run"] for body in JOBS["detect-changes"]["steps"] if body.get("id") == "effective"]
        assert name in run


@pytest.mark.parametrize("name", sorted(FILTERS))
def test_the_verdict_queues_its_jobs(name):
    assert readers(name) == QUEUES[name]
    assert [job for job in QUEUES[name] if "detect-changes" not in needed(job)] == []
