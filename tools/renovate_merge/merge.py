"""Merge the pull requests a summary was read for, each only at the commit that was read.

A pull request goes in when it is still open on the summary's branch, its head is the commit the summary recorded, and every check the
rulesets require on the branch has passed. Renovate force-pushes a branch when it updates it, so a head that has moved means notes
nobody read. Nothing here uses the admin bypass: a pull request the rulesets would refuse stays open with GitHub's reason.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from land_series.land import CHECKS_INTERVAL_SECONDS, CHECKS_MAX_POLLS, FAILING_BUCKETS, PASSING_BUCKETS, LandError, required_checks
from land_series.live import Display, check_lines, hidden
from land_series.run import CommandError, run

from renovate_merge import ack, gh
from renovate_merge import checks as manifest_checks
from renovate_merge.flags import LEVEL_NONE

PROTECTED_BRANCHES = frozenset({"main"})

Progress = Callable[[str], None]
Confirm = Callable[[Sequence["Reviewed"]], bool]


class MergeError(Exception):
    """The run stopped before any pull request was merged."""


@dataclass(frozen=True)
class Reviewed:
    number: int
    title: str
    url: str
    head_sha: str
    level: str
    digest_refresh: bool = False
    fingerprint: str = ""
    auto_merge: bool = False
    acknowledged: bool = False


@dataclass(frozen=True)
class Summary:
    base: str
    pulls: dict[int, Reviewed]


@dataclass(frozen=True)
class Outcome:
    number: int
    url: str
    merged: bool
    reason: str = ""


def silent(message: str) -> None:
    """The default progress: none."""


def load_summary(text: str, allow_main: bool = False) -> Summary:
    """The summary file the `summary` command wrote; anything else is refused, since what it names gets merged.

    A summary for `main` is refused unless the caller was told to allow it. The file cannot say so itself: it is data, and one that
    named `main` as its branch would otherwise authorise the merge.
    """
    try:
        record = json.loads(text)
        base = record["base"]
        pulls = {
            item["number"]: Reviewed(
                item["number"],
                item["title"],
                item["url"],
                item["head_sha"],
                item["level"],
                item.get("digest_refresh", False) is True,
                item.get("fingerprint", "") if isinstance(item.get("fingerprint", ""), str) else "",
                item.get("auto_merge", False) is True,
            )
            for item in record["pulls"]
        }
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise MergeError(f"not a summary written by `renovate_merge summary`: {error!r}") from error
    if not isinstance(base, str) or not all(isinstance(number, int) for number in pulls):
        raise MergeError("not a summary written by `renovate_merge summary`: the branch or a pull request number has the wrong type")
    if base in PROTECTED_BRANCHES and not allow_main:
        raise MergeError(f"merging into {base} needs --allow-main: a merge there can be a deploy")
    return Summary(base, pulls)


def merge_order(pull: Reviewed) -> tuple[bool, int]:
    """A digest refresh after every other pull request, then by number: a refresh that goes in first leaves a version bump of the same image
    conflicting, and a refresh that goes in last is rebuilt by Renovate on the bumped line, which drops that image."""
    return pull.digest_refresh, pull.number


def acknowledged_numbers(summary: Summary, entries: Mapping[int, str]) -> set[int]:
    """The pull requests whose acknowledgement still covers the notes the summary holds."""
    return ack.current(entries, {number: pull.fingerprint for number, pull in summary.pulls.items()})


def select(summary: Summary, numbers: Sequence[int], entries: Mapping[int, str] | None = None) -> list[Reviewed]:
    """The pull requests named, which are merged whatever their level, or with none named every one at level `none` or acknowledged, in merge order.

    A pull request on which GitHub's auto-merge is enabled is left to it when none are named.
    """
    acked = acknowledged_numbers(summary, entries or {})
    if not numbers:
        found = (replace(pull, acknowledged=pull.number in acked) for pull in summary.pulls.values() if (pull.level == LEVEL_NONE or pull.number in acked))
        return sorted((pull for pull in found if not pull.auto_merge), key=merge_order)
    unknown = [number for number in numbers if number not in summary.pulls]
    if unknown:
        raise MergeError(f"not in the summary: {', '.join(f'#{number}' for number in unknown)}; run `summary` again")
    return sorted((replace(summary.pulls[number], acknowledged=number in acked) for number in set(numbers)), key=merge_order)


def left_to_auto_merge(summary: Summary, entries: Mapping[int, str] | None = None) -> list[int]:
    """The pull requests `select` would have chosen with none named, were GitHub's auto-merge not enabled on them."""
    acked = acknowledged_numbers(summary, entries or {})
    return sorted(number for number, pull in summary.pulls.items() if pull.auto_merge and (pull.level == LEVEL_NONE or number in acked))


OPEN_LIST_LIMIT = 1000


def still_open(repo: Path, summary: Summary, sleep: Callable[[float], None] = time.sleep) -> list[int]:
    """The summary's pull requests that are open on its branch now, so a summary is finished only when this is empty.

    A merged pull request and a closed one are both done. A listing as long as the limit may be cut short, so it counts every pull request as open.
    """
    listed = json.loads(
        gh.read(repo, "pr", "list", "--state", "open", "--base", summary.base, "--limit", str(OPEN_LIST_LIMIT), "--json", "number", sleep=sleep)
    )
    if len(listed) >= OPEN_LIST_LIMIT:
        return sorted(summary.pulls)
    return sorted(set(summary.pulls) & {item["number"] for item in listed})


class ChecksUnreadable(Exception):
    """`gh pr checks` printed something that is neither a list of checks nor the notice that none are reported yet."""


def _reported(repo: Path, number: int) -> dict[str, set[str]]:
    """Each check name the pull request has so far, with its buckets. `gh` exits 8 while checks are pending, so the exit code is not read."""
    result = run(["gh", "pr", "checks", str(number), "--json", "name,bucket"], cwd=repo, timeout=gh.GH_TIMEOUT_SECONDS)
    try:
        listed = json.loads(result.stdout)
    except json.JSONDecodeError:
        if "checks reported" in result.output:
            return {}
        raise ChecksUnreadable(result.output) from None
    buckets: dict[str, set[str]] = {}
    for check in listed:
        buckets.setdefault(check["name"], set()).add(check["bucket"])
    return buckets


def _check_state(reported: dict[str, set[str]], required: frozenset[str]) -> tuple[list[str], list[str]]:
    """The required checks that failed, and those not yet passing."""
    failed = sorted(name for name in required if reported.get(name, set()) & FAILING_BUCKETS)
    waiting = sorted(name for name in required if not reported.get(name) or not reported[name] <= PASSING_BUCKETS)
    return failed, waiting


def wait_for_checks(repo: Path, number: int, required: frozenset[str], sleep: Callable[[float], None], display: Display = hidden, label: str = "") -> str:
    """An empty string once every required check has passed, otherwise why the pull request cannot be merged.

    The display shows how many required checks have passed and which have not, and is erased on every way out.
    """
    waiting: list[str] = []
    names = sorted(required)
    try:
        for poll in range(CHECKS_MAX_POLLS):
            if poll:
                sleep(CHECKS_INTERVAL_SECONDS)
            try:
                reported = _reported(repo, number)
            except (CommandError, ChecksUnreadable) as error:
                return f"reading its checks failed: {' '.join(str(error).split())}"
            failed, waiting = _check_state(reported, required)
            if failed:
                return f"required checks failed: {', '.join(failed)}"
            if not waiting:
                return ""
            display(check_lines(label or f"#{number}", names, reported))
    finally:
        display([])
    return f"required checks still not passing after {CHECKS_MAX_POLLS * CHECKS_INTERVAL_SECONDS // 60} minutes: {', '.join(waiting)}"


def _refusal(view: dict, pull: Reviewed, base: str) -> str:
    """Why the pull request is not what the summary describes, or an empty string."""
    if view["state"] != "OPEN":
        return f"it is {view['state'].lower()}"
    if view["baseRefName"] != base:
        return f"it now targets {view['baseRefName']}, not {base}"
    if view["headRefOid"] != pull.head_sha:
        return f"its head moved from {pull.head_sha[:7]} to {view['headRefOid'][:7]} since the summary was read; run `summary` again"
    return ""


def _merge_one(
    repo: Path, pull: Reviewed, base: str, required: frozenset[str], dry_run: bool, sleep: Callable[[float], None], progress: Progress, display: Display
) -> Outcome:
    label = f"#{pull.number}"
    view = json.loads(gh.read(repo, "pr", "view", str(pull.number), "--json", "state,baseRefName,headRefOid", sleep=sleep))
    reason = _refusal(view, pull, base)
    if reason:
        return Outcome(pull.number, pull.url, False, reason)
    if dry_run:
        failed, waiting = _check_state(_reported(repo, pull.number), required)
        verdict = f"required checks failed: {', '.join(failed)}" if failed else f"checks still to pass: {', '.join(waiting)}" if waiting else "ready to merge"
        return Outcome(pull.number, pull.url, False, f"dry run: {verdict}")
    progress(f"{label}: waiting for the required checks: {', '.join(sorted(required))}")
    reason = wait_for_checks(repo, pull.number, required, sleep, display, label)
    if reason:
        return Outcome(pull.number, pull.url, False, reason)
    progress(f"{label}: merging")
    gh.change(repo, "pr", "merge", str(pull.number), "--merge", "--delete-branch", "--match-head-commit", pull.head_sha)
    return Outcome(pull.number, pull.url, True)


def merge(
    repo: Path,
    summary: Summary,
    chosen: Sequence[Reviewed],
    confirm: Confirm,
    dry_run: bool = False,
    sleep: Callable[[float], None] = time.sleep,
    progress: Progress = silent,
    display: Display = hidden,
    require: frozenset[str] = frozenset(),
) -> list[Outcome]:
    """Merge `chosen` in the order given (`select` puts digest refreshes last) once `confirm` agrees to the list.

    A pull request that cannot be merged is reported and the rest go on.

    `dry_run` reads each from GitHub as it stands and merges nothing, waits for nothing and asks nothing. The checks to wait for are, in order of
    precedence: `require`, those the repository's manifest says this pull request needs, and the ones the rulesets require.
    """
    if not chosen:
        raise MergeError("no pull request to merge: none is at level `none` or acknowledged and not left to auto-merge; name the ones you have read")
    fixed: frozenset[str] | None = require or None
    manifest = None
    try:
        gh.read(repo, "auth", "status", "--hostname", "github.com", sleep=sleep)
        if fixed is None:
            manifest = manifest_checks.load(repo, summary.base, progress)
            if manifest is None:
                fixed = required_checks(repo, summary.base, sleep)
    except (gh.GhError, LandError, manifest_checks.ManifestError) as error:
        hint = "" if require else f"; name the checks to wait for with --require-check, or list them in {manifest_checks.MANIFEST} on {summary.base}"
        raise MergeError(f"{error}{hint}") from error
    if not dry_run and not confirm(chosen):
        raise MergeError("not confirmed; nothing was merged")
    outcomes: list[Outcome] = []
    for pull in chosen:
        try:
            required = fixed if fixed is not None else manifest_checks.required_for(manifest or (), manifest_checks.changed_files(repo, pull.number, sleep))
            outcomes.append(_merge_one(repo, pull, summary.base, required, dry_run, sleep, progress, display))
        except (gh.GhError, ChecksUnreadable, CommandError, json.JSONDecodeError, KeyError) as error:
            outcomes.append(Outcome(pull.number, pull.url, False, f"GitHub said: {' '.join(str(error).split())}"))
    return outcomes
