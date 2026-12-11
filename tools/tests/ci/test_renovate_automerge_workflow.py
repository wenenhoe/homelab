"""The verdict workflow reads a pull request that anyone with a Renovate-looking branch could open; it must not run its text or hold a write token."""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[3] / ".github/workflows/renovate-automerge.yml"
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}")


@pytest.fixture(scope="module")
def parsed() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def job(parsed: dict) -> dict:
    assert list(parsed["jobs"]) == ["verdict"]
    return parsed["jobs"]["verdict"]


def test_it_runs_on_pull_requests_alone(parsed: dict) -> None:
    trigger = parsed[True]  # YAML 1.1 reads the key `on` as a boolean.

    assert list(trigger) == ["pull_request"]


def test_it_holds_no_write_permission(parsed: dict) -> None:
    assert parsed["permissions"] == {"contents": "read", "pull-requests": "read"}
    assert "permissions" not in parsed["jobs"]["verdict"]


def test_it_only_runs_for_the_renovate_app(job: dict) -> None:
    assert job["if"] == "github.event.pull_request.user.login == 'wenenhoe-renovate[bot]'"


def test_it_checks_out_the_base_commit_without_credentials(job: dict) -> None:
    checkout = job["steps"][0]

    assert checkout["with"]["ref"] == "${{ github.event.pull_request.base.sha }}"
    assert checkout["with"]["persist-credentials"] is False


def test_no_expression_in_a_command_is_text_a_pull_request_wrote(job: dict) -> None:
    for step in job["steps"]:
        assert not EXPRESSION.search(step.get("run", "")), step["name"]


def test_the_only_token_is_the_job_token(job: dict) -> None:
    tokens = [step["env"]["GH_TOKEN"] for step in job["steps"] if "GH_TOKEN" in step.get("env", {})]

    assert tokens == ["${{ github.token }}"]
    assert "secrets" not in WORKFLOW.read_text(encoding="utf-8").replace("no repository secret", "")


def test_it_changes_nothing_on_the_pull_request(job: dict) -> None:
    commands = "\n".join(step.get("run", "") for step in job["steps"])

    assert not re.search(r"gh (pr (edit|merge|comment|review)|api .*(-X|--method)|label)", commands)
