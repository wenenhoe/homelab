"""Tests for check_new_reliance.py against a real temporary git repository: which
entries the base already held is exactly what mocks would get wrong.
Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _doc_fixtures import GitRepo, revision
from doc_scripts import check_new_reliance as cli

RELIANT = "0001-reliant"
TARGET = "0002-target"
OTHER = "0003-other"
REASON = "It presupposes the proxy boundary."
RELIES = [{"adr": "ADR-0002", "reason": REASON}]


@pytest.fixture
def repo(root: Path) -> GitRepo:
    """main holds a lineage that relies on nothing yet, and a working target."""
    repo = GitRepo(root, cli)
    repo.git("init", "-q")
    repo.git("checkout", "-q", "-b", "main")
    revision(root, RELIANT, 0, status="working")
    revision(root, TARGET, 0, status="working")
    revision(root, OTHER, 0, status="accepted")
    repo.commit("base")
    return repo


def retarget(repo: GitRepo, status: str) -> None:
    revision(repo.root, TARGET, 0, status=status)


class TestAnEntryAddedByTheChange:
    @pytest.mark.parametrize(
        ("target_status", "passes"),
        [
            pytest.param("working", False, id="working target"),
            pytest.param("approved", False, id="approved target"),
            pytest.param("accepted", True, id="accepted target"),
        ],
    )
    def test_only_an_accepted_target_lets_an_approved_revision_add_it(self, repo, target_status, passes):
        if target_status != "working":
            retarget(repo, target_status)
            repo.commit("settle the target")
        repo.branch()
        revision(repo.root, RELIANT, 0, status="approved", relies_on=RELIES)
        repo.commit("rely")
        code, out = repo.pr()
        assert (code == 0) is passes, out
        if not passes:
            assert "::error::" in out

    def test_the_failure_names_the_reliant_revision_the_target_its_state_and_the_reason(self, repo):
        repo.branch()
        revision(repo.root, RELIANT, 0, status="approved", relies_on=RELIES)
        repo.commit("rely")
        code, out = repo.pr()
        assert code == 1, out
        assert f"docs/decisions/{RELIANT}/revision-000.md" in out
        assert "(approved)" in out
        assert "ADR-0002" in out
        assert "which is working" in out
        assert REASON in out

    def test_an_accepted_revision_on_an_approved_target_fails(self, repo):
        retarget(repo, "approved")
        revision(repo.root, RELIANT, 0, status="accepted")
        repo.commit("approve the target; the reliant is accepted")
        repo.branch()
        revision(repo.root, RELIANT, 0, status="accepted", relies_on=RELIES)
        repo.commit("declare the reliance")
        code, out = repo.pr()
        assert code == 1, out
        assert "(accepted)" in out
        assert "which is approved" in out

    def test_a_working_revision_may_declare_any_reliance(self, repo):
        repo.branch()
        revision(repo.root, RELIANT, 0, status="working", relies_on=RELIES)
        repo.commit("sketch the reliance")
        code, out = repo.pr()
        assert code == 0, out
        assert "::error::" not in out

    def test_a_target_accepted_in_the_same_change_meets_it(self, repo):
        repo.branch()
        revision(repo.root, RELIANT, 0, status="approved", relies_on=RELIES)
        retarget(repo, "accepted")
        repo.commit("rely, and accept the target")
        code, out = repo.pr()
        assert code == 0, out

    def test_a_new_entry_in_a_revision_that_already_had_others_is_judged_alone(self, repo):
        repo.branch()
        revision(repo.root, RELIANT, 0, status="approved", relies_on=[{"adr": "ADR-0003", "reason": "Held."}])
        repo.commit("a settled reliance")
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--ff-only", "feature")
        repo.branch("second")
        revision(repo.root, RELIANT, 0, status="approved", relies_on=[{"adr": "ADR-0003", "reason": "Held."}, *RELIES])
        repo.commit("add a second reliance")
        code, out = repo.run_cli("--base", "main", "--head", "second")
        assert code == 1, out
        assert out.count("::error::") == 1
        assert "ADR-0002" in out
        assert "ADR-0003" not in out


class TestAnEntryThatAlreadyStands:
    @pytest.fixture
    def standing(self, repo: GitRepo) -> GitRepo:
        revision(repo.root, RELIANT, 0, status="approved", relies_on=RELIES, body="# Title\n\nOld prose.\n")
        repo.commit("approved on a working target, as the ten that stand were")
        return repo

    def test_an_edit_elsewhere_in_the_revision_is_not_a_new_reliance(self, standing):
        standing.branch()
        revision(standing.root, RELIANT, 0, status="approved", relies_on=RELIES, body="# Title\n\nNew prose.\n")
        standing.commit("reword")
        code, out = standing.pr()
        assert code == 0, out
        assert "::error::" not in out

    def test_a_reason_edited_alone_does_not_make_the_entry_new(self, standing):
        standing.branch()
        revision(standing.root, RELIANT, 0, status="approved", relies_on=[{"adr": "ADR-0002", "reason": "A better reason."}], body="# Title\n\nOld prose.\n")
        standing.commit("correct the reason")
        code, out = standing.pr()
        assert code == 0, out
        assert "::error::" not in out

    def test_an_accepted_revision_keeps_its_entry_too(self, repo):
        revision(repo.root, RELIANT, 0, status="accepted", relies_on=RELIES)
        repo.commit("accepted on a working target")
        repo.branch()
        revision(repo.root, RELIANT, 0, status="accepted", relies_on=RELIES, body="# Title\n\nMore.\n")
        repo.commit("reword")
        code, out = repo.pr()
        assert code == 0, out

    def test_a_working_revision_on_the_base_does_not_exempt_its_entry_once_approved(self, repo):
        revision(repo.root, RELIANT, 0, status="working", relies_on=RELIES)
        repo.commit("sketched while working")
        repo.branch()
        revision(repo.root, RELIANT, 0, status="approved", relies_on=RELIES)
        repo.commit("approve")
        code, out = repo.pr()
        assert code == 1, out
        assert "ADR-0002" in out
        assert "(approved)" in out

    def test_the_same_target_from_another_revision_is_new(self, standing):
        standing.branch()
        revision(standing.root, RELIANT, 0, status="superseded", superseded_by=1, relies_on=RELIES)
        revision(standing.root, RELIANT, 1, status="approved", supersedes=0, relies_on=RELIES)
        standing.commit("a successor revision repeats the entry")
        code, out = standing.pr()
        assert code == 1, out
        assert f"docs/decisions/{RELIANT}/revision-001.md" in out


class TestARelianceLoop:
    def test_a_loop_added_in_one_change_fails_on_every_member(self, repo):
        repo.branch()
        for lineage, target in (("0004-a", "ADR-0005"), ("0005-b", "ADR-0006"), ("0006-c", "ADR-0004")):
            revision(repo.root, lineage, 0, status="approved", relies_on=[{"adr": target, "reason": "Loop."}])
        repo.commit("a loop of approved decisions")
        code, out = repo.pr()
        assert code == 1, out
        assert out.count("::error::") == 3
        for lineage in ("0004-a", "0005-b", "0006-c"):
            assert f"docs/decisions/{lineage}/revision-000.md" in out


class TestModes:
    def test_the_index_is_judged_against_head(self, repo):
        revision(repo.root, RELIANT, 0, status="approved", relies_on=RELIES)
        repo.git("add", "-A")
        code, out = repo.run_cli("--staged")
        assert code == 1, out
        assert "ADR-0002" in out

    def test_a_change_to_no_decision_has_nothing_to_judge(self, repo):
        repo.branch()
        repo.write("notes.txt", "x\n")
        repo.commit("unrelated")
        code, out = repo.pr()
        assert code == 0, out
        assert "no reliance to check" in out

    def test_a_branch_behind_main_is_not_blamed_for_mains_reliances(self, repo):
        repo.branch()
        repo.write("notes.txt", "x\n")
        repo.commit("unrelated")
        repo.git("checkout", "-q", "main")
        revision(repo.root, RELIANT, 0, status="approved", relies_on=RELIES)
        repo.commit("main adds a reliance")
        code, out = repo.pr()
        assert code == 0, out

    def test_a_doc_that_does_not_parse_is_reported_not_crashed(self, repo):
        repo.branch()
        revision(repo.root, RELIANT, 0, status="bogus")
        repo.commit("break it")
        code, out = repo.pr()
        assert code == 1, out
        assert "can't be judged" in out
