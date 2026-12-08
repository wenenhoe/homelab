"""Which decision lineages cite which, read from the links in the text of each lineage's current
revision (ADR 0037 revision 8). Pure functions, shared by generate_doc_indexes.py and the site.

A link counts when its target is a file in another lineage's directory, whichever revision of
it, so a link to a superseded revision cites the lineage. Frontmatter is not read: a lineage
cites what the body of its current revision links, so a link in a section a superseded
revision no longer keeps is not a citation, and neither is a link in a revision that is not
current. The link syntax and how a target resolves are the drift check's.
"""

from __future__ import annotations

import re
from pathlib import Path

from doc_scripts.doc_frontmatter import ROOT, Lineage
from doc_scripts.doc_frozen import split

_TARGET = r"[\w./-]+\.md"
# A markdown link to a .md file with no anchor, which the drift check requires to exist.
PLAIN_MD_LINK_RE = re.compile(rf"\]\(({_TARGET})\)")
# The same link with or without an anchor.
MD_LINK_RE = re.compile(rf"\]\(({_TARGET})(?:#[\w-]*)?\)")


def resolve_link(referencing: Path, rel: str, root: Path = ROOT) -> Path | None:
    """The file a markdown link names: a markdown file references another relative to itself (a bare
    filename within a folder, `../group/doc.md` across folders); anything else references docs by their
    docs/-prefixed path (relative to the repository root). Try both."""
    for base in (referencing.parent, root):
        candidate = (base / rel).resolve()
        if candidate.is_file():
            return candidate
    return None


def linked_lineages(path: Path, body: str, by_dir: dict[Path, str], root: Path = ROOT) -> set[str]:
    """The ids of the lineages the markdown links in `body`, a text at `path`, name. `by_dir` maps the resolved
    directory of each lineage to its id."""
    return {by_dir[target.parent] for rel in MD_LINK_RE.findall(body) if (target := resolve_link(path, rel, root)) and target.parent in by_dir}


def lineage_citations(lineages: list[Lineage], root: Path = ROOT) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """`(cites, cited_by)`: for each lineage id, the sorted ids of the lineages its current revision links and
    of the lineages whose current revision links it. Every lineage has an entry, empty when it has none. A
    lineage does not cite itself."""
    by_dir = {lineage.dir.resolve(): lineage.id for lineage in lineages}
    cites: dict[str, list[str]] = {lineage.id: [] for lineage in lineages}
    cited_by: dict[str, list[str]] = {lineage.id: [] for lineage in lineages}
    for lineage in lineages:
        path = lineage.current().path
        _, body = split(path.read_text(encoding="utf-8"))
        for other in sorted(linked_lineages(path, body, by_dir, root) - {lineage.id}):
            cites[lineage.id].append(other)
            cited_by[other].append(lineage.id)
    return cites, {lineage_id: sorted(citers) for lineage_id, citers in cited_by.items()}
