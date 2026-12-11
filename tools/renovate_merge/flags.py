"""Where release notes and version numbers say an update may break something: a word search and a version comparison, not a verdict."""

from __future__ import annotations

import re
from dataclasses import dataclass

from renovate_merge.changelog import MAJOR, PRE_1_0_MINOR, Update

MAX_LINE = 200

# `no longer` says a feature went only when what follows is something a user relies on. Followed by a failure (`no longer panics`, `no longer leaked`)
# it describes a fix, and a changelog is full of those.
NO_LONGER = (
    r"\bno longer (?:\w+ ){0,2}?(?:support\w*|requir\w*|availab\w*|install\w*|ship\w*|provid\w*|includ\w*|need\w*|default\b|accept\w*|allow\w*"
    r"|work\b|do this|bundl\w*|enabled\b)"
)
# Removing something unused, stale or temporary tidies the project and asks nothing of a user.
INTERNAL_REMOVAL_RE = re.compile(
    r"(?i:\bremov\w+ (?:the |a |an |all |any )?(?:unused|obsolete|stale|nonexistent|redundant|dead|leftover|temporary|stray|duplicate)\b)"
)

# Case matters for BREAKING, which release notes shout, and not for the rest. A conventional-commit `feat!:` marks a breaking change by itself.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "breaking",
        re.compile(
            r"(?i:breaking[ -]change|backwards?[- ]incompatib|not backwards?[- ]compatible|incompatible change)|\bBREAKING\b|\b[a-z]+(?:\([^)\n]*\))?!:"
        ),
    ),
    # `⚠` is Renovate's own mark, and `[!CAUTION]` is GitHub's alert block for a risk, which Renovate escapes as `\[!CAUTION]`.
    ("warning", re.compile(r"⚠|\\?\[!CAUTION\]")),
    # `[!WARNING]` is the alert an author uses for what a user must know, which is a thing to read and not a break (a CVE in the image's web server
    # that the default setup does not use). Renovate's own `[!WARNING]` is read by `own_warnings`, not here.
    ("alert", re.compile(r"\\?\[!WARNING\]")),
    ("security", re.compile(r"(?i:\bCVE-\d{4}-\d+|\bGHSA-[0-9a-z]{4}|\bsecurity (?:fix|advisory|vulnerabilit))")),
    ("removal", re.compile(r"(?i:\bremov(?:e|ed|es|ing|al)\b|\bdrop(?:s|ped|ping)? support\b|" + NO_LONGER + ")")),
    ("deprecation", re.compile(r"(?i:deprecat)")),
    (
        "migration",
        re.compile(
            r"(?i:\bmigration (?:guide|required|steps?)\b|\bmigrate (?:to|from)\b|\baction required\b"
            r"|\bmanual(?:ly)? (?:step|update|intervention))"
        ),
    ),
    ("default", re.compile(r"(?i:\bdefaults? (?:to|is now|are now|has changed|changed)\b|\bnow defaults?\b|\bchanged? (?:the )?default)")),
)
# A digest refresh whose diff changes a tag is no refresh: a hand rebase that kept its side of a conflict puts back the tag a later bump replaced.
TAG_CHANGE = "tag-change"
BREAKING_CATEGORIES = frozenset({"breaking", "warning", TAG_CHANGE})
# Never skipped under a routine heading or entry: an author wrote the alert to be read wherever it stands.
ALERT = "alert"
UNSKIPPED_CATEGORIES = BREAKING_CATEGORIES | {ALERT}
# Shown in the summary and left out of the level. A CVE fixed in a release is a reason to merge it, and the word only ever held a pull request back; what
# may merge unattended is named by Renovate's rules, never by the notes. `notice` is a message of Renovate's own that says nothing about the update.
SECURITY = "security"
NOTICE = "notice"
INFORMATIONAL = frozenset({SECURITY, NOTICE})
# The Renovate messages that say nothing about whether the pull request is safe. Any other Renovate warning holds it.
HARMLESS_NOTICES = (re.compile(r"Some dependencies could not be looked up\. Check the \[Dependency Dashboard\]"),)
ALERT_START_RE = re.compile(r"^>\s*\\?\[!(?:WARNING|CAUTION)\]\s*(?P<rest>.*)$", re.IGNORECASE)
# A changelog entry that opens like a commit of routine work (`fix: remove a stray key`, `refactor: remove a parameter`) says what the change did
# inside the project, not what a user must do; the weaker words in it are left alone. The stronger categories are never skipped.
ROUTINE_ENTRY_RE = re.compile(
    r"^\W*(?:\[`?[0-9a-f]{7,}`?\]\([^)]*\)\s*)?\W*(?:fix|refactor|chore|docs?|test|ci|build|perf|style|bugfix|enhancement|api-change)\b", re.IGNORECASE
)

HEADING_RE = re.compile(r"^#{1,6}\s+(.*)$")
# A section of fixes, features, documentation or chores says what the project did or what stopped going wrong (`no longer render blank`, `remove
# the unused flag`), the opposite of what the weaker words look for. `Changes` is not here: it is where a project says what a user must do.
ROUTINE_HEADING_RE = re.compile(
    r"^\W*(?:bug ?fix(?:es)?|fix(?:es|ed)?|features?|new|enhancements?|improvements?|documentation|docs?|(?:miscellaneous )?chores?|build(?: system)?|ci"
    r"|continuous integration|(?:code )?refactor(?:ing|s)?|tests?|performance(?: improvements)?|dependenc(?:y|ies)|what.?s changed|other changes"
    r"|maintenance)\W*$",
    re.IGNORECASE,
)
# A `Removed` or `Deprecated` heading is a template some projects print in every release, with `Nothing` under it; it counts only when something is.
LISTING_HEADINGS = {"removed": "removal", "removal": "removal", "removals": "removal", "deprecated": "deprecation", "deprecations": "deprecation"}
LISTING_HEADING_RE = re.compile(r"^\W*(removed|removals?|deprecated|deprecations)\W*$", re.IGNORECASE)
EMPTY_ENTRY_RE = re.compile(r"^[\W_]*(?:nothing|none|n/a|no changes)[\W_]*$", re.IGNORECASE)

LEVEL_BREAKING = "breaking"
LEVEL_NOTABLE = "notable"
LEVEL_NONE = "none"
LEVEL_ORDER = (LEVEL_BREAKING, LEVEL_NOTABLE, LEVEL_NONE)


@dataclass(frozen=True)
class Flag:
    category: str
    line: str


def scan(text: str) -> list[Flag]:
    """Each line of `text` once per category it matches, cut to a readable length."""
    found: list[Flag] = []
    pending: Flag | None = None  # a `Removed` or `Deprecated` heading waiting to see whether anything is listed under it
    in_routine = False
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        heading = HEADING_RE.match(line)
        if heading:
            pending = None
            in_routine = ROUTINE_HEADING_RE.match(heading.group(1)) is not None
            listing = LISTING_HEADING_RE.match(heading.group(1))
            if listing:
                pending = Flag(LISTING_HEADINGS[listing.group(1).lower()], line)
                continue
        elif pending is not None:
            if EMPTY_ENTRY_RE.match(line):
                pending = None
                continue
            found.append(pending)
            pending = None
        weak_skipped = in_routine or ROUTINE_ENTRY_RE.match(line) is not None
        for category, pattern in PATTERNS:
            if not pattern.search(line) or (weak_skipped and category not in UNSKIPPED_CATEGORIES):
                continue
            if category == "removal" and INTERNAL_REMOVAL_RE.search(line):
                continue
            flag = Flag(category, line if len(line) <= MAX_LINE else f"{line[: MAX_LINE - 1]}…")
            # Renovate copies the notes of every release in a range, so one line often appears twice.
            if flag not in found:
                found.append(flag)
    return found


def own_warnings(text: str) -> list[Flag]:
    """Renovate's own warnings in the part of a description outside the release notes: a `⚠` line, and a `[!WARNING]` or `[!CAUTION]` block.

    A block says what it warns of on the lines after the marker, so the flag carries them. One of `HARMLESS_NOTICES` is a notice; anything else holds the
    pull request, since a warning nobody has seen is not one to ignore.
    """
    found: list[Flag] = []
    lines = [" ".join(raw.split()) for raw in text.splitlines()]
    index = 0
    while index < len(lines):
        line = lines[index]
        alert = ALERT_START_RE.match(line)
        if alert:
            block = [alert.group("rest")] if alert.group("rest") else []
            index += 1
            while index < len(lines) and lines[index].startswith(">"):
                block.append(lines[index].lstrip("> ").strip())
                index += 1
            said = " ".join(part for part in block if part)
            kind = NOTICE if any(notice.search(said) for notice in HARMLESS_NOTICES) else "warning"
            shown = f"> [!{'CAUTION' if 'CAUTION' in line.upper() else 'WARNING'}] {said}".strip()
            found.append(Flag(kind, shown if len(shown) <= MAX_LINE else f"{shown[: MAX_LINE - 1]}…"))
            continue
        if "⚠" in line:
            found.append(Flag("warning", line if len(line) <= MAX_LINE else f"{line[: MAX_LINE - 1]}…"))
        index += 1
    return found


def level(changes: list[Update], flags: list[Flag]) -> str:
    """`breaking` for a major version or a stated breaking change or warning, `notable` for anything weaker, `none` when nothing matched."""
    if any(change.kind == MAJOR for change in changes) or any(flag.category in BREAKING_CATEGORIES for flag in flags):
        return LEVEL_BREAKING
    if any(flag.category not in INFORMATIONAL for flag in flags) or any(change.kind == PRE_1_0_MINOR for change in changes):
        return LEVEL_NOTABLE
    return LEVEL_NONE
