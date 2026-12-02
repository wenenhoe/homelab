"""What a clone sets once so that a command line does not repeat it: the branch to read and whether `main` may be read and merged.

These are read from the clone's own git config (`git config renovate-merge.base main`, `git config renovate-merge.allow-main true`), the
`--local` file only, and never from a file in the working tree or from the summary: a pull request can change either of those, and a setting
that lets `main` be merged must not be changeable by what is being merged. A flag on the command line overrides each. A key that is not
set, or that git cannot read, is unset; the setting that widens what the tool may do then stays off.
"""

from __future__ import annotations

from pathlib import Path

from land_series.run import checked, run

SECTION = "renovate-merge"
BASE = "base"
ALLOW_MAIN = "allow-main"


def repo_root() -> Path:
    """The top of the git checkout the current directory is in."""
    return Path(checked(["git", "rev-parse", "--show-toplevel"]).text)


def _read(repo: Path, key: str, *options: str) -> str | None:
    result = run(["git", "-C", str(repo), "config", "--local", *options, "--get", f"{SECTION}.{key}"])
    return result.text if result.returncode == 0 and result.text else None


def base(repo: Path) -> str | None:
    return _read(repo, BASE)


def allow_main(repo: Path) -> bool:
    return _read(repo, ALLOW_MAIN, "--type=bool") == "true"
