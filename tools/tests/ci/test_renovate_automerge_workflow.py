"""The verdict workflow reads a pull request that anyone could open from a Renovate-looking branch: it must not run its text or check it out."""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[3] / ".github/workflows/renovate-automerge.yml"
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}")
GH_WRITE = re.compile(r"gh (?:pr (?:edit|merge|comment|review|close|reopen)|api\b[^\n]*(?:-X|--method)|label|issue)[^\n]*")


@pytest.fixture(scope="module")
def parsed() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def job(parsed: dict) -> dict:
    assert list(parsed["jobs"]) == ["verdict"]
    return parsed["jobs"]["verdict"]


def test_it_runs_on_pull_requests_alone(parsed: dict) -> None:
    assert list(parsed[True]) == ["pull_request"]  # YAML 1.1 reads the key `on` as a boolean.


def test_it_holds_what_auto_merge_needs_and_nothing_else(parsed: dict, job: dict) -> None:
    assert parsed["permissions"] == {"contents": "write", "pull-requests": "write"}
    assert "permissions" not in job


def test_it_only_runs_for_the_renovate_app(job: dict) -> None:
    assert job["if"] == "github.event.pull_request.user.login == 'wenenhoe-renovate[bot]'"


def test_it_checks_out_the_base_commit_without_credentials(job: dict) -> None:
    checkout = job["steps"][0]

    assert checkout["with"]["ref"] == "${{ github.event.pull_request.base.sha }}"
    assert checkout["with"]["persist-credentials"] is False


def test_no_expression_in_a_command_is_text_a_pull_request_wrote(job: dict) -> None:
    for step in job["steps"]:
        assert not EXPRESSION.search(step.get("run", "")), step["name"]


def test_the_only_token_is_the_job_token_and_no_secret_is_read(job: dict) -> None:
    tokens = [step["env"]["GH_TOKEN"] for step in job["steps"] if "GH_TOKEN" in step.get("env", {})]

    assert tokens == ["${{ github.token }}"] * 2
    assert "secrets." not in WORKFLOW.read_text(encoding="utf-8")


def test_it_writes_to_the_pull_request_only_in_the_step_that_acts(job: dict) -> None:
    writers = [step["name"] for step in job["steps"] if GH_WRITE.search(step.get("run", ""))]

    assert writers == ["Act on the verdict"]


def test_it_enables_auto_merge_for_the_commit_it_read(job: dict) -> None:
    acting = job["steps"][-1]["run"]

    assert '--auto --merge --match-head-commit "$(jq -r .headRefOid' in acting
    assert "--disable-auto" in acting
