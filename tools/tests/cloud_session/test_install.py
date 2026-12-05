"""The session's installation runs its three steps in order, each where it belongs, and stops at the first that fails."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from cloud_session import install


def runner(statuses: list[int]) -> tuple[list[tuple[list[str], Path]], object]:
    calls: list[tuple[list[str], Path]] = []
    remaining = iter(statuses)

    def run(command: list[str], *, cwd: Path, check: bool) -> subprocess.CompletedProcess[bytes]:
        calls.append((command, cwd))
        return subprocess.CompletedProcess(command, next(remaining))

    return calls, create_autospec(subprocess.run, side_effect=run)


def test_the_dependencies_and_both_collection_files_are_installed_in_order(tmp_path: Path) -> None:
    calls, run = runner([0, 0, 0])

    status = install.install(tmp_path, run)

    galaxy = ["uv", "run", "ansible-galaxy", "collection", "install", "-r"]
    assert (status, calls) == (
        0,
        [
            (["uv", "sync", "--locked", "--group", "dev"], tmp_path),
            ([*galaxy, "requirements.yml"], tmp_path / "ansible"),
            ([*galaxy, "roles/molecule_helpers/requirements.yml"], tmp_path / "ansible"),
        ],
    )


def test_a_failed_step_stops_the_rest_and_its_status_is_the_result(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    calls, run = runner([0, 5, 0])

    status = install.install(tmp_path, run)

    assert (status, len(calls), "exited 5" in capsys.readouterr().err) == (5, 2, True)


def test_the_steps_name_files_that_exist_in_the_checkout() -> None:
    repo = install.REPO_ROOT
    named = [repo / where / command[-1] for _, command, where in install.STEPS if command[-1].endswith(".yml")]

    assert [path for path in named if not path.is_file()] == []
