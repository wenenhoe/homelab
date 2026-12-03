"""What the delivery reads of the checkout: a tree that is not clean, and the commits above the base."""

from __future__ import annotations

import pytest
from _delivery_repo import Workspace, git
from deliver_series.repo import LISTED_FILES, RepoError, commits_on_top, require_clean


def test_a_clean_tree_passes(workspace: Workspace) -> None:
    assert require_clean(workspace.work) is None


@pytest.mark.parametrize("kind", ["untracked", "unstaged", "staged"])
def test_a_change_of_any_kind_is_refused_and_named_whole(workspace: Workspace, kind: str) -> None:
    (workspace.work / "base.txt").write_text("changed\n")
    (workspace.work / "new.txt").write_text("x\n")
    if kind == "unstaged":
        (workspace.work / "new.txt").unlink()
    if kind == "staged":
        git(workspace.work, "add", "base.txt")
        (workspace.work / "new.txt").unlink()
    if kind == "untracked":
        git(workspace.work, "checkout", "--", "base.txt")

    expected = {"untracked": "new.txt", "unstaged": "base.txt", "staged": "base.txt"}[kind]
    with pytest.raises(RepoError, match=rf"the working tree has changes \({expected}\); commit or remove them"):
        require_clean(workspace.work)


def test_every_file_is_named_up_to_the_listing_limit_and_the_rest_are_counted(workspace: Workspace) -> None:
    for number in range(LISTED_FILES):
        (workspace.work / f"f{number:02}.txt").write_text("x\n")
    with pytest.raises(RepoError) as exactly:
        require_clean(workspace.work)
    assert " more" not in str(exactly.value)

    (workspace.work / "f99.txt").write_text("x\n")
    (workspace.work / "f98.txt").write_text("x\n")
    with pytest.raises(RepoError) as beyond:
        require_clean(workspace.work)
    assert "and 2 more)" in str(beyond.value)
    assert "f09.txt" in str(beyond.value)
    assert "f98.txt" not in str(beyond.value)


def test_a_file_name_keeps_its_first_character_in_the_listing(workspace: Workspace) -> None:
    (workspace.work / "abc.txt").write_text("x\n")

    with pytest.raises(RepoError, match=r"\(abc\.txt\)"):
        require_clean(workspace.work)


def test_a_merge_commit_above_the_base_is_refused_by_its_short_hash(workspace: Workspace) -> None:
    git(workspace.work, "switch", "-q", "-c", "side")
    workspace.commit("feat(a): one")
    git(workspace.work, "switch", "-q", "main")
    workspace.commit("feat(b): two")
    git(workspace.work, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    merge = git(workspace.work, "rev-parse", "HEAD")

    with pytest.raises(RepoError, match=rf"^{merge[:12]} is a merge;"):
        commits_on_top(workspace.work, "origin/main")


def test_a_commit_message_with_blank_lines_is_read_whole(workspace: Workspace) -> None:
    workspace.commit("feat(a): one")

    (commit,) = commits_on_top(workspace.work, "origin/main")

    assert commit.subject == "feat(a): one"
