"""Rows a narrow screen closes to their telling columns: what the build marks, and what a reader sees and can open."""

from __future__ import annotations

import shutil

import pytest
from doc_scripts.view_model import Table
from doc_site import site
from doc_site.site import _table
from test_page_style import drawn, opened

AT_REST = ("App", "Routes", "Backup", "Record", "Tier")
APPS = Table(
    ("App", "Hosts", "Volumes", "Routes", "Backup", "Record", "Tier"),
    (":---",) * 7,
    (("`one`", "services", "`data`", "`a` (Tinyauth), `b` (no Tinyauth)", "data at `30 4 * * *`", "—", "2"),),
)


def test_a_long_cell_of_a_closed_row_has_a_short_form_beside_the_whole_text():
    html = _table(APPS, lambda target: target, at_rest=AT_REST)
    assert '<table class="closes columns">' in html
    for header, short in (("Routes", "2"), ("Backup", "✓"), ("Record", "—")):
        assert f'data-label="{header}" data-short="{short}"><span class="full">' in html, header
    assert "30 4 * * *" in html


def test_a_table_that_lacks_a_column_of_the_closed_row_does_not_close():
    html = _table(Table(("App", "Tier"), (":---",) * 2, (("`one`", "2"),)), lambda target: target, at_rest=AT_REST)
    assert "closes" not in html and "rest" not in html


def test_the_decision_index_closes_its_rows_and_the_planning_page_does_not(tree):
    files = site.build(tree, draw=drawn)
    assert '<table class="closes">' in files["decision-index/index.html"].decode()
    assert "closes" not in files["project-planning/index.html"].decode()


chrome = pytest.mark.skipif(shutil.which("google-chrome") is None, reason="the pages are measured in the installed Google Chrome")

# The cells of the first row of the first topic that take room, each by its column's name, the button's by its class.
CELLS = (
    "() => [...document.querySelector('.tab > .panel table.closes tbody tr').cells]"
    ".filter((c) => c.getClientRects().length).map((c) => c.dataset.label || c.className)"
)


@chrome
def test_a_phone_closes_a_row_until_its_button_opens_it(tree, tmp_path):
    with opened(site.build(tree, draw=drawn), tmp_path, "decision-index/", 390) as page:
        assert sorted(page.evaluate(CELLS)) == ["ADR", "Decision", "Status", "more"]
        button = page.locator(".tab > .panel table.closes tbody tr td.more button").first
        button.click()
        assert "Problem" in page.evaluate(CELLS) and button.get_attribute("aria-expanded") == "true"
        button.click()
        assert "Problem" not in page.evaluate(CELLS)


@chrome
def test_a_wide_screen_shows_every_column_and_no_button(tree, tmp_path):
    with opened(site.build(tree, draw=drawn), tmp_path, "decision-index/", 1280) as page:
        shown = page.evaluate(CELLS)
        assert "Problem" in shown and "more" not in shown


@chrome
def test_without_the_script_a_phone_shows_whole_cards(tree, tmp_path):
    files = site.build(tree, draw=drawn)
    files = {name: b"" if name.endswith(".js") else content for name, content in files.items()}
    with opened(files, tmp_path, "decision-index/", 390) as page:
        assert "Problem" in page.evaluate(CELLS) and "more" not in page.evaluate(CELLS)


@chrome
def test_filtering_hides_a_closed_row_that_does_not_match(tree, tmp_path):
    with opened(site.build(tree, draw=drawn), tmp_path, "decision-index/", 390) as page:
        page.fill("#q", "no row says this")
        assert page.evaluate("[...document.querySelectorAll('table.closes tbody tr')].every((r) => !r.getClientRects().length)")
