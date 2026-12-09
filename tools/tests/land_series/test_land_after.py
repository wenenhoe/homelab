"""A series that follows a pull request of another: it replays on that pull request's kept branch and lands once that pull request has."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from _series_github import FakeGitHub
from _series_repo import Author, Repo, git, series_file
from land_series import __main__ as cli
from land_series.after import POLL_SECONDS, resolve, wait_landed
from land_series.kept import KeptError, has_landed, keep, needs_of
from land_series.land import LandError
from land_series.manifest import group_pulls, order_layers, parse_series
from land_series.replay import replay


@pytest.fixture(autouse=True)
def no_pre_commit_on_push(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "default_push_checks", list)


def run(series: Path, repo: Repo, *flags: str) -> int:
    return cli.main([str(series), "--repo", str(repo.path), "--check", f"{sys.executable} -c pass", *flags])


def write(directory: Path, name: str, lines: list[str], patches: list[tuple[str, bytes]]) -> Path:
    path = directory / name
    path.write_bytes("".join(f"{line}\n" for line in lines).encode() + series_file(patches))
    return path


class Stacked:
    """Series A (`write-one`) and series B (`write-two`), B written on top of A, each file numbered from 0001."""

    def __init__(self, repo: Repo, author: Author, directory: Path, after: str | None = "write-one") -> None:
        self.first = write(directory, "first.series", [], [("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))])
        self.second = write(
            directory, "second.series", [f"# after: {after}"] if after else [], [("0001a write-two", author.patch("docs: write two", {"b.txt": "two\n"}))]
        )
        self.repo = repo


def common_dir(repo: Repo) -> Path:
    return Path(git(repo.path, "rev-parse", "--path-format=absolute", "--git-common-dir"))


def test_a_series_that_follows_another_replays_on_its_kept_branch_and_records_what_it_waits_for(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path
) -> None:
    files = Stacked(repo, author, tmp_path)
    assert run(files.first, repo) == 0

    assert run(files.second, repo) == 0

    assert git(repo.path, "rev-parse", "series/write-two^") == git(repo.path, "rev-parse", "series/write-one")
    record = json.loads((common_dir(repo) / "land-series" / "write-two.json").read_text())
    assert record["after"] == "write-one"
    assert [subject for _, subject in record["needs"]] == ["docs: write one"]
    assert record["series"] == "write-two"


def test_a_series_that_follows_a_branch_nobody_kept_stops_and_says_what_to_do(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = Stacked(repo, author, tmp_path)

    assert run(files.second, repo) == 1

    assert "no kept series/write-one and no run is making it" in capsys.readouterr().err
    assert git(repo.path, "branch", "--list", "series/*") == ""


def test_a_series_whose_files_are_given_together_is_already_after_the_pull_request_it_names(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = write(tmp_path, "first.series", [], [("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))])
    second = write(tmp_path, "later.series", ["# after: write-one"], [("0002a write-two", author.patch("docs: write two", {"b.txt": "two\n"}))])

    assert cli.main([str(first), str(second), "--repo", str(repo.path), "--check", f"{sys.executable} -c pass"]) == 0

    assert git(repo.path, "branch", "--list", "series/*").split() == ["series/write-one", "series/write-two"]
    assert git(repo.path, "rev-parse", "series/write-two^") == git(repo.path, "rev-parse", "series/write-one")
    assert "waiting" not in capsys.readouterr().err
    assert json.loads((common_dir(repo) / "land-series" / "write-two.json").read_text())["after"] == ""


def test_a_file_cannot_follow_a_pull_request_that_comes_after_its_own(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = write(tmp_path, "first.series", ["# after: write-two"], [("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))])
    second = write(tmp_path, "later.series", [], [("0002a write-two", author.patch("docs: write two", {"b.txt": "two\n"}))])

    assert cli.main([str(first), str(second), "--repo", str(repo.path), "--check", f"{sys.executable} -c pass"]) == 1

    assert "names a pull request that does not come before the file's own" in capsys.readouterr().err


def test_a_series_cannot_follow_one_of_its_own_pull_requests(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = Stacked(repo, author, tmp_path, after="write-two")

    assert run(files.second, repo) == 1

    assert "does not come before the file's own" in capsys.readouterr().err


def test_two_files_that_follow_different_pull_requests_are_refused(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = Stacked(repo, author, tmp_path)
    other = write(tmp_path, "third.series", ["# after: write-elsewhere"], [("0002a write-three", author.patch("docs: write three", {"c.txt": "three\n"}))])

    assert cli.main([str(files.second), str(other), "--repo", str(repo.path), "--check", f"{sys.executable} -c pass"]) == 1

    assert "follow different pull requests" in capsys.readouterr().err


def test_the_series_that_follows_waits_for_the_run_that_is_keeping_the_branch(github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path) -> None:
    files = Stacked(repo, author, tmp_path)
    layers = order_layers(parse_series(files.first.read_bytes()))
    said: list[str] = []
    naps: list[float] = []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        keep(repo.path, replay(repo.path, layers, [], lambda stops: False), "write-one")

    found = resolve(repo.path, "write-one", "origin/main", lambda: True, said.append, sleep=nap)

    assert naps == [POLL_SECONDS]
    assert said == ["waiting for the run that holds write-one to keep series/write-one", "series/write-one is kept; replaying on it"]
    assert (found.ref, [subject for _, subject in found.needs]) == ("series/write-one", ["docs: write one"])


def test_waiting_for_a_branch_gives_up_after_the_limit(github: FakeGitHub, repo: Repo) -> None:
    with pytest.raises(KeptError, match="was not kept after"):
        resolve(repo.path, "write-one", "origin/main", lambda: True, lambda _: None, sleep=lambda _: None, polls=3)


def land_first(repo: Repo, patch_file: Path) -> None:
    """What the maintainer's landing of the first series does to the base: its commit arrives on `origin/main`."""
    first = order_layers(parse_series(patch_file.read_bytes()))[0]
    git(repo.path, "am", "--quiet", stdin=first.patch)
    git(repo.path, "push", "-q", "origin", "main")


def test_landing_waits_until_the_commits_it_needs_are_in_the_base_and_says_so_once(github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path) -> None:
    files = Stacked(repo, author, tmp_path)
    assert run(files.first, repo) == 0
    assert run(files.second, repo) == 0
    after, needs = needs_of(repo.path, group_pulls(order_layers(parse_series(files.second.read_bytes()))))
    said: list[str] = []
    naps: list[float] = []

    def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == 2:
            land_first(repo, files.first)

    wait_landed(repo.path, "origin/main", after, needs, said.append, sleep=nap)

    assert len(naps) == 2
    assert said == ["waiting for series/write-one to land on origin/main (0 of 1 commits there)", "series/write-one has landed on origin/main"]


def test_landing_stops_when_what_it_waits_for_never_lands(github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path) -> None:
    files = Stacked(repo, author, tmp_path)
    assert run(files.first, repo) == 0
    assert run(files.second, repo) == 0
    after, needs = needs_of(repo.path, group_pulls(order_layers(parse_series(files.second.read_bytes()))))

    with pytest.raises(LandError, match="series/write-one had not landed on origin/main after"):
        wait_landed(repo.path, "origin/main", after, needs, lambda _: None, sleep=lambda _: None, polls=2)


def test_a_series_that_needs_nothing_does_not_wait(github: FakeGitHub, repo: Repo) -> None:
    said: list[str] = []

    wait_landed(repo.path, "origin/main", "", [], said.append, sleep=pytest.fail)

    assert said == []


def test_the_first_series_lands_and_then_the_one_that_follows_it_on_the_base_the_first_left(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = Stacked(repo, author, tmp_path)
    assert run(files.first, repo) == 0
    assert run(files.second, repo) == 0
    capsys.readouterr()

    assert run(files.first, repo, "--land", "--yes") == 0
    assert run(files.second, repo, "--land", "--yes") == 0

    assert (github.file_on_main("a.txt"), github.file_on_main("b.txt")) == ("one", "two")
    assert github.merges_on_main() == ["Merge pull request #2", "Merge pull request #1"]
    assert [pr["title"] for pr in github.state()["prs"]] == ["docs: write one", "docs: write two"]
    assert not files.first.exists() and not files.second.exists()


def test_the_series_that_follows_is_rebuilt_when_the_base_moved_besides_the_first_series(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = Stacked(repo, author, tmp_path)
    assert run(files.first, repo) == 0
    assert run(files.second, repo) == 0
    assert run(files.first, repo, "--land", "--yes") == 0
    (repo.path / "elsewhere.txt").write_text("someone else's change\n")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "docs: elsewhere")
    git(repo.path, "push", "-q", "origin", "main")
    capsys.readouterr()

    assert run(files.second, repo, "--land", "--yes") == 0

    assert "origin/main moved while the series was landing; rebuilding what is left on it" in capsys.readouterr().err
    assert (github.file_on_main("b.txt"), github.file_on_main("elsewhere.txt")) == ("two", "someone else's change")


def test_a_series_that_follows_one_that_landed_from_this_clone_replays_on_the_base(
    github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = Stacked(repo, author, tmp_path)
    assert run(files.first, repo, "--land", "--yes") == 0
    assert git(repo.path, "branch", "--list", "series/*") == ""
    capsys.readouterr()

    assert run(files.second, repo) == 0

    assert "series/write-one has landed from this clone; replaying on origin/main" in capsys.readouterr().err
    record = json.loads((common_dir(repo) / "land-series" / "write-two.json").read_text())
    assert (record["after"], record["needs"]) == ("write-one", [])
    assert run(files.second, repo, "--land", "--yes") == 0
    assert github.merges_on_main() == ["Merge pull request #2", "Merge pull request #1"]


def test_a_merge_leaves_a_mark_that_the_pull_request_landed_and_old_marks_go(github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path) -> None:
    files = Stacked(repo, author, tmp_path)
    marks = common_dir(repo) / "land-series" / "landed"
    marks.mkdir(parents=True)
    stale = marks / "ancient.json"
    stale.write_text("{}")
    os.utime(stale, (0, 0))

    assert run(files.first, repo, "--land", "--yes") == 0

    assert sorted(path.name for path in marks.iterdir()) == ["write-one.json"]


def test_a_slug_nothing_landed_has_no_mark(github: FakeGitHub, repo: Repo, author: Author, tmp_path: Path) -> None:
    assert not has_landed(repo.path, "write-one")
