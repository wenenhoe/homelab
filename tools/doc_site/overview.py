"""The planning page on a small screen: what is in progress or can start, each initiative in one row that opens, and the decisions that hold
the most back. The stylesheet shows it only on a narrow screen; its folds are open in the markup, and the script closes them."""

from __future__ import annotations

import html

from doc_scripts.view_model import Plan, PlanItem

from doc_site.markup import Resolver

# The roadmap's columns, each with the class that draws its dot and the word that says it.
STATES = {"In progress": ("go", "in progress"), "Startable": ("next", "startable"), "Waiting": ("wait", "waiting")}


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def _dot(column: str) -> str:
    return f'<i class="dot {STATES[column][0]}" aria-hidden="true"></i>'


def _row(href: str, resolve: Resolver, dot: str, name: str, note: str, count: str) -> str:
    small = f"<small>{_escape(note)}</small>" if note else ""
    badge = f'<span class="count">{_escape(count)}</span>' if count else ""
    return f'<li><a href="{html.escape(resolve(href), quote=True)}">{dot}<span class="name">{_escape(name)}{small}</span>{badge}</a></li>'


def _project(item: PlanItem, resolve: Resolver, note: str) -> str:
    said = f'<span class="said">{STATES[item.column][1]}: </span>'
    count = f"unblocks {item.unblocks}" if item.unblocks else ""
    return _row(item.target, resolve, _dot(item.column) + said, item.name, note, count)


def _reason(item: PlanItem) -> str:
    """The first thing a waiting project waits for, and how many more there are."""
    if not item.stops:
        return ""
    return item.stops[0] + (f" +{len(item.stops) - 1}" if len(item.stops) > 1 else "")


def _tally(items: tuple[PlanItem, ...]) -> list[tuple[str, int]]:
    return [(column, sum(item.column == column for item in items)) for column in STATES]


def _heading(text: str) -> str:
    # Not an `h2`: every heading has an anchor a link can name, and these are shown on a narrow screen only.
    return f'<p class="ov-head" role="heading" aria-level="2">{text}</p>'


def render(plan: Plan, resolve: Resolver) -> str:
    everything = tuple(item for _, items in plan.initiatives for item in items)
    key = "".join(f"<span>{_dot(column)}{count} {STATES[column][1]}</span>" for column, count in _tally(everything))
    # What can start comes before what has started: it is the shorter list, and the one that waits for a choice.
    now = []
    for column in ("Startable", "In progress"):
        for initiative, items in plan.initiatives:
            where = "" if initiative.startswith("(") else initiative
            if column == "Startable":
                where = " \u00b7 ".join(part for part in (where, "can start") if part)
            now += [_project(item, resolve, where) for item in items if item.column == column]
    initiatives = []
    for initiative, items in plan.initiatives:
        dots = "".join(_dot(item.column) for item in items)
        said = ", ".join(f"{count} {STATES[column][1]}" for column, count in _tally(items) if count)
        rows = "".join(_project(item, resolve, _reason(item)) for item in items)
        initiatives.append(
            f'<details class="init" open><summary><span class="name">{_escape(initiative)}</span>'
            f'<span class="dots">{dots}<span class="said">{said}</span></span></summary><ul>{rows}</ul></details>'
        )
    parts = [
        f'<p class="ov-key">{key}</p>',
        _heading("Now"),
        f"<ul>{''.join(now)}</ul>" if now else '<p class="note">Nothing is in progress or startable.</p>',
        _heading("Initiatives, in roadmap order"),
        *initiatives,
    ]
    if plan.holds:
        rows = "".join(_row(hold.target, resolve, "", f"ADR {hold.number}", hold.short, f"holds {hold.projects}") for hold in plan.holds)
        parts += [_heading("Decisions holding the most work"), f"<ul>{rows}</ul>"]
    return f'<div class="overview">{"".join(parts)}</div>'
