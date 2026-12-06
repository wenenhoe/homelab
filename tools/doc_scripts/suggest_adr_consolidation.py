#!/usr/bin/env python3
"""Lists accepted decision records that read like implementation detail, which may be worth condensing
(ADR 0037 revision 6). Advisory: it prints candidates and changes nothing, and what a hit means is the
maintainer's call.

Signal: an accepted Decision that names many files reads like a change record that belongs in a topic doc.

  --report   also print the quarterly report: whether too many projects are
             active, and where to find the approved revisions no project names.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from doc_scripts.doc_frontmatter import ROOT, Lineage, load_lineages
from doc_scripts.doc_frozen import split
from doc_scripts.generate_doc_indexes import active_project_warnings

# A Decision that names at least this many files is reported as implementation detail.
FILE_REFERENCE_LIMIT = 8

_FILE_RE = re.compile(r"`[\w./-]+\.(?:py|yml|yaml|sh|md|j2|hcl|tf|toml|json)`")


def section(body: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}[ \t]*\n(.*?)(?=^## |\Z)", body, re.DOTALL | re.MULTILINE)
    return m.group(1) if m else ""


def _body(rev) -> str:
    return split(rev.path.read_text(encoding="utf-8"))[1]


def implementation_detail(lineages: list[Lineage]) -> list[tuple[str, int]]:
    found = []
    for lineage in lineages:
        rev = lineage.current()
        if rev.status != "accepted":
            continue
        count = len(set(_FILE_RE.findall(section(_body(rev), "Decision"))))
        if count >= FILE_REFERENCE_LIMIT:
            found.append((lineage.id, count))
    return sorted(found, key=lambda item: -item[1])


def render(root: Path, report: bool) -> str:
    lineages = load_lineages(root)
    out = ["# Decision records worth a look", ""]
    out += ["## Reads like implementation detail (condense, or move to a topic doc)"]
    out += [f"- {lid}: its Decision names {n} files" for lid, n in implementation_detail(lineages)] or ["- none"]
    if report:
        out += ["", "# Quarterly report", "", "## Active projects"]
        out += [f"- {w.removeprefix('warning: ')}" for w in active_project_warnings(root)] or ["- within the limit"]
        out += ["", 'Approved revisions that no project names are listed in the planning view\'s "Decisions awaiting a project".']
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true", help="also print the quarterly report")
    ap.add_argument("--root", type=Path, default=ROOT, help="repository root (tests point this at a temp repo)")
    args = ap.parse_args(argv)
    print(render(args.root, args.report), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
