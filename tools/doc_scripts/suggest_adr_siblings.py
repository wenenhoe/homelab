#!/usr/bin/env python3
"""Lists the same-topic lineages that a draft decision may duplicate, for the check before opening a
lineage (docs/decisions/README.md, item 4; ADR 0037 revision 8). Advisory: it prints candidates and
changes nothing, runs in no hook and no CI job, and whether a candidate is a sibling is the author's call.

  python3 -m doc_scripts.suggest_adr_siblings DRAFT [--top N]

DRAFT is a draft revision 0, in the tree or not. The lineages of its `topic:` are ranked by how many distinct
words their `short`, `summary` and Problem share with the draft's, a lineage the draft already links
and the draft's own lineage are left out, and the top few are printed with their summaries. A lineage
that shares no word is not listed, and neither is one whose current revision is abandoned or retired.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from doc_scripts.doc_citations import linked_lineages
from doc_scripts.doc_frontmatter import ROOT, Lineage, load_lineages
from doc_scripts.doc_frozen import split

TOP = 5
LISTED_STATUSES = {"working", "approved", "accepted"}

# Words every decision uses, which say nothing about which problem it is.
STOP_WORDS = frozenset(
    [
        "about",
        "after",
        "also",
        "because",
        "before",
        "between",
        "both",
        "does",
        "each",
        "from",
        "have",
        "into",
        "more",
        "most",
        "only",
        "other",
        "over",
        "same",
        "some",
        "such",
        "than",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "under",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "will",
        "with",
        "without",
        "would",
        "your",
        "must",
        "should",
        "could",
        "being",
        "been",
        "are",
        "the",
        "and",
        "for",
        "not",
        "but",
        "how",
        "its",
        "one",
        "two",
    ]
)
_WORD_RE = re.compile(r"[a-z][a-z0-9-]{2,}")


def section(body: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}[ \t]*\n(.*?)(?=^## |\Z)", body, re.DOTALL | re.MULTILINE)
    return m.group(1) if m else ""


def words(front: dict, body: str) -> set[str]:
    """The distinct words of a record's `short`, `summary` and Problem, lowercased, a plural folded onto its singular, with the stop words out."""
    text = " ".join([str(front.get("short", "")), str(front.get("summary", "")), section(body, "Problem")]).lower()
    found = {word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word for word in _WORD_RE.findall(text)}
    return found - STOP_WORDS


def siblings(draft: Path, lineages: list[Lineage], root: Path = ROOT, top: int = TOP) -> list[tuple[Lineage, list[str]]]:
    """The `top` lineages of the draft's topic that share the most words with it, with the words, best first and by number among equals."""
    front, body = split(draft.read_text(encoding="utf-8"))
    own = words(front, body)
    cited = linked_lineages(draft, body, {rev.path.resolve(): lineage.id for lineage in lineages for rev in lineage.revisions}, root)
    ranked = []
    for lineage in lineages:
        current = lineage.current()
        if lineage.id in (front.get("id"), *cited) or current.fm.get("topic") != front.get("topic") or current.status not in LISTED_STATUSES:
            continue
        shared = sorted(own & words(current.fm, split(current.path.read_text(encoding="utf-8"))[1]))
        if shared:
            ranked.append((lineage, shared))
    return sorted(ranked, key=lambda item: (-len(item[1]), item[0].number))[:top]


def render(draft: Path, lineages: list[Lineage], root: Path = ROOT, top: int = TOP) -> str:
    front, _ = split(draft.read_text(encoding="utf-8"))
    found = siblings(draft, lineages, root, top)
    out = [f"# Lineages of the topic {front.get('topic')} that share words with the draft", ""]
    for lineage, shared in found:
        current = lineage.current()
        out += [f"- {lineage.id} ({current.fm['short']}), {current.status}: {current.fm['summary']}", f"  shares: {', '.join(shared)}"]
    out += ["- none"] if not found else []
    out += ["", "Name the nearest one the record cites or would cite, and say why the new case is not its problem."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("draft", type=Path, help="the draft revision 0")
    ap.add_argument("--top", type=int, default=TOP, help=f"how many lineages to list (default {TOP})")
    ap.add_argument("--root", type=Path, default=ROOT, help="repository root (tests point this at a temp repo)")
    args = ap.parse_args(argv)
    if not args.draft.is_file():
        ap.error(f"{args.draft} is not a file")
    if args.top < 1:
        ap.error("--top must be at least 1")
    if not split(args.draft.read_text(encoding="utf-8"))[0].get("topic"):
        ap.error(f"{args.draft} has no `topic:` in its frontmatter")
    print(render(args.draft, load_lineages(args.root), args.root, args.top), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
