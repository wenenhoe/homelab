"""Builds the site: one page for each generated view, a home page and the assets they share."""

from __future__ import annotations

import base64
import hashlib
import html
import json
import math
import posixpath
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from doc_scripts.doc_citations import lineage_citations
from doc_scripts.doc_frontmatter import GENERATED_VIEWS, ROOT, Lineage, docs_in, is_adr_path, is_template, load_lineages, read_frontmatter
from doc_scripts.generate_doc_indexes import generated_blocks, intro_path, planning_overview
from doc_scripts.view_model import Block, Grid, Groups, Note, Table
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from doc_site import diagrams, home, icons, overview
from doc_site.diagrams import DiagramError, Draw, Drawn
from doc_site.documents import MARKER, Rendered, render
from doc_site.icons import Raster
from doc_site.markup import BRANCH, REPO_URL, SITE_URL, Anchors, Heading, UnsupportedMarkup, blocks, inline, link_resolver, status_key
from doc_site.summary import ROADMAP_COLUMNS, tiles

PACKAGE = Path(__file__).resolve().parent
# What a link preview says of a page that has no summary or lede of its own.
DESCRIPTION = "How the homelab is planned, built, run and recovered."
# The blue of the icon: the colour of the browser's bar on a phone and of a home-screen app's splash.
THEME_COLOR = "#0d47a1"
# Where the web app manifest is, at the root so that its scope is the whole site.
MANIFEST = "manifest.webmanifest"
# The page of `docs/README.md`.
GUIDE = "guide"


@dataclass(frozen=True)
class View:
    source: str  # the markdown view, from the repository root
    slug: str  # its directory on the site
    nav: str  # its label in the navigation
    condensed: bool = False  # opens on a narrow screen with an overview, its sections folded below it
    at_rest: tuple[str, ...] = ()  # the columns a narrow screen shows of a row until it is opened


VIEWS = (
    View("docs/project-planning.md", "project-planning", "Planning", condensed=True),
    View("docs/decision-index.md", "decision-index", "Decisions", at_rest=("ADR", "Decision", "Status")),
    View("docs/topics/disaster-recovery/coverage.md", "dr-coverage", "DR coverage", at_rest=("App", "Routes", "Backup", "Record", "Tier")),
)

# What the home page says about each entry of the navigation.
HOME = {
    "project-planning": "What is planned, building and waiting, and which decisions have no project yet.",
    "projects": "How projects work, and where each stage of a project stands.",
    "decision-index": "Every decision by number and by topic, the open ones and the superseded ones.",
    "topics": "How each part of the homelab is built, run and recovered.",
    "architecture": "Diagrams of the system as it runs: the fleet, DNS, authentication, secrets, backups and alerting.",
    "dr-coverage": "What each app has: where it runs, what is backed up, its record and its recovery tier.",
}

# The navigation, in order: the page each entry opens (a source path) and its slug and label.
NAV = (
    ("docs/project-planning.md", "project-planning", "Planning"),
    ("docs/projects/README.md", "projects", "Projects"),
    ("docs/decision-index.md", "decision-index", "Decisions"),
    ("docs/topics/README.md", "topics", "Topics"),
    ("docs/architecture/README.md", "architecture", "Architecture"),
    ("docs/topics/disaster-recovery/coverage.md", "dr-coverage", "DR coverage"),
)

# Pages that belong under another entry of the navigation: the decision pages are under Decisions, whose entry opens the index.
SECTIONS = {"decision-index": ("decisions",)}


@dataclass(frozen=True)
class Section:
    """A part of the site that opens on a list and has a README that says how it works: every page of it shows where it is in that part."""

    name: str
    prefix: str  # the slug that begins the pages of its documents
    landing: str  # the slug of the page that lists it, which its first crumb links to
    guide: str | None = None  # the address of its README from the site's root, when that is not the landing
    guide_label: str = ""


SECTION_LIST = (
    Section("Projects", "projects", "projects", "projects/#guide", "Guide to projects"),
    Section("Decisions", "decisions", "decision-index", "decisions/", "Guide to decisions"),
    Section("Topics", "topics", "topics"),
    Section("Architecture", "architecture", "architecture"),
)
PROJECT_ORDER = ("building", "de-risking", "not-started", "done")
PROJECT_STATUS = {"building": "Building", "de-risking": "De-risking", "not-started": "Not started", "done": "Done"}


def section_of(slug: str) -> Section | None:
    return next((s for s in SECTION_LIST if slug in (s.landing, s.prefix) or slug.startswith(f"{s.prefix}/")), None)


TITLES = ("Project", "Decision", "Problem", "App", "Exploration")
EYEBROWS = ("ADR", "Revision")
NO_VALUE = ("", "—", "(no initiative)")


def roles_of(headers: tuple[str, ...]) -> list[str]:
    """What each column is for on a card: the identifier and the status pill head it, the first
    name-like column is the title, and everything else is a labelled field."""
    roles: list[str] = []
    titled = False
    for header in headers:
        if header == "Status":
            roles.append("status")
        elif header in EYEBROWS or (header == "Initiative" and "Project" in headers):
            roles.append("eyebrow")
        elif (header in TITLES or header == "Initiative") and not titled:
            roles.append("title")
            titled = True
        else:
            roles.append("field")
    return roles


_LINK = r"\[`(?P<name>[^`]+?)(?:\.md)?`\]\((?P<target>[^)\s]+)\)(?: \(unblocks (?P<count>\d+)\))?"
_CHIP = re.compile(_LINK)


def _chips(cell: str, resolve) -> str | None:
    """A roadmap cell, a comma-separated list of project links each with an optional `(unblocks N)`, as one chip for each project. None when
    the cell is anything else, so it is rendered as text and nothing is lost."""
    links = list(_CHIP.finditer(cell))
    if not links or ", ".join(link.group(0) for link in links) != cell:
        return None
    chips = []
    for link in links:
        href = html.escape(resolve(link["target"]), quote=True)
        badge = f'<span class="badge">unblocks {link["count"]}</span>' if link["count"] else ""
        chips.append(f'<a class="chip" href="{href}">{html.escape(link["name"], quote=False)}{badge}</a>')
    return f'<div class="chips">{"".join(chips)}</div>'


def _has(cell: str) -> str:
    return "\u2014" if cell in NO_VALUE else "\u2713"


# What a closed row shows of a cell whose text is too long for a column on a narrow screen.
SHORT_FORMS: dict[str, Callable[[str], str]] = {
    "Routes": lambda cell: "\u2014" if cell in NO_VALUE else str(len(re.findall(r"`[^`]+`", cell))),
    "Backup": _has,
    "Record": _has,
}


def _table(table: Table, resolve, chips: tuple[str, ...] = (), at_rest: tuple[str, ...] = ()) -> str:
    """The rows as a table, which a narrow screen shows as cards. Where the table has every column of `at_rest`, the script can close each
    card to those; without it the cards are whole."""
    roles = roles_of(table.headers)
    closes = bool(at_rest) and set(at_rest) <= set(table.headers)
    head = "".join(f"<th>{inline(h, resolve)}</th>" for h in table.headers)
    body = []
    for row in table.rows:
        cells = []
        key = ""
        for header, role, cell in zip(table.headers, roles, row, strict=True):
            text = (_chips(cell, resolve) if header in chips else None) or inline(cell, resolve)
            classes = [role] + (["none"] if cell in NO_VALUE else []) + ([f"col-{re.sub(r'[^a-z]+', '-', header.lower())}"] if header in chips else [])
            if role == "status" and cell not in NO_VALUE:
                key = status_key(text)
                text = f'<span class="pill s-{key}">{text}</span>'
            short = ""
            if closes and header in at_rest:
                classes.append("rest")
                if header in SHORT_FORMS:
                    short = f' data-short="{SHORT_FORMS[header](cell)}"'
                    text = f'<span class="full">{text}</span>'
            cells.append(f'<td class="{" ".join(classes)}" data-label="{inline(header, resolve)}"{short}>{text}</td>')
        has_eyebrow = any(role == "eyebrow" and cell not in NO_VALUE for role, cell in zip(roles, row, strict=True))
        classes = ([f"s-{key}"] if key else []) + ([] if has_eyebrow else ["ne"])
        body.append(f'<tr class="{" ".join(classes)}">{"".join(cells)}</tr>')
    kind = ""
    if closes:
        # A table with a short form lines its closed rows up in columns, under their headings.
        columns = any(header in SHORT_FORMS for header in at_rest)
        kind = f' class="closes{" columns" if columns else ""}"'
        if columns:
            head = "".join(f"<th{' class="rest"' if h in at_rest else ''}>{inline(h, resolve)}</th>" for h in table.headers)
    return f"<table{kind}><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _grid(grid: Grid, resolve) -> str:
    """Numbers ten to a row, each row labelled. A list and not a table, so a narrow screen can break a row in two without
    a sideways scroll."""
    rows = []
    for label, cells in grid.rows:
        items = "".join(f'<li class="n-{cell.kind}">{inline(cell.markdown, resolve)}</li>' for cell in cells)
        rows.append(f'<div class="num-row"><span class="num-label">{label}</span><ol>{items}</ol></div>')
    return f'<div class="numbers">{"".join(rows)}</div>'


def _block(block: Block, resolve, anchors: Anchors, headings: list[Heading], chips: tuple[str, ...] = (), at_rest: tuple[str, ...] = ()) -> str:
    if isinstance(block, Note):
        return f'<p class="note">{inline(block.text, resolve)}</p>'
    if isinstance(block, Table):
        return _table(block, resolve, chips, at_rest)
    if isinstance(block, Grid):
        return _grid(block, resolve)
    if isinstance(block, Groups):
        tabs = []
        for title, table in block.items:
            anchor = anchors.of(title)
            headings.append(Heading(3, anchor, title))
            label = inline(title, resolve)
            link = f'<a class="tab-link" href="#{anchor}">{label}</a>'
            tabs.append(f'<div class="tab">{link}<div class="panel"><h3 id="{anchor}">{label}</h3>{_table(table, resolve, at_rest=at_rest)}</div></div>')
        return f'<div class="tabs">{"".join(tabs)}</div>'
    raise TypeError(f"unknown block {block!r}")


def _fold_count(block: Block) -> str:
    """How many rows a folded section holds, said beside its heading. A roadmap row is an initiative, which is no count of anything."""
    return str(len(block.rows)) if isinstance(block, Table) and "In progress" not in block.headers else ""


# A document page with this many headings in its menu lists them on the page.
CONTENTS_MIN = 4
CONTENTS_ID = "on-this-page"
# The documents whose `##` groups are tabs over a list of links. A rule names each, so no other document is ever tabbed by inference.
TABBED_DOCUMENTS = frozenset({"docs/topics/README.md"})
H2 = re.compile(r'<h2 id="([^"]+)">(.*?)</h2>', re.DOTALL)


def _contents(headings: Sequence[Heading]) -> str:
    """The list of a page's headings, shown on the page. It is open in the markup so that it needs no script, which closes it on a narrow screen."""
    sub = ' class="sub"'
    items = "".join(f'<li><a href="#{h.id}"{sub if h.level == 3 else ""}>{html.escape(h.text)}</a></li>' for h in headings)
    return f'<nav class="toc" id="{CONTENTS_ID}" aria-label="On this page"><details open><summary>On this page</summary><ol>{items}</ol></details></nav>'


def _links_back(html: str) -> str:
    """Each `##` heading of `html` with a link back to the contents list."""
    return H2.sub(lambda m: f'<h2 id="{m[1]}">{m[2]} <a class="up" href="#{CONTENTS_ID}">&#8593; On this page</a></h2>', html)


def _tabbed(html: str) -> str:
    """The `##` groups of `html` as tabs, each a link beside its panel, under a filter. What comes before the first group stays above
    them, and a page with no group is returned as it is."""
    parts = re.split(r"(?=<h2 id=)", html)
    if len(parts) < 2:
        return html
    tabs = []
    for part in parts[1:]:
        heading = H2.match(part)
        tabs.append(f'<div class="tab"><a class="tab-link" href="#{heading[1]}">{heading[2]}</a><div class="panel">{part}</div></div>')
    box = '<div class="filter"><input id="q" type="search" placeholder="Filter links" aria-label="Filter links"></div>\n'
    return f'{parts[0]}{box}<div class="tabs">{"".join(tabs)}</div>\n'


def _plain_text(markup: str) -> str:
    """The text of the HTML `inline` writes, for an attribute: its tags removed and its entities read."""
    return html.unescape(re.sub(r"<[^>]+>", "", markup))


def _title_and_intro(text: str, view: str) -> tuple[str, str]:
    """The `# Title` line and the prose after it, from the view's introduction file. A `## ` section in that
    file is refused: the page is built from the rows, so a hand-written section would be lost."""
    lines = text.splitlines()
    heading = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if heading is None:
        raise UnsupportedMarkup(f"{view} has no `# ` title")
    if any(line.startswith("## ") for line in lines):
        raise UnsupportedMarkup(f"{view} has a `## ` section; the sections of a view are generated")
    return lines[heading][2:].strip(), "\n".join(lines[heading + 1 :])


def split_intro(paragraphs: list[str], headings: list[str]) -> tuple[list[str], dict[str, str], list[str]]:
    """An introduction's paragraphs as markdown, sorted for the page: the lede that opens it, the caption of each section, and the rest.

    A paragraph that opens with a section's name in bold (`**Roadmap** has one row...`) is that section's caption, and the page puts it
    under the section's heading, where it explains what is there. The first paragraph that is not a caption is the lede. Every other
    paragraph, such as a definition of a column that several sections share, goes in a legend the reader opens. A section renamed
    without its paragraph does not lose the paragraph: it moves to the legend."""
    captions: dict[str, str] = {}
    rest: list[str] = []
    for paragraph in paragraphs:
        lead = re.match(r"\*\*([^*]+)\*\*", paragraph)
        if lead and lead[1] in headings and lead[1] not in captions:
            captions[lead[1]] = paragraph
        else:
            rest.append(paragraph)
    return rest[:1], captions, rest[1:]


@dataclass(frozen=True)
class Document:
    source: str  # the markdown file, from the repository root
    slug: str  # its directory on the site: `projects/<name>`, `topics/<path>`
    front: dict  # its front matter, empty for a document that has none

    @property
    def depth(self) -> int:
        """How many directories under the site's root its page is."""
        return self.slug.count("/") + 1


def _slug(source: str) -> str:
    """A document's directory on the site: its path under `docs/` without `.md`, and a README is its directory's page. The README of
    `docs/` itself is `guide`, since the root of the site is the home page."""
    path = source.removeprefix("docs/").removesuffix(".md")
    return GUIDE if path == "README" else path.removesuffix("/README")


def _documents(root: Path, lineages: list[Lineage]) -> list[Document]:
    """The documents with a page of their own: the projects, the topic docs, the decision revisions and the architecture docs, with the README of
    each directory that has one and the README of `docs/`."""
    projects = [(path, read_frontmatter(path)) for path in docs_in(root / "docs/projects")]
    decisions = [(revision.path, revision.fm) for lineage in lineages for revision in lineage.revisions]
    known = {path for path, _ in decisions}
    decisions += [(path, {}) for path in sorted((root / "docs/decisions").glob("*.md")) if not is_template(path.name) and path not in known]
    topics = sorted(
        path for path in (root / "docs/topics").rglob("*.md") if not is_template(path.name) and path.relative_to(root).as_posix() not in GENERATED_VIEWS
    )
    found = [(path, front) for path, front in projects + decisions] + [(path, {}) for path in topics]
    found += [(path, {}) for path in sorted((root / "docs/architecture").glob("*.md")) if not is_template(path.name)]
    found += [(root / "docs/projects/README.md", {}), (root / "docs/README.md", {})]
    documents = []
    for path, front in found:
        source = path.relative_to(root).as_posix()
        documents.append(Document(source, _slug(source), front))
    return sorted(documents, key=lambda document: document.source)


def _page_addresses(targets: dict[str, str], depth: int) -> dict[str, str]:
    """Each page's address from a page `depth` directories under the site's root; `targets` maps a source path to its directory."""
    return {source: f"{'../' * depth}{slug}/" for source, slug in targets.items()}


# The column of the narrowest phone the layout check opens: a diagram no wider than this is never shrunk, so it takes no box to enlarge it.
ALWAYS_FITS_PX = 328
# The smallest a diagram's text is drawn: a diagram that would need to shrink past it keeps this size and scrolls in its frame.
MIN_DRAWN_TEXT_PX = 12


def _canvas(drawn: Drawn, form: str) -> tuple[str, int, int]:
    """One form of a diagram in both renderings, with its own width and the narrowest it may be drawn."""
    width = math.ceil(diagrams.width_of(drawn.light))
    floor = math.ceil(width * min(1.0, MIN_DRAWN_TEXT_PX / drawn.text)) if drawn.text else width
    # Reachable by the keyboard, so a drawing that scrolls can be scrolled without a pointer.
    html = (
        f'<div class="canvas{form}" tabindex="0" style="--full:{width}px;--floor:{floor}px">'
        f'<div class="light">{drawn.light}</div><div class="dark">{drawn.dark}</div></div>'
    )
    return html, width, floor


def _figure(drawn: Drawn) -> str:
    """A diagram in both renderings; the stylesheet shows the one that goes with the reader's colour scheme. A diagram that a screen can
    shrink has a "Full size" box, which the stylesheet reads, so it needs no script. The box is hidden where the diagram is not shrunk.
    Where there is a second, narrower form, it takes the place of the written one in a column too narrow to hold that at its floor."""
    canvas, width, floor = _canvas(drawn, "")
    if width <= ALWAYS_FITS_PX:
        return f'<figure class="diagram">{canvas}</figure>'
    classes = f"diagram w{width}"
    rules = f"@container (min-width:{width}px){{.w{width}>.zoom{{display:none}}}}"
    if drawn.narrow is not None:
        second, narrow_width, _ = _canvas(drawn.narrow, " narrow")
        canvas += second
        pair = f"t{width}-{floor}-{narrow_width}"
        classes += f" {pair}"
        rules += (
            f"@container (width<{floor}px){{.{pair}>.canvas{{display:none}}.{pair}>.canvas.narrow{{display:block}}}}"
            f"@container ({narrow_width}px<=width<{floor}px){{.{pair}>.zoom{{display:none}}}}"
        )
    box = '<label class="zoom"><input type="checkbox"> Full size</label>'
    return f'<figure class="{classes}"><style>{rules}</style>{box}{canvas}</figure>'


def _targets(documents: list[Document]) -> dict[str, str]:
    return {view.source: view.slug for view in VIEWS} | {document.source: document.slug for document in documents}


def _link(document: Document, source: str, text: str, resolve) -> str:
    """`text` as a link to the page of the file `source` (a path from the repository root), from the page of `document`."""
    href = resolve(posixpath.relpath(source, posixpath.dirname(document.source)))
    return f'<a href="{html.escape(href, quote=True)}">{html.escape(text, quote=False)}</a>'


def _pill(status: str) -> str:
    return f'<span class="pill s-{status_key(status)}">{html.escape(status)}</span>'


def _lineage_strip(document: Document, lineages: dict[str, Lineage], root: Path, resolve) -> str:
    """Every revision of the lineage of a decision page, in order, each with its state, the current one and the one being read marked. A
    lineage of one revision has no strip."""
    lineage = lineages[document.front["id"]]
    if len(lineage.revisions) < 2:
        return ""
    current, here = lineage.current(), root / document.source
    items = []
    for revision in lineage.revisions:
        text = f"revision {revision.label} ({revision.fm['short']})"
        classes = " ".join(name for name, on in (("here", revision.path == here), ("current", revision is current)) if on)
        body = html.escape(text) if revision.path == here else _link(document, revision.path.relative_to(root).as_posix(), text, resolve)
        marks = "".join(f'<span class="mark">{mark}</span>' for mark, on in (("current", revision is current), ("this page", revision.path == here)) if on)
        items.append(f'<li class="{classes}">{body}{_pill(revision.fm["status"])}{marks}</li>')
    return f'<nav class="lineage" aria-label="Revisions of this decision"><h2>Revisions</h2><ol>{"".join(items)}</ol></nav>\n'


def _pager(document: Document, lineage_list: list[Lineage], root: Path, resolve) -> str:
    """Links to the decisions before and after this one by number, each at its current revision."""
    ordered = sorted(lineage_list, key=lambda lineage: lineage.number)
    index = next(i for i, lineage in enumerate(ordered) if lineage.id == document.front["id"])
    links = []
    for side, other in (("prev", ordered[index - 1] if index else None), ("next", ordered[index + 1] if index + 1 < len(ordered) else None)):
        if other is not None:
            current = other.current()
            arrow = f"\u2190 ADR {other.number}" if side == "prev" else f"ADR {other.number} \u2192"
            link = _link(document, current.path.relative_to(root).as_posix(), arrow, resolve)
            links.append(f'<span class="{side}">{link}<span class="name">{html.escape(current.fm["short"])}</span></span>')
    return f'<nav class="pager" aria-label="Neighbouring decisions">{"".join(links)}</nav>\n' if links else ""


TOPICS_README = "docs/topics/README.md"
TOPIC_GROUP = re.compile(r"^## (\S+?)/?\s*$")
TOPIC_ROW = re.compile(r"^\|\s*\[[^\]]*\]\(([^)#\s]+)\)")


def topic_order(readme: str) -> list[list[str]]:
    """The docs of each group of the Topics README, in the order its table lists them, as paths from the repository root."""
    groups: list[list[str]] = []
    for line in readme.splitlines():
        if TOPIC_GROUP.match(line):
            groups.append([])
        elif groups and (row := TOPIC_ROW.match(line)):
            groups[-1].append(posixpath.normpath(posixpath.join("docs/topics", row[1])))
    return groups


def _topic_pager(document: Document, order: list[list[str]], titles: dict[str, str], resolve) -> str:
    """Links to the docs before and after this one in its group of the Topics README."""
    group = next((paths for paths in order if document.source in paths), None)
    if group is None:
        return ""
    index = group.index(document.source)
    links = []
    for side, other in (("prev", group[index - 1] if index else None), ("next", group[index + 1] if index + 1 < len(group) else None)):
        if other is not None and other in titles:
            arrow = "\u2190 Previous" if side == "prev" else "Next \u2192"
            links.append(f'<span class="{side}">{_link(document, other, arrow, resolve)}<span class="name">{html.escape(titles[other])}</span></span>')
    return f'<nav class="pager" aria-label="Neighbouring topic docs">{"".join(links)}</nav>\n' if links else ""


def _project_facts(document: Document, documents: list[Document], resolve) -> list[dict]:
    """The header of a project page, from its front matter: what a reader looks at before the body."""
    front = document.front
    by_id = {other.front["id"]: other for other in documents if other.source.startswith("docs/projects/") and other.front}
    waits = [by_id[d["project"]] for d in front.get("depends_on", []) if d["project"] in by_id]
    facts = [{"label": "Status", "html": _pill(front["status"])}]
    if front.get("blocked"):
        facts.append({"label": "Blocked", "html": "yes"})
    if front.get("super_project"):
        facts.append({"label": "Part of", "html": f"<code>{html.escape(front['super_project'])}</code>"})
    if front.get("standalone"):
        facts.append({"label": "Standalone", "html": html.escape(front["standalone"].strip(), quote=False)})
    if front.get("decision"):
        facts.append({"label": "Decision", "html": f"<code>{html.escape(front['decision'])}</code>"})
    if waits:
        links = ", ".join(_link(document, other.source, Path(other.source).stem, resolve) for other in waits)
        facts.append({"label": "Waits on", "html": links})
    return facts


def _decision_facts(
    document: Document, documents: list[Document], lineages: dict[str, Lineage], citations: tuple[dict, dict], root: Path, resolve
) -> tuple[list[dict], str]:
    """The header of a decision revision, from its front matter, and the notice a superseded one carries: its state, what it replaces or is
    replaced by, what it relies on, the lineages its lineage cites and the ones that cite it, and which projects implement it. A lineage
    that is not in the tree (a removed one) is named, not linked."""
    front = document.front
    lineage = lineages[front["id"]]
    number = front["id"].removeprefix("ADR-")
    label = next(revision.label for revision in lineage.revisions if revision.path == root / document.source)

    def revision_link(revision) -> str:
        text = f"revision {revision.label} ({revision.fm['short']})"
        return _link(document, revision.path.relative_to(root).as_posix(), text, resolve)

    def lineage_link(adr: str) -> str:
        other = lineages.get(adr)
        if other is None:
            return html.escape(f"ADR {adr.removeprefix('ADR-')}")
        current = other.current()
        return _link(document, current.path.relative_to(root).as_posix(), f"ADR {other.number} ({current.fm['short']})", resolve)

    facts = [
        {"label": "Record", "html": f"ADR {number}, revision {label}"},
        {"label": "State", "html": _pill(front["status"])},
    ]
    if front.get("weight") == "light":
        facts.append({"label": "Weight", "html": "light"})
    notice = ""
    for field, name in (("supersedes", "Supersedes"), ("superseded_by", "Superseded by")):
        target = lineage.get(front[field]) if field in front else None
        if target is not None:
            facts.append({"label": name, "html": revision_link(target)})
            if field == "superseded_by":
                notice = f"This revision is superseded by {revision_link(target)}. It is kept as the record of what was decided then."
    if front.get("relies_on"):
        items = "".join(
            f'<span class="rely">{lineage_link(r["adr"])}<span class="why">{html.escape(r["reason"], quote=False)}</span></span>' for r in front["relies_on"]
        )
        facts.append({"label": "Relies on", "html": items})
    cites, cited_by = citations
    for name, ids in (("Cites", cites[front["id"]]), ("Cited by", cited_by[front["id"]])):
        if ids:
            facts.append({"label": name, "html": ", ".join(lineage_link(adr) for adr in ids)})
    # A pin names the single file as `ADR-NNNN`, its pending copy as `ADR-NNNN/next` and a directory lineage's revision as `ADR-NNNN/N`.
    pending = document.source.endswith(".next.md")
    references = {front["id"] + "/next" if pending else front["id"]} if lineage.flat else {f"{front['id']}/{label}"}
    implementing = [
        other
        for other in documents
        if other.source.startswith("docs/projects/") and other.front and references & {other.front.get("decision"), *other.front.get("also_implements", [])}
    ]
    if implementing:
        links = ", ".join(_link(document, other.source, Path(other.source).stem, resolve) for other in implementing)
        facts.append({"label": "Implemented by", "html": links})
    return facts, notice


def _cell(text: str) -> str:
    """`text` as a cell of a table that `_table` reads: its `|` escaped."""
    return text.replace("|", "\\|")


def _project_list(documents: list[Document]) -> Table:
    """The projects as rows, the building ones first: what a reader of the projects section looks for before the rules."""
    projects = sorted(
        (d for d in documents if d.source.startswith("docs/projects/") and d.front),
        key=lambda d: (PROJECT_ORDER.index(d.front["status"]), d.source),
    )
    rows = tuple(
        (
            f"[`{Path(d.source).stem}`]({Path(d.source).name})",
            PROJECT_STATUS[d.front["status"]],
            d.front.get("super_project", "(standalone)" if d.front.get("standalone") else "(no initiative)"),
            _cell(d.front.get("summary", "")),
        )
        for d in projects
    )
    return Table(("Project", "Status", "Initiative", "Summary"), (":---",) * 4, rows)


def _folded(projects: Table, resolve) -> str:
    """The project list with the projects not started yet in a block of their own. It is open in the markup so that it needs no script,
    which closes it on a narrow screen."""
    status = projects.headers.index("Status")
    waiting = tuple(row for row in projects.rows if row[status] == PROJECT_STATUS["not-started"])
    if not waiting:
        return _table(projects, resolve)
    # The list is in the order of `PROJECT_ORDER`, so the block takes its place in it, with a table on either side where there is one.
    first = projects.rows.index(waiting[0])

    def table(rows: tuple[tuple[str, ...], ...]) -> str:
        return _table(Table(projects.headers, projects.aligns, rows), resolve) if rows else ""

    summary = f"<summary>{PROJECT_STATUS['not-started']} ({len(waiting)})</summary>"
    block = f'<details class="fold" open>{summary}{table(waiting)}</details>'
    return table(projects.rows[:first]) + block + table(projects.rows[first + len(waiting) :])


def _crumbs(document: Document, title: str, base: str, lineages: dict[str, Lineage], root: Path, topic_groups: set[str]) -> dict | None:
    """Where a document's page is in its section: the section, what holds the page, the page, and the link to the section's README."""
    section = section_of(document.slug)
    if section is None:
        # A view outside every section shows where it is by its own entry in the navigation; the home page shows nothing.
        label = next((label for _, slug, label in NAV if slug == document.slug), None)
        return {"trail": [{"label": label, "href": None}], "guide": None, "guide_label": ""} if label else None
    landing = f"{base}{section.landing}/"
    source = document.source
    if document.slug == section.landing:
        tail: list[tuple[str, str | None]] = []
    elif source == "docs/decisions/README.md":
        tail = [("Guide", None)]
    elif is_adr_path(source):
        lineage = lineages[document.front["id"]]
        label = next(r.label for r in lineage.revisions if r.path == root / source)
        tail = [(f"ADR {lineage.number}", None), ("pending revision" if source.endswith(".next.md") else f"revision {label}", None)]
    elif section.name == "Projects":
        tail = [(Path(source).stem, None)]
    elif section.name == "Topics" and source.count("/") >= 3:
        group = source.split("/")[2]
        tail = [(group, f"{base}topics/#{group}" if group in topic_groups else None), (title, None)]
    else:
        tail = [(title, None)]
    items = [{"label": section.name, "href": landing if tail else None}] + [{"label": label, "href": href} for label, href in tail]
    guide = section.guide and f"{base}{section.guide}" if source != "docs/decisions/README.md" else None
    return {"trail": items, "guide": guide, "guide_label": section.guide_label}


def integrity(data: bytes) -> str:
    """The `integrity` attribute value (Subresource Integrity, sha384) for `data`."""
    return "sha384-" + base64.b64encode(hashlib.sha384(data).digest()).decode("ascii")


@dataclass(frozen=True)
class Stamp:
    """The commit a site is built from, for the footer: a reader compares it with `main` to tell a page the CDN has not refreshed."""

    sha: str  # the full 40-hex commit id
    date: str  # the commit's date, ISO 8601 with an offset

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9a-f]{40}", self.sha):
            raise ValueError(f"not a full commit id: {self.sha!r}")
        datetime.fromisoformat(self.date)

    @property
    def short(self) -> str:
        return self.sha[:7]

    @property
    def url(self) -> str:
        return f"{REPO_URL}/commit/{self.sha}"

    @property
    def label(self) -> str:
        return datetime.fromisoformat(self.date).astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def fingerprinted(name: str, data: bytes) -> str:
    """`assets/site.css` -> `assets/site.<first ten hex of its sha256>.css`. A page and the file it names change together, so a cache that
    holds the old page never pairs it with the new file, nor the new page with the old file (which, for the stylesheet, its integrity
    attribute would refuse)."""
    stem, dot, extension = name.rpartition(".")
    return f"assets/{stem}.{hashlib.sha256(data).hexdigest()[:10]}{dot}{extension}"


def _manifest(urls: dict[str, str]) -> bytes:
    """The web app manifest: what Android's Chrome reads for the icon and name of a page added to the home screen."""
    entries = [
        {"src": urls["icon_192"], "sizes": "192x192", "type": "image/png"},
        {"src": urls["icon_512"], "sizes": "512x512", "type": "image/png"},
        {"src": urls["icon_maskable"], "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ]
    manifest = {
        "name": "wenenhoe's Homelab",
        "short_name": "Homelab",
        "description": DESCRIPTION,
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "background_color": THEME_COLOR,
        "theme_color": THEME_COLOR,
        "icons": entries,
    }
    return (json.dumps(manifest, indent=2) + "\n").encode("utf-8")


def build(root: Path = ROOT, stamp: Stamp | None = None, draw: Draw = diagrams.draw, raster: Raster = icons.draw) -> dict[str, bytes]:
    """Every file of the site, by its path under the site's root. Reads only the tree and the stamp it is given, and what `draw` and `raster` make."""
    env = Environment(loader=FileSystemLoader(PACKAGE / "templates"), autoescape=True, undefined=StrictUndefined, keep_trailing_newline=True)
    env.globals.update(site_url=SITE_URL, theme_color=THEME_COLOR, manifest=MANIFEST)
    generated = generated_blocks(root)
    stylesheet = (PACKAGE / "vendor/simple.min.css").read_bytes()
    sri = integrity(stylesheet)
    png = raster(DESCRIPTION)
    assets = {
        "simple_css": ("simple.css", stylesheet),
        "site_css": ("site.css", (PACKAGE / "assets/site.css").read_bytes()),
        "site_js": ("site.js", (PACKAGE / "assets/site.js").read_bytes()),
        "icon": ("favicon.svg", (PACKAGE / "assets/favicon.svg").read_bytes()),
        "apple_icon": ("apple-touch-icon.png", png["apple-touch-icon.png"]),
        "icon_192": ("icon-192.png", png["icon-192.png"]),
        "icon_512": ("icon-512.png", png["icon-512.png"]),
        "icon_maskable": ("icon-maskable-512.png", png["icon-maskable-512.png"]),
        "preview": ("social-preview.png", png["social-preview.png"]),
    }
    urls = {key: fingerprinted(name, data) for key, (name, data) in assets.items()}
    files: dict[str, bytes] = {urls[key]: data for key, (_, data) in assets.items()}
    files[MANIFEST] = _manifest(urls)
    files["assets/simple-licence.txt"] = (PACKAGE / "vendor/simple.LICENSE").read_bytes()

    lineage_list = load_lineages(root)
    lineages = {lineage.id: lineage for lineage in lineage_list}
    citations = lineage_citations(lineage_list, root)
    documents = _documents(root, lineage_list)
    targets = _targets(documents)

    def nav(slug: str | None, depth: int) -> list[dict]:
        pages = _page_addresses(targets, depth)
        return [
            {
                "href": pages[source],
                "label": label,
                "current": slug is not None and any(slug == own or slug.startswith(f"{own}/") for own in (page, *SECTIONS.get(page, ()))),
            }
            for source, page, label in NAV
            if source in pages
        ]

    for view in VIEWS:
        title, intro = _title_and_intro((root / intro_path(view.source)).read_text(encoding="utf-8"), intro_path(view.source))
        resolve = link_resolver(view.source, _page_addresses(targets, 1), lambda path: (root / path).is_dir())
        anchors = Anchors()
        headings = [Heading(1, anchors.of(title), title)]
        own = [g for g in generated if g.view == view.source]
        lede, captions, legend = split_intro(blocks(intro), [g.heading for g in own])
        sections = []
        counted: dict[str, tuple[str, Block]] = {}
        for item in own:
            anchor = anchors.of(item.heading)
            counted[item.heading] = (anchor, item.block)
            headings.append(Heading(2, anchor, item.heading))
            caption = inline(captions[item.heading], resolve) if item.heading in captions else ""
            sections.append(
                {
                    "id": anchor,
                    "title": item.heading,
                    "caption": caption,
                    "fold": _fold_count(item.block) if view.condensed else None,
                    "html": _block(item.block, resolve, anchors, headings, ROADMAP_COLUMNS if item.heading == "Roadmap" else (), view.at_rest),
                }
            )
        files[f"{view.slug}/index.html"] = (
            env.get_template("page.html.j2")
            .render(
                title=title,
                url=f"{SITE_URL}{view.slug}/",
                title_id=headings[0].id,
                description=_plain_text(inline(lede[0], resolve)) if lede else DESCRIPTION,
                tiles=tiles(view.slug, counted),
                lede=[inline(paragraph, resolve) for paragraph in lede],
                legend=[inline(paragraph, resolve) for paragraph in legend],
                sections=sections,
                overview=overview.render(planning_overview(root), resolve) if view.condensed else "",
                headings=headings[1:],
                crumbs=_crumbs(Document(view.source, view.slug, {}), title, "../", lineages, root, set()),
                nav=nav(view.slug, 1),
                base="../",
                home="../",
                sri=sri,
                assets=urls,
                stamp=stamp,
            )
            .encode("utf-8")
        )
    pages: list[tuple[Document, Rendered]] = []
    for document in documents:
        resolve = link_resolver(document.source, _page_addresses(targets, document.depth), lambda path: (root / path).is_dir())
        pages.append((document, render((root / document.source).read_text(encoding="utf-8"), resolve, document.source)))
    readme = next((root / d.source for d, _ in pages if d.source == TOPICS_README), None)
    order = topic_order(readme.read_text(encoding="utf-8")) if readme else []
    titles = {document.source: page.title for document, page in pages}
    topic_groups = {h.id for document, page in pages if document.source == "docs/topics/README.md" for h in page.headings}
    sources = [(document, diagram) for document, page in pages for diagram in page.diagrams]
    try:
        drawn = iter(draw([diagram.code for _, diagram in sources]))
    except DiagramError as error:
        index = int(re.match(r"diagram (\d+)", str(error))[1]) if re.match(r"diagram (\d+)", str(error)) else 0
        document, diagram = sources[index]
        raise DiagramError(f"{document.source}:{diagram.line}: {re.sub(r'^diagram \d+: ', '', str(error))}") from error
    for document, page in pages:
        body = page.html
        for number in range(len(page.diagrams)):
            body = body.replace(MARKER.format(number), _figure(next(drawn)))
        resolve = link_resolver(document.source, _page_addresses(targets, document.depth), lambda path: (root / path).is_dir())
        revision_page = is_adr_path(document.source)
        if revision_page:
            facts, notice = _decision_facts(document, documents, lineages, citations, root, resolve)
        else:
            facts, notice = (_project_facts(document, documents, resolve) if document.source.startswith("docs/projects/") and document.front else []), ""
        base = "../" * document.depth
        lead, pager, headings = "", "", page.headings
        if revision_page:
            lead, pager = _lineage_strip(document, lineages, root, resolve), _pager(document, lineage_list, root, resolve)
        elif document.source.startswith("docs/topics/"):
            pager = _topic_pager(document, order, titles, resolve)
        if document.source == "docs/projects/README.md":
            if {"project-list", "guide"} & {h.id for h in page.headings}:
                raise ValueError(f"{document.source} has a heading with the anchor of the project list or of the guide")
            listing = _folded(_project_list(documents), resolve)
            lead = f'<section id="project-list"><h2>The projects</h2>{listing}</section>\n<h2 id="guide">Guide to projects</h2>\n'
            headings = (Heading(2, "project-list", "The projects"), Heading(2, "guide", "Guide to projects"), *page.headings)
        contents = ""
        if document.source in TABBED_DOCUMENTS:
            body = _tabbed(body)
        elif len(headings) >= CONTENTS_MIN:
            if CONTENTS_ID in {h.id for h in headings}:
                raise ValueError(f"{document.source} has a heading with the anchor of the list of headings")
            contents, lead, body = _contents(headings), _links_back(lead), _links_back(body)
        files[f"{document.slug}/index.html"] = (
            env.get_template("document.html.j2")
            .render(
                title=page.title,
                url=f"{SITE_URL}{document.slug}/",
                title_id=page.title_id,
                summary=document.front.get("summary", ""),
                description=document.front.get("summary") or DESCRIPTION,
                facts=facts,
                notice=notice,
                lead=lead,
                pager=pager,
                crumbs=_crumbs(document, page.title, base, lineages, root, topic_groups),
                body=body,
                contents=contents,
                headings=headings,
                source_url=f"{REPO_URL}/blob/{BRANCH}/{document.source}",
                nav=nav(document.slug, document.depth),
                base=base,
                home=base,
                sri=sri,
                assets=urls,
                stamp=stamp,
            )
            .encode("utf-8")
        )
    resolve = link_resolver(home.README, _page_addresses(targets, 0), lambda path: (root / path).is_dir())
    front = render(home.markdown(root), resolve, home.TEMPLATE)
    files["index.html"] = (
        env.get_template("home.html.j2")
        .render(
            views=[{"href": f"{slug}/", "label": label, "blurb": HOME[slug]} for source, slug, label in NAV if source in targets],
            title=front.title,
            url=SITE_URL,
            title_id=front.title_id,
            description=DESCRIPTION,
            body=front.html,
            headings=front.headings,
            source_urls=[(source, f"{REPO_URL}/blob/{BRANCH}/{source}") for source in (home.README, home.TEMPLATE)],
            nav=nav(None, 0),
            base="",
            home="",
            sri=sri,
            assets=urls,
            stamp=stamp,
        )
        .encode("utf-8")
    )
    return files


def page_anchors(root: Path = ROOT) -> dict[str, set[str]]:
    """The ids of each page's headings, its sections and its list of headings, by its slug (`""` for the home page): what a link to the site can
    name after the `#`."""
    built = build(root, draw=diagrams.skip, raster=icons.skip)
    pages = {"": "index.html"} | {path.removesuffix("/index.html"): path for path in built if path.endswith("/index.html")}
    return {slug: set(re.findall(r'<(?:h[1-6]|section|nav)\b[^>]*? id="([^"]+)"', built[path].decode())) for slug, path in pages.items()}


def write(out: Path, root: Path = ROOT, stamp: Stamp | None = None) -> list[str]:
    """Writes the site into `out`, which must be empty or absent. Returns the paths written."""
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    files = build(root, stamp)
    for relative, data in files.items():
        path = out / posixpath.normpath(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return sorted(files)
