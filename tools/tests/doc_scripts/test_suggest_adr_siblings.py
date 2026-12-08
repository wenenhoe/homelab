"""Tests for suggest_adr_siblings.py: the ranking, what it leaves out, and that it prints and changes nothing."""

from __future__ import annotations

from pathlib import Path

import pytest
from _doc_fixtures import revision
from doc_scripts import suggest_adr_siblings as tool
from doc_scripts.doc_frontmatter import load_lineages

PROXY = "Caddy proxy certificates for proxied apps"


def body(problem: str = "A problem.", extra: str = "") -> str:
    return f"# 0009. T\n\n## Problem\n\n{problem}\n\n## Decision\n\n{extra}A decision.\n"


def draft(root: Path, problem: str, topic: str = "secrets-store", **fields) -> Path:
    return revision(root, "0050-draft", 0, topic=topic, short="Draft", summary="A draft.", body=body(problem, fields.pop("extra", "")), **fields)


def ranked(root: Path, path: Path, **kwargs) -> list[str]:
    return [lineage.id for lineage, _ in tool.siblings(path, load_lineages(root), root, **kwargs)]


def test_the_lineages_of_the_topic_are_ranked_by_the_words_they_share(root):
    revision(root, "0001-few", 0, status="accepted", short="Vault", summary="Where vault keys live.", body=body("Keys."))
    revision(root, "0002-many", 0, status="accepted", short="Vault keys rotation", summary="How vault keys rotate.", body=body("Rotation of vault keys."))
    path = draft(root, "Vault keys need a rotation schedule.")
    assert ranked(root, path) == ["ADR-0002", "ADR-0001"]


def test_equal_scores_are_ordered_by_number(root):
    revision(root, "0002-b", 0, status="accepted", short="Rotation", summary="Rotation.", body=body("x."))
    revision(root, "0001-a", 0, status="accepted", short="Rotation", summary="Rotation.", body=body("x."))
    assert ranked(root, draft(root, "Rotation of something.")) == ["ADR-0001", "ADR-0002"]


def test_only_lineages_of_the_drafts_topic_are_ranked(root):
    revision(root, "0001-same", 0, status="accepted", topic="secrets-store", short="Rotation", summary="Rotation.")
    revision(root, "0002-other", 0, status="accepted", topic="deployment-platform", short="Rotation", summary="Rotation.")
    assert ranked(root, draft(root, "Rotation of keys.")) == ["ADR-0001"]


def test_a_lineage_the_draft_already_links_is_left_out(root):
    revision(root, "0001-cited", 0, status="accepted", short="Rotation", summary="Rotation.")
    revision(root, "0002-other", 0, status="accepted", short="Rotation", summary="Rotation.")
    path = draft(root, "Rotation of keys.", extra="See [ADR 0001 (Rotation)](../0001-cited/revision-000.md).\n")
    assert ranked(root, path) == ["ADR-0002"]


def test_the_drafts_own_lineage_is_left_out(root):
    revision(root, "0001-a", 0, status="accepted", short="Rotation", summary="Rotation.")
    path = draft(root, "Rotation of keys.")
    assert ranked(root, path) == ["ADR-0001"]


def test_a_lineage_that_shares_no_word_is_not_listed(root):
    revision(root, "0001-a", 0, status="accepted", short="Backups", summary="Archives.", body=body("Tapes."))
    assert ranked(root, draft(root, "Rotation of keys.")) == []


@pytest.mark.parametrize("status", ["abandoned", "retired"])
def test_a_lineage_that_no_longer_answers_its_problem_is_not_listed(root, status):
    revision(root, "0001-a", 0, status=status, short="Rotation", summary="Rotation.")
    assert ranked(root, draft(root, "Rotation of keys.")) == []


def test_only_the_top_few_are_listed(root):
    for number in range(1, 5):
        revision(root, f"000{number}-a", 0, status="accepted", short="Rotation", summary="Rotation.")
    assert ranked(root, draft(root, "Rotation of keys."), top=2) == ["ADR-0001", "ADR-0002"]


def test_a_plural_matches_its_singular_and_a_stop_word_matches_nothing(root):
    revision(root, "0001-a", 0, status="accepted", short="Key", summary="Which one.", body=body("Which one."))
    assert tool.words({"short": "Keys", "summary": "The one"}, "") == {"key"}
    assert ranked(root, draft(root, "Keys, and which one.")) == ["ADR-0001"]


def test_the_output_names_each_lineage_with_its_summary_and_the_words(root):
    revision(root, "0001-a", 0, status="accepted", short="Vault", summary="Where vault keys live.")
    out = tool.render(draft(root, "Vault keys."), load_lineages(root), root)
    assert "- ADR-0001 (Vault), accepted: Where vault keys live.\n  shares: key, vault\n" in out


def test_nothing_to_list_says_none(root):
    out = tool.render(draft(root, "Rotation of keys."), load_lineages(root), root)
    assert "- none\n" in out


def test_running_it_prints_and_changes_no_file(root, capsys):
    revision(root, "0001-a", 0, status="accepted", short="Rotation", summary="Rotation.")
    path = draft(root, "Rotation of keys.")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert tool.main([str(path), "--root", str(root)]) == 0
    assert "ADR-0001 (Rotation)" in capsys.readouterr().out
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_a_draft_with_no_topic_is_refused(root, capsys):
    path = root / "draft.md"
    path.write_text("---\nshort: x\n---\n\n# T\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        tool.main([str(path), "--root", str(root)])
    assert "has no `topic:`" in capsys.readouterr().err
