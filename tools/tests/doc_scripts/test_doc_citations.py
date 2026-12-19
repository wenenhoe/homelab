"""Which lineages cite which: the links in each lineage's current revision, whichever revision they name."""

from __future__ import annotations

from pathlib import Path

from _doc_fixtures import revision, write_doc
from doc_scripts.doc_citations import lineage_citations
from doc_scripts.doc_frontmatter import load_lineages


def citations(root: Path) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    return lineage_citations(load_lineages(root), root)


def test_a_link_in_the_current_revision_is_cited_by_and_cites(root):
    revision(root, "0001-a", 0, status="accepted", body="# A\n\nSee [ADR 0002 (b)](0002-b.md).\n")
    revision(root, "0002-b", 0, status="accepted")
    cites, cited_by = citations(root)
    assert cites == {"ADR-0001": ["ADR-0002"], "ADR-0002": []}
    assert cited_by == {"ADR-0001": [], "ADR-0002": ["ADR-0001"]}


def test_a_lineage_that_cites_nothing_has_empty_lists(root):
    revision(root, "0001-a", 0, status="accepted", body="# A\n\nNo links, only [a heading](#a).\n")
    assert citations(root) == ({"ADR-0001": []}, {"ADR-0001": []})


def test_several_links_to_one_lineage_cite_it_once(root):
    revision(root, "0001-a", 0, status="accepted", body="# A\n\n[x](0002-b.md) and [y](0002-b.next.md)\n")
    revision(root, "0002-b", 0, status="accepted")
    revision(root, "0002-b", 1, status="working")
    assert citations(root)[0]["ADR-0001"] == ["ADR-0002"]


def test_a_reliance_in_frontmatter_is_not_a_citation(root):
    revision(root, "0001-a", 0, status="accepted", relies_on=[{"adr": "ADR-0002", "reason": "its boundary"}])
    revision(root, "0002-b", 0, status="accepted")
    assert citations(root)[0]["ADR-0001"] == []


def test_a_link_to_itself_or_to_something_that_is_not_a_lineage_is_not_a_citation(root):
    write_doc(root, "docs/projects/one.md", {"id": "PROJ-one", "title": "one", "type": "project", "status": "not-started", "summary": "s"})
    revision(root, "0001-a", 0, status="accepted", body="# A\n\n[me](0001-a.md), [a project](../projects/one.md), [away](https://x.example/a.md)\n")
    assert citations(root) == ({"ADR-0001": []}, {"ADR-0001": []})


def test_cited_by_lists_every_citing_lineage_in_order(root):
    revision(root, "0001-a", 0, status="accepted")
    revision(root, "0003-c", 0, status="accepted", body="# C\n\n[a](0001-a.md)\n")
    revision(root, "0002-b", 0, status="accepted", body="# B\n\n[a](0001-a.md)\n")
    assert citations(root)[1]["ADR-0001"] == ["ADR-0002", "ADR-0003"]
