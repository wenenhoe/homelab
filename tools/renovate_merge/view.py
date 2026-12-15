"""How a summary reads on a terminal: a one-line-per-pull-request overview, and one pull request's notes with the lines that matched marked in place.

The notes are upstream text that anyone who publishes a release can write, so everything taken from a pull request is stripped of terminal
control sequences before it is printed: only the colour this module adds reaches the terminal.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime

from land_series.console import BOLD, DIM, GREEN, RED, RESET, YELLOW

from renovate_merge.flags import LEVEL_BREAKING, LEVEL_NONE, LEVEL_NOTABLE, MAX_LINE
from renovate_merge.report import DEFAULT_NOTES_CHARACTERS, PACKAGE_START_RE, clip

LEVEL_COLOUR = {LEVEL_BREAKING: RED, LEVEL_NOTABLE: YELLOW, LEVEL_NONE: GREEN}
MARK = ">"
CONTEXT_LINES = 1
MAX_UPDATES_SHOWN = 3

# A CSI or OSC sequence, any other escape, then every control character but a newline and a tab, and the bidirectional overrides that reorder text.
CONTROL_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b.?|[\x00-\x08\x0b-\x1f\x7f-\x9f‪-‮⁦-⁩]")
PACKAGE_NAME_RE = re.compile(r"^\*\*(.+)\*\*$")


class ViewError(Exception):
    """The summary has nothing to show for what was asked."""


def clean(text: str) -> str:
    """`text` without terminal control sequences, so upstream text cannot move the cursor, change a title or hide what is printed after it."""
    return CONTROL_RE.sub("", text)


class Painter:
    """Wraps text in colour codes when `colour` is set, and returns it unchanged otherwise."""

    def __init__(self, colour: bool) -> None:
        self.colour = colour

    def __call__(self, text: str, *codes: str) -> str:
        return f"{''.join(codes)}{text}{RESET}" if self.colour and codes else text


def _change(update: Mapping[str, str]) -> str:
    return f"{clean(update['name'])} {clean(update['old'])} → {clean(update['new'])}"


def _what(record: Mapping) -> str:
    """The updates of a pull request as one cell: the first few, then a count; its title when it shows none."""
    updates = record["updates"]
    if not updates:
        return clean(record["title"])
    shown = ", ".join(_change(update) for update in updates[:MAX_UPDATES_SHOWN])
    return shown + (f" (+{len(updates) - MAX_UPDATES_SHOWN} more)" if len(updates) > MAX_UPDATES_SHOWN else "")


def _tags(record: Mapping) -> list[str]:
    """What the pull request is already subject to besides its level, as the summary recorded it."""
    found = ["auto-merge"] if record.get("auto_merge") else []
    found += ["held"] if "needs-manual-review" in record.get("labels", []) else []
    return found + (["acknowledged"] if record.get("acknowledged") else [])


def overview(records: Sequence[Mapping], base: str, now: datetime, paint: Painter, summary_path: str) -> list[str]:
    """One line per pull request, most severe first, then where the full notes are and how to read one."""
    order = (LEVEL_BREAKING, LEVEL_NOTABLE, LEVEL_NONE)
    ordered = sorted(records, key=lambda record: (order.index(record["level"]), record["number"]))
    rows = [
        (
            f"#{record['number']}",
            record["level"],
            _what(record),
            ", ".join(sorted({flag["category"] for flag in record["flags"]})),
        )
        for record in ordered
    ]
    marks = [" ".join(_tags(record)) for record in ordered]
    widths = [max((len(row[column]) for row in rows), default=0) for column in range(3)]
    lines = [paint(f"{len(records)} Renovate pull requests into {base}", BOLD) + paint(f"  read {now:%Y-%m-%d %H:%M} UTC", DIM), ""]
    tag_width = max(map(len, marks), default=0)
    for (number, level, what, categories), mark in zip(rows, marks, strict=True):
        cells = [paint(f"{number:<{widths[0]}}", BOLD), paint(f"{level:<{widths[1]}}", LEVEL_COLOUR[level]), f"{what:<{widths[2]}}"]
        cells += [paint(f"{mark:<{tag_width}}", BOLD)] if tag_width else []
        cells.append(paint(categories, DIM))
        lines.append("  ".join(cells).rstrip())
    lines += [
        "",
        paint(f"Full notes: {summary_path}", DIM),
        paint("Read one with `renovate_merge show NUMBER` (add --flagged for the matched lines only). A level is a word search, not a verdict.", DIM),
        paint("`renovate_merge ack NUMBER` marks one you have read, so `merge` includes it; auto-merge ones are left to GitHub.", DIM),
    ]
    return lines


def _normal(line: str) -> str:
    return " ".join(line.split())


def _flag_categories(flags: Sequence[Mapping[str, str]]) -> dict[str, list[str]]:
    """The categories each matched line was flagged for, keyed by the line as the scan wrote it."""
    found: dict[str, list[str]] = {}
    for flag in flags:
        found.setdefault(flag["line"], []).append(flag["category"])
    return found


def _categories_of(line: str, flagged: Mapping[str, list[str]]) -> list[str]:
    normal = _normal(line)
    return flagged.get(normal) or (flagged.get(f"{normal[: MAX_LINE - 1]}…") if len(normal) > MAX_LINE else None) or []


def _package_blocks(notes: str) -> list[tuple[str, str]]:
    """(package name, its notes) for each package; the notes of a pull request that names none are one block with an empty name."""
    blocks = [block.strip() for block in PACKAGE_START_RE.split(notes) if block.strip()]
    named = []
    for block in blocks:
        first, _, rest = block.partition("\n")
        match = PACKAGE_NAME_RE.match(first.strip())
        named.append((match.group(1), rest.strip()) if match else ("", block))
    return named


def _mark_block(text: str, flagged: Mapping[str, list[str]], paint: Painter, only_flagged: bool) -> list[str]:
    """The lines of one package's notes, each matched one marked with its categories; with `only_flagged` only those, with a line of context."""
    lines = text.splitlines()
    hits = [index for index, line in enumerate(lines) if _categories_of(line, flagged)]
    keep = {near for index in hits for near in range(index - CONTEXT_LINES, index + CONTEXT_LINES + 1)} if only_flagged else set(range(len(lines)))
    shown: list[str] = []
    previous = -1
    for index in sorted(keep):
        if not 0 <= index < len(lines):
            continue
        if only_flagged and previous >= 0 and index > previous + 1:
            shown.append(paint("  …", DIM))
        categories = _categories_of(lines[index], flagged)
        if categories:
            shown.append(paint(f"{MARK} {lines[index]}", BOLD, YELLOW) + paint(f"   [{', '.join(categories)}]", DIM))
        elif lines[index].strip():
            shown.append(f"  {lines[index]}")
        previous = index
    return shown


def render(
    record: Mapping, paint: Painter, package: str = "", only_flagged: bool = False, full: bool = False, limit: int = DEFAULT_NOTES_CHARACTERS
) -> list[str]:
    """One pull request: what it updates, then its release notes by package, matched lines marked where they are."""
    if "notes" not in record:
        raise ViewError("this summary holds no release notes (it was written by an older version); run `summary` again")
    level = record["level"]
    where = f"{clean(record['url'])} · head {record['head_sha'][:7]}"
    tags = "".join(f"  {tag}" for tag in _tags(record))
    lines = [paint(f"#{record['number']}  {clean(record['title'])}", BOLD), f"{paint(level, LEVEL_COLOUR[level])}{tags}  {paint(where, DIM)}", ""]
    kinds = [(_change(update), f"({update['kind']})") for update in record["updates"]]
    lines += [f"  {change}  {paint(kind, DIM)}" for change, kind in kinds] or ["  no version change in the table"]
    notes = clean(record["notes"])
    if not notes:
        return [*lines, "", "No release notes in the description (a pin, a digest or a lockfile update)."]
    flagged = _flag_categories([{"category": clean(flag["category"]), "line": clean(flag["line"])} for flag in record["flags"]])
    blocks = [(name, text) for name, text in _package_blocks(notes) if package.lower() in name.lower()]
    if not blocks:
        known = ", ".join(name for name, _ in _package_blocks(notes) if name) or "none named"
        raise ViewError(f"#{record['number']} has no package matching {package!r}; its packages: {known}")
    matched = False
    for name, text in blocks:
        shown, cut = (text, False) if full else clip(text, limit)
        body = _mark_block(shown, flagged, paint, only_flagged)
        if only_flagged and not body:
            continue
        matched = True
        lines += ["", paint(name or "Release notes", BOLD)]
        lines += body
        if cut:
            lines.append(paint("  (cut; use --full for all of it)", DIM))
    if only_flagged and not matched:
        lines += ["", "No line matched."]
    return lines
