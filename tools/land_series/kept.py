"""The local branches a replay leaves for review, and the record that shows they are still as the tool built them.

`series/<slug>` is a pull request's branch, and the branches form a chain: a pull request's commits sit on the one before, and
the first on the base. A record beside the repository's git directory holds the first and last commit the tool built and a hash
of the patches they came from, so landing pushes a branch only while its tip is that commit and the patches are the ones in the
series file. The branch is never compared with a rebuild: a rebuilt commit carries the time of the rebuild as its committer date, so
it differs from the kept one in something nobody changed.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Collection, Sequence
from pathlib import Path

from land_series.manifest import Layer, Pull, group_pulls
from land_series.replay import LayerResult, git_run, git_text

BRANCH_PREFIX = "series/"
RECORDS_DIR = "land-series"
LANDED_DIR = "landed"
LANDED_KEEP_SECONDS = 90 * 24 * 3600


class KeptError(Exception):
    """A kept branch is missing, was not left by this tool, or has changed since."""


def taken_message(taken: Sequence[tuple[str, str]], series: str) -> str:
    named = ", ".join(f"{BRANCH_PREFIX}{slug} (series {owner})" for slug, owner in taken)
    flags = " ".join(f"--take-over {slug}" for slug, _ in taken)
    return (
        f"{named} belongs to another series than {series or 'this one'}: a branch slug is one pull request, so give the pull request a slug of its own, "
        f"or land the other series, or, when this series replaces that pull request (a recut that changed the series' first slug), run again with `{flags}`"
    )


def branch_of(pull: Pull | Layer) -> str:
    return f"{BRANCH_PREFIX}{pull.slug}"


def common_dir(repo: Path) -> Path:
    """The git directory the clone's worktrees share, where the tool keeps what outlives a run."""
    return Path(git_text(git_run(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")))


def _records_dir(repo: Path) -> Path:
    return common_dir(repo) / RECORDS_DIR


def _record_path(repo: Path, pull: Pull | Layer) -> Path:
    return _records_dir(repo) / f"{pull.slug}.json"


def _recorded(repo: Path, pull: Pull | Layer) -> dict[str, str] | None:
    return _read_record(_record_path(repo, pull))


def _branch_tip(repo: Path, branch: str) -> str | None:
    result = git_run(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    return git_text(result) if result.returncode == 0 else None


def _tip(repo: Path, pull: Pull | Layer) -> str | None:
    return _branch_tip(repo, branch_of(pull))


def _patch_hash(pull: Pull) -> str:
    """One hash for the pull request's patches, in order."""
    return hashlib.sha256(b"".join(hashlib.sha256(layer.patch).digest() for layer in pull.layers)).hexdigest()


def _checked_out(repo: Path) -> set[str]:
    """The branches checked out in this repository or any of its worktrees."""
    listing = git_text(git_run(repo, "worktree", "list", "--porcelain"))
    return {line.removeprefix("branch refs/heads/") for line in listing.splitlines() if line.startswith("branch refs/heads/")}


def _built(results: Sequence[LayerResult]) -> list[tuple[Pull, str, str]]:
    """For each pull request the replay applied: it, its first commit and its last."""
    built = []
    for pull in group_pulls([result.layer for result in results if result.applied]):
        commits = {result.layer.id: result.commit for result in results if result.applied and result.layer.number == pull.number}
        built.append((pull, commits[pull.layers[0].id] or "", commits[pull.layers[-1].id] or ""))
    return built


def foreign(repo: Path, slugs: Sequence[str], series: str, take_over: Collection[str] = ()) -> list[tuple[str, str]]:
    """The slugs among `slugs` whose kept branch belongs to another series and is not named in `take_over`, each with that series' name.

    A pull request's branch is its slug, so two series cannot share one: the second replay would replace the first's branch. A record from before
    a series was named belongs to whoever runs next, and a record whose branch is gone belongs to nobody: `keep` overwrites it.
    """
    return [(slug, owner) for slug, owner in _held(repo, slugs, series) if slug not in take_over]


def _held(repo: Path, slugs: Sequence[str], series: str) -> list[tuple[str, str]]:
    found = []
    for slug in dict.fromkeys(slugs):
        owner = (_read_record(_records_dir(repo) / f"{slug}.json") or {}).get("series", "")
        if owner and owner != series and _branch_tip(repo, f"{BRANCH_PREFIX}{slug}") is not None:
            found.append((slug, owner))
    return found


def takeovers(repo: Path, slugs: Sequence[str], series: str, take_over: Collection[str]) -> list[tuple[str, str]]:
    """The (slug, previous series) pairs this replay takes over from another series; raises when a takeover is not allowed.

    A takeover replaces another series' branch and record, so it is refused for a slug that is not one of this series' pull requests, for a branch
    that is checked out and for one whose tip is not the recorded commit (work nobody reviewed is not overwritten).
    """
    if outside := sorted(set(take_over) - set(slugs)):
        raise KeptError(f"--take-over {', '.join(outside)}: not a pull request of this series, which has {', '.join(dict.fromkeys(slugs))}")
    taken = [(slug, owner) for slug, owner in _held(repo, slugs, series) if slug in take_over]
    checked_out = _checked_out(repo)
    for slug, owner in taken:
        branch = f"{BRANCH_PREFIX}{slug}"
        if branch in checked_out:
            raise KeptError(f"--take-over {slug}: {branch} is checked out; switch to another branch (`git switch main`), then run again")
        if (_read_record(_records_dir(repo) / f"{slug}.json") or {}).get("tip") != _branch_tip(repo, branch):
            raise KeptError(f"--take-over {slug}: {branch} (series {owner}) is not as this tool left it; delete or rename it, or land from it as it is")
    return taken


def _read_record(path: Path) -> dict[str, str] | None:
    return json.loads(path.read_text()) if path.exists() else None


def keep(
    repo: Path,
    results: Sequence[LayerResult],
    series: str = "",
    after: str = "",
    needs: Sequence[tuple[int, str]] = (),
    take_over: Collection[str] = (),
    say: Callable[[str], None] = lambda text: None,
) -> list[str]:
    """Leave a branch for each pull request the replay applied, replacing one this tool left earlier; return the branch names.

    Refuses, before changing anything, a branch that exists but is not one this tool left unchanged, one that is checked out, and one that
    another series left (`series` names this one; the branch's record holds the one that left it) unless `take_over` names its slug and
    `takeovers` allows it; `say` reports each branch taken over. A series built on another's pull request
    (`after`) records the (author time, subject) of each commit that pull request still needs to land (`needs`), which is how landing knows it has.
    """
    built = _built(results)
    slugs = [pull.slug for pull, _, _ in built]
    taken_over = takeovers(repo, slugs, series, take_over)
    if taken := foreign(repo, slugs, series, take_over):
        raise KeptError(taken_message(taken, series))
    for pull, _, _ in built:
        tip, record = _tip(repo, pull), _recorded(repo, pull)
        if tip is not None and (record is None or record["tip"] != tip):
            raise KeptError(f"{branch_of(pull)} exists and is not as this tool left it; delete or rename it, or land from it as it is")
    checked_out = _checked_out(repo)
    for pull, _, _ in built:
        if branch_of(pull) in checked_out:
            raise KeptError(f"{branch_of(pull)} is checked out; switch to another branch (`git switch main`), then run again so it can be rebuilt")
    names = []
    for pull, first, last in built:
        created = git_run(repo, "branch", "--force", branch_of(pull), last)
        if created.returncode != 0:
            raise KeptError(f"cannot update {branch_of(pull)}: {git_text(created)}")
        path = _record_path(repo, pull)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"first": first, "tip": last, "patch": _patch_hash(pull), "series": series, "after": after, "needs": [list(pair) for pair in needs]})
        )
        names.append(branch_of(pull))
    for slug, owner in taken_over:
        say(f"took over {BRANCH_PREFIX}{slug} from series {owner}; its record now names series {series}")
    return names


def branch_tip_if_kept(repo: Path, slug: str) -> str | None:
    """The tip of `series/<slug>` while it is still as this tool left it, else None."""
    tip = _branch_tip(repo, f"{BRANCH_PREFIX}{slug}")
    record = _read_record(_records_dir(repo) / f"{slug}.json")
    return tip if tip is not None and record is not None and record["tip"] == tip else None


def needs_of(repo: Path, pulls: Sequence[Pull]) -> tuple[str, list[tuple[int, str]]]:
    """What the kept branches of `pulls` wait for: the pull request they follow and the commits of it that must have landed, each as (author time, subject)."""
    after, needs = "", []
    for pull in pulls:
        record = _recorded(repo, pull) or {}
        after = after or str(record.get("after", ""))
        needs += [(int(stamp), str(subject)) for stamp, subject in record.get("needs", [])]
    return after, sorted(set(needs))


def approve(repo: Path, pull: Pull) -> None:
    """Record that the maintainer reviewed the pull request's kept branch as built from its patches; a rebuilt branch is asked about again."""
    record = _recorded(repo, pull)
    if record is not None:
        _record_path(repo, pull).write_text(json.dumps({**record, "approved": _patch_hash(pull)}))


def is_approved(repo: Path, pull: Pull) -> bool:
    record = _recorded(repo, pull)
    return record is not None and record.get("approved") == _patch_hash(pull)


def kept_tip(repo: Path, pull: Pull) -> tuple[str, str]:
    """The first and last commit of the pull request's kept branch, if the branch is still exactly what the tool built from its patches."""
    tip = _tip(repo, pull)
    if tip is None:
        raise KeptError(f"pull request {pull.number} has no {branch_of(pull)}; run again to replay the series")
    record = _recorded(repo, pull)
    if record is None or record["tip"] != tip:
        raise KeptError(f"{branch_of(pull)} has changed since the tool built it; delete it and run again to rebuild it from its patches")
    if "first" not in record:
        raise KeptError(f"{branch_of(pull)} was kept by an older version of this tool; delete it and run again to rebuild it")
    if record["patch"] != _patch_hash(pull):
        raise KeptError(f"{branch_of(pull)} was built from different patches than pull request {pull.number} now has; run again to rebuild it")
    return record["first"], tip


def is_ready(repo: Path, first: str, base: str) -> bool:
    """Whether `base` holds exactly the tree the first commit was built on, so the commits apply to `base` as built and the views are still right."""
    built_on = git_run(repo, "rev-parse", "--verify", "--quiet", f"{first}^1^{{tree}}")
    current = git_run(repo, "rev-parse", "--verify", "--quiet", f"{base}^{{tree}}")
    return built_on.returncode == 0 and current.returncode == 0 and git_text(built_on) == git_text(current)


def rebase(repo: Path, pull: Pull, first: str, tip: str, base: str) -> tuple[str, str]:
    """Move the kept commits onto `base`'s current commit, and return the new first and last; the same ones when already there.

    Only valid once `is_ready` holds: `base` has the tree the first commit was built on, so every new commit has the very
    tree that was reviewed and author, committer, dates and message carry over. The first one's parent is the commit the
    previous pull request's merge left on `base`, so the pull requests land on one line instead of a chain of side branches.
    """
    base_commit = git_text(git_run(repo, "rev-parse", f"{base}^{{commit}}"))
    if git_text(git_run(repo, "rev-parse", f"{first}^1")) == base_commit:
        return first, tip
    names = ("AUTHOR_NAME", "AUTHOR_EMAIL", "AUTHOR_DATE", "COMMITTER_NAME", "COMMITTER_EMAIL", "COMMITTER_DATE")
    commits = git_text(git_run(repo, "rev-list", "--reverse", f"{first}^1..{tip}")).split()
    parent, new_first = base_commit, ""
    for commit in commits:
        who = git_text(git_run(repo, "log", "-1", "--format=%an%n%ae%n%aI%n%cn%n%ce%n%cI", commit)).split("\n")
        message = git_run(repo, "log", "-1", "--format=%B", commit).stdout
        made = git_run(
            repo, "commit-tree", f"{commit}^{{tree}}", "-p", parent, stdin=message, env={f"GIT_{name}": value for name, value in zip(names, who, strict=True)}
        )
        if made.returncode != 0:
            raise KeptError(f"cannot move {branch_of(pull)} onto {base}: {git_text(made)}")
        parent = git_text(made)
        new_first = new_first or parent
    moved = git_run(repo, "update-ref", f"refs/heads/{branch_of(pull)}", parent, tip)
    if moved.returncode != 0:
        raise KeptError(f"cannot move {branch_of(pull)} onto {base}: {git_text(moved)}")
    record = _recorded(repo, pull) or {}
    _record_path(repo, pull).write_text(json.dumps({**record, "first": new_first, "tip": parent, "patch": _patch_hash(pull)}))
    return new_first, parent


def mark_landed(repo: Path, pull: Pull) -> None:
    """Remember that the pull request merged from this clone, so a series that follows it knows there is no branch to wait for; marks older than 90 days go."""
    directory = _records_dir(repo) / LANDED_DIR
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{pull.slug}.json").write_text(json.dumps({"landed": time.time()}))
    for old in directory.glob("*.json"):
        if time.time() - old.stat().st_mtime > LANDED_KEEP_SECONDS:
            old.unlink(missing_ok=True)


def has_landed(repo: Path, slug: str) -> bool:
    return (_records_dir(repo) / LANDED_DIR / f"{slug}.json").exists()


def forget(repo: Path, pull: Pull) -> bool:
    """Delete a merged pull request's branch and record, and note that it landed.

    The record goes either way; a branch that is checked out stays, and False says so.
    """
    mark_landed(repo, pull)
    deleted = git_run(repo, "branch", "--delete", "--force", branch_of(pull)).returncode == 0
    _record_path(repo, pull).unlink(missing_ok=True)
    return deleted or _branch_tip(repo, branch_of(pull)) is None


def leftovers(repo: Path, active: Sequence[Layer]) -> list[str]:
    """The kept branches the tool left for pull requests that are not in `active`: dropped from the series, renamed, or already landed.

    A record whose branch is gone is deleted here, so a branch removed by hand is not reported again.
    """
    wanted = {layer.slug for layer in active}
    found = []
    for path in sorted(_records_dir(repo).glob("*.json")):
        if path.stem in wanted:
            continue
        branch = f"{BRANCH_PREFIX}{path.stem}"
        if _branch_tip(repo, branch) is None:
            path.unlink()
        else:
            found.append(branch)
    return found
