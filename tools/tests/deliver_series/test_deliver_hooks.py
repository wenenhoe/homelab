"""The hook runner: the hooks this machine cannot run are skipped by the delivery's own probes, whichever kind of session it is."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from _delivery_repo import Workspace, git
from deliver_series import hooks
from deliver_series.repository import HOMELAB

DOCKER = HOMELAB.needs[0]


def met() -> dict:
    return {need.name: (lambda: None) for need in HOMELAB.needs}


@pytest.fixture
def calls(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A `pre-commit` first on PATH that logs each call; where FAKE_REWRITE names a file it rewrites that file on its first call and fails."""
    log = tmp_path_factory.mktemp("calls") / "log"
    bin_dir = tmp_path_factory.mktemp("bin")
    script = bin_dir / "pre-commit"
    script.write_text(
        '#!/bin/bash\necho "SKIP=${SKIP-} $*" >> "$FAKE_LOG"\n'
        'if [ -n "${FAKE_REWRITE-}" ] && [ ! -e "$FAKE_LOG.done" ]; then touch "$FAKE_LOG.done"; echo fixed >> "$FAKE_REWRITE"; exit 1; fi\n'
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.delenv("SKIP", raising=False)
    return log


def test_every_changed_file_is_checked_staged_unstaged_or_new_and_not_a_deleted_one(workspace: Workspace) -> None:
    for name in ("kept.txt", "gone.txt"):
        (workspace.work / name).write_text("x\n")
    git(workspace.work, "add", ".")
    git(workspace.work, "commit", "-q", "-m", "chore: add")
    (workspace.work / "kept.txt").write_text("changed\n")
    (workspace.work / "gone.txt").unlink()
    (workspace.work / "fresh.txt").write_text("new\n")

    assert hooks.changed_files(workspace.work, "origin/main") == ["fresh.txt", "kept.txt"]


def test_a_machine_without_a_docker_daemon_skips_its_hooks_and_one_with_it_does_not(
    workspace: Workspace, calls: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace.work / "new.txt").write_text("x\n")

    assert hooks.run_hooks(workspace.work, "main", [], {**met(), DOCKER.name: lambda: "no daemon"}) == 0
    assert hooks.run_hooks(workspace.work, "main", [], met()) == 0

    without, with_docker = calls.read_text().splitlines()
    assert without == f"SKIP={','.join(DOCKER.hooks)} run --files new.txt"
    assert with_docker == "SKIP= run --files new.txt"
    assert capsys.readouterr().err.count("skipping ") == 1


def test_a_hook_that_rewrote_a_file_is_run_again(workspace: Workspace, calls: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (workspace.work / "new.txt").write_text("x\n")
    monkeypatch.setenv("FAKE_REWRITE", str(workspace.work / "new.txt"))

    assert hooks.run_hooks(workspace.work, "main", [], met()) == 0

    assert len(calls.read_text().splitlines()) == 2


def test_a_failure_that_changed_nothing_is_reported_without_running_again(workspace: Workspace, calls: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (workspace.work / "new.txt").write_text("x\n")
    monkeypatch.setenv("FAKE_REWRITE", os.devnull)

    assert hooks.run_hooks(workspace.work, "main", [], met()) == 1
    assert len(calls.read_text().splitlines()) == 1


def test_arguments_after_the_dashes_replace_the_default_run(workspace: Workspace, calls: Path) -> None:
    assert hooks.run_hooks(workspace.work, "main", ["run", "--hook-stage", "pre-push"], met()) == 0

    assert calls.read_text().strip() == "SKIP= run --hook-stage pre-push"


def test_a_tree_with_no_change_has_nothing_to_check(workspace: Workspace, calls: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert hooks.run_hooks(workspace.work, "main", [], met()) == 0

    assert not calls.exists()
    assert "nothing to check" in capsys.readouterr().err
