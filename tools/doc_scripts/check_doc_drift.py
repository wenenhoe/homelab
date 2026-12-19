#!/usr/bin/env python3
"""Checks a handful of docs/README sections against the files they
describe, so an added/removed role, playbook, scenario, CI job, or
cross-doc link can't silently drift out of sync with what documents it.

Narrow presence/shape checks only, deliberately not content-equality —
see each check's docstring for what it does and doesn't catch, and
docs/topics/documentation/doc-checks.md#docs-drift-check for the summary.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

from doc_scripts.doc_citations import PLAIN_MD_LINK_RE, resolve_link
from doc_scripts.doc_explorations import exploration_errors
from doc_scripts.doc_fetch_hosts import fetch_host_errors, fetch_host_warnings
from doc_scripts.doc_frontmatter import FLAT_PATH_RE, GENERATED_VIEWS, doc_kind, is_template, load_lineages
from doc_scripts.doc_graph import (
    condense_superseded_revisions,
    heading_errors,
    lineage_errors,
    open_assumption_errors,
    project_errors,
    superseded_structure_errors,
    weight_errors,
)
from doc_scripts.doc_policy_flows import policy_flow_errors
from doc_scripts.doc_records import record_errors
from doc_scripts.doc_reliance import reliance_warnings
from doc_scripts.doc_stage_words import stage_word_errors

ROOT = Path(__file__).resolve().parents[2]
errors: list[str] = []

ANCHOR_SCAN_EXTS = {".md", ".yml", ".yaml", ".py"}
ANCHOR_SCAN_EXTRA_NAMES = {".trivyignore"}
ANCHOR_SCAN_EXCLUDE_DIRS = {".git", "node_modules", ".venv"}
# Expected-output strings in these tests are literal markdown links to files that only exist inside their temp trees.
# A view's introduction is written for the view's place in docs/, so its relative links resolve from there, and are
# checked in the generated view, which the checks read.
ANCHOR_SCAN_EXCLUDE_PREFIXES = ("tools/tests/doc_scripts/", "tools/tests/doc_site/", "tools/doc_scripts/view_intros/")

CROSS_FILE_ANCHOR_RE = re.compile(r"([\w./-]+\.md)#([\w-]+)")
SAME_FILE_ANCHOR_RE = re.compile(r"\]\(#([\w-]+)\)")
# (directory under docs/, whether its README.md also indexes docs in nested
# folders). A recursive directory is matched by path relative to that
# README, so two folders can each hold a doc of the same name.
INDEXED_DOC_DIRS = (("", False), ("decisions", False), ("architecture", False), ("topics", True))

DOC_PATH_RE = re.compile(r"docs/(?:decisions|projects)/[\w./-]*\.md")
PATH_MENTION_EXTS = ANCHOR_SCAN_EXTS | {".sh", ".toml", ".hcl", ".j2"}
REPO_FILE_LINK_RE = re.compile(r"\]\((\.{1,2}/[\w./-]+\.(?:yaml|yml|hcl|sh|py|j2|json|toml))(?:#[^)]*)?\)")
ADR_LINK_NAME_RE = re.compile(r"\[ADR\s+(\d{4})(?:\s+revision\s+[\w-]+)?\s+\(([^()\]]+)\)\]")


def fail(msg: str) -> None:
    errors.append(msg)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def check_doc_indexes() -> None:
    """Every doc in an INDEXED_DOC_DIRS directory is linked in that
    directory's own README.md — both directions, a link to a missing
    file fails too. A directory is scanned one level deep, or at any
    depth when flagged recursive; a recursive one matches each doc by
    its path relative to the README, so same-named docs in different
    folders can't satisfy each other. Substring matching for the forward
    direction, markdown-link-syntax matching for the reverse — cheap, and
    a false positive (a name coincidentally appearing elsewhere) is the
    safe failure mode here, not a false negative. The reverse direction
    only reads bare-filename links; a link with a path in it that points
    nowhere is caught repo-wide by check_no_stale_anchors. A generated view
    is not a doc to index: it is written in a checkout and not committed, so
    whether the file is there says nothing about the index.
    """
    for subdir, recursive in INDEXED_DOC_DIRS:
        label = f"docs/{subdir}" if subdir else "docs"
        base = ROOT / "docs" / subdir
        index_path = base / "README.md"
        index = read(index_path)

        for doc in sorted(base.rglob("*.md") if recursive else base.glob("*.md")):
            if doc.name == "README.md" or is_template(doc.name) or doc.relative_to(ROOT).as_posix() in GENERATED_VIEWS:
                continue
            if FLAT_PATH_RE.search(doc.relative_to(ROOT).as_posix()):
                continue  # a decision record is listed by the generated decision index, not by its directory's README
            rel = doc.relative_to(base).as_posix()
            if rel not in index:
                fail(f"{label}/README.md: {rel} exists but isn't linked in its index")

        for link in re.findall(r"\]\(([\w-]+\.md)\)", index):
            if is_template(link):
                continue
            if not (index_path.parent / link).is_file():
                fail(f"{label}/README.md: links {link}, which doesn't exist")


def check_ansible_reference() -> None:
    """docs/topics/deploy/ansible.md's Playbooks table lists every ansible/playbooks/*.yaml
    file; its Roles table lists every ansible/roles/*/ directory.
    Presence-only matching, not full link validation.
    """
    doc = read(ROOT / "docs/topics/deploy/ansible.md")

    pb_section = re.search(r"## Playbooks\n\n(.*?)\n\n", doc, re.DOTALL)
    if not pb_section:
        fail("ansible.md: couldn't find the ## Playbooks table")
    else:
        documented = set(re.findall(r"^\| `playbooks/([\w.-]+)`", pb_section.group(1), re.MULTILINE))
        actual = {pb.name for pb in (ROOT / "ansible/playbooks").glob("*.yaml")}
        for pb in sorted(actual - documented):
            fail(f"ansible.md Playbooks table: missing a row for ansible/playbooks/{pb}")
        for pb in sorted(documented - actual):
            fail(f"ansible.md Playbooks table: documents playbooks/{pb}, which doesn't exist")

    roles_section = re.search(r"## Roles\n\n(.*?)\n\n", doc, re.DOTALL)
    if not roles_section:
        fail("ansible.md: couldn't find the ## Roles table")
    else:
        documented = set(re.findall(r"^\| `([\w]+)`", roles_section.group(1), re.MULTILINE))
        actual = {d.name for d in (ROOT / "ansible/roles").iterdir() if d.is_dir()}
        for role in sorted(actual - documented):
            fail(f"ansible.md Roles table: missing a row for ansible/roles/{role}/")
        for role in sorted(documented - actual):
            fail(f"ansible.md Roles table: documents role '{role}', which doesn't exist")


def check_molecule_matrix() -> None:
    """docs/topics/testing/molecule-testing.md's Scenario matrix table, role-for-role
    and scenario-for-scenario, against the real
    ansible/roles/*/molecule/*/ directories.
    """
    lines = read(ROOT / "docs/topics/testing/molecule-testing.md").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "## Scenario matrix")
    table_lines: list[str] = []
    for line in lines[start:]:
        if line.startswith("|"):
            table_lines.append(line)
        elif table_lines:
            break
    rows = table_lines[2:]  # drop header + separator row

    documented: dict[str, set[str]] = {}
    current_role: str | None = None
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        role_cell, scenario_cell = cells[0].strip("`"), cells[1].strip("`")
        current_role = role_cell or current_role
        if current_role is None:
            continue
        bucket = documented.setdefault(current_role, set())
        if scenario_cell == "*(none)*":
            bucket.add("__none__")
        elif scenario_cell:
            bucket.add(scenario_cell)

    # Shared test scaffolding, not a role under test — documented in its
    # own "## `molecule_helpers`" section instead of the matrix.
    excluded_roles = {"molecule_helpers"}

    for role_dir in sorted((ROOT / "ansible/roles").iterdir()):
        if not role_dir.is_dir() or role_dir.name in excluded_roles:
            continue
        role = role_dir.name
        molecule_dir = role_dir / "molecule"
        actual = {p.name for p in molecule_dir.iterdir() if p.is_dir()} if molecule_dir.is_dir() else {"__none__"}

        if role not in documented:
            fail(f"molecule-testing.md: role '{role}' has no Scenario matrix row at all")
            continue

        for scenario in sorted(actual - documented[role]):
            label = "(no molecule dir)" if scenario == "__none__" else scenario
            fail(f"molecule-testing.md: {role}'s scenario '{label}' isn't in the Scenario matrix table")
        for scenario in sorted(documented[role] - actual):
            label = "*(none)*" if scenario == "__none__" else scenario
            fail(f"molecule-testing.md: Scenario matrix lists {role}/{label}, which doesn't exist")


def _expand_braces(span: str) -> list[str]:
    """`secrets/{a, b}` and `{r, s}/not_running` as the exceptions table writes them, into one `role/scenario` each."""
    group = re.search(r"\{([^{}]*)\}", span)
    if group is None:
        return [span]
    return [name for part in group.group(1).split(",") for name in _expand_braces(span[: group.start()] + part.strip() + span[group.end() :])]


def check_idempotence_exceptions() -> None:
    """molecule-testing.md's Idempotence exceptions table against the scenarios whose `scenario.test_sequence` leaves out
    `idempotence`, both ways. Molecule runs the step by default, so a scenario drops it only by naming its own sequence;
    without this check a scenario can lose the step, or a stale row can outlive it, with nothing failing.
    """
    lines = read(ROOT / "docs/topics/testing/molecule-testing.md").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "## Idempotence exceptions")
    table_lines: list[str] = []
    for line in lines[start:]:
        if line.startswith("|"):
            table_lines.append(line)
        elif table_lines:
            break

    documented: set[str] = set()
    for row in table_lines[2:]:  # drop header + separator row
        scenarios_cell = row.strip().strip("|").split("|")[1]
        for span in re.findall(r"`([^`]+)`", scenarios_cell):
            documented.update(_expand_braces(span))

    keeps_step: set[str] = set()
    drops_step: set[str] = set()
    for config in sorted((ROOT / "ansible/roles").glob("*/molecule/*/molecule.yml")):
        scenario = f"{config.parents[2].name}/{config.parent.name}"
        sequence = ((yaml.safe_load(read(config)) or {}).get("scenario") or {}).get("test_sequence")
        (keeps_step if sequence is None or "idempotence" in sequence else drops_step).add(scenario)

    for scenario in sorted(drops_step - documented):
        fail(f"molecule-testing.md: {scenario} has no idempotence step in its test_sequence but isn't in the Idempotence exceptions table")
    for scenario in sorted(documented - drops_step):
        reason = "has an idempotence step" if scenario in keeps_step else "doesn't exist"
        fail(f"molecule-testing.md: the Idempotence exceptions table lists {scenario}, which {reason}")


def check_deploy_flow() -> None:
    """Count + sequence only, not wording: deploy.yaml's play names and
    deployment-flow.md's Plays table are allowed to describe the same play
    differently. What matters is a play being added, removed, or reordered
    without the table's numbering following it.
    """
    play_names = re.findall(r"^- name:\s*(.+)$", read(ROOT / "ansible/playbooks/deploy.yaml"), re.MULTILINE)
    doc = read(ROOT / "docs/topics/deploy/deployment-flow.md")
    section = re.search(r"## Plays\n\n(.*?)\n\n", doc, re.DOTALL)
    if not section:
        fail("deployment-flow.md: couldn't find the ## Plays table")
        return
    row_nums = [int(n) for n in re.findall(r"^\| (\d+) \|", section.group(1), re.MULTILINE)]

    if len(row_nums) != len(play_names):
        fail(f"deployment-flow.md: Plays table has {len(row_nums)} rows vs {len(play_names)} plays in deploy.yaml — one was added/removed without the other")
    elif row_nums != list(range(len(row_nums))):
        fail(f"deployment-flow.md: Plays table rows aren't sequential from 0: {row_nums}")


def check_ci_jobs_table() -> None:
    """docs/topics/engineering/ci/pipeline.md's Jobs table against pr-checks.yml's actual job ids."""
    workflow = yaml.safe_load(read(ROOT / ".github/workflows/pr-checks.yml"))
    job_ids = set(workflow["jobs"].keys())

    section = re.search(r"## Jobs\n\n(.*?)\n\n", read(ROOT / "docs/topics/engineering/ci/pipeline.md"), re.DOTALL)
    if not section:
        fail("ci/pipeline.md: couldn't find the ## Jobs table")
        return
    documented = set(re.findall(r"^\| `([\w-]+)`", section.group(1), re.MULTILINE))

    # detect-changes is internal plumbing (feeds other jobs' outputs, not
    # itself a check); trivy-scan is documented in security-scanning.md
    # instead of a Jobs table row.
    allowed_undocumented = {"detect-changes", "trivy-scan"}

    for job in sorted(job_ids - documented - allowed_undocumented):
        fail(f"ci/pipeline.md Jobs table: missing a row for pr-checks.yml's '{job}' job")
    for job in sorted(documented - job_ids):
        fail(f"ci/pipeline.md Jobs table: documents '{job}', which isn't a job in pr-checks.yml")


def check_scheduled_jobs_table() -> None:
    """docs/topics/engineering/ci/scheduled-jobs.md's Schedule overview table against the workflows with a
    `schedule` trigger: a row per such workflow, none for a workflow without one, and the cron in each row
    equal to the workflow's. A workflow with several crons lists each in its row's cron cell.
    """
    # PyYAML reads the bare `on` key as the boolean True, so a workflow's triggers sit under either key.
    scheduled: dict[str, set[str]] = {}
    for path in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
        loaded = yaml.safe_load(read(path)) or {}
        triggers = loaded.get(True) or loaded.get("on") or {}
        entries = triggers.get("schedule") if isinstance(triggers, dict) else None
        if entries:
            scheduled[path.name] = {entry["cron"] for entry in entries}

    section = re.search(r"## Schedule overview\n(.*?)(?=\n## |\Z)", read(ROOT / "docs/topics/engineering/ci/scheduled-jobs.md"), re.DOTALL)
    if not section:
        fail("ci/scheduled-jobs.md: couldn't find the ## Schedule overview table")
        return
    documented = {
        name: set(re.findall(r"`([^`]+)`", cron_cell))
        for name, cron_cell in re.findall(r"^\| `([\w.-]+\.ya?ml)` \| ([^|]*) \|", section.group(1), re.MULTILINE)
    }

    for name in sorted(scheduled.keys() - documented.keys()):
        fail(f"ci/scheduled-jobs.md Schedule overview: missing a row for {name}, which has a schedule trigger")
    for name in sorted(documented.keys() - scheduled.keys()):
        fail(f"ci/scheduled-jobs.md Schedule overview: documents {name}, which has no schedule trigger")
    for name in sorted(scheduled.keys() & documented.keys()):
        if scheduled[name] != documented[name]:
            fail(f"ci/scheduled-jobs.md Schedule overview: {name}'s row has cron {sorted(documented[name])}, but the workflow has {sorted(scheduled[name])}")


def _slugify(heading: str) -> str:
    """Approximates GitHub's heading-to-anchor algorithm: lowercase,
    drop anything that isn't a word char/space/hyphen, then turn every
    individual whitespace char into its own hyphen (consecutive spaces
    stay separate hyphens, they don't collapse into one).
    """
    text = heading.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    return re.sub(r"\s", "-", text)


def _heading_slugs(path: Path) -> set[str]:
    slugs: set[str] = set()
    seen: dict[str, int] = {}
    for line in read(path).splitlines():
        m = re.match(r"^#{1,6}\s+(.+)$", line)
        if not m:
            continue
        base = _slugify(m.group(1))
        n = seen.get(base, 0)
        seen[base] = n + 1
        slugs.add(base if n == 0 else f"{base}-{n}")
    return slugs


def _resolve_anchor_target(referencing: Path, rel: str) -> Path | None:
    """The file a markdown link names, as `doc_citations.resolve_link` reads it."""
    return resolve_link(referencing, rel, ROOT)


def check_no_stale_anchors() -> None:
    """Every cross-file `#anchor` reference anywhere in the repo
    (markdown links or plain-text mentions in YAML/Python comments)
    resolves to a real file with a heading that slugs to that anchor;
    every same-file link (just `#anchor`, no filename) in a .md file
    does too. Every plain markdown link to a `.md` file with no
    anchor also has to resolve to a real file — catches a link left
    dangling by a file move/rename/delete that happens to not carry
    an anchor, which the anchor checks above wouldn't otherwise see.
    Relative links (`./`, `../`) from a .md file to a config, script, or
    data file (.yaml/.hcl/.py/...) resolve too.
    """
    heading_cache: dict[Path, set[str]] = {}

    def slugs_for(path: Path) -> set[str]:
        if path not in heading_cache:
            heading_cache[path] = _heading_slugs(path)
        return heading_cache[path]

    for f in sorted(ROOT.rglob("*")):
        if not f.is_file():
            continue
        if any(part in ANCHOR_SCAN_EXCLUDE_DIRS for part in f.parts):
            continue
        if f.suffix not in ANCHOR_SCAN_EXTS and f.name not in ANCHOR_SCAN_EXTRA_NAMES:
            continue

        rel_f = f.relative_to(ROOT)
        if rel_f.as_posix().startswith(ANCHOR_SCAN_EXCLUDE_PREFIXES):
            continue

        text = re.sub(r"https?://\S+", "", read(f))  # don't chase external URLs

        for rel, anchor in CROSS_FILE_ANCHOR_RE.findall(text):
            target = _resolve_anchor_target(f, rel)
            if target is None:
                fail(f"{rel_f}: references {rel}#{anchor}, which doesn't resolve to a real file")
            elif anchor not in slugs_for(target):
                fail(f"{rel_f}: references {rel}#{anchor}, but {rel} has no heading that slugs to '{anchor}'")

        if f.suffix == ".md":
            for anchor in SAME_FILE_ANCHOR_RE.findall(text):
                if anchor not in slugs_for(f):
                    fail(f"{rel_f}: references #{anchor} (same-file), but has no heading that slugs to '{anchor}'")

        for rel in PLAIN_MD_LINK_RE.findall(text):
            if is_template(f.name):
                continue  # placeholder syntax (e.g. NNNN-slug.md), not a real link
            if _resolve_anchor_target(f, rel) is None:
                fail(f"{rel_f}: links {rel}, which doesn't exist")

        if f.suffix == ".md" and not is_template(f.name):
            for rel in REPO_FILE_LINK_RE.findall(text):
                if not (f.parent / rel).is_file():
                    fail(f"{rel_f}: links {rel}, which doesn't exist")


def check_doc_path_mentions() -> None:
    """Every path under docs/decisions/ or docs/projects/ that ends in .md
    and is written in any docs, code, or config file exists — including
    inside comments, which the anchor check above never sees unless the
    path carries a `#anchor`. A path with `NNN` in it is a placeholder,
    not a reference; a deleted file is referred to by name, not by path.
    A project doc is deleted when its work is done, so a comment that
    points at one fails the build the day it goes.
    """
    for f in sorted(ROOT.rglob("*")):
        if not f.is_file() or any(part in ANCHOR_SCAN_EXCLUDE_DIRS for part in f.parts):
            continue
        if f.suffix not in PATH_MENTION_EXTS or f.relative_to(ROOT).as_posix().startswith(ANCHOR_SCAN_EXCLUDE_PREFIXES):
            continue
        for path in sorted(set(DOC_PATH_RE.findall(read(f)))):
            if "NNN" not in path and not (ROOT / path).is_file():
                fail(f"{f.relative_to(ROOT)}: mentions {path}, which doesn't exist")


def check_adr_link_names() -> None:
    """A markdown link written `[ADR 0044 (CD agent trigger)]`, or with a
    revision after the number, carries that lineage's `short:` name
    exactly, so renaming a lineage can't leave links using the old name.
    A bare `[ADR 0044]` passes: the name is for the reader and is never
    required, and existing links stay as they are.
    """
    shorts = {lineage.id: lineage.revisions[0].fm["short"] for lineage in load_lineages(ROOT)}
    for f in sorted(ROOT.rglob("*.md")):
        rel_f = f.relative_to(ROOT)
        if any(part in ANCHOR_SCAN_EXCLUDE_DIRS for part in f.parts) or rel_f.as_posix().startswith(ANCHOR_SCAN_EXCLUDE_PREFIXES):
            continue
        for number, name in ADR_LINK_NAME_RE.findall(read(f)):
            expected = shorts.get(f"ADR-{number}")
            if expected is None:
                fail(f"{rel_f}: links ADR {number}, which isn't a lineage")
            elif (name := " ".join(name.split())) != expected:
                fail(f"{rel_f}: links ADR {number} as '{name}', but its short name is '{expected}'")


NIST_REVIEWED_RE = re.compile(r"^\|\s*(\d{4})\s*\|\s*(\d+)\s*\|\s*$", re.MULTILINE)


def check_nist_alignment_currency() -> None:
    """docs/topics/security/policy/nist-800-53-alignment.md links to specific ADRs as
    evidence for a control mapping. A link that resolves says nothing about whether the
    claim still holds once the ADR's decision changed, so the page records, under
    `## Reviewed at`, the revision of each linked ADR its mapping was checked against.
    This fails when a linked ADR has no row, or its revision has risen past its row, so the
    mapping gets a human look in the same patch that changes the decision. Doesn't (and can't)
    catch a still-accepted ADR's reasoning changing enough to break the mapping without a new
    revision, or a new ADR that should be added here — those stay on whoever's making that
    change, same as the page's own "What this page is not" section says.
    """
    doc = ROOT / "docs/topics/security/policy/nist-800-53-alignment.md"
    text = read(doc)
    reviewed = {number: int(revision) for number, revision in NIST_REVIEWED_RE.findall(text.split("\n## Reviewed at", 1)[-1])}
    lineages = {lineage.number: lineage for lineage in load_lineages(ROOT)}
    seen: set[str] = set()
    for rel in PLAIN_MD_LINK_RE.findall(text):
        target = _resolve_anchor_target(doc, rel)
        if target is None:
            continue  # already reported by check_no_stale_anchors
        if target.name == "README.md" or is_template(target.name):
            continue  # index/template links, not an ADR doc itself
        try:
            kind = doc_kind(target)
        except SystemExit:
            continue  # not an ADR link (e.g. deployment-flow.md, host-vars.md)
        if kind == "project":
            continue
        number = target.name[:4] if FLAT_PATH_RE.search(target.as_posix()) else target.parent.name[:4]
        if number in seen or number not in lineages:
            continue
        seen.add(number)
        revision = lineages[number].current().number
        if number not in reviewed:
            fail(
                f"nist-800-53-alignment.md links ADR {number}, which has no row under 'Reviewed at' — review the mapping, then add `| {number} | {revision} |`"
            )
        elif reviewed[number] < revision:
            fail(
                f"nist-800-53-alignment.md was reviewed against ADR {number} revision {reviewed[number]}, which is now revision {revision} — "
                f"review whether the control mapping still holds, then set its row under 'Reviewed at' to {revision}"
            )


def site_anchors() -> dict[str, set[str]]:
    from doc_site.site import page_anchors  # imported here: the renderer imports the generator, which imports the checks

    return page_anchors(ROOT)


def check_view_links() -> None:
    """A doc links a generated view through its page on the site, never by its file path, and a link to any page of the site, a view or
    a document, names a page that exists and, after the `#`, a heading on it. The pages are built from the tree, so this reads the same headings a
    reader's browser will find. The views themselves link each other by path and are left out.
    """
    from doc_site.markup import SITE_URL
    from doc_site.site import VIEWS

    view_paths = {(ROOT / view.source).resolve(): view.slug for view in VIEWS}
    site_link = re.compile(re.escape(SITE_URL) + r"((?:[\w-]+/)*[\w-]*)(?:#([\w-]+))?")
    path_link = re.compile(r"\]\(([^)\s#]+)(?:#[^)\s]*)?\)")
    anchors: dict[str, set[str]] | None = None

    for f in sorted(ROOT.rglob("*.md")):
        rel_f = f.relative_to(ROOT)
        if any(part in ANCHOR_SCAN_EXCLUDE_DIRS for part in f.parts) or f.resolve() in view_paths or is_template(f.name):
            continue
        if rel_f.as_posix().startswith(ANCHOR_SCAN_EXCLUDE_PREFIXES):
            continue
        text = read(f)
        for target in path_link.findall(text):
            for base in (f.parent, ROOT):
                slug = view_paths.get((base / target).resolve())
                if slug:
                    fail(f"{rel_f}: links the generated view {target} by its path; link {SITE_URL}{slug}/ instead")
                    break
        for path, anchor in site_link.findall(text):
            slug = path.rstrip("/")
            if anchors is None:
                anchors = site_anchors()
            if slug not in anchors:
                fail(f"{rel_f}: links {SITE_URL}{slug}/, which is not a page of the site")
            elif anchor and anchor not in anchors[slug]:
                fail(f"{rel_f}: links {SITE_URL}{slug}/#{anchor}, but that page has no heading with the anchor '{anchor}'")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--strict", action="store_true", help="fail on an unmet reliance between decisions, which is otherwise a warning")
    parser.add_argument("--fix", action="store_true", help="first cut every superseded revision down to its frozen sections, then run the checks")
    args = parser.parse_args(argv or [])

    if args.fix:
        for path in condense_superseded_revisions(ROOT):
            print(f"Condensed {path.relative_to(ROOT)}")

    check_doc_indexes()
    check_ansible_reference()
    check_molecule_matrix()
    check_idempotence_exceptions()
    check_deploy_flow()
    check_ci_jobs_table()
    check_scheduled_jobs_table()
    check_no_stale_anchors()
    check_view_links()
    check_doc_path_mentions()
    check_adr_link_names()
    check_nist_alignment_currency()
    errors.extend(lineage_errors(ROOT))
    errors.extend(heading_errors(ROOT))
    errors.extend(open_assumption_errors(ROOT))
    errors.extend(weight_errors(ROOT))
    errors.extend(superseded_structure_errors(ROOT))
    errors.extend(project_errors(ROOT))
    errors.extend(exploration_errors(ROOT))
    errors.extend(stage_word_errors(ROOT))
    errors.extend(policy_flow_errors(ROOT))
    errors.extend(record_errors(ROOT))
    errors.extend(fetch_host_errors(ROOT))

    # An unmet reliance on a decision that is not settled yet (ADR 0080) is a warning until CI runs with --strict.
    warnings = reliance_warnings(ROOT)
    if args.strict:
        errors.extend(warnings)
    else:
        for w in warnings:
            print(f"::warning::{w}")

    # An app with no fetch host is a prompt to name one or acknowledge it, never a failure (ADR 0122 revision 2).
    for w in fetch_host_warnings(ROOT):
        print(f"::warning::{w}")

    if errors:
        for e in errors:
            print(f"::error::{e}")
        print(f"\n{len(errors)} doc-drift issue(s) found.", file=sys.stderr)
        return 1
    print("Docs match the files/config they describe.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
