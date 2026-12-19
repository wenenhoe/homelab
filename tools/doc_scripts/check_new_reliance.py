#!/usr/bin/env python3
"""Fails a change that adds a reliance on a decision with no `accepted` revision — see
doc_reliance.py for the rule and ADR 0080 revision 1 for why.

An `approved` or `accepted` revision with a `relies_on:` entry needs the target lineage
to have an `accepted` revision. An entry is identified by its revision and its target;
its reason is not part of that. An entry is new unless the same entry was already in a
revision that was `approved` or `accepted` on the base, so a revision that becomes
`approved` in the change has all its entries judged. Entries that already stand are
left to `check_doc_drift.py`, which prints them as warnings.

Two modes, both reading the docs as they stand once the change is applied:

  --staged          the commit being made: the index against HEAD (pre-commit).
  --base REF        a pull request: the diff from the merge-base of REF and --head
  [--head REF]      (default HEAD) to --head. The merge-base, not REF itself, so a
                    branch that is behind doesn't see main's newer docs as its own.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from doc_scripts.check_project_close import export_docs
from doc_scripts.doc_frontmatter import FLAT_PATH_RE, LINEAGE_DIR_RE, REVISION_PATH_RE, ROOT
from doc_scripts.doc_git import base_frontmatter_loader, git
from doc_scripts.doc_reliance import RelianceKey, added_reliances, standing_reliances


def base_standing(root: Path, base: str) -> set[RelianceKey]:
    """The entries of the revisions that were `approved` or `accepted` on `base`."""
    load = base_frontmatter_loader(root, base)
    paths = [
        path
        for path in git(root, "ls-tree", "-r", "--name-only", base, "docs/decisions/").splitlines()
        if (REVISION_PATH_RE.search(path) and LINEAGE_DIR_RE.match(path.split("/")[2])) or (FLAT_PATH_RE.search(path) and path.count("/") == 2)
    ]
    return standing_reliances([fm for fm in (load(path) for path in paths) if fm])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true")
    mode.add_argument("--base", metavar="REF")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--root", type=Path, default=ROOT, help="repository root (tests point this at a temp repo)")
    args = ap.parse_args(argv)

    if args.staged:
        base, result = "HEAD", git(args.root, "write-tree").strip()
        diff = ["diff", "--cached", "--name-only", "--no-renames", "-z"]
    else:
        base, result = git(args.root, "merge-base", args.base, args.head).strip(), args.head
        diff = ["diff", "--name-only", "--no-renames", "-z", base, args.head]
    if not any(REVISION_PATH_RE.search(name) or FLAT_PATH_RE.search(name) for name in git(args.root, *diff).split("\0")):
        print("No decision revision added or changed; no reliance to check.")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        export_docs(args.root, result, Path(tmp))
        try:
            added = added_reliances(Path(tmp), base_standing(args.root, base))
        except SystemExit as exc:  # a doc in the result that doesn't parse: the drift check names it properly
            print(f"::error::the docs after this change don't parse, so the reliances can't be judged: {str(exc).replace(f'{tmp}/', '')}")
            return 1
        messages = [u.message() for u in added]
    if messages:
        for m in messages:
            print(f"::error::{m} (a reliance added to an approved or accepted revision needs an accepted target)")
        print(f"\n{len(messages)} new reliance(s) on a decision that is not accepted.", file=sys.stderr)
        return 1
    print("Every reliance this change adds is on a decision with an accepted revision.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
