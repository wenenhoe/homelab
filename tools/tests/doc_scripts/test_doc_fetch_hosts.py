"""Unit tests for doc_fetch_hosts.py: the fetch host list of ADR 0122 against the catalog, the tree and the table in hosted-sessions.md."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from _doc_fixtures import revision
from doc_scripts import doc_fetch_hosts as hosts
from utils.app_catalog import CATALOG_RELATIVE

DOC_HEAD = "# Hosted sessions\n\n## Fetching a page\n\n| Host | Covers |\n| :--- | :--- |\n"


def table(*names: str) -> str:
    return DOC_HEAD + "".join(f"| `{name}` | something |\n" for name in names) + "\n## Next\n\n| `elsewhere.example.com` | not read |\n"


class Tree:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def setup(self, entries: list[dict], *, acknowledged: list[dict] | None = None, shown: tuple[str, ...] | None = None) -> None:
        """A tree with the catalog `{web, db}`, a role `docker`, a path `pyproject.toml`, the list and the doc table (the list's hosts by default)."""
        self.write(CATALOG_RELATIVE, yaml.safe_dump({"app_catalog": {"web": {}, "db": {}}}))
        self.write("ansible/roles/docker/tasks/main.yaml", "")
        self.write("pyproject.toml", "")
        data: dict = {"hosts": entries}
        if acknowledged is not None:
            data["acknowledged"] = acknowledged
        self.write(hosts.HOSTS_RELATIVE, json.dumps(data))
        self.write(hosts.DOC_RELATIVE, table(*(shown if shown is not None else [e["host"] for e in entries if isinstance(e, dict) and "host" in e])))

    def errors(self) -> list[str]:
        return hosts.fetch_host_errors(self.root)

    def warnings(self) -> list[str]:
        return hosts.fetch_host_warnings(self.root)


@pytest.fixture
def tree(root: Path) -> Tree:
    return Tree(root)


WEB = {"host": "web.example.com", "for": "app:web"}
ACK_DB = [{"app": "db", "reason": "no host yet"}]
CANDIDATE = {"host": "candidate.example.com", "for": "decision:ADR-0045"}


class TestTheList:
    def test_a_list_whose_hosts_name_components_and_match_the_table_passes(self, tree):
        tree.setup([WEB, {"host": "d.example.com", "for": "role:docker"}, {"host": "p.example.com", "for": "path:pyproject.toml"}], acknowledged=ACK_DB)

        assert (tree.errors(), tree.warnings()) == ([], [])

    def test_a_tree_without_the_list_is_not_checked(self, tree):
        assert (tree.errors(), tree.warnings()) == ([], [])

    @pytest.mark.parametrize(
        ("reference", "fragment"),
        [
            pytest.param("app:gone", "`app_catalog` has no app of that name", id="app removed"),
            pytest.param("role:gone", "`ansible/roles/gone` does not exist", id="role removed"),
            pytest.param("path:gone.toml", "that path does not exist", id="path removed"),
            pytest.param("path:../outside", "not a path inside the repository", id="path outside the tree"),
            pytest.param("path:/etc", "not a path inside the repository", id="absolute path"),
            pytest.param("docker", "not `app:<name>`", id="no kind"),
            pytest.param("tool:docker", "not `app:<name>`", id="unknown kind"),
            pytest.param("app:", "not `app:<name>`", id="no name"),
        ],
    )
    def test_a_host_whose_component_is_gone_or_unnamed_fails(self, tree, reference, fragment):
        tree.setup([{"host": "x.example.com", "for": reference}], acknowledged=[{"app": "web", "reason": "r"}, *ACK_DB])

        [error] = tree.errors()

        assert fragment in error

    def test_a_host_with_no_for_fails(self, tree):
        tree.setup([{"host": "x.example.com"}], acknowledged=[{"app": "web", "reason": "r"}, *ACK_DB])

        [error] = tree.errors()

        assert "not `app:<name>`" in error

    @pytest.mark.parametrize("host", ["*.example.com", "Docs.Example.com", "docs.example.com/docs", "localhost", "10.0.0.1:8080"])
    def test_a_host_the_guard_would_not_match_fails(self, tree, host):
        tree.setup([{"host": host, "for": "app:web"}], acknowledged=ACK_DB, shown=())

        [error] = tree.errors()

        assert "has no host in the form" in error

    def test_a_repeated_host_fails(self, tree):
        tree.setup([WEB, {"host": "web.example.com", "for": "app:db"}], shown=("web.example.com",))

        assert any("is listed twice" in error for error in tree.errors())

    @pytest.mark.parametrize("prefix", ["docs/", "/docs", "docs"])
    def test_a_path_prefix_not_bounded_by_slashes_fails(self, tree, prefix):
        tree.setup([{**WEB, "path_prefix": prefix}], acknowledged=ACK_DB)

        [error] = tree.errors()

        assert "`path_prefix`" in error

    def test_a_path_prefix_bounded_by_slashes_passes(self, tree):
        tree.setup([{**WEB, "path_prefix": "/docs/"}], acknowledged=ACK_DB)

        assert tree.errors() == []

    @pytest.mark.parametrize("text", ["{", "[]", '{"hosts": 3}'])
    def test_an_unreadable_list_fails(self, tree, text):
        tree.setup([WEB])
        tree.write(hosts.HOSTS_RELATIVE, text)

        assert len(tree.errors()) == 1

    def test_a_catalog_that_cannot_be_read_fails(self, tree):
        tree.setup([WEB])
        tree.write(CATALOG_RELATIVE, "app_catalog: [")

        assert len(tree.errors()) == 1


class TestCandidates:
    """An entry for a tool that only a record weighs names that record, and leaves with it."""

    def setup_candidate(self, tree, entry, **record):
        tree.setup([WEB, entry], acknowledged=ACK_DB)
        if record:
            revision(tree.root, "0045-security-events", 0, **record)

    @pytest.mark.parametrize("status", ["working", "approved"])
    def test_a_decision_that_is_still_being_decided_or_built_passes(self, tree, status):
        self.setup_candidate(tree, CANDIDATE, status=status)

        assert tree.errors() == []

    @pytest.mark.parametrize("status", ["accepted", "abandoned", "retired"])
    def test_a_decision_that_has_ended_fails_with_where_to_go(self, tree, status):
        self.setup_candidate(tree, CANDIDATE, status=status)

        [error] = tree.errors()

        assert f"which is {status}" in error
        assert "name the component it became or remove the entry" in error

    @pytest.mark.parametrize("reference", ["decision:ADR-0099", "decision:0045"], ids=["no such number", "number without ADR"])
    def test_a_decision_that_does_not_exist_fails(self, tree, reference):
        self.setup_candidate(tree, {**CANDIDATE, "for": reference}, status="working")

        [error] = tree.errors()

        assert "no decision has that number" in error

    def test_an_exploration_that_exists_passes(self, tree):
        self.setup_candidate(tree, {"host": "candidate.example.com", "for": "exploration:open-question"})
        tree.write("docs/explorations/open-question.md", "---\nid: EXP-open-question\n---\n")

        assert tree.errors() == []

    def test_an_exploration_that_was_deleted_fails(self, tree):
        self.setup_candidate(tree, {"host": "candidate.example.com", "for": "exploration:open-question"})

        [error] = tree.errors()

        assert "no such exploration exists" in error


class TestAcknowledgements:
    def test_an_acknowledged_app_that_is_gone_fails(self, tree):
        tree.setup([WEB], acknowledged=[*ACK_DB, {"app": "gone", "reason": "r"}])

        [error] = tree.errors()

        assert "acknowledges 'gone'" in error

    def test_an_app_with_a_host_that_is_also_acknowledged_fails(self, tree):
        tree.setup([WEB], acknowledged=[{"app": "web", "reason": "r"}, *ACK_DB])

        [error] = tree.errors()

        assert "has a host and is also acknowledged" in error

    @pytest.mark.parametrize("reason", ["", "  ", None])
    def test_an_acknowledgement_without_a_reason_fails(self, tree, reason):
        tree.setup([WEB], acknowledged=[{"app": "db", "reason": reason}])

        [error] = tree.errors()

        assert "has no reason" in error


class TestWarnings:
    def test_an_app_with_no_host_and_no_acknowledgement_is_named(self, tree):
        tree.setup([WEB])

        [warning] = tree.warnings()

        assert "the app db has no fetch host and is not acknowledged" in warning

    def test_an_acknowledged_app_is_not_named(self, tree):
        tree.setup([WEB], acknowledged=ACK_DB)

        assert tree.warnings() == []

    def test_an_unreadable_list_is_the_errors_to_report(self, tree):
        tree.setup([WEB])
        tree.write(hosts.HOSTS_RELATIVE, "{")

        assert tree.warnings() == []


class TestTheTable:
    def test_a_listed_host_the_table_lacks_fails(self, tree):
        tree.setup([WEB], acknowledged=ACK_DB, shown=())

        [error] = tree.errors()

        assert "the table lacks web.example.com" in error

    def test_a_table_host_the_list_lacks_fails(self, tree):
        tree.setup([WEB], acknowledged=ACK_DB, shown=("web.example.com", "extra.example.com"))

        [error] = tree.errors()

        assert "the table names extra.example.com" in error

    def test_a_host_outside_the_section_is_not_read(self, tree):
        tree.setup([WEB], acknowledged=ACK_DB)

        assert tree.errors() == []

    def test_two_hosts_in_one_row_are_both_read(self, tree):
        tree.setup([WEB, {"host": "web2.example.com", "for": "app:web"}], acknowledged=ACK_DB)
        tree.write(hosts.DOC_RELATIVE, DOC_HEAD + "| `web.example.com`, `web2.example.com` | both |\n")

        assert tree.errors() == []

    @pytest.mark.parametrize("text", [None, "# Hosted sessions\n\nNo section.\n"])
    def test_a_doc_without_the_section_fails(self, tree, text):
        tree.setup([WEB], acknowledged=ACK_DB)
        if text is None:
            (tree.root / hosts.DOC_RELATIVE).unlink()
        else:
            tree.write(hosts.DOC_RELATIVE, text)

        [error] = tree.errors()

        assert "has no `## Fetching a page` section" in error


def test_the_committed_list_passes_against_the_committed_tree() -> None:
    repo = Path(__file__).resolve().parents[3]

    assert (hosts.fetch_host_errors(repo), hosts.fetch_host_warnings(repo)) == ([], [])
