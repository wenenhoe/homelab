"""The trial workflow holds the one write permission it needs, runs only by hand, and takes no secret."""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[3] / ".github/workflows/renovate-automerge-trial.yml"
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}")


@pytest.fixture(scope="module")
def parsed() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_it_runs_only_when_dispatched(parsed: dict) -> None:
    assert list(parsed[True]) == ["workflow_dispatch"]  # YAML 1.1 reads the key `on` as a boolean.


def test_it_holds_exactly_the_permissions_that_enable_auto_merge(parsed: dict) -> None:
    assert parsed["permissions"] == {"contents": "write", "pull-requests": "write"}
    assert "permissions" not in parsed["jobs"]["trial"]


def test_the_only_token_is_the_job_token_and_no_secret_is_read(parsed: dict) -> None:
    steps = parsed["jobs"]["trial"]["steps"]

    assert [step["env"]["GH_TOKEN"] for step in steps] == ["${{ github.token }}"] * len(steps)
    assert "secrets." not in WORKFLOW.read_text(encoding="utf-8")


def test_no_expression_in_a_command_is_an_input(parsed: dict) -> None:
    for step in parsed["jobs"]["trial"]["steps"]:
        assert not EXPRESSION.search(step["run"]), step["name"]


def test_it_checks_the_candidate_before_it_enables_anything(parsed: dict) -> None:
    check, enable = parsed["jobs"]["trial"]["steps"]

    assert "automerge-candidate" in check["run"]
    assert "needs-manual-review" in check["run"]
    assert 'baseRefName == "maintenance"' in check["run"]
    assert "--auto --merge" in enable["run"]
