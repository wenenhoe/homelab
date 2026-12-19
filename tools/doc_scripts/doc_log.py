"""The revision log of a single-file decision record (ADR 0037 revision 9): the `## Revision log` table that is the
file's last section, one row per revision, newest first. Pure functions, shared by doc_graph.py and the generators.

The columns are `Rev`, `Accepted`, `What changed` and `Why`. A cell is one sentence, so a row reads in one line and the
generated History view can show it as written.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LOG_HEADING = "## Revision log"
COLUMNS = ("Rev", "Accepted", "What changed", "Why")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SECTION_RE = re.compile(r"^## .*$", re.MULTILINE)
# A cell cannot hold a pipe or a line break; a row that needs either is a paragraph, which belongs in the commit message.
_SEPARATOR_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")


@dataclass(frozen=True)
class LogRow:
    revision: int
    accepted: str
    changed: str
    why: str


def log_text(body: str) -> str | None:
    """The text under `## Revision log` up to the next `## ` heading, or None when the file has no such section."""
    start = re.search(rf"^{re.escape(LOG_HEADING)}[ \t]*$", body, re.MULTILINE)
    if start is None:
        return None
    rest = body[start.end() :]
    following = _SECTION_RE.search(rest)
    return rest[: following.start()] if following else rest


def sections_after_log(body: str) -> list[str]:
    """The `## ` headings that come after the log: the log is the last section, so there are none."""
    start = re.search(rf"^{re.escape(LOG_HEADING)}[ \t]*$", body, re.MULTILINE)
    if start is None:
        return []
    return [m.group(0) for m in _SECTION_RE.finditer(body[start.end() :])]


def parse_log(body: str) -> tuple[list[LogRow], list[str]]:
    """The rows of the log of a file's body, and what is wrong with the table's shape."""
    text = log_text(body)
    if text is None:
        return [], [f"has no '{LOG_HEADING}' section"]
    errors: list[str] = []
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    while lines and not lines[0].startswith("|"):
        lines.pop(0)  # the sentence that introduces the table
    if not lines:
        return [], [f"'{LOG_HEADING}' has no table"]
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    if tuple(header) != COLUMNS:
        errors.append(f"'{LOG_HEADING}' columns are {', '.join(header)}; they are {', '.join(COLUMNS)}")
    if len(lines) < 2 or not _SEPARATOR_RE.match(lines[1]):
        errors.append(f"'{LOG_HEADING}' needs the table's separator line under its header")
    rows: list[LogRow] = []
    for line in lines[2:]:
        if not line.startswith("|"):
            errors.append(f"'{LOG_HEADING}' holds a line that is not a table row: {line[:40]!r}")
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != len(COLUMNS):
            errors.append(f"'{LOG_HEADING}' row {cells[0] if cells else '?'} has {len(cells)} cells, not {len(COLUMNS)}")
            continue
        if not cells[0].isdigit():
            errors.append(f"'{LOG_HEADING}' row has a Rev that is not a whole number: {cells[0]!r}")
            continue
        rows.append(LogRow(int(cells[0]), cells[1], cells[2], cells[3]))
    return rows, errors


def log_errors(body: str, revision: int, status: str, pending: bool = False) -> list[str]:
    """What is wrong with a file's log, given the file's `revision`, its `status` and whether it is a pending copy.

    The rows run from `revision` down to 0 with no gap. Every row below the file's own was accepted, so has a date, and says why it
    replaced the one before it. The file's own row has a date once the file is `accepted`, and none while it is a draft or a pending copy.
    """
    rows, errors = parse_log(body)
    if not rows and errors:
        return errors  # no table to judge
    errors.extend(f"has a '{heading}' section after the log, which is the file's last" for heading in sections_after_log(body))
    numbers = [row.revision for row in rows]
    if numbers != list(range(revision, -1, -1)):
        errors.append(f"the '{LOG_HEADING}' rows are {numbers}; they run from the file's revision {revision} down to 0, newest first")
        return errors
    for row in rows:
        own = row.revision == revision
        if row.accepted and not _DATE_RE.match(row.accepted):
            errors.append(f"revision {row.revision} of the log has Accepted {row.accepted!r}, not a date like 2026-12-05")
        if not own and not row.accepted:
            errors.append(f"revision {row.revision} of the log has no Accepted date, but a later revision replaced it")
        if own and status == "accepted" and not pending and not row.accepted:
            errors.append(f"revision {row.revision} is accepted but its log row has no Accepted date")
        if own and (pending or status in ("working", "approved")) and row.accepted:
            errors.append(f"revision {row.revision} is not accepted yet, so its log row has no Accepted date")
        if not row.changed:
            errors.append(f"revision {row.revision} of the log says nothing in What changed")
        if row.revision > 0 and not row.why:
            errors.append(f"revision {row.revision} of the log has no Why; say the reason is not recorded when it is not")
    return errors
