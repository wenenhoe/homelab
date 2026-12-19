#!/usr/bin/env python3
"""Writes the three generated doc views, which are not committed: a checkout
makes them (the `post-merge` and `post-checkout` hooks, `generate-doc-indexes`)
and the site publishes them. Each is its introduction, read from
`doc_scripts/view_intros/`, then the sections built from frontmatter that would
otherwise be hand-edited every time a project or decision lineage is added or
changes status:

- docs/project-planning.md: `## Roadmap`, `## Super Projects`, `## Projects`,
  `## Decisions awaiting a project`, and `## Open explorations` (always).
- docs/decision-index.md: `## By number`, `## By topic`, `## Open decisions`
  and `## History` (always).
- docs/topics/disaster-recovery/coverage.md: `## Apps` (always), the
  per-app coverage table.

Reads only YAML frontmatter, via doc_frontmatter.py (shared with
check_doc_drift.py), which is also the schema of record. Validating
every decision and project doc's type and status along the way is a
side effect: a bad combination fails here before it ships.

Run standalone, or via the pre-commit hook. Overwrites each view whole.
"""

from __future__ import annotations

import functools
import re
import sys
from pathlib import Path

from doc_scripts.doc_citations import lineage_citations
from doc_scripts.doc_coverage import COVERAGE_RELATIVE, coverage_block
from doc_scripts.doc_explorations import load_explorations
from doc_scripts.doc_frontmatter import (
    DECISION_INDEX,
    PLANNING_VIEW,
    ROOT,
    TOPICS,
    Lineage,
    Revision,
    docs_in,
    lineages_loaded_once,
    load_lineages,
    read_frontmatter,
)
from doc_scripts.doc_graph import duplicate_lineage_errors
from doc_scripts.doc_log import parse_log
from doc_scripts.doc_reliance import unmet_reliances
from doc_scripts.doc_retired import RETIRED_LIST
from doc_scripts.view_model import Block, Generated, Grid, GridCell, Groups, Note, Plan, PlanHold, PlanItem, Table

# Project status -> display text for the regenerated table.
STATUS_DISPLAY = {
    "not-started": "Not started",
    "de-risking": "De-risking",
    "building": "Building",
    "done": "Done",
}


def project_status_cells(
    fm: dict,
    waiting_on: list[str],
    decision_status: str | None = None,
    decision_link: str | None = None,
    rests_on: list[str] | None = None,
) -> tuple[str, str]:
    """The Status and Blocker cells. `decision_status` is the state of the revision the
    project's `decision:` names, or None when it has none or it doesn't
    resolve (check_doc_drift.py reports the latter). `decision_link` is that
    revision as a markdown link, or None when it doesn't resolve, in which
    case the bare reference is shown. `rests_on` are the targets of the decision revision's
    unmet reliances, each as `ADR-NNNN (state)`. The Blocker cell is `—` when nothing is in the
    way, which for a not-started project means it is ready."""
    blockers = []
    if fm.get("blocked"):
        blockers.append(f"blocked: {fm['blocked_reason']}")
    if waiting_on:
        blockers.append("waiting on " + ", ".join(waiting_on))
    elif _awaits_decision(fm, decision_status):
        blockers.append(f"waiting on {decision_link or fm['decision']}")
    if rests_on:
        blockers.append("rests on " + ", ".join(rests_on))
    return STATUS_DISPLAY[fm["status"]], "; ".join(blockers) or "—"


def _awaits_decision(fm: dict, decision_status: str | None) -> bool:
    """A not-started project that is not blocked and whose decision revision is
    not approved: a project that neither a blocker nor a predecessor explains
    is waiting on. Derived, never stored, so approving the revision changes the
    label with no edit to the project."""
    return fm["status"] == "not-started" and not fm.get("blocked") and "decision" in fm and decision_status != "approved"


def _pins(root: Path) -> dict[str, tuple[Lineage, Revision]]:
    """Every reference a project's `decision:` or `also_implements:` can use -> the lineage and revision it names:
    `ADR-NNNN` (the file as it stands), `ADR-NNNN/next` (its pending copy) and `ADR-NNNN/N` (a revision of a directory lineage)."""
    pins: dict[str, tuple[Lineage, Revision]] = {}
    for lineage in load_lineages(root):
        pins[lineage.id] = (lineage, lineage.current())
        pending = lineage.pending_successors() if lineage.flat else []
        if pending:
            pins[f"{lineage.id}/next"] = (lineage, pending[0])
        if not lineage.flat:
            pins.update({f"{lineage.id}/{rev.label}": (lineage, rev) for rev in lineage.revisions})
    return pins


def _revision_path(lineage: Lineage, rev: Revision) -> str:
    """A revision's path under docs/decisions/."""
    return rev.path.relative_to(lineage.dir.parent).as_posix()


def _decision_statuses(root: Path) -> dict[str, str]:
    """A project's `decision:` reference -> the status of the revision it names."""
    return {ref: rev.status for ref, (_, rev) in _pins(root).items()}


def _decision_shorts(root: Path) -> dict[str, str]:
    """A project's `decision:` reference -> the revision's short name."""
    return {ref: rev.fm["short"] for ref, (_, rev) in _pins(root).items()}


def _decision_paths(root: Path) -> dict[str, str]:
    """A project's `decision:` reference -> the revision's path under docs/decisions/."""
    return {ref: _revision_path(lineage, rev) for ref, (lineage, rev) in _pins(root).items()}


def _rests_on(root: Path) -> dict[str, list[str]]:
    """`ADR-NNNN/label` -> the unmet reliances of that revision, as `ADR-NNNN (working)`. Derived
    on each run and never stored, so settling the target changes the label with no edit."""
    rests_on: dict[str, list[str]] = {}
    pins = _pins(root)
    for unmet in unmet_reliances(root):
        for ref, (lineage, rev) in pins.items():
            if (lineage.id, rev.label) == (unmet.reliant.fm["id"], unmet.reliant.label):
                rests_on.setdefault(ref, []).append(f"{unmet.target} ({unmet.target_state})")
    return rests_on


def _load_projects(root: Path) -> dict[str, tuple[Path, dict]]:
    projects = {}
    for path in docs_in(root / "docs/projects"):
        fm = read_frontmatter(path)
        projects[fm["id"]] = (path, fm)
    return projects


def _waiting_on(fm: dict, projects: dict[str, tuple[Path, dict]], prefix: str = "") -> list[str]:
    """Predecessors that still exist as project docs. A finished project
    is deleted, so an existing one is by definition not finished. prefix
    is a path prefix for a caller rendering into a file outside
    docs/projects/ (docs/project-planning.md, not docs/projects/README.md).
    """
    return [f"[`{projects[d['project']][0].stem}`]({prefix}{projects[d['project']][0].name})" for d in fm.get("depends_on", []) if d["project"] in projects]


def _status_pair(
    fm: dict,
    projects: dict[str, tuple[Path, dict]],
    decisions: dict[str, str],
    decision_paths: dict[str, str],
    decision_shorts: dict[str, str],
    *,
    project_prefix: str,
    decision_prefix: str,
    rests_on: dict[str, list[str]] | None = None,
) -> tuple[str, str]:
    """The Status and Blocker cells for a view. The prefixes are the paths from the file the
    view renders into to docs/projects/ and to docs/decisions/."""
    ref = fm.get("decision")
    text = f"{ref} ({decision_shorts[ref]})" if ref in decision_shorts else ref
    link = f"[{text}]({decision_prefix}{decision_paths[ref]})" if ref in decision_paths else None
    return project_status_cells(fm, _waiting_on(fm, projects, project_prefix), decisions.get(ref), link, (rests_on or {}).get(ref))


def _unblocks(projects: dict[str, tuple[Path, dict]]) -> dict[str, int]:
    """How many existing projects wait on each one, directly or through a chain of
    `depends_on`. Read from the same entries as `_waiting_on`, so a finished
    project's deleted doc drops out with no edit. A cycle is check_doc_drift.py's to
    report; here each project is counted once and never as its own dependent."""
    successors: dict[str, list[str]] = {pid: [] for pid in projects}
    for pid, (_, fm) in projects.items():
        for dep in fm.get("depends_on", []):
            if dep["project"] in successors:
                successors[dep["project"]].append(pid)

    def downstream(start: str) -> set[str]:
        seen: set[str] = set()
        pending = [start]
        while pending:
            for nxt in successors[pending.pop()]:
                if nxt != start and nxt not in seen:
                    seen.add(nxt)
                    pending.append(nxt)
        return seen

    return {pid: len(downstream(pid)) for pid in projects}


# Building comes first so started work finishes before new work opens, then spikes, then work not started.
STATUS_ORDER = {"building": 0, "de-risking": 1, "not-started": 2, "done": 3}


def _by_status(projects: dict[str, tuple[Path, dict]]) -> list[tuple[str, tuple[Path, dict]]]:
    """The projects ordered by lifecycle status, then by file name."""
    return sorted(projects.items(), key=lambda item: (STATUS_ORDER[item[1][1]["status"]], item[1][0].name))


def _unblocks_cell(count: int) -> str:
    return str(count) if count else "—"


def standalone_projects_block(root: Path = ROOT) -> Block:
    """Projects with no `super_project`: the complement of the Super
    Projects view below, with the same columns plus Covers, rendered with the
    `projects/` prefix since this lives one level above docs/projects/.
    """
    projects = _load_projects(root)
    decisions = _decision_statuses(root)
    decision_paths = _decision_paths(root)
    decision_shorts = _decision_shorts(root)
    unblocks = _unblocks(projects)
    rests_on = _rests_on(root)
    cells = functools.partial(
        _status_pair,
        projects=projects,
        decisions=decisions,
        decision_paths=decision_paths,
        decision_shorts=decision_shorts,
        project_prefix="projects/",
        decision_prefix="decisions/",
        rests_on=rests_on,
    )
    unplaced = [(pid, path, fm) for pid, (path, fm) in _by_status(projects) if "super_project" not in fm]
    if not unplaced:
        return Note("Every project belongs to a super-project.")

    def row(pid: str, path: Path, fm: dict) -> tuple[str, ...]:
        return (f"[`{path.stem}`](projects/{path.name})", _unblocks_cell(unblocks[pid]), *cells(fm), _cell(fm["summary"]))

    alone = [entry for entry in unplaced if "standalone" in entry[2]]
    if not alone:
        return Table(("Project", "Unblocks", "Status", "Blocker", "Covers"), (":---", "---:", ":---", ":---", ":---"), tuple(row(*entry) for entry in unplaced))
    # The projects that say why they stand alone follow the ones that never said, each with its reason.
    ordered = [entry for entry in unplaced if "standalone" not in entry[2]] + alone
    rows = tuple((*row(*entry), _cell(entry[2]["standalone"].strip()) if "standalone" in entry[2] else "—") for entry in ordered)
    return Table(("Project", "Unblocks", "Status", "Blocker", "Covers", "Standalone"), (":---", "---:", ":---", ":---", ":---", ":---"), rows)


def _dependency_depths(projects: dict[str, tuple[Path, dict]]) -> dict[str, int]:
    """How far down its dependency chain each project sits: 0 with no existing
    predecessor, else one more than its deepest. Reading order for the initiative
    view. A cycle is check_doc_drift.py's to report; here it only stops recursing."""
    memo: dict[str, int] = {}
    visiting: set[str] = set()

    def depth(pid: str) -> int:
        if pid in memo:
            return memo[pid]
        if pid in visiting:
            return 0
        visiting.add(pid)
        predecessors = [d["project"] for d in projects[pid][1].get("depends_on", []) if d["project"] in projects]
        memo[pid] = 1 + max(depth(p) for p in predecessors) if predecessors else 0
        visiting.discard(pid)
        return memo[pid]

    return {pid: depth(pid) for pid in projects}


def initiatives_block(root: Path = ROOT) -> Block:
    """Rows are grouped by initiative, then ordered by dependency depth, then by filename."""
    projects = _load_projects(root)
    decisions = _decision_statuses(root)
    decision_paths = _decision_paths(root)
    decision_shorts = _decision_shorts(root)
    depths = _dependency_depths(projects)
    unblocks = _unblocks(projects)
    rests_on = _rests_on(root)
    entries = [(fm["super_project"], depths[pid], path.name, fm) for pid, (path, fm) in projects.items() if "super_project" in fm]
    labelled = sorted(entries, key=lambda e: (e[0], e[1], e[2]))
    if not labelled:
        return Note("No project is grouped into an initiative.")
    # Renders into docs/project-planning.md, one level above docs/projects/ — every link needs that prefix.
    # The sort above already groups an initiative's rows; blank its label on every row after the
    # first of a run so the table reads as one block per initiative.
    rows = []
    prev_initiative: str | None = None
    for initiative, _, name, fm in labelled:
        initiative_cell = f"`{initiative}`" if initiative != prev_initiative else ""
        prev_initiative = initiative
        status, blocker = _status_pair(
            fm, projects, decisions, decision_paths, decision_shorts, project_prefix="projects/", decision_prefix="decisions/", rests_on=rests_on
        )
        rows.append(
            (initiative_cell, f"[`{name.removesuffix('.md')}`](projects/{name})", _unblocks_cell(unblocks[fm["id"]]), status, blocker, _cell(fm["summary"]))
        )
    return Table(("Initiative", "Project", "Unblocks", "Status", "Blocker", "Covers"), (":---", ":---", "---:", ":---", ":---", ":---"), tuple(rows))


INITIATIVES_HEADING = "Initiatives"
INITIATIVES_RELATIVE = "docs/projects/README.md"
_INITIATIVE_ITEM = re.compile(r"^\d+\. `([^`]+)`", re.MULTILINE)


def load_initiative_order(root: Path = ROOT) -> list[str]:
    """The initiatives in the order the maintainer keeps them: the numbered list under
    `## Initiatives` in docs/projects/README.md. The only stored order, and it holds initiatives,
    never projects."""
    text = (root / INITIATIVES_RELATIVE).read_text(encoding="utf-8") if (root / INITIATIVES_RELATIVE).is_file() else ""
    section = re.search(rf"^## {INITIATIVES_HEADING}\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE)
    if not section:
        raise SystemExit(f"{INITIATIVES_RELATIVE} has no '## {INITIATIVES_HEADING}' section, so the roadmap has no order to follow")
    return _INITIATIVE_ITEM.findall(section.group(1))


def initiative_list_errors(order: list[str], used: set[str]) -> list[str]:
    """What keeps the list complete: every `super_project` is listed, once, and every listed
    initiative has a project."""
    errors = [f"initiative '{name}' is listed more than once in {INITIATIVES_RELATIVE}" for name in dict.fromkeys(n for n in order if order.count(n) > 1)]
    errors += [f"super_project '{name}' is not in the initiative list in {INITIATIVES_RELATIVE}" for name in sorted(used - set(order))]
    errors += [f"initiative '{name}' in {INITIATIVES_RELATIVE} has no project" for name in order if name not in used]
    return errors


ROADMAP_COLUMNS = ("In progress", "Startable", "Waiting")
NO_INITIATIVE = "(no initiative)"
STANDALONE = "(standalone)"


def _roadmap(root: Path) -> list[tuple[str | None, list[tuple[str, str, Path, dict]]]]:
    """The live projects of each initiative in the kept order, then the `standalone:` ones when there are any (`STANDALONE`), then those of
    none (`None`), each as (column, id, path, front matter),
    ordered by column, then dependency depth, then file name. A `done` project is not shown.
    Fails, naming each, when the initiative list and the projects' `super_project` values disagree."""
    projects = _load_projects(root)
    order = load_initiative_order(root)
    errors = initiative_list_errors(order, {fm["super_project"] for _, fm in projects.values() if "super_project" in fm})
    if errors:
        raise SystemExit("\n".join(errors))
    decisions = _decision_statuses(root)
    decision_paths = _decision_paths(root)
    decision_shorts = _decision_shorts(root)
    depths = _dependency_depths(projects)
    rests_on = _rests_on(root)
    members: dict[str | None, list[tuple[str, str, Path, dict]]] = {}
    for pid, (path, fm) in projects.items():
        if fm["status"] == "done":
            continue
        _, blocker = _status_pair(
            fm, projects, decisions, decision_paths, decision_shorts, project_prefix="projects/", decision_prefix="decisions/", rests_on=rests_on
        )
        started = fm["status"] in ("building", "de-risking")
        column = "In progress" if started else ("Startable" if blocker == "—" else "Waiting")
        members.setdefault(fm.get("super_project") or (STANDALONE if "standalone" in fm else None), []).append((column, pid, path, fm))
    for entries in members.values():
        entries.sort(key=lambda e: (ROADMAP_COLUMNS.index(e[0]), depths[e[1]], e[2].name))
    alone = [STANDALONE] if STANDALONE in members else []
    return [(name, members.get(name, [])) for name in (*order, *alone, None)]


def roadmap_block(root: Path = ROOT) -> Block:
    """One row per initiative in the kept order, then a row for the `standalone:` projects when there are any and a row for projects with no `super_project`.
    A project's column comes from its status and Blocker cell."""
    unblocks = _unblocks(_load_projects(root))

    def cell(entries: list[tuple[str, str, Path, dict]], column: str) -> str:
        links = [
            f"[`{path.stem}`](projects/{path.name})" + (f" (unblocks {unblocks[pid]})" if unblocks[pid] else "")
            for own, pid, path, _ in entries
            if own == column
        ]
        return ", ".join(links) or "—"

    def label(name: str | None) -> str:
        return NO_INITIATIVE if name is None else name if name == STANDALONE else f"`{name}`"

    rows = tuple((label(name), *(cell(entries, column) for column in ROADMAP_COLUMNS)) for name, entries in _roadmap(root))
    return Table(("Initiative", *ROADMAP_COLUMNS), (":---",) * 4, rows)


# How many decisions the overview names, those with the most projects behind them.
HOLDS_SHOWN = 4


def _holds(root: Path, roadmap: list[tuple[str | None, list[tuple[str, str, Path, dict]]]]) -> tuple[PlanHold, ...]:
    """The decisions that waiting projects are behind. A project is behind a decision when its `decision:` revision is not approved, when
    that revision rests on it unmet, or when it depends on a project that is behind it. Only a decision that some project names is
    listed, since the roadmap ranks no decision without one
    ([ADR 0082](../../docs/decisions/0082-choosing-which-project-to-take-up-next/revision-002.md))."""
    waiting = {pid: fm for _, entries in roadmap for column, pid, _, fm in entries if column == "Waiting"}
    lineages = {lineage.id: lineage for lineage in load_lineages(root)}
    statuses = _decision_statuses(root)
    paths = _decision_paths(root)
    rests_on: dict[str, set[str]] = {}
    pins = _pins(root)
    for unmet in unmet_reliances(root):
        for ref, (lineage, rev) in pins.items():
            if (lineage.id, rev.label) == (unmet.reliant.fm["id"], unmet.reliant.label):
                rests_on.setdefault(ref, set()).add(unmet.target)
    named = _implementing_projects(root)
    open_refs = {ref.split("/")[0]: ref for ref in sorted(named) if statuses.get(ref) in ("working", "approved")}
    behind: dict[str, set[str]] = {}
    for pid, fm in waiting.items():
        ref = fm.get("decision")
        if ref is None:
            continue
        if statuses.get(ref) != "approved":
            behind.setdefault(ref.split("/")[0], set()).add(pid)
        for target in rests_on.get(ref, ()):
            behind.setdefault(target, set()).add(pid)
    for held in behind.values():
        while True:
            more = {pid for pid, fm in waiting.items() if pid not in held and any(d["project"] in held for d in fm.get("depends_on", []))}
            if not more:
                break
            held |= more
    holds = []
    for adr, held in behind.items():
        if not any(ref.split("/")[0] == adr for ref in named) or adr not in lineages:
            continue
        lineage = lineages[adr]
        current = lineage.current()
        target = f"decisions/{paths[open_refs[adr]]}" if adr in open_refs else f"decisions/{_revision_path(lineage, current)}"
        holds.append(PlanHold(lineage.number, current.fm["short"], target, len(held)))
    return tuple(sorted(holds, key=lambda hold: (-hold.projects, hold.number))[:HOLDS_SHOWN])


def planning_overview(root: Path = ROOT) -> Plan:
    """The roadmap with, for each waiting project, what it waits for, and the decisions that hold the most projects back. An initiative
    with nothing live is left out."""
    with lineages_loaded_once():
        projects = _load_projects(root)
        decisions = _decision_statuses(root)
        unblocks = _unblocks(projects)
        rests_on = _rests_on(root)
        roadmap = _roadmap(root)

        def stops(fm: dict) -> tuple[str, ...]:
            found = [f"blocked: {fm['blocked_reason']}"] if fm.get("blocked") else []
            predecessors = [projects[d["project"]][0].stem for d in fm.get("depends_on", []) if d["project"] in projects]
            found += [f"after {name}" for name in predecessors]
            ref = fm.get("decision")
            if not predecessors and _awaits_decision(fm, decisions.get(ref)):
                found.append(f"waits on ADR {ref.split('/')[0].removeprefix('ADR-')}")
            found += [f"rests on ADR {unmet.split()[0].removeprefix('ADR-')}" for unmet in rests_on.get(ref, [])]
            return tuple(found)

        initiatives = tuple(
            (
                NO_INITIATIVE if name is None else name,
                tuple(
                    PlanItem(path.stem, f"projects/{path.name}", column, unblocks[pid], stops(fm) if column == "Waiting" else ())
                    for column, pid, path, fm in entries
                ),
            )
            for name, entries in roadmap
            if entries
        )
        return Plan(initiatives, _holds(root, roadmap))


ADR_STATUS_DISPLAY = {
    "working": "Working",
    "approved": "Approved",
    "accepted": "Accepted",
    "superseded": "Superseded",
    "abandoned": "Abandoned",
    "retired": "Retired",
}


def _revision_label(rev) -> str:
    base = "original" if rev.number == 0 else f"revision {rev.number}"
    return base


def _short_label(rev) -> str:
    return f"{rev.number:03d}"


def _cell(text: str) -> str:
    return text.replace("|", r"\|")


def _lineage_link(lineage: Lineage, prefix: str = "") -> str:
    return f"[{lineage.number}]({prefix}{_revision_path(lineage, lineage.current())})"


def _adr_solution_cells(lineage: Lineage, prefix: str = "") -> tuple[str, str, str]:
    """(adr_cell, solution, status) for one lineage's row, shared by every
    generated ADR table. Several open revisions with nothing accepted yet
    say so explicitly, rather than showing the newest one as if it had won.
    prefix is a path prefix for a caller rendering outside docs/decisions/
    (docs/project-planning.md, not docs/decisions/README.md).
    """
    current = lineage.current()
    open_revisions = [r for r in lineage.revisions if r.status in ("working", "approved")]
    decided = any(r.status in ("accepted", "retired") for r in lineage.revisions)
    if not decided and len(open_revisions) > 1:
        first = open_revisions[0]
        solution = "Undecided between: " + "; or ".join(f"({_short_label(r)}) {r.fm['solution']}" for r in open_revisions)
        status = ", ".join(f"{ADR_STATUS_DISPLAY[r.status]} ({_short_label(r)})" for r in open_revisions)
        adr_cell = f"[{lineage.number}]({prefix}{_revision_path(lineage, first)})"
    else:
        solution = current.fm["solution"]
        has_history = current.number > 0 if lineage.flat else len(lineage.revisions) > 1
        status = ADR_STATUS_DISPLAY[current.status] + (f" ({_revision_label(current)})" if has_history else "")
        if current.weight == "light":
            status += ", light"
        adr_cell = _lineage_link(lineage, prefix)
    return adr_cell, solution, status


def _former_note(lineage: Lineage) -> list[str]:
    former = sorted({f for rev in lineage.revisions for f in rev.fm.get("former_ids", [])})
    return ["Formerly " + ", ".join(former)] if former else []


def _relies_note(lineage: Lineage, by_id: dict[str, Lineage], prefix: str) -> list[str]:
    """What the lineage's current revision declares it relies on, each target with its state."""
    targets = [r["adr"] for r in lineage.current().fm.get("relies_on", []) if r["adr"] in by_id]
    if not targets:
        return []
    return ["Relies on " + ", ".join(f"{_lineage_link(by_id[t], prefix)} ({ADR_STATUS_DISPLAY[by_id[t].current().status].lower()})" for t in targets)]


def _pending_notes(lineage: Lineage) -> list[str]:
    """One note per revision still being worked on after the one that answers the problem, unless
    several are open with nothing decided, which the Status cell already says."""
    open_revisions = [r for r in lineage.revisions if r.status in ("working", "approved")]
    decided = any(r.status in ("accepted", "retired") for r in lineage.revisions)
    if not decided and len(open_revisions) > 1:
        return []
    return [f"Revision {r.label} {ADR_STATUS_DISPLAY[r.status].lower()}" for r in lineage.pending_successors()]


GRID_WIDTH = 10


def _grid_cells(root: Path, prefix: str, lineages: list[Lineage]) -> dict[int, GridCell]:
    """What each number up to the highest stands for: a lineage links to its current revision, a number merged into another
    says where it went and links to that lineage, and a number
    nothing holds is a dash."""
    cells: dict[int, GridCell] = {}
    for lineage in lineages:
        cells[int(lineage.number)] = GridCell(_adr_solution_cells(lineage, prefix)[0], "live")
        for former in sorted({f for rev in lineage.revisions for f in rev.fm.get("former_ids", [])}):
            number = former.removeprefix("ADR-")
            cells[int(number)] = GridCell(f"{number} \u2192 {_lineage_link(lineage, prefix)}", "merged")
    return cells


def decisions_by_number_block(root: Path = ROOT, prefix: str = "decisions/") -> Block:
    """Every number in a grid ten to a row, for finding an ADR by the number something else cites. `prefix` is the path
    from the file this renders into to docs/decisions/."""
    lineages = load_lineages(root)
    if not lineages:
        return Note("No decision lineages yet.")
    cells = _grid_cells(root, prefix, lineages)
    rows = []
    for start in range(0, max(cells) + 1, GRID_WIDTH):
        row = tuple(cells.get(n, GridCell("\u2014", "gap") if 0 < n < max(cells) else GridCell("", "none")) for n in range(start, start + GRID_WIDTH))
        rows.append((f"{start // GRID_WIDTH:03d}x", row))
    return Grid(GRID_WIDTH, tuple(rows))


def lineages_index_block(root: Path = ROOT, prefix: str = "decisions/") -> Block:
    """The lineages grouped by topic, with the problem and solution of each. `prefix` is the
    path from the file this renders into to docs/decisions/."""
    lineages = load_lineages(root)
    if not lineages:
        return Note("No decision lineages yet.")
    by_id = {lineage.id: lineage for lineage in lineages}
    cites, cited_by = lineage_citations(lineages, root)

    sections = []
    for topic, topic_title in TOPICS.items():
        rows = []
        for lineage in lineages:
            current = lineage.current()
            if current.fm["topic"] != topic:
                continue
            adr_cell, solution, status = _adr_solution_cells(lineage, prefix)
            notes = _pending_notes(lineage)
            notes.extend(_relies_note(lineage, by_id, prefix))
            for label, ids in (("Cites", cites[lineage.id]), ("Cited by", cited_by[lineage.id])):
                if ids:
                    notes.append(f"{label}: " + ", ".join(_lineage_link(by_id[i], prefix) for i in ids))
            notes.extend(_former_note(lineage))
            problem = f"**{_cell(current.fm['title'])}** — {_cell(current.fm['summary'])}"
            rows.append((adr_cell, _cell(current.fm["short"]), problem, _cell(solution), status, _cell("; ".join(notes)) or "—"))
        if rows:
            sections.append((topic_title, Table(("ADR", "Decision", "Problem", "Current solution", "Status", "Notes"), (":---",) * 6, tuple(rows))))
    return Groups(tuple(sections))


def _approved_first(uncovered) -> int:
    """Sort key for the awaiting-a-project table: an approved revision that no
    project names is the one gap there that calls for a project, so it sorts
    ahead of a working one."""
    return 0 if any(r.status == "approved" for r in uncovered) else 1


def needs_project_block(root: Path = ROOT) -> Block:
    """Every ADR lineage with at least one open (working/approved)
    revision that appears in no project's decision: or also_implements:.
    Includes a pending successor to an already-accepted revision (shown
    as the successor's own proposal, not the shipped parent's), since
    that successor is itself uncovered even though the lineage overall
    looks 'done' by its current() answer. Rows with an approved
    uncovered revision come first, each group in lineage order. Doesn't
    know about a project that only mentions the lineage in free prose
    with neither field set — see ADR 0037 revision 1's Consequences.
    """
    lineages = load_lineages(root)
    pins = _pins(root)
    covered: set[tuple[str, str]] = set()
    for path in docs_in(root / "docs/projects"):
        fm = read_frontmatter(path)
        for ref in [*([fm["decision"]] if "decision" in fm else []), *fm.get("also_implements", [])]:
            if ref in pins:
                covered.add((pins[ref][0].id, pins[ref][1].label))

    entries: list[tuple[int, tuple[str, ...]]] = []
    for lineage in lineages:
        open_revisions = [r for r in lineage.revisions if r.status in ("working", "approved")]
        uncovered = [r for r in open_revisions if (lineage.id, r.label) not in covered]
        if not uncovered:
            continue
        current = lineage.current()
        title, problem = _cell(current.fm["title"]), _cell(current.fm["summary"])
        if current.status in ("accepted", "retired"):
            # current() is the shipped answer; what's actually uncovered is a
            # pending successor proposing to replace it — show that, not the
            # already-implemented parent.
            for r in uncovered:
                adr_cell = f"[{lineage.number}](decisions/{_revision_path(lineage, r)})"
                solution = f"Proposed revision {r.label}: {r.fm['solution']}"
                status = f"{ADR_STATUS_DISPLAY[r.status]} (proposed revision {r.label})"
                entries.append((_approved_first([r]), (adr_cell, title, problem, _cell(solution), status)))
        else:
            adr_cell, solution, status = _adr_solution_cells(lineage, prefix="decisions/")
            entries.append((_approved_first(uncovered), (adr_cell, title, problem, _cell(solution), status)))
    if not entries:
        return Note("Every open ADR is named in some project's `decision:` or `also_implements:`.")
    # sorted() is stable, so each group keeps the lineage order the loop produced.
    rows = tuple(row for _, row in sorted(entries, key=lambda e: e[0]))
    return Table(("ADR", "Decision", "Problem", "Current solution", "Status"), (":---",) * 5, rows)


def _implementing_projects(root: Path) -> dict[str, list[str]]:
    """A project's `decision:` reference -> the project docs that name it in `decision:` or `also_implements:`, by file name."""
    named: dict[str, list[str]] = {}
    for path, fm in sorted(((p, read_frontmatter(p)) for p in docs_in(root / "docs/projects")), key=lambda item: item[0].name):
        for ref in [*([fm["decision"]] if "decision" in fm else []), *fm.get("also_implements", [])]:
            named.setdefault(ref, []).append(path.name)
    return named


def open_decisions_block(root: Path = ROOT, prefix: str = "decisions/", project_prefix: str = "projects/") -> Block:
    """Every `approved` or `working` revision, approved first, each group in lineage order,
    with the projects that implement it. Unlike the awaiting-a-project view this lists the
    covered ones too, so it is the whole set of decisions still open."""
    pins = _pins(root)
    named: dict[tuple[str, str], list[str]] = {}
    for ref, names in _implementing_projects(root).items():
        if ref in pins:
            named.setdefault((pins[ref][0].id, pins[ref][1].label), []).extend(names)
    entries = []
    for lineage in load_lineages(root):
        for rev in lineage.revisions:
            if rev.status not in ("working", "approved"):
                continue
            projects = ", ".join(f"[`{n.removesuffix('.md')}`]({project_prefix}{n})" for n in named.get((lineage.id, rev.label), [])) or "—"
            adr_cell = f"[{lineage.number}]({prefix}{_revision_path(lineage, rev)})"
            entries.append(
                (
                    rev.status != "approved",
                    (adr_cell, _revision_label(rev), _cell(rev.fm["short"]), ADR_STATUS_DISPLAY[rev.status], projects),
                )
            )
    if not entries:
        return Note("No decision is open.")
    rows = tuple(row for _, row in sorted(entries, key=lambda e: e[0]))
    return Table(("ADR", "Revision", "Decision", "Status", "Implemented by"), (":---",) * 5, rows)


def _replaced_rows(lineage: Lineage, prefix: str) -> list[tuple[str, ...]]:
    """One row for each revision of a single-file record that a later one replaced, from its log: the log row of revision N says what replaced revision N-1."""
    current = lineage.current()
    rows, _ = parse_log(current.path.read_text(encoding="utf-8").split("\n---\n", 1)[-1])
    link = f"[{lineage.number}]({prefix}{_revision_path(lineage, current)})"
    return [
        (
            link,
            "original" if row.revision == 1 else f"revision {row.revision - 1}",
            _cell(current.fm["short"]),
            "Replaced",
            _cell(f"revision {row.revision} ({row.accepted}): {row.changed}"),
        )
        for row in sorted(rows, key=lambda r: r.revision)
        if row.revision >= 1 and row.revision <= current.number
    ]


def history_block(root: Path = ROOT, prefix: str = "decisions/") -> Block:
    """The revisions that no longer answer their problem: superseded ones, with the revision that
    replaced them, and abandoned ones. The By number view shows only the current revision of a lineage."""
    rows = []
    for lineage in load_lineages(root):
        for rev in lineage.revisions:
            if rev.status not in ("superseded", "abandoned"):
                continue
            successor = lineage.get(rev.fm.get("superseded_by"))
            replaced_by = f"[revision {successor.label}]({prefix}{_revision_path(lineage, successor)})" if successor else "—"
            adr_cell = f"[{lineage.number}]({prefix}{_revision_path(lineage, rev)})"
            rows.append((adr_cell, _revision_label(rev), _cell(rev.fm["short"]), ADR_STATUS_DISPLAY[rev.status], replaced_by))
        if lineage.flat:
            rows.extend(_replaced_rows(lineage, prefix))
    if not rows:
        return Note("No revision has been superseded or abandoned.")
    return Table(("ADR", "Revision", "Decision", "Status", "Replaced by"), (":---",) * 5, tuple(rows))


def explorations_block(root: Path = ROOT) -> Block:
    """Every open exploration, by file name. The one place that links an exploration: nothing else
    may (see doc_explorations.py). Renders into docs/project-planning.md, so links need the prefix.
    The table reads only the tree, so a rebuilt view is the same whatever the history."""
    explorations = load_explorations(root)
    if not explorations:
        return Note("No exploration is open.")
    rows = tuple((f"[`{path.stem}`](explorations/{path.name})", _cell(fm["title"])) for path, fm in explorations)
    return Table(("Exploration", "Question"), (":---", ":---"), rows)


def render_standalone_projects_table(root: Path = ROOT) -> str:
    return standalone_projects_block(root).markdown()


def render_initiatives_table(root: Path = ROOT) -> str:
    return initiatives_block(root).markdown()


def render_roadmap_table(root: Path = ROOT) -> str:
    return roadmap_block(root).markdown()


def render_decisions_by_number(root: Path = ROOT, prefix: str = "decisions/") -> str:
    return decisions_by_number_block(root, prefix).markdown()


def render_lineages_index(root: Path = ROOT, prefix: str = "decisions/") -> str:
    return lineages_index_block(root, prefix).markdown()


def render_needs_project_table(root: Path = ROOT) -> str:
    return needs_project_block(root).markdown()


def render_open_decisions(root: Path = ROOT, prefix: str = "decisions/", project_prefix: str = "projects/") -> str:
    return open_decisions_block(root, prefix, project_prefix).markdown()


def render_history(root: Path = ROOT, prefix: str = "decisions/") -> str:
    return history_block(root, prefix).markdown()


def render_explorations_table(root: Path = ROOT) -> str:
    return explorations_block(root).markdown()


PLANNING_RELATIVE = PLANNING_VIEW


def generated_blocks(root: Path = ROOT) -> list[Generated]:
    """Every generated section, in the order they are written: the three views' rows, which the
    markdown files and the published pages are both formatted from."""
    with lineages_loaded_once():
        return [
            Generated(PLANNING_RELATIVE, "Roadmap", roadmap_block(root)),
            Generated(PLANNING_RELATIVE, "Super Projects", initiatives_block(root)),
            Generated(PLANNING_RELATIVE, "Projects", standalone_projects_block(root)),
            Generated(PLANNING_RELATIVE, "Decisions awaiting a project", needs_project_block(root)),
            Generated(PLANNING_RELATIVE, "Open explorations", explorations_block(root)),
            Generated(DECISION_INDEX, "By number", decisions_by_number_block(root)),
            Generated(DECISION_INDEX, "By topic", lineages_index_block(root)),
            Generated(DECISION_INDEX, "Open decisions", open_decisions_block(root)),
            Generated(DECISION_INDEX, "History", history_block(root)),
            Generated(COVERAGE_RELATIVE, "Apps", coverage_block(root)),
        ]


def validate_adrs(root: Path = ROOT) -> None:
    """Lineage revisions are validated by load_lineages(). Reading any
    file sitting directly under docs/decisions/ fails: only lineage
    directories belong there. So do two lineage directories that share a
    number, which would otherwise be indexed side by side.
    """
    for path in docs_in(root / "docs/decisions"):
        if path.name == Path(RETIRED_LIST).name:
            continue  # the list of retired numbers, which is not a decision
        read_frontmatter(path)
    errors = duplicate_lineage_errors(load_lineages(root), root)
    if errors:
        raise SystemExit("\n".join([*errors, "Renumber the lineage a patch series adds with `python3 -m doc_scripts.renumber_adr_patches`."]))


INTRO_DIR = "tools/doc_scripts/view_intros"


def intro_path(view: str) -> str:
    """Where a view's title and introduction live: the text above its first `##` section, kept apart
    because the view itself is generated whole and is not committed."""
    return f"{INTRO_DIR}/{Path(view).stem}.md"


def render_view(view: str, blocks: list[Generated], root: Path = ROOT) -> str:
    """The view as it is written: its introduction, then each of its sections in `blocks` order."""
    intro = (root / intro_path(view)).read_text(encoding="utf-8").rstrip("\n")
    sections = "".join(f"\n\n## {g.heading}\n\n{g.block.markdown()}" for g in blocks if g.view == view)
    return f"{intro}{sections}\n"


def write_views(root: Path = ROOT) -> tuple[str, ...]:
    blocks = generated_blocks(root)
    views = tuple(dict.fromkeys(g.view for g in blocks))
    for view in views:
        (root / view).write_text(render_view(view, blocks, root), encoding="utf-8")
    return views


def main() -> int:
    with lineages_loaded_once():
        validate_adrs()
        views = write_views()
    print(f"Regenerated {', '.join(views)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
