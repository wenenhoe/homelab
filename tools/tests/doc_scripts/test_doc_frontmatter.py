"""Unit tests for doc_frontmatter.py - the schema of record for decision
and project docs. Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from _doc_fixtures import project, revision, write_doc
from doc_scripts import doc_frontmatter as fm_mod


class TestDocKind:
    @pytest.mark.parametrize(
        ("rel", "kind"),
        [
            pytest.param("docs/decisions/0013-secret-storage/revision-002.md", "adr-revision", id="decision-revision"),
            pytest.param("docs/projects/cd-agent.md", "project", id="project"),
        ],
    )
    def test_kind_is_decided_by_location(self, rel, kind):
        assert fm_mod.doc_kind(Path("/repo") / rel) == kind

    @pytest.mark.parametrize("rel", ["docs/decisions/0013-secret-storage.md", "docs/decisions/drafts/some-draft.md"])
    def test_flat_files_and_drafts_are_rejected(self, rel):
        with pytest.raises(SystemExit, match="lineage directories"):
            fm_mod.doc_kind(Path("/repo") / rel)

    def test_outside_decisions_and_projects_is_rejected(self):
        with pytest.raises(SystemExit):
            fm_mod.doc_kind(Path("/repo/docs/topics/deploy/ansible.md"))


class TestReadFrontmatter:
    def test_flat_adr_files_no_longer_validate(self, root):
        path = write_doc(root, "docs/decisions/0001-x.md", {"id": "ADR-0001", "title": "t", "type": "adr", "status": "accepted"})
        with pytest.raises(SystemExit, match="lineage directories"):
            fm_mod.read_frontmatter(path)

    def test_type_must_match_location(self, root):
        path = write_doc(root, "docs/projects/p.md", {"id": "PROJ-p", "title": "t", "type": "adr", "status": "done", "summary": "s"})
        with pytest.raises(SystemExit, match="doesn't match its location"):
            fm_mod.read_frontmatter(path)

    def test_missing_frontmatter_and_required_fields(self, root):
        path = root / "docs/projects/p.md"
        path.parent.mkdir(parents=True)
        path.write_text("# no frontmatter\n", encoding="utf-8")
        with pytest.raises(SystemExit, match="missing frontmatter"):
            fm_mod.read_frontmatter(path)
        no_title = write_doc(root, "docs/projects/q.md", {"id": "PROJ-q", "type": "project", "status": "done"})
        with pytest.raises(SystemExit, match="missing required field 'title'"):
            fm_mod.read_frontmatter(no_title)


class TestParsing:
    def test_an_edited_file_is_read_afresh(self, root):
        path = project(root, "p", summary="before")
        assert fm_mod.read_frontmatter(path)["summary"] == "before"
        project(root, "p", summary="after")
        assert fm_mod.read_frontmatter(path)["summary"] == "after"

    def test_a_caller_changing_what_it_read_does_not_change_the_next_read(self, root):
        path = project(root, "p", depends_on=[{"project": "PROJ-q", "reason": "needs q"}])
        first = fm_mod.read_frontmatter(path)
        first["summary"] = "changed"
        first["depends_on"].append({"project": "PROJ-r", "reason": "needs r"})
        again = fm_mod.read_frontmatter(path)
        assert again["summary"] == "p summary"
        assert [d["project"] for d in again["depends_on"]] == ["PROJ-q"]

    def test_a_block_that_fails_to_parse_fails_every_time(self, root):
        path = root / "docs/projects/p.md"
        path.parent.mkdir(parents=True)
        path.write_text("---\nid: [unclosed\n---\n", encoding="utf-8")
        for _ in range(2):
            with pytest.raises(yaml.YAMLError):
                fm_mod.read_frontmatter(path)

    @pytest.mark.skipif(not hasattr(yaml, "CSafeLoader"), reason="this PyYAML is built without libyaml")
    def test_the_libyaml_loader_reads_every_doc_as_the_python_one_does(self):
        blocks = [re.match(r"^---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.DOTALL) for path in sorted((fm_mod.ROOT / "docs").rglob("*.md"))]
        parsed = [m.group(1) for m in blocks if m]
        assert parsed, "the repository has frontmatter to compare"
        for block in parsed:
            assert yaml.load(block, Loader=yaml.CSafeLoader) == yaml.load(block, Loader=yaml.SafeLoader), block


class TestLineagesLoadedOnce:
    def test_a_load_inside_the_scope_is_reused_and_one_outside_reads_the_tree(self, root):
        revision(root, "0044-x", 0, status="working")
        with fm_mod.lineages_loaded_once():
            (first,) = fm_mod.load_lineages(root)
            revision(root, "0045-y", 0, status="working")
            assert [lineage.id for lineage in fm_mod.load_lineages(root)] == ["ADR-0044"]
        assert first.id == "ADR-0044"
        assert [lineage.id for lineage in fm_mod.load_lineages(root)] == ["ADR-0044", "ADR-0045"]

    def test_each_root_is_loaded_for_itself(self, root, tmp_path_factory):
        other = tmp_path_factory.mktemp("other")
        revision(root, "0044-x", 0)
        revision(other, "0055-z", 0)
        with fm_mod.lineages_loaded_once():
            assert [lineage.id for lineage in fm_mod.load_lineages(root)] == ["ADR-0044"]
            assert [lineage.id for lineage in fm_mod.load_lineages(other)] == ["ADR-0055"]

    def test_a_caller_changing_its_list_does_not_change_the_next_caller_s(self, root):
        revision(root, "0044-x", 0)
        with fm_mod.lineages_loaded_once():
            fm_mod.load_lineages(root).clear()
            assert [lineage.id for lineage in fm_mod.load_lineages(root)] == ["ADR-0044"]

    def test_a_tree_that_fails_to_load_fails_for_every_caller(self, root):
        revision(root, "0044-x", 0, topic="not-a-topic")
        with fm_mod.lineages_loaded_once():
            for _ in range(3):
                with pytest.raises(SystemExit, match="not-a-topic"):
                    fm_mod.load_lineages(root)

    def test_the_scope_ends_when_the_block_ends_in_an_error(self, root):
        revision(root, "0044-x", 0, topic="not-a-topic")
        with pytest.raises(SystemExit, match="not-a-topic"), fm_mod.lineages_loaded_once():
            fm_mod.load_lineages(root)
        revision(root, "0044-x", 0)
        assert [lineage.id for lineage in fm_mod.load_lineages(root)] == ["ADR-0044"]
        revision(root, "0055-y", 0)
        assert [lineage.id for lineage in fm_mod.load_lineages(root)] == ["ADR-0044", "ADR-0055"]

    def test_a_nested_scope_joins_the_outer_one(self, root):
        revision(root, "0044-x", 0)
        with fm_mod.lineages_loaded_once():
            fm_mod.load_lineages(root)
            with fm_mod.lineages_loaded_once():
                revision(root, "0045-y", 0)
            assert [lineage.id for lineage in fm_mod.load_lineages(root)] == ["ADR-0044"]


def _lettered_file_without_a_candidate_field(root: Path) -> Path:
    path = revision(root, "0047-x", 0, letter="a")
    path.write_text(path.read_text(encoding="utf-8").replace("candidate: a\n", ""), encoding="utf-8")
    return path


class TestRevisionValidation:
    @pytest.mark.parametrize("status", sorted(fm_mod.ADR_REVISION_STATUS))
    def test_every_revision_status_is_accepted(self, root, status):
        extra = {"superseded_by": 2} if status == "superseded" else {}
        path = revision(root, "0013-secret-storage", 1, status=status, **extra)
        assert fm_mod.read_frontmatter(path)["status"] == status

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"id": "ADR-0099"}, id="id doesn't match directory"),
            pytest.param({"revision": 7}, id="revision doesn't match filename"),
            pytest.param({"revision": "1"}, id="revision is a string"),
            pytest.param({"topic": "misc"}, id="unknown topic"),
            pytest.param({"solution": "  "}, id="empty solution"),
            pytest.param({"short": "  "}, id="empty short name"),
            pytest.param({"short": "x" * (fm_mod.SHORT_NAME_MAX + 1)}, id="short name over the limit"),
            pytest.param({"short": "two\nlines"}, id="short name on two lines"),
            pytest.param({"short": " padded "}, id="short name with surrounding spaces"),
            pytest.param({"status": "superseded"}, id="superseded without superseded_by"),
            pytest.param({"status": "accepted", "superseded_by": 1}, id="superseded_by on a non-superseded revision"),
            pytest.param({"supersedes": 0}, id="supersedes itself"),
            pytest.param({"supersedes": True}, id="supersedes is a bool"),
            pytest.param({"narrows": ["ADR-0015"]}, id="narrows is a list"),
            pytest.param({"related": ["0014"]}, id="related isn't ADR ids"),
            pytest.param({"former_ids": "ADR-0027"}, id="former_ids isn't a list"),
            pytest.param({"weight": "heavy"}, id="unknown weight"),
            pytest.param({"relies_on": "ADR-0014"}, id="relies_on isn't a list"),
            pytest.param({"relies_on": ["ADR-0014"]}, id="relies_on entry is a bare id"),
            pytest.param({"relies_on": [{"adr": "0014", "reason": "x"}]}, id="relies_on adr isn't an ADR id"),
            pytest.param({"relies_on": [{"adr": "ADR-0014"}]}, id="relies_on without a reason"),
            pytest.param({"relies_on": [{"adr": "ADR-0014", "reason": "  "}]}, id="relies_on with a blank reason"),
            pytest.param({"relies_on": [{"adr": "ADR-0013", "reason": "itself"}]}, id="relies_on its own lineage"),
        ],
    )
    def test_rejected_frontmatter(self, root, overrides):
        path = revision(root, "0013-secret-storage", 0, **overrides)
        with pytest.raises(SystemExit):
            fm_mod.read_frontmatter(path)

    @pytest.mark.parametrize("topic", list(fm_mod.TOPICS))
    def test_every_topic_is_accepted_including_security_hardening(self, root, topic):
        path = revision(root, "0001-x", 0, topic=topic)
        assert fm_mod.read_frontmatter(path)["topic"] == topic

    @pytest.mark.parametrize("weight", sorted(fm_mod.WEIGHTS))
    def test_both_weights_are_accepted(self, root, weight):
        assert fm_mod.read_frontmatter(revision(root, "0013-secret-storage", 0, weight=weight))["weight"] == weight

    def test_template_variants_are_not_docs(self, root):
        for name in ("README.md", "TEMPLATE.md", "TEMPLATE-light.md"):
            (root / "docs/decisions").mkdir(parents=True, exist_ok=True)
            (root / "docs/decisions" / name).write_text("x\n", encoding="utf-8")
        write_doc(root, "docs/projects/real.md", {"id": "PROJ-real"})
        assert [p.name for p in fm_mod.docs_in(root / "docs/decisions")] == []
        assert fm_mod.is_template("TEMPLATE-light.md")
        assert not fm_mod.is_template("TEMPLATES.md")
        assert not fm_mod.is_template("template.md")

    def test_short_name_is_required(self, root):
        path = revision(root, "0013-secret-storage", 0)
        path.write_text(path.read_text(encoding="utf-8").replace("short: 0013-secret-storage\n", ""), encoding="utf-8")
        with pytest.raises(SystemExit, match="'short'"):
            fm_mod.read_frontmatter(path)

    def test_short_name_at_the_limit_is_accepted(self, root):
        name = "x" * fm_mod.SHORT_NAME_MAX
        assert fm_mod.read_frontmatter(revision(root, "0013-secret-storage", 0, short=name))["short"] == name

    def test_security_hardening_has_its_display_name(self):
        assert fm_mod.TOPICS["security-hardening"] == "Security & hardening"

    def test_a_competing_candidate_file_and_its_frontmatter_agree(self, root):
        ok = revision(root, "0044-x", 0, letter="a")
        assert fm_mod.read_frontmatter(ok)["candidate"] == "a"
        assert ok.name == "revision-000-a.md"

    @pytest.mark.parametrize(
        "build",
        [
            pytest.param(lambda root: revision(root, "0045-x", 0, letter="a", candidate="b"), id="lettered file, wrong candidate"),
            pytest.param(_lettered_file_without_a_candidate_field, id="lettered file, no candidate field"),
            pytest.param(lambda root: revision(root, "0046-x", 0, candidate="a"), id="unlettered file with a candidate field"),
        ],
    )
    def test_a_competing_candidate_file_and_its_frontmatter_must_agree(self, root, build):
        with pytest.raises(SystemExit):
            fm_mod.read_frontmatter(build(root))

    def test_references_may_name_a_lettered_candidate(self, root):
        path = revision(root, "0044-x", 1, status="accepted", supersedes="0-b")
        assert fm_mod.read_frontmatter(path)["supersedes"] == "0-b"

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"supersedes": "1-a"}, id="same generation"),
            pytest.param({"supersedes": "b"}, id="malformed"),
            pytest.param({"supersedes": "0-B"}, id="uppercase letter"),
            pytest.param({"supersedes": "0"}, id="a quoted bare number"),
            pytest.param({"supersedes": -1}, id="negative"),
        ],
    )
    def test_malformed_references_to_a_candidate_are_rejected(self, root, overrides):
        with pytest.raises(SystemExit):
            fm_mod.read_frontmatter(revision(root, "0100-y", 1, **overrides))

    # `ref_label` reads a frontmatter field, so the value is whatever YAML parses: an unquoted 0 is an int, a bare key is None, 1.5 a float.
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            pytest.param(0, "0", id="int-0"),
            pytest.param(3, "3", id="int-3"),
            pytest.param("0-b", "0-b", id="str-0-b"),
            pytest.param("12-z", "12-z", id="str-12-z"),
            pytest.param("0", None, id="str-0"),
            pytest.param("b", None, id="str-b"),
            pytest.param("0-B", None, id="str-0-B"),
            pytest.param("01-a", None, id="str-01-a"),
            pytest.param(-1, None, id="int-minus-1"),
            pytest.param(True, None, id="bool-true"),
            pytest.param(None, None, id="none"),
            pytest.param(1.5, None, id="float"),
        ],
    )
    def test_ref_label(self, value, expected):
        assert fm_mod.ref_label(value) == expected

    def test_lineage_loads_candidates_in_generation_then_letter_order(self, root):
        revision(root, "0044-x", 1, status="working")
        revision(root, "0044-x", 0, letter="b", status="abandoned")
        revision(root, "0044-x", 0, letter="a", status="accepted")
        (lineage,) = fm_mod.load_lineages(root)
        assert [r.label for r in lineage.revisions] == ["0-a", "0-b", "1"]
        assert [r.number for r in lineage.revisions] == [0, 0, 1]
        assert lineage.get("0-b").status == "abandoned"
        assert lineage.get(0) is None, "a generation with lettered candidates is not addressable by its bare number"
        assert lineage.get(1).label == "1"
        assert lineage.current().label == "0-a"
        assert [r.label for r in lineage.pending_successors()] == ["1"]

    def test_the_original_is_revision_zero(self, root):
        path = revision(root, "0013-secret-storage", 0)
        assert fm_mod.read_frontmatter(path)["revision"] == 0
        assert path.name == "revision-000.md"
        with pytest.raises(SystemExit):
            fm_mod.read_frontmatter(revision(root, "0014-x", 0, revision=1))

    def test_relies_on_entries_with_a_reason_are_accepted(self, root):
        path = revision(root, "0013-secret-storage", 0, relies_on=[{"adr": "ADR-0014", "reason": "Presupposes the vault boundary."}])
        assert fm_mod.read_frontmatter(path)["relies_on"][0]["adr"] == "ADR-0014"

    def test_relations_accepted(self, root):
        path = revision(root, "0013-secret-storage", 1, status="accepted", supersedes=0, narrows="ADR-0015", related=["ADR-0014"], former_ids=["ADR-0027"])
        assert fm_mod.read_frontmatter(path)["narrows"] == "ADR-0015"


class TestProjectValidation:
    @pytest.mark.parametrize("status", sorted(fm_mod.PROJECT_LIFECYCLE_STATUS))
    def test_every_lifecycle_status_is_accepted(self, root, status):
        assert fm_mod.read_frontmatter(project(root, f"p-{status}", status=status))["status"] == status

    @pytest.mark.parametrize("status", ["in-progress", "blocked"])
    def test_the_pre_lifecycle_statuses_are_rejected(self, root, status):
        with pytest.raises(SystemExit, match="isn't valid"):
            fm_mod.read_frontmatter(project(root, "p", status=status, blocked_reason="x"))

    def test_summary_is_required(self, root):
        path = write_doc(root, "docs/projects/p.md", {"id": "PROJ-p", "title": "p", "type": "project", "status": "done"})
        with pytest.raises(SystemExit, match="summary"):
            fm_mod.read_frontmatter(path)

    @pytest.mark.parametrize("plan", ["draft", "confirmed"])
    def test_both_plans_are_accepted(self, root, plan):
        assert fm_mod.read_frontmatter(project(root, "p", plan=plan))["plan"] == plan

    def test_sweep_terms_are_a_list_of_strings(self, root):
        assert fm_mod.read_frontmatter(project(root, "p", sweep_terms=["widget", "gatus"]))["sweep_terms"] == ["widget", "gatus"]

    @pytest.mark.parametrize("terms", ["widget", [""], [1], ["ok", " "]])
    def test_other_sweep_terms_are_rejected(self, root, terms):
        with pytest.raises(SystemExit, match="'sweep_terms' must be a list"):
            fm_mod.read_frontmatter(project(root, "p", sweep_terms=terms))

    @pytest.mark.parametrize("plan", ["final", "Draft", True, ""])
    def test_another_plan_is_rejected(self, root, plan):
        with pytest.raises(SystemExit, match="'plan' must be one of"):
            fm_mod.read_frontmatter(project(root, "p", plan=plan))

    def test_blocked_rules(self, root):
        assert fm_mod.read_frontmatter(project(root, "a", status="building", blocked=True, blocked_reason="waiting on hardware"))["blocked"] is True
        assert fm_mod.read_frontmatter(project(root, "ok", status="building", blocked=False))["blocked"] is False

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"status": "building", "blocked": True}, id="blocked true without reason"),
            pytest.param({"status": "building", "blocked": "yes"}, id="blocked isn't a bool"),
        ],
    )
    def test_malformed_blocked_fields_are_rejected(self, root, overrides):
        with pytest.raises(SystemExit):
            fm_mod.read_frontmatter(project(root, "b", **overrides))

    def test_depends_on_shape(self, root):
        ok = project(root, "ok", depends_on=[{"project": "PROJ-other", "reason": "consumes its bootstrap"}])
        assert len(fm_mod.read_frontmatter(ok)["depends_on"]) == 1

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param([{"project": "PROJ-other"}], id="no reason"),
            pytest.param([{"project": "PROJ-other", "reason": " "}], id="blank reason"),
            pytest.param([{"project": "other", "reason": "x"}], id="bad id"),
            pytest.param({"project": "PROJ-other", "reason": "x"}, id="not a list"),
        ],
    )
    def test_malformed_depends_on_is_rejected(self, root, value):
        with pytest.raises(SystemExit):
            fm_mod.read_frontmatter(project(root, "b", depends_on=value))

    def test_super_project_must_be_a_slug(self, root):
        assert fm_mod.read_frontmatter(project(root, "ok", super_project="cd"))["super_project"] == "cd"
        with pytest.raises(SystemExit, match="super_project"):
            fm_mod.read_frontmatter(project(root, "bad", super_project="Not A Slug"))

    @pytest.mark.parametrize("field", ["track", "phase"])
    def test_track_and_phase_are_no_longer_fields(self, root, field):
        with pytest.raises(SystemExit, match=f"'{field}' is no longer a field"):
            fm_mod.read_frontmatter(project(root, "b", super_project="cd", **{field: "x"}))

    def test_allowed_paths_shape(self, root):
        ok = project(root, "ok", allowed_paths=["src/**", "tools/doc_scripts/doc_*.py", "README.md"])
        assert len(fm_mod.read_frontmatter(ok)["allowed_paths"]) == 3

    # `allowed_paths` is a frontmatter field: YAML gives a bare string, or a list holding a number, wherever it is written wrongly.
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param("src/**", id="not a list"),
            pytest.param([], id="empty list"),
            pytest.param(["src/**", 3], id="non-string entry"),
            pytest.param(["src/**", " "], id="blank entry"),
            pytest.param(["/etc/passwd"], id="absolute"),
            pytest.param(["src/../secrets/**"], id="parent traversal"),
            *[pytest.param([p], id=f"blanket {p!r}") for p in sorted(fm_mod.BLANKET_PATHS)],
        ],
    )
    def test_malformed_allowed_paths_are_rejected(self, root, value):
        with pytest.raises(SystemExit):
            fm_mod.read_frontmatter(project(root, "b", allowed_paths=value))

    def test_decision_and_super_project_shape(self, root):
        assert fm_mod.read_frontmatter(project(root, "a", decision="ADR-0013/1", super_project="pull-based-cd"))["decision"] == "ADR-0013/1"

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"decision": "ADR-0013"}, id="decision without a revision"),
            pytest.param({"decision": ["ADR-0013/1"]}, id="decision is a list"),
            pytest.param({"super_project": "Pull Based"}, id="super_project isn't a slug"),
        ],
    )
    def test_malformed_decision_and_super_project_are_rejected(self, root, overrides):
        with pytest.raises(SystemExit):
            fm_mod.read_frontmatter(project(root, "b", **overrides))


class TestLineageLoading:
    def test_load_and_current_revision(self, root):
        revision(root, "0013-secret-storage", 0, status="superseded", superseded_by=1)
        revision(root, "0013-secret-storage", 1, status="accepted", supersedes=0)
        revision(root, "0013-secret-storage", 2, status="working")
        (lineage,) = fm_mod.load_lineages(root)
        assert lineage.id == "ADR-0013"
        assert lineage.current().number == 1
        assert [r.number for r in lineage.pending_successors()] == [2]

    def test_current_falls_back_to_newest_pending_then_newest(self, root):
        revision(root, "0001-a", 0, status="working")
        revision(root, "0001-a", 1, status="approved")
        revision(root, "0002-b", 0, status="abandoned")
        by_id = {lineage.id: lineage for lineage in fm_mod.load_lineages(root)}
        assert by_id["ADR-0001"].current().number == 1
        assert by_id["ADR-0001"].pending_successors() == []
        assert by_id["ADR-0002"].current().number == 0

    def test_retired_counts_as_the_live_revision(self, root):
        revision(root, "0001-a", 0, status="retired")
        (lineage,) = fm_mod.load_lineages(root)
        assert lineage.current().status == "retired"

    def test_stray_files_and_empty_directories_are_rejected(self, root):
        revision(root, "0001-a", 0)
        (root / "docs/decisions/0001-a/README.md").write_text("# manifest\n", encoding="utf-8")
        with pytest.raises(SystemExit, match=r"only revision-NNN.md"):
            fm_mod.load_lineages(root)
        (root / "docs/decisions/0001-a/README.md").unlink()
        (root / "docs/decisions/0002-empty").mkdir()
        with pytest.raises(SystemExit, match="no revision files"):
            fm_mod.load_lineages(root)

    def test_flat_files_are_not_lineages(self, root):
        write_doc(root, "docs/decisions/0001-flat.md", {"id": "ADR-0001", "title": "t", "type": "adr", "status": "accepted"})
        assert fm_mod.load_lineages(root) == []
        assert fm_mod.load_lineages(root / "nowhere") == []
