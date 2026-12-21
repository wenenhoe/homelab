"""Unit tests for doc_explorations.py and the exploration rules in
doc_frontmatter.py: the frontmatter shape, the one-way reference rule and the
planning view's table. Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import pytest
from _doc_fixtures import GitRepo, assert_one_error, revision, write_doc
from doc_scripts import doc_explorations as explorations
from doc_scripts import generate_doc_indexes as generator


def exploration(root, slug="where-state-lives", **overrides):
    fm = {
        "id": f"EXP-{slug}",
        "title": "Where does the state live?",
        "type": "exploration",
        "status": "open",
        "summary": "Weighing two homes for state.",
        "topic": "deployment-platform",
    }
    fm.update(overrides)
    return write_doc(root, f"docs/explorations/{slug}.md", fm)


class TestFrontmatter:
    def test_a_well_formed_exploration_loads(self, root):
        exploration(root)
        [(path, fm)] = explorations.load_explorations(root)
        assert path.name == "where-state-lives.md"
        assert fm["status"] == "open"

    @pytest.mark.parametrize(
        ("overrides", "fragment"),
        [
            ({"id": "EXP-something-else"}, "expected EXP-where-state-lives"),
            ({"id": "where-state-lives"}, "must be EXP-"),
            ({"status": "closed"}, "isn't valid"),
            ({"type": "adr"}, "doesn't match its location"),
            ({"topic": "nonsense"}, "isn't one of"),
            ({"summary": ""}, "non-empty 'summary'"),
            ({"related": "ADR-0013"}, "list of ADR ids"),
        ],
    )
    def test_a_bad_field_is_refused(self, root, overrides, fragment):
        exploration(root, **overrides)
        with pytest.raises(SystemExit, match=fragment):
            explorations.load_explorations(root)

    def test_readme_and_template_are_not_explorations(self, root):
        write_doc(root, "docs/explorations/README.md", {"id": "x"})
        write_doc(root, "docs/explorations/TEMPLATE.md", {"id": "y"})
        assert explorations.load_explorations(root) == []

    def test_no_directory_is_no_explorations(self, root):
        assert explorations.load_explorations(root) == []
        assert explorations.exploration_errors(root) == []


class TestErrors:
    def test_related_must_be_a_real_lineage(self, root):
        revision(root, "0013-secret-storage", 0)
        exploration(root, related=["ADR-0013"])
        assert explorations.exploration_errors(root) == []
        exploration(root, slug="other", related=["ADR-0099"])
        assert_one_error(explorations.exploration_errors(root), "other.md", "ADR-0099")

    def test_a_decision_naming_an_exploration_fails(self, root):
        exploration(root)
        revision(root, "0013-secret-storage", 0, body="See docs/explorations/where-state-lives.md for the options.\n")
        assert_one_error(explorations.exploration_errors(root), "0013-secret-storage.md", "where-state-lives.md")

    def test_a_topic_doc_a_comment_and_a_project_naming_one_fail(self, root):
        exploration(root)
        for rel in ("docs/topics/a.md", "ansible/roles/x/tasks/main.yaml", "tools/helper.py", "docs/projects/p.md"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("# see docs/explorations/where-state-lives.md\n", encoding="utf-8")
        assert len(explorations.exploration_errors(root)) == 4

    def test_a_link_by_relative_path_is_naming_one(self, root):
        exploration(root)
        for rel, link in (
            ("docs/topics/infra/a.md", "../../explorations/where-state-lives.md"),
            ("docs/topics/infra/tofu/b.md", "../../../explorations/where-state-lives.md#options"),
            ("docs/c.md", "explorations/where-state-lives.md"),
        ):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(f"See [it]({link}).\n", encoding="utf-8")
        errors = explorations.exploration_errors(root)
        assert len(errors) == 3
        assert all("explorations/where-state-lives.md" in error for error in errors)

    def test_a_relative_link_to_the_readme_or_template_or_a_look_alike_directory_is_not_naming_one(self, root):
        exploration(root)
        (root / "docs/topics").mkdir(parents=True)
        (root / "docs/topics/a.md").write_text(
            "[readme](../explorations/README.md) [template](../explorations/TEMPLATE.md) "
            "[other](../other-explorations/where-state-lives.md) [scratch](tofu/scratch/explorations/where-state-lives.md)\n",
            encoding="utf-8",
        )
        assert explorations.exploration_errors(root) == []

    def test_the_planning_view_and_the_explorations_themselves_may_name_one(self, root):
        exploration(root)
        exploration(root, slug="second")
        (root / "docs/explorations/second.md").write_text(
            (root / "docs/explorations/second.md").read_text() + "\nAlso docs/explorations/where-state-lives.md.\n", encoding="utf-8"
        )
        (root / "docs/project-planning.md").write_text("| [x](explorations/where-state-lives.md) docs/explorations/where-state-lives.md |\n", encoding="utf-8")
        assert explorations.exploration_errors(root) == []

    def test_naming_the_readme_or_template_is_not_naming_an_exploration(self, root):
        (root / "docs").mkdir()
        (root / "docs/a.md").write_text("docs/explorations/README.md and docs/explorations/TEMPLATE.md\n", encoding="utf-8")
        assert explorations.exploration_errors(root) == []


class TestPlanningView:
    def test_no_exploration_says_so(self, root):
        assert generator.render_explorations_table(root) == "No exploration is open."

    def test_a_table_per_topic_in_vocabulary_order_with_a_row_per_exploration_in_file_name_order(self, root):
        exploration(root, slug="b-second", title="Second | question")
        exploration(root, slug="a-first")
        exploration(root, slug="c-hardening", topic="security-hardening")
        assert generator.render_explorations_table(root).splitlines() == [
            "### Deployment & platform",
            "",
            "| Exploration | Question | Bears on |",
            "| :--- | :--- | :--- |",
            "| [`a-first`](explorations/a-first.md) | Where does the state live? | — |",
            r"| [`b-second`](explorations/b-second.md) | Second \| question | — |",
            "",
            "### Security & hardening",
            "",
            "| Exploration | Question | Bears on |",
            "| :--- | :--- | :--- |",
            "| [`c-hardening`](explorations/c-hardening.md) | Where does the state live? | — |",
        ]

    def test_the_decisions_an_exploration_bears_on_are_linked(self, root):
        revision(root, "0007-seven", 0, status="accepted", short="seven")
        exploration(root, related=["ADR-0007"])
        assert "| [0007](decisions/0007-seven.md) |" in generator.render_explorations_table(root)

    def test_the_table_is_the_same_before_and_after_the_explorations_are_committed(self, root):
        repo = GitRepo(root, generator)
        repo.git("init", "-q", "-b", "main")
        exploration(root, slug="a-first")
        exploration(root, slug="b-second")
        uncommitted = generator.render_explorations_table(root)
        repo.commit("add both")
        exploration(root, slug="a-first", summary="Reworded.")
        edited = generator.render_explorations_table(root)
        repo.commit("edit one")
        assert uncommitted == edited == generator.render_explorations_table(root)
