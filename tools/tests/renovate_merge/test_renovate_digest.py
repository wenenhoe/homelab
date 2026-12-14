"""The digest-refresh pull request: its diff may move digests and nothing else, and it goes in after the others."""

from pathlib import Path

import pytest
from _renovate_github import FakeGitHub
from renovate_merge import collect, digest, flags

OLD = "sha256:" + "a" * 64
NEW = "sha256:" + "b" * 64
OTHER = "sha256:" + "c" * 64


def diff(path: str, removed: str, added: str) -> str:
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1,1 +1,1 @@\n-{removed}\n+{added}\n"


class TestTagChanges:
    def test_a_moved_digest_on_the_same_tag_is_no_change(self) -> None:
        text = diff("docker/app/compose.yaml", f"    image: example/app:1.2.3@{OLD}", f"    image: example/app:1.2.3@{NEW}")

        assert digest.tag_changes(text) == []

    def test_a_changed_tag_is_flagged_with_both_lines(self) -> None:
        text = diff("docker/app/compose.yaml", f"    image: example/app:1.2.4@{NEW}", f"    image: example/app:1.2.3@{OLD}")

        found = digest.tag_changes(text)

        assert [flag.category for flag in found] == [flags.TAG_CHANGE, flags.TAG_CHANGE]
        assert "docker/app/compose.yaml: - image: example/app:1.2.4@sha256:" in found[0].line
        assert "docker/app/compose.yaml: + image: example/app:1.2.3@sha256:" in found[1].line

    def test_a_line_added_or_removed_alone_is_flagged(self) -> None:
        text = f"diff --git a/f b/f\n--- a/f\n+++ b/f\n@@ -1 +1,2 @@\n image: x:1@{OLD}\n+extra: line\n"

        assert [flag.line for flag in digest.tag_changes(text)] == ["f: + extra: line"]

    def test_the_lines_of_one_file_do_not_pair_with_another_files(self) -> None:
        text = diff("a.yaml", f"image: x:1@{OLD}", f"image: x:1@{NEW}") + diff("b.yaml", f"image: y:2@{OLD}", f"image: x:1@{NEW}")

        assert [flag.line.split(":")[0] for flag in digest.tag_changes(text)] == ["b.yaml", "b.yaml"]

    def test_the_report_is_capped(self) -> None:
        text = "".join(diff(f"f{n}.yaml", f"image: x:{n}@{OLD}", f"image: x:{n + 1}@{OLD}") for n in range(20))

        assert len(digest.tag_changes(text)) == digest.MAX_REPORTED + 1


class TestCollect:
    def test_a_refresh_whose_diff_only_moves_digests_stays_at_level_none(self, github: FakeGitHub, tmp_path: Path) -> None:
        github.add_pull(branch=digest.DIGEST_REFRESH_BRANCH, diff=diff("f", f"image: x:1@{OLD}", f"image: x:1@{NEW}"))

        [pull] = collect.collect(tmp_path, "maintenance")

        assert (pull.level, pull.flags, pull.branch) == (flags.LEVEL_NONE, [], digest.DIGEST_REFRESH_BRANCH)

    def test_a_refresh_that_puts_back_an_old_tag_is_breaking(self, github: FakeGitHub, tmp_path: Path) -> None:
        github.add_pull(branch=digest.DIGEST_REFRESH_BRANCH, diff=diff("f", f"image: x:2@{NEW}", f"image: x:1@{OLD}"))

        [pull] = collect.collect(tmp_path, "maintenance")

        assert pull.level == flags.LEVEL_BREAKING
        assert {flag.category for flag in pull.flags} == {flags.TAG_CHANGE}

    def test_a_refresh_whose_diff_cannot_be_read_is_breaking(self, github: FakeGitHub, tmp_path: Path) -> None:
        github.add_pull(branch=digest.DIGEST_REFRESH_BRANCH, diff_error="HTTP 406: diff exceeded the maximum number of lines")

        [pull] = collect.collect(tmp_path, "maintenance")

        assert pull.level == flags.LEVEL_BREAKING
        assert "exceeded the maximum" in pull.flags[0].line

    def test_the_diff_of_any_other_pull_request_is_not_read(self, github: FakeGitHub, tmp_path: Path) -> None:
        github.add_pull(branch="renovate/tool-1", diff=diff("f", "image: x:2", "image: x:1"))

        [pull] = collect.collect(tmp_path, "maintenance")

        assert pull.level == flags.LEVEL_NONE
        assert not any(call[:2] == ["pr", "diff"] for call in github.calls())


@pytest.mark.parametrize(
    ("branch", "expected"),
    [
        pytest.param("renovate/docker-digest-refreshes", True, id="the-group-branch"),
        pytest.param("renovate/docker-digest-pins", False, id="the-pin-group"),
        pytest.param("renovate/docker-images-minor-patch", False, id="a-version-group"),
        pytest.param("feature/renovate/docker-digest-refreshes", False, id="a-branch-that-only-ends-like-it"),
    ],
)
def test_only_the_refresh_group_branch_is_a_digest_refresh(branch: str, expected: bool) -> None:
    assert digest.is_refresh(branch) is expected


class TestUncovered:
    SCRIPT = "tools/s.sh"

    def test_a_reference_another_file_carries_is_covered(self) -> None:
        text = diff("docker/app/compose.yaml", f"image: x:1@{OLD}", f"image: x:1@{NEW}") + diff(self.SCRIPT, f"IMAGE=x:1@{OLD}", f"IMAGE=x:1@{NEW}")

        assert digest.uncovered(text, frozenset({self.SCRIPT})) == []

    def test_a_reference_no_other_file_carries_is_not(self) -> None:
        text = diff("docker/app/compose.yaml", f"image: y:2@{OLD}", f"image: y:2@{NEW}") + diff(self.SCRIPT, f"IMAGE=x:1@{OLD}", f"IMAGE=x:1@{NEW}")

        assert digest.uncovered(text, frozenset({self.SCRIPT})) == [self.SCRIPT]

    def test_a_reference_only_another_unexercised_file_carries_is_not(self) -> None:
        other = "tools/t.sh"
        text = diff(other, f"IMAGE=x:1@{OLD}", f"IMAGE=x:1@{NEW}") + diff(self.SCRIPT, f"IMAGE=x:1@{OLD}", f"IMAGE=x:1@{NEW}")

        assert digest.uncovered(text, frozenset({self.SCRIPT, other})) == [self.SCRIPT, other]

    def test_a_file_that_gains_no_reference_is_not_covered(self) -> None:
        assert digest.uncovered(diff(self.SCRIPT, "A=1", "A=2"), frozenset({self.SCRIPT})) == [self.SCRIPT]
