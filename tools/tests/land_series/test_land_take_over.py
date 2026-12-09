"""A recut that replaces a pull request another series holds: the takeover, and the records it and a deleted branch leave."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from _series_repo import Author, Repo, git, series_file
from land_series import __main__ as cli


def run(series: Path, repo: Repo, *flags: str) -> int:
    return cli.main([str(series), "--repo", str(repo.path), "--check", f"{sys.executable} -c pass", *flags])


def record_of(repo: Repo, slug: str) -> dict[str, str]:
    return json.loads((repo.path / ".git" / "land-series" / f"{slug}.json").read_text())


class Recut:
    """Series `write-one` kept, and a second series named `write-other` that holds the same pull request `write-one` as its second."""

    def __init__(self, repo: Repo, author: Author, tmp_path: Path) -> None:
        self.repo = repo
        first = tmp_path / "first.txt"
        first.write_bytes(series_file([("0001a write-one", author.patch("docs: write one", {"a.txt": "one\n"}))]))
        assert run(first, repo) == 0
        self.old_tip = git(repo.path, "rev-parse", "series/write-one")
        other = Author(repo, author.path.parent / "other")
        self.second = tmp_path / "second.txt"
        self.second.write_bytes(
            series_file(
                [
                    ("0001a write-other", other.patch("docs: write other", {"b.txt": "other\n"})),
                    ("0002a write-one", other.patch("docs: write more", {"c.txt": "more\n"})),
                ]
            )
        )


@pytest.fixture
def recut(repo: Repo, author: Author, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Recut:
    made = Recut(repo, author, tmp_path)
    capsys.readouterr()
    return made


@pytest.mark.usefixtures("github")
def test_another_series_branch_is_refused_without_the_option_and_the_message_names_it(recut: Recut, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(recut.second, recut.repo) == 1

    assert "or, when this series replaces that pull request" in capsys.readouterr().err
    assert git(recut.repo.path, "rev-parse", "series/write-one") == recut.old_tip
    assert record_of(recut.repo, "write-one")["series"] == "write-one"


@pytest.mark.usefixtures("github")
def test_the_option_replaces_an_untouched_branch_and_rewrites_its_record(recut: Recut, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(recut.second, recut.repo, "--take-over", "write-one") == 0

    assert git(recut.repo.path, "rev-parse", "series/write-one") != recut.old_tip
    assert record_of(recut.repo, "write-one")["series"] == "write-other"
    assert "took over series/write-one from series write-one" in capsys.readouterr().err


@pytest.mark.usefixtures("github")
def test_the_option_refuses_a_branch_whose_tip_is_not_the_recorded_one(recut: Recut, capsys: pytest.CaptureFixture[str]) -> None:
    git(recut.repo.path, "update-ref", "refs/heads/series/write-one", "main")

    assert run(recut.second, recut.repo, "--take-over", "write-one") == 1

    assert "--take-over write-one: series/write-one (series write-one) is not as this tool left it" in capsys.readouterr().err
    assert git(recut.repo.path, "rev-parse", "series/write-one") == git(recut.repo.path, "rev-parse", "main")
    assert record_of(recut.repo, "write-one")["series"] == "write-one"


@pytest.mark.usefixtures("github")
def test_the_option_refuses_a_branch_that_is_checked_out(recut: Recut, capsys: pytest.CaptureFixture[str]) -> None:
    git(recut.repo.path, "switch", "--quiet", "series/write-one")

    assert run(recut.second, recut.repo, "--take-over", "write-one") == 1

    assert "--take-over write-one: series/write-one is checked out" in capsys.readouterr().err
    assert git(recut.repo.path, "rev-parse", "series/write-one") == recut.old_tip


@pytest.mark.usefixtures("github")
def test_the_option_refuses_a_slug_that_is_not_a_pull_request_of_the_series(recut: Recut, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(recut.second, recut.repo, "--take-over", "write-elsewhere") == 1

    assert "--take-over write-elsewhere: not a pull request of this series, which has write-other, write-one" in capsys.readouterr().err
    assert git(recut.repo.path, "branch", "--list", "series/write-other") == ""


@pytest.mark.usefixtures("github")
def test_a_record_whose_branch_was_deleted_holds_nothing_and_is_overwritten(recut: Recut) -> None:
    git(recut.repo.path, "branch", "-D", "series/write-one")

    assert run(recut.second, recut.repo) == 0

    assert record_of(recut.repo, "write-one")["series"] == "write-other"
    assert sorted(git(recut.repo.path, "branch", "--list", "series/*").split()) == ["series/write-one", "series/write-other"]
