"""The commit helper: the form of a commit is made, not typed, and a message that would not pass the delivery is refused before it exists."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from _delivery_repo import MAINTAINER, SESSION, Workspace, git
from deliver_series import commit as helper
from deliver_series.commit import CommitRefused, make, stamp
from deliver_series.form import Commit, problems
from deliver_series.repository import HOMELAB, Identity

MODEL = "Test Model"


def stage(workspace: Workspace, name: str = "new.txt") -> None:
    (workspace.work / name).write_text("x\n")
    git(workspace.work, "add", name)


def test_the_time_is_stamped_at_plus_eight_whatever_the_zone_it_is_given_in() -> None:
    assert stamp(datetime.fromisoformat("2026-12-02T12:00:05+00:00")) == "2026-12-02T20:00:05+0800"


def test_a_commit_has_the_maintainer_as_author_the_session_as_committer_and_the_trailer(workspace: Workspace) -> None:
    stage(workspace)

    sha = make(workspace.work, ["feat(gateway): add the vm", "Say why."], MODEL, "main", False)

    fields = git(workspace.work, "show", "-s", "--format=%an|%ae|%cn|%ce|%ai|%ci|%B", sha).split("|", 6)
    assert fields[:4] == [MAINTAINER[0], MAINTAINER[1], SESSION[0], SESSION[1]]
    assert fields[4].endswith(" +0800") and fields[5] == fields[4]
    assert fields[6].strip() == "feat(gateway): add the vm\n\nSay why.\n\nCo-Authored-By: Test Model <noreply@anthropic.com>"
    who = Identity(*MAINTAINER)
    assert problems(Commit(sha, who, HOMELAB.committer, fields[4], fields[5], fields[6].strip()), who) == []


def test_all_stages_everything_first(workspace: Workspace) -> None:
    (workspace.work / "loose.txt").write_text("x\n")

    sha = make(workspace.work, ["docs: add a note"], MODEL, "main", True)

    assert "loose.txt" in git(workspace.work, "show", "--name-only", "--format=", sha)


@pytest.mark.parametrize(
    ("paragraphs", "reason"),
    [
        (["feat(gateway): " + "x" * 80], "at most 72"),
        (["Add the vm"], "not Conventional Commits"),
        (["feat(gateway): add the vm", "See https://claude.ai/code/session_abc"], "session link"),
        (["feat(gateway): fix 0001a"], "id, a number"),
        ([""], "needs a subject"),
    ],
)
def test_a_message_that_would_fail_the_delivery_is_refused_and_nothing_is_committed(workspace: Workspace, paragraphs: list[str], reason: str) -> None:
    stage(workspace)
    before = git(workspace.work, "rev-parse", "HEAD")

    with pytest.raises(CommitRefused, match=reason):
        make(workspace.work, paragraphs, MODEL, "main", False)

    assert git(workspace.work, "rev-parse", "HEAD") == before


def test_nothing_staged_is_refused(workspace: Workspace) -> None:
    with pytest.raises(CommitRefused, match="nothing is staged"):
        make(workspace.work, ["docs: add a note"], MODEL, "main", False)


def test_the_command_line_prints_the_commit_and_refuses_off_a_remote_session(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stage(workspace)
    arguments = ["--repo", str(workspace.work), "--model", MODEL, "-m", "docs: add a note"]

    assert helper.main(arguments) == 0
    assert capsys.readouterr().out.strip().endswith("  docs: add a note")

    monkeypatch.delenv("CLAUDE_CODE_REMOTE")
    assert helper.main(arguments) == 1
    assert "runs only where CLAUDE_CODE_REMOTE" in capsys.readouterr().err
    assert Path(workspace.work).is_dir()
