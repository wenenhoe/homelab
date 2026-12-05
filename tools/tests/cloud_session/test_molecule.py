"""The session's Molecule run: a copy of the working tree takes the edits, the checkout does not, and the script's own status comes back."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from cloud_session import ipv6, molecule

EDIT = ipv6.Edit("ansible/roles/widget/tasks/main.yaml", "listen: [::]\n", "listen: 0.0.0.0\n", ("widget",), "widget binds [::]")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "checkout"
    (repo / "ansible/roles/widget/tasks").mkdir(parents=True)
    (repo / "ansible/roles/gadget").mkdir(parents=True)
    (repo / "ansible/roles/widget/tasks/main.yaml").write_text("listen: [::]\n")
    (repo / "ansible/scripts").mkdir()
    (repo / ".git").mkdir()
    (repo / ".venv/bin").mkdir(parents=True)
    (repo / ".venv/bin/molecule").write_text("not copied")
    monkeypatch.setattr(ipv6, "EDITS", (EDIT,))
    return repo


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """What the script was given and saw: its arguments, working directory, PATH, and the file the edit changes."""
    calls: list[dict[str, object]] = []

    def run(command: list[str], *, cwd: Path, env: dict[str, str], check: bool) -> subprocess.CompletedProcess[bytes]:
        calls.append(
            {
                "command": command,
                "cwd": cwd,
                "path": env["PATH"],
                "venv": env["VIRTUAL_ENV"],
                "git": (cwd.parent / ".git").is_dir(),
                "venv_copied": (cwd.parent / ".venv").exists(),
                "seen": (cwd / "roles/widget/tasks/main.yaml").read_text(),
            }
        )
        return subprocess.CompletedProcess(command, 7)

    monkeypatch.setattr(subprocess, "run", create_autospec(subprocess.run, side_effect=run))
    return calls


def test_the_script_runs_in_a_copy_that_has_the_edits_and_the_checkout_does_not(repo: Path, script: list[dict[str, object]]) -> None:
    status = molecule.run(["widget", "-s", "default"], repo, {"PATH": "/usr/bin"})

    call = script[0]
    assert (status, call["command"], call["seen"], (repo / "ansible/roles/widget/tasks/main.yaml").read_text()) == (
        7,
        ["./scripts/molecule-test-all.sh", "widget", "-s", "default"],
        "listen: 0.0.0.0\n",
        "listen: [::]\n",
    )


def test_a_role_that_needs_no_edit_runs_in_the_checkout_and_copies_nothing(
    repo: Path, script: list[dict[str, object]], capsys: pytest.CaptureFixture[str]
) -> None:
    status = molecule.run(["gadget", "-s", "default"], repo, {"PATH": "/usr/bin"})

    call = script[0]
    assert (status, call["cwd"], call["seen"], "runs in the checkout" in capsys.readouterr().out) == (7, repo / "ansible", "listen: [::]\n", True)


def test_the_copy_has_its_git_directory_and_the_checkouts_virtualenv_is_reached_by_path(repo: Path, script: list[dict[str, object]]) -> None:
    molecule.run(["widget"], repo, {"PATH": "/usr/bin"})

    call = script[0]
    assert (call["git"], call["venv_copied"], call["path"], call["venv"], Path(str(call["cwd"])).name) == (
        True,
        False,
        f"{repo / '.venv/bin'}:/usr/bin",
        str(repo / ".venv"),
        "ansible",
    )


def test_the_copy_is_removed_when_the_run_ends(repo: Path, script: list[dict[str, object]]) -> None:
    molecule.run(["widget"], repo, {"PATH": "/usr/bin"})

    assert not Path(str(script[0]["cwd"])).exists()


@pytest.mark.parametrize(
    ("arguments", "roles"),
    [
        pytest.param(["widget", "-s", "default"], ["widget"], id="a role and a scenario"),
        pytest.param(["widget", "gadget", "-j", "4"], ["widget", "gadget"], id="two roles"),
        pytest.param(["-s", "widget"], ["widget"], id="a scenario named like a role is taken for it"),
        pytest.param([], [], id="none"),
    ],
)
def test_the_roles_are_the_arguments_that_name_a_role_of_the_checkout(repo: Path, arguments: list[str], roles: list[str]) -> None:
    assert molecule.roles_named(repo, arguments) == roles


def test_an_edit_that_no_longer_applies_stops_the_run_before_the_script(
    repo: Path, script: list[dict[str, object]], capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "ansible/roles/widget/tasks/main.yaml").write_text("changed upstream\n")

    status = molecule.run(["widget"], repo, {"PATH": "/usr/bin"})

    assert (status, script, "update cloud_session/ipv6.py" in capsys.readouterr().err) == (2, [], True)


def test_the_run_says_which_files_it_edited(repo: Path, script: list[dict[str, object]], capsys: pytest.CaptureFixture[str]) -> None:
    molecule.run(["widget"], repo, {"PATH": "/usr/bin"})

    assert "- ansible/roles/widget/tasks/main.yaml (widget binds [::])" in capsys.readouterr().out
