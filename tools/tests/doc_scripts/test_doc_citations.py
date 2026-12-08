"""Which lineages cite which: the links in each lineage's current revision, whichever revision they name."""

from __future__ import annotations

from pathlib import Path

from _doc_fixtures import revision, write_doc
from doc_scripts.doc_citations import lineage_citations
from doc_scripts.doc_frontmatter import load_lineages


def citations(root: Path) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    return lineage_citations(load_lineages(root), root)


def test_a_link_in_the_current_revision_is_cited_by_and_cites(root):
    revision(root, "0001-a", 0, status="accepted", body="# A\n\nSee [ADR 0002 (b)](../0002-b/revision-000.md).\n")
    revision(root, "0002-b", 0, status="accepted")
    cites, cited_by = citations(root)
    assert cites == {"ADR-0001": ["ADR-0002"], "ADR-0002": []}
    assert cited_by == {"ADR-0001": [], "ADR-0002": ["ADR-0001"]}


def test_a_lineage_that_cites_nothing_has_empty_lists(root):
    revision(root, "0001-a", 0, status="accepted", body="# A\n\nNo links, only [a heading](#a).\n")
    assert citations(root) == ({"ADR-0001": []}, {"ADR-0001": []})


def test_a_link_to_a_superseded_revision_cites_the_lineage(root):
    revision(root, "0001-a", 0, status="accepted", body="# A\n\n[old](../0002-b/revision-000.md#decision)\n")
    revision(root, "0002-b", 0, status="superseded", superseded_by=1)
    revision(root, "0002-b", 1, status="accepted", supersedes=0)
    cites, cited_by = citations(root)
    assert cites["ADR-0001"] == ["ADR-0002"]
    assert cited_by["ADR-0002"] == ["ADR-0001"]


def test_several_links_to_one_lineage_cite_it_once(root):
    revision(root, "0001-a", 0, status="accepted", body="# A\n\n[x](../0002-b/revision-000.md) and [y](../0002-b/revision-001.md)\n")
    revision(root, "0002-b", 0, status="superseded", superseded_by=1)
    revision(root, "0002-b", 1, status="accepted", supersedes=0)
    assert citations(root)[0]["ADR-0001"] == ["ADR-0002"]


def test_a_link_in_a_section_a_superseded_revision_no_longer_keeps_is_not_a_citation(root):
    revision(root, "0001-a", 0, status="superseded", superseded_by=1, body="# A\n\n## Problem\n\nThe problem.\n")
    revision(root, "0001-a", 1, status="accepted", supersedes=0, body="# A\n\n## Decision\n\nIt stands.\n")
    revision(root, "0003-c", 0, status="superseded", superseded_by=1, body="# C\n\n## Consequences\n\nSee [ADR 0001](../0001-a/revision-000.md).\n")
    revision(root, "0003-c", 1, status="accepted", supersedes=0, body="# C\n\n## Decision\n\nIt stands.\n")
    cites, cited_by = citations(root)
    assert cites["ADR-0003"] == []
    assert cited_by["ADR-0001"] == []


def test_a_link_in_the_current_revision_replaces_those_of_the_one_it_supersedes(root):
    revision(root, "0001-a", 0, status="accepted")
    revision(root, "0002-b", 0, status="accepted")
    revision(root, "0003-c", 0, status="superseded", superseded_by=1, body="# C\n\n[a](../0001-a/revision-000.md)\n")
    revision(root, "0003-c", 1, status="accepted", supersedes=0, body="# C\n\n[b](../0002-b/revision-000.md)\n")
    assert citations(root)[0]["ADR-0003"] == ["ADR-0002"]


def test_frontmatter_names_are_not_citations(root):
    revision(root, "0001-a", 0, status="accepted", related=["ADR-0002"], narrows="ADR-0002", relies_on=[{"adr": "ADR-0002", "reason": "its boundary"}])
    revision(root, "0002-b", 0, status="accepted")
    assert citations(root)[0]["ADR-0001"] == []


def test_a_link_to_itself_or_to_something_that_is_not_a_lineage_is_not_a_citation(root):
    write_doc(root, "docs/projects/one.md", {"id": "PROJ-one", "title": "one", "type": "project", "status": "not-started", "summary": "s"})
    revision(root, "0001-a", 0, status="accepted", body="# A\n\n[me](revision-000.md), [a project](../../projects/one.md), [away](https://x.example/a.md)\n")
    assert citations(root) == ({"ADR-0001": []}, {"ADR-0001": []})


def test_cited_by_lists_every_citing_lineage_in_order(root):
    revision(root, "0001-a", 0, status="accepted")
    revision(root, "0003-c", 0, status="accepted", body="# C\n\n[a](../0001-a/revision-000.md)\n")
    revision(root, "0002-b", 0, status="accepted", body="# B\n\n[a](../0001-a/revision-000.md)\n")
    assert citations(root)[1]["ADR-0001"] == ["ADR-0002", "ADR-0003"]
