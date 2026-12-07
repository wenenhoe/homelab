"""Moving the local branch a series landed on up to the remote's, after the last merge."""

from __future__ import annotations

import pytest
from _series_repo import Repo, git
from land_series.follow import fast_forward


def advance_remote(repo: Repo, name: str = "later.txt") -> str:
    """Put one commit on `origin/main` that the local `main` lacks, as a merge made on GitHub does; return its SHA."""
    git(repo.path, "switch", "-q", "-c", "scratch")
    (repo.path / name).write_text("later\n")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "docs: later")
    git(repo.path, "push", "-q", "origin", "scratch:main")
    git(repo.path, "switch", "-q", "main")
    git(repo.path, "branch", "-q", "-D", "scratch")
    git(repo.path, "fetch", "-q", "origin")
    return git(repo.path, "rev-parse", "origin/main")


@pytest.mark.usefixtures("github")
def test_a_branch_checked_out_with_a_clean_tree_is_merged_there(repo: Repo) -> None:
    tip = advance_remote(repo)

    said = fast_forward(repo.path, "origin/main")

    assert said == "main moved to origin/main"
    assert git(repo.path, "rev-parse", "main") == tip
    assert (repo.path / "later.txt").read_text() == "later\n"


@pytest.mark.usefixtures("github")
def test_a_branch_checked_out_nowhere_has_only_its_ref_moved(repo: Repo) -> None:
    tip = advance_remote(repo)
    git(repo.path, "switch", "-q", "-c", "work")
    (repo.path / "mine.txt").write_text("mine\n")

    said = fast_forward(repo.path, "origin/main")

    assert said == "main moved to origin/main"
    assert git(repo.path, "rev-parse", "main") == tip
    assert git(repo.path, "branch", "--show-current") == "work"
    assert not (repo.path / "later.txt").exists()
    assert (repo.path / "mine.txt").read_text() == "mine\n"


@pytest.mark.usefixtures("github")
def test_a_branch_checked_out_with_changes_is_left_and_the_command_is_named(repo: Repo) -> None:
    advance_remote(repo)
    before = git(repo.path, "rev-parse", "main")
    (repo.path / "base.txt").write_text("edited\n")

    said = fast_forward(repo.path, "origin/main")

    assert said is not None
    assert "with changes, so it was not moved; run `git merge --ff-only origin/main` there" in said
    assert git(repo.path, "rev-parse", "main") == before
    assert (repo.path / "base.txt").read_text() == "edited\n"


@pytest.mark.usefixtures("github")
def test_a_branch_with_commits_of_its_own_is_left_where_it_is(repo: Repo) -> None:
    advance_remote(repo)
    (repo.path / "own.txt").write_text("own\n")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "docs: own")
    before = git(repo.path, "rev-parse", "main")

    said = fast_forward(repo.path, "origin/main")

    assert said == "main has commits that origin/main lacks, so it was not moved"
    assert git(repo.path, "rev-parse", "main") == before


@pytest.mark.usefixtures("github")
def test_a_branch_already_at_the_remote_has_nothing_said(repo: Repo) -> None:
    assert fast_forward(repo.path, "origin/main") is None


@pytest.mark.usefixtures("github")
def test_a_base_with_no_local_branch_is_not_created(repo: Repo) -> None:
    git(repo.path, "push", "-q", "origin", "main:develop")
    git(repo.path, "fetch", "-q", "origin")

    assert fast_forward(repo.path, "origin/develop") is None
    assert git(repo.path, "branch", "--list", "develop") == ""


@pytest.mark.usefixtures("github")
def test_the_setting_turns_it_off(repo: Repo) -> None:
    advance_remote(repo)
    before = git(repo.path, "rev-parse", "main")
    git(repo.path, "config", "--local", "land-series.fast-forward", "false")

    assert fast_forward(repo.path, "origin/main") is None
    assert git(repo.path, "rev-parse", "main") == before


@pytest.mark.usefixtures("github")
def test_a_merge_that_git_refuses_is_reported_and_the_branch_stays(repo: Repo) -> None:
    advance_remote(repo)
    before = git(repo.path, "rev-parse", "main")
    (repo.path / "later.txt").write_text("in the way\n")  # untracked here, tracked on origin/main

    said = fast_forward(repo.path, "origin/main")

    assert said is not None
    assert said.startswith("main was not moved to origin/main: ")
    assert git(repo.path, "rev-parse", "main") == before
    assert (repo.path / "later.txt").read_text() == "in the way\n"
