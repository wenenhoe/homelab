"""The grouping rule for project docs: a project says where it belongs, as
`super_project: <name>` or `standalone: <reason>`, never neither and never both, and it is not
`standalone:` while a coupling signal ties it to another project (ADR 0037 revision 10). Pure
functions, run by check_doc_drift.py over every project doc. Field validation lives in doc_frontmatter.py.

The signals are those a project doc already carries: a `depends_on` entry between the added project and
another, in either direction, and the same `decision:` or `also_implements:` lineage as another project.
A topic shared with other projects is not one. The rule holds for the tree as it stands, so an edit that
removes a field, or that couples a standalone project, fails as a new doc would.
"""

from __future__ import annotations

from pathlib import Path

from doc_scripts.doc_frontmatter import REVISION_REF_RE, ROOT, docs_in, read_frontmatter

INITIATIVES = "docs/projects/README.md#initiatives"


def _lineages(fm: dict) -> set[str]:
    """The decision lineages a project names in `decision:` and `also_implements:`, whichever revision."""
    refs = [fm["decision"]] if "decision" in fm else []
    return {match.group(1) for ref in [*refs, *fm.get("also_implements", [])] if (match := REVISION_REF_RE.match(ref))}


def coupling(fm: dict, others: dict[str, dict]) -> tuple[str, dict, str] | None:
    """The first project, by file, that the project with frontmatter `fm` is coupled with, as `(its file, its
    frontmatter, the signal)`, or None. `others` maps the file of every other project to its frontmatter."""
    waits = {entry["project"] for entry in fm.get("depends_on", [])}
    for other_path, other in sorted(others.items()):
        if other["id"] in waits:
            return other_path, other, f"a `depends_on` entry on `{other['id']}`"
        if any(entry["project"] == fm["id"] for entry in other.get("depends_on", [])):
            return other_path, other, f"`{other['id']}` waiting on it with `depends_on`"
        if shared := sorted(_lineages(fm) & _lineages(other)):
            return other_path, other, f"the decision lineage {shared[0]}, which both name"
    return None


def grouping_errors(root: Path = ROOT) -> list[str]:
    """Every project doc under `root`, judged for where it belongs."""
    projects = {doc.relative_to(root).as_posix(): read_frontmatter(doc) for doc in docs_in(root / "docs/projects")}
    errors = []
    for path, fm in projects.items():
        joined, alone = "super_project" in fm, "standalone" in fm
        if joined and alone:
            errors.append(f"{path}: declares both `super_project:` and `standalone:` — keep the one that is true")
        elif not joined and not alone:
            errors.append(
                f"{path}: declares neither `super_project:` nor `standalone:` — name the initiative it belongs to "
                f"(one of those listed in {INITIATIVES}), or say why it stands alone with `standalone: <reason>`"
            )
        elif alone:
            found = coupling(fm, {other_path: other for other_path, other in projects.items() if other_path != path})
            if found is not None:
                other_path, other, signal = found
                way_in = (
                    f"join its initiative with `super_project: {other['super_project']}`"
                    if "super_project" in other
                    else f"give both a `super_project:` in this change and add the initiative to the list in {INITIATIVES} with what it delivers"
                )
                errors.append(f"{path}: `standalone:`, but it is coupled with {other_path} by {signal} — {way_in}")
    return errors
