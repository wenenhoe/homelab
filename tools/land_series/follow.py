"""Bring the local branch a series landed on up to the remote's, once everything has merged.

The replay and the landing work from `origin/<branch>`, so the local branch of that name only lags behind and is what the next
branch is cut from. It is moved only when that is a fast-forward and loses nothing: a branch with commits of its own, a working
tree with changes and a failed merge each leave it as it is and say why. A branch checked out in a worktree is merged there, which
runs the clone's `post-merge` hook as a pull would; one checked out nowhere has its ref moved and no working tree is touched.
"""

from __future__ import annotations

from pathlib import Path

from land_series.replay import git_run, git_text
from land_series.settings import fast_forward_enabled


def _checked_out_at(repo: Path, branch: str) -> Path | None:
    """The worktree of `repo` that has `branch` checked out, if any."""
    path = None
    for line in git_text(git_run(repo, "worktree", "list", "--porcelain")).splitlines():
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree "))
        elif line == f"branch refs/heads/{branch}":
            return path
    return None


def fast_forward(repo: Path, base: str) -> str | None:
    """Move the local branch `base` names (`origin/main` is `main`) to it; return a line saying what was done or why not, None when nothing is to say."""
    _, _, branch = base.partition("/")
    ref = f"refs/heads/{branch}"
    local = git_run(repo, "rev-parse", "--verify", "--quiet", ref)
    remote = git_run(repo, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    if not fast_forward_enabled(repo) or local.returncode != 0 or remote.returncode != 0 or git_text(local) == git_text(remote):
        return None
    if git_run(repo, "merge-base", "--is-ancestor", ref, base).returncode != 0:
        return f"{branch} has commits that {base} lacks, so it was not moved"
    worktree = _checked_out_at(repo, branch)
    if worktree is None:
        moved = git_run(repo, "update-ref", ref, git_text(remote), git_text(local))
        return f"{branch} moved to {base}" if moved.returncode == 0 else f"{branch} was not moved to {base}: {git_text(moved)}"
    if git_text(git_run(worktree, "status", "--porcelain", "--untracked-files=no")):
        return f"{branch} is checked out in {worktree} with changes, so it was not moved; run `git merge --ff-only {base}` there"
    merged = git_run(worktree, "merge", "--ff-only", "--quiet", base)
    return f"{branch} moved to {base}" if merged.returncode == 0 else f"{branch} was not moved to {base}: {git_text(merged)}"
