"""The grouping rule: a project a change adds declares one of `super_project:` and `standalone:`, and is not `standalone:` beside a coupling signal."""

from __future__ import annotations

import pytest
from _doc_fixtures import project
from doc_scripts import doc_grouping as grouping

ADDED = ["docs/projects/new.md"]


def errors(root, **fields) -> list[str]:
    project(root, "new", **fields)
    return grouping.grouping_errors(ADDED, root)


def test_a_project_that_joins_an_initiative_passes(root):
    assert errors(root, super_project="base") == []


def test_a_standalone_project_with_no_signal_passes(root):
    project(root, "other", super_project="base", decision="ADR-0002/0")
    assert errors(root, standalone="Nothing else builds on it.", decision="ADR-0003/0") == []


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
        pytest.param({"decision": "ADR-0002/0"}, {"decision": "ADR-0002/1"}, "the decision lineage ADR-0002", id="the same lineage in decision"),
        pytest.param(
            {"decision": "ADR-0002/0"}, {"decision": "ADR-0003/0", "also_implements": ["ADR-0002/0"]}, "the decision lineage ADR-0002", id="also_implements"
        ),
        pytest.param({"also_implements": ["ADR-0002/0"]}, {"decision": "ADR-0002/0"}, "the decision lineage ADR-0002", id="its own also_implements"),
    ],
)
def test_a_standalone_project_beside_a_signal_fails_naming_the_signal(root, fields, other, signal):
    project(root, "other", super_project="base", **other)
    (message,) = errors(root, standalone="alone", **fields)
    assert "docs/projects/other.md" in message
    assert signal in message


def test_the_failure_says_to_join_the_initiative_the_other_project_has(root):
    project(root, "other", super_project="base", decision="ADR-0002/0")
    (message,) = errors(root, standalone="alone", decision="ADR-0002/0")
    assert "join its initiative with `super_project: base`" in message


def test_the_failure_says_to_form_an_initiative_when_the_other_project_has_none(root):
    project(root, "other", decision="ADR-0002/0")
    (message,) = errors(root, standalone="alone", decision="ADR-0002/0")
    assert "give both a `super_project:` in this change and add the initiative to the list in docs/projects/README.md#initiatives" in message


def test_two_projects_added_together_that_both_say_standalone_are_each_coupled(root):
    project(root, "first", standalone="alone", decision="ADR-0002/0")
    project(root, "second", standalone="alone", decision="ADR-0002/0")
    messages = grouping.grouping_errors(["docs/projects/first.md", "docs/projects/second.md"], root)
    assert [m.split(":")[0] for m in messages] == ["docs/projects/first.md", "docs/projects/second.md"]


def test_a_project_already_in_the_tree_is_not_judged(root):
    project(root, "old")
    assert grouping.grouping_errors([], root) == []


def test_a_path_that_is_not_a_project_doc_is_not_judged(root):
    project(root, "new")
    assert grouping.grouping_errors(["docs/projects/README.md", "docs/topics/new.md"], root) == []
