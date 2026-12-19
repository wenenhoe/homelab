"""Cross-document rules for decision lineages and project docs: the
invariants that hold between files rather than inside one. Pure
functions returning error strings, shared by check_doc_drift.py.
Field-level validation lives in doc_frontmatter.py.
"""

from __future__ import annotations

import re
from pathlib import Path

from doc_scripts.doc_frontmatter import REVISION_REF_RE, ROOT, Lineage, Revision, docs_in, load_lineages, read_frontmatter, ref_label
from doc_scripts.doc_frozen import FROZEN_SECTIONS, condense_superseded, surplus_sections
from doc_scripts.doc_log import log_errors, parse_log
from doc_scripts.doc_scope import STAGE_KINDS, stages

# A project's status fixes which state its linked decision revision must
# be in. The gate is what stops production work when a revision drops
# back to working. `done` is the one row that also depends on other
# projects: see SHARED_DONE_STATUS.
PROJECT_DECISION_GATE = {
    "not-started": {"working", "approved"},
    "de-risking": {"working"},
    "building": {"approved"},
    "done": {"accepted"},
}

# A revision several projects name stays approved until the last one
# closes, so a `done` project may name an approved revision while
# another project not at `done` still names it (ADR 0037 revision 2).
SHARED_DONE_STATUS = "approved"
_DONE_NEEDED = f"accepted, or {SHARED_DONE_STATUS} while another project not at done names it"

# A light revision is a short record: it has none of these sections and stays under this many words
# of body, so a decision that needs more is a full one (ADR 0037 revision 4).
LIGHT_MAX_WORDS = 500
LIGHT_FORBIDDEN_SECTIONS = ("Invariants", "Non-goals", "Validation")

_ASSUMPTIONS_RE = re.compile(r"^## Assumptions\n\n(.*?)(?=\n## |\Z)", re.DOTALL | re.MULTILINE)
_BULLET_RE = re.compile(r"^- ", re.MULTILINE)


def has_open_assumptions(text: str) -> bool:
    """Every entry under `## Assumptions` is open; a resolved one is
    folded into Context and the heading is dropped once none remain.
    Presence of a bullet is the whole test.
    """
    m = _ASSUMPTIONS_RE.search(text)
    return bool(m and _BULLET_RE.search(m.group(1)))


def _supersession_errors(lineage: Lineage, rev: Revision, root: Path) -> list[str]:
    rel = rev.path.relative_to(root)
    fm = rev.fm
    errors = []
    if rev.status == "superseded":
        successor = lineage.get(fm["superseded_by"])
        if successor is None or successor.number <= rev.number:
            errors.append(f"{rel}: superseded_by {fm['superseded_by']} isn't a later revision in this lineage")
        elif successor.status not in ("accepted", "superseded"):
            errors.append(
                f"{rel}: superseded by revision {successor.label}, which is {successor.status} — a revision is only superseded once its successor is accepted"
            )
        elif ref_label(successor.fm.get("supersedes")) != rev.label:
            errors.append(f"{rel}: revision {successor.label} must declare 'supersedes: {rev.label}'")
    if "supersedes" in fm:
        target = lineage.get(fm["supersedes"])
        if target is None or target.number >= rev.number:
            errors.append(f"{rel}: supersedes {fm['supersedes']}, which isn't an earlier revision in this lineage")
        elif rev.status in ("accepted", "superseded") and (target.status != "superseded" or ref_label(target.fm.get("superseded_by")) != rev.label):
            errors.append(
                f"{rel}: is {rev.status} and supersedes revision {target.label}, so that revision must be status: superseded with 'superseded_by: {rev.label}'"
            )
    return errors


def _generation_errors(lineage: Lineage, root: Path) -> list[str]:
    """Generations run 000..NNN with no gaps. A single-file record has its file and at most a pending copy, one generation on."""
    rel = lineage.dir.relative_to(root)
    if lineage.flat:
        if len(lineage.revisions) == 2 and lineage.revisions[1].number != lineage.revisions[0].number + 1:
            current, copy = lineage.revisions
            return [f"{rel}: the pending copy is revision {copy.number}; it must be revision {current.number + 1}, one on from the file"]
        return []
    generations = sorted({r.number for r in lineage.revisions})
    if generations != list(range(len(generations))):
        return [f"{rel}: revision numbers must run 000..NNN with no gaps, found {generations}"]
    return []


def _approval_errors(lineage: Lineage, root: Path) -> list[str]:
    """At most one revision of a lineage is `approved`: approval authorizes one design to be built, never two.
    A later revision waits as `working` beside an approved one, and is approved once the earlier is `accepted`."""
    approved = [r for r in lineage.revisions if r.status == "approved"]
    if len({r.number for r in approved}) < 2:
        return []
    labels = ", ".join(r.label for r in approved)
    return [
        f"{lineage.dir.relative_to(root)}: revisions {labels} are all approved; keep the later one working until the earlier is accepted, "
        "or fold it into the earlier and delete it"
    ]


def duplicate_lineage_errors(lineages: list[Lineage], root: Path = ROOT) -> list[str]:
    """One error for each lineage directory whose number an earlier one already holds."""
    errors: list[str] = []
    by_id: dict[str, Lineage] = {}
    for lineage in lineages:
        if lineage.id in by_id:
            errors.append(f"{lineage.dir.relative_to(root)}: {lineage.id} is also used by {by_id[lineage.id].dir.name}")
        by_id[lineage.id] = lineage
    return errors


# A light record is `working`, `accepted` or `retired`; a full one may also be `approved` or `abandoned` (ADR 0037 revision 9).
LIGHT_STATUSES = {"working", "accepted", "retired"}


def _flat_errors(lineage: Lineage, root: Path) -> list[str]:
    """The rules of a single-file record: its log, its states by weight, and that its pending copy carries the same history."""
    if not lineage.flat:
        return []
    errors: list[str] = []
    logs = []
    for rev in lineage.revisions:
        rel = rev.path.relative_to(root)
        body = rev.path.read_text(encoding="utf-8").split("\n---\n", 1)[-1]
        pending = rev is not lineage.revisions[0]
        errors.extend(f"{rel}: {message}" for message in log_errors(body, rev.number, rev.status, pending))
        if rev.weight == "light" and rev.status not in LIGHT_STATUSES:
            errors.append(f"{rel}: weight: light is working, accepted or retired, not {rev.status}")
        logs.append(parse_log(body)[0])
    if len(logs) == 2:
        accepted_rows, pending_rows = logs
        if pending_rows[1:] != accepted_rows:
            errors.append(
                f"{lineage.revisions[1].path.relative_to(root)}: the log rows below its own revision differ from those of "
                f"{lineage.dir.name}; an editorial fix to the file is made in the copy too"
            )
    return errors


def lineage_errors(root: Path = ROOT) -> list[str]:
    lineages = load_lineages(root)
    errors = duplicate_lineage_errors(lineages, root)
    by_id = {lineage.id: lineage for lineage in lineages}

    former_owner: dict[str, str] = {}
    short_owner: dict[str, str] = {}
    for lineage in lineages:
        rel = lineage.dir.relative_to(root)
        errors.extend(_generation_errors(lineage, root))
        errors.extend(_approval_errors(lineage, root))
        short = lineage.revisions[0].fm["short"]
        if short_owner.setdefault(short.casefold(), lineage.id) != lineage.id:
            errors.append(f"{rel}: short name '{short}' is already used by {short_owner[short.casefold()]}")
        accepted = [r.label for r in lineage.revisions if r.status == "accepted"]
        if len(accepted) > 1:
            errors.append(f"{rel}: revisions {accepted} are all accepted — only one may be; supersede the older one")
        for field in ("title", "short", "topic"):
            values = {r.fm[field] for r in lineage.revisions}
            if len(values) > 1:
                errors.append(f"{rel}: '{field}' differs across revisions ({sorted(values)}) — it names the problem, so it stays the same")
        errors.extend(_flat_errors(lineage, root))
        for rev in lineage.revisions:
            if not lineage.flat:
                errors.extend(_supersession_errors(lineage, rev, root))
            rev_rel = rev.path.relative_to(root)
            for reliance in rev.fm.get("relies_on", []):
                if reliance["adr"] not in by_id:
                    errors.append(f"{rev_rel}: relies_on {reliance['adr']}, which isn't a lineage")
            for former in rev.fm.get("former_ids", []):
                if former in by_id:
                    errors.append(f"{rev_rel}: former_ids lists {former}, which is still a live lineage")
                elif former_owner.setdefault(former, lineage.id) != lineage.id:
                    errors.append(f"{rev_rel}: {former} is already claimed as a former id by {former_owner[former]}")
    return errors


_H1_RE = re.compile(r"^# (.+)$", re.MULTILINE)
_STATUS_LINE_RE = re.compile(r"^\*\*Status:\*\*", re.MULTILINE)


def heading_errors(root: Path = ROOT) -> list[str]:
    """Revision 0 of a directory lineage, and every single-file record, opens with `# NNNN. <title>`, the lineage's
    number and frontmatter title. A later revision of a directory lineage names its own
    solution in its H1, so only revision 0 is checked. No revision repeats its
    state as a `**Status:**` body line: the frontmatter `status` is the one record.
    """
    errors = []
    for lineage in load_lineages(root):
        for rev in lineage.revisions:
            rel = rev.path.relative_to(root)
            body = rev.path.read_text(encoding="utf-8").split("\n---\n", 1)[-1]
            if rev.number == 0 or lineage.flat:
                h1 = _H1_RE.search(body)
                expected = f"{lineage.number}. {rev.fm['title']}"
                if not h1 or h1.group(1) != expected:
                    errors.append(f"{rel}: the first heading must be '# {expected}', got {h1.group(0) if h1 else 'none'}")
            if _STATUS_LINE_RE.search(body):
                errors.append(f"{rel}: has a '**Status:**' body line; the frontmatter status is the only record")
    return errors


def open_assumption_errors(root: Path = ROOT) -> list[str]:
    errors = []
    for lineage in load_lineages(root):
        for rev in lineage.revisions:
            if rev.status in ("approved", "accepted") and has_open_assumptions(rev.path.read_text(encoding="utf-8")):
                errors.append(
                    f"{rev.path.relative_to(root)}: status: {rev.status} but still has an open Assumptions entry — "
                    "resolve every entry (fold into Context or revise the Decision) before approving"
                )
    return errors


def weight_errors(root: Path = ROOT) -> list[str]:
    errors = []
    for lineage in load_lineages(root):
        for rev in lineage.revisions:
            if rev.weight != "light":
                continue
            rel = rev.path.relative_to(root)
            body = rev.path.read_text(encoding="utf-8").split("\n---\n", 1)[-1]
            for heading in LIGHT_FORBIDDEN_SECTIONS:
                if re.search(rf"^## {re.escape(heading)}\s*$", body, re.MULTILINE):
                    errors.append(f"{rel}: weight: light has a '## {heading}' section — a decision that needs one is a full revision")
            words = len(body.split("## Revision log")[0].split())  # the log is the file's record of its history, not its content
            if words > LIGHT_MAX_WORDS:
                errors.append(
                    f"{rel}: weight: light runs to {words} words, over the {LIGHT_MAX_WORDS} a light revision may hold — make it a full revision or cut it"
                )
    return errors


def superseded_structure_errors(root: Path = ROOT) -> list[str]:
    """A superseded revision keeps only the frozen sections. Its successor carries what is current,
    so anything else in it is a second copy that drifts."""
    errors = []
    for lineage in load_lineages(root):
        for rev in lineage.revisions:
            if rev.status != "superseded":
                continue
            surplus = surplus_sections(rev.path.read_text(encoding="utf-8").split("\n---\n", 1)[-1])
            if surplus:
                errors.append(
                    f"{rev.path.relative_to(root)}: superseded, but keeps {', '.join(f'## {name}' for name in surplus)} — "
                    f"a superseded revision keeps only {', '.join(FROZEN_SECTIONS)}; "
                    "cut the rest, or run `uv run python -m doc_scripts.check_doc_drift --fix` from tools/"
                )
    return errors


def condense_superseded_revisions(root: Path = ROOT) -> list[Path]:
    """Rewrites every superseded revision that keeps more than the frozen sections; returns the files changed."""
    changed = []
    for lineage in load_lineages(root):
        for rev in lineage.revisions:
            if rev.status != "superseded":
                continue
            text = rev.path.read_text(encoding="utf-8")
            if surplus_sections(text.split("\n---\n", 1)[-1]):
                rev.path.write_text(condense_superseded(text), encoding="utf-8")
                changed.append(rev.path)
    return changed


def _cycle_errors(graph: dict[str, list[str]]) -> list[str]:
    errors = []
    state: dict[str, int] = {}  # 1 = on the current path, 2 = done

    def visit(node: str, path: list[str]) -> None:
        state[node] = 1
        for nxt in graph[node]:
            if state.get(nxt) == 1:
                errors.append("depends_on cycle: " + " -> ".join([*path[path.index(nxt) :], nxt]))
            elif nxt not in state:
                visit(nxt, [*path, nxt])
        state[node] = 2

    for node in graph:
        if node not in state:
            visit(node, [node])
    return errors


def stage_table_errors(rel: Path, status: str, stages: list[str]) -> list[str]:
    """A project's status against its stage table. A doc with no stage rows is not judged: the
    status is the author's statement of intent, and this only catches it drifting from the table."""
    started = [s for s in stages if s != "Not started"]
    if not stages:
        return []
    if status == "not-started" and started:
        return [f"{rel}: status: not-started, but a stage is {started[0]} — move the status on, or the stage back to Not started"]
    if status == "building" and not started:
        return [f"{rel}: status: building, but no stage has started — start one, or set the status back to not-started"]
    if status == "de-risking" and started:
        return [
            f"{rel}: status: de-risking, but a stage is {started[0]} — nothing builds while a decision has open assumptions; move the stage back to Not started"
        ]
    return []


def stage_kind_errors(rel: Path, rows: list[tuple[str, str]]) -> list[str]:
    """A stage that is not a build change: a spike, an assumption, a decision, an acceptance, a
    docs-only change or an operational run (ADR 0037 revision 5). A finished one is history and stays."""
    return [
        f"{rel}: stage '{title}' is {kind} ({status}) — {advice}"
        for title, status in rows
        if status != "Done"
        for kind, pattern, advice in STAGE_KINDS
        if pattern.match(title)
    ]


def plan_errors(rel: Path, fm: dict, revision_status: str) -> list[str]:
    """A project on a `working` decision is a draft plan: it is for sizing and the roadmap, and
    is not a commitment (ADR 0037 revision 5). `plan` is `draft` or `confirmed`; absent counts as confirmed."""
    if revision_status == "working" and fm.get("plan") != "draft":
        return [f"{rel}: decision {fm['decision']} is working, so the plan is a draft — set plan: draft"]
    return []


def project_errors(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    projects: dict[str, tuple[Path, dict]] = {}
    for path in docs_in(root / "docs" / "projects"):
        fm = read_frontmatter(path)
        if fm["id"] in projects:
            errors.append(f"{path.relative_to(root)}: id {fm['id']} is also used by {projects[fm['id']][0].name}")
        projects[fm["id"]] = (path, fm)

    by_id = {lineage.id: lineage for lineage in load_lineages(root)}

    def resolve(ref: str) -> Revision | None:
        """The revision a pin names: the lineage's file, its pending copy, or a generation of a directory lineage."""
        m = REVISION_REF_RE.match(ref)
        lineage = by_id.get(m.group(1))
        return lineage.pin(m.group(2)) if lineage else None

    def pin_key(ref: str) -> tuple[str, str]:
        m = REVISION_REF_RE.match(ref)
        rev = resolve(ref)
        return (m.group(1), rev.label if rev else m.group(2) or "")

    # `decision:` only; `also_implements:` gates nothing, so it never counts as naming.
    unfinished_namers: dict[tuple[str, str], set[str]] = {}
    for pid, (_, fm) in projects.items():
        if "decision" in fm and fm["status"] != "done":
            unfinished_namers.setdefault(pin_key(fm["decision"]), set()).add(pid)
    graph: dict[str, list[str]] = {}
    for pid, (path, fm) in projects.items():
        rel = path.relative_to(root)
        rows = stages(path.read_text(encoding="utf-8"))
        errors.extend(stage_table_errors(rel, fm["status"], [status for _, status in rows]))
        errors.extend(stage_kind_errors(rel, rows))
        graph[pid] = []
        for dep in fm.get("depends_on", []):
            target = dep["project"]
            if target == pid:
                errors.append(f"{rel}: depends_on itself")
            elif target not in projects:
                errors.append(
                    f"{rel}: depends_on {target}, which isn't a project doc — a finished project is deleted, so drop the dependency in the same change"
                )
            else:
                graph[pid].append(target)
        for ref in fm.get("also_implements", []):
            rev = resolve(ref)
            if rev is None:
                errors.append(f"{rel}: also_implements {ref} doesn't resolve to a lineage revision")
        if "decision" not in fm:
            continue
        key = pin_key(fm["decision"])
        rev = resolve(fm["decision"])
        allowed = PROJECT_DECISION_GATE[fm["status"]]
        shared = fm["status"] == "done" and bool(unfinished_namers.get(key))
        if shared:
            allowed = allowed | {SHARED_DONE_STATUS}
        if rev is None:
            errors.append(f"{rel}: decision {fm['decision']} doesn't resolve to a lineage revision")
            continue
        errors.extend(plan_errors(rel, fm, rev.status))
        if rev.status not in allowed:
            needed = _DONE_NEEDED if fm["status"] == "done" else " or ".join(sorted(allowed))
            errors.append(f"{rel}: status: {fm['status']} needs decision {fm['decision']} to be {needed}, but it is {rev.status}")
    errors.extend(_cycle_errors(graph))
    return errors
