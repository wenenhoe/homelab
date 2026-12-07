"""The planning page's overview for a narrow screen: what it lists, and what a reader sees of it and of the folded sections."""

from __future__ import annotations

import shutil

import pytest
from _doc_fixtures import project, revision
from doc_scripts.generate_doc_indexes import planning_overview
from doc_site import site
from test_page_style import drawn, opened

PAGE = "project-planning/index.html"


@pytest.fixture
def planned(tree):
    """`base` has a building project, a startable one, and two behind the working decision 0002: one that names it and one that waits on that one."""
    project(tree, "ready", status="not-started", super_project="base")
    project(tree, "held", status="not-started", super_project="base", decision="ADR-0002/0", plan="draft")
    project(tree, "later", status="not-started", super_project="base", depends_on=[{"project": "PROJ-held", "reason": "r"}])
    return tree


def items(tree) -> dict:
    return {item.name: item for _, members in planning_overview(tree).initiatives for item in members}


def test_each_live_project_is_in_its_roadmap_column_with_what_it_waits_for(planned):
    found = items(planned)
    assert {name: item.column for name, item in found.items()} == {
        "one": "In progress",
        "two": "Startable",
        "ready": "Startable",
        "held": "Waiting",
        "later": "Waiting",
    }
    assert found["held"].stops == ("waits on ADR 0002",)
    assert found["later"].stops == ("after held",)
    assert found["held"].unblocks == 1
    assert found["one"].stops == found["ready"].stops == ()


def test_a_decision_holds_the_projects_that_wait_for_it_directly_or_through_a_chain(planned):
    assert [(hold.number, hold.projects) for hold in planning_overview(planned).holds] == [("0002", 2)]


def test_a_decision_no_project_names_is_not_ranked(planned):
    revision(planned, "0003-c", 0, status="working")
    assert "0003" not in [hold.number for hold in planning_overview(planned).holds]


def test_only_the_planning_page_has_an_overview_and_folds(planned):
    files = site.build(planned, draw=drawn)
    page = files[PAGE].decode()
    assert page.count('<div class="overview">') == 1
    assert page.count('<details class="fold view" open>') == 5
    for other in ("decision-index/index.html", "dr-coverage/index.html"):
        assert "overview" not in files[other].decode() and "fold view" not in files[other].decode()


def test_the_overview_links_each_project_to_its_page(planned):
    page = site.build(planned, draw=drawn)[PAGE].decode()
    overview = page[page.index('<div class="overview">') : page.index('<section id="roadmap">')]
    assert 'href="../projects/held/"' in overview
    assert "waits on ADR 0002" in overview


chrome = pytest.mark.skipif(shutil.which("google-chrome") is None, reason="the pages are measured in the installed Google Chrome")

OPEN = "(selector) => [...document.querySelectorAll(selector)].map((d) => d.open)"
SHOWN = "(selector) => document.querySelector(selector).getClientRects().length > 0"


@chrome
def test_a_phone_shows_the_overview_with_everything_else_folded(planned, tmp_path):
    with opened(site.build(planned, draw=drawn), tmp_path, "project-planning/", 390) as page:
        assert page.evaluate(SHOWN, ".overview")
        assert not page.evaluate(SHOWN, ".stats")
        assert not any(page.evaluate(OPEN, "details.view"))
        assert not any(page.evaluate(OPEN, "details.init"))


@chrome
def test_a_wide_screen_shows_the_sections_and_no_overview(planned, tmp_path):
    with opened(site.build(planned, draw=drawn), tmp_path, "project-planning/", 1280) as page:
        assert not page.evaluate(SHOWN, ".overview")
        assert page.evaluate(SHOWN, ".stats")
        assert all(page.evaluate(OPEN, "details.view"))


@chrome
def test_a_link_to_a_section_opens_it_on_a_phone(planned, tmp_path):
    with opened(site.build(planned, draw=drawn), tmp_path, "project-planning/#super-projects", 390) as page:
        assert page.evaluate(OPEN, "details.view") == [False, True, False, False, False]


@chrome
def test_filtering_opens_the_folds_and_clearing_closes_them(planned, tmp_path):
    with opened(site.build(planned, draw=drawn), tmp_path, "project-planning/", 390) as page:
        page.fill("#q", "held")
        assert all(page.evaluate(OPEN, "details.view"))
        page.fill("#q", "")
        assert not any(page.evaluate(OPEN, "details.view"))
