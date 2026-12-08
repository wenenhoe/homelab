"""Declared reliance between decisions (ADR 0080).

A revision's `relies_on:` says its reasoning holds only while another lineage's
boundary does. An `approved` or `accepted` revision needs every target lineage
to have an `accepted` revision, and any other state is not checked, since it
is not claiming anything. Whether an unmet entry warns or fails is decided by
the caller: check_doc_drift.py prints the ones that stand as warnings (errors
under --strict) and check_new_reliance.py fails the ones a change adds. Only
declared reliance is read, never `related:` or links in prose.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from doc_scripts.doc_frontmatter import ROOT, Lineage, Revision, load_lineages

# What the target lineage must hold, for a reliant revision in each state that claims something.
REQUIRED_TARGET_STATES = {
    "approved": ("accepted",),
    "accepted": ("accepted",),
}

# An entry is its revision and its target lineage; the reason is not part of it, so correcting a reason does not make an entry new.
RelianceKey = tuple[str, str, str]  # (the reliant lineage's id, its revision label, the target's id)


@dataclass(frozen=True)
class UnmetReliance:
    reliant: Revision
    root: Path
    target: str
    target_state: str  # the state of the target's current revision
    reason: str

    @property
    def key(self) -> RelianceKey:
        return (self.reliant.fm["id"], self.reliant.label, self.target)

    def message(self) -> str:
        rel = self.reliant.path.relative_to(self.root)
        return f"{rel} ({self.reliant.status}) relies on {self.target}, which is {self.target_state}: {self.reason}"


def unmet_reliances(root: Path = ROOT) -> list[UnmetReliance]:
    lineages = load_lineages(root)
    by_id: dict[str, Lineage] = {lineage.id: lineage for lineage in lineages}
    unmet = []
    for lineage in lineages:
        for rev in lineage.revisions:
            required = REQUIRED_TARGET_STATES.get(rev.status)
            if required is None:
                continue
            for reliance in rev.fm.get("relies_on", []):
                target = by_id.get(reliance["adr"])
                if target is None or any(r.status in required for r in target.revisions):
                    continue  # an unknown id is reported by lineage_errors
                unmet.append(UnmetReliance(rev, root, target.id, target.current().status, reliance["reason"]))
    return unmet


def reliance_warnings(root: Path = ROOT) -> list[str]:
    return [u.message() for u in unmet_reliances(root)]


def standing_reliances(revisions: list[dict]) -> set[RelianceKey]:
    """The entries of the frontmatter of every revision that was `approved` or `accepted` on the base."""
    return {
        (fm["id"], str(fm["revision"]), entry["adr"])
        for fm in revisions
        if fm.get("status") in REQUIRED_TARGET_STATES
        for entry in fm.get("relies_on") or []
        if isinstance(entry, dict) and "adr" in entry
    }


def added_reliances(root: Path, standing: set[RelianceKey]) -> list[UnmetReliance]:
    """The entries a change adds whose target has no `accepted` revision: every entry of an `approved` or `accepted` revision
    that was not already in one on the base, so a revision that becomes `approved` has all of its entries judged."""
    return [u for u in unmet_reliances(root) if u.key not in standing]
