"""The digest-refresh pull request: what it may change, read from its diff, and where it merges among the others."""

from __future__ import annotations

import re
from collections import Counter

from renovate_merge.flags import MAX_LINE, TAG_CHANGE, Flag

# The branch of Renovate's group `docker image digest refreshes (same tag, rebuilt)` (`groupSlug: docker-digest-refreshes` in renovate.json5).
DIGEST_REFRESH_BRANCH = "renovate/docker-digest-refreshes"
MAX_REPORTED = 12
DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
FILE_RE = re.compile(r"^diff --git a/(?P<path>\S+) b/")
REF_RE = re.compile(r"[A-Za-z0-9._/-]+:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}")


def is_refresh(branch: str) -> bool:
    return branch == DIGEST_REFRESH_BRANCH


def tag_changes(diff: str) -> list[Flag]:
    """A flag for each changed line of `diff` that is not the same line with another digest.

    A refresh moves the digest of an unchanged tag, so each removed line has an added line equal to it once its digest is cut out. One that
    has none changed a tag, a version or something else, whatever the pull request says it is.
    """
    flags: list[Flag] = []
    path, removed, added = "", Counter[str](), Counter[str]()

    def close() -> None:
        for side, sign, other in ((removed, "-", added), (added, "+", removed)):
            for line in (side - other).elements():
                text = f"{path}: {sign} {line.strip()}"
                flags.append(Flag(TAG_CHANGE, text if len(text) <= MAX_LINE else f"{text[: MAX_LINE - 1]}…"))

    for raw in diff.splitlines():
        started = FILE_RE.match(raw)
        if started:
            close()
            path, removed, added = started.group("path"), Counter[str](), Counter[str]()
        elif raw.startswith("-") and not raw.startswith("---"):
            removed[DIGEST_RE.sub("sha256:", raw[1:])] += 1
        elif raw.startswith("+") and not raw.startswith("+++"):
            added[DIGEST_RE.sub("sha256:", raw[1:])] += 1
    close()
    return flags[: MAX_REPORTED + 1]


def added_refs(diff: str) -> dict[str, set[str]]:
    """The `name:tag@sha256:digest` references each file of `diff` gains, by path; a file that gains none maps to an empty set."""
    found: dict[str, set[str]] = {}
    path = ""
    for raw in diff.splitlines():
        started = FILE_RE.match(raw)
        if started:
            path = started.group("path")
            found[path] = set()
        elif raw.startswith("+") and not raw.startswith("+++") and path:
            found[path].update(REF_RE.findall(raw[1:]))
    return found


def uncovered(diff: str, unexercised: frozenset[str]) -> list[str]:
    """The changed files on `unexercised` whose new references no other changed file carries.

    A job that runs the image on this pull request reads a file that pins the same reference, so the unexercised file adds no pin that nothing runs.
    A file that gains no reference is uncovered: what it changes is not a digest the other files show.
    """
    refs = added_refs(diff)
    covered: set[str] = set().union(*(found for path, found in refs.items() if path not in unexercised))
    return sorted(path for path, found in refs.items() if path in unexercised and (not found or not found <= covered))
