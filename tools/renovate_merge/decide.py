"""Whether a Renovate pull request may merge without a person, and if not, why not.

`python3 -m renovate_merge.decide --pr pr.json --files files.txt --diff diff.txt --unexercised LIST` reads what the workflow fetched about one pull request and
prints a verdict as Markdown, and with `--verdict FILE` writes its action there. It changes nothing on GitHub: the workflow acts.
Standard library only, since a workflow's own python3 runs it.

Whether a class may merge unattended is Renovate's rule: it labels the pull request `automerge-candidate`. Everything here can only hold a pull request back.
The release notes are an upstream's text, so no word in them adds a pull request to the class.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from renovate_merge import analysis, changelog, digest
from renovate_merge.flags import LEVEL_NONE

# The REST API names the app `wenenhoe-renovate[bot]`; `gh pr view --json author` names the same app `app/wenenhoe-renovate`.
APP_LOGINS = frozenset({"wenenhoe-renovate[bot]", "app/wenenhoe-renovate"})
BASE = "maintenance"
CANDIDATE = "automerge-candidate"
HOLD = "needs-manual-review"

ENABLE = "enable"
HELD = "hold"
SKIP = "not-a-candidate"

DIGEST_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{7,64}$")
# Three numbers, an optional suffix such as `-builder`, and the digest a pin adds.
VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?P<suffix>-[A-Za-z0-9.]+)?(?:@sha256:[0-9a-f]{64})?$")
PRERELEASE_RE = re.compile(r"^-(?:rc|alpha|beta|pre|dev|snapshot|nightly)", re.IGNORECASE)
UNREADABLE_DIFF = "diff-unreadable"
UNEXERCISED_LIST = ".github/automerge-unexercised-pins.txt"


@dataclass(frozen=True)
class Proposal:
    number: int
    author: str
    base: str
    branch: str
    labels: frozenset[str]
    body: str
    files: tuple[str, ...]
    diff: str


@dataclass(frozen=True)
class Verdict:
    action: str
    reasons: tuple[str, ...] = ()


def step(old: str, new: str) -> str:
    """`digest` for a change of digest alone, `patch` for the third number of a version, otherwise `other`.

    `other` is a minor, a major, a pre-release or a tag that is no version."""
    if DIGEST_RE.match(old) and DIGEST_RE.match(new):
        return "digest"
    before, after = VERSION_RE.match(old), VERSION_RE.match(new)
    if not before or not after:
        return "other"
    if before.group("suffix") != after.group("suffix") or PRERELEASE_RE.match(after.group("suffix") or ""):
        return "other"
    if before.group(1, 2) == after.group(1, 2) and before.group(3) != after.group(3):
        return "patch"
    return "other"


def decide(proposal: Proposal, unexercised: frozenset[str]) -> Verdict:
    """`not-a-candidate` unless the pull request is the Renovate app's, into `maintenance`, labelled a candidate by Renovate's rule. A candidate is held back
    for every reason below and enabled when none holds."""
    if proposal.author not in APP_LOGINS:
        return Verdict(SKIP, (f"the author is {proposal.author}, not the Renovate app",))
    if proposal.base != BASE:
        return Verdict(SKIP, (f"it targets {proposal.base}, not {BASE}",))
    if CANDIDATE not in proposal.labels:
        return Verdict(SKIP, (f"Renovate's rules did not label it `{CANDIDATE}`",))
    reasons: list[str] = []
    if HOLD in proposal.labels:
        reasons.append(f"it is labelled `{HOLD}`")
    refresh = digest.is_refresh(proposal.branch)
    if refresh and (not proposal.diff.strip() or UNREADABLE_DIFF in proposal.diff):
        reasons.append("the diff of the digest refresh was not read")
    reading = analysis.read(proposal.body, proposal.branch, proposal.diff)
    if reading.level != LEVEL_NONE:
        categories = ", ".join(sorted({flag.category for flag in reading.flags})) or "a version change"
        reasons.append(f"the release notes or description are at level `{reading.level}` ({categories})")
    reasons += _update_reasons(reading.updates, refresh)
    touched = sorted(set(proposal.files) & unexercised)
    if refresh and touched:
        touched = [path for path in digest.uncovered(proposal.diff, unexercised) if path in touched]
    if touched:
        carried = ", to a reference no other changed file carries" if refresh else ""
        reasons.append(f"it changes a pin that no job runs{carried}: {', '.join(touched)}")
    if not proposal.files:
        reasons.append("the list of changed files was not read")
    return Verdict(HELD if reasons else ENABLE, tuple(reasons))


def _update_reasons(updates: list[changelog.Update], refresh: bool) -> list[str]:
    """Why the table of updates does not show only what the class allows: a digest on a refresh, a patch on any other pull request."""
    if not updates:
        return ["the description has no table of updates to read"]
    wanted = "digest" if refresh else "patch"
    wrong = [f"{update.name} {update.old} → {update.new}" for update in updates if step(update.old, update.new) != wanted]
    if not wrong:
        return []
    shown = ", ".join(wrong[:5]) + (f" and {len(wrong) - 5} more" if len(wrong) > 5 else "")
    return [f"not every update is {'a digest of the same tag' if refresh else 'a patch'}: {shown}"]


def markdown(proposal: Proposal, verdict: Verdict) -> str:
    """The verdict as a job summary. What a pull request says is quoted as data and never interpreted."""
    heading = {ENABLE: "Enable auto-merge", HELD: "Label `needs-manual-review`", SKIP: "Not a candidate"}[verdict.action]
    lines = [f"## #{proposal.number}: {heading}", ""]
    lines += [f"- {reason}" for reason in verdict.reasons]
    if verdict.action == ENABLE:
        lines.append(
            "- the author, base and label are Renovate's, the notes carry no flag, every update is of the class, and no changed file is a pin that no job runs"
        )
    return "\n".join(lines) + "\n"


def read_list(path: Path) -> list[str]:
    """The paths a list file names, one a line, without its blank lines and `#` comments."""
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")]


def load(pr: Path, files: Path, diff: Path | None) -> Proposal:
    """The proposal from `gh pr view --json number,author,baseRefName,headRefName,labels,body`, the changed files one a line, and the diff when there is one."""
    record = json.loads(pr.read_text(encoding="utf-8"))
    text = diff.read_text(encoding="utf-8", errors="replace") if diff and diff.is_file() else ""
    return Proposal(
        number=int(record["number"]),
        author=str((record.get("author") or {}).get("login") or ""),
        base=str(record["baseRefName"]),
        branch=str(record["headRefName"]),
        labels=frozenset(str(label["name"]) for label in record.get("labels") or []),
        body=str(record.get("body") or ""),
        files=tuple(read_list(files)) if files.is_file() else (),
        diff=text,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pr", type=Path, required=True)
    parser.add_argument("--files", type=Path, required=True)
    parser.add_argument("--diff", type=Path)
    parser.add_argument("--unexercised", type=Path, required=True)
    parser.add_argument("--verdict", type=Path, help="write the action, one of enable, hold or not-a-candidate, to this file")
    args = parser.parse_args(argv)
    try:
        proposal = load(args.pr, args.files, args.diff)
        unexercised = frozenset(read_list(args.unexercised))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"renovate_merge.decide: cannot read the inputs: {error!r}", file=sys.stderr)
        return 2
    verdict = decide(proposal, unexercised)
    print(markdown(proposal, verdict), end="")
    if args.verdict:
        args.verdict.write_text(verdict.action + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
