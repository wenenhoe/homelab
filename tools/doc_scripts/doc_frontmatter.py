"""Shared YAML-frontmatter reading, validation, and decision-lineage
loading for generate_doc_indexes.py, check_doc_drift.py, and
doc_graph.py. Not a standalone script.

This module is the schema of record for every `type`, `status`,
`topic`, and relation field on docs/decisions/** and docs/projects/*.md.
Validation is by location: a doc's directory decides which `type` and
which `status` values it may carry.
"""

from __future__ import annotations

import contextlib
import copy
import functools
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import yaml

# libyaml's loader reads the same safe YAML several times faster; a PyYAML built without libyaml falls back to the Python one.
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

ROOT = Path(__file__).resolve().parents[2]

# The generated views: none is committed. A checkout writes them (generate_doc_indexes.py) and the site publishes them.
PLANNING_VIEW = "docs/project-planning.md"
# The generated index of decision lineages, beside the planning view.
DECISION_INDEX = "docs/decision-index.md"
COVERAGE_VIEW = "docs/topics/disaster-recovery/coverage.md"
GENERATED_VIEWS = (PLANNING_VIEW, DECISION_INDEX, COVERAGE_VIEW)

# `topic:` values, in the order the generated decision index lists them.
TOPICS = {
    "deployment-platform": "Deployment & platform",
    "ingress-tls-pki": "Ingress, TLS & PKI",
    "secrets-store": "Secrets store",
    "cloud-credentials": "Cloud credentials",
    "backup-recovery": "Backup & recovery",
    "monitoring-alerting": "Monitoring & alerting",
    "repository-tooling": "Repository & tooling",
    "security-hardening": "Security & hardening",
    "documentation-process": "Documentation & process",
}

ADR_REVISION_STATUS = {"working", "approved", "accepted", "superseded", "abandoned", "retired"}
PROJECT_LIFECYCLE_STATUS = {"not-started", "de-risking", "building", "done"}

# Kinds are decided by path: a lineage revision or a project.
EXPLORATION_STATUS = {"open"}
# How much record a decision carries (ADR 0037 revision 4); a revision without `weight:` is full.
WEIGHTS = {"full", "light"}
# A project plan is a draft until building starts; absent counts as confirmed (ADR 0037 revision 5).
PLANS = {"draft", "confirmed"}

VALID_STATUS = {
    "adr-revision": ADR_REVISION_STATUS,
    "project": PROJECT_LIFECYCLE_STATUS,
    "exploration": EXPLORATION_STATUS,
}
KIND_TYPE = {"adr-revision": "adr", "project": "project", "exploration": "exploration"}

# The directory form: a lineage is a directory of one file per revision. It is read beside the flat form until the migration ends it
# (docs/projects/adr-single-file-records.md).
REVISION_PATH_RE = re.compile(r"docs/decisions/(\d{4})-[a-z0-9-]+/revision-(\d{3})\.md$")
LINEAGE_DIR_RE = re.compile(r"^\d{4}-[a-z0-9-]+$")
REVISION_FILE_RE = re.compile(r"^revision-(\d{3})\.md$")
# The flat form: a lineage is one `NNNN-slug.md`, and a pending revision is a full copy beside it, `NNNN-slug.next.md`.
FLAT_PATH_RE = re.compile(r"docs/decisions/(\d{4})-[a-z0-9-]+(\.next)?\.md$")
FLAT_NAME_RE = re.compile(r"^(\d{4})-[a-z0-9-]+?(\.next)?\.md$")
ADR_ID_RE = re.compile(r"^ADR-\d{4}$")
SHORT_NAME_MAX = 40
# A revision is named by its label: the generation number ("0", "1").
REVISION_LABEL = r"(?:0|[1-9]\d*)"
# A pin names a lineage (`ADR-0013`: the file as it stands), its pending copy (`ADR-0013/next`), or, for a directory lineage, a revision (`ADR-0013/2`).
REVISION_REF_RE = re.compile(rf"^(ADR-\d{{4}})(?:/({REVISION_LABEL}|next))?$")
PROJECT_ID_RE = re.compile(r"^PROJ-[a-z0-9-]+$")
EXPLORATION_ID_RE = re.compile(r"^EXP-([a-z0-9]+(?:-[a-z0-9]+)*)$")
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# Patterns that match every file: an allowed_paths made of them bounds nothing.
BLANKET_PATHS = {"*", "**", "**/*", "*/**", "./**", "./*"}


def is_adr_path(posix: str) -> bool:
    """Whether a repo-relative path is a decision record: a revision file of a lineage directory, or a single-file record or its pending copy."""
    return bool(REVISION_PATH_RE.search(posix) or FLAT_PATH_RE.search(posix))


def doc_kind(path: Path) -> str:
    posix = path.as_posix()
    if REVISION_PATH_RE.search(posix) or FLAT_PATH_RE.search(posix):
        return "adr-revision"
    if "docs/decisions/" in posix:
        raise SystemExit(
            f"{path}: docs/decisions/ holds decision files (NNNN-slug.md, NNNN-slug.next.md) and lineage directories (NNNN-slug/revision-NNN.md) only"
        )
    if "docs/projects/" in posix:
        return "project"
    if "docs/explorations/" in posix:
        return "exploration"
    raise SystemExit(f"{path}: not under docs/decisions/, docs/projects/ or docs/explorations/")


def _fail(path: Path, msg: str) -> None:
    raise SystemExit(f"{path}: {msg}")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def ref_label(value: object) -> str | None:
    """Normalizes a revision reference from frontmatter — an integer generation — to its label, or None if malformed."""
    if _is_int(value) and value >= 0:
        return str(value)
    return None


def _require_text(path: Path, data: dict, field: str) -> None:
    if not isinstance(data.get(field), str) or not data[field].strip():
        _fail(path, f"frontmatter needs a non-empty '{field}' field")


def _id_list(path: Path, data: dict, field: str) -> None:
    value = data.get(field, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and ADR_ID_RE.match(v) for v in value):
        _fail(path, f"'{field}' must be a list of ADR ids like ADR-0013")


def _relies_on(path: Path, data: dict) -> None:
    """`relies_on:` entries have the shape of a project's `depends_on:`: the lineage relied on, and the boundary or invariant presupposed."""
    entries = data.get("relies_on", [])
    if not isinstance(entries, list):
        _fail(path, "'relies_on' must be a list")
    for entry in entries:
        if not (isinstance(entry, dict) and isinstance(entry.get("adr"), str) and ADR_ID_RE.match(entry["adr"])):
            _fail(path, "each 'relies_on' entry needs an 'adr' id like ADR-0013")
        if entry["adr"] == data["id"]:
            _fail(path, f"'relies_on' names {entry['adr']}, this revision's own lineage")
        if not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
            _fail(path, f"'relies_on' entry for {entry['adr']} needs a 'reason' naming the boundary or invariant it presupposes")


def _validate_revision(path: Path, data: dict) -> None:
    m = REVISION_PATH_RE.search(path.as_posix())
    flat = FLAT_PATH_RE.search(path.as_posix()) if m is None else None
    if m is not None:
        lineage_no, revision_no = m.group(1), int(m.group(2))
        if data["id"] != f"ADR-{lineage_no}":
            _fail(path, f"id '{data['id']}' doesn't match its directory (expected ADR-{lineage_no})")
        if data.get("revision") != revision_no or not _is_int(data.get("revision")):
            _fail(path, f"'revision' must be {revision_no}, matching its filename")
    else:
        lineage_no = flat.group(1)
        if data["id"] != f"ADR-{lineage_no}":
            _fail(path, f"id '{data['id']}' doesn't match its file name (expected ADR-{lineage_no})")
        if not _is_int(data.get("revision")) or data["revision"] < 0:
            _fail(path, "'revision' must be the generation, a whole number from 0")
        for gone in ("supersedes", "superseded_by"):
            if gone in data:
                _fail(path, f"'{gone}' is not a field of a single-file record: the revision log says what a revision replaced")
        if data["status"] == "superseded":
            _fail(path, "a single-file record is never 'superseded': the log keeps what it replaced")
        if flat.group(2) and data["status"] not in ("working", "approved"):
            _fail(path, "a pending copy (.next.md) is 'working' or 'approved'")
    if "candidate" in data:
        _fail(path, "'candidate' is no longer a field: competing solutions are weighed in an exploration")
    if data.get("topic") not in TOPICS:
        _fail(path, f"topic '{data.get('topic')}' isn't one of {sorted(TOPICS)}")
    _require_text(path, data, "solution")
    _require_text(path, data, "summary")
    _require_text(path, data, "short")
    if data["short"] != data["short"].strip() or "\n" in data["short"] or len(data["short"]) > SHORT_NAME_MAX:
        _fail(path, f"'short' must be one line of at most {SHORT_NAME_MAX} characters, with no surrounding spaces")
    for field in ("supersedes", "superseded_by"):
        if field in data:
            label = ref_label(data[field])
            if label is None or int(label) == revision_no:
                _fail(path, f"'{field}' must name a revision in another generation of this lineage (like 0 or 1), not {revision_no}")
    if data["status"] == "superseded" and "superseded_by" not in data:
        _fail(path, "status: superseded needs a 'superseded_by' revision")
    if "superseded_by" in data and data["status"] != "superseded":
        _fail(path, "'superseded_by' is only valid with status: superseded")
    for removed in ("narrows", "related"):
        if removed in data:
            _fail(path, f"'{removed}' is no longer a field: a connection between lineages is a link in the text, and a dependence is 'relies_on'")
    _id_list(path, data, "former_ids")
    _relies_on(path, data)
    if "weight" in data and data["weight"] not in WEIGHTS:
        _fail(path, f"'weight' must be one of {sorted(WEIGHTS)}, not {data['weight']!r}")


def _validate_project(path: Path, data: dict) -> None:
    _require_text(path, data, "summary")
    if "blocked" in data and not isinstance(data["blocked"], bool):
        _fail(path, "'blocked' must be true or false")
    if data.get("blocked") is True and not data.get("blocked_reason"):
        _fail(path, "blocked: true needs a 'blocked_reason' field")
    terms = data.get("sweep_terms")
    if "sweep_terms" in data and not (isinstance(terms, list) and all(isinstance(t, str) and t.strip() for t in terms)):
        _fail(path, "'sweep_terms' must be a list of non-empty strings")
    if "plan" in data and data["plan"] not in PLANS:
        _fail(path, f"'plan' must be one of {sorted(PLANS)}, not {data['plan']!r}")
    if "super_project" in data and not (isinstance(data["super_project"], str) and SLUG_RE.match(data["super_project"])):
        _fail(path, "'super_project' must be a lowercase-hyphen slug")
    if "standalone" in data and not (isinstance(data["standalone"], str) and data["standalone"].strip() and "\n" not in data["standalone"].strip()):
        _fail(path, "'standalone' must be a one-line reason the project belongs to no initiative")
    for removed in ("track", "phase"):
        if removed in data:
            _fail(path, f"'{removed}' is no longer a field: an order between projects is a depends_on, or it is not recorded")
    if "decision" in data and not (isinstance(data["decision"], str) and REVISION_REF_RE.match(data["decision"])):
        _fail(path, "'decision' must be a single revision reference like ADR-0013/2")
    if "also_implements" in data:
        refs = data["also_implements"]
        if not isinstance(refs, list) or not refs or not all(isinstance(r, str) and REVISION_REF_RE.match(r) for r in refs):
            _fail(path, "'also_implements' must be a non-empty list of revision references like ADR-0013/2")
    if "allowed_paths" in data:
        paths = data["allowed_paths"]
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p.strip() for p in paths):
            _fail(path, "'allowed_paths' must be a non-empty list of path globs")
        for pattern in paths:
            if pattern.startswith("/") or ".." in pattern.split("/"):
                _fail(path, f"allowed_paths entry '{pattern}' must be a repo-relative path without '..'")
            if pattern in BLANKET_PATHS:
                _fail(path, f"allowed_paths entry '{pattern}' matches every file, which bounds nothing; name the directories or files the work touches")
    depends_on = data.get("depends_on", [])
    if not isinstance(depends_on, list):
        _fail(path, "'depends_on' must be a list")
    for dep in depends_on:
        if not (isinstance(dep, dict) and isinstance(dep.get("project"), str) and PROJECT_ID_RE.match(dep["project"])):
            _fail(path, "each 'depends_on' entry needs a 'project' id like PROJ-name")
        if not isinstance(dep.get("reason"), str) or not dep["reason"].strip():
            _fail(path, f"'depends_on' entry for {dep['project']} needs a 'reason' naming the concrete prerequisite")


def _validate_exploration(path: Path, data: dict) -> None:
    m = EXPLORATION_ID_RE.match(str(data["id"]))
    if not m or m.group(1) != path.stem:
        _fail(path, f"id '{data['id']}' must be EXP- followed by the file name without .md (expected EXP-{path.stem})")
    _require_text(path, data, "summary")
    if data.get("topic") not in TOPICS:
        _fail(path, f"topic '{data.get('topic')}' isn't one of {sorted(TOPICS)}")
    _id_list(path, data, "related")


@functools.cache
def _parse_block(block: str) -> dict:
    return yaml.load(block, Loader=_YAML_LOADER) or {}  # noqa: S506 - a SafeLoader either way


def read_frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not m:
        raise SystemExit(f"{path}: missing frontmatter")
    # Keyed by the block's text, so an edited file is parsed afresh; each caller gets its own copy to change.
    data = copy.deepcopy(_parse_block(m.group(1)))
    for required in ("id", "title", "type", "status"):
        if required not in data:
            raise SystemExit(f"{path}: frontmatter missing required field '{required}'")
    kind = doc_kind(path)
    if data["type"] != KIND_TYPE[kind]:
        raise SystemExit(f"{path}: type '{data['type']}' doesn't match its location (expected '{KIND_TYPE[kind]}')")
    if data["status"] not in VALID_STATUS[kind]:
        raise SystemExit(f"{path}: status '{data['status']}' isn't valid for type: {data['type']} here (expected one of {sorted(VALID_STATUS[kind])})")
    if kind == "adr-revision":
        _validate_revision(path, data)
    elif kind == "project":
        _validate_project(path, data)
    elif kind == "exploration":
        _validate_exploration(path, data)
    return data


def is_template(name: str) -> bool:
    """TEMPLATE.md, or a variant of it such as TEMPLATE-light.md."""
    return name == "TEMPLATE.md" or (name.startswith("TEMPLATE-") and name.endswith(".md"))


def docs_in(dir_path: Path) -> list[Path]:
    return sorted(p for p in dir_path.glob("*.md") if p.name != "README.md" and not is_template(p.name))


@dataclass(frozen=True)
class Revision:
    path: Path
    number: int  # the generation
    fm: dict

    @property
    def status(self) -> str:
        return self.fm["status"]

    @property
    def label(self) -> str:
        return str(self.number)

    @property
    def weight(self) -> str:
        return self.fm.get("weight", "full")


@dataclass(frozen=True)
class Lineage:
    number: str
    dir: Path  # the lineage's directory, or its file for the flat form
    revisions: tuple[Revision, ...]  # the flat form has the file, then its pending copy if there is one

    @property
    def flat(self) -> bool:
        return self.dir.is_file()

    @property
    def slug(self) -> str:
        return self.dir.stem if self.flat else self.dir.name

    def pin(self, ref: str | None) -> Revision | None:
        """The revision a pin names: the file as it stands for a bare pin, the pending copy for `next`, a generation for `N`."""
        if ref is None:
            return self.current()
        if ref == "next":
            pending = self.pending_successors()
            return pending[0] if pending else None
        return self.get(int(ref))

    @property
    def id(self) -> str:
        return f"ADR-{self.number}"

    def get(self, ref: object) -> Revision | None:
        label = ref_label(ref)
        return next((r for r in self.revisions if r.label == label), None) if label is not None else None

    def current(self) -> Revision:
        """The revision a reader should treat as this problem's solution:
        the accepted (or retired) one, else the newest one still being
        worked, else the newest of whatever remains.
        """
        if self.flat:
            return self.revisions[0]
        for statuses in (("accepted", "retired"), ("working", "approved")):
            matching = [r for r in self.revisions if r.status in statuses]
            if matching:
                return matching[-1]
        return self.revisions[-1]

    def pending_successors(self) -> list[Revision]:
        current = self.current()
        return [r for r in self.revisions if r.number > current.number and r.status in ("working", "approved")]


def _read_lineages(root: Path) -> list[Lineage]:
    decisions = root / "docs" / "decisions"
    if not decisions.is_dir():
        return []
    lineages = []
    lineages.extend(_read_flat_lineages(decisions))
    for lineage_dir in sorted(p for p in decisions.iterdir() if p.is_dir() and LINEAGE_DIR_RE.match(p.name)):
        revisions = []
        for f in lineage_dir.glob("*.md"):
            m = REVISION_FILE_RE.match(f.name)
            if not m:
                raise SystemExit(f"{f}: lineage directories hold only revision-NNN.md files")
            revisions.append(Revision(f, int(m.group(1)), read_frontmatter(f)))
        revisions.sort(key=lambda r: r.number)
        if not revisions:
            raise SystemExit(f"{lineage_dir}: lineage directory has no revision files")
        lineages.append(Lineage(lineage_dir.name[:4], lineage_dir, tuple(revisions)))
    return sorted(lineages, key=lambda lineage: (lineage.number, lineage.dir.name))


def _read_flat_lineages(decisions: Path) -> list[Lineage]:
    """The single-file records: each `NNNN-slug.md`, with its pending `NNNN-slug.next.md` copy if there is one."""
    lineages = []
    names = {p.name for p in decisions.glob("*.md")}
    for name in sorted(names):
        m = FLAT_NAME_RE.match(name)
        if not m or is_template(name):
            continue
        if m.group(2):
            if name.replace(".next.md", ".md") not in names:
                raise SystemExit(f"{decisions / name}: a pending copy needs the file it replaces, {name.replace('.next.md', '.md')}")
            continue
        path = decisions / name
        fm = read_frontmatter(path)
        revisions = [Revision(path, fm["revision"], fm)]
        pending = decisions / name.replace(".md", ".next.md")
        if pending.is_file():
            fm = read_frontmatter(pending)
            revisions.append(Revision(pending, fm["revision"], fm))
        lineages.append(Lineage(name[:4], path, tuple(revisions)))
    return lineages


# While a `lineages_loaded_once` block runs, the lineages of each root as first loaded; None otherwise.
_loaded_once: dict[Path, list[Lineage]] | None = None


@contextlib.contextmanager
def lineages_loaded_once() -> Iterator[None]:
    """Within the block `load_lineages` reads each root's tree once and every caller gets that result, for a run that
    asks for the same lineages many times and changes none of them. A load that fails is not kept, so it fails again for
    the next caller, and the scope ends however the block does."""
    global _loaded_once
    if _loaded_once is not None:
        yield
        return
    _loaded_once = {}
    try:
        yield
    finally:
        _loaded_once = None


def load_lineages(root: Path = ROOT) -> list[Lineage]:
    if _loaded_once is None:
        return _read_lineages(root)
    if root not in _loaded_once:
        _loaded_once[root] = _read_lineages(root)
    return list(_loaded_once[root])
