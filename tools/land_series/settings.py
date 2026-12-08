"""What a clone sets once so that a command line does not repeat it: the directory the series files are downloaded to, whether the
local branch a series landed on is moved up to the remote's afterwards, and the command that opens a pull request's branch for review.

Each is read from the clone's own git config (`git config --local land-series.dir ~/Downloads`), the `--local` file only. A key that is not
set, or that git cannot read, is unset. A leading `~` is expanded.
"""

from __future__ import annotations

import shlex
from pathlib import Path

from land_series.run import run

SECTION = "land-series"
DIR = "dir"
FAST_FORWARD = "fast-forward"
REVIEW_COMMAND = "review-command"
SERIES_SUFFIX = ".series"


def repo_root(cwd: Path | None = None) -> Path | None:
    """The top of the git checkout `cwd` (the current directory when not given) is in, or None outside one."""
    result = run(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
    return Path(result.text) if result.returncode == 0 and result.text else None


def drop_dir(repo: Path) -> Path | None:
    result = run(["git", "-C", str(repo), "config", "--local", "--get", f"{SECTION}.{DIR}"])
    return Path(result.text).expanduser() if result.returncode == 0 and result.text else None


def series_in(directory: Path) -> list[Path]:
    """The series files directly in `directory`, oldest first, so the order is the order they were written in."""
    return sorted((path for path in directory.glob(f"*{SERIES_SUFFIX}") if path.is_file()), key=lambda path: (path.stat().st_mtime, path.name))


def fast_forward_enabled(repo: Path) -> bool:
    """Whether the landed-on branch is moved after a landing: yes unless `land-series.fast-forward` is set to `false`."""
    result = run(["git", "-C", str(repo), "config", "--local", "--type=bool", "--get", f"{SECTION}.{FAST_FORWARD}"])
    return not (result.returncode == 0 and result.text == "false")


def review_command(repo: Path) -> list[str]:
    """The words of `land-series.review-command` (`lazygit`, say), or none when it is not set.

    `{branch}` and `{base}` in a word stand for the branch to review and the commit it was built on.
    """
    result = run(["git", "-C", str(repo), "config", "--local", "--get", f"{SECTION}.{REVIEW_COMMAND}"])
    return shlex.split(result.text) if result.returncode == 0 and result.text else []
