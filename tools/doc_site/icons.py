"""The raster icons and the link-preview image, drawn during the build from `assets/favicon.svg` in the installed Google Chrome.

A phone wants PNGs where a browser tab takes the SVG: iOS reads `apple-touch-icon`, Android reads the manifest's icons, and Telegram and
WhatsApp read `og:image` and take no SVG. A series cannot carry a binary file, so they are drawn here and not committed. The preview's
text is set in the system's sans-serif font, so its pixels differ from one machine to the next.
"""

from __future__ import annotations

import functools
import html
import re
from collections.abc import Callable
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
BLUE = "#0d47a1"
# The favicon's artwork without its rounded square: the house and its two drive bays.
ARTWORK = re.search(r"/>\n(<path.*)</svg>", (ASSETS / "favicon.svg").read_text(encoding="utf-8"), re.S)[1]


def square(size: int, scale: float, rounded: bool) -> str:
    """A square icon. iOS and Android's adaptive icons mask the image themselves and show transparent corners black, so those are
    full-bleed, and the maskable one keeps the artwork inside the 80% circle Android guarantees to show."""
    offset = 16 * (1 - scale)
    radius = 6 if rounded else 0
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 32 32">'
        f'<rect width="32" height="32" rx="{radius}" fill="{BLUE}"/>'
        f'<g transform="translate({offset} {offset}) scale({scale})">{ARTWORK}</g></svg>'
    )


def preview(description: str) -> str:
    """1200 by 630, the size Telegram, WhatsApp and most other link previews show in full."""
    return (
        '<body style="margin:0;width:1200px;height:630px;background:#0d47a1;display:flex;align-items:center;'
        'font-family:system-ui,Helvetica,Arial,sans-serif;color:#fff">'
        f'<div style="margin:0 80px 0 90px">{square(300, 1, True)}</div>'
        '<div><div style="font-size:84px;font-weight:700;line-height:1.1">wenenhoe\'s<br>Homelab</div>'
        f'<div style="font-size:36px;margin-top:28px;opacity:.9;max-width:600px">{html.escape(description)}</div></div></body>'
    )


# What draws a build's PNGs: the site's description in, each file's bytes by its name out.
Raster = Callable[[str], dict[str, bytes]]
NAMES = ("apple-touch-icon.png", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "social-preview.png")


def skip(description: str) -> dict[str, bytes]:
    """Draws nothing, for what reads only the headings of a page."""
    return dict.fromkeys(NAMES, b"")


@functools.cache
def draw(description: str) -> dict[str, bytes]:
    """Each PNG by its name, drawn once per process. The two icons with rounded corners are transparent outside them."""
    images = {
        "apple-touch-icon.png": (square(180, 1, False), 180, 180, False),
        "icon-192.png": (square(192, 1, True), 192, 192, True),
        "icon-512.png": (square(512, 1, True), 512, 512, True),
        "icon-maskable-512.png": (square(512, 0.75, False), 512, 512, False),
        "social-preview.png": (preview(description), 1200, 630, False),
    }
    from playwright.sync_api import sync_playwright  # imported here: what only reads the site's addresses needs no browser

    from doc_site import chrome

    drawn = {}
    with sync_playwright() as playwright:
        browser = chrome.launch(playwright)
        try:
            for name, (markup, width, height, transparent) in images.items():
                page = browser.new_page(viewport={"width": width, "height": height})
                page.route("**/*", lambda route: route.abort())
                page.set_content(markup if markup.startswith("<body") else f'<body style="margin:0">{markup}')
                drawn[name] = page.screenshot(omit_background=transparent)
                page.close()
        finally:
            browser.close()
    return drawn
