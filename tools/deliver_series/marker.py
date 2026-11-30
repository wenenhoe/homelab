"""The record of what was delivered, and what a session still owes: the one place the `Stop` hook and `deliver_series` agree on."""

from __future__ import annotations

from pathlib import Path

from land_series.run import CommandError, run

from deliver_series.repository import HOMELAB

# A ref and not a file: a file in the checkout is an untracked change, which `deliver_series` refuses to build from.
DELIVERED_REF = "refs/delivered/series"
GIT_SECONDS = 20


def _git(repo: Path, *args: str) -> tuple[int, str]:
    done = run(["git", "-C", str(repo), *args], timeout=GIT_SECONDS)
    return done.returncode, done.text


def record(repo: Path, sha: str) -> None:
    """Note that a series was built and replayed for the commits up to `sha`."""
    try:
        code, output = _git(repo, "update-ref", DELIVERED_REF, sha)
    except CommandError as error:
        raise OSError(f"cannot record the delivery of {sha[:12]}: {error}") from error
    if code != 0:
        raise OSError(f"cannot record the delivery of {sha[:12]}: {output}")


def owed(repo: Path, base: str = HOMELAB.default_base) -> int:
    """How many commits above `origin/<base>` are neither on it by patch nor covered by the record; 0 when git cannot say."""
    try:
        code, head = _git(repo, "rev-parse", "HEAD")
        if code != 0:
            return 0
        code, recorded = _git(repo, "rev-parse", "-q", "--verify", DELIVERED_REF)
        if code == 0 and recorded == head:
            return 0
        code, listed = _git(repo, "cherry", f"{HOMELAB.remote}/{base}", "HEAD")
    except CommandError:
        return 0
    if code != 0:
        return 0
    return sum(1 for line in listed.splitlines() if line.startswith("+"))


def reason(count: int) -> str:
    noun = "commit" if count == 1 else "commits"
    return (
        f"{count} {noun} above {HOMELAB.remote}/{HOMELAB.default_base} {'is' if count == 1 else 'are'} not on it and no series was delivered for HEAD. "
        "Deliver them with `deliver_series` (docs/topics/engineering/delivering-a-series.md), or tell the maintainer why they are not delivered."
    )
