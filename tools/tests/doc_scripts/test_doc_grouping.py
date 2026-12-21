"""The grouping rule: every project declares one of `super_project:` and `standalone:`, and is not `standalone:` beside a coupling signal."""

from __future__ import annotations

import pytest
from _doc_fixtures import project
from doc_scripts import doc_grouping as grouping


def errors(root, **fields) -> list[str]:
    project(root, "new", **fields)
    return grouping.grouping_errors(root)


def test_a_project_that_joins_an_initiative_passes(root):
    assert errors(root, super_project="base") == []


def test_a_standalone_project_with_no_signal_passes(root):
    project(root, "other", super_project="base", decision="ADR-0002")
    assert errors(root, standalone="Nothing else builds on it.", decision="ADR-0003") == []


def test_a_topic_in_common_is_not_a_signal(root):
    project(root, "other", super_project="base", summary="secrets")
    assert errors(root, standalone="alone", summary="secrets") == []


@pytest.mark.parametrize(
    ("fields", "named"),
    [
        pytest.param({}, "declares neither `super_project:` nor `standalone:`", id="neither"),
        pytest.param({"super_project": "base", "standalone": "alone"}, "declares both `super_project:` and `standalone:`", id="both"),
    ],
)
def test_a_project_that_declares_neither_or_both_fails_and_names_the_project(root, fields, named):
    (message,) = errors(root, **fields)
    assert message.startswith("docs/projects/new.md:")
    assert named in message


@pytest.mark.parametrize(
    ("fields", "other", "signal"),
    [
        pytest.param({"depends_on": [{"project": "PROJ-other", "reason": "needs it"}]}, {}, "a `depends_on` entry on `PROJ-other`", id="it depends on another"),
        pytest.param(
            {}, {"depends_on": [{"project": "PROJ-new", "reason": "needs it"}]}, "`PROJ-other` waiting on it with `depends_on`", id="another depends on it"
        ),
        pytest.param({"decision": "ADR-0002"}, {"decision": "ADR-0002"}, "the decision lineage ADR-0002", id="the same lineage in decision"),
        pytest.param(
            {"decision": "ADR-0002"}, {"decision": "ADR-0003", "also_implements": ["ADR-0002"]}, "the decision lineage ADR-0002", id="also_implements"
        ),
        pytest.param({"also_implements": ["ADR-0002"]}, {"decision": "ADR-0002"}, "the decision lineage ADR-0002", id="its own also_implements"),
    ],
)
def test_a_standalone_project_beside_a_signal_fails_naming_the_signal(root, fields, other, signal):
    project(root, "other", super_project="base", **other)
    (message,) = errors(root, standalone="alone", **fields)
    assert "docs/projects/other.md" in message
    assert signal in message


def test_the_failure_says_to_join_the_initiative_the_other_project_has(root):
    project(root, "other", super_project="base", decision="ADR-0002")
    (message,) = errors(root, standalone="alone", decision="ADR-0002")
    assert "join its initiative with `super_project: base`" in message


def test_the_failure_says_to_form_an_initiative_when_the_other_project_has_none(root):
    project(root, "other", decision="ADR-0002")
    (message,) = [m for m in errors(root, standalone="alone", decision="ADR-0002") if m.startswith("docs/projects/new.md")]
    assert "give both a `super_project:` in this change and add the initiative to the list in docs/projects/README.md#initiatives" in message


def test_two_standalone_projects_on_one_lineage_are_each_coupled(root):
    project(root, "first", standalone="alone", decision="ADR-0002")
    project(root, "second", standalone="alone", decision="ADR-0002")
    messages = grouping.grouping_errors(root)
    assert [m.split(":")[0] for m in messages] == ["docs/projects/first.md", "docs/projects/second.md"]


def test_a_project_already_in_the_tree_that_declares_neither_is_judged(root):
    project(root, "old")
    (message,) = grouping.grouping_errors(root)
    assert message.startswith("docs/projects/old.md: declares neither")


def test_a_standalone_project_that_a_later_project_depends_on_fails(root):
    project(root, "old", standalone="alone")
    project(root, "later", super_project="base", depends_on=[{"project": "PROJ-old", "reason": "needs it"}])
    (message,) = grouping.grouping_errors(root)
    assert message.startswith("docs/projects/old.md:")
    assert "`PROJ-later` waiting on it with `depends_on`" in message


def test_the_readme_and_the_template_are_not_projects(root):
    (root / "docs/projects").mkdir(parents=True, exist_ok=True)
    (root / "docs/projects/README.md").write_text("# Projects\n", encoding="utf-8")
    (root / "docs/projects/TEMPLATE.md").write_text("# Template\n", encoding="utf-8")
    assert grouping.grouping_errors(root) == []
