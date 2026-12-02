"""Unit tests for filter_plugins/cd_agent_inputs.py.

The filter is a pure function, so it is imported directly. Each refused case is a well-typed input the
role's argument spec lets through; the role's `invalid_input` scenario proves the filter is wired in.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from cd_agent_inputs import cd_agent_input_errors

INVENTORY = Path(__file__).resolve().parents[1] / "inventory/group_vars/cd_agent.yaml"
ADDRESS = "192.168.25.2"
JOB = {"name": "deploy", "poll_interval": "5min", "command": ["/bin/true"]}


def errors(*, jobs=None, address=ADDRESS, users=None, default_timeout="1h", heartbeats=None):
    return cd_agent_input_errors([JOB] if jobs is None else jobs, address, ["cdadmin"] if users is None else users, default_timeout, heartbeats)


def with_job(**fields):
    return {k: v for k, v in {**JOB, **fields}.items() if v is not None}


def test_the_inventory_jobs_are_accepted():
    data = yaml.safe_load(INVENTORY.read_text())
    assert cd_agent_input_errors(data["cd_agent_jobs"], data["cd_agent_operator_address"], data["cd_agent_admin_users"], "1h", {}) == []


class TestAccepted:
    @pytest.mark.parametrize(
        "job",
        [
            pytest.param(JOB, id="a-polled-job"),
            pytest.param({"name": "a", "on_calendar": "*-*-01,15 03:00:00", "command": ["x"]}, id="a-calendar-job"),
            pytest.param({"name": "a" + "b" * 22, "poll_interval": "30s", "command": ["x"]}, id="a-23-character-name"),
            pytest.param({"name": "after", "command": ["x"]}, id="no-timer-here-since-chains-are-checked-elsewhere"),
            pytest.param(with_job(cwd="ansible/sub_dir-1", timeout="90min"), id="a-working-directory-and-a-timeout"),
            pytest.param(with_job(heartbeat="deploy-ok"), id="a-known-heartbeat"),
        ],
    )
    def test_a_job(self, job):
        assert errors(jobs=[job], heartbeats={"deploy-ok": "https://example.test"}) == []

    @pytest.mark.parametrize("address", ["192.168.25.2", "1.1.1.1", "255.255.255.255"])
    def test_an_address(self, address):
        assert errors(address=address) == []

    @pytest.mark.parametrize("users", [["cdadmin"], ["_svc", "ops-1", "a_b"]])
    def test_admin_users(self, users):
        assert errors(users=users) == []


class TestOperatorAddress:
    @pytest.mark.parametrize(
        "address",
        [
            pytest.param("*", id="a-wildcard"),
            pytest.param("192.168.25.256", id="an-octet-over-255"),
            pytest.param("192.168.25.0/24", id="a-cidr-range"),
            pytest.param("192.168.25", id="three-octets"),
            pytest.param("192.168.25.2.1", id="five-octets"),
            pytest.param("192.168.25.2\n", id="a-trailing-newline"),
            pytest.param("192.168.25.2 192.168.25.3", id="two-addresses"),
            pytest.param("", id="empty"),
            pytest.param(None, id="not-a-string"),
            pytest.param(1921682502, id="a-number"),
        ],
    )
    def test_is_refused(self, address):
        assert errors(address=address) == [f"cd_agent_operator_address must be one literal IPv4 address, got {address}."]


class TestAdminUsers:
    @pytest.mark.parametrize(
        "users",
        [
            pytest.param(["cdadmin root"], id="a-space-in-a-name"),
            pytest.param([], id="no-users"),
            pytest.param(["cd-agent-deploy"], id="a-job-user"),
            pytest.param(["cdadmin", "cd-agent-x"], id="a-job-user-among-others"),
            pytest.param("cdadmin", id="one-string"),
            pytest.param(["Cdadmin"], id="upper-case"),
            pytest.param(["1admin"], id="a-leading-digit"),
            pytest.param(["cdadmin\n"], id="a-trailing-newline"),
            pytest.param([None], id="not-a-string"),
        ],
    )
    def test_are_refused(self, users):
        [message] = errors(users=users)
        assert message.startswith("cd_agent_admin_users must be a non-empty list of plain user names outside cd-agent-*")


class TestJobs:
    @pytest.mark.parametrize(
        ("job", "reason"),
        [
            pytest.param(
                with_job(poll_interval="5min", on_calendar="daily"), "poll_interval and on_calendar are both set", id="a-poll-interval-and-a-calendar"
            ),
            pytest.param(with_job(command=[]), "command must be a non-empty list", id="an-empty-command"),
            pytest.param(with_job(command="/bin/true"), "command must be a non-empty list", id="a-command-as-one-string"),
            pytest.param(with_job(command=None), "command must be a non-empty list", id="no-command"),
            pytest.param(with_job(name="Deploy"), "name must be", id="an-upper-case-name"),
            pytest.param(with_job(name="abcdefghijklmnopqrstuvwx"), "name must be", id="a-24-character-name"),
            pytest.param(with_job(name="deploy\n"), "name must be", id="a-trailing-newline-in-the-name"),
            pytest.param(with_job(name=None), "name must be", id="no-name"),
            pytest.param(with_job(poll_interval="5 min"), "poll_interval must be", id="a-poll-interval-with-a-space"),
            pytest.param(with_job(poll_interval=5), "poll_interval must be", id="a-poll-interval-that-is-a-number"),
            pytest.param(with_job(poll_interval=None, on_calendar="a;b"), "on_calendar must be", id="a-calendar-with-a-semicolon"),
            pytest.param(with_job(cwd="a b"), "cwd must be", id="a-working-directory-with-a-space"),
            pytest.param(with_job(timeout="forever"), "timeout must be", id="a-timeout-that-is-no-duration"),
            pytest.param(with_job(heartbeat="Not-An-Id"), "heartbeat must be", id="a-heartbeat-that-is-no-id"),
            pytest.param(with_job(heartbeat="not-a-job"), "heartbeat is not an id of heartbeat_push_urls", id="a-heartbeat-no-job-pushes"),
        ],
    )
    def test_a_bad_entry_names_its_field(self, job, reason):
        [message] = errors(jobs=[job], heartbeats={"deploy-ok": "https://example.test"})
        assert message.startswith("Invalid cd_agent_jobs entry")
        assert reason in message

    def test_an_entry_that_is_no_dictionary(self):
        assert errors(jobs=["deploy"]) == [
            "Invalid cd_agent_jobs entry deploy: it is not a dictionary. The fields are in the header of roles/cd_agent/tasks/main.yaml."
        ]

    def test_a_bad_default_timeout_refuses_every_job_that_takes_it(self):
        [message] = errors(default_timeout="soon")
        assert "timeout must be" in message

    def test_a_bad_default_timeout_is_not_a_problem_for_a_job_with_its_own(self):
        assert errors(jobs=[with_job(timeout="2h")], default_timeout="soon") == []

    def test_a_heartbeat_is_refused_when_none_is_declared(self):
        [message] = errors(jobs=[with_job(heartbeat="x")], heartbeats=None)
        assert "heartbeat is not an id" in message

    def test_two_jobs_with_one_name(self):
        assert errors(jobs=[JOB, with_job(poll_interval=None, on_calendar="daily")]) == ["cd_agent_jobs must hold at least one job, with unique names."]

    def test_no_jobs(self):
        assert errors(jobs=[]) == ["cd_agent_jobs must hold at least one job, with unique names."]

    def test_jobs_that_are_not_a_list(self):
        assert errors(jobs="deploy") == ["cd_agent_jobs must hold at least one job, with unique names."]

    def test_every_problem_is_reported_at_once(self):
        found = errors(jobs=[with_job(name="A"), with_job(name="B")], address="*", users=[])
        assert [message.split(" ")[0] for message in found] == ["cd_agent_operator_address", "cd_agent_admin_users", "Invalid", "Invalid"]
