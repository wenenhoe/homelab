"""Tests for the single-file decision record (ADR 0037 revision 9): the loader, the revision log, the rules a record and its
pending copy keep, the pins a project uses, and the checks that hold an accepted record still. Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _doc_fixtures import GitRepo, assert_one_error, log_table, project, record, revision
from doc_scripts import check_accepted_records as accepted_cli
from doc_scripts import doc_frontmatter as fm_mod
from doc_scripts import doc_frozen as frozen
from doc_scripts import doc_graph as graph
from doc_scripts import doc_log, doc_retired, doc_scope, generate_doc_indexes, renumber_adr_patches

SLUG = "0013-secret-storage"


class TestLoading:
    def test_a_record_is_a_lineage_of_one_file(self, root):
        record(root, SLUG, 2)
        (lineage,) = fm_mod.load_lineages(root)
        assert (lineage.id, lineage.flat, lineage.slug) == ("ADR-0013", True, SLUG)
        assert lineage.current().number == 2
        assert lineage.pending_successors() == []

    def test_its_pending_copy_is_the_next_revision(self, root):
        record(root, SLUG, 2)
        record(root, SLUG, 3, pending=True)
        (lineage,) = fm_mod.load_lineages(root)
        assert [r.number for r in lineage.revisions] == [2, 3]
        assert lineage.current().number == 2
        assert [r.number for r in lineage.pending_successors()] == [3]

    def test_a_pending_copy_without_its_file_is_rejected(self, root):
        record(root, SLUG, 1, pending=True)
        with pytest.raises(SystemExit, match="needs the file it replaces"):
            fm_mod.load_lineages(root)

    def test_both_forms_load_side_by_side(self, root):
        record(root, SLUG, 0)
        revision(root, "0014-other", 0, status="accepted")
        assert [lineage.flat for lineage in fm_mod.load_lineages(root)] == [True, False]

    def test_a_single_file_record_has_no_supersession_fields(self, root):
        with pytest.raises(SystemExit, match="not a field of a single-file record"):
            fm_mod.read_frontmatter(record(root, SLUG, 1, supersedes=0))

    def test_a_single_file_record_is_never_superseded(self, root):
        with pytest.raises(SystemExit, match="never 'superseded'"):
            fm_mod.read_frontmatter(record(root, SLUG, 1, status="superseded"))

    def test_a_pending_copy_is_working_or_approved(self, root):
        record(root, SLUG, 0)
        with pytest.raises(SystemExit, match="'working' or 'approved'"):
            fm_mod.read_frontmatter(record(root, SLUG, 1, pending=True, status="accepted"))

    def test_the_id_must_match_the_file_name(self, root):
        with pytest.raises(SystemExit, match="doesn't match its file name"):
            fm_mod.read_frontmatter(record(root, SLUG, 0, id="ADR-0099"))


class TestPins:
    @pytest.fixture
    def lineage(self, root):
        record(root, SLUG, 2)
        record(root, SLUG, 3, pending=True)
        return fm_mod.load_lineages(root)[0]

    def test_a_bare_pin_is_the_file_and_next_is_the_copy(self, lineage):
        assert lineage.pin(None).number == 2
        assert lineage.pin("next").number == 3

    def test_next_with_no_copy_names_nothing(self, root):
        record(root, SLUG, 2)
        assert fm_mod.load_lineages(root)[0].pin("next") is None

    @pytest.mark.parametrize("ref", ["ADR-0013", "ADR-0013/next", "ADR-0013/2"])
    def test_every_pin_form_is_a_reference(self, ref):
        assert fm_mod.REVISION_REF_RE.match(ref)

    def test_a_project_builds_on_the_pending_copy(self, root):
        record(root, SLUG, 2)
        record(root, SLUG, 3, pending=True, status="approved")
        project(root, "p", status="building", decision="ADR-0013/next")
        assert not [e for e in graph.project_errors(root) if "decision" in e]

    def test_a_project_on_the_file_follows_the_files_state(self, root):
        record(root, SLUG, 0, status="working")
        project(root, "p", status="building", decision="ADR-0013", plan="draft")
        assert_one_error(graph.project_errors(root), "needs decision ADR-0013 to be approved", "working")

    def test_a_pin_that_names_nothing_is_reported(self, root):
        record(root, SLUG, 2)
        project(root, "p", status="not-started", decision="ADR-0013/next")
        assert_one_error(graph.project_errors(root), "doesn't resolve")


class TestLog:
    def errors(self, revision_no, status="accepted", pending=False, table=None):
        body = "# 0013. t\n\n## Decision\n\nD\n\n" + (table if table is not None else log_table(revision_no, accepted=status == "accepted" and not pending))
        return doc_log.log_errors(body, revision_no, status, pending)

    def test_a_complete_log_is_clean(self):
        assert self.errors(2) == []

    def test_a_draft_and_a_pending_copy_have_no_date_on_their_own_row(self):
        assert self.errors(0, status="working") == []
        assert self.errors(3, status="working", pending=True) == []

    def test_a_draft_that_is_dated_fails(self):
        assert_one_error(self.errors(0, status="working", table=log_table(0, accepted=True)), "not accepted yet")

    def test_an_accepted_file_needs_a_date_on_its_own_row(self):
        assert_one_error(self.errors(1, table=log_table(1, accepted=False)), "accepted but its log row has no Accepted date")

    def test_rows_must_run_from_the_revision_down_to_zero(self):
        assert_one_error(self.errors(2, table=log_table(1)), "run from the file's revision 2 down to 0")

    def test_a_replaced_row_needs_a_date_and_a_reason(self):
        table = log_table(1).replace("| 0 | 2026-01-01 |", "| 0 |  |").replace("| Why 1 |", "|  |")
        errors = self.errors(1, table=table)
        assert any("revision 0 of the log has no Accepted date" in e for e in errors)
        assert any("revision 1 of the log has no Why" in e for e in errors)

    def test_the_log_is_the_last_section(self):
        body = "# 0013. t\n\n" + log_table(0) + "\n## Consequences\n\nAfter.\n"
        assert_one_error(doc_log.log_errors(body, 0, "accepted"), "'## Consequences' section after the log")

    def test_a_file_without_a_log_fails(self):
        assert_one_error(doc_log.log_errors("# 0013. t\n", 0, "accepted"), "no '## Revision log' section")

    def test_a_wrong_column_set_fails(self):
        body = "# 0013. t\n\n## Revision log\n\n| Rev | Date |\n| :-- | :-- |\n| 0 | 2026-01-01 |\n"
        assert any("columns are Rev, Date" in e for e in doc_log.log_errors(body, 0, "accepted"))

    def test_a_date_must_be_a_date(self):
        assert any("not a date" in e for e in self.errors(0, table=log_table(0).replace("2026-01-01", "Tuesday")))


class TestRecordRules:
    def test_a_clean_record_and_copy(self, root):
        record(root, SLUG, 1)
        record(root, SLUG, 2, pending=True)
        assert graph.lineage_errors(root) == []
        assert graph.heading_errors(root) == []

    def test_the_copy_is_one_generation_on(self, root):
        record(root, SLUG, 1)
        record(root, SLUG, 3, pending=True)
        assert any("must be revision 2" in e for e in graph.lineage_errors(root))

    def test_the_copy_keeps_the_files_history(self, root):
        record(root, SLUG, 1)
        record(
            root,
            SLUG,
            2,
            pending=True,
            body=f"# 0013. Secret storage\n\n## Decision\n\nD\n\n{log_table(2, accepted=False).replace('What changed in 0', 'Reworded')}",
        )
        assert any("differ from those of" in e for e in graph.lineage_errors(root))

    def test_only_one_revision_is_approved(self, root):
        record(root, SLUG, 0, status="approved")
        record(root, SLUG, 1, pending=True, status="approved")
        assert any("are all approved" in e for e in graph.lineage_errors(root))

    def test_a_light_record_is_working_accepted_or_retired(self, root):
        record(root, SLUG, 0, status="approved", weight="light")
        assert any("weight: light is working, accepted or retired, not approved" in e for e in graph.lineage_errors(root))

    def test_the_heading_names_the_number_and_the_title(self, root):
        record(root, SLUG, 0, body=f"# Something else\n\n{log_table(0)}")
        assert_one_error(graph.heading_errors(root), "the first heading must be '# 0013. Secret storage'")

    def test_a_pending_copy_may_not_be_accepted_text_without_assumptions_resolved(self, root):
        record(root, SLUG, 0)
        record(
            root, SLUG, 1, pending=True, status="approved", body=f"# 0013. Secret storage\n\n## Assumptions\n\n- **Claim:** x\n\n{log_table(1, accepted=False)}"
        )
        assert any("open Assumptions entry" in e for e in graph.open_assumption_errors(root))


class TestFrozenRevision:
    BASE = f"---\nrevision: 1\nstatus: accepted\n---\n\n## Decision\n\nOld.\n\n{log_table(1)}"

    def head(self, revision_no, decision="New.", table=None):
        return f"---\nrevision: {revision_no}\nstatus: accepted\n---\n\n## Decision\n\n{decision}\n\n{table or log_table(revision_no)}"

    def test_a_decision_change_with_the_next_revision_and_its_row_passes(self):
        assert frozen.frozen_errors([("p.md", self.BASE, self.head(2))], set()) == []

    def test_a_decision_change_without_a_bump_fails(self):
        errors = frozen.frozen_errors([("p.md", self.BASE, self.head(1))], set())
        assert_one_error(errors, "changes ## Decision", "raise `revision:` by one")

    def test_a_bump_without_its_log_row_fails(self):
        assert frozen.frozen_errors([("p.md", self.BASE, self.head(2, table=log_table(1)))], set())

    def test_a_bump_of_two_fails(self):
        assert frozen.frozen_errors([("p.md", self.BASE, self.head(3))], set())


class TestAcceptedRecordCheck:
    BODY = "# 0001. Secret storage\n\n## Problem\n\nA problem.\n\n## Decision\n\nRun a proxy.\n\n"

    @pytest.fixture
    def repo(self, root: Path) -> GitRepo:
        repo = GitRepo(root, accepted_cli)
        repo.git("init", "-q")
        repo.git("checkout", "-q", "-b", "main")
        record(root, "0001-x", 0, body=self.BODY + log_table(0))
        repo.commit("base")
        return repo

    def rewrite(self, repo, revision_no, decision):
        path = repo.root / "docs/decisions/0001-x.md"
        text = path.read_text(encoding="utf-8").replace("Run a proxy.", decision).replace("revision: 0", f"revision: {revision_no}")
        if revision_no:
            text = text.replace("## Revision log\n\n", "## Revision log\n\n").replace(
                "| :--- | :--- | :--- | :--- |\n", f"| :--- | :--- | :--- | :--- |\n| {revision_no} | 2026-02-01 | It changed | Because |\n", 1
            )
        path.write_text(text, encoding="utf-8")

    def test_changing_a_decision_without_a_revision_fails(self, repo):
        repo.branch()
        self.rewrite(repo, 0, "Run two proxies.")
        repo.commit("quietly change")
        code, out = repo.pr()
        assert code == 1, out
        assert "docs/decisions/0001-x.md" in out

    def test_a_new_revision_with_its_row_passes(self, repo):
        repo.branch()
        self.rewrite(repo, 1, "Run two proxies.")
        repo.commit("revise")
        code, out = repo.pr()
        assert code == 0, out

    def test_a_removed_record_fails_unless_its_number_is_listed(self, repo):
        repo.branch()
        repo.git("rm", "-q", "docs/decisions/0001-x.md")
        repo.commit("remove")
        assert repo.pr()[0] == 1
        repo.write("docs/decisions/retired-numbers.md", "# Retired\n\n- 0001: moved to the conventions\n")
        repo.commit("list it")
        code, out = repo.pr()
        assert code == 0, out

    def test_a_directory_lineage_converted_to_a_file_is_not_a_removal(self, root):
        repo = GitRepo(root, accepted_cli)
        repo.git("init", "-q")
        repo.git("checkout", "-q", "-b", "main")
        revision(root, "0001-x", 0, status="accepted", body=self.BODY)
        repo.commit("base")
        repo.branch()
        repo.git("rm", "-q", "-r", "docs/decisions/0001-x")
        record(root, "0001-x", 0, body=self.BODY + log_table(0))
        repo.commit("convert")
        code, out = repo.pr()
        assert code == 0, out


class TestRetiredList:
    def test_a_listed_number_is_retired_with_what_became_of_it(self, root):
        (root / "docs/decisions").mkdir(parents=True)
        (root / "docs/decisions/retired-numbers.md").write_text(
            "# Retired\n\n- 0025: moved to the conventions\n- 0045: became an exploration\n", encoding="utf-8"
        )
        assert doc_retired.retired_numbers(root) == {"0025": ("moved to the conventions", None), "0045": ("became an exploration", None)}

    def test_a_number_a_record_holds_is_not_retired(self, root):
        record(root, "0025-x", 0)
        (root / "docs/decisions/retired-numbers.md").write_text("- 0025: moved\n", encoding="utf-8")
        assert doc_retired.retired_numbers(root) == {}

    def test_a_link_to_a_single_file_record_is_read_as_a_link(self):
        retired = {"0025": ("moved", None)}
        hits = doc_retired.find_hits("docs/x.md", "[ADR 0025 (Name)](../decisions/0030-y.md)\n", retired)
        assert [h.number for h in hits] == ["0025"]


class TestScopeAndSeries:
    def test_a_pin_names_the_file_the_copy_or_a_revision(self, root):
        record(root, SLUG, 1)
        record(root, SLUG, 2, pending=True)
        revision(root, "0014-d", 3)
        assert doc_scope.revision_path("ADR-0013", root) == f"docs/decisions/{SLUG}.md"
        assert doc_scope.revision_path("ADR-0013/next", root) == f"docs/decisions/{SLUG}.next.md"
        assert doc_scope.revision_path("ADR-0014/3", root) == "docs/decisions/0014-d/revision-003.md"
        assert doc_scope.revision_path("ADR-0099", root) is None

    def test_accepting_a_copy_also_edits_the_file_it_replaces(self, root):
        record(root, SLUG, 1)
        record(root, SLUG, 2, pending=True)
        paths = doc_scope.lifecycle_paths({"decision": "ADR-0013/next"}, lambda path: None, root)
        assert paths == {f"docs/decisions/{SLUG}.next.md": "decision", f"docs/decisions/{SLUG}.md": "superseded"}

    def test_the_series_tool_sees_a_single_file_record_as_holding_its_number(self, root):
        record(root, SLUG, 0)
        assert renumber_adr_patches.held_numbers(root) == {"0013": SLUG}
        patch = "--- /dev/null\n+++ b/docs/decisions/0013-other.md\n@@ -0,0 +1 @@\n+x\n"
        assert renumber_adr_patches.added_lineages({"a.patch": patch}) == {"0013": "other"}
        (collision,) = renumber_adr_patches.find_collisions({"0013": SLUG}, {"0013": "other"})
        assert (collision.old_dir, collision.new_dir) == ("0013-other", "0014-other")


class TestHistoryView:
    def test_a_replaced_revision_is_a_row_from_the_log(self, root):
        record(root, SLUG, 2)
        view = generate_doc_indexes.render_history(root)
        assert "revision 2 (2026-01-03): What changed in 2" in view
        assert "original" in view and "revision 1 (2026-01-02)" not in view.split("original")[0]
        assert f"decisions/{SLUG}.md" in view

    def test_a_record_that_never_changed_has_no_row(self, root):
        record(root, SLUG, 0)
        assert "No revision has been superseded or abandoned." in generate_doc_indexes.render_history(root)

    def test_the_open_view_lists_a_pending_copy(self, root):
        record(root, SLUG, 1)
        record(root, SLUG, 2, pending=True, status="approved")
        project(root, "p", status="building", decision="ADR-0013/next")
        view = generate_doc_indexes.render_open_decisions(root)
        assert f"{SLUG}.next.md" in view and "revision 2" in view and "p.md" in view
