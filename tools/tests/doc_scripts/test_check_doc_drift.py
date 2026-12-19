"""Unit tests for the decision-lineage-aware parts of
check_doc_drift.py: index coverage of lineage directories, relative
links to non-markdown files, and the NIST-link supersession check.
Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _doc_fixtures import assert_one_error, record, revision
from doc_scripts import check_doc_drift as drift

INDEX_DIRS = ("docs", "docs/decisions", "docs/architecture", "docs/projects", "docs/topics")


class TmpRepo:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


@pytest.fixture
def repo(root: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(drift, "ROOT", root)
    drift.errors.clear()
    yield TmpRepo(root)
    drift.errors.clear()


class TestRecursiveIndex:
    """A recursive INDEXED_DOC_DIRS entry covers nested folders and matches
    each doc by its path relative to the index, not by bare filename."""

    @pytest.fixture(autouse=True)
    def _indexed_dirs(self, repo, monkeypatch):
        monkeypatch.setattr(drift, "INDEXED_DOC_DIRS", (("", False), ("topics", True)))
        repo.write("docs/README.md", "# Docs\n")

    def test_nested_doc_missing_from_the_index_fails_by_relative_path(self, repo):
        repo.write("docs/topics/README.md", "# Topics\n")
        repo.write("docs/topics/dev/ci/overview.md", "# CI\n")
        drift.check_doc_indexes()
        assert len(drift.errors) == 1, drift.errors
        assert "dev/ci/overview.md exists but isn't linked" in drift.errors[0]

    def test_a_generated_view_needs_no_row_in_the_index(self, repo):
        repo.write("docs/topics/README.md", "# Topics\n")
        repo.write("docs/topics/disaster-recovery/coverage.md", "# Coverage\n")
        repo.write("docs/decision-index.md", "# Decision Index\n")
        drift.check_doc_indexes()
        assert drift.errors == []

    def test_nested_doc_linked_by_relative_path_passes(self, repo):
        repo.write("docs/topics/README.md", "[CI](dev/ci/overview.md) [Tests](dev/molecule.md)\n")
        repo.write("docs/topics/dev/ci/overview.md", "# CI\n")
        repo.write("docs/topics/dev/molecule.md", "# Molecule\n")
        drift.check_doc_indexes()
        assert drift.errors == []

    def test_same_filename_in_two_folders_needs_each_to_be_linked(self, repo):
        repo.write("docs/topics/README.md", "[A](a/overview.md)\n")
        repo.write("docs/topics/a/overview.md", "# A\n")
        repo.write("docs/topics/b/overview.md", "# B\n")
        drift.check_doc_indexes()
        assert len(drift.errors) == 1, drift.errors
        assert "b/overview.md exists but isn't linked" in drift.errors[0]

    @pytest.mark.parametrize("name", ["README.md", "TEMPLATE.md"], ids=["readme", "template"])
    def test_nested_readmes_and_templates_are_exempt(self, repo, name):
        repo.write("docs/topics/README.md", "# Topics\n")
        repo.write(f"docs/topics/dev/{name}", "# Exempt\n")
        drift.check_doc_indexes()
        assert drift.errors == []

    def test_non_recursive_directory_ignores_nested_folders(self, repo):
        repo.write("docs/topics/README.md", "# Topics\n")
        repo.write("docs/nested/other.md", "# not indexed by docs/README.md\n")
        drift.check_doc_indexes()
        assert drift.errors == []


class TestCrossFolderLink:
    @pytest.fixture(autouse=True)
    def _sibling_docs(self, repo):
        repo.write("docs/topics/services/openbao.md", "# OpenBao\n\n## Unsealing\n")

    def test_relative_link_into_a_sibling_folder_resolves(self, repo):
        repo.write("docs/topics/security/rotation.md", "See [OpenBao](../services/openbao.md#unsealing).\n")
        drift.check_no_stale_anchors()
        assert drift.errors == []

    @pytest.mark.parametrize(
        ("link", "reported"),
        [
            ("../services/openbao.md#sealing", "#sealing"),
            ("../services/gone.md", "../services/gone.md"),
        ],
        ids=["wrong-anchor", "dangling-file"],
    )
    def test_a_broken_cross_folder_link_fails(self, repo, link, reported):
        repo.write("docs/topics/security/rotation.md", f"See [x]({link}).\n")
        drift.check_no_stale_anchors()
        assert len(drift.errors) == 1, drift.errors
        assert reported in drift.errors[0]


class TestRepoFileLink:
    def test_relative_link_to_an_existing_config_file_passes(self, repo):
        repo.write("docker/openbao/policy.hcl", "path {}\n")
        repo.write("docs/decisions/0001-x/revision-000.md", "See [policy](../../../docker/openbao/policy.hcl).\n")
        drift.check_no_stale_anchors()
        assert drift.errors == []

    def test_relative_link_to_a_missing_file_fails(self, repo):
        repo.write("docs/decisions/0001-x/revision-000.md", "See [policy](../../docker/openbao/policy.hcl).\n")
        drift.check_no_stale_anchors()
        assert len(drift.errors) == 1, drift.errors
        assert "../../docker/openbao/policy.hcl" in drift.errors[0]

    def test_template_placeholders_are_skipped(self, repo):
        repo.write("docs/decisions/TEMPLATE.md", "[x](../nowhere/file.yaml)\n")
        drift.check_no_stale_anchors()
        assert drift.errors == []


class TestAdrLinkNames:
    @pytest.fixture(autouse=True)
    def _lineage(self, repo):
        revision(repo.root, "0020-automation-identity", 0, short="Automation identity scope")

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("[ADR 0020 (Automation identity scope)](x.md)", id="number and name"),
            pytest.param("[ADR 0020 revision 1 (Automation identity scope)](x.md)", id="revision and name"),
            pytest.param("[ADR 0020](x.md)", id="number only"),
            pytest.param("[ADR 0020\nrevision 1 (Automation\nidentity scope)](x.md)", id="text wrapped across lines"),
            pytest.param("ADR 0020 (a different name) in running text", id="not a link"),
        ],
    )
    def test_a_correct_or_nameless_link_passes(self, repo, text):
        repo.write("docs/topics/a.md", f"{text}\n")
        drift.check_adr_link_names()
        assert drift.errors == []

    @pytest.mark.parametrize(
        ("text", "fragments"),
        [
            pytest.param("[ADR 0020 (Old name)](x.md)", ("'Old name'", "'Automation identity scope'"), id="stale name"),
            pytest.param("[ADR 0020 revision 1 (Old name)](x.md)", ("'Old name'", "'Automation identity scope'"), id="stale name on a revision link"),
            pytest.param("[ADR 0020\nrevision 1 (Old\nname)](x.md)", ("'Old name'", "'Automation identity scope'"), id="stale name wrapped across lines"),
            pytest.param("[ADR 0099 (Anything)](x.md)", ("ADR 0099", "isn't a lineage"), id="no such lineage"),
        ],
    )
    def test_a_wrong_name_or_unknown_lineage_fails(self, repo, text, fragments):
        repo.write("docs/topics/a.md", f"{text}\n")
        drift.check_adr_link_names()
        assert_one_error(drift.errors, *fragments)

    @pytest.mark.parametrize("rel", ["README.md", "docs/topics/deploy/deep/a.md"])
    def test_every_markdown_file_is_checked(self, repo, rel):
        repo.write(rel, "[ADR 0020 (Old name)](x.md)\n")
        drift.check_adr_link_names()
        assert_one_error(drift.errors, rel)


class TestNistAlignment:
    PAGE = "docs/topics/security/policy/nist-800-53-alignment.md"

    def reviewed(self, *rows: str) -> str:
        return "\n## Reviewed at\n\n| ADR | Revision |\n| :--- | ---: |\n" + "".join(f"| {row} |\n" for row in rows)

    def test_a_linked_lineage_with_no_row_fails(self, repo):
        record(repo.root, "0013-secret-storage", 1)
        repo.write(self.PAGE, "[a](../../../decisions/0013-secret-storage.md)\n")
        drift.check_nist_alignment_currency()
        assert_one_error(drift.errors, "ADR 0013", "no row under 'Reviewed at'", "| 0013 | 1 |")

    def test_a_row_behind_the_lineage_revision_fails(self, repo):
        record(repo.root, "0013-secret-storage", 2)
        repo.write(self.PAGE, "[a](../../../decisions/0013-secret-storage.md)\n" + self.reviewed("0013 | 1"))
        drift.check_nist_alignment_currency()
        assert_one_error(drift.errors, "reviewed against ADR 0013 revision 1", "now revision 2")

    def test_a_row_at_the_revision_passes(self, repo):
        record(repo.root, "0013-secret-storage", 2)
        repo.write(self.PAGE, "[a](../../../decisions/0013-secret-storage.md)\n" + self.reviewed("0013 | 2"))
        drift.check_nist_alignment_currency()
        assert drift.errors == []

    def test_a_link_to_a_superseded_directory_revision_fails_once_the_lineage_moved_on(self, repo):
        revision(repo.root, "0013-secret-storage", 0, status="superseded", superseded_by=1)
        revision(repo.root, "0013-secret-storage", 1, status="accepted", supersedes=0)
        repo.write(self.PAGE, "[old](../../../decisions/0013-secret-storage/revision-000.md)\n" + self.reviewed("0013 | 0"))
        drift.check_nist_alignment_currency()
        assert_one_error(drift.errors, "ADR 0013", "now revision 1")

    def test_links_outside_lineages_are_ignored(self, repo):
        repo.write("docs/topics/deploy/host-vars.md", "# Host vars\n")
        repo.write(self.PAGE, "[index](../../../decisions/README.md) and [other](../deploy/host-vars.md)\n")
        drift.check_nist_alignment_currency()
        assert drift.errors == []


class TestDocPathMention:
    @pytest.fixture(autouse=True)
    def _real_docs(self, repo):
        repo.write("docs/decisions/0001-x/revision-000.md", "# real\n")
        repo.write("docs/decisions/README.md", "# Index\n")
        repo.write("docs/projects/real-project.md", "# real\n")

    def test_existing_paths_pass_in_every_scanned_file_type(self, repo):
        real = "docs/decisions/0001-x/revision-000.md"
        repo.write("tools/tool.py", f"# see {real}\n")
        repo.write("ansible/roles/r/tasks/main.yaml", f"# see {real}\n")
        repo.write("tools/run.sh", f"# see {real}\n")
        repo.write("pyproject.toml", f"# see {real}\n")
        repo.write("docs/topic.md", f"See `{real}` and docs/decisions/README.md#anything.\n")
        drift.check_doc_path_mentions()
        assert drift.errors == []

    def test_a_missing_path_fails_in_comments_and_docs(self, repo):
        repo.write("tools/tool.py", "# see docs/decisions/0009-gone/revision-000.md.\n")
        repo.write("docs/topic.md", "See docs/decisions/0008-gone/revision-001.md for more.\n")
        drift.check_doc_path_mentions()
        assert len(drift.errors) == 2, drift.errors
        assert any("tool.py" in e and "0009-gone/revision-000.md" in e for e in drift.errors)
        assert any("topic.md" in e and "0008-gone/revision-001.md" in e for e in drift.errors)

    @pytest.mark.parametrize("name", ["a.py", "a.yaml", "a.yml", "a.sh", "a.toml", "a.hcl", "a.j2", "a.md"])
    def test_a_missing_path_is_caught_in_every_scanned_extension(self, repo, name):
        missing = "docs/decisions/0009-gone/revision-000.md"
        repo.write(f"scan/{name}", f"# see {missing}\n")
        drift.check_doc_path_mentions()
        assert len(drift.errors) == 1, drift.errors

    @pytest.mark.parametrize(
        ("path", "content"),
        [
            pytest.param("notes.txt", "docs/decisions/0009-gone/revision-000.md\n", id="unscanned-extension"),
            pytest.param("tools/tool.py", "# moved from the finished openbao-python-client-hardening project\n", id="deleted-project-named-not-pathed"),
            pytest.param(
                "docs/topic.md",
                "Pattern docs/decisions/NNNN-slug/revision-NNN.md; the draft `deleted-draft` was removed.\n",
                id="placeholders-and-names-without-a-path",
            ),
            pytest.param("tools/tests/doc_scripts/fixture.py", 'x = "docs/decisions/0099-fake/revision-000.md"\n', id="test-fixture-is-exempt"),
        ],
    )
    def test_text_that_is_not_a_reference_to_a_missing_path_is_ignored(self, repo, path, content):
        repo.write(path, content)
        drift.check_doc_path_mentions()
        assert drift.errors == []

    def test_project_doc_paths_are_checked_too(self, repo):
        repo.write("tools/tool.py", "# see docs/projects/real-project.md\n")
        repo.write("ansible/inventory.yaml", "# see docs/projects/real-project.md#stages\n")
        drift.check_doc_path_mentions()
        assert drift.errors == []
        repo.write("tools/other.py", "# see docs/projects/finished-and-deleted.md\n")
        drift.check_doc_path_mentions()
        assert len(drift.errors) == 1, drift.errors
        assert "finished-and-deleted.md" in drift.errors[0]

    def test_old_flat_style_path_fails_after_a_refile(self, repo):
        repo.write("tools/tool.py", "# docs/decisions/0001-old-flat-name.md\n")
        drift.check_doc_path_mentions()
        assert len(drift.errors) == 1, drift.errors


class TestDeployFlowTable:
    PLAYBOOK = "- name: Play 0 - Secrets\n  hosts: localhost\n- name: System setup\n  hosts: all\n"

    def _doc(self, *rows: str) -> str:
        return "# Flow\n\n## Plays\n\n| Play | Hosts |\n| :-: | :--- |\n" + "\n".join(rows) + "\n\n## Next\n"

    def _write(self, repo, doc: str) -> None:
        repo.write("ansible/playbooks/deploy.yaml", self.PLAYBOOK)
        repo.write("docs/topics/deploy/deployment-flow.md", doc)

    def test_one_sequential_row_per_play_passes(self, repo):
        self._write(repo, self._doc("| 0 | a |", "| 1 | b |"))
        drift.check_deploy_flow()
        assert drift.errors == []

    def test_a_missing_row_fails(self, repo):
        self._write(repo, self._doc("| 0 | a |"))
        drift.check_deploy_flow()
        assert_one_error(drift.errors, "1 rows vs 2 plays")

    def test_rows_out_of_sequence_fail(self, repo):
        self._write(repo, self._doc("| 0 | a |", "| 2 | b |"))
        drift.check_deploy_flow()
        assert_one_error(drift.errors, "aren't sequential")

    def test_a_missing_table_fails(self, repo):
        self._write(repo, "# Flow\n")
        drift.check_deploy_flow()
        assert_one_error(drift.errors, "couldn't find the ## Plays table")


class TestAnsibleReference:
    PLAYBOOKS = (
        "# Ansible\n\n## Playbooks\n\n| Playbook | Does |\n| :--- | :--- |\n{rows}\n\n## Roles\n\n| Role | Does |\n| :--- | :--- |\n{roles}\n\n## Next\n"
    )

    def _write(self, repo, playbook_rows: list[str], role_rows: list[str], *, playbooks=("deploy.yaml",), roles=("caddy",)) -> None:
        repo.write("docs/topics/deploy/ansible.md", self.PLAYBOOKS.format(rows="\n".join(playbook_rows), roles="\n".join(role_rows)))
        for name in playbooks:
            repo.write(f"ansible/playbooks/{name}", "---\n")
        for name in roles:
            repo.write(f"ansible/roles/{name}/tasks/main.yaml", "---\n")

    def test_every_playbook_and_role_documented_passes(self, repo):
        self._write(repo, ["| `playbooks/deploy.yaml` | x |"], ["| `caddy` | x |"])
        drift.check_ansible_reference()
        assert drift.errors == []

    def test_a_playbook_without_a_row_fails(self, repo):
        self._write(repo, ["| `playbooks/deploy.yaml` | x |"], ["| `caddy` | x |"], playbooks=("deploy.yaml", "restore.yaml"))
        drift.check_ansible_reference()
        assert_one_error(drift.errors, "missing a row for ansible/playbooks/restore.yaml")

    def test_a_row_for_a_missing_playbook_fails(self, repo):
        self._write(repo, ["| `playbooks/deploy.yaml` | x |", "| `playbooks/gone.yaml` | x |"], ["| `caddy` | x |"])
        drift.check_ansible_reference()
        assert_one_error(drift.errors, "documents playbooks/gone.yaml, which doesn't exist")

    def test_a_role_without_a_row_fails(self, repo):
        self._write(repo, ["| `playbooks/deploy.yaml` | x |"], ["| `caddy` | x |"], roles=("caddy", "bind9"))
        drift.check_ansible_reference()
        assert_one_error(drift.errors, "missing a row for ansible/roles/bind9/")

    def test_a_row_for_a_missing_role_fails(self, repo):
        self._write(repo, ["| `playbooks/deploy.yaml` | x |"], ["| `caddy` | x |", "| `gone` | x |"])
        drift.check_ansible_reference()
        assert_one_error(drift.errors, "documents role 'gone', which doesn't exist")

    @pytest.mark.parametrize(
        ("heading", "expected"),
        [("## Playbooks", "couldn't find the ## Playbooks table"), ("## Roles", "couldn't find the ## Roles table")],
        ids=["playbooks", "roles"],
    )
    def test_a_missing_table_fails(self, repo, heading, expected):
        self._write(repo, ["| `playbooks/deploy.yaml` | x |"], ["| `caddy` | x |"])
        doc = repo.root / "docs/topics/deploy/ansible.md"
        doc.write_text(doc.read_text(encoding="utf-8").replace(heading, "## Renamed"), encoding="utf-8")
        drift.check_ansible_reference()
        assert any(expected in e for e in drift.errors), drift.errors


class TestMoleculeMatrix:
    def _write(self, repo, rows: list[str], scenarios: dict[str, list[str]]) -> None:
        repo.write(
            "docs/topics/testing/molecule-testing.md",
            "# Molecule\n\n## Scenario matrix\n\n| Role | Scenario |\n| :--- | :--- |\n" + "\n".join(rows) + "\n\n## Next\n",
        )
        for role, names in scenarios.items():
            repo.write(f"ansible/roles/{role}/tasks/main.yaml", "---\n")
            for name in names:
                repo.write(f"ansible/roles/{role}/molecule/{name}/molecule.yml", "---\n")

    def test_every_scenario_listed_passes(self, repo):
        self._write(repo, ["| `caddy` | `default` |", "| | `renewal` |", "| `bind9` | *(none)* |"], {"caddy": ["default", "renewal"], "bind9": []})
        drift.check_molecule_matrix()
        assert drift.errors == []

    def test_a_scenario_missing_from_the_table_fails(self, repo):
        self._write(repo, ["| `caddy` | `default` |"], {"caddy": ["default", "renewal"]})
        drift.check_molecule_matrix()
        assert_one_error(drift.errors, "caddy's scenario 'renewal' isn't in the Scenario matrix table")

    def test_a_listed_scenario_that_does_not_exist_fails(self, repo):
        self._write(repo, ["| `caddy` | `default` |", "| | `gone` |"], {"caddy": ["default"]})
        drift.check_molecule_matrix()
        assert_one_error(drift.errors, "lists caddy/gone, which doesn't exist")

    def test_a_role_without_any_row_fails(self, repo):
        self._write(repo, ["| `caddy` | `default` |"], {"caddy": ["default"], "bind9": ["default"]})
        drift.check_molecule_matrix()
        assert_one_error(drift.errors, "role 'bind9' has no Scenario matrix row at all")

    def test_a_role_without_scenarios_must_be_marked_none(self, repo):
        self._write(repo, ["| `caddy` | `default` |"], {"caddy": ["default"], "bind9": []})
        drift.check_molecule_matrix()
        assert_one_error(drift.errors, "role 'bind9' has no Scenario matrix row at all")

    def test_a_none_row_for_a_role_that_has_scenarios_fails(self, repo):
        self._write(repo, ["| `caddy` | *(none)* |"], {"caddy": ["default"]})
        drift.check_molecule_matrix()
        assert len(drift.errors) == 2, drift.errors
        assert any("caddy's scenario 'default' isn't in the Scenario matrix table" in e for e in drift.errors)
        assert any("lists caddy/*(none)*, which doesn't exist" in e for e in drift.errors)

    def test_the_shared_helpers_role_needs_no_row(self, repo):
        self._write(repo, ["| `caddy` | `default` |"], {"caddy": ["default"], "molecule_helpers": []})
        drift.check_molecule_matrix()
        assert drift.errors == []


class TestIdempotenceExceptions:
    """A scenario drops the idempotence step only by naming a `test_sequence` without it, and the exceptions table has to list exactly those."""

    def _write(self, repo, cell: str, scenarios: dict[str, tuple[str, ...] | None]) -> None:
        """`scenarios` maps `role/scenario` to its test_sequence, or to None for a scenario that leaves Molecule's default in force."""
        repo.write(
            "docs/topics/testing/molecule-testing.md",
            "# Molecule\n\n## Idempotence exceptions\n\nThese scenarios have no `idempotence` step:\n\n"
            f"| Why | Scenarios |\n| :--- | :--- |\n| a reason | {cell} |\n\n## Next\n",
        )
        for scenario, sequence in scenarios.items():
            body = "---\n" if sequence is None else "---\nscenario:\n  test_sequence:\n" + "".join(f"    - {step}\n" for step in sequence)
            role, name = scenario.split("/")
            repo.write(f"ansible/roles/{role}/molecule/{name}/molecule.yml", body)

    DROPS = ("syntax", "converge", "verify")
    KEEPS = ("syntax", "converge", "idempotence", "verify")

    def test_the_scenarios_that_drop_the_step_and_the_table_agree(self, repo):
        self._write(repo, "`bind9/invalid`, `caddy/default`", {"bind9/invalid": self.DROPS, "caddy/default": self.DROPS, "caddy/other": self.KEEPS})
        drift.check_idempotence_exceptions()
        assert drift.errors == []

    @pytest.mark.parametrize(
        ("cell", "dropping"),
        [
            pytest.param("`secrets/{one, two}`", ["secrets/one", "secrets/two"], id="scenarios-in-braces"),
            pytest.param("`{one, two}/default`", ["one/default", "two/default"], id="roles-in-braces"),
            pytest.param("`secrets/{one, two}`, `lldap/default`", ["secrets/one", "secrets/two", "lldap/default"], id="a-braced-span-beside-a-plain-one"),
        ],
    )
    def test_the_brace_shorthand_the_table_uses_is_expanded(self, repo, cell, dropping):
        everything = ["secrets/one", "secrets/two", "one/default", "two/default", "lldap/default"]
        self._write(repo, cell, {name: self.DROPS if name in dropping else self.KEEPS for name in everything})
        drift.check_idempotence_exceptions()
        assert drift.errors == []

    def test_a_scenario_that_drops_the_step_without_a_row_fails(self, repo):
        self._write(repo, "`bind9/invalid`", {"bind9/invalid": self.DROPS, "caddy/default": self.DROPS})
        drift.check_idempotence_exceptions()
        assert_one_error(drift.errors, "caddy/default has no idempotence step in its test_sequence but isn't in the Idempotence exceptions table")

    def test_a_row_for_a_scenario_that_keeps_the_step_fails(self, repo):
        self._write(repo, "`bind9/invalid`, `caddy/default`", {"bind9/invalid": self.DROPS, "caddy/default": self.KEEPS})
        drift.check_idempotence_exceptions()
        assert_one_error(drift.errors, "lists caddy/default, which has an idempotence step")

    def test_a_row_for_a_scenario_on_the_default_sequence_fails(self, repo):
        self._write(repo, "`caddy/default`", {"caddy/default": None})
        drift.check_idempotence_exceptions()
        assert_one_error(drift.errors, "lists caddy/default, which has an idempotence step")

    def test_a_row_for_a_scenario_that_does_not_exist_fails(self, repo):
        self._write(repo, "`bind9/invalid`, `caddy/gone`", {"bind9/invalid": self.DROPS})
        drift.check_idempotence_exceptions()
        assert_one_error(drift.errors, "lists caddy/gone, which doesn't exist")


class TestCiJobsTable:
    def _write(self, repo, rows: list[str], jobs: list[str]) -> None:
        repo.write(".github/workflows/pr-checks.yml", "jobs:\n" + "".join(f"  {job}:\n    runs-on: ubuntu-latest\n" for job in jobs))
        repo.write("docs/topics/engineering/ci/pipeline.md", "# Pipeline\n\n## Jobs\n\n| Job | Does |\n| :--- | :--- |\n" + "\n".join(rows) + "\n\n## Next\n")

    def test_every_job_documented_passes(self, repo):
        self._write(repo, ["| `lint` | x |", "| `molecule-test` | x |"], ["lint", "molecule-test"])
        drift.check_ci_jobs_table()
        assert drift.errors == []

    def test_a_job_without_a_row_fails(self, repo):
        self._write(repo, ["| `lint` | x |"], ["lint", "molecule-test"])
        drift.check_ci_jobs_table()
        assert_one_error(drift.errors, "missing a row for pr-checks.yml's 'molecule-test' job")

    def test_a_row_for_a_missing_job_fails(self, repo):
        self._write(repo, ["| `lint` | x |", "| `gone` | x |"], ["lint"])
        drift.check_ci_jobs_table()
        assert_one_error(drift.errors, "documents 'gone', which isn't a job in pr-checks.yml")

    @pytest.mark.parametrize("job", ["detect-changes", "trivy-scan"])
    def test_plumbing_and_separately_documented_jobs_need_no_row(self, repo, job):
        self._write(repo, ["| `lint` | x |"], ["lint", job])
        drift.check_ci_jobs_table()
        assert drift.errors == []

    def test_a_missing_table_fails(self, repo):
        self._write(repo, [], ["lint"])
        doc = repo.root / "docs/topics/engineering/ci/pipeline.md"
        doc.write_text("# Pipeline\n", encoding="utf-8")
        drift.check_ci_jobs_table()
        assert_one_error(drift.errors, "couldn't find the ## Jobs table")


class TestScheduledJobsTable:
    HEAD = "# Scheduled jobs\n\n## Schedule overview\n\n| Workflow | Cron (UTC) | Does |\n| :--- | :--- | :--- |\n"

    def _write(self, repo, rows: list[str], workflows: dict[str, str]) -> None:
        for name, body in workflows.items():
            repo.write(f".github/workflows/{name}", body)
        repo.write("docs/topics/engineering/ci/scheduled-jobs.md", self.HEAD + "\n".join(rows) + "\n\n## Next\n\n| `other.yml` | `1 1 * * *` | x |\n")

    @staticmethod
    def _workflow(*crons: str) -> str:
        schedule = "".join(f'    - cron: "{cron}"\n' for cron in crons)
        return f"name: w\non:\n  schedule:\n{schedule}  workflow_dispatch: {{}}\njobs: {{}}\n"

    def test_a_row_per_scheduled_workflow_with_its_cron_passes(self, repo):
        self._write(repo, ["| `a.yml` | `0 1 * * 0` | x |"], {"a.yml": self._workflow("0 1 * * 0")})
        drift.check_scheduled_jobs_table()
        assert drift.errors == []

    def test_a_workflow_with_several_crons_lists_each_in_its_row(self, repo):
        self._write(repo, ["| `a.yml` | `0 1 * * 0` and `0 2 * * 3` | x |"], {"a.yml": self._workflow("0 1 * * 0", "0 2 * * 3")})
        drift.check_scheduled_jobs_table()
        assert drift.errors == []

    def test_a_scheduled_workflow_without_a_row_fails(self, repo):
        self._write(repo, ["| `a.yml` | `0 1 * * 0` | x |"], {"a.yml": self._workflow("0 1 * * 0"), "b.yml": self._workflow("0 2 * * 0")})
        drift.check_scheduled_jobs_table()
        assert_one_error(drift.errors, "missing a row for b.yml")

    def test_a_row_for_a_workflow_that_lost_its_trigger_fails(self, repo):
        push_only = "name: w\non:\n  push:\n    branches: [main]\njobs: {}\n"
        self._write(repo, ["| `a.yml` | `0 1 * * 0` | x |"], {"a.yml": push_only})
        drift.check_scheduled_jobs_table()
        assert_one_error(drift.errors, "documents a.yml, which has no schedule trigger")

    def test_a_row_for_a_missing_workflow_fails(self, repo):
        self._write(repo, ["| `a.yml` | `0 1 * * 0` | x |", "| `gone.yml` | `0 2 * * 0` | x |"], {"a.yml": self._workflow("0 1 * * 0")})
        drift.check_scheduled_jobs_table()
        assert_one_error(drift.errors, "documents gone.yml, which has no schedule trigger")

    def test_a_changed_cron_fails_and_names_both_values(self, repo):
        self._write(repo, ["| `a.yml` | `0 1 * * 0` | x |"], {"a.yml": self._workflow("0 5 * * 0")})
        drift.check_scheduled_jobs_table()
        assert_one_error(drift.errors, "a.yml's row has cron ['0 1 * * 0'], but the workflow has ['0 5 * * 0']")

    def test_a_cron_added_to_the_workflow_but_not_the_row_fails(self, repo):
        self._write(repo, ["| `a.yml` | `0 1 * * 0` | x |"], {"a.yml": self._workflow("0 1 * * 0", "0 2 * * 3")})
        drift.check_scheduled_jobs_table()
        assert_one_error(drift.errors, "a.yml's row has cron")

    def test_a_row_below_the_overview_section_is_not_read(self, repo):
        self._write(repo, ["| `a.yml` | `0 1 * * 0` | x |"], {"a.yml": self._workflow("0 1 * * 0")})
        drift.check_scheduled_jobs_table()
        assert drift.errors == []

    def test_a_missing_table_fails(self, repo):
        repo.write(".github/workflows/a.yml", self._workflow("0 1 * * 0"))
        repo.write("docs/topics/engineering/ci/scheduled-jobs.md", "# Scheduled jobs\n")
        drift.check_scheduled_jobs_table()
        assert_one_error(drift.errors, "couldn't find the ## Schedule overview table")


class TestHeadingSlugs:
    @pytest.mark.parametrize(
        ("heading", "slug"),
        [
            ("Plain Heading", "plain-heading"),
            ("What's new?", "whats-new"),
            ("A `code` span", "a-code-span"),
            ("Two  spaces", "two--spaces"),
            ("Dash - kept", "dash---kept"),
        ],
        ids=["lowercased", "punctuation-dropped", "backticks-dropped", "each-space-hyphenated", "hyphen-kept"],
    )
    def test_slug_follows_the_github_algorithm(self, heading, slug):
        assert drift._slugify(heading) == slug

    def test_repeated_headings_get_numbered_suffixes_and_non_headings_are_ignored(self, repo):
        doc = repo.write("docs/topics/a.md", "# Intro\n\ntext\n\n## Intro\n\n### Intro\n\n#Not a heading\n")
        assert drift._heading_slugs(doc) == {"intro", "intro-1", "intro-2"}


class TestSameFileAnchor:
    def test_an_anchor_matching_a_heading_in_the_file_passes(self, repo):
        repo.write("docs/topics/a.md", "# A\n\nSee [below](#later-part).\n\n## Later part\n")
        drift.check_no_stale_anchors()
        assert drift.errors == []

    def test_an_anchor_without_a_matching_heading_fails(self, repo):
        repo.write("docs/topics/a.md", "# A\n\nSee [below](#missing).\n")
        drift.check_no_stale_anchors()
        assert_one_error(drift.errors, "references #missing (same-file)")


class TestMainRunsEveryCheck:
    CHECKS = (
        "check_doc_indexes",
        "check_ansible_reference",
        "check_molecule_matrix",
        "check_idempotence_exceptions",
        "check_deploy_flow",
        "check_ci_jobs_table",
        "check_scheduled_jobs_table",
        "check_no_stale_anchors",
        "check_doc_path_mentions",
        "check_adr_link_names",
        "check_nist_alignment_currency",
    )
    GRAPH_CHECKS = (
        "lineage_errors",
        "heading_errors",
        "open_assumption_errors",
        "weight_errors",
        "superseded_structure_errors",
        "project_errors",
        "exploration_errors",
        "record_errors",
        "fetch_host_errors",
        "fetch_host_warnings",
        "reliance_warnings",
    )

    @pytest.fixture
    def called(self, repo, monkeypatch):
        calls: list[str] = []
        for name in self.CHECKS:
            monkeypatch.setattr(drift, name, lambda name=name: calls.append(name))
        for name in self.GRAPH_CHECKS:
            monkeypatch.setattr(drift, name, lambda root, name=name: calls.append(name) or [])
        return calls

    def test_each_check_runs_and_a_clean_run_exits_zero(self, called, capsys):
        assert drift.main() == 0
        assert sorted(called) == sorted(self.CHECKS + self.GRAPH_CHECKS)
        assert "Docs match the files/config they describe." in capsys.readouterr().out

    def test_a_failing_check_exits_one_and_is_reported(self, called, capsys):
        drift.fail("boom")
        # main() runs after the errors list was filled by an earlier check; a check that
        # fails during main() is reported the same way.
        assert drift.main() == 1
        captured = capsys.readouterr()
        assert "::error::boom" in captured.out
        assert "1 doc-drift issue(s) found." in captured.err

    def test_errors_from_the_record_check_fail_the_run(self, called, monkeypatch, capsys):
        monkeypatch.setattr(drift, "record_errors", lambda root: ["a record is missing"])
        assert drift.main() == 1
        assert "::error::a record is missing" in capsys.readouterr().out

    def test_errors_from_the_graph_checks_fail_the_run(self, called, monkeypatch, capsys):
        monkeypatch.setattr(drift, "project_errors", lambda root: ["a project rule broke"])
        assert drift.main() == 1
        assert "::error::a project rule broke" in capsys.readouterr().out


class TestViewLinks:
    """A doc links a generated view by its page on the site, and the page and the anchor have to exist."""

    SITE = "https://wenenhoe.github.io/homelab/"

    @pytest.fixture(autouse=True)
    def _site(self, repo, monkeypatch):
        monkeypatch.setattr(
            drift,
            "site_anchors",
            lambda: {
                "": set(),
                "project-planning": {"roadmap"},
                "decision-index": {"by-number"},
                "dr-coverage": set(),
                "topics": {"infra"},
                "topics/infra/network": {"the-network", "part-1"},
            },
        )
        for view in ("docs/project-planning.md", "docs/decision-index.md", "docs/topics/disaster-recovery/coverage.md"):
            repo.write(view, "# View\n\nSee [the other](decision-index.md).\n")

    def test_a_link_to_a_page_and_an_anchor_that_exist_passes(self, repo):
        repo.write("docs/a.md", f"[x]({self.SITE}project-planning/#roadmap) [y]({self.SITE}dr-coverage/) [z]({self.SITE})\n")
        drift.check_view_links()
        assert drift.errors == []

    def test_a_link_to_a_document_page_and_its_anchor_passes(self, repo):
        repo.write("docs/a.md", f"[x]({self.SITE}topics/infra/network/#part-1) [y]({self.SITE}topics/infra/network) [z]({self.SITE}topics/#infra)\n")
        drift.check_view_links()
        assert drift.errors == []

    def test_a_link_to_a_document_page_that_does_not_exist_fails(self, repo):
        repo.write("docs/a.md", f"[x]({self.SITE}topics/infra/no-such-doc/)\n")
        drift.check_view_links()
        assert_one_error(drift.errors, "docs/a.md: links https://wenenhoe.github.io/homelab/topics/infra/no-such-doc/, which is not a page of the site")

    def test_a_link_to_a_missing_anchor_of_a_document_page_fails(self, repo):
        repo.write("docs/a.md", f"[x]({self.SITE}topics/infra/network/#part-9)\n")
        drift.check_view_links()
        assert_one_error(
            drift.errors, "links https://wenenhoe.github.io/homelab/topics/infra/network/#part-9, but that page has no heading with the anchor 'part-9'"
        )

    def test_the_end_of_a_sentence_after_a_link_is_not_part_of_it(self, repo):
        repo.write("docs/a.md", f"See {self.SITE}topics/infra/network/. Or {self.SITE}topics/infra/network/#part-1, then more.\n")
        drift.check_view_links()
        assert drift.errors == []

    def test_a_link_by_file_path_fails_and_names_the_page(self, repo):
        repo.write("docs/a.md", "[x](project-planning.md#roadmap)\n")
        drift.check_view_links()
        assert_one_error(drift.errors, f"docs/a.md: links the generated view project-planning.md by its path; link {self.SITE}project-planning/ instead")

    def test_a_link_by_a_path_from_the_repository_root_fails(self, repo):
        repo.write("README.md", "[x](docs/decision-index.md)\n")
        drift.check_view_links()
        assert_one_error(drift.errors, "README.md: links the generated view docs/decision-index.md by its path")

    def test_a_link_to_a_page_that_does_not_exist_fails(self, repo):
        repo.write("docs/a.md", f"[x]({self.SITE}no-such-page/)\n")
        drift.check_view_links()
        assert_one_error(drift.errors, "docs/a.md: links https://wenenhoe.github.io/homelab/no-such-page/, which is not a page of the site")

    def test_a_link_to_a_missing_anchor_fails(self, repo):
        repo.write("docs/a.md", f"[x]({self.SITE}decision-index/#by-topic)\n")
        drift.check_view_links()
        assert_one_error(drift.errors, "has no heading with the anchor 'by-topic'")

    def test_a_view_introduction_links_by_path_as_the_view_does(self, repo):
        intro = "# View\n\nSee [the other](decision-index.md#by-number) and [a doc](decisions/README.md#nope).\n"
        repo.write("tools/doc_scripts/view_intros/project-planning.md", intro)
        drift.check_view_links()
        drift.check_no_stale_anchors()
        assert not [error for error in drift.errors if "view_intros" in error]

    def test_the_views_themselves_may_link_each_other_by_path(self, repo):
        drift.check_view_links()
        assert drift.errors == []

    def test_a_link_to_another_file_with_the_same_name_in_another_folder_passes(self, repo):
        repo.write("docs/topics/other/coverage.md", "# Other\n")
        repo.write("docs/topics/other/a.md", "[x](coverage.md)\n")
        drift.check_view_links()
        assert drift.errors == []
