"""A series built on a pull request of another series: replay it on that pull request's kept branch, and land it only once that pull request has.

`# after: <slug>` in the manifest names the pull request. The replay starts from `series/<slug>` instead of the base, so the series is
checked on the state it will merge onto, and records which commits of that pull request (and the ones before it) it needs in the base. `--land`
waits until they are there, by author time and subject as the rest of the tool recognises a landed commit, so a branch the other series
rebuilt or rebased on the way in is still the one it waited for.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from land_series.kept import BRANCH_PREFIX, KeptError, branch_tip_if_kept, has_landed
from land_series.land import LandError, fetch
from land_series.replay import git_run, git_text, landed_in

POLL_SECONDS = 30.0
MAX_POLLS = 720  # six hours at the interval above


@dataclass(frozen=True)
class Dependency:
    """The branch to replay on and the commits of it the base does not hold yet, as (author time, subject)."""

    ref: str
    needs: tuple[tuple[int, str], ...]


def resolve(
    repo: Path,
    slug: str,
    base: str,
    held: Callable[[], bool],
    say: Callable[[str], None],
    sleep: Callable[[float], None] = time.sleep,
    polls: int = MAX_POLLS,
) -> Dependency:
    """The kept branch of `slug`, waiting for it while a run that is going holds the slug and has not kept it yet.

    A pull request that merged from this clone leaves no branch and no dependency: the series replays on the base. A branch that is not there
    with no run to leave it and no merge from this clone is an error: the other series was never replayed here, or it landed from another clone
    and this series needs its `# after:` line removed.
    """
    waited = False
    for _ in range(polls):
        tip = branch_tip_if_kept(repo, slug)
        if tip is not None:
            if waited:
                say(f"{BRANCH_PREFIX}{slug} is kept; replaying on it")
            return Dependency(f"{BRANCH_PREFIX}{slug}", _needs(repo, tip, base))
        if has_landed(repo, slug):
            say(f"{BRANCH_PREFIX}{slug} has landed from this clone; replaying on {base}")
            return Dependency(base, ())
        if not held():
            raise KeptError(
                f"`# after: {slug}`: there is no kept {BRANCH_PREFIX}{slug} and no run is making it. Replay the series that holds it first; "
                "if it landed from another clone, remove the `# after:` line"
            )
        if not waited:
            say(f"waiting for the run that holds {slug} to keep {BRANCH_PREFIX}{slug}")
            waited = True
        sleep(POLL_SECONDS)
    raise KeptError(f"{BRANCH_PREFIX}{slug} was not kept after {polls * POLL_SECONDS / 3600:g} hours; the run that holds {slug} is still going")


def _needs(repo: Path, tip: str, base: str) -> tuple[tuple[int, str], ...]:
    """The commits of `tip`'s history the base lacks, which are what landing the branch brings in."""
    listed = git_run(repo, "log", f"{base}..{tip}", "--format=%at%x09%s")
    if listed.returncode != 0:
        raise KeptError(f"cannot read what {tip[:10]} adds to {base}: {git_text(listed)}")
    landed = landed_in(repo, base)
    pairs = set()
    for line in listed.stdout.decode("utf-8", errors="replace").splitlines():
        stamp, _, subject = line.partition("\t")
        pair = (int(stamp), " ".join(subject.split()))
        if pair not in landed:
            pairs.add(pair)
    return tuple(sorted(pairs))


def wait_landed(
    repo: Path,
    base: str,
    after: str,
    needs: Sequence[tuple[int, str]],
    say: Callable[[str], None],
    sleep: Callable[[float], None] = time.sleep,
    polls: int = MAX_POLLS,
) -> None:
    """Return once every commit in `needs` is in `base`, fetching it as often as the interval says; raise when they are not after the limit."""
    if not needs:
        return
    told = False
    for poll in range(polls):
        if poll:
            sleep(POLL_SECONDS)
        fetch(repo, base)
        missing = [pair for pair in needs if pair not in landed_in(repo, base)]
        if not missing:
            if told:
                say(f"{BRANCH_PREFIX}{after} has landed on {base}")
            return
        if not told:
            say(f"waiting for {BRANCH_PREFIX}{after} to land on {base} ({len(needs) - len(missing)} of {len(needs)} commits there)")
            told = True
    raise LandError(
        f"{BRANCH_PREFIX}{after} had not landed on {base} after {polls * POLL_SECONDS / 3600:g} hours, so the series that follows it was not landed"
    )
