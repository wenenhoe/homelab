"""The committed Claude Code settings: what they refuse, and that the hook they name runs the preparation module."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
SETTINGS = json.loads((REPO_ROOT / ".claude/settings.json").read_text())


def test_no_session_link_is_added_to_a_commit() -> None:
    assert SETTINGS["attribution"] == {"sessionUrl": False}


@pytest.mark.parametrize(
    "rule",
    [
        "Agent(general-purpose)",
        "Agent(Explore)",
        "Agent(Plan)",
        "Agent(web-fetch)",
        "Bash(git push *)",
        "Bash(gh *)",
        "mcp__github__*",
        "mcp__claude-code-remote__*",
    ],
)
def test_the_tool_call_is_denied(rule: str) -> None:
    assert rule in SETTINGS["permissions"]["deny"]


def test_a_subagent_cannot_start_another() -> None:
    assert SETTINGS["env"]["CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"] == "1"


def test_each_subagent_the_repository_defines_has_only_the_tools_it_needs() -> None:
    tools = {definition.stem: yaml.safe_load(definition.read_text().split("---")[1])["tools"] for definition in (REPO_ROOT / ".claude/agents").glob("*.md")}

    assert tools == {"repo-reader": "Read, Grep, Glob", "vendor-docs": "WebFetch"}


def test_a_change_to_the_settings_runs_these_tests() -> None:
    filters = yaml.safe_load((REPO_ROOT / ".github/detect-changes-filters.yml").read_text())

    assert ".claude/**" in filters["python_unit_tests"]


def hook_commands() -> list[str]:
    return [hook["command"] for entry in SETTINGS["hooks"]["SessionStart"] for hook in entry["hooks"]]


def test_the_session_start_hook_names_a_module_that_exists() -> None:
    (command,) = hook_commands()

    assert importlib.util.find_spec(command.split(" -m ")[1].split(";")[0].strip()) is not None


def test_the_session_start_hook_runs_nothing_outside_a_cloud_session(tmp_path: Path) -> None:
    (command,) = hook_commands()

    # A project directory that does not exist: reaching it at all would fail.
    done = subprocess.run(["sh", "-c", command], env={"CLAUDE_PROJECT_DIR": str(tmp_path / "absent")}, capture_output=True, text=True, check=False)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def stop_commands() -> list[str]:
    return [hook["command"] for entry in SETTINGS["hooks"]["Stop"] for hook in entry["hooks"]]


def test_the_stop_hook_names_a_module_that_exists() -> None:
    (command,) = stop_commands()

    assert importlib.util.find_spec(command.split(" -m ")[1].split(" ")[0]) is not None


def test_the_stop_hook_runs_nothing_outside_a_cloud_session(tmp_path: Path) -> None:
    (command,) = stop_commands()

    done = subprocess.run(["sh", "-c", command], env={"CLAUDE_PROJECT_DIR": str(tmp_path / "absent")}, capture_output=True, text=True, check=False)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def fetch_commands() -> list[str]:
    (entry,) = SETTINGS["hooks"]["PreToolUse"]
    assert entry["matcher"] == "WebFetch"
    return [hook["command"] for hook in entry["hooks"]]


def test_the_fetch_hook_names_a_module_that_exists() -> None:
    (command,) = fetch_commands()

    assert importlib.util.find_spec(command.split(" -m ")[1].split(";")[0].strip()) is not None


def test_the_fetch_hook_decides_nothing_outside_a_cloud_session(tmp_path: Path) -> None:
    (command,) = fetch_commands()

    done = subprocess.run(["sh", "-c", command], env={"CLAUDE_PROJECT_DIR": str(tmp_path / "absent")}, capture_output=True, text=True, check=False)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def run_fetch_hook(project_dir: Path, event: dict[str, object]) -> subprocess.CompletedProcess[str]:
    (command,) = fetch_commands()
    env = {"PATH": os.environ["PATH"], "CLAUDE_CODE_REMOTE": "true", "CLAUDE_PROJECT_DIR": str(project_dir)}

    return subprocess.run(["sh", "-c", command], input=json.dumps(event), env=env, capture_output=True, text=True, check=False)


def test_a_fetch_hook_that_cannot_run_refuses_the_fetch(tmp_path: Path) -> None:
    (tmp_path / "tools").mkdir()

    done = run_fetch_hook(tmp_path, {"tool_name": "WebFetch"})

    assert (done.returncode, "refused" in done.stderr) == (2, True)


@pytest.mark.parametrize(
    ("event", "decision"),
    [
        pytest.param({"agent_type": "vendor-docs", "tool_input": {"url": "https://docs.docker.com/engine/"}}, "allow", id="listed page from the subagent"),
        pytest.param({"agent_type": "vendor-docs", "tool_input": {"url": "https://example.com/"}}, "deny", id="unlisted host"),
        pytest.param({"tool_input": {"url": "https://docs.docker.com/engine/"}}, "deny", id="the main session"),
    ],
)
def test_the_fetch_hook_command_answers_an_event_with_the_sessions_python(event: dict[str, object], decision: str) -> None:
    done = run_fetch_hook(REPO_ROOT, {"tool_name": "WebFetch", **event})

    assert (done.returncode, json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"]) == (0, decision)
