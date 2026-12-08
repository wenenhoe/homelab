"""Mermaid diagrams drawn to SVG during the build, so no script reaches a reader.

The bundle is the pinned file in `vendor/` (`mermaid.pin`, held by `vendor.py`). It runs in the installed Google Chrome, headless, in a
page that is made from nothing and cannot reach a network, and Mermaid's strict security level makes its own output safe to insert. Every
diagram is drawn twice, in the site's light and dark colours, and the page shows the one the reader's system asks for. A flowchart written
left to right is also drawn top down, for a column the written form does not fit. One browser draws all of a build's diagrams, so the cost
is the start of Chrome and the drawing itself.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from doc_site import vendor

BUNDLE = vendor.VENDOR / "mermaid.min.js"
# Arial or a face of its widths: a label's box is measured on the machine that builds, and a reader's wider face would be cut off in it.
FONT = "Arial, 'Liberation Sans', Helvetica, sans-serif"


def _colours(background: str, panel: str, surface: str, text: str, line: str, border: str) -> dict[str, str]:
    """Mermaid's theme variables for one of the site's two colour schemes (`assets/site.css` and the base stylesheet)."""
    return {
        "fontFamily": FONT,
        "background": background,
        "primaryColor": surface,
        "primaryTextColor": text,
        "primaryBorderColor": border,
        "secondaryColor": panel,
        "tertiaryColor": panel,
        "tertiaryTextColor": text,
        "lineColor": line,
        "textColor": text,
        "clusterBkg": panel,
        "clusterBorder": border,
        "edgeLabelBackground": background,
        "actorBkg": surface,
        "actorBorder": border,
        "actorLineColor": border,
        "signalColor": line,
        "signalTextColor": text,
        "labelBoxBkgColor": surface,
        "labelBoxBorderColor": border,
        "noteBkgColor": panel,
        "noteBorderColor": border,
        "noteTextColor": text,
    }


THEMES = {
    "light": _colours(background="#ffffff", panel="#f6f7fb", surface="#e8edfb", text="#212121", line="#59636e", border="#7d86a8"),
    "dark": _colours(background="#212121", panel="#2a2a2d", surface="#333a48", text="#dcdcdc", line="#9aa4af", border="#6f7a94"),
}

# The drawing, and the smallest size of any text in it, in the drawing's own units: what the page scales is held to a readable size by it.
DRAW = """
async ([colours, dark, id, code]) => {
  const mermaid = __esbuild_esm_mermaid_nm.mermaid.default;
  mermaid.initialize({startOnLoad: false, securityLevel: 'strict', theme: 'base', themeVariables: {...colours, darkMode: dark},
    fontFamily: colours.fontFamily, suppressErrorRendering: true, handDrawnSeed: 1});
  try {
    const svg = (await mermaid.render(id, code)).svg;
    const holder = document.body.appendChild(document.createElement('div'));
    holder.innerHTML = svg;
    const sizes = [...holder.querySelectorAll('*')]
      .filter((el) => el.tagName !== 'style' && [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()))
      .map((el) => parseFloat(getComputedStyle(el).fontSize));
    holder.remove();
    return {svg, text: sizes.length ? Math.min(...sizes) : 0};
  } catch (error) {
    return {error: String(error && error.message || error)};
  }
}
"""

# The header line of a flowchart written across the page.
ACROSS = re.compile(r"^(\s*(?:flowchart|graph)[ \t]+)(?:LR|RL)\b", re.MULTILINE)
VIEWBOX_WIDTH = re.compile(r'<svg\b[^>]*?\bviewBox="[-\d.]+ [-\d.]+ ([\d.]+) [\d.]+"')
# A top-down form is kept only where it is this much narrower than the written one: less is not worth a second drawing in the page.
NARROWER = 0.85


def turned(source: str) -> str | None:
    """`source` drawn top down, for a flowchart written across; None for any other diagram. Only the header is turned, so a subgraph
    keeps the direction it asks for."""
    changed, count = ACROSS.subn(r"\1TB", source, count=1)
    return changed if count else None


def width_of(svg: str) -> float:
    found = VIEWBOX_WIDTH.search(svg)
    return float(found[1]) if found else 0.0


class DiagramError(ValueError):
    """A diagram Mermaid does not draw."""


@dataclass(frozen=True)
class Drawn:
    light: str
    dark: str
    text: float = 0.0  # the smallest text, in the drawing's units; 0 where there is none or it was not measured
    narrow: Drawn | None = None  # a form for a column the written one does not fit


# What draws a build's diagrams: their sources in, one light and one dark SVG for each out.
Draw = Callable[[list[str]], list[Drawn]]


def skip(sources: list[str]) -> list[Drawn]:
    """Draws nothing, for what reads only the headings of a page."""
    return [Drawn("", "") for _ in sources]


def draw(sources: list[str], bundle: Path = BUNDLE) -> list[Drawn]:
    """Each source drawn in both themes. A diagram that fails raises `DiagramError` naming its position in `sources`."""
    if not sources:
        return []
    errors = vendor.local_errors(pin_path=vendor.MERMAID_PIN)
    if errors:
        raise DiagramError(errors[0])
    from playwright.sync_api import sync_playwright  # imported here: a build with no diagram needs no browser

    from doc_site import chrome

    drawn: list[Drawn] = []
    with sync_playwright() as playwright:
        browser = chrome.launch(playwright)
        try:
            page = browser.new_page(java_script_enabled=True)
            page.route("**/*", lambda route: route.abort())
            page.set_content("<!doctype html><html><body></body></html>")
            page.add_script_tag(content=bundle.read_text(encoding="utf-8"))

            def both(index: int, form: str, source: str) -> Drawn:
                results = {}
                for name, colours in THEMES.items():
                    results[name] = page.evaluate(DRAW, [colours, name == "dark", f"mmd-{index}-{form}{name}", source])
                    if "error" in results[name]:
                        raise DiagramError(f"diagram {index}: {results[name]['error']}")
                return Drawn(results["light"]["svg"], results["dark"]["svg"], results["light"]["text"])

            for index, source in enumerate(sources):
                written = both(index, "", source)
                other = turned(source)
                if other is not None:
                    narrow = both(index, "turned-", other)
                    if width_of(narrow.light) <= NARROWER * width_of(written.light):
                        written = Drawn(written.light, written.dark, written.text, narrow)
                drawn.append(written)
        finally:
            browser.close()
    return drawn
