"""How a diagram meets a column narrower than it is: shrunk to its floor, then scrolled, redrawn top down, or shown at its own width."""

from __future__ import annotations

import shutil

import pytest
from doc_site import diagrams, site
from doc_site.diagrams import Drawn
from test_page_style import opened

needs_chrome = pytest.mark.skipif(shutil.which("google-chrome") is None, reason="the pages are measured in the installed Google Chrome")


def svg(width: float) -> str:
    return (
        f'<svg width="100%" style="max-width: {width}px;" viewBox="0 0 {width} 100">'
        f'<rect width="{width}" height="100"/><text y="50" style="font-size:16px">a</text></svg>'
    )


def drawn(width: float, narrow: float | None = None) -> Drawn:
    second = Drawn(svg(narrow), svg(narrow), 16) if narrow else None
    return Drawn(svg(width), svg(width), 16, second)


def build(tree, width: float, narrow: float | None = None) -> dict[str, bytes]:
    (tree / "docs/architecture/flow.md").write_text("# A flow\n\n```mermaid\nflowchart LR\n    a --> b\n```\n", encoding="utf-8")
    return site.build(tree, draw=lambda sources: [drawn(width, narrow) for _ in sources])


@pytest.mark.parametrize(("width", "boxed"), [pytest.param(900.4, True, id="wide"), pytest.param(300, False, id="always-fits")])
def test_only_a_diagram_a_screen_can_shrink_takes_the_box(tree, width, boxed):
    html = build(tree, width)["architecture/flow/index.html"].decode()
    assert ('<label class="zoom"><input type="checkbox"> Full size</label>' in html) is boxed
    assert ("--full:901px" in html) is boxed


@needs_chrome
def test_a_ticked_box_draws_the_diagram_at_its_own_width_and_the_page_does_not_scroll(tree, tmp_path):
    drawing = ".diagram .light svg"
    with opened(build(tree, 900), tmp_path, "architecture/flow/", 390) as page:
        assert page.locator(drawing).bounding_box()["width"] == 675  # its floor: 16px text drawn at 12px
        page.locator(".diagram .zoom").click()
        assert page.locator(drawing).bounding_box()["width"] == 900
        assert page.evaluate("document.documentElement.scrollWidth") <= 390


@needs_chrome
@pytest.mark.parametrize(("width", "shown"), [pytest.param(390, True, id="shrunk"), pytest.param(1280, False, id="whole")])
def test_the_box_shows_only_where_the_diagram_is_shrunk(tree, tmp_path, width, shown):
    with opened(build(tree, 600), tmp_path, "architecture/flow/", width) as page:
        assert page.locator(".diagram .zoom").is_visible() is shown


@needs_chrome
@pytest.mark.parametrize(("viewport", "shown"), [pytest.param(390, "narrow", id="phone"), pytest.param(1280, "written", id="desktop")])
def test_the_top_down_form_takes_over_where_the_written_one_would_be_under_its_floor(tree, tmp_path, viewport, shown):
    with opened(build(tree, 900, narrow=300), tmp_path, "architecture/flow/", viewport) as page:
        assert page.locator(".canvas:not(.narrow)").is_visible() is (shown == "written")
        assert page.locator(".canvas.narrow").is_visible() is (shown == "narrow")
        # the desktop column is still under the drawing's own width, so there the box has something to enlarge
        assert page.locator(".diagram .zoom").is_visible() is (shown == "written")


@needs_chrome
def test_a_drawing_wider_than_the_phone_at_its_floor_scrolls_in_its_frame_alone(tree, tmp_path):
    with opened(build(tree, 900), tmp_path, "architecture/flow/", 390) as page:
        frame = page.locator(".canvas")
        assert frame.evaluate("c => c.scrollWidth > c.clientWidth")
        assert page.evaluate("document.documentElement.scrollWidth") <= 390


@pytest.mark.parametrize(
    ("source", "header"),
    [
        pytest.param("flowchart LR\n    a --> b", "flowchart TB", id="left-to-right"),
        pytest.param("graph RL\n    a --> b", "graph TB", id="right-to-left"),
        pytest.param("flowchart TD\n    a --> b", None, id="already-down"),
        pytest.param("sequenceDiagram\n    a->>b: LR", None, id="sequence"),
    ],
)
def test_only_a_flowchart_written_across_is_turned(source, header):
    other = diagrams.turned(source)
    assert (other.splitlines()[0] if other else None) == header


def test_a_turned_flowchart_keeps_the_direction_a_subgraph_asks_for():
    other = diagrams.turned("flowchart LR\n    subgraph s\n        direction LR\n        a\n    end")
    assert other == "flowchart TB\n    subgraph s\n        direction LR\n        a\n    end"


@needs_chrome
def test_a_drawing_keeps_its_top_down_form_only_where_that_is_narrower():
    chain = "flowchart LR\n    a[the first of the steps] --> b[the second of the steps] --> c[the third of the steps]"
    fan = "flowchart LR\n    a --> b & c & d & e & f & g"
    across, wide = diagrams.draw([chain, fan])
    assert across.narrow is not None
    assert diagrams.width_of(across.narrow.light) < diagrams.width_of(across.light)
    assert across.text >= 12
    assert wide.narrow is None
