"""Rules for the fetch host list of ADR 0122: `.claude/fetch-hosts.json` against the repository and the table in
`hosted-sessions.md`. Pure functions returning strings, used by check_doc_drift.py.

Each host names the component it documents as `app:<name>` (a key of `app_catalog`), `role:<name>` (a directory under
`ansible/roles/`) or `path:<repo path>` (a file or directory that exists), so a removed component fails here and forces its host out
in the same change. A tool only a record weighs has no component, so an entry may name that record instead: `decision:ADR-NNNN` for a
decision whose file is `working` or `approved`, or `exploration:<slug>` for an exploration that exists. The entry fails once the record
is accepted, abandoned, retired, superseded or deleted, so the host leaves with the question.

An app with no host is a warning until the file names a host for it or acknowledges it with a reason: a new host widens what the
subagent can read, which is the maintainer's decision. A tree without the list file is not checked; the guard that reads the file
refuses every fetch when it is missing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from utils.app_catalog import CATALOG_RELATIVE, CatalogError, load_catalog

from doc_scripts.doc_frontmatter import load_lineages

HOSTS_RELATIVE = ".claude/fetch-hosts.json"
DOC_RELATIVE = "docs/topics/engineering/hosted-sessions.md"
DOC_SECTION = "Fetching a page"
KINDS = ("app", "role", "path", "decision", "exploration")
# A decision stands while its file is still being decided or built; any other state means the tool is a component, or was dropped.
STANDING = ("working", "approved")

_HOST_RE = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
_CODE_RE = re.compile(r"`([^`]+)`")


def _record_error(root: Path, kind: str, name: str, reference: str) -> str | None:
    """Why a candidate entry names no record that stands, or None when it does."""
    if kind == "exploration":
        return (
            None
            if (root / "docs/explorations" / f"{name}.md").is_file()
            else f"`for` is {reference}, and no such exploration exists, so the host leaves with it"
        )
    lineages = {lineage.id: lineage for lineage in load_lineages(root)}
    if name not in lineages:
        return f"`for` is {reference}, and no decision has that number"
    status = lineages[name].current().status
    if status in STANDING:
        return None
    return f"`for` is {reference}, which is {status}: the host leaves with the question, so name the component it became or remove the entry"


def _reference_error(root: Path, reference: object, catalog: dict[str, object]) -> str | None:
    """Why `reference` names no component or standing record, or None when it does."""
    kind, _, name = reference.partition(":") if isinstance(reference, str) else ("", "", "")
    if kind not in KINDS or not name:
        return f"`for` is {reference!r}, not `app:<name>`, `role:<name>`, `path:<path>`, `decision:ADR-<number>` or `exploration:<slug>`"
    if kind in ("decision", "exploration"):
        return _record_error(root, kind, name, reference)
    if kind == "app":
        return None if name in catalog else f"`for` is {reference}, and `app_catalog` has no app of that name"
    if kind == "role":
        return None if (root / "ansible/roles" / name).is_dir() else f"`for` is {reference}, and `ansible/roles/{name}` does not exist"
    if name.startswith("/") or ".." in Path(name).parts:
        return f"`for` is {reference}, which is not a path inside the repository"
    return None if (root / name).exists() else f"`for` is {reference}, and that path does not exist"


def _table_hosts(root: Path) -> set[str] | None:
    """The hosts in the first column of the table under `## Fetching a page`, or None when the doc or its section is missing."""
    doc = root / DOC_RELATIVE
    if not doc.is_file():
        return None
    lines = doc.read_text(encoding="utf-8").splitlines()
    try:
        start = lines.index(f"## {DOC_SECTION}") + 1
    except ValueError:
        return None
    hosts: set[str] = set()
    for line in lines[start:]:
        if line.startswith("## "):
            break
        if line.startswith("|"):
            hosts.update(token for token in _CODE_RE.findall(line.split("|")[1]) if _HOST_RE.fullmatch(token))
    return hosts


def _load(root: Path) -> tuple[dict, dict[str, object]] | str | None:
    """The parsed list and the catalog, a reason either cannot be read, or None when the tree has no list."""
    path = root / HOSTS_RELATIVE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return f"{HOSTS_RELATIVE} is not valid JSON: {exc}"
    if not isinstance(data, dict) or not isinstance(data.get("hosts"), list):
        return f"{HOSTS_RELATIVE} has no `hosts` list"
    try:
        catalog = load_catalog(root / CATALOG_RELATIVE)
    except CatalogError as exc:
        return str(exc)
    return data, catalog


def fetch_host_errors(root: Path) -> list[str]:
    """What is wrong with the list: an entry that is malformed or names no component, a host repeated or in a form the guard would not match,
    an acknowledgement of an app that is gone, covered or unexplained, and a host that the table in `hosted-sessions.md` lacks or adds."""
    loaded = _load(root)
    if loaded is None:
        return []
    if isinstance(loaded, str):
        return [loaded]
    data, catalog = loaded
    errors: list[str] = []
    seen: set[str] = set()
    covered: set[str] = set()
    for entry in data["hosts"]:
        host = entry.get("host") if isinstance(entry, dict) else None
        if not isinstance(host, str) or not _HOST_RE.fullmatch(host):
            errors.append(f"{HOSTS_RELATIVE}: {entry!r} has no host in the form `docs.example.com`: lowercase, no wildcard, no path")
            continue
        if host in seen:
            errors.append(f"{HOSTS_RELATIVE}: {host} is listed twice")
        seen.add(host)
        if (reason := _reference_error(root, entry.get("for"), catalog)) is not None:
            errors.append(f"{HOSTS_RELATIVE}: {host}: {reason}")
        elif entry["for"].startswith("app:"):
            covered.add(entry["for"].removeprefix("app:"))
        prefix = entry.get("path_prefix", "/")
        if not isinstance(prefix, str) or not prefix.startswith("/") or not prefix.endswith("/"):
            errors.append(f"{HOSTS_RELATIVE}: {host}: `path_prefix` is {prefix!r}, not a path that starts and ends with `/`")
    for item in data.get("acknowledged", []):
        app = item.get("app") if isinstance(item, dict) else None
        if app not in catalog:
            errors.append(f"{HOSTS_RELATIVE}: acknowledges {app!r}, and `app_catalog` has no app of that name")
        elif app in covered:
            errors.append(f"{HOSTS_RELATIVE}: {app} has a host and is also acknowledged")
        if not (isinstance(item, dict) and isinstance(item.get("reason"), str) and item["reason"].strip()):
            errors.append(f"{HOSTS_RELATIVE}: the acknowledgement of {app!r} has no reason")
    shown = _table_hosts(root)
    if shown is None:
        errors.append(f"{DOC_RELATIVE} has no `## {DOC_SECTION}` section with the host table")
    else:
        errors.extend(f"{DOC_RELATIVE}: the table lacks {host}, which {HOSTS_RELATIVE} lists" for host in sorted(seen - shown))
        errors.extend(f"{DOC_RELATIVE}: the table names {host}, which {HOSTS_RELATIVE} does not list" for host in sorted(shown - seen))
    return errors


def fetch_host_warnings(root: Path) -> list[str]:
    """Each app in `app_catalog` that has no host and is not acknowledged. Advisory: what a change that adds an app is read against."""
    loaded = _load(root)
    if loaded is None or isinstance(loaded, str):
        return []
    data, catalog = loaded
    named = {entry["for"].removeprefix("app:") for entry in data["hosts"] if isinstance(entry, dict) and str(entry.get("for")).startswith("app:")}
    named |= {item["app"] for item in data.get("acknowledged", []) if isinstance(item, dict) and "app" in item}
    return [
        f"{HOSTS_RELATIVE}: the app {app} has no fetch host and is not acknowledged; name its documentation host or acknowledge it with a reason"
        for app in sorted(set(catalog) - named)
    ]
