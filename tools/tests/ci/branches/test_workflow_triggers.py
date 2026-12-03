"""A pull request into any of the three long-lived branches runs the same checks (ADR 0076).

A check that does not run for a branch never reports there, so a ruleset that
requires it leaves every pull request into that branch pending. The checks
are the jobs of the workflows that trigger on `pull_request`.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[4] / ".github/workflows"
BRANCHES = ("main", "maintenance", "develop")


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def _triggers(workflow: dict) -> dict:
    # PyYAML reads the bare key `on` as the boolean True.
    on = workflow.get("on", workflow.get(True))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return dict.fromkeys(on)
    return on


def _conditions(workflow: dict) -> list[str]:
    conditions = []
    for job in workflow["jobs"].values():
        conditions.append(job.get("if"))
        conditions.extend(step.get("if") for step in job.get("steps", []))
    return [str(condition) for condition in conditions if condition is not None]


PULL_REQUEST_WORKFLOWS = [path for path in sorted(WORKFLOWS.glob("*.yml")) if "pull_request" in _triggers(_load(path))]


def test_pr_checks_is_among_the_workflows_that_run_on_pull_requests():
    assert "pr-checks.yml" in [path.name for path in PULL_REQUEST_WORKFLOWS]


def _leaves_out_a_branch(path: Path) -> bool:
    pull_request = _triggers(_load(path))["pull_request"] or {}
    branches = pull_request.get("branches")
    return "branches-ignore" in pull_request or (branches is not None and not set(BRANCHES) <= set(branches))


def test_a_pull_request_into_each_long_lived_branch_runs_every_such_workflow():
    assert [path.name for path in PULL_REQUEST_WORKFLOWS if _leaves_out_a_branch(path)] == [], f"each runs for all of {list(BRANCHES)}"


def test_no_job_or_step_runs_only_for_one_base_branch():
    conditions = [(path.name, condition) for path in PULL_REQUEST_WORKFLOWS for condition in _conditions(_load(path))]
    assert conditions
    assert [found for found in conditions if "base_ref" in found[1] or "base.ref" in found[1]] == []
