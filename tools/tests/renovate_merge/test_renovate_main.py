import io
import json
import subprocess
from pathlib import Path

import pytest
from _bodies import BREAKING_NOTES, body
from _promote_repo import make_remote
from _renovate_github import FakeGitHub
from renovate_merge import __main__ as cli


@pytest.fixture
def two_pulls(github: FakeGitHub) -> tuple[int, int]:
    return github.add_pull(), github.add_pull(description=body("example/tool", "1.9.9", "2.0.0", BREAKING_NOTES))


def write_summary(github: FakeGitHub, tmp_path: Path) -> Path:
    assert cli.main(["summary", "--repo", str(tmp_path), "--out", str(tmp_path / "out")]) == 0
    return tmp_path / "out" / "summary.json"


def test_summary_prints_one_line_per_pull_request_and_writes_the_markdown_and_the_json(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)

    printed = capsys.readouterr()
    lines = printed.out.splitlines()
    assert [line.split()[:2] for line in lines if line.startswith("#")] == [["#2", "breaking"], ["#1", "none"]]
    assert "Release notes" not in printed.out
    assert f"Full notes: {tmp_path / 'out' / 'summary.md'}" in printed.out
    assert "# Renovate pull requests into `maintenance`" in (tmp_path / "out" / "summary.md").read_text()
    assert f"wrote {tmp_path / 'out' / 'summary.md'}" in printed.err
    assert [(item["number"], item["level"]) for item in json.loads(path.read_text())["pulls"]] == [(1, "none"), (2, "breaking")]


def test_summary_full_prints_what_it_writes_to_the_markdown(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["summary", "--full", "--repo", str(tmp_path), "--out", str(tmp_path / "out")]) == 0

    printed = capsys.readouterr()
    assert (tmp_path / "out" / "summary.md").read_text() == printed.out.removesuffix("\n")
    assert "# Renovate pull requests into `maintenance`" in printed.out


def test_show_prints_the_notes_of_the_pull_request_named_with_its_matched_lines_marked(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)
    capsys.readouterr()

    assert cli.main(["show", str(path), "2", "--repo", str(tmp_path), "--no-pager"]) == 0

    out = capsys.readouterr().out
    assert out.startswith("#2  ")
    assert "example/tool 1.9.9 → 2.0.0" in out
    assert any(line.startswith("> ") and line.endswith("]") for line in out.splitlines())


def test_show_prints_each_pull_request_named_once_in_the_order_given(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)
    capsys.readouterr()

    assert cli.main(["show", str(path), "2", "1", "2", "--repo", str(tmp_path), "--no-pager"]) == 0

    assert [line[:2] for line in capsys.readouterr().out.splitlines() if line.startswith("#")] == ["#2", "#1"]


def test_show_names_the_pull_requests_the_summary_holds_when_one_is_not_in_it(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)
    capsys.readouterr()

    assert cli.main(["show", str(path), "9", "--repo", str(tmp_path)]) == 1

    assert "not in the summary: #9; its pull requests: #1, #2" in capsys.readouterr().err


def test_show_with_a_summary_and_no_number_says_what_to_name(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)
    capsys.readouterr()

    assert cli.main(["show", str(path), "--repo", str(tmp_path)]) == 1

    assert "name the pull requests to show" in capsys.readouterr().err


def test_summary_writes_into_the_git_directory_by_default(github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)

    assert cli.main(["summary", "--repo", str(tmp_path)]) == 0

    assert (tmp_path / ".git" / "renovate-merge" / "summary.json").is_file()


class Terminal(io.StringIO):
    """A standard input that is a terminal and answers with what it was given."""

    def isatty(self) -> bool:
        return True


@pytest.fixture
def main_pulls(github: FakeGitHub, tmp_path: Path) -> Path:
    github.add_pull(base="main")
    github.add_pull(base="main", description=body("example/tool", "1.9.9", "2.0.0", BREAKING_NOTES))
    assert cli.main(["summary", "--repo", str(tmp_path), "--base", "main", "--allow-main", "--out", str(tmp_path / "out")]) == 0
    return tmp_path / "out" / "summary.json"


def test_summary_refuses_main_without_the_flag(github: FakeGitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    github.add_pull(base="main")

    assert cli.main(["summary", "--repo", str(tmp_path), "--base", "main", "--out", str(tmp_path / "out")]) == 1

    assert "main is not read without --allow-main" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_summary_reads_the_pull_requests_into_main_with_the_flag(main_pulls: Path) -> None:
    record = json.loads(main_pulls.read_text())

    assert record["base"] == "main"
    assert [(item["number"], item["level"]) for item in record["pulls"]] == [(1, "none"), (2, "breaking")]
    assert (main_pulls.parent / "summary.md").read_text().startswith("# Renovate pull requests into `main`")


def test_merge_refuses_a_summary_of_main_without_the_flag(github: FakeGitHub, main_pulls: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["merge", str(main_pulls), "--repo", str(tmp_path)]) == 1

    assert "merging into main needs --allow-main" in capsys.readouterr().err
    assert github.merged() == []


def test_merge_refuses_the_flag_with_yes_and_merges_nothing(github: FakeGitHub, main_pulls: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["merge", str(main_pulls), "--repo", str(tmp_path), "--allow-main", "--yes"]) == 1

    assert "--allow-main cannot be combined with --yes" in capsys.readouterr().err
    assert github.merged() == []


def test_merge_into_main_merges_once_the_branch_name_is_typed(
    github: FakeGitHub, main_pulls: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", Terminal("main\n"))

    assert cli.main(["merge", str(main_pulls), "--repo", str(tmp_path), "--allow-main"]) == 0

    assert github.merged() == [1]
    assert "Type 'main' to merge them" in capsys.readouterr().out


@pytest.mark.parametrize("typed", [pytest.param("yes\n", id="yes"), pytest.param("\n", id="nothing")])
def test_merge_into_main_merges_nothing_unless_the_branch_name_is_typed(
    github: FakeGitHub, main_pulls: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, typed: str
) -> None:
    monkeypatch.setattr("sys.stdin", Terminal(typed))

    assert cli.main(["merge", str(main_pulls), "--repo", str(tmp_path), "--allow-main"]) == 1

    assert github.merged() == []


def test_merge_into_another_branch_is_still_confirmed_with_yes(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_summary(github, tmp_path)
    monkeypatch.setattr("sys.stdin", Terminal("yes\n"))

    assert cli.main(["merge", str(path), "--repo", str(tmp_path)]) == 0

    assert github.merged() == [1]


def test_merge_with_no_numbers_merges_only_the_pull_requests_at_level_none(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 0

    assert github.merged() == [1]
    assert "#1  merged  https://example.test/pull/1" in capsys.readouterr().out


def test_merge_names_a_flagged_pull_request_to_merge_it(github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path) -> None:
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "2", "--repo", str(tmp_path), "--yes"]) == 0

    assert github.merged() == [2]


def test_merge_without_a_terminal_or_yes_merges_nothing(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "--repo", str(tmp_path)]) == 1

    assert "not confirmed" in capsys.readouterr().err
    assert github.merged() == []


def test_merge_exits_1_and_says_why_when_a_pull_request_was_left(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)
    state = github.state()
    state["prs"][0]["listed"]["headRefOid"] = "f" * 40
    github.save(state)
    capsys.readouterr()

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 1

    assert "#1  not merged: its head moved from 0000001 to fffffff" in capsys.readouterr().out


def test_merge_dry_run_exits_0_and_merges_nothing(github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write_summary(github, tmp_path)
    capsys.readouterr()

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--dry-run"]) == 0

    assert "#1  not merged: dry run: ready to merge" in capsys.readouterr().out
    assert github.merged() == []


def test_merge_refuses_a_file_that_is_not_a_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bogus = tmp_path / "x.json"
    bogus.write_text("{}")

    assert cli.main(["merge", str(bogus), "--repo", str(tmp_path), "--yes"]) == 1

    assert "not a summary written by" in capsys.readouterr().err


def test_merge_reports_a_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["merge", str(tmp_path / "absent.json"), "--repo", str(tmp_path), "--yes"]) == 1

    assert "absent.json" in capsys.readouterr().err


@pytest.fixture
def promotable(github: FakeGitHub, tmp_path: Path) -> Path:
    remote = make_remote(tmp_path)
    remote.merge_pull(1, "renovate/a")
    remote.push()
    github.add_pull(state_name="MERGED", branch="renovate/a")
    return remote.clone


def test_promote_opens_the_pull_request_and_says_the_merge_is_left_to_the_maintainer(
    github: FakeGitHub, promotable: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["promote", "--repo", str(promotable), "--yes"]) == 0

    out = capsys.readouterr().out
    assert "Opened https://example.test/pull/2" in out
    assert "never merges into main" in out
    assert [created["baseRefName"] for created in github.created()] == ["main"]
    assert github.merged() == []


def test_promote_dry_run_prints_the_title_and_description_and_opens_nothing(github: FakeGitHub, promotable: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["promote", "--repo", str(promotable), "--dry-run"]) == 0

    out = capsys.readouterr().out
    assert out.startswith("chore(deps): promote 1 update from maintenance")
    assert "| #1 |" in out
    assert github.created() == []


def test_promote_reports_a_pull_request_that_is_open_already(github: FakeGitHub, promotable: Path, capsys: pytest.CaptureFixture[str]) -> None:
    github.add_pull(branch="maintenance", base="main", login="someone")

    assert cli.main(["promote", "--repo", str(promotable), "--yes"]) == 0

    assert "Already open: https://example.test/pull/2\nIts description was not changed." in capsys.readouterr().out
    assert github.created() == []


def test_promote_without_a_terminal_or_yes_opens_nothing(github: FakeGitHub, promotable: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["promote", "--repo", str(promotable)]) == 1

    assert "not confirmed" in capsys.readouterr().err
    assert github.created() == []


def test_merge_waits_for_the_checks_named_on_the_command_line(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull(checks=[[["lint", "pass"], ["tests", "pass"]]])
    path = write_summary(github, tmp_path)
    state = github.state()
    state["rules_error"] = "HTTP 403"
    github.save(state)

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes", "--require-check", "lint", "--require-check", "tests"]) == 0

    assert github.merged() == [1]


def test_merge_removes_the_summary_files_once_none_of_its_pull_requests_is_open(github: FakeGitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    github.add_pull()
    github.add_pull()
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 0

    assert not path.exists()
    assert not path.with_name("summary.md").exists()
    assert f"removed {path}" in capsys.readouterr().err


def test_merge_keeps_the_summary_while_one_of_its_pull_requests_is_open(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "2", "--repo", str(tmp_path), "--yes"]) == 0

    assert path.is_file()
    assert path.with_name("summary.md").is_file()
    assert "#1 still open" in capsys.readouterr().err


def test_merge_removes_the_summary_when_a_pull_request_was_closed_instead_of_merged(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull()
    github.add_pull()
    path = write_summary(github, tmp_path)
    state = github.state()
    state["prs"][1]["state"] = "CLOSED"
    github.save(state)

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 1

    assert not path.exists()


def test_merge_keeps_the_summary_when_the_open_pull_requests_cannot_be_read(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    github.add_pull()
    path = write_summary(github, tmp_path)
    monkeypatch.setattr(cli, "still_open", lambda *_: (_ for _ in ()).throw(cli.GhError("HTTP 502")))

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes"]) == 0

    assert path.is_file()
    assert "could not tell whether its pull requests are still open: HTTP 502" in capsys.readouterr().err


def test_merge_dry_run_keeps_the_summary(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull()
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--dry-run"]) == 0

    assert path.is_file()
    assert path.with_name("summary.md").is_file()


def test_merge_that_was_not_confirmed_keeps_the_summary(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull()
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "--repo", str(tmp_path)]) == 1

    assert path.is_file()


def test_merge_keep_summary_leaves_the_files(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull()
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "--repo", str(tmp_path), "--yes", "--keep-summary"]) == 0

    assert path.is_file()
    assert path.with_name("summary.md").is_file()


def test_merge_removes_only_the_file_it_was_given_when_that_is_not_named_summary_json(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull()
    written = write_summary(github, tmp_path)
    renamed = written.with_name("batch.json")
    written.rename(renamed)

    assert cli.main(["merge", str(renamed), "--repo", str(tmp_path), "--yes"]) == 0

    assert not renamed.exists()
    assert written.with_name("summary.md").is_file()


def git_clone(path: Path, **config: str) -> Path:
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    for key, value in config.items():
        subprocess.run(["git", "-C", str(path), "config", "--local", f"renovate-merge.{key}", value], check=True)
    return path


def test_the_checkout_defaults_to_the_git_root_of_the_current_directory(github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    github.add_pull()
    clone = git_clone(tmp_path / "clone")
    (clone / "tools").mkdir()
    monkeypatch.chdir(clone / "tools")

    assert cli.main(["summary"]) == 0

    assert (clone / ".git" / "renovate-merge" / "summary.json").is_file()


def test_outside_a_git_checkout_the_default_checkout_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    assert cli.main(["summary"]) == 1

    assert capsys.readouterr().err.startswith("renovate_merge:")


def test_the_branch_defaults_to_the_one_in_the_clones_git_config(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull(base="develop")
    github.add_pull()
    clone = git_clone(tmp_path / "clone", base="develop")

    assert cli.main(["summary", "--repo", str(clone)]) == 0

    record = json.loads((clone / ".git" / "renovate-merge" / "summary.json").read_text())
    assert (record["base"], [item["number"] for item in record["pulls"]]) == ("develop", [1])


def test_the_branch_flag_overrides_the_git_config(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull(base="develop")
    github.add_pull()
    clone = git_clone(tmp_path / "clone", base="develop")

    assert cli.main(["summary", "--repo", str(clone), "--base", "maintenance"]) == 0

    record = json.loads((clone / ".git" / "renovate-merge" / "summary.json").read_text())
    assert (record["base"], [item["number"] for item in record["pulls"]]) == ("maintenance", [2])


def test_main_is_read_when_the_clones_git_config_allows_it(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull(base="main")
    clone = git_clone(tmp_path / "clone", base="main", **{"allow-main": "true"})

    assert cli.main(["summary", "--repo", str(clone)]) == 0

    assert json.loads((clone / ".git" / "renovate-merge" / "summary.json").read_text())["base"] == "main"


def test_main_is_refused_when_only_the_base_is_configured(github: FakeGitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    github.add_pull(base="main")
    clone = git_clone(tmp_path / "clone", base="main")

    assert cli.main(["summary", "--repo", str(clone)]) == 1

    assert "main is not read without --allow-main" in capsys.readouterr().err


def test_a_git_config_value_that_is_not_a_boolean_does_not_allow_main(github: FakeGitHub, tmp_path: Path) -> None:
    github.add_pull(base="main")
    clone = git_clone(tmp_path / "clone", base="main", **{"allow-main": "sure"})

    assert cli.main(["summary", "--repo", str(clone)]) == 1


def test_a_merge_into_main_allowed_by_git_config_is_still_typed_and_never_yes(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    github.add_pull(base="main")
    clone = git_clone(tmp_path / "clone", base="main", **{"allow-main": "true"})
    assert cli.main(["summary", "--repo", str(clone)]) == 0

    assert cli.main(["merge", "--repo", str(clone), "--yes"]) == 1
    assert "--yes cannot be used for main" in capsys.readouterr().err
    assert github.merged() == []

    monkeypatch.setattr("sys.stdin", Terminal("main\n"))
    assert cli.main(["merge", "--repo", str(clone)]) == 0
    assert github.merged() == [1]


def test_merge_takes_the_default_summary_and_bare_pull_request_numbers(github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path) -> None:
    clone = git_clone(tmp_path / "clone")
    assert cli.main(["summary", "--repo", str(clone)]) == 0

    assert cli.main(["merge", "2", "--repo", str(clone), "--yes"]) == 0

    assert github.merged() == [2]


def test_merge_with_no_arguments_takes_the_default_summary_and_merges_those_at_level_none(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path
) -> None:
    clone = git_clone(tmp_path / "clone")
    assert cli.main(["summary", "--repo", str(clone)]) == 0

    assert cli.main(["merge", "--repo", str(clone), "--yes"]) == 0

    assert github.merged() == [1]


def test_merge_refuses_an_argument_that_is_neither_a_summary_nor_a_number(
    github: FakeGitHub, two_pulls: tuple[int, int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_summary(github, tmp_path)

    assert cli.main(["merge", str(path), "two", "--repo", str(tmp_path), "--yes"]) == 1

    assert "not a pull request number: two" in capsys.readouterr().err
    assert github.merged() == []


def test_a_terminal_gets_a_mark_before_each_outcome_and_a_pipe_gets_the_plain_line(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)

    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    outcomes = [cli.Outcome(1, "https://example.test/pull/1", True), cli.Outcome(2, "https://example.test/pull/2", False, "its head moved")]
    terminal = Terminal()

    plain_status = cli.outcomes_status(outcomes)
    plain = capsys.readouterr().out
    marked_status = cli.outcomes_status(outcomes, cli.Console(terminal))

    assert (plain_status, marked_status) == (1, 1)
    assert plain.splitlines() == ["#1  merged  https://example.test/pull/1", "#2  not merged: its head moved  https://example.test/pull/2"]
    assert capsys.readouterr().out.count("✓") == 1
