"""The terminal views of a summary: the overview, one pull request with its matched lines marked, and the text that is never passed on."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from renovate_merge import view

NOW = datetime(2026, 11, 20, 9, 30, tzinfo=UTC)
PLAIN = view.Painter(False)
NOTES = "**example/tool**\n\n## 2.0.0\n\n- BREAKING: the flag was renamed\n- a fix\n- another fix\n- more\n\n**example/other**\n\n- Removed the old option"


def record(number: int = 1, level: str = "none", updates: int = 1, notes: str = NOTES, flags: list[dict[str, str]] | None = None) -> dict:
    return {
        "number": number,
        "title": f"chore(deps): update {number}",
        "url": f"https://example.test/pull/{number}",
        "head_sha": "abcdef1234567",
        "level": level,
        "updates": [{"name": f"pkg{n}", "old": "1.0.0", "new": "2.0.0", "kind": "major"} for n in range(updates)],
        "flags": flags if flags is not None else [{"category": "breaking", "line": "- BREAKING: the flag was renamed"}],
        "notes": notes,
    }


def test_clean_removes_escape_sequences_and_control_characters_but_keeps_newlines_and_tabs() -> None:
    hostile = "a\x1b[31mred\x1b[0m\x1b]0;title\x07b\x00c\r\td\ne‮f"

    assert view.clean(hostile) == "aredbc\td\nef"


def test_the_painter_adds_colour_only_when_it_is_on() -> None:
    assert view.Painter(False)("x", view.BOLD) == "x"
    assert view.Painter(True)("x", view.BOLD) == f"{view.BOLD}x{view.RESET}"


def test_the_overview_lists_the_most_severe_first_with_its_updates_and_categories() -> None:
    records = [record(1, "none", flags=[]), record(2, "breaking", updates=5)]

    lines = view.overview(records, "maintenance", NOW, PLAIN, "/x/summary.md")

    rows = [line for line in lines if line.startswith("#")]
    assert [row.split()[0] for row in rows] == ["#2", "#1"]
    assert "pkg0 1.0.0 → 2.0.0, pkg1 1.0.0 → 2.0.0, pkg2 1.0.0 → 2.0.0 (+2 more)" in rows[0]
    assert rows[0].endswith("breaking")
    assert "Full notes: /x/summary.md" in lines


def test_the_overview_falls_back_to_the_title_when_the_table_shows_no_update() -> None:
    lines = view.overview([record(updates=0)], "maintenance", NOW, PLAIN, "/x")

    assert any("chore(deps): update 1" in line for line in lines)


def test_the_overview_strips_control_sequences_from_what_upstream_wrote() -> None:
    hostile = record(updates=0)
    hostile["title"] = "\x1b[2Jcleared"

    lines = view.overview([hostile], "maintenance", NOW, PLAIN, "/x")

    assert not any("\x1b" in line for line in lines)


def test_a_matched_line_is_marked_with_its_categories_where_it_is() -> None:
    lines = view.render(record(), PLAIN)

    assert "> - BREAKING: the flag was renamed   [breaking]" in lines
    assert "  - a fix" in lines


def test_flagged_shows_only_matched_lines_with_one_line_of_context_and_a_gap_mark_between_groups() -> None:
    notes = "**example/tool**\n\n- BREAKING: one\n- a\n- b\n- c\n- d\n- BREAKING: two"
    flags = [{"category": "breaking", "line": "- BREAKING: one"}, {"category": "breaking", "line": "- BREAKING: two"}]

    lines = view.render(record(notes=notes, flags=flags), PLAIN, only_flagged=True)

    assert lines[lines.index("example/tool") + 1 :] == ["> - BREAKING: one   [breaking]", "  - a", "  …", "  - d", "> - BREAKING: two   [breaking]"]


def test_flagged_says_so_when_no_line_matched() -> None:
    assert view.render(record(flags=[]), PLAIN, only_flagged=True)[-1] == "No line matched."


def test_a_package_is_picked_by_part_of_its_name() -> None:
    lines = view.render(record(flags=[]), PLAIN, package="OTHER")

    assert "example/other" in lines
    assert "example/tool" not in lines


def test_a_package_that_is_not_there_names_the_ones_that_are() -> None:
    with pytest.raises(view.ViewError, match=r"no package matching 'nope'; its packages: example/tool, example/other"):
        view.render(record(), PLAIN, package="nope")


def test_notes_are_cut_per_package_unless_full_is_asked_for() -> None:
    long = f"**example/tool**\n\n{'x' * 400}"

    assert "more characters of this package's notes" in "\n".join(view.render(record(notes=long, flags=[]), PLAIN, limit=100))
    assert "more characters" not in "\n".join(view.render(record(notes=long, flags=[]), PLAIN, full=True, limit=100))


def test_a_pull_request_with_no_notes_says_why() -> None:
    assert view.render(record(notes=""), PLAIN)[-1].startswith("No release notes in the description")


def test_a_summary_from_before_notes_were_kept_says_to_read_again() -> None:
    old = record()
    del old["notes"]

    with pytest.raises(view.ViewError, match="run `summary` again"):
        view.render(old, PLAIN)


def test_the_notes_are_cleaned_before_a_line_is_matched_and_printed() -> None:
    hostile = record(notes="**example/tool**\n\n- BREAKING: \x1b[31mred", flags=[{"category": "breaking", "line": "- BREAKING: red"}])

    lines = view.render(hostile, view.Painter(False))

    assert not any("\x1b" in line for line in lines)
    assert "> - BREAKING: red   [breaking]" in lines
