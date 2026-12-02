"""cd_agent_input_errors: what is wrong with the inputs the cd_agent role writes into sshd and systemd.

The operator address and the admin users are written into sshd's configuration, and a job's fields into
unit files, so the role accepts only literal values of the shapes below: a pattern such as `*` as the
address would open the Match block the role exists to close. A role's argument spec checks only that an
input has its type, so the shapes are checked here. Pure Python over the values the role was given, so it
is tested directly (ansible/tests/test_cd_agent_inputs.py) rather than through an Ansible run.

Every pattern must match the whole value: a value with a trailing newline is refused, since it would
start a new line of the file it is written into.
"""

from __future__ import annotations

import re
from typing import Any

_ADDRESS = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){3}")
_USER = re.compile(r"[a-z_][a-z0-9_-]*")
_JOB_NAME = re.compile(r"[a-z][a-z0-9-]{0,22}")
_DURATION = re.compile(r"[0-9]+(s|min|h)")
_CALENDAR = re.compile(r"[A-Za-z0-9 :*,./~-]+")
_CWD = re.compile(r"[A-Za-z0-9_./-]+")
_HEARTBEAT = re.compile(r"[a-z][a-z0-9-]*")


def _matches(pattern: re.Pattern[str], value: Any) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _is_list(value: Any) -> bool:
    return isinstance(value, list | tuple)


def _job_problems(job: Any, default_timeout: str, heartbeat_ids: Any) -> list[str]:
    """Why one job entry is refused, one reason for each field that is wrong."""
    if not isinstance(job, dict):
        return ["it is not a dictionary"]
    problems: list[str] = []
    if not _matches(_JOB_NAME, job.get("name")):
        problems.append("name must be a lower-case letter then up to 22 lower-case letters, digits or hyphens")
    command = job.get("command")
    if not _is_list(command) or len(command) == 0:
        problems.append("command must be a non-empty list")
    if "poll_interval" in job and "on_calendar" in job:
        problems.append("poll_interval and on_calendar are both set")
    if "poll_interval" in job and not _matches(_DURATION, job["poll_interval"]):
        problems.append("poll_interval must be a number then s, min or h")
    if "on_calendar" in job and not _matches(_CALENDAR, job["on_calendar"]):
        problems.append("on_calendar must be a systemd calendar expression of plain characters")
    if not _matches(_CWD, job.get("cwd", ".")):
        problems.append("cwd must be a path of plain characters")
    if not _matches(_DURATION, job.get("timeout", default_timeout)):
        problems.append("timeout must be a number then s, min or h")
    if "heartbeat" in job:
        heartbeat = job["heartbeat"]
        if not _matches(_HEARTBEAT, heartbeat):
            problems.append("heartbeat must be a lower-case id")
        elif heartbeat not in (heartbeat_ids or {}):
            problems.append("heartbeat is not an id of heartbeat_push_urls")
    return problems


def cd_agent_input_errors(
    jobs: Any,
    operator_address: Any,
    admin_users: Any,
    default_timeout: str,
    heartbeat_ids: Any = None,
) -> list[str]:
    """One message per refused input: the operator address, the admin users, each job entry, the job list."""
    errors: list[str] = []

    octets = operator_address.split(".") if _matches(_ADDRESS, operator_address) else []
    if not octets or any(int(octet) > 255 for octet in octets):
        errors.append(f"cd_agent_operator_address must be one literal IPv4 address, got {operator_address}.")

    if not (
        _is_list(admin_users)
        and len(admin_users) > 0
        and all(_matches(_USER, user) for user in admin_users)
        and not any(user.startswith("cd-agent-") for user in admin_users)
    ):
        errors.append(f"cd_agent_admin_users must be a non-empty list of plain user names outside cd-agent-*, got {admin_users}.")

    if not _is_list(jobs):
        return [*errors, "cd_agent_jobs must hold at least one job, with unique names."]

    for job in jobs:
        problems = _job_problems(job, default_timeout, heartbeat_ids)
        if problems:
            label = job.get("name", job) if isinstance(job, dict) else job
            errors.append(f"Invalid cd_agent_jobs entry {label}: {'; '.join(problems)}. The fields are in the header of roles/cd_agent/tasks/main.yaml.")

    names = [str(job.get("name")) for job in jobs if isinstance(job, dict)]
    if len(jobs) == 0 or len(set(names)) != len(names):
        errors.append("cd_agent_jobs must hold at least one job, with unique names.")
    return errors


class FilterModule:
    def filters(self) -> dict[str, Any]:
        return {"cd_agent_input_errors": cd_agent_input_errors}
