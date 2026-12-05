"""The two runs of the licence check: on every pull request, and weekly.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest
import yaml
from ci.images import remote

REPO_ROOT = Path(__file__).resolve().parents[4]
WEEKLY = REPO_ROOT / ".github/workflows/check-licenses.yml"
PR_CHECKS = REPO_ROOT / ".github/workflows/pr-checks.yml"
WEEKLY_COMMAND = "python3 -m ci.licenses.verify --all"
PR_COMMAND = 'python3 -m ci.licenses.verify --base "$BASE_SHA"'


@pytest.fixture(scope="module")
def weekly():
    return yaml.safe_load(WEEKLY.read_text())


@pytest.fixture(scope="module")
def job():
    return yaml.safe_load(PR_CHECKS.read_text())["jobs"]["licences"]


def commands(job):
    return [step["run"] for step in job["steps"] if "run" in step]


class TestWeeklyRun:
    def test_it_can_also_be_started_by_hand_and_nothing_else_triggers_it(self, weekly):
        assert set(weekly[True]) == {"schedule", "workflow_dispatch"}  # PyYAML reads the bare key `on` as True

    def test_it_runs_once_a_week_off_the_hour(self, weekly):
        (tick,) = weekly[True]["schedule"]
        minute, hour, day, month, weekday = tick["cron"].split()
        assert (day, month, weekday) == ("*", "*", "0")
        assert minute not in ("0", "00")
        assert hour.isdigit()

    def test_it_has_read_access_only(self, weekly):
        assert weekly["permissions"] == {"contents": "read"}

    def test_a_second_run_never_overlaps_or_cancels_the_first(self, weekly):
        assert weekly["concurrency"] == {"group": "check-licenses", "cancel-in-progress": False}

    def test_it_reads_every_pin_with_plain_python3_and_is_given_no_token(self, weekly):
        (job,) = weekly["jobs"].values()
        assert commands(job) == [WEEKLY_COMMAND]
        (step,) = [step for step in job["steps"] if step.get("run") == WEEKLY_COMMAND]
        assert step["working-directory"] == "tools"
        assert "env" not in step


class TestPullRequestRun:
    def test_it_reads_the_pins_that_changed_with_plain_python3_and_is_given_no_token(self, job):
        assert commands(job) == [PR_COMMAND]
        (step,) = [step for step in job["steps"] if step.get("run") == PR_COMMAND]
        assert step["working-directory"] == "tools"
        assert step["env"] == {"BASE_SHA": "${{ github.event.pull_request.base.sha }}"}

    def test_the_base_commit_is_fetched_and_no_credential_is_kept(self, job):
        (checkout,) = [step for step in job["steps"] if step.get("name") == "Checkout"]
        assert checkout["with"] == {"fetch-depth": 0, "persist-credentials": False}

    def test_it_is_queued_by_its_own_filter(self, job):
        assert job["needs"] == "detect-changes"
        assert job["if"] == "needs.detect-changes.outputs.licences == 'true'"

    def test_it_is_not_a_matrix_job_so_it_can_be_required_directly(self, job):
        assert "strategy" not in job


class TestFilter:
    @pytest.fixture(scope="class")
    def filters(self):
        return yaml.safe_load((REPO_ROOT / ".github/detect-changes-filters.yml").read_text())["licences"]

    def test_a_change_to_the_checker_or_its_registry_matches(self, filters):
        assert "tools/ci/licenses/**" in filters

    def test_a_change_to_a_file_holding_each_kind_of_pin_matches(self, filters):
        held = {
            "image": "docker/caddy/Dockerfile",
            "binary": "ansible/roles/cd_agent/defaults/main.yaml",
            "python": "uv.lock",
            "provider": "tofu/.terraform.lock.hcl",
            "hook": ".config/.pre-commit-config.yaml",
            "collection": "ansible/requirements.yml",
            "action": ".github/workflows/pr-checks.yml",
        }
        unmatched = [kind for kind, path in held.items() if not any(PurePosixPath(path).full_match(glob) for glob in filters)]
        assert unmatched == []

    def test_every_file_that_pins_an_image_is_matched(self, filters, subtests):
        sources = sorted({source for files in remote.collect(REPO_ROOT).images.values() for source in files})
        assert sources
        for source in sources:
            with subtests.test(source=source):
                assert any(PurePosixPath(source).full_match(glob) for glob in filters)

    def test_every_file_that_holds_a_collection_a_provider_or_an_action_is_matched(self, filters, subtests):
        files = [
            *REPO_ROOT.glob("ansible/**/requirements.yml"),
            *REPO_ROOT.glob("tofu/**/.terraform.lock.hcl"),
            *REPO_ROOT.glob(".github/workflows/*.yml"),
            *REPO_ROOT.glob(".github/actions/**/*.yml"),
        ]
        assert files
        for path in sorted(files):
            relative = path.relative_to(REPO_ROOT).as_posix()
            with subtests.test(path=relative):
                assert any(PurePosixPath(relative).full_match(glob) for glob in filters)
