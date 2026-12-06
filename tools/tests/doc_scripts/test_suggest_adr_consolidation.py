"""Tests for suggest_adr_consolidation.py: each signal on a throwaway tree.
Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from _doc_fixtures import project, revision
from doc_scripts import suggest_adr_consolidation as tool
from doc_scripts.doc_frontmatter import load_lineages


def body(problem="A problem.", decision="A decision."):
    return f"# 0001. T\n\n## Problem\n\n{problem}\n\n## Decision\n\n{decision}\n"


def files(n):
    return " ".join(f"`tools/file{i}.py`" for i in range(n))


class TestImplementationDetail:
    def test_an_accepted_decision_naming_many_files_is_reported(self, root):
        revision(root, "0032-moves", 0, status="accepted", body=body(decision=files(tool.FILE_REFERENCE_LIMIT)))
        revision(root, "0033-small", 0, status="accepted", body=body(decision=files(tool.FILE_REFERENCE_LIMIT - 1)))
        assert tool.implementation_detail(load_lineages(root)) == [("ADR-0032", tool.FILE_REFERENCE_LIMIT)]

    def test_a_working_decision_is_not_reported(self, root):
        revision(root, "0032-moves", 0, status="working", body=body(decision=files(20)))
        assert tool.implementation_detail(load_lineages(root)) == []

    def test_a_file_named_twice_counts_once(self, root):
        revision(root, "0032-moves", 0, status="accepted", body=body(decision="`a.py` " * 30))
        assert tool.implementation_detail(load_lineages(root)) == []


class TestReport:
    def test_without_the_flag_there_is_no_quarterly_section(self, root):
        revision(root, "0001-a", 0)
        out = tool.render(root, report=False)
        assert "# Decision records worth a look" in out
        assert "Quarterly report" not in out

    def test_the_report_flags_too_many_active_projects(self, root):
        from doc_scripts import generate_doc_indexes as gen

        for i in range(gen.ACTIVE_PROJECT_LIMIT + 1):
            project(root, f"p{i}", status="building")
        assert "over the limit" in tool.render(root, report=True)
