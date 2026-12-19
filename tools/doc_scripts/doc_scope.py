"""Path scope for project work: a change that works a project doc must stay
inside the `allowed_paths` that doc declares. Pure functions, shared by
check_project_scope.py. Field validation lives in doc_frontmatter.py.

A change is tied to a project by working its doc, which the projects README
already requires of any PR that works a stage: changing its frontmatter or its
execution-plan table, or deleting it. An edit to the doc's prose or links, such
as a wording or link sweep across every doc, doesn't tie the change to the
project. A change that works no project doc isn't project work and isn't checked.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path

from doc_scripts.doc_frontmatter import FLAT_NAME_RE, REVISION_REF_RE, ROOT

PROJECT_DOC_RE = re.compile(r"docs/projects/(?!(?:README|TEMPLATE)\.md$)[^/]+\.md")
# Bookkeeping the workflow itself produces for any project change: every project doc
# (the projects README is a project doc's sibling) and the topics index.
IMPLICIT_PATTERNS = ("docs/projects/*.md", "docs/topics/README.md")

NIST_PAGE = "docs/topics/security/policy/nist-800-53-alignment.md"


FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
STAGE_STATUSES = ("Not started", "In progress", "Done")
EXECUTION_PLAN_RE = re.compile(r"^## Execution plan[ \t]*\n(.*?)(?=^## |\Z)", re.DOTALL | re.MULTILINE)


def stages(text: str) -> list[tuple[str, str]]:
    """The (stage, status) cells of each row of a project doc's Execution plan table, in order."""
    plan = EXECUTION_PLAN_RE.search(text)
    rows = []
    for line in plan.group(1).splitlines() if plan else ():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 3 and cells[2] in STAGE_STATUSES:
            rows.append((cells[1], cells[2]))
    return rows


def stage_statuses(text: str) -> list[str]:
    """The status cell of each row of a project doc's Execution plan table, in order."""
    return [status for _, status in stages(text)]


# What a stage is not (ADR 0037 revision 5): a stage is a change that merges together with its docs.
# Each kind is matched at the start of the stage's title; the advice says where the work goes.
STAGE_KINDS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("a spike", re.compile(r"Spikes?\b", re.IGNORECASE), "assumptions are settled in the decision, not in a stage"),
    (
        "an assumption stage",
        re.compile(r"(?:De-?risk\w*|(?:Resolve|Settle|Clear|Verify|Confirm)\b[^|]*\b(?:assumptions?|decision))", re.IGNORECASE),
        "assumptions are settled in the decision, not in a stage",
    ),
    (
        "a decision stage",
        re.compile(r"(?:(?:Write|Draft|Decide|Approve|Choose)\b[^|]*\b(?:decision|ADR|record)|Decide\b)", re.IGNORECASE),
        "a decision is written under the decision, and a question with no decision is an exploration",
    ),
    ("an acceptance stage", re.compile(r"Accept(?:ance|ing)?\b", re.IGNORECASE), "accepting a decision is the closing checklist"),
    ("a docs-only stage", re.compile(r"(?:Docs?|Documentation|Document)\b", re.IGNORECASE), "docs travel with the change they describe"),
    (
        "an operational run",
        re.compile(r"(?:Roll(?:ing)?[ -]?out|Rollout|Drill|Rebuild drill|Production migration|Convert the live)\b", re.IGNORECASE),
        "an operational run is an acceptance criterion",
    ),
)


def project_state(text: str | None) -> tuple[str, tuple[str, ...]] | None:
    """What working a stage changes in a project doc: its frontmatter and the number and status
    of each row of its Execution plan table, not the wording of a stage or its exit condition.
    None when the doc doesn't exist."""
    if text is None:
        return None
    front = FRONTMATTER_RE.match(text)
    plan = EXECUTION_PLAN_RE.search(text)
    rows = []
    for line in plan.group(1).splitlines() if plan else ():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 3:
            rows.append(f"{cells[0]}|{cells[2]}")
    return (front.group(1) if front else "", tuple(rows))


def is_worked(base_text: str | None, head_text: str | None) -> bool:
    """Whether the change works this project doc, as opposed to editing its prose in passing.
    A deletion always counts: it closes the project."""
    return head_text is None or project_state(base_text) != project_state(head_text)


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """`**` crosses directories; `*` and `?` stay inside one path segment."""
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches(pattern: str, path: str) -> bool:
    return glob_to_regex(pattern).match(path) is not None


def revision_path(ref: object, root: Path) -> str | None:
    """Repo-relative path of the revision a pin like `ADR-0004` or `ADR-0004/next` names, if it exists."""
    m = REVISION_REF_RE.match(ref) if isinstance(ref, str) else None
    if not m:
        return None
    decisions = root / "docs" / "decisions"
    number = m.group(1)[4:]
    if m.group(2) is None:
        found = sorted(p for p in decisions.glob(f"{number}-*.md") if not p.name.endswith(".next.md"))
    else:
        found = sorted(decisions.glob(f"{number}-*.next.md"))
    return found[0].relative_to(root).as_posix() if found else None


def decision_revision_path(fm: dict, root: Path) -> str | None:
    """Repo-relative path of the revision a project's `decision:` names, if it exists."""
    return revision_path(fm.get("decision"), root)


def lifecycle_paths(fm: dict, root: Path = ROOT, changed: Sequence[str] = ()) -> dict[str, str]:
    """The decision revisions a project's close edits, which its `allowed_paths` never has to list: the
    one `decision:` names, each one in `also_implements:` (a stage sets it `accepted`), and the revision
    file a pending copy replaces (accepting the copy rewrites it). Maps each path to why it is exempt:
    `decision`, `also_implements` or `replaced`.

    Every one is fixed by the project doc as it stood on the base, so a change can't add one by editing it.
    A pending copy the change deletes (accepting it) no longer resolves in `root`, so a path in `changed` that is the
    file or the pending copy of a numbered record the project names counts too."""
    refs = [("decision", fm.get("decision")), *(("also_implements", ref) for ref in fm.get("also_implements") or [])]
    paths: dict[str, str] = {}
    for role, ref in refs:
        path = revision_path(ref, root)
        if path is None:
            m = REVISION_REF_RE.match(ref) if isinstance(ref, str) else None
            if m:
                for gone in changed:
                    name = Path(gone).name
                    if gone.startswith("docs/decisions/") and FLAT_NAME_RE.fullmatch(name) and name[:4] == m.group(1)[4:]:
                        pending = gone.endswith(".next.md")
                        if pending == (m.group(2) is not None):
                            paths.setdefault(gone, role)
                        elif m.group(2) is not None:
                            paths.setdefault(gone, "replaced")
            continue
        paths.setdefault(path, role)
        if path.endswith(".next.md"):
            # Accepting a pending copy replaces the file it sits beside.
            paths.setdefault(path.replace(".next.md", ".md"), "replaced")
    return paths


def scope_errors(
    changed: list[str],
    base_frontmatter: Callable[[str], dict | None],
    root: Path = ROOT,
    worked: Callable[[str], bool] = lambda path: True,
    base_text: Callable[[str], str | None] = lambda path: None,
    exempt: frozenset[str] = frozenset(),
) -> list[str]:
    """`changed` are repo-relative posix paths the change touches (a rename counts as
    both paths). `base_frontmatter(path)` returns a doc's frontmatter as it stood on the
    base of the change, or None if it didn't exist: a project doc's. Scope is read from the base so a
    change can't widen its own scope and then use it. `worked(path)` says whether the
    change works that project doc (see is_worked); a doc it merely touches in passing
    binds nothing. `exempt` holds the files that name a project doc the change deletes, which closing
    it edits whatever the scope says; `base_text(path)` gives a file as it stood on the base, to see
    whether the NIST alignment page links a file the change replaces, which edits it too."""
    changed = sorted(set(changed))
    scoped = []
    for path in changed:
        if PROJECT_DOC_RE.fullmatch(path) and worked(path):
            fm = base_frontmatter(path)
            if fm and fm.get("allowed_paths"):
                scoped.append((path, fm))
    if not scoped:
        return []
    allowed = [glob_to_regex(p) for _, fm in scoped for p in fm["allowed_paths"]] + [glob_to_regex(p) for p in IMPLICIT_PATTERNS]
    lifecycle = {path: why for _, fm in scoped for path, why in lifecycle_paths(fm, root, changed).items()}
    exact = {*lifecycle, *exempt}
    page = base_text(NIST_PAGE) or ""
    if any(Path(old).name in page for old, why in lifecycle.items() if why == "replaced"):
        exact.add(NIST_PAGE)
    owners = ", ".join(f"{fm['id']} ({path})" for path, fm in scoped)
    return [
        f"{f}: outside the allowed_paths of {owners} as they stand on the base branch — widen them in their own change first, or drop this file from the change"
        for f in changed
        if f not in exact and not any(r.match(f) for r in allowed)
    ]
