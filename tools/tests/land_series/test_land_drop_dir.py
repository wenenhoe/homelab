"""The series files a run takes when none is named, and the clone it works in when `--repo` is not given."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from _series_repo import Author, Repo, git, series_file
from land_series import __main__ as cli
from land_series.manifest import SeriesError
from land_series.pick import choose
from land_series.settings import drop_dir, repo_root

PASS = f"{sys.executable} -c pass"


def write_series(path: Path, author: Author, name: str, filename: str) -> Path:
    path.write_bytes(series_file([(f"0001a {name}", author.patch(f"docs: {name}", {filename: f"{name}\n"}))]))
    return path


def test_the_drop_directory_is_read_from_the_clones_local_config_with_a_tilde_expanded(repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    assert drop_dir(repo.path) is None

    git(repo.path, "config", "--local", "land-series.dir", "~/Downloads")

    assert drop_dir(repo.path) == tmp_path / "Downloads"


def test_the_repo_defaults_to_the_checkout_the_current_directory_is_in(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    sub = repo.path / "tools"
    sub.mkdir()
    monkeypatch.chdir(sub)

    assert repo_root() == repo.path.resolve()


def test_outside_a_checkout_there_is_no_default_repo(tmp_path: Path) -> None:
    assert repo_root(tmp_path) is None


def test_the_one_series_file_in_the_directory_is_taken(repo: Repo, author: Author, tmp_path: Path) -> None:
    only = write_series(tmp_path / "a.series", author, "one", "a.txt")
    (tmp_path / "notes.txt").write_text("not a series")

    assert choose(repo.path, tmp_path) == [only]


def test_several_files_are_picked_by_number_in_the_order_given_or_all_together(repo: Repo, author: Author, tmp_path: Path) -> None:
    first = write_series(tmp_path / "a.series", author, "one", "a.txt")
    second = write_series(tmp_path / "b.series", author, "two", "b.txt")
    os.utime(first, (1, 1))
    os.utime(second, (2, 2))

    assert choose(repo.path, tmp_path, ask=lambda _: "2,1", interactive=True) == [second, first]
    assert choose(repo.path, tmp_path, ask=lambda _: "all", interactive=True) == [first, second]


def test_an_answer_that_is_not_a_list_of_the_numbers_is_asked_again(repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    first = write_series(tmp_path / "a.series", author, "one", "a.txt")
    write_series(tmp_path / "b.series", author, "two", "b.txt")
    answers = iter(["3", "1,1", "x", "1"])

    assert choose(repo.path, tmp_path, ask=lambda _: next(answers), interactive=True) == [first]
    assert capsys.readouterr().err.count("not a list of the numbers above") == 3


def test_several_files_with_no_terminal_to_ask_on_are_refused_and_named(repo: Repo, author: Author, tmp_path: Path) -> None:
    write_series(tmp_path / "a.series", author, "one", "a.txt")
    write_series(tmp_path / "b.series", author, "two", "b.txt")

    with pytest.raises(SeriesError, match=r"several series files .*: a\.series, b\.series"):
        choose(repo.path, tmp_path, interactive=False)


def test_no_directory_or_an_empty_one_is_an_error_that_says_what_to_do(repo: Repo, tmp_path: Path) -> None:
    with pytest.raises(SeriesError, match=r"land-series\.dir"):
        choose(repo.path, None)
    with pytest.raises(SeriesError, match=r"no \.series file"):
        choose(repo.path, tmp_path)
    with pytest.raises(SeriesError, match="is not a directory"):
        choose(repo.path, tmp_path / "missing")


@pytest.mark.usefixtures("github")
def test_the_command_line_with_no_file_replays_the_one_in_the_configured_directory_of_the_current_checkout(
    repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    drop = tmp_path / "drop"
    drop.mkdir()
    write_series(drop / "a.series", author, "one", "a.txt")
    git(repo.path, "config", "--local", "land-series.dir", str(drop))
    monkeypatch.chdir(repo.path)

    status = cli.main(["--no-fetch", "--check", PASS])

    assert status == 0
    assert "0001a  kept as series/one  docs: one" in capsys.readouterr().out.splitlines()


@pytest.mark.usefixtures("github")
def test_a_named_file_may_start_with_a_tilde(repo: Repo, author: Author, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_series(tmp_path / "a.series", author, "one", "a.txt")
    monkeypatch.setenv("HOME", str(tmp_path))

    assert cli.main(["~/a.series", "--repo", str(repo.path), "--no-fetch", "--dry-run", "--check", PASS]) == 0


def test_a_directory_beside_files_is_refused(repo: Repo, tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        cli.main([str(tmp_path / "a.series"), "--dir", str(tmp_path), "--repo", str(repo.path)])
