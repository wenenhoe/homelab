"""What a Renovate pull request description and its diff say: the updates, the release notes and what in them is flagged.

Standard library only, so a workflow's own python3 can read a pull request with it.
"""

from __future__ import annotations

from dataclasses import dataclass

from renovate_merge import changelog, digest, flags


@dataclass(frozen=True)
class Reading:
    updates: list[changelog.Update]
    notes: str
    flags: list[flags.Flag]
    level: str


def read(body: str, branch: str, diff: str = "") -> Reading:
    """The description of the pull request on `branch`; `diff` is read only for a digest refresh, whose flags it adds to."""
    text = changelog.notes(body)
    changes = changelog.updates(body)
    # Renovate's own warnings sit outside the release notes; every other pattern is read from the notes alone, since the table is links and badges.
    found = flags.scan(text) + flags.own_warnings(body.replace(text, ""))
    if digest.is_refresh(branch):
        found += digest.tag_changes(diff)
    return Reading(changes, text, found, flags.level(changes, found))
