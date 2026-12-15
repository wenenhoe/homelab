"""The workflow that starts Renovate after a promotion holds only the right to start a workflow, and acts only for this repository's `maintenance`."""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github/workflows"
WORKFLOW = WORKFLOWS / "renovate-after-promotion.yml"
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}")


@pytest.fixture(scope="module")
def parsed() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_it_runs_when_a_pull_request_is_closed(parsed: dict) -> None:
    assert parsed[True] == {"pull_request": {"types": ["closed"]}}  # YAML 1.1 reads the key `on` as a boolean.


def test_it_holds_only_the_right_to_start_a_workflow(parsed: dict) -> None:
    assert parsed["permissions"] == {"actions": "write"}
    assert "permissions" not in parsed["jobs"]["dispatch"]


def test_it_acts_only_for_a_merged_pull_request_from_this_repositorys_maintenance(parsed: dict) -> None:
    condition = " ".join(parsed["jobs"]["dispatch"]["if"].split())

    assert condition == (
        "github.event.pull_request.merged == true && github.event.pull_request.head.ref == 'maintenance'"
        " && github.event.pull_request.head.repo.full_name == github.repository"
    )


def test_it_starts_the_renovate_workflow_on_main_and_nothing_else(parsed: dict) -> None:
    steps = parsed["jobs"]["dispatch"]["steps"]

    assert [step["run"] for step in steps] == ['gh workflow run renovate.yml --repo "$REPO" --ref main']
    assert (WORKFLOWS / "renovate.yml").is_file()
    assert "workflow_dispatch" in yaml.safe_load((WORKFLOWS / "renovate.yml").read_text(encoding="utf-8"))[True]


def test_no_expression_in_a_command_and_no_secret(parsed: dict) -> None:
    steps = parsed["jobs"]["dispatch"]["steps"]

    assert not any(EXPRESSION.search(step["run"]) for step in steps)
    assert [step["env"]["GH_TOKEN"] for step in steps] == ["${{ github.token }}"]
    assert "secrets." not in WORKFLOW.read_text(encoding="utf-8")
