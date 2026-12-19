"""Unit tests for doc_graph.py - the cross-document lineage, project,
dependency, and decision-gate rules. Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import pytest
from _doc_fixtures import assert_one_error, project, record, revision
from doc_scripts import doc_graph as graph


class TestHasOpenAssumptions:
    def test_bullets_under_the_heading_are_open(self):
        assert graph.has_open_assumptions("## Assumptions\n\n- **Claim:** x\n\n## Consequences\n")

    def test_no_heading_or_no_bullets_is_resolved(self):
        assert not graph.has_open_assumptions("## Context\n\ntext\n")
        assert not graph.has_open_assumptions("## Assumptions\n\nAll resolved.\n\n## Consequences\n- a bullet elsewhere\n")

    def test_section_at_end_of_file(self):
        assert graph.has_open_assumptions("## Assumptions\n\n- open\n")


class TestLineageErrors:
    def test_no_lineages_is_clean(self, root):
        assert graph.lineage_errors(root) == []

    def test_a_record_with_a_pending_copy_one_generation_on_is_clean(self, root):
        revision(root, "0013-secret-storage", 0, status="accepted")
        revision(root, "0013-secret-storage", 1, status="working")
        assert graph.lineage_errors(root) == []

    def test_a_pending_copy_must_be_one_generation_on(self, root):
        revision(root, "0001-a", 0, status="accepted")
        record(root, "0001-a", 2, pending=True, status="working")
        assert any("must be revision 1" in e for e in graph.lineage_errors(root))

    def test_a_pending_copy_may_be_approved(self, root):
        revision(root, "0001-a", 0, status="accepted")
        revision(root, "0001-a", 1, status="approved")
        assert graph.lineage_errors(root) == []

    def test_a_pending_copy_with_another_title_is_refused(self, root):
        revision(root, "0001-a", 0, status="accepted")
        revision(root, "0001-a", 1, title="A different problem")
        assert any("'title' differs" in e for e in graph.lineage_errors(root))

    def test_a_pending_copy_with_another_short_name_is_refused(self, root):
        revision(root, "0001-a", 0, status="accepted")
        revision(root, "0001-a", 1, short="Another name")
        assert any("'short' differs" in e for e in graph.lineage_errors(root))

    def test_duplicate_lineage_number(self, root):
        revision(root, "0001-a", 0)
        revision(root, "0001-b", 0)
        assert any("also used by" in e for e in graph.lineage_errors(root))

    def test_short_name_is_unique_across_lineages_ignoring_case(self, root):
        revision(root, "0001-a", 0, short="Secret storage")
        revision(root, "0002-b", 0, short="secret STORAGE")
        assert_one_error(graph.lineage_errors(root), "short name 'secret STORAGE' is already used by ADR-0001")

    def test_relies_on_must_name_a_lineage_that_exists(self, root):
        revision(root, "0001-a", 0, relies_on=[{"adr": "ADR-0008", "reason": "Presupposes its boundary."}])
        assert_one_error(graph.lineage_errors(root), "relies_on ADR-0008", "isn't a lineage")
        revision(root, "0008-b", 0)
        assert graph.lineage_errors(root) == []

    def test_former_id_must_not_be_a_live_lineage(self, root):
        revision(root, "0013-a", 0, status="accepted", former_ids=["ADR-0027"])
        assert graph.lineage_errors(root) == []
        revision(root, "0027-b", 0)
        assert_one_error(graph.lineage_errors(root), "still a live lineage")

    def test_former_id_claimed_twice(self, root):
        revision(root, "0001-a", 0, former_ids=["ADR-0050"])
        revision(root, "0002-b", 0, former_ids=["ADR-0050"])
        assert_one_error(graph.lineage_errors(root), "already claimed")


OPEN_ASSUMPTIONS = "## Assumptions\n\n- **Claim:** it works\n"


class TestOpenAssumptionErrors:
    def test_approved_and_accepted_cannot_carry_open_assumptions(self, root):
        for status in ("approved", "accepted"):
            revision(root, f"000{1 if status == 'approved' else 2}-x", 0, status=status, body=OPEN_ASSUMPTIONS)
        errors = graph.open_assumption_errors(root)
        assert len(errors) == 2, errors

    def test_working_may_carry_them_and_resolved_docs_pass(self, root):
        revision(root, "0001-x", 0, status="working", body=OPEN_ASSUMPTIONS)
        revision(root, "0002-y", 0, status="accepted", body="## Context\n\nfacts\n")
        assert graph.open_assumption_errors(root) == []


DECISION_GATE_ALLOWED = {
    "not-started": {"working", "approved"},
    "de-risking": {"working"},
    "building": {"approved"},
    "done": {"accepted"},
}
DECISION_GATE_REVISION_STATUSES = ["working", "approved", "accepted", "abandoned", "retired"]


def plan(*statuses: str) -> str:
    rows = "\n".join(f"| {i} | Stage {i} | {status} | done |" for i, status in enumerate(statuses, 1))
    return f"# t\n\n## Execution plan\n\n| # | Stage | Status | Exit condition |\n| :-: | :--- | :--- | :--- |\n{rows}\n"


class TestStageTable:
    def errors(self, root, status, *stages):
        path = project(root, "p", status=status)
        path.write_text(path.read_text(encoding="utf-8") + "\n" + plan(*stages), encoding="utf-8")
        return graph.project_errors(root)

    @pytest.mark.parametrize("stage", ["In progress", "Done"])
    def test_not_started_with_a_started_stage_fails(self, root, stage):
        assert_one_error(self.errors(root, "not-started", "Not started", stage), "not-started", stage)

    def test_building_with_no_stage_started_fails(self, root):
        assert_one_error(self.errors(root, "building", "Not started", "Not started"), "building", "no stage has started")

    @pytest.mark.parametrize("stage", ["In progress", "Done"])
    def test_de_risking_with_a_stage_started_fails(self, root, stage):
        assert_one_error(self.errors(root, "de-risking", "Not started", stage), "de-risking", stage, "nothing builds")

    @pytest.mark.parametrize(
        ("status", "stages"),
        [
            ("not-started", ("Not started", "Not started")),
            ("de-risking", ("Not started", "Not started")),
            ("building", ("Done", "Not started")),
            ("building", ("Done", "Done")),
        ],
    )
    def test_a_status_that_matches_the_table_passes(self, root, status, stages):
        assert self.errors(root, status, *stages) == []

    def test_a_doc_with_no_stage_rows_is_not_judged(self, root):
        project(root, "p", status="building")
        assert graph.project_errors(root) == []


class TestStageKinds:
    """A stage is a change that merges with its docs (ADR 0037 revision 5)."""

    def errors(self, root, *stages):
        path = project(root, "p", status="building")
        rows = "\n".join(f"| {i} | {title} | {status} | done |" for i, (title, status) in enumerate(stages, 1))
        table = f"\n## Execution plan\n\n| # | Stage | Status | Exit condition |\n| :-: | :--- | :--- | :--- |\n{rows}\n"
        path.write_text(path.read_text(encoding="utf-8") + table, encoding="utf-8")
        return graph.project_errors(root)

    @pytest.mark.parametrize(
        ("title", "kind"),
        [
            ("Spike: the proxy", "a spike"),
            ("Spikes: proxy and bridge", "a spike"),
            ("Resolve the assumptions and place the file", "an assumption stage"),
            ("Settle the decision's assumptions", "an assumption stage"),
            ("Verify the decision", "an assumption stage"),
            ("De-risk the sandbox", "an assumption stage"),
            ("Write the decision for the runtime", "a decision stage"),
            ("Decide the fate of the templates", "a decision stage"),
            ("Accept the decision", "an acceptance stage"),
            ("Acceptance", "an acceptance stage"),
            ("Docs", "a docs-only stage"),
            ("Document the workflow", "a docs-only stage"),
            ("Roll out and verify", "an operational run"),
            ("Rebuild drill", "an operational run"),
            ("Production migration", "an operational run"),
            ("Convert the live bucket", "an operational run"),
        ],
    )
    @pytest.mark.parametrize("status", ["Not started", "In progress"])
    def test_a_stage_that_is_not_a_build_change_fails(self, root, title, kind, status):
        errors = self.errors(root, (title, status), ("Build it", "In progress"))
        assert_one_error(errors, title, kind, status)

    def test_a_finished_one_stays_as_history(self, root):
        assert self.errors(root, ("Spike: the proxy", "Done"), ("Accept the decision", "Done"), ("Build it", "In progress")) == []

    @pytest.mark.parametrize(
        "title",
        [
            "Build it, after the spike",
            "Trial the proxy",
            "The first quarter of exercises",
            "Decommission VM 401",
            "Verify at restore",
            "The answer-file renderer and its tests",
            "Docker image for the proxy",
        ],
    )
    def test_a_build_stage_that_only_resembles_one_passes(self, root, title):
        assert self.errors(root, (title, "In progress")) == []


class TestPlan:
    def errors(self, root, revision_status, **fields):
        revision(root, "0001-a", 0, status=revision_status)
        project(root, "p", status="not-started", decision="ADR-0001", **fields)
        return graph.project_errors(root)

    def test_a_project_on_a_working_decision_must_be_a_draft(self, root):
        assert_one_error(self.errors(root, "working"), "working", "plan: draft")

    def test_a_confirmed_plan_on_a_working_decision_fails(self, root):
        assert_one_error(self.errors(root, "working", plan="confirmed"), "plan: draft")

    def test_a_draft_on_a_working_decision_passes(self, root):
        assert self.errors(root, "working", plan="draft") == []

    @pytest.mark.parametrize("fields", [{}, {"plan": "draft"}, {"plan": "confirmed"}])
    def test_an_approved_decision_takes_any_plan(self, root, fields):
        assert self.errors(root, "approved", **fields) == []


class TestProjectErrors:
    def test_no_projects_is_clean(self, root):
        assert graph.project_errors(root) == []

    def test_dependencies_must_exist(self, root):
        project(root, "a", depends_on=[{"project": "PROJ-ghost", "reason": "x"}])
        assert_one_error(graph.project_errors(root), "isn't a project doc")

    def test_self_dependency(self, root):
        project(root, "a", depends_on=[{"project": "PROJ-a", "reason": "x"}])
        assert_one_error(graph.project_errors(root), "depends_on itself")

    def test_dependency_cycle(self, root):
        project(root, "a", depends_on=[{"project": "PROJ-b", "reason": "x"}])
        project(root, "b", depends_on=[{"project": "PROJ-c", "reason": "x"}])
        project(root, "c", depends_on=[{"project": "PROJ-a", "reason": "x"}])
        errors = graph.project_errors(root)
        assert len(errors) == 1, errors
        assert "PROJ-a -> PROJ-b -> PROJ-c -> PROJ-a" in errors[0]

    def test_acyclic_diamond_is_clean(self, root):
        project(root, "base")
        project(root, "left", depends_on=[{"project": "PROJ-base", "reason": "x"}])
        project(root, "right", depends_on=[{"project": "PROJ-base", "reason": "x"}])
        project(root, "top", depends_on=[{"project": "PROJ-left", "reason": "x"}, {"project": "PROJ-right", "reason": "x"}])
        assert graph.project_errors(root) == []

    def test_duplicate_project_ids(self, root):
        project(root, "a")
        project(root, "b", id="PROJ-a")
        assert_one_error(graph.project_errors(root), "also used by")

    @pytest.mark.parametrize(
        ("project_status", "n", "rev_status"),
        [
            pytest.param(project_status, n, rev_status, id=f"{project_status}-project-{rev_status}-revision")
            for project_status in DECISION_GATE_ALLOWED
            for n, rev_status in enumerate(DECISION_GATE_REVISION_STATUSES, start=1)
        ],
    )
    def test_decision_gate_matrix(self, root, project_status, n, rev_status):
        for i, status in enumerate(DECISION_GATE_REVISION_STATUSES, start=1):
            revision(root, f"{i:04d}-x", 0, status=status)
        project(root, "p", status=project_status, decision=f"ADR-{n:04d}", plan="draft")
        errors = graph.project_errors(root)
        if rev_status in DECISION_GATE_ALLOWED[project_status]:
            assert errors == []
        else:
            assert_one_error(errors, f"but it is {rev_status}")

    def test_a_revision_dropping_back_to_working_stops_a_building_project(self, root):
        revision(root, "0001-x", 0, status="approved")
        project(root, "p", status="building", decision="ADR-0001", plan="draft")
        assert graph.project_errors(root) == []
        revision_path = root / "docs/decisions/0001-x.md"
        revision_path.write_text(revision_path.read_text(encoding="utf-8").replace("status: approved", "status: working"), encoding="utf-8")
        assert_one_error(graph.project_errors(root), "needs decision ADR-0001 to be approved")

    def test_unresolvable_decision(self, root):
        project(root, "p", status="building", decision="ADR-0099")
        assert_one_error(graph.project_errors(root), "doesn't resolve")

    @pytest.mark.parametrize("sibling_status", ["not-started", "building"])
    def test_done_may_name_an_approved_revision_while_a_sibling_is_unfinished(self, root, sibling_status):
        revision(root, "0001-x", 0, status="approved")
        project(root, "closing", status="done", decision="ADR-0001")
        project(root, "sibling", status=sibling_status, decision="ADR-0001")
        assert graph.project_errors(root) == []

    def test_done_naming_an_approved_revision_needs_an_unfinished_sibling(self, root):
        revision(root, "0001-x", 0, status="approved")
        project(root, "alone", status="done", decision="ADR-0001")
        assert_one_error(graph.project_errors(root), "another project not at done names it")

    def test_only_done_siblings_do_not_count(self, root):
        revision(root, "0001-x", 0, status="approved")
        project(root, "a", status="done", decision="ADR-0001")
        project(root, "b", status="done", decision="ADR-0001")
        errors = graph.project_errors(root)
        assert len(errors) == 2, errors

    def test_also_implements_is_not_naming(self, root):
        revision(root, "0001-x", 0, status="approved")
        project(root, "closing", status="done", decision="ADR-0001")
        project(root, "other", status="not-started", also_implements=["ADR-0001"])
        assert_one_error(graph.project_errors(root), "another project not at done names it")

    def test_a_sibling_on_a_different_revision_is_not_a_sibling(self, root):
        revision(root, "0001-x", 0, status="approved")
        revision(root, "0001-x", 1, status="working")
        project(root, "closing", status="done", decision="ADR-0001")
        project(root, "other", status="not-started", decision="ADR-0001/next", plan="draft")
        assert_one_error(graph.project_errors(root), "another project not at done names it")

    def test_a_sibling_does_not_let_done_name_a_working_revision(self, root):
        revision(root, "0001-x", 0, status="working")
        project(root, "closing", status="done", decision="ADR-0001", plan="draft")
        project(root, "sibling", status="not-started", decision="ADR-0001", plan="draft")
        assert_one_error(graph.project_errors(root), "closing.md: status: done needs decision ADR-0001")

    def test_an_accepted_revision_with_an_unfinished_sibling_is_still_refused(self, root):
        revision(root, "0001-x", 0, status="accepted")
        project(root, "closing", status="done", decision="ADR-0001")
        project(root, "sibling", status="building", decision="ADR-0001")
        assert_one_error(graph.project_errors(root), "sibling.md: status: building needs decision ADR-0001 to be approved, but it is accepted")

    def test_projects_without_a_decision_are_never_gated(self, root):
        for i, status in enumerate(("not-started", "de-risking", "building", "done")):
            project(root, f"p{i}", status=status)
        assert graph.project_errors(root) == []


class TestHeadingErrors:
    def test_revision_zero_opens_with_its_number_and_title(self, root):
        revision(root, "0013-secret-storage", 0, body="# 0013. Secret storage\n\n## Context\n")
        assert graph.heading_errors(root) == []

    @pytest.mark.parametrize(
        "heading",
        [
            pytest.param("# Secret storage", id="no-number"),
            pytest.param("# 0013. Where secrets live", id="other-title"),
            pytest.param("# 0014. Secret storage", id="other-number"),
        ],
    )
    def test_a_record_with_another_heading_is_refused(self, root, heading):
        revision(root, "0013-secret-storage", 0, body=f"{heading}\n")
        assert_one_error(graph.heading_errors(root), "0013-secret-storage.md", "'# 0013. Secret storage'")

    def test_a_status_body_line_is_refused_in_any_revision(self, root):
        revision(root, "0013-secret-storage", 0, body="# 0013. Secret storage\n\n**Status:** Accepted\n")
        assert_one_error(graph.heading_errors(root), "0013-secret-storage.md", "'**Status:**' body line")

    def test_status_wording_inside_prose_is_not_a_status_line(self, root):
        revision(root, "0013-secret-storage", 0, body="# 0013. Secret storage\n\nThe **Status:** field is not repeated here.\n")
        assert graph.heading_errors(root) == []


class TestWeightErrors:
    def light(self, root, body, **overrides):
        return revision(root, "0013-secret-storage", 0, body=body, weight="light", **overrides)

    def test_a_short_light_revision_with_the_allowed_sections_is_clean(self, root):
        self.light(root, "# 0013. Secret storage\n\n## Problem\n\nx\n\n## Decision\n\ny\n\n## Reconsideration triggers\n\nz\n")
        assert graph.weight_errors(root) == []

    @pytest.mark.parametrize("heading", graph.LIGHT_FORBIDDEN_SECTIONS)
    def test_a_light_revision_cannot_carry_a_full_section(self, root, heading):
        self.light(root, f"# 0013. Secret storage\n\n## {heading}\n\nx\n")
        assert_one_error(graph.weight_errors(root), "weight: light", f"## {heading}")

    def test_a_light_revision_over_the_length_is_refused(self, root):
        self.light(root, "# 0013. Secret storage\n\n" + "word " * (graph.LIGHT_MAX_WORDS + 1))
        assert_one_error(graph.weight_errors(root), "words")

    def test_a_light_revision_at_the_length_is_clean(self, root):
        self.light(root, "word " * graph.LIGHT_MAX_WORDS)
        assert graph.weight_errors(root) == []

    def test_a_full_revision_may_be_long_and_carry_every_section(self, root):
        revision(root, "0013-secret-storage", 0, body="## Invariants\n\n## Non-goals\n\n## Validation\n\n" + "word " * 2000)
        revision(root, "0014-other", 0, weight="full", body="## Invariants\n\nx\n")
        assert graph.weight_errors(root) == []
