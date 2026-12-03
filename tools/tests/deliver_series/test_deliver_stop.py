"""The stop hook against real repositories: when it asks for a delivery, and every case where it lets the session stop."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from _delivery_repo import Workspace, git
from deliver_series import marker
from deliver_series.stop import decide, main

EVENT = json.dumps({"hook_event_name": "Stop", "stop_hook_active": False})


def landed(workspace: Workspace, sha: str) -> None:
    """The commit's patch is on `main` under a hash of its own, as after a series lands."""
    patch = git(workspace.work, "format-patch", "--stdout", "-1", sha)
    patch_file = workspace.out / "landed.patch"
    patch_file.write_text(patch + "\n")
    git(workspace.upstream, "am", "-q", str(patch_file))
    git(workspace.work, "fetch", "-q", "origin")


def test_nothing_is_owed_with_no_commit_above_the_base(workspace: Workspace) -> None:
    assert marker.owed(workspace.work) == 0


def test_each_commit_above_the_base_is_owed_until_a_series_is_recorded(workspace: Workspace) -> None:
    workspace.commit("feat(gateway): add the vm")
    workspace.commit("docs(gateway): describe it")

    assert marker.owed(workspace.work) == 2


def test_nothing_is_owed_for_the_commit_a_series_was_recorded_for(workspace: Workspace) -> None:
    head = workspace.commit("feat(gateway): add the vm")

    marker.record(workspace.work, head)

    assert marker.owed(workspace.work) == 0


def test_a_commit_after_the_recorded_one_is_owed_again(workspace: Workspace) -> None:
    marker.record(workspace.work, workspace.commit("feat(gateway): add the vm"))
    workspace.commit("docs(gateway): describe it")

    assert marker.owed(workspace.work) == 2


def test_a_commit_whose_patch_landed_under_a_new_hash_is_not_owed(workspace: Workspace) -> None:
    landed(workspace, workspace.commit("feat(gateway): add the vm"))

    assert marker.owed(workspace.work) == 0


def test_nothing_is_owed_where_git_cannot_say(tmp_path: Path) -> None:
    assert marker.owed(tmp_path / "absent") == 0


def test_a_checkout_without_a_base_ref_owes_nothing(workspace: Workspace) -> None:
    workspace.commit("feat(gateway): add the vm")
    git(workspace.work, "update-ref", "-d", "refs/remotes/origin/main")

    assert marker.owed(workspace.work) == 0


def test_the_reason_counts_the_commits_and_names_the_command() -> None:
    assert marker.reason(1).startswith("1 commit above origin/main is not on it")
    assert marker.reason(3).startswith("3 commits above origin/main are not on it")
    assert "`deliver_series`" in marker.reason(3)


def test_the_hook_blocks_a_reply_that_ends_with_commits_no_series_covers(workspace: Workspace) -> None:
    workspace.commit("feat(gateway): add the vm")

    assert decide(EVENT, workspace.work) == {"decision": "block", "reason": marker.reason(1)}


def test_the_hook_does_not_block_a_turn_a_stop_hook_already_continued(workspace: Workspace) -> None:
    workspace.commit("feat(gateway): add the vm")

    assert decide(json.dumps({"stop_hook_active": True}), workspace.work) is None


@pytest.mark.parametrize("payload", ["", "not json", "[]", "3"], ids=["empty", "text", "list", "number"])
def test_the_hook_lets_the_session_stop_on_input_it_cannot_read(workspace: Workspace, payload: str) -> None:
    workspace.commit("feat(gateway): add the vm")

    assert decide(payload, workspace.work) is None


def test_the_hook_prints_the_decision(workspace: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    workspace.commit("feat(gateway): add the vm")

    assert main([str(workspace.work)], io.StringIO(EVENT)) == 0

    assert json.loads(capsys.readouterr().out) == {"decision": "block", "reason": marker.reason(1)}


def test_the_hook_prints_nothing_when_nothing_is_owed(workspace: Workspace, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(workspace.work)], io.StringIO(EVENT)) == 0

    assert capsys.readouterr().out == ""


def test_a_failure_to_record_is_reported_as_an_error(tmp_path: Path) -> None:
    with pytest.raises(OSError, match="cannot record the delivery"):
        marker.record(tmp_path / "absent", "0" * 40)


def test_without_arguments_the_command_line_names_the_repository(
    workspace: Workspace, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace.commit("feat(gateway): add the vm")
    monkeypatch.setattr("sys.argv", ["stop", str(workspace.work)])
    monkeypatch.setattr("sys.stdin", io.StringIO(EVENT))

    assert main() == 0

    assert json.loads(capsys.readouterr().out)["decision"] == "block"


def test_without_a_repository_argument_the_current_directory_is_used(
    workspace: Workspace, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace.commit("feat(gateway): add the vm")
    monkeypatch.chdir(workspace.work)

    assert main([], io.StringIO(EVENT)) == 0

    assert json.loads(capsys.readouterr().out)["decision"] == "block"
