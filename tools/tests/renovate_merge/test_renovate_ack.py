"""A pull request whose notes were read is merged with the clean ones while it holds what was read; auto-merge ones are left to GitHub."""

import json
from pathlib import Path

import pytest
from _bodies import BREAKING_NOTES, body
from _renovate_github import FakeGitHub
from renovate_merge import __main__ as cli
from renovate_merge import ack
from renovate_merge.merge import Reviewed, Summary, left_to_auto_merge, select

BREAKING = body("example/tool", "1.9.9", "2.0.0", BREAKING_NOTES)
NEWER = body("example/tool", "1.9.9", "2.1.0", BREAKING_NOTES)


def pull(number: int, level: str = "none", fingerprint: str = "", auto_merge: bool = False) -> Reviewed:
    return Reviewed(number, f"title {number}", f"https://example.test/pull/{number}", "a" * 40, level, False, fingerprint, auto_merge)


UPDATES = [{"name": "example/tool", "old": "1.9.9", "new": "2.0.0"}]
FLAGS = [{"category": "breaking", "line": "removed --legacy"}]


class TestFingerprint:
    def test_it_is_the_same_for_the_same_content(self) -> None:
        assert ack.fingerprint(UPDATES, "notes", FLAGS) == ack.fingerprint(list(UPDATES), "notes", list(FLAGS))

    @pytest.mark.parametrize(
        ("updates", "notes", "flags"),
        [
            pytest.param([{"name": "example/tool", "old": "1.9.9", "new": "2.1.0"}], "notes", FLAGS, id="a-newer-version"),
            pytest.param(UPDATES, "notes and one more line", FLAGS, id="longer-notes"),
            pytest.param(UPDATES, "notes", [], id="a-flag-fewer"),
        ],
    )
    def test_it_changes_when_what_was_read_changes(self, updates: list, notes: str, flags: list) -> None:
        assert ack.fingerprint(updates, notes, flags) != ack.fingerprint(UPDATES, "notes", FLAGS)


class TestFile:
    def test_there_is_none_to_start_with(self, tmp_path: Path) -> None:
        assert ack.load(tmp_path / ack.FILE) == {}

    def test_what_is_saved_is_loaded(self, tmp_path: Path) -> None:
        ack.save(tmp_path / ack.FILE, {7: "abc", 3: "def"})

        assert ack.load(tmp_path / ack.FILE) == {3: "def", 7: "abc"}

    @pytest.mark.parametrize("text", ["not json", "[]", '{"acknowledged": []}', '{"acknowledged": {"x": "a"}}', '{"acknowledged": {"1": 2}}'])
    def test_a_file_that_is_not_one_is_refused(self, tmp_path: Path, text: str) -> None:
        (tmp_path / ack.FILE).write_text(text)

        with pytest.raises(ack.AckError, match="not an acknowledgement file"):
            ack.load(tmp_path / ack.FILE)

    def test_an_empty_fingerprint_covers_nothing(self) -> None:
        assert ack.current({1: ""}, {1: ""}) == set()


class TestSelect:
    def summary(self, *pulls: Reviewed) -> Summary:
        return Summary("maintenance", {item.number: item for item in pulls})

    def test_an_acknowledged_pull_request_is_chosen_with_the_clean_ones(self) -> None:
        summary = self.summary(pull(1), pull(2, "breaking", "f2"), pull(3, "breaking", "f3"))

        chosen = select(summary, [], {2: "f2"})

        assert [(item.number, item.acknowledged) for item in chosen] == [(1, False), (2, True)]

    def test_a_stale_acknowledgement_chooses_nothing(self) -> None:
        assert [item.number for item in select(self.summary(pull(2, "breaking", "new")), [], {2: "old"})] == []

    def test_a_pull_request_with_auto_merge_is_left_to_it_unless_named(self) -> None:
        summary = self.summary(pull(1), pull(2, auto_merge=True))

        assert [item.number for item in select(summary, [])] == [1]
        assert [item.number for item in select(summary, [2])] == [2]
        assert left_to_auto_merge(summary) == [2]

    def test_an_acknowledged_one_with_auto_merge_is_reported_as_left_to_it(self) -> None:
        summary = self.summary(pull(2, "breaking", "f2", auto_merge=True))

        assert left_to_auto_merge(summary, {2: "f2"}) == [2]
        assert left_to_auto_merge(summary, {}) == []


@pytest.fixture
def pulls(github: FakeGitHub) -> tuple[int, int]:
    return github.add_pull(), github.add_pull(description=BREAKING)


def summary(tmp_path: Path) -> Path:
    assert cli.main(["summary", "--repo", str(tmp_path), "--out", str(tmp_path / "out")]) == 0
    return tmp_path / "out" / "summary.json"


def run(tmp_path: Path, *arguments: str) -> int:
    return cli.main([arguments[0], *arguments[1:], "--repo", str(tmp_path)])


class TestCommand:
    def test_ack_marks_a_flagged_pull_request_and_merge_then_takes_it(
        self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = summary(tmp_path)
        capsys.readouterr()

        assert run(tmp_path, "ack", str(path), "2") == 0
        assert "acknowledged #2 (breaking): " in capsys.readouterr().out
        assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 0

        assert github.merged() == [1, 2]

    def test_without_ack_merge_takes_only_the_clean_one(self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path) -> None:
        path = summary(tmp_path)

        assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 0

        assert github.merged() == [1]

    def test_a_clean_pull_request_has_nothing_to_acknowledge(
        self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = summary(tmp_path)
        capsys.readouterr()

        assert run(tmp_path, "ack", str(path), "1") == 0

        assert "nothing to acknowledge" in capsys.readouterr().out
        assert ack.load(ack.path_for(path)) == {}

    def test_ack_names_what_the_summary_holds_when_a_number_is_not_in_it(self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path) -> None:
        path = summary(tmp_path)

        with pytest.raises(ValueError, match="not in the summary: #9"):
            cli.acknowledging(cli.argparse.Namespace(arguments=[str(path), "9"], repo=tmp_path, list=False, clear=False))

    def test_the_acknowledgement_expires_when_renovate_updates_the_notes(
        self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "2")
        state = github.state()
        state["prs"][1]["listed"]["body"] = NEWER
        github.save(state)
        capsys.readouterr()

        path = summary(tmp_path)

        assert "the acknowledgement of #2 no longer applies" in capsys.readouterr().err
        assert ack.load(ack.path_for(path)) == {}
        assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 0
        assert github.merged() == [1]

    def test_the_acknowledgement_survives_a_summary_that_reads_the_same_notes(
        self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "2")

        summary(tmp_path)

        assert 2 in ack.load(ack.path_for(path))
        assert "acknowledged" in capsys.readouterr().out

    def test_a_closed_pull_request_is_dropped_from_the_file(self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path) -> None:
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "2")
        state = github.state()
        state["prs"][1]["state"] = "CLOSED"
        github.save(state)

        summary(tmp_path)

        assert ack.load(ack.path_for(path)) == {}

    def test_clear_removes_the_mark(self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path) -> None:
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "2")

        assert run(tmp_path, "ack", str(path), "2", "--clear") == 0

        assert ack.load(ack.path_for(path)) == {}

    def test_list_says_whether_each_mark_still_holds(
        self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "2")
        capsys.readouterr()

        assert run(tmp_path, "ack", str(path), "--list") == 0

        assert capsys.readouterr().out.startswith("#2  acknowledged")

    def test_show_says_a_pull_request_is_acknowledged(
        self, github: FakeGitHub, pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "2")
        capsys.readouterr()

        assert run(tmp_path, "show", str(path), "2", "--no-pager") == 0

        assert "breaking  acknowledged" in capsys.readouterr().out


class TestAutoMerge:
    def test_the_summary_marks_a_pull_request_github_will_merge_and_one_held_for_review(
        self, github: FakeGitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        github.add_pull(auto_merge=True, labels=["automerge-candidate"])
        github.add_pull(labels=["needs-manual-review"])

        summary(tmp_path)

        lines = {line.split()[0]: line for line in capsys.readouterr().out.splitlines() if line.startswith("#")}
        assert "auto-merge" in lines["#1"]
        assert "held" in lines["#2"]
        assert json.loads((tmp_path / "out" / "summary.json").read_text())["pulls"][0]["auto_merge"] is True

    def test_merge_leaves_it_to_github_and_says_so(self, github: FakeGitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        github.add_pull(auto_merge=True)
        github.add_pull()
        path = summary(tmp_path)
        capsys.readouterr()

        assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 0

        assert github.merged() == [2]
        assert "left to auto-merge: #1" in capsys.readouterr().err

    def test_a_named_pull_request_is_merged_even_with_auto_merge(self, github: FakeGitHub, tmp_path: Path) -> None:
        github.add_pull(auto_merge=True)
        path = summary(tmp_path)

        assert cli.main(["merge", str(path), "1", "--repo", str(tmp_path), "--yes"]) == 0

        assert github.merged() == [1]


class TestCleanup:
    def test_the_file_goes_with_the_summary_once_every_pull_request_is_merged(self, github: FakeGitHub, tmp_path: Path) -> None:
        github.add_pull()
        github.add_pull(description=BREAKING)
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "2")

        assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 0

        assert github.merged() == [1, 2]
        assert not path.exists()
        assert not ack.path_for(path).exists()

    def test_a_merged_pull_requests_mark_is_dropped_while_another_is_still_open(self, github: FakeGitHub, tmp_path: Path) -> None:
        github.add_pull(description=BREAKING)
        github.add_pull(description=BREAKING)
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "1", "2")

        assert cli.main(["merge", str(path), "1", "--repo", str(tmp_path), "--yes"]) == 0

        assert path.exists()
        assert sorted(ack.load(ack.path_for(path))) == [2]

    def test_a_dry_run_and_keep_summary_leave_the_file(self, github: FakeGitHub, tmp_path: Path) -> None:
        github.add_pull(description=BREAKING)
        path = summary(tmp_path)
        run(tmp_path, "ack", str(path), "1")

        assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--dry-run"]) == 0
        assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes", "--keep-summary"]) == 0

        assert sorted(ack.load(ack.path_for(path))) == [1]
