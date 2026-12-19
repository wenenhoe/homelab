"""Builders for throwaway docs/ trees used by the doc-tooling tests.
Real frontmatter, real files on disk - the code under test reads paths,
so nothing here is mocked.
"""

from __future__ import annotations

import contextlib
import io
import subprocess
from pathlib import Path
from types import ModuleType

import yaml


def write_doc(root: Path, rel: str, fm: dict, body: str = "# Title\n") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{yaml.safe_dump(fm, sort_keys=False)}---\n\n{body}", encoding="utf-8")
    return path


def revision(root: Path, lineage: str, number: int, body: str | None = None, **overrides) -> Path:
    """A revision of the lineage `lineage` (e.g. '0013-secret-storage') as the file a record has: the file itself, or, for a `working` or `approved`
    revision after the first, its pending copy."""
    for gone in ("supersedes", "superseded_by"):
        overrides.pop(gone, None)
    status = overrides.get("status", "working")
    pending = number > 0 and status in ("working", "approved")
    if body is not None and "## Revision log" not in body:
        body = body.rstrip("\n") + "\n\n" + log_table(number, accepted=status == "accepted" and not pending)
    return record(root, lineage, number, body, pending=pending, **{"status": status, **overrides})


def log_table(revision_no: int, accepted: bool = True) -> str:
    """The `## Revision log` of a record at `revision_no`: a row per revision, newest first, every one dated but the file's own unless `accepted`."""
    rows = [
        f"| {n} | {f'2026-01-{n + 1:02d}' if n < revision_no or accepted else ''} | What changed in {n} | {'' if n == 0 else f'Why {n}'} |"
        for n in range(revision_no, -1, -1)
    ]
    return "## Revision log\n\n| Rev | Accepted | What changed | Why |\n| :--- | :--- | :--- | :--- |\n" + "\n".join(rows) + "\n"


def record(root: Path, slug: str, revision_no: int = 0, body: str | None = None, pending: bool = False, **overrides) -> Path:
    """A single-file record `docs/decisions/<slug>.md`, or its pending copy `<slug>.next.md`. `slug` is e.g. '0013-secret-storage'."""
    status = overrides.get("status", "working" if pending else "accepted")
    fm = {
        "id": f"ADR-{slug[:4]}",
        "revision": revision_no,
        "type": "adr",
        "title": "Secret storage",
        "short": slug,
        "solution": f"Solution {revision_no}",
        "summary": "Where secrets live.",
        "topic": "secrets-store",
        "status": status,
    }
    fm.update(overrides)
    if body is None:
        body = f"# {slug[:4]}. {fm['title']}\n\n## Problem\n\nWhat has to be true.\n\n## Decision\n\nThe answer.\n\n" + log_table(
            revision_no, accepted=fm["status"] == "accepted" and not pending
        )
    return write_doc(root, f"docs/decisions/{slug}{'.next' if pending else ''}.md", fm, body)


def project(root: Path, name: str, **overrides) -> Path:
    fm = {"id": f"PROJ-{name}", "title": name, "type": "project", "status": "not-started", "summary": f"{name} summary"}
    fm.update(overrides)
    return write_doc(root, f"docs/projects/{name}.md", fm)


def assert_one_error(errors: list[str], *fragments: str) -> None:
    assert len(errors) == 1, errors
    for fragment in fragments:
        assert fragment in errors[0], f"{fragment!r} not in {errors[0]!r}"


class GitRepo:
    """A throwaway git repository at `root`, and the CLI under test run against it."""

    def __init__(self, root: Path, cli: ModuleType) -> None:
        self.root = root
        self.cli = cli

    def git(self, *args: str) -> str:
        cmd = ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t.t", "-c", "commit.gpgsign=false", *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def branch(self, name: str = "feature") -> None:
        self.git("checkout", "-q", "-b", name)

    def run_cli(self, *args: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.cli.main([*args, "--root", str(self.root)])
        return code, out.getvalue() + err.getvalue()

    def pr(self) -> tuple[int, str]:
        return self.run_cli("--base", "main", "--head", "feature")
