"""What a page says about itself: its name in the tab and the header, what a link preview reads and its icon."""

from __future__ import annotations

import html
import json
import posixpath
import re

from doc_site import site


def title(page: bytes) -> str:
    return html.unescape(re.search(r"<title>(.*?)</title>", page.decode())[1])


def test_the_home_page_is_titled_for_its_owner_and_every_other_page_for_the_site(tree):
    files = site.build(tree)
    assert title(files["index.html"]) == "wenenhoe's Homelab"
    assert title(files["projects/one/index.html"]).endswith(" · Homelab")
    assert title(files["decision-index/index.html"]) == "Decisions view · Homelab"


def test_the_header_names_the_site(tree):
    for path, data in site.build(tree).items():
        if path.endswith(".html"):
            assert re.search(r'<a class="brand" href="[^"]*">Homelab</a>', data.decode()), path


def meta(page: bytes, key: str) -> str:
    return html.unescape(re.search(rf'<meta (?:name|property)="{key}" content="([^"]*)">', page.decode())[1])


def test_every_page_gives_a_link_preview_its_title_and_description(tree):
    for path, data in site.build(tree).items():
        if path.endswith(".html"):
            assert meta(data, "og:title") == title(data), path
            assert meta(data, "og:description") == meta(data, "description") != "", path
            assert meta(data, "og:site_name") == "wenenhoe's Homelab", path


def test_every_page_gives_a_link_preview_its_address_and_an_absolute_image(tree):
    files = site.build(tree)
    image = f"{site.SITE_URL}{re.search(r'assets/social-preview\.[0-9a-f]{10}\.png', files['index.html'].decode())[0]}"
    for path, data in files.items():
        if path.endswith(".html"):
            expected = site.SITE_URL + path.removesuffix("index.html")
            assert meta(data, "og:url") == expected, path
            assert meta(data, "og:image") == image, path
            assert meta(data, "twitter:card") == "summary_large_image", path
    assert files[image.removeprefix(site.SITE_URL)].startswith(b"\x89PNG")


def test_every_page_links_a_home_screen_icon_and_the_manifest(tree):
    files = site.build(tree)
    manifest = json.loads(files[site.MANIFEST])
    assert manifest["start_url"] == manifest["scope"] == "./"
    assert {(icon["sizes"], icon.get("purpose")) for icon in manifest["icons"]} == {("192x192", None), ("512x512", None), ("512x512", "maskable")}
    for icon in manifest["icons"]:
        assert files[icon["src"]].startswith(b"\x89PNG"), icon
    for path, data in files.items():
        if path.endswith(".html"):
            page = data.decode()
            base = posixpath.dirname(path)
            apple = re.search(r'<link rel="apple-touch-icon" href="([^"]+)">', page)[1]
            assert files[posixpath.normpath(posixpath.join(base, apple))].startswith(b"\x89PNG"), path
            assert posixpath.normpath(posixpath.join(base, re.search(r'<link rel="manifest" href="([^"]+)">', page)[1])) == site.MANIFEST, path
            assert meta(data, "theme-color") == manifest["theme_color"], path


def test_a_project_is_described_by_its_summary(tree):
    path = tree / "docs/projects/one.md"
    text, count = re.subn(r"(?m)^summary:.*$", """summary: 'Move "a" & <b> across.'""", path.read_text(encoding="utf-8"))
    assert count == 1
    path.write_text(text, encoding="utf-8")
    page = site.build(tree)["projects/one/index.html"]
    assert meta(page, "description") == 'Move "a" & <b> across.'


def test_a_view_is_described_by_its_lede_as_plain_text(tree):
    assert meta(site.build(tree)["decision-index/index.html"], "description") == "A view with a link, code and bold text."


def test_a_page_with_no_summary_of_its_own_has_the_sites_description(tree):
    files = site.build(tree)
    for path in ("index.html", "topics/infra/network/index.html"):
        assert meta(files[path], "description") == site.DESCRIPTION, path


def test_every_page_links_the_committed_icon(tree):
    files = site.build(tree)
    for path, data in files.items():
        if path.endswith(".html"):
            href = re.search(r'<link rel="icon" type="image/svg\+xml" href="([^"]+)">', data.decode())[1]
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), href))
            assert files[target] == (site.PACKAGE / "assets/favicon.svg").read_bytes(), path
